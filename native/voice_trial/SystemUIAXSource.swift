import AppKit
import ApplicationServices
import Foundation

// All AX handles and mutable mappings are confined to SystemUIExecutor's worker.
final class SystemUIAXSource: SystemUIAuthorizationSource, @unchecked Sendable {
    private struct Context {
        let app: NSRunningApplication
        let window: AXUIElement
        let area: AXUIElement?
        let document: String?
    }
    private struct Grant {
        let context: Context
        let ref: String
        let expiry: TimeInterval
    }
    private struct Node {
        let native: AXUIElement
        let rawRole: String
        let element: UIElement
        let actions: Set<String>
        let children: [AXUIElement]
        let visibleChildren: [AXUIElement]?
    }
    private struct Frame {
        let observation: SystemUIObservation
        let nodes: [Node]
        let leaseDeadline: TimeInterval
    }
    private let clock: @Sendable () -> TimeInterval
    private var candidate: (UUID, Context)?
    private var grant: Grant?
    private var frames: [String: Frame] = [:]
    private var publisher = SystemUIObservationPublisher()!
    private var failed = false
    private var readOperation: SystemUIReadDiagnostic.Operation?
    private var firstReadFailure: SystemUIReadDiagnostic?

    private func note(_ stage: SystemUIReadDiagnostic.Stage,
                      _ reason: SystemUIReadDiagnostic.Reason = .unavailable,
                      code: AXError? = nil,
                      attribute: SystemUIReadDiagnostic.Attribute? = nil,
                      nodes: Int? = nil, depth: Int? = nil, count: Int? = nil) {
        guard let operation = readOperation, firstReadFailure == nil else { return }
        firstReadFailure = SystemUIReadDiagnostic(operation: operation, stage: stage,
            reason: reason, axCode: code?.rawValue, attribute: attribute,
            nodes: nodes, depth: depth, count: count)
    }
    private func traced<T>(_ operation: SystemUIReadDiagnostic.Operation,
                           _ body: () -> T?) -> T? {
        readOperation = operation; firstReadFailure = nil
        defer { readOperation = nil; firstReadFailure = nil }
        let result = body()
        if case .none = result {
            let diagnostic = firstReadFailure ?? SystemUIReadDiagnostic(
                operation: operation, stage: .context, reason: .unavailable)
            TrialLog.systemUIReadFailed(diagnostic)
        }
        return result
    }
    private func diagnosticAttribute(_ key: String) -> SystemUIReadDiagnostic.Attribute {
        switch key {
        case kAXFocusedWindowAttribute: return .focusedWindow
        case kAXRoleAttribute: return .role
        case kAXTitleAttribute: return .title
        case kAXDescriptionAttribute: return .description
        case kAXEnabledAttribute: return .enabled
        case "AXVisible": return .visible
        case kAXFocusedAttribute: return .focused
        case kAXExpandedAttribute: return .expanded
        case kAXValueAttribute: return .value
        case kAXSubroleAttribute: return .subrole
        case "AXProtectedContent": return .protectedContent
        case kAXURLAttribute: return .url
        case kAXDocumentAttribute: return .document
        case kAXChildrenAttribute: return .children
        case "AXVisibleChildren": return .visibleChildren
        default: return .other
        }
    }
    private(set) var latestObservation: SystemUIObservation?
    private(set) var lastReason = "unsupported"
    private var now: TimeInterval { clock() }

