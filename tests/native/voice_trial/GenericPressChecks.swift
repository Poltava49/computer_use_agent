import Foundation

private func identifier() -> String { UUID().uuidString.lowercased() }
private func passive(_ name: String, ref: String = identifier(), visible: Bool = false) -> UIElement {
    UIElement(systemRef: ref, name: name, role: .other,
        state: SystemUIState(enabled: true, visible: visible, payload: .other)!)!
}
private func pressable(_ name: String, ref: String = identifier(), enabled: Bool = true,
                       actions: Set<String> = ["AXPress"]) -> UIElement {
    UIElement(systemRef: ref, name: name, role: .other,
        state: SystemUIBoundary.fallbackState(actions: actions, enabled: enabled,
                                               visible: true, focused: false)!)!
}
private final class Clock: @unchecked Sendable {
    private let lock = NSLock()
    private var value = 100.0
    var now: Double { lock.withLock { value } }
    func advance() { lock.withLock { value = 200 } }
}
private enum Fault: CaseIterable {
    case none, noChange, noAck, contextChange, rolePrepare, roleSend, roleAfter
    case goalRoleAfter, actionsChanged, identityChanged, stateChanged, expired
    case cancelBeforeClaim, cancelVerify, cancelNoAck, cancelNoChange, staleGeneration
}

