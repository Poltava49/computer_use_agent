// Copyright 2026 Computer Use Agent contributors
import Foundation

@MainActor
protocol ComputerDeadlineToken: AnyObject { func cancel() }

@MainActor
protocol ComputerDeadlineScheduling: AnyObject {
    func schedule(at deadline: TimeInterval,
                  _ action: @escaping @MainActor () -> Void) -> any ComputerDeadlineToken
}

@MainActor
final class ComputerDeadlineScheduler: ComputerDeadlineScheduling {
    private final class Token: ComputerDeadlineToken {
        var item: DispatchWorkItem?
        func cancel() { item?.cancel(); item = nil }
    }
    private let now: () -> TimeInterval
    init(now: @escaping () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }) {
        self.now = now
    }
    func schedule(at deadline: TimeInterval,
                  _ action: @escaping @MainActor () -> Void) -> any ComputerDeadlineToken {
        let token = Token()
        let item = DispatchWorkItem { Task { @MainActor in action() } }
        token.item = item
        DispatchQueue.main.asyncAfter(deadline: .now() + max(0, deadline - now()), execute: item)
        return token
    }
}

@MainActor
protocol ComputerConfirmationPort: AnyObject {
    func request(_ proposal: UIProposal, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void)
    func cancel()
}

enum ComputerTaskStatus: String, Sendable {
    case succeeded, clarification, cancelled, limit, denied, unsupported
    case staleContext, failed, unknown, busy
}
enum ComputerTaskEffect: String, Sendable { case none, verified, unknown }
enum ComputerTaskReason: String, Sendable {
    case complete, busy, denied, unsupported, staleContext, invalidInput, invalidPlan
    case invalidClock, deadline, actionLimit, confirmationDenied, providerFailure
    case cleanupUnknown, cancelled, postconditionFalse, executorRejected
}
struct ComputerTaskResult: Sendable {
    let taskID: String
    let status: ComputerTaskStatus
    let effect: ComputerTaskEffect
    let actionCount: Int
    let planCount: Int
    let observationCount: Int
    let elapsedMs: Int
    let reason: ComputerTaskReason
    let clarificationQuestion: String?
}

@MainActor
final class VoiceComputerController {
    enum State: String { case idle, observing, planning, preparing
        case awaitingConfirmation, executing, verifying, terminal }
    private final class Operation {
        let request: ComputerTaskRequest
        let started: TimeInterval
        let wallDeadline: TimeInterval
        let completion: @MainActor (ComputerTaskResult) -> Void
        var last: TimeInterval
        var ending = false
        var actions = 0
        var plans = 0
        var observations = 0
        var effect = ComputerTaskEffect.none
        var timer: (any ComputerDeadlineToken)?
        var stageID = UUID()
        var task: Task<Void, Never>?
        var resumePlanner: (@MainActor (Result<Data, ComputerPlannerFailure>) -> Void)?
        var resumeConfirmation: (@MainActor (UUID?) -> Void)?
        init(_ request: ComputerTaskRequest, at now: TimeInterval,
             completion: @escaping @MainActor (ComputerTaskResult) -> Void) {
            self.request = request; started = now; last = now
            wallDeadline = min(now + 60, request.deadline ?? now + 60)
            self.completion = completion
        }
    }
    private let port: any SystemUIExecutionPort
    private let planner: any ComputerPlanningPort
    private let confirmation: any ComputerConfirmationPort
    private let authorized: () -> Bool
    private let now: () -> TimeInterval
    private let scheduler: any ComputerDeadlineScheduling
    private var active: Operation?
    private var quarantined = false
    private(set) var state = State.idle
    var busy: Bool { active != nil || quarantined }

    init(port: any SystemUIExecutionPort, planner: any ComputerPlanningPort,
         confirmation: any ComputerConfirmationPort,
         authorized: @escaping () -> Bool,
         now: @escaping () -> TimeInterval = { ProcessInfo.processInfo.systemUptime },
         scheduler: (any ComputerDeadlineScheduling)? = nil) {
        self.port = port; self.planner = planner; self.confirmation = confirmation
        self.authorized = authorized; self.now = now
        self.scheduler = scheduler ?? ComputerDeadlineScheduler(now: now)
    }

