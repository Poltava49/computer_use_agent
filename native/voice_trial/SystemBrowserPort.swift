// Copyright 2026 Computer Use Agent contributors
import AppKit
import ApplicationServices

final class SystemBrowserPort: BrowserPort, BrowserDocumentAuthorizer, @unchecked Sendable {
    var lastFailure: BrowserReason? { locked { core.lastFailure } }
    private let core: BrowserObservationPort
    private let source: SystemBrowserSource
    private let lock = NSLock()

    init?(allowedDocument: URL) {
        guard allowedDocument.isFileURL, allowedDocument.host?.isEmpty != false,
              allowedDocument.path.hasPrefix("/"),
              (try? allowedDocument.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true
        else { return nil }
        source = SystemBrowserSource(document: allowedDocument.standardizedFileURL.resolvingSymlinksInPath())
        core = BrowserObservationPort(source: source)
    }

    init?(activeDocument: Bool) {
        guard activeDocument else { return nil }
        source = SystemBrowserSource(document: nil)
        core = BrowserObservationPort(source: source)
    }

    private func locked<T>(_ operation: () -> T) -> T {
        lock.lock()
        defer { lock.unlock() }
        return operation()
    }

    func prepareDocument(deadline: TimeInterval) -> BrowserDocumentOffer? {
        locked { source.prepareDocument(deadline: deadline) }
    }

    func authorizeDocument(token: UUID, deadline: TimeInterval) -> Bool {
        locked { source.authorizeDocument(token: token, deadline: deadline) }
    }

    func revokeDocument() { locked { source.revokeDocument() } }

    func observe(deadline: TimeInterval) -> BrowserObservation? { locked { core.observe(deadline: deadline) } }
    func validate(snapshotID: String, targetRef: String, deadline: TimeInterval) -> BrowserValidation {
        locked { core.validate(snapshotID: snapshotID, targetRef: targetRef, deadline: deadline) }
    }
    func press(snapshotID: String, targetRef: String, claim: @Sendable () -> Bool) -> BrowserPressAttempt {
        locked { core.press(snapshotID: snapshotID, targetRef: targetRef, claim: claim) }
    }
    func clear() { locked { core.clear(); source.revokeDocument() } }
}

// Every AX reference lives on the owning BrowserAction's serial worker.
private final class SystemBrowserSource: BrowserSource, @unchecked Sendable {
    private(set) var lastFailure: BrowserReason?
    private let document: URL?
    private struct ActiveContext {
        let token: UUID
        let app: NSRunningApplication
        let window: AXUIElement
        let area: AXUIElement
        let path: [AXUIElement]
        let document: BrowserHTTPSDocument
        let expiry: TimeInterval
    }
    private var activeContext: ActiveContext?
    private var authorized = false
    private var observationConsumed = false
    private var retained: (NSRunningApplication, AXUIElement, AXUIElement)?
    private var targets = [String: AXUIElement]()
    private var expiry: TimeInterval = 0
    private var now: TimeInterval { ProcessInfo.processInfo.systemUptime }

    init(document: URL?) { self.document = document }

    private func fail<T>(_ reason: BrowserReason) -> T? {
        if lastFailure == nil { lastFailure = reason }
        return nil
    }

    private func reject(_ reason: BrowserReason) -> Bool {
        if lastFailure == nil { lastFailure = reason }
        return false
    }

    private func budget(_ element: AXUIElement, _ deadline: TimeInterval) -> Bool {
        let remaining = deadline - now
        guard remaining > 0 else {
            if document == nil { lastFailure = .expired }
            return false
        }
        let valid = AXUIElementSetMessagingTimeout(element, Float(min(0.2, remaining))) == .success
        if !valid && document == nil { lastFailure = .treeOrAXReadFailed }
        return valid
    }

    private func value(_ element: AXUIElement, _ key: String, _ deadline: TimeInterval) -> CFTypeRef? {
        guard budget(element, deadline) else { return nil }
        var result: CFTypeRef?
        let status = AXUIElementCopyAttributeValue(element, key as CFString, &result)
        if document == nil && status != .success && status != .attributeUnsupported && status != .noValue {
            lastFailure = .treeOrAXReadFailed
        }
        guard status == .success,
              now < deadline else { return nil }
        return result
    }

