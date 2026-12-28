// Copyright 2026 Computer Use Agent contributors
import Foundation

private final class Clock: @unchecked Sendable {
    private let lock = NSLock()
    private var value = 0.0
    var now: Double {
        get { lock.withLock { value } }
        set { lock.withLock { value = newValue } }
    }
}

private class SourceBase: SystemUISource, @unchecked Sendable {
    var latestObservation: SystemUIObservation? { nil }
    var reasonReads = 0
    var previousReason = "RAW_CANARY_196"
    var lastReason: String { reasonReads += 1; return previousReason }
    func observe(deadline: TimeInterval) -> SystemUIObservation? { nil }
    func prepare(plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) -> SystemUIPrepared? { nil }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) -> Bool? { nil }
    func revoke() { previousReason = "stale" }
    func read(_ binding: UIBinding, deadline: TimeInterval) -> UIActionRead { .denied }
    func send(_ confirmed: UIConfirmedAction,
              claim: @Sendable () -> Bool) -> UIActionAttempt { .notSent }
}

private final class LegacySource: SourceBase, SystemUIAuthorizationSource,
                                  @unchecked Sendable {
    var offers = 0, authorizations = 0
    func offerWindow(deadline: TimeInterval) -> SystemUIWindowOffer? {
        offers += 1; return nil
    }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval,
                         deadline: TimeInterval) -> Bool {
        authorizations += 1; return false
    }
}

private final class AtomicSource: SourceBase, SystemUIAuthorizationSource,
                                  @unchecked Sendable {
    let entered = DispatchSemaphore(value: 0), release = DispatchSemaphore(value: 0)
    let lock = NSLock()
    var waiting = false
    var hold = false
    var offers = 0, authorizations = 0
    var onOffer: (() -> Void)?
    var offerFailure = SystemUIGrantFailure(stage: .offer, reason: .denied)
    var authorizeFailure = SystemUIGrantFailure(stage: .authorize, reason: .stale)
    func offerWindow(deadline: TimeInterval) -> SystemUIWindowOffer? {
        preconditionFailure("typed offer must be used")
    }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval,
                         deadline: TimeInterval) -> Bool {
        preconditionFailure("typed authorization must be used")
    }
    func offerWindowResult(deadline: TimeInterval) -> SystemUIWindowOfferResult {
        offers += 1
        let result = SystemUIWindowOfferResult.failure(offerFailure)
        previousReason = "unsupported"
        onOffer?()
        if hold {
            lock.withLock { waiting = true }
            entered.signal(); release.wait()
        }
        return result
    }
    func authorizeWindowResult(_ token: UUID, taskDeadline: TimeInterval,
                               deadline: TimeInterval) -> SystemUIWindowAuthorizationResult {
        authorizations += 1
        previousReason = "denied"
        return .failure(authorizeFailure)
    }
}

@MainActor private final class Scheduler: ComputerDeadlineScheduling {
    final class Token: ComputerDeadlineToken { func cancel() {} }
    var jobs: [@MainActor () -> Void] = []
    func schedule(at deadline: TimeInterval,
                  _ action: @escaping @MainActor () -> Void) -> any ComputerDeadlineToken {
        jobs.append(action); return Token()
    }
}

@MainActor private final class Execution: SystemUIExecutionPort {
    var locked = false
    var calls = 0
    func observe(deadline: TimeInterval) async -> SystemUIObservation? { calls += 1; return nil }
    func prepare(_ plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) async -> UIProposal? { calls += 1; return nil }
    func execute(_ confirmed: UIConfirmedAction,
                 deadline: TimeInterval) async -> SystemUIExecution {
        calls += 1
        return SystemUIExecution(status: .rejected, effect: .notSent,
                                 reason: "unsupported", observation: nil)
    }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) async -> Bool? { calls += 1; return nil }
    func cancel() {}
    func revoke() async {}
}

@MainActor private final class Planner: ComputerPlanningPort {
    var busy = false, calls = 0
    func start(_ input: ComputerPlannerInput,
               completion: @escaping @MainActor
               (Result<Data, ComputerPlannerFailure>) -> Void) { calls += 1 }
    func stop(onIdle: @escaping @MainActor () -> Void) { onIdle() }
}

