import Foundation

private func identifier() -> String { UUID().uuidString.lowercased() }
@MainActor private final class Clock { var time: TimeInterval = 10 }
@MainActor private final class Scheduler: ComputerDeadlineScheduling {
    final class Token: ComputerDeadlineToken {
        var cancelled = false
        func cancel() { cancelled = true }
    }
    var items: [(TimeInterval, Token, @MainActor () -> Void)] = []
    func schedule(at deadline: TimeInterval, _ action: @escaping @MainActor () -> Void)
        -> any ComputerDeadlineToken {
        let token = Token(); items.append((deadline, token, action)); return token
    }
    func fire(_ time: TimeInterval) {
        let due = items.filter { $0.0 <= time && !$0.1.cancelled }
        for item in due { item.1.cancel(); item.2() }
    }
}
@MainActor private final class Store: SystemUIExecutionPort {
    let clock: Clock
    let context = identifier()
    let button = identifier(), text = identifier(), scroll = identifier()
    var expanded = false, value = "", visible = false
    var generation = 0, observes = 0, sends = 0, verifies = 0, prepares = 0
    var failPrepareAt: Int?
    var drift = false, reversed = false
    var names = ["Новый раздел", "Новая заметка", "Новый список"]
    var prepareTime: TimeInterval = 0, executeTime: TimeInterval = 0
    var verifyResult: Bool? = true
    var failExecute = false, locked = false
    var executionDeadline: TimeInterval?
    var gate: ActionPermit?
    var events: [String] = []
    init(_ clock: Clock) { self.clock = clock }
    func snapshot() -> SystemUIObservation {
        var elements = [
            UIElement(systemRef: button, name: names[0], role: .button,
                state: SystemUIState(enabled: true, visible: true,
                    payload: .button(expanded: expanded), support: [.press])!)!,
            UIElement(systemRef: text, name: names[1], role: .textField,
                state: SystemUIState(enabled: true, visible: true,
                    payload: .text(writable: true, protected: false, value: value), support: [.replaceText])!)!,
            UIElement(systemRef: scroll, name: names[2], role: .scrollArea,
                state: SystemUIState(enabled: true, visible: visible,
                    payload: .scroll(vertical: true, horizontal: false), support: [.scroll])!)!]
        if reversed { elements.reverse() }
        return SystemUIObservation(ui: UIObservation(systemSnapshotID: identifier(), elements: elements)!,
            contextRef: drift && generation > 0 ? identifier() : context, generation: generation, capturedAt: clock.time, expiresAt: clock.time + 2)!
    }
    func observe(deadline: TimeInterval) async -> SystemUIObservation? {
        observes += 1; events.append("observe"); return snapshot()
    }
    func prepare(_ plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) async -> UIProposal? {
        events.append("prepare"); clock.time += prepareTime; prepares += 1
        if prepares == failPrepareAt { return nil }
        let permit = ActionPermit(); gate = permit
        return UIProposal(observation: from, plan: plan, deadline: from.capturedAt + 60, permit: permit)
    }
    func execute(_ confirmed: UIConfirmedAction, deadline: TimeInterval) async -> SystemUIExecution {
        events.append("execute"); executionDeadline = deadline
        guard let gate, confirmed.sharesPermit(gate), gate.claim(before: deadline, now: { clock.time }) else {
            return SystemUIExecution(status: .rejected, effect: .notSent, reason: "stale", observation: nil)
        }
        sends += 1
        if failExecute {
            locked = true
            return SystemUIExecution(status: .unknown, effect: .attempted, reason: "mismatch", observation: nil)
        }
        guard case .system(let action) = confirmed.action else { fatalError() }
        switch action {
        case .press: expanded = !expanded
        case .replaceText(_, let text): value = text
        case .scroll: visible = true
        case .key: fatalError()
        }
        clock.time += executeTime; generation += 1; self.gate = nil
        let observation = snapshot()
        guard let predicate = confirmed.postcondition.system,
              predicate.matches(observation.elements.first { $0.ref == predicate.targetRef }) == true else { fatalError() }
        return SystemUIExecution(status: .verified, effect: .attempted, reason: "complete", observation: observation)
    }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) async -> Bool? {
        verifies += 1; events.append("verify")
        if verifyResult != true { return verifyResult }
        return condition.matches(snapshot().elements.first { $0.ref == condition.targetRef })
    }
    func cancel() { if gate?.cancel() == true { locked = true } }
    func revoke() async { gate = nil }
}
@MainActor private final class Planner: ComputerPlanningPort {
    var busy = false, calls = 0, hold = false, mutate: ((Data) -> Data)?
    var pending: (@MainActor (Result<Data, ComputerPlannerFailure>) -> Void)?
    var script: [([String: Any])] = []
    func start(_ input: ComputerPlannerInput,
               completion: @escaping @MainActor (Result<Data, ComputerPlannerFailure>) -> Void) {
        calls += 1; busy = true
        if hold { pending = completion; return }
        precondition(!script.isEmpty)
        let data = wire(input, script.removeFirst())
        busy = false; completion(.success(mutate?(data) ?? data))
    }
    func stop(onIdle: @escaping @MainActor () -> Void) { /* quarantine: no idle or completion */ }
}
@MainActor private final class Confirmation: ComputerConfirmationPort {
    let clock: Clock
    var delay: TimeInterval = 0, afterReply: TimeInterval = 0, hold = false, wrong = false
    var requests = 0
    var pending: (@MainActor (UUID?) -> Void)?
    init(_ clock: Clock) { self.clock = clock }
    func request(_ proposal: UIProposal, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        requests += 1; clock.time += delay
        if hold { pending = completion; return }
        completion(wrong ? UUID() : proposal.token)
        clock.time += afterReply
        completion(proposal.token) // Duplicate callback cannot cause a second dispatch.
    }
    func cancel() {}
}
private func wire(_ input: ComputerPlannerInput, _ decision: [String: Any]) -> Data {
    try! JSONSerialization.data(withJSONObject: ["schema_version": 1,
        "task_id": input.taskID, "snapshot_id": input.observation.snapshotID,
        "context_ref": input.observation.contextRef, "generation": input.observation.generation,
        "decision": decision], options: [.sortedKeys])
}
private func complete(_ condition: SystemUIPostcondition) -> [String: Any] {
    ["kind": "complete", "postcondition": condition.object]
}
private func propose(_ action: SystemUIAction, _ condition: SystemUIPostcondition) -> [String: Any] {
    ["kind": "propose", "action": action.object, "postcondition": condition.object]
}
@MainActor private final class Fixture {
    let clock = Clock(), scheduler = Scheduler()
    let store: Store, planner = Planner(), confirmation: Confirmation
    let controller: VoiceComputerController
    var granted = true
    init() {
        store = Store(clock); confirmation = Confirmation(clock)
        let access = Access()
        controller = VoiceComputerController(port: store, planner: planner, confirmation: confirmation,
            authorized: { access.allowed }, now: { [clock] in clock.time }, scheduler: scheduler)
        self.access = access
    }
    private final class Access { var allowed = true }
    private let access: Access
    func deny() { access.allowed = false }
    func run() async -> ComputerTaskResult {
        var result: ComputerTaskResult?
        controller.start(ComputerTaskRequest(request: "Открой раздел и заполни заметку")!) { result = $0 }
        for _ in 0..<10000 {
            if let result { return result }; await Task.yield()
        }
        fatalError("Controller did not drain")
    }
}
@main private struct CleanupChecks {
    @MainActor static func main() async {
        var failures = 0
        for stopped in [false, true] {
            let f = Fixture()
            f.planner.hold = true
            var results = [ComputerTaskResult]()
            f.controller.start(ComputerTaskRequest(request: "Открой раздел")!) { results.append($0) }
            for _ in 0..<10000 {
                if f.planner.calls == 1 { break }
                await Task.yield()
            }
            precondition(f.planner.calls == 1, "Fixture never reached planning")
            if stopped { f.controller.cancel() }
            else { f.planner.pending?(.failure(.cleanupUnknown)) }
            for _ in 0..<1000 { await Task.yield() }
            f.clock.time = 13
            f.scheduler.fire(13)
            for _ in 0..<1000 { await Task.yield() }
            let label = stopped ? "stop_quarantine" : "normal_cleanupUnknown"
            if results.count != 1 {
                print("FAIL \(label): expected terminal_count=1 actual=\(results.count)")
                failures += 1
            } else if results[0].status != .unknown || results[0].reason != .cleanupUnknown {
                print("FAIL \(label): expected unknown/cleanupUnknown")
                failures += 1
            }
            if !f.controller.busy || !f.planner.busy || f.store.sends != 0 {
                print("FAIL \(label): quarantine/busy or zero-send invariant")
                failures += 1
            }
            let count = results.count
            f.planner.pending?(.failure(.providerError))
            for _ in 0..<1000 { await Task.yield() }
            if results.count != count { print("FAIL \(label): duplicate terminal"); failures += 1 }
        }
        if failures > 0 { print("CleanupUnknownRegression FAIL count=\(failures)"); exit(1) }
        print("CleanupUnknownRegression PASS scenarios=2")
    }
}
