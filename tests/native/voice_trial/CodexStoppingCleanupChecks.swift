// Copyright 2026 Computer Use Agent contributors
import Foundation

private func check(_ condition: Bool, _ message: String) {
    precondition(condition, message)
}
private func waitForEntry(_ semaphore: DispatchSemaphore) -> Bool {
    semaphore.wait(timeout: .now() + 2) == .success
}
private final class Clock: @unchecked Sendable {
    private let lock = NSLock()
    private var value: Double = 100
    func read() -> Double { lock.withLock { value } }
    func set(_ value: Double) { lock.withLock { self.value = value } }
}

@main struct CodexStoppingCleanupChecks {
    static let task = "11111111-1111-4111-8111-111111111111"
    static let snapshot = "22222222-2222-4222-8222-222222222222"
    static let context = "33333333-3333-4333-8333-333333333333"
    static func input(deadline: Double = 110) -> ComputerPlannerInput {
        let ui = UIObservation(systemSnapshotID: snapshot, elements: [])!
        let observation = SystemUIObservation(ui: ui, contextRef: context, generation: 1,
                                              capturedAt: 100, expiresAt: 102)!
        return ComputerPlannerInput(taskID: task, observation: observation,
                                    request: "Уточни выбранную вкладку", deadline: deadline)!
    }
    static func reply(taskID: String = task, cleanup: Bool = false,
                      rejected: String? = nil) -> Data {
        let events = ["thread.started", "turn.started", "turn.completed", "turn.failed", "error",
                      "item.started", "item.updated", "item.completed", "unknown"]
        let items = ["agent_message", "reasoning", "todo_list", "error", "command_execution",
                     "file_change", "mcp_tool_call", "collab_tool_call", "web_search", "unknown"]
        let counters = Dictionary(uniqueKeysWithValues:
            (events.map { "event." + $0 } + items.map { "item." + $0 }).map { ($0, 0) })
        let object: [String: Any] = ["schema_version": 1, "status": "completed", "reason": "complete",
            "response": ["schema_version": 1, "task_id": taskID, "snapshot_id": snapshot,
                "context_ref": context, "generation": 1,
                "decision": ["kind": "clarify", "question": "Какую вкладку выбрать?"]],
            "diagnostics": ["counters": counters, "first_rejected_event": rejected as Any? ?? NSNull(),
                "first_rejected_item": NSNull(), "cleanup_failed": cleanup]]
        return try! JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])
    }
    @MainActor static func execute(_ port: CodexComputerPlanningPort,
                                   _ input: ComputerPlannerInput) async -> Result<Data, ComputerPlannerFailure> {
        await withCheckedContinuation { continuation in
            port.start(input) { continuation.resume(returning: $0) }
        }
    }
    @MainActor static func main() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let python = URL(fileURLWithPath: CommandLine.arguments[1]).resolvingSymlinksInPath().path
        try python.write(to: directory.appendingPathComponent("python-path"), atomically: true, encoding: .utf8)
        try "".write(to: directory.appendingPathComponent("codex_plan.py"), atomically: true, encoding: .utf8)
        let config = CodexComputerConfiguration(resources: directory,
            codex: URL(fileURLWithPath: "/usr/bin/true"))!
        var object = try JSONSerialization.jsonObject(with: reply(cleanup: true)) as! [String: Any]
        object["status"] = "cancelled"; object["reason"] = "cancelled"; object["response"] = NSNull()
        let bytes = try JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])
        let entered = DispatchSemaphore(value: 0), release = DispatchSemaphore(value: 0)
        let port = CodexComputerPlanningPort(configuration: config, now: { 100 }) { _, token in
            entered.signal(); release.wait()
            precondition(token.cancelled)
            return CodexComputerOutput(reply: bytes, cleanupKnown: true)
        }
        var completions = 0, idle = 0
        var drains = [ComputerPlannerDrain]()
        port.start(input()) { _ in completions += 1 }
        let reached = await Task.detached { waitForEntry(entered) }.value
        precondition(reached, "Runner did not enter")
        port.stop { idle += 1 }
        port.settle { drains.append($0) }
        release.signal()
        for _ in 0..<10000 {
            if !drains.isEmpty { break }
            await Task.yield()
        }
        var failures = 0
        if !port.busy { print("FAIL stopping_helper_unknown: expected busy=true actual=false"); failures += 1 }
        if idle != 0 { print("FAIL stopping_helper_unknown: expected idle=0 actual=\(idle)"); failures += 1 }
        if drains != [.cleanupUnknown] { print("FAIL stopping_helper_unknown: expected settle=cleanupUnknown"); failures += 1 }
        if completions != 0 { print("FAIL stopping_helper_unknown: stale completion"); failures += 1 }
        if failures > 0 { print("StoppingHelperCleanupRegression FAIL count=\(failures)"); exit(1) }
        print("StoppingHelperCleanupRegression PASS")
    }
}
