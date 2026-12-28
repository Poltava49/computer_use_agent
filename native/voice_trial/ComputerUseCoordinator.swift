// Copyright 2026 Computer Use Agent contributors
import Foundation

/// The same callback adapter is used by the app and isolated voice-path checks.
@MainActor
final class ComputerUseCoordinator {
    private let controller: VoiceComputerController
    private let indicator: (Bool) -> Void
    private let completed: (ComputerTaskResult) -> Void
    private let rejected: () -> Void

    init(controller: VoiceComputerController, indicator: @escaping (Bool) -> Void,
         completed: @escaping (ComputerTaskResult) -> Void, rejected: @escaping () -> Void) {
        self.controller = controller; self.indicator = indicator
        self.completed = completed; self.rejected = rejected
    }

    func partial(_ text: String) {
        indicator(TrialPlan.request(text) != nil)
    }

    func final(_ text: String, deadline: TimeInterval? = nil) {
        indicator(false)
        guard case .success(let request) = TrialPlan.entry(text),
              let task = ComputerTaskRequest(request: request, deadline: deadline) else { rejected(); return }
        controller.start(task, completion: completed)
    }

    func cancel() { indicator(false); controller.cancel() }
}