    private func element(_ raw: CFTypeRef?) -> AXUIElement? {
        guard let raw, CFGetTypeID(raw) == AXUIElementGetTypeID() else { return nil }
        return unsafeBitCast(raw, to: AXUIElement.self)
    }

    private func boolean(_ raw: CFTypeRef?) -> Bool? {
        guard let raw, CFGetTypeID(raw) == CFBooleanGetTypeID() else { return nil }
        return CFEqual(raw, kCFBooleanTrue)
    }

    private func children(_ item: AXUIElement, _ deadline: TimeInterval) -> [AXUIElement]? {
        guard budget(item, deadline) else { return nil }
        var rawNames: CFArray?
        guard AXUIElementCopyAttributeNames(item, &rawNames) == .success,
              let names = rawNames as? [String], now < deadline else { return nil }
        guard names.contains(kAXChildrenAttribute) else { return [] }
        guard budget(item, deadline) else { return nil }
        var count: CFIndex = 0
        guard AXUIElementGetAttributeValueCount(item, kAXChildrenAttribute as CFString, &count) == .success,
              count >= 0, count <= 512, budget(item, deadline) else { return nil }
        if count == 0 { return [] }
        var raw: CFArray?
        guard AXUIElementCopyAttributeValues(item, kAXChildrenAttribute as CFString, 0, count, &raw) == .success,
              let entries = raw as? [CFTypeRef], entries.count == count, now < deadline else { return nil }
        let result = entries.compactMap(element)
        return result.count == entries.count ? result : nil
    }

    private func frontmost() -> NSRunningApplication? {
        guard AXIsProcessTrusted() else { return fail(.accessDenied) }
        guard let app = NSWorkspace.shared.frontmostApplication,
              app.bundleIdentifier == "com.apple.Safari", app.processIdentifier > 0,
              !app.isTerminated, !app.isHidden else { return fail(.safariInactive) }
        return app
    }

    private func allowed(_ area: AXUIElement, _ deadline: TimeInterval) -> Bool {
        guard let url = value(area, kAXURLAttribute, deadline) as? URL else {
            return reject(.treeOrAXReadFailed)
        }
        if let document {
            return BrowserDocument.matches(url, allowed: document) || reject(.documentMismatch)
        }
        guard let context = activeContext, now < context.expiry, CFEqual(context.area, area),
              context.document.matches(url.absoluteString) else { return reject(.documentMismatch) }
        return true
    }

    private func metadata(_ deadline: TimeInterval) -> (NSRunningApplication, AXUIElement, AXUIElement, [AXUIElement], BrowserHTTPSDocument)? {
        guard now < deadline, let app = frontmost() else { return nil }
        let owner = AXUIElementCreateApplication(app.processIdentifier)
        guard let window = element(value(owner, kAXFocusedWindowAttribute, deadline)),
              value(window, kAXRoleAttribute, deadline) as? String == kAXWindowRole else {
            return fail(.windowUnavailable)
        }
        var elements = [window]
        let tree = BrowserTree.walk(root: 0) { id in
            let item = elements[id]
            guard let role = self.value(item, kAXRoleAttribute, deadline) as? String else { return nil }
            // Metadata discovery stops at the document boundary, before any content read.
            if role == "AXWebArea" { return BrowserTreeNode(role: role, children: []) }
            guard let children = self.children(item, deadline) else { return nil }
            var ids = [Int]()
            for child in children {
                if let existing = elements.firstIndex(where: { CFEqual($0, child) }) {
                    ids.append(existing)
                } else {
                    guard elements.count < 512 else { return nil }
                    ids.append(elements.count)
                    elements.append(child)
                }
            }
            return BrowserTreeNode(role: role, children: ids)
        }
        guard let tree, let areaID = BrowserTree.webArea(in: tree),
              let url = value(elements[areaID], kAXURLAttribute, deadline) as? URL,
              let page = BrowserHTTPSDocument(url.absoluteString) else { return fail(.documentMismatch) }
        var ids = [areaID]
        while let child = ids.last, child != 0 {
            guard let parent = tree.first(where: { $0.value.children.contains(child) })?.key else {
                return fail(.treeOrAXReadFailed)
            }
            ids.append(parent)
        }
        let path = ids.reversed().map { elements[$0] }
        guard let current = frontmost(), current.isEqual(app), now < deadline,
              let focused = element(value(owner, kAXFocusedWindowAttribute, deadline)),
              CFEqual(focused, window),
              let finalURL = value(elements[areaID], kAXURLAttribute, deadline) as? URL,
              page.matches(finalURL.absoluteString) else { return fail(.contextChanged) }
        return (app, window, elements[areaID], path, page)
    }

