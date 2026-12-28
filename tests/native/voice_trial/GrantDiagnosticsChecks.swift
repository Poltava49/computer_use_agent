// Copyright 2026 Computer Use Agent contributors
import Foundation

@MainActor private final class NilGrant: ComputerWindowGrantPort {
    var offers = 0, authorizations = 0, revokes = 0
    func offerWindow(deadline: TimeInterval) async -> SystemUIWindowOffer? {
        offers += 1
        return nil
    }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval,
                         deadline: TimeInterval) async -> Bool {
        authorizations += 1
        return false
    }
    func cancel() {}
    func revoke() async { revokes += 1 }
}

@MainActor private final class NoExecution: SystemUIExecutionPort {
    var locked = false
    var calls = 0
    func observe(deadline: TimeInterval) async -> SystemUIObservation? {
        calls += 1; return nil
    }
    func prepare(_ plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) async -> UIProposal? {
        calls += 1; return nil
    }
    func execute(_ confirmed: UIConfirmedAction,
                 deadline: TimeInterval) async -> SystemUIExecution {
        calls += 1
        return SystemUIExecution(status: .rejected, effect: .notSent,
                                 reason: "unsupported", observation: nil)
    }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) async -> Bool? {
        calls += 1; return nil
    }
    func cancel() {}
    func revoke() async {}
}

@MainActor private final class NoPlanner: ComputerPlanningPort {
    var busy = false
    var calls = 0
    func start(_ input: ComputerPlannerInput,
               completion: @escaping @MainActor
               (Result<Data, ComputerPlannerFailure>) -> Void) { calls += 1 }
    func stop(onIdle: @escaping @MainActor () -> Void) { onIdle() }
}

@MainActor private final class RecordingPresenter: ComputerUsePresenting {
    var consentCalls = 0, confirmationCalls = 0
    var statuses: [String] = []
    func consent(_ offer: SystemUIWindowOffer, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        consentCalls += 1; completion(nil)
    }
    func request(_ proposal: UIProposal, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        confirmationCalls += 1; completion(nil)
    }
    func cancel() {}
    func status(_ text: String) { statuses.append(text) }
}

@MainActor private final class NoTime: ComputerDeadlineScheduling {
    private final class Token: ComputerDeadlineToken { func cancel() {} }
    func schedule(at deadline: TimeInterval,
                  _ action: @escaping @MainActor () -> Void) -> any ComputerDeadlineToken {
        Token()
    }
}

@main struct GrantDiagnosticsChecks {
    @MainActor static func main() async {
        let grant = NilGrant(), execution = NoExecution(), planner = NoPlanner()
        let presenter = RecordingPresenter()
        let owner = ComputerUseOwner.compose(execution: execution, grant: grant,
            planner: planner, presenter: presenter, now: { 0 }, scheduler: NoTime())
        owner.final("Саманта, включи переключатель")
        for _ in 0..<10000 {
            if grant.revokes == 1 && !owner.busy { break }
            await Task.yield()
        }
        let expected = "Выбор окна: Не удалось проверить доступ к окну. Причина неизвестна."
        let passed = grant.offers == 1 && grant.authorizations == 0 && grant.revokes == 1 &&
            execution.calls == 0 && planner.calls == 0 && presenter.consentCalls == 0 &&
            presenter.confirmationCalls == 0 && presenter.statuses.last == expected
        print("case=offer_nil reason=unknown stage=offer consent_presented=0 effect=none result=\(passed ? "PASS" : "FAIL")")
        if !passed { exit(1) }
    }
}