// Models only owned AX state/identity. Policies and generations are production functions.
// The actual adapter's calls to these same policies require separate source review.
private final class Source: SystemUIAuthorizationSource, @unchecked Sendable {
    var publisher = SystemUIObservationPublisher()!
    let context = identifier(), otherContext = identifier()
    let target: String, goal: String
    let originalNeighbour: UIElement
    let originalRole: String
    var roles: [String: String]
    var items: [UIElement]
    let fault: Fault, absent: Bool
    let clock: Clock
    var granted = false
    var offer: UUID?
    var frames: [String: SystemUIObservation] = [:]
    var frameRoles: [String: [String: String]] = [:]
    var latestObservation: SystemUIObservation?
    var lastReason = "complete"
    var sends = 0, claims = 0
    var cancel: (@MainActor @Sendable () -> Void)?
    init(name: String, rawRole: String, position: Int, fault: Fault, absent: Bool, clock: Clock) {
        let chosen = pressable(name), marker = passive("Итог " + name)
        let neighbour = passive("Сосед Ω", visible: true)
        target = chosen.ref; goal = marker.ref; originalNeighbour = neighbour
        originalRole = rawRole
        roles = [chosen.ref: rawRole, marker.ref: "AXSyntheticResult", neighbour.ref: "AXSyntheticNeighbour"]
        items = position == 0 ? [chosen, marker, neighbour] : [neighbour, marker, chosen]
        self.fault = fault; self.absent = absent; self.clock = clock
    }
    func offerWindow(deadline: TimeInterval) -> SystemUIWindowOffer? {
        let token = UUID(); offer = token
        return SystemUIWindowOffer(token: token, application: "Synthetic", title: "Synthetic")
    }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval, deadline: TimeInterval) -> Bool {
        guard offer == token else { return false }
        offer = nil; granted = true; publisher.advanceForAuthorization(); return true
    }
    func revoke() {
        granted = false; offer = nil; frames.removeAll(); frameRoles.removeAll(); latestObservation = nil
        publisher.advanceForRevocation()
    }
    func observe(deadline: TimeInterval) -> SystemUIObservation? {
        guard granted else { return nil }
        let ui = UIObservation(systemSnapshotID: identifier(), elements: items)!
        let contextRef = fault == .contextChange && sends > 0 ? otherContext : context
        guard let value = publisher.make(ui: ui, contextRef: contextRef,
            capturedAt: clock.now, expiresAt: clock.now + 2, now: { self.clock.now }, deadline: deadline)
        else { return nil }
        frames[value.snapshotID] = value; frameRoles[value.snapshotID] = roles
        latestObservation = value; return value
    }
    private func sameRoles(_ snapshot: String, refs: [String]) -> Bool {
        guard let previous = frameRoles[snapshot] else { return false }
        for ref in refs {
            if let fresh = roles[ref], let old = previous[ref],
               !SystemUIBoundary.sameRole(old, fresh) { return false }
        }
        return true
    }
    func prepare(plan: SystemUIPlan, from: SystemUIObservation, deadline: TimeInterval) -> SystemUIPrepared? {
        if fault == .rolePrepare { roles[target] = originalRole + "Changed" }
        guard granted, frames[from.snapshotID] == from, from.elements == items,
              sameRoles(from.snapshotID, refs: [plan.action.targetRef, plan.postcondition.targetRef]),
              let fresh = observe(deadline: deadline),
              let mapped = SystemUIPlan(snapshotID: fresh.snapshotID, contextRef: fresh.contextRef,
                                        action: plan.action, postcondition: plan.postcondition)
        else { return nil }
        return SystemUIPrepared(observation: fresh, plan: mapped, leaseDeadline: from.capturedAt + 60)
    }
    func read(_ binding: UIBinding, deadline: TimeInterval) -> UIActionRead {
        guard granted, binding.contextRef == context, frames[binding.snapshotID] != nil,
              let index = items.firstIndex(where: { $0.ref == binding.original.ref }) else { return .stale }
        if fault == .identityChanged { return .stale }
        if fault == .actionsChanged {
            items[index] = pressable(items[index].name, ref: target, actions: [])
        }
        if fault == .stateChanged { items[index] = pressable(items[index].name, ref: target, enabled: false) }
        return .observed(items[index])
    }
    private func stop() { DispatchQueue.main.sync { MainActor.assumeIsolated { cancel?() } } }
    func send(_ confirmed: UIConfirmedAction, claim: @Sendable () -> Bool) -> UIActionAttempt {
        if fault == .roleSend { roles[target] = originalRole + "Changed" }
        guard granted, case .system(.press(let ref)) = confirmed.action,
              let index = items.firstIndex(where: { $0.ref == ref }),
              items[index] == confirmed.binding.original,
              sameRoles(confirmed.binding.snapshotID, refs: [target, goal]) else { return .notSent }
        if fault == .cancelBeforeClaim { stop() }
        if fault == .expired { clock.advance() }
        guard claim() else { return .notSent }
        claims += 1; sends += 1
        if fault != .noChange && fault != .cancelNoChange {
            if let goalIndex = items.firstIndex(where: { $0.ref == goal }) {
                items[goalIndex] = passive(items[goalIndex].name, ref: goal, visible: true)
            }
            if absent { items.removeAll(where: { $0.ref == target }); roles.removeValue(forKey: target) }
        }
        if fault == .roleAfter { roles[target] = originalRole + "Changed" }
        if fault == .goalRoleAfter { roles[goal] = "AXChangedResult" }
        if fault == .cancelNoAck || fault == .cancelNoChange { stop() }
        return .attempted(ack: fault != .noAck && fault != .cancelNoAck)
    }
    func verify(_ confirmed: UIConfirmedAction, deadline: TimeInterval) -> Bool? {
        if fault == .cancelVerify { stop(); return nil }
        guard let condition = confirmed.postcondition.system,
              let old = frames[confirmed.binding.snapshotID],
              sameRoles(old.snapshotID, refs: [target, condition.targetRef]) else { return nil }
        let result = verify(condition, from: old, deadline: deadline)
        if fault == .staleGeneration, let fresh = latestObservation {
            // Controller compares against the planning observation, not the later prepare frame.
            let originalGeneration = frames.values.map(\.generation).min()!
            latestObservation = SystemUIObservation(ui: fresh.ui, contextRef: fresh.contextRef,
                generation: originalGeneration, capturedAt: fresh.capturedAt, expiresAt: fresh.expiresAt)
        }
        return result
    }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) -> Bool? {
        guard granted, frames[from.snapshotID] == from,
              sameRoles(from.snapshotID, refs: [condition.targetRef]),
              let fresh = observe(deadline: deadline) else { return nil }
        return condition.matches(fresh.elements.first { $0.ref == condition.targetRef })
    }
}

