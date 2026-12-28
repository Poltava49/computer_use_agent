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

@main struct CodexComputerPlanningChecks {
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
        let helper = directory.appendingPathComponent("codex_plan.py")
        let marker = directory.appendingPathComponent("ready")
        var object = try JSONSerialization.jsonObject(with: reply(cleanup: true)) as! [String: Any]
        object["status"] = "cancelled"; object["reason"] = "cancelled"; object["response"] = NSNull()
        let encoded = String(data: try JSONSerialization.data(withJSONObject: object), encoding: .utf8)!
        let code = "import signal,sys,pathlib,time\n"
          + "def term(sig,frame):\n sys.stdout.write(" + String(reflecting: encoded)
          + ");sys.stdout.flush();sys.exit(0)\n"
          + "signal.signal(signal.SIGTERM,term)\nsys.stdin.buffer.read()\npathlib.Path("
          + String(reflecting: marker.path) + ").touch()\nwhile True: signal.pause()\n"
        try code.write(to: helper, atomically: true, encoding: .utf8)
        let configuration = CodexComputerConfiguration(resources: directory,
            codex: URL(fileURLWithPath: "/usr/bin/true"))!
        let port = CodexComputerPlanningPort(configuration: configuration)
        var completions = 0, idle = 0
        port.start(input(deadline: ProcessInfo.processInfo.systemUptime + 5)) { _ in completions += 1 }
        let until = ProcessInfo.processInfo.systemUptime + 2
        while !FileManager.default.fileExists(atPath: marker.path) && ProcessInfo.processInfo.systemUptime < until {
            try await Task.sleep(nanoseconds: 10000000)
        }
        check(FileManager.default.fileExists(atPath: marker.path), "fake helper ready before cancellation")
        let drained: ComputerPlannerDrain = await withCheckedContinuation { continuation in
            port.stop { idle += 1 }
            port.settle { continuation.resume(returning: $0) }
        }
        let unknown: Bool
        switch drained { case .cleanupUnknown: unknown = true; case .idle: unknown = false }
        print("SIGTERM cleanup reply: unknown=\(unknown) busy=\(port.busy) idle=\(idle) completions=\(completions)")
        fflush(stdout)
        check(unknown && port.busy && idle == 0 && completions == 0,
              "SIGTERM cleanup_failed reply must quarantine and settle cleanupUnknown without idle")
        print("SIGTERM cleanup reply checks passed")
    }
}
