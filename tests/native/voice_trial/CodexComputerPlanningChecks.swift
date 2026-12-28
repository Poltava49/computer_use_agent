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
        try "".write(to: directory.appendingPathComponent("codex_plan.py"), atomically: true, encoding: .utf8)
        let configuration = CodexComputerConfiguration(resources: directory,
                                                       codex: URL(fileURLWithPath: "/usr/bin/true"))!
        let codexLink = directory.appendingPathComponent("trusted-codex")
        try FileManager.default.createSymbolicLink(at: codexLink,
                                                  withDestinationURL: configuration.codex)
        check(CodexComputerConfiguration(resources: directory, codex: codexLink)?.codex
                == configuration.codex, "trusted executable resolved before use")
        let clock = Clock()
        let good = reply()
        let port = CodexComputerPlanningPort(configuration: configuration, now: clock.read) { invocation, _ in
            let frame = try! JSONSerialization.jsonObject(with: invocation.frame) as! [String: Any]
            check(Set(frame.keys) == ["schema_version", "prompt", "schema", "timeout_ms"], "frame keys")
            check((frame["timeout_ms"] as! Int) <= 10000, "bounded timeout")
            check((frame["prompt"] as! String).contains("Уточни"), "prompt in stdin frame")
            return CodexComputerOutput(reply: good)
        }
        if case .success(let bytes) = await execute(port, input()) {
            check(ComputerDecision.parse(bytes, for: input()) == .clarify("Какую вкладку выбрать?"), "validated decision")
        } else { preconditionFailure("valid reply rejected") }
        check(!port.busy, "idle after completion")
        let fractional = Data(String(data: good, encoding: .utf8)!
            .replacingOccurrences(of: "\"generation\":1", with: "\"generation\":1.0").utf8)
        for malformed in [fractional, reply(taskID: snapshot), reply(rejected: "private-content-canary"),
                          Data("{\"schema_version\":1,\"schema_version\":1}".utf8)] {
            let invalid = CodexComputerPlanningPort(configuration: configuration, now: clock.read) { _, _ in
                CodexComputerOutput(reply: malformed)
            }
            check(await execute(invalid, input()) == .failure(.protocolError), "invalid helper response")
        }
        let unknown = CodexComputerPlanningPort(configuration: configuration, now: clock.read) { _, _ in
            CodexComputerOutput(reply: good, cleanupKnown: false)
        }
        check(await execute(unknown, input()) == .failure(.cleanupUnknown), "unknown cleanup")
        check(unknown.busy, "quarantine blocks replacement")
        var falseIdle = false
        unknown.stop { falseIdle = true }
        check(!falseIdle, "cannot claim idle after unknown cleanup")
        check(await execute(unknown, input()) == .failure(.busy), "quarantine busy")
        let reportedCleanup = CodexComputerPlanningPort(configuration: configuration, now: clock.read) { _, _ in
            CodexComputerOutput(reply: reply(cleanup: true))
        }
        check(await execute(reportedCleanup, input()) == .failure(.cleanupUnknown), "helper cleanup unknown")
        check(reportedCleanup.busy && reportedCleanup.diagnostics?.cleanupFailed == true
                && reportedCleanup.diagnostics?.primaryReason == "complete", "primary and cleanup retained")
        let entered = DispatchSemaphore(value: 0), release = DispatchSemaphore(value: 0)
        let blocked = CodexComputerPlanningPort(configuration: configuration, now: clock.read) { _, cancellation in
            entered.signal(); release.wait()
            check(cancellation.cancelled, "stop flag visible before cleanup")
            return CodexComputerOutput(reply: good)
        }
        var staleCompletion = false
        blocked.start(input()) { _ in staleCompletion = true }
        let enteredResult = await Task.detached { waitForEntry(entered) }.value
        check(enteredResult, "fake worker entered")
        check(await execute(blocked, input()) == .failure(.busy), "busy does not replace active request")
        var idleCount = 0
        await withCheckedContinuation { continuation in
            blocked.stop { idleCount += 1 }
            blocked.stop { idleCount += 1; continuation.resume() }
            check(blocked.busy && idleCount == 0, "stop waits for cleanup")
            release.signal()
        }
        check(idleCount == 2 && !staleCompletion && !blocked.busy, "late reply discarded")
        let late = CodexComputerPlanningPort(configuration: configuration, now: clock.read) { _, _ in
            clock.set(111); return CodexComputerOutput(reply: good)
        }
        check(await execute(late, input()) == .failure(.deadline), "late completion rejected")
        clock.set(100)
        check(await execute(port, input(deadline: 99)) == .failure(.deadline), "expired request")
        // Real helper boundary, entirely local fake: no Codex process is started.
        let encoded = String(data: good, encoding: .utf8)!
        let helper = "import sys\nframe=sys.stdin.buffer.read()\nassert b'prompt' in frame\nsys.stdout.write(" + String(reflecting: encoded) + ")\n"
        try helper.write(to: configuration.helper, atomically: true, encoding: .utf8)
        let realPort = CodexComputerPlanningPort(configuration: configuration)
        let liveInput = input(deadline: ProcessInfo.processInfo.systemUptime + 5)
        if case .failure(let failure) = await execute(realPort, liveInput) {
            preconditionFailure("fake helper boundary failed: \(failure)")
        }
        check(!realPort.busy, "owned fake helper cleaned up")
        try "import sys\nsys.stdin.buffer.read()\nsys.stdout.buffer.write(b'x' * 2097152)\n".write(
            to: configuration.helper, atomically: true, encoding: .utf8)
        let oversized = CodexComputerPlanningPort(configuration: configuration)
        check(await execute(oversized, input(deadline: ProcessInfo.processInfo.systemUptime + 5))
                == .failure(.cleanupUnknown), "oversized helper has no child cleanup acknowledgement")
        check(oversized.busy, "oversized helper without acknowledgement remains quarantined")
        check(oversized.transportFailure == .protocolError, "primary output bound failure retained")
        // This fixture owns no Codex children; its explicit ACK proves that boundary.
        var cancellationReply = try JSONSerialization.jsonObject(with: good) as! [String: Any]
        cancellationReply["status"] = "cancelled"
        cancellationReply["reason"] = "cancelled"
        cancellationReply["response"] = NSNull()
        let cancellationJSON = String(data: try JSONSerialization.data(
            withJSONObject: cancellationReply, options: [.sortedKeys]), encoding: .utf8)!
        let cancellationHandler = "import signal,sys,pathlib\nACK=" + String(reflecting: cancellationJSON)
            + "\ndef stop(signum, frame):\n sys.stdout.write(ACK + '\\n')\n sys.stdout.flush()\n raise SystemExit(0)\n"
            + "signal.signal(signal.SIGTERM, stop)\nsys.stdin.buffer.read()\n"
        try (cancellationHandler + "while True: signal.pause()\n").write(
            to: configuration.helper, atomically: true, encoding: .utf8)
        let expiredHelper = CodexComputerPlanningPort(configuration: configuration)
        check(await execute(expiredHelper, input(deadline: ProcessInfo.processInfo.systemUptime + 1))
                == .failure(.deadline), "fake helper deadline")
        check(!expiredHelper.busy, "deadline helper cleaned up")
        let marker = directory.appendingPathComponent("started")
        let cancellableHelper = cancellationHandler + "pathlib.Path("
            + String(reflecting: marker.path) + ").touch()\nwhile True: signal.pause()\n"
        try cancellableHelper.write(to: configuration.helper, atomically: true, encoding: .utf8)
        let cancelledHelper = CodexComputerPlanningPort(configuration: configuration)
        var cancelledPublished = false
        cancelledHelper.start(input(deadline: ProcessInfo.processInfo.systemUptime + 5)) { _ in
            cancelledPublished = true
        }
        let markerDeadline = ProcessInfo.processInfo.systemUptime + 2
        while !FileManager.default.fileExists(atPath: marker.path)
                && ProcessInfo.processInfo.systemUptime < markerDeadline {
            try await Task.sleep(nanoseconds: 10000000)
        }
        check(FileManager.default.fileExists(atPath: marker.path), "fake helper launched")
        await withCheckedContinuation { continuation in
            cancelledHelper.stop { continuation.resume() }
        }
        check(!cancelledHelper.busy && !cancelledPublished, "real fake helper stop cleaned up")
        print("Codex computer planning checks passed")
    }
}
