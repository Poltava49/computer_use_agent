// Copyright 2026 Computer Use Agent contributors
import Foundation

private let question = "Какой раздел выбрать?"

private final class Clock: @unchecked Sendable {
    private let lock = NSLock()
    private var time = 0.0
    var now: Double {
        get { lock.withLock { time } }
        set { lock.withLock { time = newValue } }
    }
}

@MainActor private final class Scheduler: ComputerDeadlineScheduling {
    final class Token: ComputerDeadlineToken {
        var cancelled = false
        func cancel() { cancelled = true }
    }
    var jobs: [(Double, Token, @MainActor () -> Void)] = []
    func schedule(at deadline: Double, _ action: @escaping @MainActor () -> Void)
        -> any ComputerDeadlineToken {
        let token = Token()
        jobs.append((deadline, token, action))
        return token
    }
}

@MainActor private final class Presenter: ComputerUsePresenting {
    var grant: (() -> Void)?
    var deny: (() -> Void)?
    var mismatch: (() -> Void)?
    var confirm: (() -> Void)?
    var statuses = [String]()
    var selected: String?
    var confirmationDeadline: Double?
    func status(_ text: String) { statuses.append(text) }
    func cancel() {} // Keep callbacks to inject stale responses.
    func consent(_ offer: SystemUIWindowOffer, deadline: Double,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        grant = { completion(offer.token) }
        deny = { completion(nil) }
        mismatch = { completion(UUID()) }
    }
    func request(_ proposal: UIProposal, deadline: Double,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        confirmationDeadline = deadline
        selected = proposal.binding.original.name
        confirm = { completion(proposal.token) }
    }
}

@MainActor private final class Planner: ComputerPlanningPort {
    var busy = false
    var late: (() -> Void)?
    var hold = false, clarify = false, foreign = false, falseComplete = false
    var calls = [ComputerPlannerInput]()
    func stop(onIdle: @escaping @MainActor () -> Void) { busy = false; onIdle() }
    func start(_ input: ComputerPlannerInput,
               completion: @escaping @MainActor (Result<Data, ComputerPlannerFailure>) -> Void) {
        calls.append(input)
        let frame = input.observation
        let hits = frame.elements.filter { input.request.contains($0.name) }
        precondition(hits.count == 1)
        let ref = foreign ? UUID().uuidString.lowercased() : hits[0].ref
        let goal = SystemUIPostcondition.expanded(targetRef: ref, desired: true)
        var decision: Row
        if clarify {
            decision = ["kind": "clarify", "question": question]
        } else if goal.matches(hits[0]) == true {
            let final = falseComplete
                ? SystemUIPostcondition.expanded(targetRef: ref, desired: false) : goal
            decision = ["kind": "complete", "postcondition": final.object]
        } else {
            decision = ["kind": "propose", "action": SystemUIAction.press(targetRef: ref).object,
                        "postcondition": goal.object]
        }
        let bytes = try! JSONSerialization.data(withJSONObject: [
            "schema_version": 1, "task_id": input.taskID, "snapshot_id": frame.snapshotID,
            "context_ref": frame.contextRef, "generation": frame.generation, "decision": decision])
        if hold {
            busy = true; late = { completion(.success(bytes)) }
        } else { completion(.success(bytes)) }
    }
}

@MainActor private final class Session {
    let source: FixtureSource
    let scheduler = Scheduler(), presenter = Presenter(), planner = Planner(), clock = Clock()
    let owner: ComputerUseOwner
    let target: String
    let expected: [UIElement]
    init(_ row: Row, fault: Fault = .none, delay: Double = 0) {
        let before = (row["before"] as! [Row]).map(element)
        expected = (row["expected_after"] as! [Row]).map(element)
        let ref = SystemUIAction.parse(row["action"])!.targetRef
        target = before.first { $0.ref == ref }!.name
        let ui = UIObservation(systemSnapshotID: row["snapshot_id"] as! String, elements: before)!
        let initial = SystemUIObservation(ui: ui, contextRef: row["context_ref"] as! String,
            generation: 0, capturedAt: delay, expiresAt: delay + 2)!
        source = FixtureSource(initial, fault: fault)
        let executor = SystemUIExecutor(source: source, now: { [clock] in clock.now })
        owner = ComputerUseOwner.compose(execution: executor, grant: executor,
            planner: planner, presenter: presenter, now: { [clock] in clock.now }, scheduler: scheduler)
    }
    func wait(_ ready: () -> Bool) async {
        for _ in 0..<20000 {
            if ready() { return }
            await Task.yield()
        }
        fatalError("missing callback")
    }
    func begin() async {
        let phrase = "Саманта, раскрой \(target)"
        owner.final(phrase)
        owner.final(phrase)
        await wait { presenter.grant != nil }
        precondition(source.captures == 0 && planner.calls.isEmpty && source.events.isEmpty)
    }
    func finish() async { await wait { !owner.busy } }
}