    init(now: @escaping @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }) {
        clock = now
    }
    private func reject<T>(_ reason: String) -> T? { lastReason = reason; return nil }
    private func budget(_ item: AXUIElement, _ deadline: TimeInterval) -> Bool {
        let instant = now
        guard instant.isFinite, deadline.isFinite, instant < deadline else {
            failed = true; lastReason = "expired"; note(.attribute, .expired); return false
        }
        let status = AXUIElementSetMessagingTimeout(item, Float(min(0.2, deadline - instant)))
        guard status == .success else {
            failed = true; lastReason = "unsupported"
            note(.attribute, .axError, code: status); return false
        }
        return true
    }
    private func value(_ item: AXUIElement, _ key: String, _ deadline: TimeInterval) -> CFTypeRef? {
        guard budget(item, deadline) else { return nil }
        var raw: CFTypeRef?
        let status = AXUIElementCopyAttributeValue(item, key as CFString, &raw)
        guard status == .success else {
            if status != .attributeUnsupported && status != .noValue {
                failed = true; lastReason = "unsupported"
                note(.attribute, .axError, code: status, attribute: diagnosticAttribute(key))
            }
            return nil
        }
        guard now < deadline else {
            failed = true; lastReason = "expired"
            note(.attribute, .expired, attribute: diagnosticAttribute(key)); return nil
        }
        return raw
    }
    private func ax(_ raw: CFTypeRef?) -> AXUIElement? {
        guard let raw, CFGetTypeID(raw) == AXUIElementGetTypeID() else { return nil }
        return unsafeBitCast(raw, to: AXUIElement.self)
    }
    private func boolean(_ raw: CFTypeRef?) -> Bool? {
        guard let raw, CFGetTypeID(raw) == CFBooleanGetTypeID() else { return nil }
        return CFEqual(raw, kCFBooleanTrue)
    }
    private func children(_ item: AXUIElement, key: String = kAXChildrenAttribute,
                          deadline: TimeInterval, optional: Bool = false) -> [AXUIElement]? {
        guard budget(item, deadline) else { return nil }
        var names: CFArray?
        let namesStatus = AXUIElementCopyAttributeNames(item, &names)
        guard namesStatus == .success else {
            failed = true; note(.treeRead, .axError, code: namesStatus); return nil
        }
        guard let attributes = names as? [String] else {
            failed = true; note(.treeRead, .invalidType); return nil
        }
        guard attributes.contains(key) else { return optional ? nil : [] }
        var count: CFIndex = 0
        guard budget(item, deadline) else { failed = true; return nil }
        let countStatus = AXUIElementGetAttributeValueCount(item, key as CFString, &count)
        guard countStatus == .success else {
            failed = true; note(.treeRead, .axError, code: countStatus,
                                attribute: diagnosticAttribute(key)); return nil
        }
        guard count >= 0, count <= 512 else {
            failed = true; note(.treeLimit, .limit, count: count); return nil
        }
        if count == 0 { return [] }
        var raw: CFArray?
        guard budget(item, deadline) else { failed = true; return nil }
        let valuesStatus = AXUIElementCopyAttributeValues(item, key as CFString, 0, count, &raw)
        guard valuesStatus == .success else {
            failed = true; note(.treeRead, .axError, code: valuesStatus,
                                attribute: diagnosticAttribute(key)); return nil
        }
        guard let entries = raw as? [CFTypeRef], entries.count == count,
              now < deadline else {
            failed = true; note(.treeRead, .invalidMetadata, count: count); return nil
        }
        let result = entries.compactMap(ax)
        guard result.count == count else {
            failed = true; note(.treeRead, .invalidType, count: count); return nil
        }
        return result
    }
    private func tree(_ root: AXUIElement, deadline: TimeInterval) -> [(AXUIElement, [AXUIElement])]? {
        var seen = [AXUIElement](), result = [(AXUIElement, [AXUIElement])]()
        var pending: [(AXUIElement, Int)] = [(root, 0)]
        while let (item, depth) = pending.popLast() {
            guard depth <= 12, seen.count < 512 else {
                note(.treeLimit, .limit, nodes: seen.count, depth: depth); return nil
            }
            guard !seen.contains(where: { CFEqual($0, item) }) else {
                note(.treeLimit, .duplicate, nodes: seen.count, depth: depth); return nil
            }
            guard let descendants = children(item, deadline: deadline), !failed else {
                note(.treeRead, nodes: seen.count, depth: depth); return nil
            }
            seen.append(item); result.append((item, descendants))
            pending.append(contentsOf: descendants.reversed().map { ($0, depth + 1) })
        }
        return result
    }
    private func frontmost() -> NSRunningApplication? {
        guard AXIsProcessTrusted() else { return reject("denied") }
        guard let app = NSWorkspace.shared.frontmostApplication, app.processIdentifier > 0,
              app.launchDate != nil, !app.isTerminated, !app.isHidden else { return reject("stale") }
        return app
    }
    private func document(_ item: AXUIElement, deadline: TimeInterval) -> String? {
        if let url = value(item, kAXURLAttribute, deadline) as? URL { return url.absoluteString }
        return value(item, kAXDocumentAttribute, deadline) as? String
    }
    private func grantFailure(_ stage: SystemUIGrantStage, _ reason: SystemUIGrantReason,
                              deadline: TimeInterval) -> SystemUIGrantFailure {
        let instant = now
        let actual: SystemUIGrantReason = !instant.isFinite || !deadline.isFinite
            ? .unknown : instant >= deadline ? .expired : reason
        return SystemUIGrantFailure(stage: stage, reason: actual)
    }
    func offerWindow(deadline: TimeInterval) -> SystemUIWindowOffer? {
        try? offerWindowResult(deadline: deadline).get()
    }
    func offerWindowResult(deadline: TimeInterval) -> SystemUIWindowOfferResult {
        failed = false; candidate = nil
        guard now.isFinite, deadline.isFinite, now < deadline else {
            return .failure(grantFailure(.offer, .unknown, deadline: deadline))
        }
        guard AXIsProcessTrusted() else {
            return .failure(grantFailure(.offer, .denied, deadline: deadline))
        }
        guard let app = NSWorkspace.shared.frontmostApplication, app.processIdentifier > 0,
              app.launchDate != nil, !app.isTerminated, !app.isHidden else {
            return .failure(grantFailure(.offer, .unknown, deadline: deadline))
        }
        guard let window = ax(value(AXUIElementCreateApplication(app.processIdentifier),
                                    kAXFocusedWindowAttribute, deadline)),
              let entries = tree(window, deadline: deadline) else {
            return .failure(grantFailure(.offer, .unknown, deadline: deadline))
        }
        let areas = entries.compactMap { item, _ -> AXUIElement? in
            value(item, kAXRoleAttribute, deadline) as? String == "AXWebArea" ? item : nil
        }
        guard !failed else {
            return .failure(grantFailure(.offer, .unknown, deadline: deadline))
        }
        guard areas.count <= 1 else {
            return .failure(grantFailure(.offer, .unsupported, deadline: deadline))
        }
        let identity = areas.first.flatMap { document($0, deadline: deadline) }
        guard !failed else {
            return .failure(grantFailure(.offer, .unknown, deadline: deadline))
        }
        guard areas.isEmpty || identity != nil else {
            return .failure(grantFailure(.offer, .unknown, deadline: deadline))
        }
        let title = value(window, kAXTitleAttribute, deadline) as? String ?? ""
        let name = app.localizedName ?? ""
        guard !failed else {
            return .failure(grantFailure(.offer, .unknown, deadline: deadline))
        }
        guard SystemUIValidation.text(title, limit: 256, bytes: 1024),
              SystemUIValidation.text(name, limit: 256, bytes: 1024) else {
            return .failure(grantFailure(.offer, .unsupported, deadline: deadline))
        }
        let token = UUID()
        candidate = (token, Context(app: app, window: window, area: areas.first, document: identity))
        return .success(SystemUIWindowOffer(token: token, application: name, title: title))
    }
    private func current(_ context: Context, deadline: TimeInterval) -> Bool {
        guard let app = frontmost(), app.processIdentifier == context.app.processIdentifier,
              app.launchDate == context.app.launchDate,
              let focused = ax(value(AXUIElementCreateApplication(app.processIdentifier),
                                     kAXFocusedWindowAttribute, deadline)),
              CFEqual(focused, context.window), !failed else { lastReason = "target_changed"; return false }
        return true
    }
    private func dispatchContext(_ context: Context, deadline: TimeInterval) -> Bool {
        guard current(context, deadline: deadline),
              let entries = tree(context.window, deadline: deadline),
              sameDocument(context, entries: entries, deadline: deadline) else {
            lastReason = "target_changed"; return false
        }
        return !failed && now < deadline
    }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval,
                         deadline: TimeInterval) -> Bool {
        if case .success = authorizeWindowResult(token, taskDeadline: taskDeadline,
                                                 deadline: deadline) { return true }
        return false
    }
    func authorizeWindowResult(_ token: UUID, taskDeadline: TimeInterval,
                               deadline: TimeInterval) -> SystemUIWindowAuthorizationResult {
        failed = false
        guard taskDeadline.isFinite, deadline.isFinite else {
            return .failure(SystemUIGrantFailure(stage: .authorize, reason: .unknown))
        }
        let bound = min(deadline, taskDeadline)
        guard now.isFinite, deadline.isFinite, now < taskDeadline, now < deadline else {
            return .failure(grantFailure(.authorize, .unknown, deadline: bound))
        }
        guard AXIsProcessTrusted() else {
            return .failure(grantFailure(.authorize, .denied, deadline: bound))
        }
        guard let (offered, context) = candidate, offered == token else {
            return .failure(grantFailure(.authorize, .stale, deadline: bound))
        }
        guard current(context, deadline: deadline) else {
            return .failure(grantFailure(.authorize, .unknown, deadline: bound))
        }
        // A changed document must not inherit the window's local confirmation.
        guard let entries = tree(context.window, deadline: deadline) else {
            return .failure(grantFailure(.authorize, .unknown, deadline: bound))
        }
        guard sameDocument(context, entries: entries, deadline: deadline) else {
            return .failure(grantFailure(.authorize, .unknown, deadline: bound))
        }
        candidate = nil; frames.removeAll(); latestObservation = nil
        guard publisher.advanceForAuthorization() else {
            grant = nil; lastReason = "unsupported"
            return .failure(grantFailure(.authorize, .unsupported, deadline: bound))
        }
        grant = Grant(context: context, ref: UUID().uuidString.lowercased(),
                      expiry: min(now + 300, taskDeadline))
        return .success(())
    }
    private func sameDocument(_ context: Context, entries: [(AXUIElement, [AXUIElement])],
                              deadline: TimeInterval) -> Bool {
        let areas = entries.compactMap { item, _ -> AXUIElement? in
            value(item, kAXRoleAttribute, deadline) as? String == "AXWebArea" ? item : nil
        }
        guard !failed else { return false }
        if let area = context.area {
            return areas.count == 1 && CFEqual(areas[0], area) &&
                document(area, deadline: deadline) == context.document && !failed
        }
        return areas.isEmpty
    }
    private func node(_ item: AXUIElement, descendants: [AXUIElement],
                      deadline: TimeInterval) -> Node? {
        guard let nativeRole = value(item, kAXRoleAttribute, deadline) as? String else {
            note(.nodeRole, .missingValue); return nil
        }
        let title = value(item, kAXTitleAttribute, deadline) as? String
        let name = title.flatMap { $0.isEmpty ? nil : $0 } ??
            (value(item, kAXDescriptionAttribute, deadline) as? String ?? "")
        let enabled = boolean(value(item, kAXEnabledAttribute, deadline)) ?? false
        let visible = boolean(value(item, "AXVisible", deadline))
        let focused = boolean(value(item, kAXFocusedAttribute, deadline))
        var rawActions: CFArray?
        guard budget(item, deadline) else { return nil }
        let actionStatus = AXUIElementCopyActionNames(item, &rawActions)
        let actionsKnown = !(nativeRole == kAXSplitterRole && actionStatus == .failure)
        guard !actionsKnown || actionStatus == .success || actionStatus == .notImplemented else {
            note(.nodeActions, .axError, code: actionStatus); return nil
        }
        // A structural splitter can retain readable state without granting action rights.
        let actions = actionsKnown ? Set(rawActions as? [String] ?? []) : []
        let role: UIRole
        let payload: SystemUIState.Payload
        var support: Set<UICapability> = []
        var visibleChildren: [AXUIElement]?
        switch nativeRole {
        case kAXButtonRole:
            role = .button
            payload = .button(expanded: boolean(value(item, kAXExpandedAttribute, deadline)))
            if actions.contains(kAXPressAction) { support.insert(.press) }
        case kAXCheckBoxRole:
            role = .checkbox
            let raw = value(item, kAXValueAttribute, deadline)
            let number = raw as? NSNumber
            guard let checked = boolean(raw) ?? number.flatMap({
                $0.doubleValue == 0 ? false : ($0.doubleValue == 1 ? true : nil)
            }) else { note(.checkbox, .invalidMetadata); return nil }
            payload = .checkbox(checked: checked)
            if actions.contains(kAXPressAction) { support.insert(.press) }
        case kAXTextFieldRole, kAXTextAreaRole, "AXSecureTextField":
            role = nativeRole == kAXTextAreaRole ? .textArea : .textField
            let subrole = value(item, kAXSubroleAttribute, deadline) as? String
            let protection = boolean(value(item, "AXProtectedContent", deadline))
            var settable = DarwinBoolean(false)
            guard budget(item, deadline) else { return nil }
            let setter = AXUIElementIsAttributeSettable(item, kAXValueAttribute as CFString, &settable)
            guard setter == .success || setter == .attributeUnsupported else {
                note(.text, .axError, code: setter); return nil
            }
            let access = SystemUIBoundary.text(role: nativeRole, subrole: subrole,
                protection: protection, metadataValid: !failed,
                settable: setter == .success && settable.boolValue,
                readValue: { self.value(item, kAXValueAttribute, deadline) as? String })
            payload = .text(writable: access.writable, protected: access.protected, value: access.value)
            if access.writable { support.insert(.replaceText) }
        case kAXScrollAreaRole:
            role = .scrollArea
            let vertical = actions.contains("AXScrollUp") || actions.contains("AXScrollDown")
            let horizontal = actions.contains("AXScrollLeft") || actions.contains("AXScrollRight")
            payload = .scroll(vertical: vertical, horizontal: horizontal)
            if vertical || horizontal { support.insert(.scroll) }
            visibleChildren = children(item, key: "AXVisibleChildren", deadline: deadline, optional: true)
            if let visibleChildren,
               !visibleChildren.allSatisfy({ entry in descendants.contains(where: { CFEqual(entry, $0) }) }) {
                note(.scroll, .invalidMetadata); return nil
            }
        default:
            guard let fallback = SystemUIBoundary.fallbackState(actions: actions,
                enabled: enabled, visible: visible, focused: focused) else {
                note(.nodeState, .invalidMetadata); return nil
            }
            role = .other; payload = fallback.payload; support = fallback.support
        }
        guard !failed, let state = SystemUIState(enabled: enabled, visible: visible, focused: focused,
                                                payload: payload, support: support,
                                                actionsKnown: actionsKnown),
              let element = UIElement(systemRef: UUID().uuidString.lowercased(), name: name,
                                      role: role, state: state) else {
            note(.nodeState, .invalidMetadata); return nil
        }
        return Node(native: item, rawRole: nativeRole, element: element, actions: actions, children: descendants,
                    visibleChildren: visibleChildren)
    }
    private func capture(deadline: TimeInterval) -> Frame? {
        failed = false
        guard let grant, now.isFinite, now < grant.expiry, current(grant.context, deadline: deadline),
              let entries = tree(grant.context.window, deadline: min(deadline, grant.expiry)),
              sameDocument(grant.context, entries: entries, deadline: deadline) else {
            if lastReason != "denied" { lastReason = "target_changed" }
            self.grant = nil; frames.removeAll(); latestObservation = nil
            note(.context); return nil
        }
        var nodes = [Node]()
        for (item, descendants) in entries {
            guard let entry = node(item, descendants: descendants, deadline: min(deadline, grant.expiry))
            else { note(.nodeState, .invalidMetadata); return reject("unsupported") }
            nodes.append(entry)
        }
        // Membership proves only an immediate child's visibility in the scroll viewport.
        for index in nodes.indices {
            let entry = nodes[index]
            guard case .system(let state) = entry.element.state, state.visible == nil else { continue }
            let parents = nodes.filter { $0.children.contains(where: { CFEqual($0, entry.native) }) }
            guard parents.count <= 1 else {
                note(.parents, .invalidMetadata, count: parents.count); return reject("unsupported")
            }
            if let parent = parents.first, let visible = parent.visibleChildren,
               case .system(let parentState) = parent.element.state,
               case .scroll = parentState.payload,
               let updated = SystemUIState(enabled: state.enabled,
                                           visible: visible.contains(where: { CFEqual($0, entry.native) }),
                                           focused: state.focused, payload: state.payload, support: state.support,
                                           actionsKnown: state.actionsKnown),
               let element = UIElement(systemRef: entry.element.ref, name: entry.element.name,
                                       role: entry.element.role, state: updated) {
                nodes[index] = Node(native: entry.native, rawRole: entry.rawRole, element: element, actions: entry.actions,
                                    children: entry.children, visibleChildren: entry.visibleChildren)
            }
        }
        let instant = now
        guard !failed, current(grant.context, deadline: deadline),
              let ui = UIObservation(systemSnapshotID: UUID().uuidString.lowercased(), elements: nodes.map(\.element)),
              let observation = publisher.make(ui: ui, contextRef: grant.ref,
                  capturedAt: instant, expiresAt: min(instant + 2, grant.expiry),
                  now: { self.now }, deadline: deadline) else {
            note(.publish); return reject("expired")
        }
        return Frame(observation: observation, nodes: nodes,
                     leaseDeadline: min(grant.expiry, instant + 60))
    }
    private func publish(_ frame: Frame) {
        frames = frames.filter { now < $0.value.leaseDeadline }
        frames[frame.observation.snapshotID] = frame
        latestObservation = frame.observation
    }
    func observe(deadline: TimeInterval) -> SystemUIObservation? {
        traced(.observe) {
            guard let frame = capture(deadline: deadline) else { return nil }
            frames.removeAll(); publish(frame); return frame.observation
        }
    }
    private func lease(_ observation: SystemUIObservation) -> Frame? {
        guard let frame = frames[observation.snapshotID], frame.observation == observation,
              let grant, observation.contextRef == grant.ref,
              now < frame.leaseDeadline, now < grant.expiry else { return reject("stale") }
        return frame
    }
    private func oldNode(_ ref: String, _ frame: Frame) -> Node? {
        frame.nodes.first(where: { $0.element.ref == ref })
    }
    private func retained(_ node: Node, in fresh: Frame) -> Node? {
        fresh.nodes.first(where: { CFEqual($0.native, node.native) })
    }
    private func same(_ old: Node, _ new: Node) -> Bool {
        SystemUIBoundary.sameRole(old.rawRole, new.rawRole) &&
            old.element.name == new.element.name && old.element.role == new.element.role &&
            old.element.state == new.element.state && old.actions == new.actions
    }
    private func remap(_ action: SystemUIAction, to ref: String) -> SystemUIAction {
        switch action {
        case .press: return .press(targetRef: ref)
        case .replaceText(_, let text): return .replaceText(targetRef: ref, text: text)
        case .scroll(_, let direction): return .scroll(targetRef: ref, direction: direction)
        case .key(_, let key): return .key(targetRef: ref, key: key)
        }
    }
    private func remap(_ condition: SystemUIPostcondition, to ref: String) -> SystemUIPostcondition {
        switch condition {
        case .expanded(_, let desired): return .expanded(targetRef: ref, desired: desired)
        case .checked(_, let desired): return .checked(targetRef: ref, desired: desired)
        case .textEquals(_, let text): return .textEquals(targetRef: ref, desiredText: text)
        case .focusIs: return .focusIs(targetRef: ref)
        case .visible: return .visible(targetRef: ref)
        case .absent: return .absent(targetRef: ref)
        }
    }
    private func related(_ action: SystemUIAction?, target: Node?, goal: Node,
                         freshTarget: Node? = nil, freshGoal: Node? = nil,
                         phase: SystemUIBoundary.Phase) -> Bool {
        let isScroll: Bool
        if case .scroll = action { isScroll = true } else { isScroll = false }
        let facts = SystemUIBoundary.ScrollFacts(isScroll: isScroll,
            originalAreaIsScroll: target?.element.role == .scrollArea,
            originalMember: target?.children.contains(where: { CFEqual($0, goal.native) }) ?? false,
            freshAreaSame: target.flatMap { old in freshTarget.map { CFEqual(old.native, $0.native) } } ?? false,
            freshAreaIsScroll: freshTarget?.element.role == .scrollArea,
            freshGoalSame: freshGoal.map { CFEqual(goal.native, $0.native) } ?? false,
            freshMember: freshGoal.flatMap { child in
                freshTarget.map { $0.children.contains(where: { CFEqual($0, child.native) }) }
            } ?? false)
        return SystemUIBoundary.scrollAllowed(facts, phase: phase)
    }
    func prepare(plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) -> SystemUIPrepared? {
        guard plan.valid(in: from), let old = lease(from),
              let target = oldNode(plan.action.targetRef, old),
              let goal = oldNode(plan.postcondition.targetRef, old),
              let fresh = capture(deadline: deadline),
              let nextTarget = retained(target, in: fresh), same(target, nextTarget),
              let nextGoal = retained(goal, in: fresh), same(goal, nextGoal),
              related(plan.action, target: target, goal: goal, freshTarget: nextTarget,
                      freshGoal: nextGoal, phase: .prepare),
              let mapped = SystemUIPlan(snapshotID: fresh.observation.snapshotID,
                                        contextRef: fresh.observation.contextRef,
                                        action: remap(plan.action, to: nextTarget.element.ref),
                                        postcondition: remap(plan.postcondition, to: nextGoal.element.ref)),
              mapped.valid(in: fresh.observation) else { return reject("stale") }
        let dispatch = Frame(observation: fresh.observation, nodes: fresh.nodes,
                             leaseDeadline: old.leaseDeadline)
        publish(dispatch)
        return SystemUIPrepared(observation: dispatch.observation, plan: mapped,
                                leaseDeadline: dispatch.leaseDeadline)
    }
    func read(_ binding: UIBinding, deadline: TimeInterval) -> UIActionRead {
        guard let old = frames[binding.snapshotID], binding.contextRef == old.observation.contextRef,
              lease(old.observation) != nil,
              let target = oldNode(binding.original.ref, old), target.element == binding.original,
              let fresh = capture(deadline: deadline), let after = retained(target, in: fresh),
              same(target, after) else { lastReason = "stale"; return .stale }
        return .observed(binding.original)
    }
    private func scrollName(_ direction: SystemUIDirection) -> String {
        switch direction {
        case .up: return "AXScrollUp"; case .down: return "AXScrollDown"
        case .left: return "AXScrollLeft"; case .right: return "AXScrollRight"
        }
    }
    func send(_ confirmed: UIConfirmedAction, claim: @Sendable () -> Bool) -> UIActionAttempt {
        guard case .system(let action) = confirmed.action,
              let condition = confirmed.postcondition.system,
              let old = frames[confirmed.binding.snapshotID], lease(old.observation) != nil,
              confirmed.binding.contextRef == old.observation.contextRef,
              let target = oldNode(action.targetRef, old),
              target.element == confirmed.binding.original,
              let goal = oldNode(condition.targetRef, old),
              let fresh = capture(deadline: confirmed.deadline),
              let nextTarget = retained(target, in: fresh), same(target, nextTarget),
              let nextGoal = retained(goal, in: fresh), same(goal, nextGoal),
              related(action, target: target, goal: goal, freshTarget: nextTarget,
                      freshGoal: nextGoal, phase: .send),
              target.element.capabilities.contains(action.capability),
              condition.matches(goal.element) == false else {
            lastReason = "stale"; return .notSent
        }
        let native = nextTarget.native
        let nativeAction: String?
        switch action {
        case .press: nativeAction = kAXPressAction
        case .scroll(_, let direction): nativeAction = scrollName(direction)
        case .replaceText: nativeAction = nil
        case .key: lastReason = "unsupported"; return .notSent
        }
        if let nativeAction, !nextTarget.actions.contains(nativeAction) {
            lastReason = "unsupported"; return .notSent
        }
        guard let grant else { lastReason = "stale"; return .notSent }
        let bounds = SystemUIBoundary.SendBounds(caller: confirmed.deadline, lease: old.leaseDeadline,
            grant: grant.expiry, capturedAt: fresh.observation.capturedAt,
            expiresAt: fresh.observation.expiresAt)
        let dispatchDeadline = SystemUIBoundary.dispatchDeadline(bounds)
        confirmed.configureSystemClaim(bounds)
        guard dispatchContext(grant.context, deadline: dispatchDeadline),
              now < grant.expiry, budget(native, dispatchDeadline), !failed, claim() else {
            lastReason = "cancelled"; return .notSent
        }
        // Exactly one native effect follows the original permit's atomic claim.
        let status: AXError
        if case .replaceText(_, let text) = action {
            status = AXUIElementSetAttributeValue(native, kAXValueAttribute as CFString, text as CFString)
        } else {
            status = AXUIElementPerformAction(native, nativeAction! as CFString)
        }
        lastReason = status == .success ? "complete" : "ack_failed"
        return .attempted(ack: status == .success)
    }
    private func check(_ condition: SystemUIPostcondition, old: Frame,
                       action: SystemUIAction? = nil, deadline: TimeInterval) -> Bool? {
        guard lease(old.observation) != nil else { note(.lease); return nil }
        guard let goal = oldNode(condition.targetRef, old) else { note(.goal); return nil }
        guard let fresh = capture(deadline: deadline) else { note(.context); return nil }
        let found = retained(goal, in: fresh)
        let target = action.flatMap { oldNode($0.targetRef, old) }
        let nextTarget = target.flatMap { retained($0, in: fresh) }
        if let found, !SystemUIBoundary.sameRole(goal.rawRole, found.rawRole) {
            note(.roleRelation, .invalidMetadata); return nil
        }
        if let target, let nextTarget,
           !SystemUIBoundary.sameRole(target.rawRole, nextTarget.rawRole) {
            note(.roleRelation, .invalidMetadata); return nil
        }
        guard related(action, target: target, goal: goal, freshTarget: nextTarget,
                      freshGoal: found, phase: .verify) else {
            note(.roleRelation, .invalidMetadata); return nil
        }
        // A missing retained identity is meaningful only after the complete successful tree read.
        let result = condition.matches(found.map { item in
            UIElement(systemRef: goal.element.ref, name: item.element.name,
                      role: item.element.role, state: {
                guard case .system(let state) = item.element.state else { preconditionFailure() }
                return state
            }())!
        })
        if result == nil { note(.postcondition) }
        publish(fresh)
        if result != true { lastReason = "mismatch" }
        return result
    }
    func verify(_ confirmed: UIConfirmedAction, deadline: TimeInterval) -> Bool? {
        guard let condition = confirmed.postcondition.system,
              let old = frames[confirmed.binding.snapshotID],
              confirmed.binding.contextRef == old.observation.contextRef else { return nil }
        guard case .system(let action) = confirmed.action else { return nil }
        return check(condition, old: old, action: action, deadline: deadline)
    }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) -> Bool? {
        traced(.verify) {
            guard let old = lease(from) else { note(.lease); return nil }
            guard condition.valid else { note(.goal, .invalidMetadata); return nil }
            return check(condition, old: old, deadline: deadline)
        }
    }
    func revoke() {
        candidate = nil; grant = nil; frames.removeAll(); latestObservation = nil
        publisher.advanceForRevocation(); lastReason = "cancelled"
    }
}