    func start(_ request: ComputerTaskRequest,
               completion: @escaping @MainActor (ComputerTaskResult) -> Void) {
        guard !quarantined else {
            completion(result(request.taskID, status: .unknown, effect: .unknown, reason: .cleanupUnknown))
            return
        }
        guard active == nil else {
            completion(result(request.taskID, status: .busy, effect: .none, reason: .busy))
            return
        }
        let instant = now()
        guard instant.isFinite else {
            completion(result(request.taskID, status: .failed, effect: .none, reason: .invalidClock))
            return
        }
        guard request.deadline.map({ instant < $0 }) ?? true else {
            completion(result(request.taskID, status: .limit, effect: .none, reason: .deadline))
            return
        }
        guard authorized() else {
            completion(result(request.taskID, status: .denied, effect: .none, reason: .denied))
            return
        }
        guard !port.locked else {
            completion(result(request.taskID, status: .unknown, effect: .unknown, reason: .cleanupUnknown))
            return
        }
        let operation = Operation(request, at: instant, completion: completion)
        active = operation
        operation.task = Task { [weak self] in
            guard let self else { return }; await self.run(operation)
        }
    }

    func cancel() {
        guard let operation = active, !operation.ending else { return }
        port.cancel()
        if port.locked { operation.effect = .unknown }
        finish(operation, status: .cancelled, reason: .cancelled)
    }

    private func current(_ operation: Operation) -> Bool {
        active === operation && !operation.ending
    }

    private func tick(_ operation: Operation, before deadline: TimeInterval? = nil) -> TimeInterval? {
        guard current(operation) else { return nil }
        let instant = now()
        guard instant.isFinite, instant >= operation.last else {
            finish(operation, status: .failed, reason: .invalidClock)
            return nil
        }
        operation.last = instant
        guard instant < operation.wallDeadline, deadline.map({ instant < $0 }) ?? true else {
            finish(operation, status: .limit, reason: .deadline)
            return nil
        }
        guard authorized() else {
            finish(operation, status: .denied, reason: .denied)
            return nil
        }
        guard !port.locked else {
            operation.effect = .unknown
            finish(operation, status: .unknown, reason: .cleanupUnknown)
            return nil
        }
        return instant
    }

    private func stage(_ operation: Operation, _ next: State, deadline: TimeInterval) -> Bool {
        guard tick(operation, before: deadline) != nil else { return false }
        operation.timer?.cancel()
        operation.stageID = UUID()
        let id = operation.stageID
        state = next
        operation.timer = scheduler.schedule(at: deadline) { [weak self, weak operation] in
            guard let self, let operation, self.current(operation), operation.stageID == id else { return }
            if self.state == .executing { self.port.cancel() }
            if self.port.locked { operation.effect = .unknown }
            self.finish(operation, status: .limit, reason: .deadline)
        }
        return current(operation)
    }

    private func run(_ operation: Operation) async {
        guard let instant = tick(operation) else { return }
        let deadline = min(instant + 3, operation.wallDeadline)
        guard stage(operation, .observing, deadline: deadline) else { return }
        operation.observations += 1
        let observation = await port.observe(deadline: deadline)
        guard tick(operation, before: deadline) != nil else { return }
        guard let observation else {
            finish(operation, status: .unsupported, reason: .unsupported)
            return
        }
        await continueTask(operation, observation: observation)
    }

