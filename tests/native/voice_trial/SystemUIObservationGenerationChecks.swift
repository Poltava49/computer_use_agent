import Foundation

private func identifier() -> String { UUID().uuidString.lowercased() }
private let maximum = 9007199254740991
private func button(_ name: String, ref: String = identifier(), expanded: Bool = false) -> UIElement {
    UIElement(systemRef: ref, name: name, role: .button,
        state: SystemUIState(enabled: true, visible: true,
                             payload: .button(expanded: expanded), support: [.press])!)!
}
private func ui(_ items: [UIElement] = []) -> UIObservation {
    UIObservation(systemSnapshotID: identifier(), elements: items)!
}
private final class Clock: @unchecked Sendable {
    private let lock = NSLock()
    private var value = 100.0
    var now: Double { lock.withLock { value } }
}
private enum Fault { case none, noChange, noAck, contextChange, cancelOnVerify, cancelBeforeClaim, overflow }

// Only the executor's serial worker accesses this source while a task is active.
// This models native state/identity; observation versions come only from production.
private final class Source: SystemUIAuthorizationSource, @unchecked Sendable {
    var publisher = SystemUIObservationPublisher()!
    let context = identifier(), otherContext = identifier()
    let target: String
    let originalNeighbour: UIElement
    var items: [UIElement]
    let fault: Fault
    let clock: Clock
    var granted = false
    var offer: UUID?
    var frames: [String: SystemUIObservation] = [:]
    var latestObservation: SystemUIObservation?
    var verifiedObservation: SystemUIObservation?
    var lastReason = "complete"
    var sends = 0, captures = 0, claims = 0
    var cancel: (@MainActor @Sendable () -> Void)?
    init(name: String, position: Int, fault: Fault, clock: Clock) {
        let chosen = button(name), neighbour = button("Соседний пункт")
        target = chosen.ref; originalNeighbour = neighbour
        items = position == 0 ? [chosen, neighbour] : [neighbour, chosen]
        self.fault = fault; self.clock = clock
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
        granted = false; offer = nil; frames.removeAll(); latestObservation = nil
        publisher.advanceForRevocation()
    }
    func observe(deadline: TimeInterval) -> SystemUIObservation? {
        guard granted else { return nil }
        captures += 1
        let contextRef = fault == .contextChange && sends > 0 ? otherContext : context
        guard let value = publisher.make(ui: ui(items), contextRef: contextRef,
            capturedAt: clock.now, expiresAt: clock.now + 2, now: { self.clock.now }, deadline: deadline)
        else { return nil }
        frames[value.snapshotID] = value; latestObservation = value
        return value
    }
    func prepare(plan: SystemUIPlan, from: SystemUIObservation, deadline: TimeInterval) -> SystemUIPrepared? {
        guard granted, frames[from.snapshotID] == from, from.elements == items,
              let fresh = observe(deadline: deadline),
              let mapped = SystemUIPlan(snapshotID: fresh.snapshotID, contextRef: fresh.contextRef,
                                        action: plan.action, postcondition: plan.postcondition)
        else { return nil }
        return SystemUIPrepared(observation: fresh, plan: mapped, leaseDeadline: from.capturedAt + 60)
    }
    func read(_ binding: UIBinding, deadline: TimeInterval) -> UIActionRead {
        guard granted, binding.contextRef == context,
              frames[binding.snapshotID] != nil,
              let target = items.first(where: { $0.ref == binding.original.ref }) else { return .stale }
        return .observed(target)
    }
    func send(_ confirmed: UIConfirmedAction, claim: @Sendable () -> Bool) -> UIActionAttempt {
        guard granted, case .system(.press(let ref)) = confirmed.action,
              let index = items.firstIndex(where: { $0.ref == ref }),
              items[index] == confirmed.binding.original else { return .notSent }
        if fault == .cancelBeforeClaim {
            DispatchQueue.main.sync { MainActor.assumeIsolated { cancel?() } }
        }
        guard claim() else { return .notSent }
        claims += 1; sends += 1
        if fault != .noChange { items[index] = button(items[index].name, ref: ref, expanded: true) }
        return .attempted(ack: fault != .noAck)
    }
    func verify(_ confirmed: UIConfirmedAction, deadline: TimeInterval) -> Bool? {
        if fault == .cancelOnVerify {
            DispatchQueue.main.sync { MainActor.assumeIsolated { cancel?() } }
            return nil
        }
        if fault == .overflow { publisher = SystemUIObservationPublisher(generation: maximum)! }
        guard let condition = confirmed.postcondition.system else { return nil }
        let result = verify(condition, from: frames[confirmed.binding.snapshotID]!, deadline: deadline)
        verifiedObservation = latestObservation
        return result
    }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) -> Bool? {
        guard granted, frames[from.snapshotID] == from,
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
    func cancel() {} // Retain stale callbacks to exercise one-shot ownership.
    func status(_ text: String) { statuses.append(text) }
}
@MainActor private final class Planner: ComputerPlanningPort {
    var busy = false, hold = false, falseComplete = false
    var late: (() -> Void)?
    var calls: [ComputerPlannerInput] = []
    func stop(onIdle: @escaping @MainActor () -> Void) { busy = false; onIdle() }
    func start(_ input: ComputerPlannerInput,
               completion: @escaping @MainActor (Result<Data, ComputerPlannerFailure>) -> Void) {
        calls.append(input)
        let frame = input.observation
        let hits = frame.elements.filter { input.request.contains($0.name) }
        precondition(hits.count == 1)
        let target = hits[0], goal = SystemUIPostcondition.expanded(targetRef: target.ref, desired: true)
        let decision: [String: Any]
        if goal.matches(target) == true {
            let final = falseComplete ? SystemUIPostcondition.expanded(targetRef: target.ref, desired: false) : goal
            decision = ["kind": "complete", "postcondition": final.object]
        } else {
            decision = ["kind": "propose", "action": SystemUIAction.press(targetRef: target.ref).object,
                        "postcondition": goal.object]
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
    let clock = Clock(), scheduler = Scheduler(), presenter = Presenter(), planner = Planner()
    let source: Source, executor: SystemUIExecutor
    let result = ResultBox()
    let name: String
    var owner: ComputerUseOwner?
    var controller: VoiceComputerController?
    var coordinator: ComputerUseCoordinator?
    init(name: String = "Архив Ω", position: Int = 0, fault: Fault = .none, ownerMode: Bool = false) {
        self.name = name
        source = Source(name: name, position: position, fault: fault, clock: clock)
        executor = SystemUIExecutor(source: source, now: { [clock] in clock.now })
        if ownerMode {
            owner = ComputerUseOwner.compose(execution: executor, grant: executor,
                planner: planner, presenter: presenter, now: { [clock] in clock.now }, scheduler: scheduler)
            source.cancel = { [weak owner] in owner?.stop() }
        } else {
            let control = VoiceComputerController(port: executor, planner: planner,
                confirmation: presenter, authorized: { true }, now: { [clock] in clock.now }, scheduler: scheduler)
            controller = control
            coordinator = ComputerUseCoordinator(controller: control, indicator: { _ in },
                completed: { [result] in result.result = $0 }, rejected: { fatalError("valid phrase rejected") })
            source.cancel = { [weak control] in control?.cancel() }
        }
    }
    func wait(_ condition: () -> Bool) async -> Bool {
        for _ in 0..<100000 {
            if condition() { return true }
            await Task.yield()
        }
        return condition()
    }
    func begin() async -> Bool {
        if let owner {
            owner.final("Саманта, раскрой \(name)")
            guard await wait({ presenter.grant != nil }) else { return false }
            presenter.grant?(); presenter.grant?()
        } else {
            guard let offer = await executor.offerWindow(deadline: 103),
                  await executor.authorizeWindow(offer.token, taskDeadline: 160, deadline: 103) else { return false }
            coordinator!.final("Саманта, раскрой \(name)")
        }
        return true
    }
    func finished() async -> Bool {
        if let owner { return await wait { !owner.busy } }
        return await wait { result.result != nil }
    }
}

@main @MainActor private struct SystemUIObservationGenerationChecks {
    static var failures: [String] = []
    static func check(_ condition: Bool, _ label: String) {
        if !condition { failures.append(label); print("FAIL \(label)") }
    }
    static func publisherChecks() {
        let ref = identifier()
        var publisher = SystemUIObservationPublisher()!
        publisher.advanceForAuthorization()
        let a = publisher.make(ui: ui(), contextRef: ref, capturedAt: 100, expiresAt: 102,
                               now: { 100 }, deadline: 103)!
        let b = publisher.make(ui: ui(), contextRef: ref, capturedAt: 100, expiresAt: 102,
                               now: { 100 }, deadline: 103)!
        print("case=publisher old=\(a.generation) new=\(b.generation)")
        check(b.generation > a.generation, "test_publisher_monotonic")
        check(a.snapshotID != b.snapshotID && a.contextRef == b.contextRef, "snapshot_and_grant")
        check(SystemUIObservationPublisher(generation: -1) == nil &&
              SystemUIObservationPublisher(generation: maximum + 1) == nil, "invalid_seed")
        let before = publisher.generation
        var reads = 0
        let invalid = publisher.make(ui: ui(), contextRef: "bad", capturedAt: 100, expiresAt: 102,
            now: { reads += 1; return 100 }, deadline: 103)
        check(invalid == nil && reads == 0 && publisher.generation == before, "invalid_dto_short_circuit")
        for (values, deadline, expectedReads) in [([102.0], 103.0, 1), ([100.0, 101.0], 101.0, 2),
                                                ([Double.nan], 103.0, 1), ([100.0, Double.infinity], 103.0, 2)] {
            reads = 0
            let rejected = publisher.make(ui: ui(), contextRef: ref, capturedAt: 100, expiresAt: 102,
                now: { defer { reads += 1 }; return values[min(reads, values.count - 1)] }, deadline: deadline)
            check(rejected == nil && reads == expectedReads && publisher.generation == before,
                  "failed_make_clock_sequence_\(expectedReads)")
        }
        var edge = SystemUIObservationPublisher(generation: maximum - 1)!
        let last = edge.make(ui: ui(), contextRef: ref, capturedAt: 100, expiresAt: 102,
                             now: { 100 }, deadline: 103)
        check(last?.generation == maximum, "last_generation_inclusive")
        let exhausted = edge.make(ui: ui(), contextRef: ref, capturedAt: 100, expiresAt: 102,
                                  now: { 100 }, deadline: 103)
        check(exhausted == nil && edge.generation == maximum, "generation_exhaustion_no_reset")
        edge.advanceForRevocation()
        check(edge.generation == maximum, "revocation_after_last_generation")
        var exhaustedGrant = SystemUIObservationPublisher(generation: maximum)!
        exhaustedGrant.advanceForAuthorization()
        exhaustedGrant.advanceForRevocation()
        check(exhaustedGrant.generation == maximum, "bounded_authorization_revocation")
    }
    static func controllerCheck() async {
        let s = Session()
        check(await s.begin(), "controller_begin")
        guard await s.wait({ s.presenter.confirm != nil }) else { check(false, "controller_confirmation"); return }
        s.presenter.confirm?(); s.presenter.confirm?()
        check(await s.finished(), "controller_finished")
        guard let r = s.result.result else { return }
        print("case=controller status=\(r.status.rawValue) reason=\(r.reason.rawValue) sends=\(s.source.sends) plans=\(s.planner.calls.count)")
        check(r.status == .succeeded && r.effect == .verified, "test_controller_continuation")
        check(s.source.sends == 1 && s.source.claims == 1, "single_original_claim")
        check(s.planner.calls.count == 2 && s.source.captures == 4, "no_extra_observe")
        if s.planner.calls.count == 2 {
            check(s.planner.calls[1].observation == s.source.verifiedObservation, "exact_executor_observation")
        }
    }
    static func ownerChecks() async {
        for name in ["Архив Ω", "Панель Ж"] {
            for position in 0...1 {
                let s = Session(name: name, position: position, ownerMode: true)
                check(await s.begin(), "owner_begin")
                guard await s.wait({ s.presenter.confirm != nil }) else { check(false, "owner_confirmation"); continue }
                s.presenter.confirm?(); s.presenter.confirm?()
                check(await s.finished(), "owner_finished")
                check(s.presenter.statuses.last == "Готово. Результат проверен.", "unseen_name_position_\(position)")
                check(s.source.sends == 1 && s.source.claims == 1 && s.planner.calls.count == 2, "owner_trace")
                check(s.source.items.contains(s.source.originalNeighbour), "neighbour_unchanged")
            }
        }
    }
    static func faultChecks() async {
        for fault in [Fault.noChange, .noAck, .contextChange, .cancelOnVerify, .cancelBeforeClaim, .overflow] {
            let s = Session(fault: fault)
            check(await s.begin(), "fault_begin")
            guard await s.wait({ s.presenter.confirm != nil }) else { check(false, "fault_confirmation"); continue }
            s.presenter.confirm?()
            check(await s.finished(), "fault_finished")
            let label = String(describing: fault)
            print("case=fault name=\(label) status=\(s.result.result?.status.rawValue ?? "missing") sends=\(s.source.sends)")
            check(s.result.result?.status != .succeeded, "fault_not_succeeded_\(label)")
            if fault == .cancelBeforeClaim {
                check(s.result.result?.status == .cancelled && s.result.result?.effect == ComputerTaskEffect.none,
                      "cancel_before_claim_none")
            } else {
                check(s.result.result?.status == .unknown && s.result.result?.effect == .unknown,
                      "unknown_effect_\(label)")
            }
            check(s.source.sends == (fault == .cancelBeforeClaim ? 0 : 1), "fault_no_retry")
            let sends = s.source.sends
            s.presenter.confirm?()
            await Task.yield()
            check(s.source.sends == sends, "late_confirmation_no_send")
        }
        let falseComplete = Session()
        falseComplete.planner.falseComplete = true
        check(await falseComplete.begin(), "false_complete_begin")
        guard await falseComplete.wait({ falseComplete.presenter.confirm != nil }) else { check(false, "false_complete_confirmation"); return }
        falseComplete.presenter.confirm?()
        check(await falseComplete.finished(), "false_complete_finished")
        check(falseComplete.result.result?.status == .failed &&
              falseComplete.result.result?.reason == .postconditionFalse &&
              falseComplete.source.sends == 1 && falseComplete.planner.calls.count == 2,
              "fresh_generation_not_success")
        let late = Session()
        late.planner.hold = true
        check(await late.begin(), "late_model_begin")
        check(await late.wait({ late.planner.late != nil }), "late_model_pending")
        late.controller!.cancel()
        check(await late.finished(), "late_model_cancelled")
        late.planner.late?(); await Task.yield()
        check(late.source.sends == 0 && late.presenter.confirm == nil &&
              late.result.result?.status == .cancelled, "late_model_no_send")
    }
    static func main() async {
        publisherChecks()
        await controllerCheck()
        await ownerChecks()
        await faultChecks()
        print("SystemUIObservationGenerationChecks failures=\(failures.count)")
        if !failures.isEmpty { exit(1) }
    }
}