@MainActor private final class Scheduler: ComputerDeadlineScheduling {
    final class Token: ComputerDeadlineToken { func cancel() {} }
    func schedule(at deadline: TimeInterval, _ action: @escaping @MainActor () -> Void)
        -> any ComputerDeadlineToken { Token() }
}
@MainActor private final class Presenter: ComputerUsePresenting {
    var grant: (() -> Void)?, confirm: (() -> Void)?
    var statuses: [String] = []
    func consent(_ offer: SystemUIWindowOffer, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) { grant = { completion(offer.token) } }
    func request(_ proposal: UIProposal, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) { confirm = { completion(proposal.token) } }
    func cancel() {} // Deliberately retain late callbacks to check one-shot ownership.
    func status(_ text: String) { statuses.append(text) }
}
@MainActor private final class Planner: ComputerPlanningPort {
    var busy = false, hold = false, falseComplete = false
    var late: (() -> Void)?
    var calls: [ComputerPlannerInput] = []
    let goal: String, target: String, absent: Bool
    init(goal: String, target: String, absent: Bool) { self.goal = goal; self.target = target; self.absent = absent }
    func stop(onIdle: @escaping @MainActor () -> Void) { busy = false; onIdle() }
    func start(_ input: ComputerPlannerInput,
               completion: @escaping @MainActor (Result<Data, ComputerPlannerFailure>) -> Void) {
        calls.append(input)
        let frame = input.observation
        let marker = frame.elements.first { $0.ref == goal }!
        let condition = SystemUIPostcondition.visible(targetRef: goal)
        let decision: [String: Any]
        if condition.matches(marker) == true {
            let result = falseComplete ? SystemUIPostcondition.absent(targetRef: goal) : condition
            decision = ["kind": "complete", "postcondition": result.object]
        } else {
            let next = absent ? SystemUIPostcondition.absent(targetRef: target) : condition
            decision = ["kind": "propose", "action": SystemUIAction.press(targetRef: target).object,
                        "postcondition": next.object]
        }
        let bytes = try! JSONSerialization.data(withJSONObject: ["schema_version": 1,
            "task_id": input.taskID, "snapshot_id": frame.snapshotID,
            "context_ref": frame.contextRef, "generation": frame.generation, "decision": decision])
        if hold { busy = true; late = { completion(.success(bytes)) } }
        else { completion(.success(bytes)) }
    }
}
@MainActor private final class ResultBox { var result: ComputerTaskResult? }
@MainActor private final class Session {
    let clock = Clock(), scheduler = Scheduler(), presenter = Presenter()
    let source: Source, executor: SystemUIExecutor, planner: Planner
    let result = ResultBox()
    let name: String
    let controller: VoiceComputerController
    let coordinator: ComputerUseCoordinator
    init(name: String = "Архив β", rawRole: String = "AXSyntheticLink", position: Int = 0,
         fault: Fault = .none, absent: Bool = false) {
        self.name = name
        source = Source(name: name, rawRole: rawRole, position: position, fault: fault, absent: absent, clock: clock)
        executor = SystemUIExecutor(source: source, now: { [clock] in clock.now })
        planner = Planner(goal: source.goal, target: source.target, absent: absent)
        controller = VoiceComputerController(port: executor, planner: planner, confirmation: presenter,
            authorized: { true }, now: { [clock] in clock.now }, scheduler: scheduler)
        coordinator = ComputerUseCoordinator(controller: controller, indicator: { _ in },
            completed: { [result] in result.result = $0 }, rejected: { fatalError("valid phrase rejected") })
        source.cancel = { [weak controller] in controller?.cancel() }
    }
    func wait(_ condition: () -> Bool) async -> Bool {
        for _ in 0..<100000 {
            if condition() { return true }
            await Task.yield()
        }
        return condition()
    }
    func begin() async -> Bool {
        guard let offer = await executor.offerWindow(deadline: 103),
              await executor.authorizeWindow(offer.token, taskDeadline: 160, deadline: 103) else { return false }
        coordinator.final("Саманта, нажми \(name)")
        return true
    }
}

