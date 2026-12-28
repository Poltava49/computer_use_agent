// Copyright 2026 Computer Use Agent contributors
import Foundation

@MainActor private final class HeldGrant: ComputerWindowGrantPort {
    var offers = 0
    var pending = [CheckedContinuation<Void, Never>]()
    var finished = 0

    func offerWindow(deadline: Double) async -> SystemUIWindowOffer? {
        offers += 1
        return SystemUIWindowOffer(token: UUID(), application: "Fixture", title: "Test")
    }
    func authorizeWindow(_ token: UUID, taskDeadline: Double, deadline: Double) async -> Bool {
        fatalError("no consent")
    }
    func cancel() {}
    func revoke() async {
        await withCheckedContinuation { pending.append($0) }
        finished += 1
    }
}

@MainActor private final class Boundary: ComputerUsePresenting, ComputerPlanningPort,
                                         ComputerDeadlineScheduling {
    final class Token: ComputerDeadlineToken { func cancel() {} }
    var reply: (@MainActor (UUID?) -> Void)?
    var busy: Bool { false }
    var starts = 0
    func schedule(at deadline: Double, _ action: @escaping @MainActor () -> Void)
        -> any ComputerDeadlineToken {
        starts += 1
        return Token()
    }
    func consent(_ offer: SystemUIWindowOffer, deadline: Double,
                 completion: @escaping @MainActor (UUID?) -> Void) { reply = completion }
    func status(_ text: String) {}
    func cancel() { reply = nil }
    func request(_ proposal: UIProposal, deadline: Double,
                 completion: @escaping @MainActor (UUID?) -> Void) { fatalError("action") }
    func start(_ input: ComputerPlannerInput,
               completion: @escaping @MainActor (Result<Data, ComputerPlannerFailure>) -> Void) {
        fatalError("provider")
    }
    func stop(onIdle: @escaping @MainActor () -> Void) { onIdle() }
}

@main @MainActor private struct ComputerGrantDrainChecks {
    static func until(_ ready: () -> Bool) async {
        for _ in 0..<20000 {
            if ready() { return }
            await Task.yield()
        }
        fatalError("missing grant callback")
    }

    static func main() async {
        let grant = HeldGrant(), boundary = Boundary()
        let ui = UIObservation(systemSnapshotID: UUID().uuidString.lowercased(), elements: [])!
        let frame = SystemUIObservation(ui: ui, contextRef: UUID().uuidString.lowercased(),
            generation: 0, capturedAt: 0, expiresAt: 2)!
        let source = FixtureSource(frame, fault: .none)
        let executor = SystemUIExecutor(source: source, now: { 0 })
        let owner = ComputerUseOwner.compose(execution: executor, grant: grant, planner: boundary,
            presenter: boundary, now: { 0 }, scheduler: boundary)
        owner.final("Саманта, раскрой раздел")
        await until { boundary.reply != nil }
        boundary.reply!(nil)
        await until { grant.pending.count == 1 }
        owner.stop()
        // Let any queued Stop cleanup enter revoke before completing the denial.
        // A single shared drain is also valid.
        await Task { @MainActor in await Task.yield() }.value
        precondition(owner.busy)
        owner.final("Саманта, преждевременная команда")
        precondition(boundary.starts == 1)
        let drains = grant.pending.count
        grant.pending.removeFirst().resume()
        await until { grant.finished == 1 }
        let busyAfterFirst = owner.busy
        let stillPending = !grant.pending.isEmpty
        if stillPending {
            owner.final("Саманта, следующая команда")
            await Task { @MainActor in await Task.yield() }.value
        }
        let earlyStart = boundary.starts > 1
        for continuation in grant.pending { continuation.resume() }
        grant.pending.removeAll()
        await until { grant.finished == drains && !owner.busy }
        print("drains=\(drains) pending=\(stillPending) busy=\(busyAfterFirst) earlyStart=\(earlyStart)")
        if (stillPending && !busyAfterFirst) || earlyStart { exit(1) }
        precondition(grant.offers == 1 && source.captures == 0)
        owner.final("Саманта, новая команда после очистки")
        await until { grant.offers == 2 && boundary.reply != nil }
        precondition(owner.busy)
        boundary.reply!(nil)
        await until { grant.pending.count == 1 }
        grant.pending.removeFirst().resume()
        await until { !owner.busy }
        print("ComputerGrantDrainChecks OK")
    }
}