    func prepareDocument(deadline: TimeInterval) -> BrowserDocumentOffer? {
        revokeDocument()
        guard document == nil, deadline.isFinite,
              let (app, window, area, path, page) = metadata(deadline) else { return nil }
        let token = UUID()
        activeContext = ActiveContext(token: token, app: app, window: window, area: area,
                                      path: path, document: page, expiry: deadline)
        return BrowserDocumentOffer(token: token, origin: page.origin)
    }

    func authorizeDocument(token: UUID, deadline: TimeInterval) -> Bool {
        guard document == nil, !authorized, let context = activeContext, context.token == token,
              deadline.isFinite, now < min(deadline, context.expiry),
              let (app, window, area, path, page) = metadata(min(deadline, context.expiry)),
              app.isEqual(context.app), !context.app.isTerminated,
              CFEqual(window, context.window), CFEqual(area, context.area),
              page == context.document, path.count == context.path.count,
              zip(path, context.path).allSatisfy({ CFEqual($0.0, $0.1) }) else {
            revokeDocument()
            return reject(.contextChanged)
        }
        authorized = true
        return true
    }

    func revokeDocument() {
        authorized = false
        observationConsumed = false
        activeContext = nil
        clear()
    }

    private func sameContext(_ app: NSRunningApplication, _ window: AXUIElement,
                             _ area: AXUIElement, _ path: [AXUIElement], _ deadline: TimeInterval) -> Bool {
        guard let active = frontmost() else { return false }
        guard active.isEqual(app) else { return reject(.contextChanged) }
        if document == nil {
            guard authorized, let context = activeContext, now < context.expiry,
                  app.isEqual(context.app), !context.app.isTerminated,
                  CFEqual(window, context.window), CFEqual(area, context.area),
                  path.count == context.path.count,
                  zip(path, context.path).allSatisfy({ CFEqual($0.0, $0.1) }) else {
                return reject(.contextChanged)
            }
        }
        guard let focused = element(value(AXUIElementCreateApplication(app.processIdentifier),
                                          kAXFocusedWindowAttribute, deadline)) else {
            return reject(.windowUnavailable)
        }
        guard CFEqual(focused, window) else { return reject(.contextChanged) }
        guard allowed(area, deadline) else { return false }
        guard now < deadline else { return reject(.expired) }
        guard path.count >= 2, CFEqual(path[0], window), CFEqual(path.last!, area) else {
            return reject(.contextChanged)
        }
        for index in 0..<(path.count - 1) {
            guard let current = children(path[index], deadline) else {
                return reject(.treeOrAXReadFailed)
            }
            guard current.contains(where: { CFEqual($0, path[index + 1]) }) else {
                return reject(.contextChanged)
            }
        }
        return true
    }

    private func context(_ deadline: TimeInterval) -> (NSRunningApplication, AXUIElement, AXUIElement, [AXUIElement], [AXUIElement])? {
        guard now < deadline else { return fail(.expired) }
        if document == nil {
            guard authorized, let context = activeContext,
                  sameContext(context.app, context.window, context.area, context.path, min(deadline, context.expiry))
            else { return fail(.contextChanged) }
        }
        guard let app = frontmost() else { return nil }
        let owner = AXUIElementCreateApplication(app.processIdentifier)
        guard let window = element(value(owner, kAXFocusedWindowAttribute, deadline)),
              value(window, kAXRoleAttribute, deadline) as? String == kAXWindowRole else { return fail(.windowUnavailable) }
        var elements = [window]
        let tree = BrowserTree.walk(root: 0) { id in
            let item = elements[id]
            guard let role = self.value(item, kAXRoleAttribute, deadline) as? String else { return nil }
            // Authorise the document before reading any of its descendants.
            if role == "AXWebArea" && !self.allowed(item, deadline) { return nil }
            guard let children = self.children(item, deadline) else { return nil }
            var ids = [Int]()
            for child in children {
                if let existing = elements.firstIndex(where: { CFEqual($0, child) }) {
                    ids.append(existing)
                } else {
                    guard elements.count < 512 else { return nil }
                    ids.append(elements.count)
                    elements.append(child)
                }
            }
            return BrowserTreeNode(role: role, children: ids)
        }
        guard let tree else { return fail(.treeOrAXReadFailed) }
        guard let areaID = BrowserTree.webArea(in: tree) else { return fail(.treeOrAXReadFailed) }
        var pathIDs = [areaID]
        while let child = pathIDs.last, child != 0 {
            guard let parent = tree.first(where: { $0.value.children.contains(child) })?.key else { return fail(.treeOrAXReadFailed) }
            pathIDs.append(parent)
        }
        let path = pathIDs.reversed().map { elements[$0] }
        guard sameContext(app, window, elements[areaID], path, deadline) else { return nil }
        var descendants = [AXUIElement]()
        var pending = [areaID]
        while let id = pending.popLast() {
            descendants.append(elements[id])
            pending.append(contentsOf: tree[id]!.children)
        }
        return (app, window, elements[areaID], descendants, path)
    }