    private func continueTask(_ operation: Operation, observation initial: SystemUIObservation) async {
        var snapshot = initial
        let context = initial.contextRef
        while let instant = tick(operation) {
            guard snapshot.contextRef == context, instant >= snapshot.capturedAt,
                  instant < snapshot.expiresAt else {
                finish(operation, status: .staleContext, reason: .staleContext); return
            }
            guard operation.plans < 11 else {
                finish(operation, status: .limit, reason: .actionLimit); return
            }
            let lease = snapshot.capturedAt + 60
            let deadline = min(instant + 10, operation.wallDeadline, lease)
            guard let input = ComputerPlannerInput(taskID: operation.request.taskID,
                observation: snapshot, request: operation.request.request, deadline: deadline),
                input.rendered() != nil else {
                finish(operation, status: .failed, reason: .invalidInput); return
            }
            guard stage(operation, .planning, deadline: deadline) else { return }
            operation.plans += 1
            let response = await plan(operation, input: input)
            guard tick(operation, before: deadline) != nil else { return }
            guard case .success(let data) = response else {
                if case .failure(.cleanupUnknown) = response {
                    operation.effect = .unknown
                    finish(operation, status: .unknown, reason: .cleanupUnknown)
                } else { finish(operation, status: .failed, reason: .providerFailure) }
                return
            }
            guard let decision = ComputerDecision.parse(data, for: input) else {
                finish(operation, status: .failed, reason: .invalidPlan); return
            }
            switch decision {
            case .clarify(let question):
                finish(operation, status: .clarification, reason: .complete, question: question)
                return
            case .complete(let condition):
                await complete(operation, condition: condition, snapshot: snapshot, lease: lease)
                return
            case .propose(let proposal):
                guard let next = await execute(operation, plan: proposal, snapshot: snapshot,
                                               lease: lease) else { return }
                snapshot = next
            }
        }
    }

    private func plan(_ operation: Operation, input: ComputerPlannerInput) async
        -> Result<Data, ComputerPlannerFailure> {
        await withCheckedContinuation { continuation in
            var answered = false
            let reply: @MainActor (Result<Data, ComputerPlannerFailure>) -> Void = { value in
                guard !answered else { return }
                answered = true; operation.resumePlanner = nil
                continuation.resume(returning: value)
            }
            operation.resumePlanner = reply
            guard current(operation) else { reply(.failure(.cancelled)); return }
            planner.start(input, completion: reply)
        }
    }

    private func complete(_ operation: Operation, condition: SystemUIPostcondition,
                          snapshot: SystemUIObservation, lease: TimeInterval) async {
        guard let instant = tick(operation) else { return }
        let deadline = min(instant + 3, operation.wallDeadline, lease)
        guard stage(operation, .verifying, deadline: deadline) else { return }
        let verified = await port.verify(condition, from: snapshot, deadline: deadline)
        guard tick(operation, before: deadline) != nil else { return }
        switch verified {
        case true?: finish(operation, status: .succeeded, reason: .complete)
        case false?: finish(operation, status: .failed, reason: .postconditionFalse)
        case nil: finish(operation, status: .unsupported, reason: .unsupported)
        }
    }