@main @MainActor private struct SystemUICompositionChecks {
    static func main() async throws {
        let data = try Data(contentsOf: URL(fileURLWithPath: "tests/fixtures/system_ui_cases.json"))
        let cases = (try JSONSerialization.jsonObject(with: data) as! [Row])
            .filter { $0["family"] as? String == "press" }
        precondition(cases.count == 4)
        precondition(ComputerAppMode.select(["app"]) == .legacy)
        precondition(ComputerAppMode.select(["app", "--computer-use"]) == .general)
        precondition(ComputerAppMode.select(["app", "--computer-use", "--browser"]) == .invalid)
        let invalid = Session(cases[0])
        invalid.owner.partial("Саманта, раскрой раздел")
        for text in ["Саманта", "открой", "Самантаже открой", "Ой, Саманта открой"] {
            invalid.owner.final(text)
            precondition(!invalid.owner.busy && invalid.scheduler.jobs.isEmpty)
        }
        precondition(invalid.source.offers == 0 && invalid.planner.calls.isEmpty)
        for row in cases {
            let session = Session(row, delay: 55)
            await session.begin()
            session.clock.now = 55
            session.presenter.grant!()
            session.presenter.grant!()
            await session.wait { session.presenter.confirm != nil }
            precondition(session.source.taskDeadline == 60)
            precondition(session.planner.calls.count == 1 && session.planner.calls[0].deadline == 60)
            precondition(session.presenter.confirmationDeadline == 60)
            precondition(session.presenter.selected == session.target)
            precondition(session.source.items == session.source.original.elements)
            precondition(session.source.events.isEmpty && session.source.captures == 2)
            session.presenter.confirm!()
            session.presenter.confirm!()
            await session.finish()
            precondition(session.source.offers == 1 && session.source.authorizations == 1)
            precondition(session.source.writes == 1 && session.source.items == session.expected)
            precondition(session.source.events == row["expected_order"] as! [String])
            precondition(session.source.captures == 4 && session.planner.calls.count == 2)
            let after = session.planner.calls[1].observation
            precondition(after.elements == session.expected && after.generation > 0)
            precondition(session.presenter.statuses.last == "Готово. Результат проверен.")
        }
        for kind in ["deny", "wrong", "changed", "stopGrant", "expiredGrant"] {
            let session = Session(cases[0])
            session.source.refuseAuthorization = kind == "changed"
            await session.begin()
            switch kind {
            case "deny": session.presenter.deny!()
            case "wrong": session.presenter.mismatch!()
            case "changed": session.presenter.grant!()
            case "stopGrant": session.owner.stop()
            default: session.clock.now = 60; session.presenter.grant!()
            }
            await session.finish()
            session.presenter.grant!()
            precondition(session.source.authorizations == (kind == "changed" ? 1 : 0))
            precondition(session.source.captures == 0 && session.source.events.isEmpty)
            precondition(session.planner.calls.isEmpty && session.source.writes == 0)
        }
        for kind in ["stopPlan", "stopConfirm", "expiredConfirm", "foreign", "falseComplete", "noAck"] {
            let session = Session(cases[0], fault: kind == "noAck" ? .noAck : .none)
            session.planner.hold = kind == "stopPlan"
            session.planner.foreign = kind == "foreign"
            session.planner.falseComplete = kind == "falseComplete"
            await session.begin()
            session.presenter.grant!()
            if kind == "stopPlan" {
                await session.wait { session.planner.late != nil }
                session.owner.stop()
            } else if kind != "foreign" {
                await session.wait { session.presenter.confirm != nil }
                if kind == "stopConfirm" { session.owner.stop() }
                else {
                    if kind == "expiredConfirm" { session.clock.now = 30 }
                    session.presenter.confirm!()
                }
            }
            await session.finish()
            let statuses = session.presenter.statuses
            session.presenter.confirm?()
            session.planner.late?()
            await Task.yield()
            precondition(session.presenter.statuses == statuses)
            precondition(!statuses.contains {
                $0.contains("Готово.") || $0.contains("Результат проверен.") || $0.contains("succeeded")
            })
            if kind == "noAck" {
                // A locked executor reports cleanupUnknown on the post-dispatch tick.
                precondition(statuses.last == "Очистка не подтверждена. Результат неизвестен. Повтор запрещён."
                             && session.source.writes == 1)
                precondition(session.planner.calls.count == 1)
            } else if kind == "falseComplete" {
                precondition(session.source.writes == 1 && session.source.captures == 4)
                precondition(statuses.last == "Не удалось подтвердить результат команды.")
            } else {
                precondition(session.source.writes == 0 && session.source.events.isEmpty)
                precondition(session.planner.calls.count == 1)
            }
        }
        let late = Session(cases[0])
        await late.begin()
        let old = late.scheduler.jobs[0]
        late.clock.now = 59
        late.presenter.deny!()
        await late.finish()
        precondition(old.1.cancelled)
        late.presenter.grant = nil
        late.clock.now = 59.9
        await late.begin()
        late.clock.now = old.0
        // The timer already enqueued a main-actor callback before cancellation.
        old.2()
        let oldTimeoutSafe = !late.scheduler.jobs[1].1.cancelled
        late.presenter.deny!()
        await late.finish()
        let f = Session(cases[0])
        f.planner.clarify = true
        await f.begin()
        f.presenter.grant!()
        await f.finish()
        precondition(f.planner.calls.count == 1 && f.source.writes == 0)
        let questionVisible = f.presenter.statuses.last?.contains(question) == true
        print("old_timeout_safe=\(oldTimeoutSafe) clarification_visible=\(questionVisible)")
        if !oldTimeoutSafe || !questionVisible { exit(1) }
        print("SystemUICompositionChecks OK")
    }
}
