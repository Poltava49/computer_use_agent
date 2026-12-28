import Foundation

struct SystemUIPrepared: Sendable {
    let observation: SystemUIObservation
    let plan: SystemUIPlan
    let leaseDeadline: TimeInterval
}

protocol SystemUISource: UIActionPort {
    var latestObservation: SystemUIObservation? { get }
    var lastReason: String { get }
    func observe(deadline: TimeInterval) -> SystemUIObservation?
    func prepare(plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) -> SystemUIPrepared?
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) -> Bool?
    func revoke()
}

@MainActor
protocol SystemUIExecutionPort: AnyObject {
    var locked: Bool { get }
    func observe(deadline: TimeInterval) async -> SystemUIObservation?
    func prepare(_ plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) async -> UIProposal?
    func execute(_ confirmed: UIConfirmedAction, deadline: TimeInterval) async -> SystemUIExecution
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) async -> Bool?
    func cancel()
    func revoke() async
}

@MainActor
final class SystemUIExecutor: SystemUIExecutionPort {
    private let worker = DispatchQueue(label: "samantha.system-ui")
    private let source: any SystemUISource
    private let now: @Sendable () -> TimeInterval
    private let executor: UIActionExecutor
    private var gate: ActionPermit?
    private var generation = 0
    private var working = false
    private var revoking = false
    var locked: Bool { executor.locked }

    init(source: any SystemUISource, now: @escaping @Sendable () -> TimeInterval = {
        ProcessInfo.processInfo.systemUptime
    }) {
        self.source = source; self.now = now; executor = UIActionExecutor(now: now)
    }
    private func ready(_ deadline: TimeInterval) -> Bool {
        let instant = now()
        return !locked && !revoking && !working && instant.isFinite &&
            deadline.isFinite && instant < deadline
    }
    private func grantFailure(_ stage: SystemUIGrantStage, deadline: TimeInterval,
                              taskDeadline: TimeInterval? = nil) -> SystemUIGrantFailure? {
        let instant = now()
        guard instant.isFinite, deadline.isFinite,
              taskDeadline.map({ $0.isFinite }) ?? true else {
            return SystemUIGrantFailure(stage: stage, reason: .unknown)
        }
        if instant >= deadline || taskDeadline.map({ instant >= $0 }) == true {
            return SystemUIGrantFailure(stage: stage, reason: .expired)
        }
        if locked || revoking || working || gate != nil {
            return SystemUIGrantFailure(stage: stage, reason: .busy)
        }
        return nil
    }
    func offerWindow(deadline: TimeInterval) async -> SystemUIWindowOffer? {
        try? await offerWindowResult(deadline: deadline).get()
    }
    func offerWindowResult(deadline: TimeInterval) async -> SystemUIWindowOfferResult {
        if let failure = grantFailure(.offer, deadline: deadline) { return .failure(failure) }
        guard let owner = source as? any SystemUIAuthorizationSource else {
            return .failure(SystemUIGrantFailure(stage: .offer, reason: .unknown))
        }
        working = true
        let token = generation
        let result: SystemUIWindowOfferResult = await withCheckedContinuation { continuation in
            worker.async { continuation.resume(returning: owner.offerWindowResult(deadline: deadline)) }
        }
        working = false
        guard generation == token else {
            return .failure(SystemUIGrantFailure(stage: .offer, reason: .cancelled))
        }
        if let failure = grantFailure(.offer, deadline: deadline) { return .failure(failure) }
        return result.mapError { $0.normalized(for: .offer) }
    }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval,
                         deadline: TimeInterval) async -> Bool {
        if case .success = await authorizeWindowResult(token, taskDeadline: taskDeadline,
                                                       deadline: deadline) { return true }
        return false
    }
    func authorizeWindowResult(_ token: UUID, taskDeadline: TimeInterval,
                               deadline: TimeInterval) async -> SystemUIWindowAuthorizationResult {
        if let failure = grantFailure(.authorize, deadline: deadline, taskDeadline: taskDeadline) {
            return .failure(failure)
        }
        guard let owner = source as? any SystemUIAuthorizationSource else {
            return .failure(SystemUIGrantFailure(stage: .authorize, reason: .unknown))
        }
        working = true
        let version = generation
        let result: SystemUIWindowAuthorizationResult = await withCheckedContinuation { continuation in
            worker.async {
                continuation.resume(returning: owner.authorizeWindowResult(token,
                    taskDeadline: taskDeadline, deadline: deadline))
            }
        }
        working = false
        guard generation == version else {
            return .failure(SystemUIGrantFailure(stage: .authorize, reason: .cancelled))
        }
        if let failure = grantFailure(.authorize, deadline: deadline, taskDeadline: taskDeadline) {
            return .failure(failure)
        }
        return result.mapError { $0.normalized(for: .authorize) }
    }
    func observe(deadline: TimeInterval) async -> SystemUIObservation? {
        guard ready(deadline), gate == nil else { return nil }
        working = true
        let token = generation
        let value: SystemUIObservation? = await withCheckedContinuation { continuation in
            worker.async { [source] in continuation.resume(returning: source.observe(deadline: deadline)) }
        }
        working = false
        guard generation == token, !revoking, now().isFinite, now() < deadline,
              let value, now() < value.expiresAt else { return nil }
        return value
    }
    func prepare(_ plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) async -> UIProposal? {
        guard ready(deadline), gate == nil, plan.valid(in: from) else { return nil }
        let permit = ActionPermit(); gate = permit
        let token = generation
        working = true
        let prepared: SystemUIPrepared? = await withCheckedContinuation { continuation in
            worker.async { [source] in
                continuation.resume(returning: source.prepare(plan: plan, from: from, deadline: deadline))
            }
        }
        working = false
        guard generation == token, !permit.isCancelled, !revoking, now().isFinite,
              now() < deadline, let prepared, prepared.leaseDeadline.isFinite,
              prepared.leaseDeadline <= from.capturedAt + 60,
              now() < prepared.leaseDeadline,
              let proposal = UIProposal(observation: prepared.observation, plan: prepared.plan,
                                        deadline: prepared.leaseDeadline, permit: permit) else {
            if gate === permit { gate = nil }
            return nil
        }
        return proposal
    }
    func execute(_ confirmed: UIConfirmedAction, deadline: TimeInterval) async -> SystemUIExecution {
        guard ready(deadline), let permit = gate, confirmed.sharesPermit(permit),
              let bounded = confirmed.limitingDeadline(to: deadline) else {
            return SystemUIExecution(status: .rejected, effect: .notSent,
                                     reason: locked ? "ack_failed" : "stale", observation: nil)
        }
        working = true
        let token = generation
        let result: (UIActionResult, SystemUIObservation?, String) = await withCheckedContinuation { continuation in
            worker.async { [source, executor] in
                let result = executor.execute(bounded, port: source)
                continuation.resume(returning: (result, source.latestObservation, source.lastReason))
            }
        }
        working = false
        if gate === permit { gate = nil }
        let instant = now()
        let late = generation != token || !instant.isFinite || instant >= deadline || permit.isCancelled
        if permit.sent && (late || result.0 == .unknown) {
            executor.markUnknown()
            return SystemUIExecution(status: .unknown, effect: .attempted, reason: "mismatch", observation: nil)
        }
        if !permit.sent && late {
            return SystemUIExecution(status: permit.isCancelled ? .cancelled : .limitReached,
                                     effect: .notSent, reason: permit.isCancelled ? "cancelled" : "expired", observation: nil)
        }
        switch result.0 {
        case .verified:
            guard let observation = result.1, instant < observation.expiresAt else {
                executor.markUnknown()
                return SystemUIExecution(status: .unknown, effect: .attempted, reason: "expired", observation: nil)
            }
            return SystemUIExecution(status: .verified, effect: .attempted, reason: "complete", observation: observation)
        case .unknown:
            return SystemUIExecution(status: .unknown, effect: .attempted, reason: "ack_failed", observation: nil)
        case .rejected:
            let known = Set(["denied", "stale", "unsupported", "invalid_input", "target_changed", "cancelled", "expired", "mismatch", "ack_failed"])
            return SystemUIExecution(status: .rejected, effect: .notSent,
                                     reason: known.contains(result.2) ? result.2 : "unsupported", observation: nil)
        }
    }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) async -> Bool? {
        guard ready(deadline), gate == nil else { return nil }
        working = true
        let token = generation
        let result: Bool? = await withCheckedContinuation { continuation in
            worker.async { [source] in continuation.resume(returning: source.verify(condition, from: from, deadline: deadline)) }
        }
        working = false
        let instant = now()
        return generation == token && instant.isFinite && instant < deadline && !revoking ? result : nil
    }
    func cancel() {
        generation &+= 1
        if gate?.cancel() == true { executor.markUnknown() }
        worker.async { [source] in source.revoke() }
    }
    func revoke() async {
        cancel(); revoking = true
        await withCheckedContinuation { continuation in
            worker.async { [source] in source.revoke(); continuation.resume() }
        }
        gate = nil; revoking = false
    }
}