@MainActor private final class Presenter: ComputerUsePresenting {
    var statuses: [String] = []
    var consents = 0
    var decline = false
    func status(_ text: String) { statuses.append(text) }
    func cancel() {}
    func consent(_ offer: SystemUIWindowOffer, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        consents += 1; completion(decline ? nil : offer.token)
    }
    func request(_ proposal: UIProposal, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        preconditionFailure("no controller dispatch after grant failure")
    }
}

@MainActor private final class Grant: ComputerWindowGrantPort {
    var offers = 0, authorizations = 0, revokes = 0
    var offerFailure: SystemUIGrantFailure?
    var authorizeFailure = SystemUIGrantFailure(stage: .authorize, reason: .unknown)
    var holdOffer = false, holdRevoke = false, holdAuthorize = false
    var offerReply: CheckedContinuation<SystemUIWindowOfferResult, Never>?
    var revokeReply: CheckedContinuation<Void, Never>?
    var authorizeReply: CheckedContinuation<SystemUIWindowAuthorizationResult, Never>?
    let offer = SystemUIWindowOffer(token: UUID(), application: "Synthetic", title: "Synthetic")
    func offerWindow(deadline: TimeInterval) async -> SystemUIWindowOffer? { nil }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval,
                         deadline: TimeInterval) async -> Bool { false }
    func offerWindowResult(deadline: TimeInterval) async -> SystemUIWindowOfferResult {
        offers += 1
        if holdOffer { return await withCheckedContinuation { offerReply = $0 } }
        if let offerFailure { return .failure(offerFailure) }
        return .success(offer)
    }
    func authorizeWindowResult(_ token: UUID, taskDeadline: TimeInterval,
                               deadline: TimeInterval) async -> SystemUIWindowAuthorizationResult {
        authorizations += 1
        if holdAuthorize { return await withCheckedContinuation { authorizeReply = $0 } }
        return .failure(authorizeFailure)
    }
    func cancel() {}
    func revoke() async {
        revokes += 1
        if holdRevoke { await withCheckedContinuation { revokeReply = $0 } }
    }
}

@MainActor private final class Session {
    let grant = Grant(), presenter = Presenter(), execution = Execution(), planner = Planner()
    let clock = Clock(), scheduler = Scheduler()
    var diagnostics: [(TrialLog.Event, Int?)] = []
    lazy var owner = ComputerUseOwner.compose(execution: execution, grant: grant,
        planner: planner, presenter: presenter, now: { [clock] in clock.now },
        scheduler: scheduler, diagnostic: { [weak self] event, code in
            self?.diagnostics.append((event, code))
        })
    func wait(_ condition: () -> Bool) async {
        for _ in 0..<10000 {
            if condition() { return }
            await Task.yield()
        }
        preconditionFailure("synthetic continuation did not complete")
    }
    func finish() async { await wait { !owner.busy } }
}