    private func execute(_ operation: Operation, plan: SystemUIPlan,
                         snapshot: SystemUIObservation, lease: TimeInterval) async -> SystemUIObservation? {
        guard operation.actions < 10 else {
            finish(operation, status: .limit, reason: .actionLimit); return nil
        }
        guard let started = tick(operation) else { return nil }
        let prepareDeadline = min(started + 5, operation.wallDeadline, lease)
        guard stage(operation, .preparing, deadline: prepareDeadline) else { return nil }
        let proposal = await port.prepare(plan, from: snapshot, deadline: prepareDeadline)
        guard tick(operation, before: prepareDeadline) != nil else { return nil }
        guard let proposal else {
            finish(operation, status: .failed, reason: .executorRejected); return nil
        }
        let confirmationDeadline = min(operation.last + 30, operation.wallDeadline, lease)
        guard stage(operation, .awaitingConfirmation, deadline: confirmationDeadline),
              let pause = tick(operation, before: prepareDeadline) else { return nil }
        let remaining = 5 - (pause - started)
        var confirmedAt = pause
        let token: UUID? = await withCheckedContinuation { continuation in
            var answered = false
            let reply: @MainActor (UUID?) -> Void = { value in
                guard !answered else { return }
                answered = true; confirmedAt = self.now(); operation.resumeConfirmation = nil
                continuation.resume(returning: value)
            }
            operation.resumeConfirmation = reply
            guard current(operation) else { reply(nil); return }
            confirmation.request(proposal, deadline: confirmationDeadline, completion: reply)
        }
        guard tick(operation, before: confirmationDeadline) != nil,
              confirmedAt.isFinite, confirmedAt >= pause else { return nil }
        let deadline = min(confirmedAt + remaining, operation.wallDeadline, lease)
        guard let token, let confirmed = proposal.consume(token) else {
            finish(operation, status: .denied, reason: .confirmationDenied); return nil
        }
        guard stage(operation, .executing, deadline: deadline) else { return nil }
        operation.actions += 1
        let outcome = await port.execute(confirmed, deadline: deadline)
        if outcome.status == .verified, operation.effect != .unknown { operation.effect = .verified }
        else if outcome.effect == .attempted { operation.effect = .unknown }
        guard tick(operation, before: deadline) != nil else { return nil }
        guard outcome.status == .verified else {
            let status: ComputerTaskStatus
            switch outcome.status {
            case .unknown: status = .unknown
            case .cancelled: status = .cancelled
            case .limitReached: status = .limit
            default: status = .failed
            }
            finish(operation, status: status, reason: .executorRejected); return nil
        }
        guard let observation = outcome.observation, observation.contextRef == snapshot.contextRef,
              observation.snapshotID != snapshot.snapshotID,
              observation.generation > snapshot.generation, operation.observations < 11 else {
            operation.effect = .unknown
            finish(operation, status: .unknown, reason: .staleContext); return nil
        }
        operation.observations += 1
        return observation
    }

    private func finish(_ operation: Operation, status: ComputerTaskStatus,
                        reason: ComputerTaskReason, question: String? = nil) {
        guard current(operation) else { return }
        let instant = now()
        if instant.isFinite, instant >= operation.last { operation.last = instant }
        operation.ending = true; state = .terminal
        operation.timer?.cancel(); confirmation.cancel(); port.cancel()
        if port.locked { operation.effect = .unknown }
        operation.resumePlanner?(.failure(.cancelled)); operation.resumeConfirmation?(nil)
        operation.task?.cancel()
        var drained = Set<Int>()
        let publish: @MainActor (Bool) -> Void = { [weak self] cleanupKnown in
            guard let self, self.active === operation else { return }
            operation.timer?.cancel(); operation.timer = nil
            if !cleanupKnown {
                self.quarantined = true
                operation.effect = .unknown
            }
            if self.port.locked { operation.effect = .unknown }
            let finalStatus: ComputerTaskStatus = operation.effect == .unknown ? .unknown : status
            let result = ComputerTaskResult(taskID: operation.request.taskID, status: finalStatus,
                effect: operation.effect, actionCount: operation.actions,
                planCount: operation.plans, observationCount: operation.observations,
                elapsedMs: Int(min(60000, max(0, operation.last - operation.started) * 1000)),
                reason: cleanupKnown ? reason : .cleanupUnknown, clarificationQuestion: question)
            self.active = nil
            operation.completion(result)
        }
        let done: @MainActor (Int) -> Void = { part in
            guard drained.insert(part).inserted, drained.count == 2 else { return }
            publish(true)
        }
        // A missing callback cannot leave the user waiting forever or prove cleanup.
        operation.timer = scheduler.schedule(at: operation.last + 2) { publish(false) }
        planner.settle { outcome in
            switch outcome {
            case .idle: done(0)
            case .cleanupUnknown: publish(false)
            }
        }
        Task { await port.revoke(); await operation.task?.value; done(1) }
    }

    private func result(_ id: String, status: ComputerTaskStatus, effect: ComputerTaskEffect,
                        reason: ComputerTaskReason) -> ComputerTaskResult {
        ComputerTaskResult(taskID: id, status: status, effect: effect, actionCount: 0,
            planCount: 0, observationCount: 0, elapsedMs: 0, reason: reason,
            clarificationQuestion: nil)
    }
}