@main @MainActor private struct GenericPressChecks {
    static var failures: [String] = []
    static func check(_ condition: Bool, _ label: String) {
        if !condition { failures.append(label); print("FAIL \(label)") }
    }
    static func contracts() {
        for enabled in [true, false] {
            for support: Set<UICapability> in [[], [.press]] {
                let state = SystemUIState(enabled: enabled, payload: .pressable, support: support)!
                check(state.capabilities == (enabled ? support : []), "enabled_capabilities")
                check(state.kind == "pressable", "kind")
                check(Set(state.object.keys) == ["kind", "enabled", "visible", "focused", "payload"], "closed_state")
                check((state.object["payload"] as? [String: Any])?.isEmpty == true, "empty_payload")
                check(UIElement(systemRef: identifier(), name: "新 Ω", role: .other, state: state) != nil, "other_pair")
                for role: UIRole in [.button, .checkbox, .text, .textField, .textArea, .scrollArea] {
                    check(UIElement(systemRef: identifier(), name: "new", role: role, state: state) == nil, "invalid_role")
                }
            }
            for capability: UICapability in [.key, .scroll, .replaceText, .expand, .setChecked] {
                check(SystemUIState(enabled: enabled, payload: .pressable, support: [capability]) == nil, "invalid_support")
            }
        }
        check(SystemUIState(enabled: true, payload: .other, support: [.press]) == nil, "old_other_stays_closed")
        let target = pressable("new"), goal = passive("goal")
        let checkbox = UIElement(systemRef: identifier(), name: "check", role: .checkbox,
            state: SystemUIState(enabled: true, payload: .checkbox(checked: false), support: [.press])!)!
        let button = UIElement(systemRef: identifier(), name: "button", role: .button,
            state: SystemUIState(enabled: true, payload: .button(expanded: false), support: [.press])!)!
        let frame = SystemUIObservation(ui: UIObservation(systemSnapshotID: identifier(),
            elements: [target, goal, checkbox, button])!, contextRef: identifier(), generation: 1,
            capturedAt: 100, expiresAt: 102)!
        for condition: SystemUIPostcondition in [.checked(targetRef: checkbox.ref, desired: true),
            .expanded(targetRef: button.ref, desired: true)] {
            let plan = SystemUIPlan(snapshotID: frame.snapshotID, contextRef: frame.contextRef,
                action: .press(targetRef: target.ref), postcondition: condition)!
            check(!plan.valid(in: frame), "cross_goal_state_not_allowed")
        }
        let visible = SystemUIPlan(snapshotID: frame.snapshotID, contextRef: frame.contextRef,
            action: .press(targetRef: target.ref), postcondition: .visible(targetRef: goal.ref))!
        check(visible.valid(in: frame), "visible_allowed")
        check(SystemUIPlan(snapshotID: frame.snapshotID, contextRef: frame.contextRef,
            action: .press(targetRef: target.ref), postcondition: .focusIs(targetRef: goal.ref)) == nil, "focus_not_added")
        let expanded = SystemUIPlan(snapshotID: frame.snapshotID, contextRef: frame.contextRef,
            action: .press(targetRef: button.ref), postcondition: .expanded(targetRef: button.ref, desired: true))!
        check(expanded.valid(in: frame), "old_button_plan_retained")
        var object = SystemUIAction.press(targetRef: target.ref).object
        object["unexpected"] = true
        check(SystemUIAction.parse(object) == nil, "closed_action_parser")
        check(SystemUIAction.parse(["kind": "press", "target_ref": "made-up"]) == nil, "invalid_ref")
        let already = SystemUIPlan(snapshotID: frame.snapshotID, contextRef: frame.contextRef,
            action: .press(targetRef: target.ref), postcondition: .visible(targetRef: target.ref))!
        check(!already.valid(in: frame), "already_true_not_effect")
    }
    static func mapping() {
        for enabled in [true, false] {
            for actions: Set<String> in [[], ["AXPress"], ["AXPress "] , ["AXPress", "AXOther"]] {
                let state = SystemUIBoundary.fallbackState(actions: actions, enabled: enabled,
                    visible: nil, focused: nil)!
                let press = actions.contains("AXPress")
                check(state.kind == (press ? "pressable" : "other"), "exact_action_kind")
                check(state.capabilities == (enabled && press ? [.press] : []), "exact_action_capability")
            }
        }
        check(SystemUIBoundary.sameRole("AXNovel α", "AXNovel α"), "same_raw_role")
        check(!SystemUIBoundary.sameRole("AXNovel α", "AXNovel β"), "different_raw_role")
    }
    static func composition() async {
        for (role, name) in [("AXSyntheticLink", "Архив β"), ("AXFutureControl", "Панель 新")] {
            for position in 0...1 {
                for absent in [false, true] {
                    let s = Session(name: name, rawRole: role, position: position, absent: absent)
                    check(await s.begin(), "begin")
                    guard await s.wait({ s.presenter.confirm != nil }) else { check(false, "confirmation"); continue }
                    s.presenter.confirm?(); s.presenter.confirm?()
                    check(await s.wait({ s.result.result != nil }), "finished")
                    check(s.result.result?.status == .succeeded && s.result.result?.effect == .verified, "actual_verified_complete")
                    check(s.source.sends == 1 && s.source.claims == 1 && s.planner.calls.count == 2, "one_send_two_plans")
                    check(s.source.items.contains(s.source.originalNeighbour), "neighbour_unchanged")
                }
            }
        }
    }
    static func rolesAndFaults() async {
        let before: Set<Fault> = [.rolePrepare, .roleSend, .actionsChanged, .identityChanged,
                                  .stateChanged, .expired, .cancelBeforeClaim]
        for fault in Fault.allCases where fault != .none {
            let s = Session(fault: fault)
            check(await s.begin(), "fault_begin")
            if fault == .rolePrepare {
                check(await s.wait({ s.result.result != nil }), "prepare_refusal_finished")
            } else {
                guard await s.wait({ s.presenter.confirm != nil }) else { check(false, "fault_confirmation"); continue }
                s.presenter.confirm?()
                check(await s.wait({ s.result.result != nil }), "fault_finished")
            }
            let label = String(describing: fault)
            print("case=\(label) status=\(s.result.result?.status.rawValue ?? "missing") sends=\(s.source.sends)")
            check(s.result.result?.status != .succeeded, "fault_no_success_\(label)")
            check(s.source.sends == (before.contains(fault) ? 0 : 1), "fault_send_bound_\(label)")
            if !before.contains(fault) {
                check(s.result.result?.effect == .unknown, "post_effect_unknown_\(label)")
            }
            let sends = s.source.sends
            s.presenter.confirm?(); await Task.yield()
            check(s.source.sends == sends, "no_retry_late_confirm_\(label)")
        }
        let falseComplete = Session()
        falseComplete.planner.falseComplete = true
        check(await falseComplete.begin(), "false_complete_begin")
        guard await falseComplete.wait({ falseComplete.presenter.confirm != nil }) else { check(false, "false_complete_confirmation"); return }
        falseComplete.presenter.confirm?()
        check(await falseComplete.wait({ falseComplete.result.result != nil }), "false_complete_finished")
        check(falseComplete.result.result?.status == .failed && falseComplete.source.sends == 1,
              "false_complete_not_success")
        let late = Session(); late.planner.hold = true
        check(await late.begin(), "late_begin")
        check(await late.wait({ late.planner.late != nil }), "late_pending")
        late.controller.cancel()
        check(await late.wait({ late.result.result != nil }), "late_cancelled")
        late.planner.late?(); await Task.yield()
        check(late.source.sends == 0 && late.presenter.confirm == nil, "late_callback_no_send")
    }
    static func main() async {
        contracts(); mapping()
        await composition(); await rolesAndFaults()
        print("GenericPressChecks failures=\(failures.count)")
        if !failures.isEmpty { exit(1) }
    }
}