extension SystemUISource { var lastReason: String { "unsupported" } }

struct SystemUIWindowOffer: Sendable {
    let token: UUID
    let application: String
    let title: String
}

// Only a trusted local owner may call authorize, after displaying this exact offer.
// This protocol is deliberately separate from model-facing planning/execution.
protocol SystemUIAuthorizationSource: SystemUISource {
    func offerWindow(deadline: TimeInterval) -> SystemUIWindowOffer?
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval,
                         deadline: TimeInterval) -> Bool
    func offerWindowResult(deadline: TimeInterval) -> SystemUIWindowOfferResult
    func authorizeWindowResult(_ token: UUID, taskDeadline: TimeInterval,
                               deadline: TimeInterval) -> SystemUIWindowAuthorizationResult
}

extension SystemUIAuthorizationSource {
    func offerWindowResult(deadline: TimeInterval) -> SystemUIWindowOfferResult {
        guard let offer = offerWindow(deadline: deadline) else {
            return .failure(SystemUIGrantFailure(stage: .offer, reason: .unknown))
        }
        return .success(offer)
    }
    func authorizeWindowResult(_ token: UUID, taskDeadline: TimeInterval,
                               deadline: TimeInterval) -> SystemUIWindowAuthorizationResult {
        authorizeWindow(token, taskDeadline: taskDeadline, deadline: deadline)
            ? .success(()) : .failure(SystemUIGrantFailure(stage: .authorize, reason: .unknown))
    }
}
