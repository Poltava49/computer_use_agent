import Foundation

@MainActor
protocol ComputerWindowGrantPort: AnyObject {
    func offerWindow(deadline: TimeInterval) async -> SystemUIWindowOffer?
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval, deadline: TimeInterval) async -> Bool
    func offerWindowResult(deadline: TimeInterval) async -> SystemUIWindowOfferResult
    func authorizeWindowResult(_ token: UUID, taskDeadline: TimeInterval,
                               deadline: TimeInterval) async -> SystemUIWindowAuthorizationResult
    func cancel()
    func revoke() async
}
extension ComputerWindowGrantPort {
    func offerWindowResult(deadline: TimeInterval) async -> SystemUIWindowOfferResult {
        guard let offer = await offerWindow(deadline: deadline) else {
            return .failure(SystemUIGrantFailure(stage: .offer, reason: .unknown))
        }
        return .success(offer)
    }
    func authorizeWindowResult(_ token: UUID, taskDeadline: TimeInterval,
                               deadline: TimeInterval) async -> SystemUIWindowAuthorizationResult {
        await authorizeWindow(token, taskDeadline: taskDeadline, deadline: deadline)
            ? .success(()) : .failure(SystemUIGrantFailure(stage: .authorize, reason: .unknown))
    }
}
extension SystemUIExecutor: ComputerWindowGrantPort {}

@MainActor
protocol ComputerUsePresenting: ComputerConfirmationPort {
    func consent(_ offer: SystemUIWindowOffer, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void)
    func status(_ text: String)
}

enum ComputerAppMode: Equatable {
    case legacy, general, invalid
    static func select(_ arguments: [String]) -> Self {
        let flags = Array(arguments.dropFirst())
        guard flags.contains("--computer-use") else { return .legacy }
        return flags == ["--computer-use"] ? .general : .invalid
    }
}

@MainActor
final class ComputerUseOwner {
    private final class Authorization { var deadline: TimeInterval? }
    private let grant: any ComputerWindowGrantPort
    private let presenter: any ComputerUsePresenting
    private let controller: VoiceComputerController
    private let authorization: Authorization
    private let now: () -> TimeInterval
    private let scheduler: any ComputerDeadlineScheduling
    private var coordinator: ComputerUseCoordinator!
    private var generation = UUID()
    private var timer: (any ComputerDeadlineToken)?
    private var pendingConsent: (@MainActor (UUID?) -> Void)?
    private var running = false
    private var startedController = false
    private var cleaning = false
    private var cleanupMessage = "Остановлено."
    private let diagnostic: (TrialLog.Event, Int?) -> Void
    var busy: Bool { running || cleaning || controller.busy }