@main struct GrantDiagnosticsTypedChecks {
    @MainActor static func main() async {
        let reasons: [SystemUIGrantReason] = [.denied, .stale, .unsupported, .expired,
                                             .cancelled, .busy, .unknown]
        let texts = ["Разрешите Саманте «Универсальный доступ» в настройках macOS.",
                     "Окно изменилось. Повторите команду для нужного окна.",
                     "Это окно пока не поддерживается.", "Время ожидания доступа истекло.",
                     "Остановлено.", "Дождитесь завершения предыдущей операции.",
                     "Не удалось проверить доступ к окну. Причина неизвестна."]
        for (index, reason) in reasons.enumerated() {
            for stage in [SystemUIGrantStage.offer, .authorize] {
                let failure = SystemUIGrantFailure(stage: stage, reason: reason)
                precondition(failure.code == index + 1)
                let prefix = stage == .offer ? "Выбор окна: " : "Допуск окна: "
                precondition(ComputerPresentationText.grantFailure(failure) == prefix + texts[index])
                let session = Session()
                if stage == .offer { session.grant.offerFailure = failure }
                else { session.grant.authorizeFailure = failure }
                session.owner.final("Саманта, включи переключатель")
                await session.finish()
                precondition(session.presenter.statuses.last == prefix + texts[index])
                precondition(session.presenter.consents == (stage == .offer ? 0 : 1))
                precondition(session.planner.calls == 0 && session.execution.calls == 0)
                precondition(session.diagnostics.count == 1)
                precondition(session.diagnostics[0].0.rawValue ==
                             (stage == .offer ? "general_offer_failed" : "general_authorize_failed"))
                precondition(session.diagnostics[0].1 == index + 1)
            }
        }
        let legacy = LegacySource()
        let legacyOffer = legacy.offerWindowResult(deadline: 3)
        failed(legacyOffer, stage: .offer, reason: .unknown)
        failed(legacy.authorizeWindowResult(UUID(), taskDeadline: 60, deadline: 3),
               stage: .authorize, reason: .unknown)
        precondition(legacy.offers == 1 && legacy.authorizations == 1 && legacy.reasonReads == 0)
        let legacyExecutor = SystemUIExecutor(source: legacy, now: { 0 })
        failed(await legacyExecutor.offerWindowResult(deadline: 3), stage: .offer, reason: .unknown)
        failed(await legacyExecutor.authorizeWindowResult(UUID(), taskDeadline: 60, deadline: 3),
               stage: .authorize, reason: .unknown)
        precondition(legacy.reasonReads == 0 && legacy.offers == 2 && legacy.authorizations == 2)
        for reason in reasons {
            let clock = Clock(), source = AtomicSource()
            source.offerFailure = SystemUIGrantFailure(stage: .offer, reason: reason)
            let executor = SystemUIExecutor(source: source, now: { clock.now })
            failed(await executor.offerWindowResult(deadline: 3), stage: .offer, reason: reason)
            precondition(source.reasonReads == 0 && source.offers == 1)
            source.revoke()
            source.authorizeFailure = SystemUIGrantFailure(stage: .authorize, reason: reason)
            failed(await executor.authorizeWindowResult(UUID(), taskDeadline: 60, deadline: 3),
                   stage: .authorize, reason: reason)
            precondition(source.reasonReads == 0 && source.authorizations == 1)
        }
        do {
            let source = AtomicSource(), clock = Clock()
            source.offerFailure = SystemUIGrantFailure(stage: .authorize, reason: .denied)
            source.authorizeFailure = SystemUIGrantFailure(stage: .offer, reason: .stale)
            let executor = SystemUIExecutor(source: source, now: { clock.now })
            failed(await executor.offerWindowResult(deadline: 3), stage: .offer, reason: .unknown)
            failed(await executor.authorizeWindowResult(UUID(), taskDeadline: 60, deadline: 3),
                   stage: .authorize, reason: .unknown)
            clock.now = .nan
            failed(await executor.offerWindowResult(deadline: 3), stage: .offer, reason: .unknown)
            precondition(source.offers == 1)
        }
        for value in [Double.nan, 3.0] {
            let clock = Clock(), source = AtomicSource()
            source.onOffer = { clock.now = value }
            let executor = SystemUIExecutor(source: source, now: { clock.now })
            failed(await executor.offerWindowResult(deadline: 3), stage: .offer,
                   reason: value.isNaN ? .unknown : .expired)
        }
        do {
            let clock = Clock(), source = AtomicSource()
            source.hold = true
            let executor = SystemUIExecutor(source: source, now: { clock.now })
            let task = Task { await executor.offerWindowResult(deadline: 3) }
            for _ in 0..<10000 {
                if source.lock.withLock({ source.waiting }) { break }
                await Task.yield()
            }
            precondition(source.lock.withLock { source.waiting })
            failed(await executor.offerWindowResult(deadline: 0), stage: .offer, reason: .expired)
            failed(await executor.offerWindowResult(deadline: 3), stage: .offer, reason: .busy)
            executor.cancel(); clock.now = 3; source.release.signal()
            failed(await task.value, stage: .offer, reason: .cancelled)
            precondition(source.offers == 1 && source.reasonReads == 0)
        }
        do {
            let executor = SystemUIExecutor(source: SourceBase(), now: { 0 })
            failed(await executor.offerWindowResult(deadline: 3), stage: .offer, reason: .unknown)
        }
        let wakeCases: [(String, String, TrialLog.Event)] = [
            ("Samantha, включи", "Начните с отдельного слова «Саманта».", .wrongWake),
            ("Саманта", "После «Саманта» произнесите поручение.", .missingRequest),
            ("Саманта, ...", "После «Саманта» произнесите поручение.", .missingRequest),
            (String(repeating: "я", count: 257), "Начните с отдельного слова «Саманта».", .wrongWake)]
        for (text, expected, event) in wakeCases {
            let session = Session()
            session.owner.partial("Саманта")
            session.owner.final(text)
            precondition(session.presenter.statuses.last == expected)
            precondition(session.grant.offers == 0 && session.planner.calls == 0 && session.execution.calls == 0)
            precondition(session.diagnostics.count == 1 && session.diagnostics[0].0 == event &&
                         session.diagnostics[0].1 == nil)
        }
        do {
            let session = Session()
            session.presenter.decline = true
            session.owner.final("Саманта, включи переключатель")
            await session.finish()
            precondition(session.presenter.statuses.last == "Команда не запущена. Доступ не подтверждён.")
            precondition(session.diagnostics.isEmpty && session.grant.authorizations == 0)
        }
        do {
            let session = Session()
            session.grant.holdOffer = true
            session.owner.final("Саманта, включи переключатель")
            await session.wait { session.grant.offerReply != nil }
            session.owner.stop()
            await session.finish()
            let before = session.presenter.statuses
            session.grant.offerReply!.resume(returning: .failure(
                SystemUIGrantFailure(stage: .offer, reason: .denied)))
            for _ in 0..<100 { await Task.yield() }
            precondition(session.presenter.statuses == before && session.diagnostics.isEmpty)
            precondition(session.presenter.statuses.last == "Остановлено.")
        }
        do {
            let session = Session()
            session.grant.offerFailure = SystemUIGrantFailure(stage: .offer, reason: .denied)
            session.grant.holdRevoke = true
            session.owner.final("Саманта, включи переключатель")
            await session.wait { session.grant.revokeReply != nil }
            precondition(session.owner.busy)
            session.owner.stop()
            session.grant.revokeReply!.resume()
            await session.finish()
            precondition(session.presenter.statuses.last == "Остановлено.")
            precondition(session.planner.calls == 0 && session.execution.calls == 0)
        }
        do {
            let session = Session()
            session.grant.holdAuthorize = true
            session.owner.final("Саманта, включи переключатель")
            await session.wait { session.grant.authorizeReply != nil }
            session.owner.stop()
            await session.finish()
            let before = session.presenter.statuses
            session.grant.authorizeReply!.resume(returning: .failure(
                SystemUIGrantFailure(stage: .authorize, reason: .stale)))
            for _ in 0..<100 { await Task.yield() }
            precondition(session.presenter.statuses == before && session.diagnostics.isEmpty)
            precondition(session.presenter.statuses.last == "Остановлено.")
        }
        do {
            let session = Session()
            session.grant.offerFailure = SystemUIGrantFailure(stage: .authorize, reason: .denied)
            session.owner.final("Саманта, включи переключатель")
            await session.finish()
            precondition(session.presenter.statuses.last ==
                         "Выбор окна: Не удалось проверить доступ к окну. Причина неизвестна.")
            precondition(session.diagnostics.count == 1 && session.diagnostics[0].1 == 7)
        }
        print("Grant diagnostics typed checks OK")
    }

    private static func failed<T>(_ result: Result<T, SystemUIGrantFailure>,
                                  stage: SystemUIGrantStage, reason: SystemUIGrantReason) {
        switch result {
        case .failure(let value): precondition(value.stage == stage && value.reason == reason)
        case .success: preconditionFailure("expected closed grant failure")
        }
    }
}