    private func target(_ item: AXUIElement, ref: String, deadline: TimeInterval) -> BrowserTarget? {
        guard value(item, kAXRoleAttribute, deadline) as? String == kAXButtonRole,
              boolean(value(item, kAXEnabledAttribute, deadline)) == true,
              let expanded = boolean(value(item, kAXExpandedAttribute, deadline)),
              budget(item, deadline) else { return nil }
        var rawActions: CFArray?
        let status = AXUIElementCopyActionNames(item, &rawActions)
        if document == nil && status != .success && status != .notImplemented {
            lastFailure = .treeOrAXReadFailed
        }
        guard status == .success,
              let actions = rawActions as? [String], actions.contains(kAXPressAction) else { return nil }
        let title = value(item, kAXTitleAttribute, deadline) as? String
        // A missing title permits description fallback; a failed AX read does not.
        guard lastFailure == nil else { return nil }
        let name = title
            .flatMap { $0.isEmpty ? nil : $0 }
            ?? (value(item, kAXDescriptionAttribute, deadline) as? String)
        guard lastFailure == nil, let name, now < deadline else { return nil }
        return BrowserTarget(ref: ref, name: name, expanded: expanded)
    }

    func read(deadline: TimeInterval) -> [BrowserTarget]? {
        clear()
        lastFailure = nil
        if document == nil {
            guard authorized, !observationConsumed else { return fail(.documentMismatch) }
            observationConsumed = true
        }
        guard let (app, window, area, elements, path) = context(deadline) else { return nil }
        var result = [BrowserTarget]()
        for item in elements {
            guard now < deadline else { return fail(.expired) }
            let ref = UUID().uuidString
            if let entry = target(item, ref: ref, deadline: deadline) {
                result.append(entry)
                targets[ref] = item
                guard result.count <= 16 else { return fail(.targetLimit) }
            }
            guard lastFailure == nil else { return nil }
        }
        guard !result.isEmpty else { return fail(.noTargets) }
        guard sameContext(app, window, area, path, deadline) else { return nil }
        retained = (app, window, area)
        expiry = deadline
        return result
    }

    func current(targetRef: String, deadline: TimeInterval) -> BrowserTarget? {
        lastFailure = nil
        let deadline = min(deadline, expiry)
        guard let (originalApp, originalWindow, originalArea) = retained,
              let item = targets[targetRef] else { return fail(.unknownReason) }
        guard let (app, window, area, elements, path) = context(deadline) else { return nil }
        guard !originalApp.isTerminated, originalApp.isEqual(app),
              CFEqual(originalWindow, window), CFEqual(originalArea, area) else {
            return fail(.contextChanged)
        }
        guard elements.contains(where: { CFEqual($0, item) }) else { return fail(.targetChanged) }
        guard let result = target(item, ref: targetRef, deadline: deadline) else {
            return fail(.unknownReason)
        }
        guard sameContext(app, window, area, path, deadline) else { return nil }
        return result
    }

    func press(targetRef: String) -> Bool {
        guard let item = targets[targetRef], budget(item, expiry) else { return false }
        return AXUIElementPerformAction(item, kAXPressAction as CFString) == .success
    }

    func clear() {
        lastFailure = nil
        retained = nil
        targets = [:]
        expiry = 0
    }
}