    static func compose(execution: any SystemUIExecutionPort,
                        grant: any ComputerWindowGrantPort,
                        planner: any ComputerPlanningPort,
                        presenter: any ComputerUsePresenting,
                        now: @escaping () -> TimeInterval = { ProcessInfo.processInfo.systemUptime },
                        scheduler: (any ComputerDeadlineScheduling)? = nil,
                        diagnostic: @escaping (TrialLog.Event, Int?) -> Void = {
                            TrialLog.record($0, code: $1)
                        }) -> ComputerUseOwner {
        let authorization = Authorization()
        let clock = scheduler ?? ComputerDeadlineScheduler(now: now)
        let controller = VoiceComputerController(port: execution, planner: planner,
            confirmation: presenter, authorized: {
                guard let deadline = authorization.deadline else { return false }
                let instant = now(); return instant.isFinite && instant < deadline
            }, now: now, scheduler: clock)
        return ComputerUseOwner(grant: grant, presenter: presenter, controller: controller,
            authorization: authorization, now: now, scheduler: clock, diagnostic: diagnostic)
    }
    private init(grant: any ComputerWindowGrantPort, presenter: any ComputerUsePresenting,
                 controller: VoiceComputerController, authorization: Authorization,
                 now: @escaping () -> TimeInterval, scheduler: any ComputerDeadlineScheduling,
                 diagnostic: @escaping (TrialLog.Event, Int?) -> Void) {
        self.grant = grant; self.presenter = presenter; self.controller = controller
        self.authorization = authorization; self.now = now; self.scheduler = scheduler
        self.diagnostic = diagnostic
        coordinator = ComputerUseCoordinator(controller: controller,
            indicator: { [weak self] addressed in
                self?.presenter.status(addressed ? "Слушаю поручение…" : "Ожидаю «Саманта».")
            }, completed: { [weak self] result in self?.completed(result) },
            rejected: { [weak self] in self?.stop() })
    }
    func partial(_ text: String) { if !busy { coordinator.partial(text) } }
    func final(_ text: String) {
        guard !busy else { return }
        switch TrialPlan.entry(text) {
        case .success: break
        case .failure(let rejection):
            diagnostic(rejection == .wrongWake ? .wrongWake : .missingRequest, nil)
            presenter.status(ComputerPresentationText.wakeRejection(rejection))
            return
        }
        let instant = now()
        guard instant.isFinite else { presenter.status("Ошибка часов."); return }
        let deadline = instant + 60, id = UUID()
        generation = id; running = true; startedController = false
        timer = scheduler.schedule(at: deadline) { [weak self] in
            guard let self, self.generation == id, self.running else { return }
            self.stop()
        }
        Task {
            let offered = await grant.offerWindowResult(deadline: min(instant + 3, deadline))
            guard generation == id, running else { return }
            guard valid(id, deadline) else {
                await abandon(id, failure: SystemUIGrantFailure(stage: .offer, reason: now().isFinite ? .expired : .unknown)); return
            }
            let offer: SystemUIWindowOffer
            switch offered {
            case .success(let value): offer = value
            case .failure(let failure):
                await abandon(id, failure: failure.normalized(for: .offer)); return
            }
            let token: UUID? = await withCheckedContinuation { continuation in
                var replied = false
                let reply: @MainActor (UUID?) -> Void = { [weak self] value in
                    guard !replied else { return }; replied = true
                    self?.pendingConsent = nil; continuation.resume(returning: value)
                }
                pendingConsent = reply
                presenter.consent(offer, deadline: deadline, completion: reply)
            }
            guard valid(id, deadline), token == offer.token else { await abandon(id); return }
            let authorized = await grant.authorizeWindowResult(offer.token, taskDeadline: deadline,
                deadline: min(now() + 3, deadline))
            guard generation == id, running else { return }
            guard valid(id, deadline) else {
                await abandon(id, failure: SystemUIGrantFailure(stage: .authorize, reason: now().isFinite ? .expired : .unknown)); return
            }
            if case .failure(let failure) = authorized {
                await abandon(id, failure: failure.normalized(for: .authorize)); return
            }
            authorization.deadline = deadline; startedController = true
            coordinator.final(text, deadline: deadline)
        }
    }
    private func valid(_ id: UUID, _ deadline: TimeInterval) -> Bool {
        generation == id && running && now().isFinite && now() < deadline
    }
    private func abandon(_ id: UUID, failure: SystemUIGrantFailure? = nil) async {
        guard generation == id else { return }
        generation = UUID(); authorization.deadline = nil
        pendingConsent?(nil); presenter.cancel(); grant.cancel(); timer?.cancel()
        if let failure {
            diagnostic(failure.stage == .offer ? .generalOfferFailed : .generalAuthorizeFailed,
                       failure.code)
            cleanGrant(ComputerPresentationText.grantFailure(failure))
        } else { cleanGrant("Команда не запущена. Доступ не подтверждён.") }
    }
    func stop() {
        generation = UUID(); authorization.deadline = nil; timer?.cancel()
        pendingConsent?(nil); presenter.cancel()
        guard running || controller.busy else { return }
        if startedController { coordinator.cancel() }
        else { cleanGrant("Остановлено.") }
    }
    private func cleanGrant(_ message: String) {
        cleanupMessage = message
        guard !cleaning else { return }
        cleaning = true; grant.cancel()
        Task {
            await grant.revoke()
            // No new command can start while this single cleanup owns the grant.
            running = false; cleaning = false; startedController = false
            presenter.status(cleanupMessage)
        }
    }
    private func completed(_ result: ComputerTaskResult) {
        authorization.deadline = nil; timer?.cancel(); running = false
        TrialLog.computerTaskFinished(result)
        presenter.status(ComputerPresentationText.result(result))
    }
}
