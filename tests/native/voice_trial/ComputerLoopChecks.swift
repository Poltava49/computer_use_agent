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
    func stop(onIdle: @escaping @MainActor () -> Void) { busy = false; onIdle() }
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
@main private struct Checks {
    @MainActor static func main() async {
        await workflow(); await budgets(); await failures(); await cancellation(); await bridgeChecks(); wireChecks()
        print("computer loop checks passed")
    }
    @MainActor static func workflow() async {
        for order in [false, true] {
          for variant in [false, true] {
            let f = Fixture()
            f.store.reversed = variant
            if variant { f.store.names = ["Проекты", "Описание", "История"] }
            let checked = SystemUIPostcondition.expanded(targetRef: f.store.button, desired: true)
            let text = SystemUIPostcondition.textEquals(targetRef: f.store.text, desiredText: "Завтра")
            let visible = SystemUIPostcondition.visible(targetRef: f.store.scroll)
            f.planner.script = order ? [propose(.replaceText(targetRef: f.store.text, text: "Завтра"), text),
                propose(.scroll(targetRef: f.store.scroll, direction: .down), visible), complete(visible)] :
                [propose(.press(targetRef: f.store.button), checked),
                 propose(.replaceText(targetRef: f.store.text, text: "Завтра"), text), complete(text)]
            let result = await f.run()
            precondition(result.status == .succeeded && result.effect == .verified)
            precondition(result.actionCount == 2 && result.planCount == 3 && result.observationCount == 3)
            precondition(f.store.observes == 1 && f.store.verifies == 1 && f.store.sends == 2)
            precondition(f.store.events == ["observe", "prepare", "execute", "prepare", "execute", "verify"])
          }
        }
    }
    @MainActor static func budgets() async {
        for cost in [4.9, 5, 5.1] {
            let f = Fixture(); f.store.prepareTime = cost; f.confirmation.delay = 10
            let condition = SystemUIPostcondition.expanded(targetRef: f.store.button, desired: true)
            f.planner.script = [propose(.press(targetRef: f.store.button), condition), complete(condition)]
            let result = await f.run()
            if cost < 5 {
                precondition(result.status == .succeeded)
                precondition(abs(f.store.executionDeadline! - 25) < 0.00001)
            } else { precondition(result.status == .limit && f.store.sends == 0) }
        }
        let transition = Fixture(); transition.store.prepareTime = 4.9
        transition.confirmation.delay = 10; transition.confirmation.afterReply = 0.1
        let transitionCondition = SystemUIPostcondition.expanded(targetRef: transition.store.button, desired: true)
        transition.planner.script = [propose(.press(targetRef: transition.store.button), transitionCondition)]
        let transitionResult = await transition.run()
        precondition(transitionResult.status == .limit && transition.store.sends == 0)
        let f = Fixture(); let condition = SystemUIPostcondition.expanded(targetRef: f.store.button, desired: true)
        f.planner.script = (0..<11).map { index in
            propose(.press(targetRef: f.store.button), .expanded(targetRef: f.store.button, desired: index % 2 == 0))
        }
        let result = await f.run()
        precondition(result.status == .limit && result.effect == .verified)
        precondition(result.actionCount == 10 && result.planCount == 11 && result.observationCount == 11)
        _ = condition
    }
    @MainActor static func failures() async {
        let denied = Fixture(); denied.deny()
        let deniedResult = await denied.run(); precondition(deniedResult.status == .denied)
        precondition(denied.store.observes == 0 && denied.planner.calls == 0)
        for predicate in [true, false, nil] as [Bool?] {
            let f = Fixture(); f.store.verifyResult = predicate
            f.store.expanded = true
            f.planner.script = [complete(.expanded(targetRef: f.store.button, desired: true))]
            let result = await f.run()
            precondition(result.status == (predicate == true ? .succeeded : predicate == false ? .failed : .unsupported))
            precondition(result.effect == .none && f.store.sends == 0)
        }
        let partial = Fixture(); partial.store.failPrepareAt = 2
        partial.planner.script = [propose(.press(targetRef: partial.store.button),
            .expanded(targetRef: partial.store.button, desired: true)),
            propose(.replaceText(targetRef: partial.store.text, text: "Данные"),
                .textEquals(targetRef: partial.store.text, desiredText: "Данные"))]
        let partialResult = await partial.run()
        precondition(partialResult.status == .failed && partialResult.effect == .verified)
        let drift = Fixture(); drift.store.drift = true
        drift.planner.script = [propose(.press(targetRef: drift.store.button),
            .expanded(targetRef: drift.store.button, desired: true))]
        let driftResult = await drift.run()
        precondition(driftResult.status == .unknown && drift.store.sends == 1)
        let invalidClock = Fixture(); invalidClock.clock.time = .nan
        let invalidClockResult = await invalidClock.run()
        precondition(invalidClockResult.status == .failed && invalidClock.store.observes == 0)
        let regression = Fixture(); regression.store.prepareTime = -1
        regression.planner.script = [propose(.press(targetRef: regression.store.button),
            .expanded(targetRef: regression.store.button, desired: true))]
        let regressionResult = await regression.run()
        precondition(regressionResult.status == .failed && regression.store.sends == 0)
        let malformed = Fixture()
        malformed.planner.script = [["kind": "clarify", "question": "Уточни"]]
        malformed.planner.mutate = { _ in Data("{}".utf8) }
        let malformedResult = await malformed.run()
        precondition(malformedResult.status == .failed && malformed.store.sends == 0)
        let expired = Fixture(); expired.confirmation.delay = 30
        expired.planner.script = [propose(.press(targetRef: expired.store.button),
            .expanded(targetRef: expired.store.button, desired: true))]
        let expiredResult = await expired.run()
        precondition(expiredResult.status == .limit && expired.store.sends == 0)
        let wrong = Fixture(); wrong.confirmation.wrong = true
        wrong.planner.script = [propose(.press(targetRef: wrong.store.button),
            .expanded(targetRef: wrong.store.button, desired: true))]
        let wrongResult = await wrong.run(); precondition(wrongResult.status == .denied && wrong.store.sends == 0)
        let unknown = Fixture(); unknown.store.failExecute = true
        unknown.planner.script = [propose(.press(targetRef: unknown.store.button),
            .expanded(targetRef: unknown.store.button, desired: true))]
        let unknownResult = await unknown.run(); precondition(unknownResult.status == .unknown)
        let sticky = await unknown.run(); precondition(sticky.status == .unknown && unknown.store.sends == 1)
    }
    @MainActor static func cancellation() async {
        let f = Fixture(); f.planner.hold = true
        var result: ComputerTaskResult?, busy: ComputerTaskResult?
        let request = ComputerTaskRequest(request: "Новая задача")!
        f.controller.start(request) { result = $0 }
        for _ in 0..<10000 {
            if f.planner.pending != nil { break }; await Task.yield()
        }
        f.controller.start(request) { busy = $0 }
        precondition(busy?.status == .busy)
        f.controller.cancel(); f.controller.cancel()
        for _ in 0..<10000 { if result != nil { break }; await Task.yield() }
        precondition(result?.status == .cancelled && f.store.sends == 0)
        f.planner.pending?(.success(Data("{}".utf8)))
        precondition(!f.controller.busy)
        let timeout = Fixture(); timeout.planner.hold = true
        timeout.controller.start(request) { result = $0 }
        for _ in 0..<10000 { if timeout.planner.pending != nil { break }; await Task.yield() }
        timeout.clock.time = 20; timeout.scheduler.fire(20)
        for _ in 0..<10000 { if !timeout.controller.busy { break }; await Task.yield() }
        precondition(result?.status == .limit && timeout.store.sends == 0)
    }
    @MainActor static func bridgeChecks() async {
        let f = Fixture(); f.store.expanded = true
        f.planner.script = [complete(.expanded(targetRef: f.store.button, desired: true))]
        var result: ComputerTaskResult?, rejects = 0
        let bridge = ComputerUseCoordinator(controller: f.controller, indicator: { _ in },
            completed: { result = $0 }, rejected: { rejects += 1 })
        bridge.partial("Саманта открой новое"); precondition(f.store.observes == 0)
        bridge.final("Саманта, проверь новый раздел")
        for _ in 0..<10000 { if result != nil { break }; await Task.yield() }
        precondition(result?.status == .succeeded && rejects == 0 && f.planner.calls == 1)
    }
    @MainActor static func wireChecks() {
        let f = Fixture(), request = ComputerTaskRequest(request: "Новая задача")!
        let input = ComputerPlannerInput(taskID: request.taskID, observation: f.store.snapshot(),
            request: request.request, deadline: 20)!
        let valid = wire(input, ["kind": "clarify", "question": "Какой раздел?"])
        precondition(ComputerDecision.parse(valid, for: input) == .clarify("Какой раздел?"))
        precondition(ComputerTaskRequest(request: " ") == nil)
        precondition(ComputerTaskRequest(request: String(repeating: "я", count: 257)) == nil)
        precondition(ComputerPlannerInput(taskID: request.taskID, observation: input.observation,
            request: request.request, deadline: .infinity) == nil)
        precondition(ComputerDecision.parse(Data(repeating: 32, count: 65537), for: input) == nil)
        precondition(ComputerDecision.parse(wire(input, ["kind": "clarify", "question": " "]), for: input) == nil)
        precondition(ComputerDecision.parse(wire(input, ["kind": "clarify", "question": "a\nb"]), for: input) == nil)
        precondition(ComputerDecision.parse(wire(input, propose(.press(targetRef: f.store.text),
            .expanded(targetRef: f.store.text, desired: true))), for: input) == nil)
        precondition(ComputerDecision.parse(wire(input, complete(.visible(targetRef: identifier()))), for: input) == nil)
        let raw = String(data: valid, encoding: .utf8)!
        for malformed in [raw.replacingOccurrences(of: "\"schema_version\":1", with: "\"schema_version\":1.0"),
            raw.replacingOccurrences(of: "\"generation\":0", with: "\"generation\":false"),
            raw.replacingOccurrences(of: "\"schema_version\":1", with: "\"schema_version\":1,\"schema_version\":1"),
            raw.replacingOccurrences(of: "\"kind\":\"clarify\"", with: "\"extra\":true,\"kind\":\"clarify\""),
            raw.replacingOccurrences(of: request.taskID, with: identifier()), "{}"] {
            precondition(ComputerDecision.parse(Data(malformed.utf8), for: input) == nil)
        }
        let rendered = input.rendered()!
        precondition(!rendered.prompt.contains("expires_at") && !rendered.prompt.contains("deadline"))
        let schema = try! Data(contentsOf: URL(fileURLWithPath: "specs/160-planner-response.schema.json"))
        precondition(NSDictionary(dictionary: try! JSONSerialization.jsonObject(with: schema) as! [String: Any]) ==
            NSDictionary(dictionary: try! JSONSerialization.jsonObject(with: rendered.schema) as! [String: Any]))
        var indicator = false, rejects = 0
        let bridge = ComputerUseCoordinator(controller: f.controller, indicator: { indicator = $0 },
            completed: { _ in }, rejected: { rejects += 1 })
        bridge.partial("Саманта открой новое"); precondition(indicator && f.store.observes == 0)
        bridge.final("Samantha открой новое")
        precondition(rejects == 1 && f.store.observes == 0)
        precondition(TrialPlan.request("Саманта. открой новое") == "открой новое")
        precondition(TrialPlan.request("Саманта: открой новое") == "открой новое")
    }
}
