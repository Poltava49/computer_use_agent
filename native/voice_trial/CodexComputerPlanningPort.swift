// Copyright 2026 Computer Use Agent contributors
import Darwin
import Foundation

struct CodexComputerConfiguration: Sendable {
    let python: URL
    let helper: URL
    let codex: URL

    init?(resources: URL, codex: URL = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".local/bin/codex")) {
        guard let python = TrialPython(resources: resources), codex.isFileURL,
              codex.path.hasPrefix("/"), !codex.path.contains("\0") else { return nil }
        let codex = codex.resolvingSymlinksInPath()
        guard FileManager.default.isExecutableFile(atPath: codex.path),
              (try? codex.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true
        else { return nil }
        let helper = resources.appendingPathComponent("codex_plan.py")
        guard (try? helper.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true
        else { return nil }
        self.python = python.executable
        self.helper = helper
        self.codex = codex
    }
}

final class CodexComputerCancellation: @unchecked Sendable {
    private let lock = NSLock()
    private var stopped = false
    var cancelled: Bool { lock.withLock { stopped } }
    func cancel() { lock.withLock { stopped = true } }
}

struct CodexComputerInvocation: Sendable {
    let configuration: CodexComputerConfiguration
    let frame: Data
    let deadline: TimeInterval
}

final class CodexComputerProcessHold: @unchecked Sendable {
    let process: Process
    init(_ process: Process) { self.process = process }
}

struct CodexComputerOutput: Sendable {
    let reply: Data?
    let failure: ComputerPlannerFailure?
    let cleanupKnown: Bool
    let hold: CodexComputerProcessHold?

    init(reply: Data? = nil, failure: ComputerPlannerFailure? = nil,
         cleanupKnown: Bool = true, hold: CodexComputerProcessHold? = nil) {
        self.reply = reply; self.failure = failure
        self.cleanupKnown = cleanupKnown; self.hold = hold
    }
}

struct CodexComputerDiagnostics: Equatable, Sendable {
    let primaryReason: String
    let counters: [String: Int]
    let firstRejectedEvent: String?
    let firstRejectedItem: String?
    let cleanupFailed: Bool
}

@MainActor
final class CodexComputerPlanningPort: ComputerPlanningPort {
    typealias Runner = @Sendable (CodexComputerInvocation, CodexComputerCancellation) -> CodexComputerOutput
    private final class Operation {
        let id = UUID()
        let input: ComputerPlannerInput
        let started: TimeInterval
        let cancellation = CodexComputerCancellation()
        var completion: (@MainActor (Result<Data, ComputerPlannerFailure>) -> Void)?
        var waiters: [@MainActor () -> Void] = []
        var settlers: [@MainActor (ComputerPlannerDrain) -> Void] = []
        var stopping = false
        init(_ input: ComputerPlannerInput, started: TimeInterval,
             completion: @escaping @MainActor (Result<Data, ComputerPlannerFailure>) -> Void) {
            self.input = input; self.started = started; self.completion = completion
        }
    }
    private let configuration: CodexComputerConfiguration
    private let runner: Runner
    private let now: () -> TimeInterval
    private var active: Operation?
    private var quarantined = false
    private var retainedHelper: CodexComputerProcessHold?
    private(set) var diagnostics: CodexComputerDiagnostics?
    private(set) var transportFailure: ComputerPlannerFailure?
    var busy: Bool { active != nil || quarantined }

    init(configuration: CodexComputerConfiguration,
         now: @escaping () -> TimeInterval = { ProcessInfo.processInfo.systemUptime },
         runner: @escaping Runner = { CodexComputerWorker.run($0, $1) }) {
        self.configuration = configuration; self.now = now; self.runner = runner
    }

    convenience init?(resources: URL, codex: URL = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".local/bin/codex")) {
        guard let configuration = CodexComputerConfiguration(resources: resources, codex: codex)
        else { return nil }
        self.init(configuration: configuration)
    }

    func start(_ input: ComputerPlannerInput,
               completion: @escaping @MainActor (Result<Data, ComputerPlannerFailure>) -> Void) {
        guard !busy else { completion(.failure(.busy)); return }
        let started = now()
        guard started.isFinite, input.deadline.isFinite else { completion(.failure(.protocolError)); return }
        guard started < input.deadline else { completion(.failure(.deadline)); return }
        guard
              let rendered = input.rendered(), rendered.prompt.utf8.count <= 131072,
              let schema = SystemUIJSON.object(rendered.schema, maxBytes: 131072)
        else { completion(.failure(.protocolError)); return }
        let deadline = min(input.deadline, started + 10)
        let timeout = max(1, Int((deadline - started) * 1000))
        let request: [String: Any] = ["schema_version": 1, "prompt": rendered.prompt,
            "schema": schema, "timeout_ms": min(10000, timeout)]
        guard let frame = try? JSONSerialization.data(withJSONObject: request, options: [.sortedKeys]),
              frame.count <= 262144 else { completion(.failure(.protocolError)); return }
        let operation = Operation(input, started: started, completion: completion)
        active = operation; diagnostics = nil; transportFailure = nil
        let invocation = CodexComputerInvocation(configuration: configuration, frame: frame, deadline: deadline)
        let token = operation.cancellation, id = operation.id, run = runner
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let result = run(invocation, token)
            Task { @MainActor [weak self] in self?.finish(id, result) }
        }
    }

    func stop(onIdle: @escaping @MainActor () -> Void) {
        guard let operation = active else {
            if !quarantined { onIdle() }
            return
        }
        operation.stopping = true
        operation.completion = nil
        operation.waiters.append(onIdle)
        operation.cancellation.cancel()
    }

    func settle(completion: @escaping @MainActor (ComputerPlannerDrain) -> Void) {
        guard let operation = active else {
            completion(quarantined ? .cleanupUnknown : .idle)
            return
        }
        operation.stopping = true
        operation.completion = nil
        operation.settlers.append(completion)
        operation.cancellation.cancel()
    }

    private func finish(_ id: UUID, _ output: CodexComputerOutput) {
        guard let operation = active, operation.id == id else { return }
        active = nil
        transportFailure = output.failure
        let decoded = output.reply.map { decode($0, input: operation.input) }
        if !output.cleanupKnown {
            quarantined = true; retainedHelper = output.hold
            operation.completion?(.failure(.cleanupUnknown))
            operation.settlers.forEach { $0(.cleanupUnknown) }
            return
        }
        if operation.stopping {
            // A reaped helper may still report failed cleanup of its Codex group.
            if output.failure == .cleanupUnknown || decoded == .failure(.cleanupUnknown) {
                quarantined = true
                operation.settlers.forEach { $0(.cleanupUnknown) }
                return
            }
            operation.waiters.forEach { $0() }
            operation.settlers.forEach { $0(.idle) }
            return
        }
        let delivered = now()
        guard delivered.isFinite, delivered >= operation.started,
              delivered < min(operation.input.deadline, operation.started + 10) else {
            operation.completion?(.failure(.deadline)); return
        }
        if let failure = output.failure {
            if failure == .cleanupUnknown { quarantined = true }
            operation.completion?(.failure(failure)); return
        }
        let result = decoded ?? .failure(.protocolError)
        if case .failure(.cleanupUnknown) = result { quarantined = true }
        operation.completion?(result)
    }

    nonisolated static func cleanupAcknowledged(_ data: Data) -> Bool {
        guard let root = SystemUIJSON.object(data, maxBytes: 1048576),
              let value = SystemUIValidation.fields(root,
                ["schema_version", "status", "reason", "response", "diagnostics"]),
              SystemUIValidation.integer(value["schema_version"]) == 1,
              let status = value["status"] as? String,
              ["completed", "failed", "cancelled"].contains(status),
              let reason = value["reason"] as? String,
              let report = readDiagnostics(value["diagnostics"], reason: reason),
              !report.cleanupFailed else { return false }
        if status == "completed" {
            return reason == "complete" && value["response"] is [String: Any]
        }
        return value["response"] is NSNull && (status != "cancelled" || reason == "cancelled")
    }

    private func decode(_ data: Data, input: ComputerPlannerInput) -> Result<Data, ComputerPlannerFailure> {
        guard let root = SystemUIJSON.object(data, maxBytes: 1048576),
              let value = SystemUIValidation.fields(root,
                ["schema_version", "status", "reason", "response", "diagnostics"]),
              SystemUIValidation.integer(value["schema_version"]) == 1,
              let status = value["status"] as? String, let reason = value["reason"] as? String,
              let diagnostic = Self.readDiagnostics(value["diagnostics"], reason: reason) else {
            return .failure(.protocolError)
        }
        diagnostics = diagnostic
        if diagnostic.cleanupFailed { return .failure(.cleanupUnknown) }
        if status == "completed" {
            guard reason == "complete", diagnostic.firstRejectedEvent == nil,
                  diagnostic.firstRejectedItem == nil,
                  diagnostic.counters.filter({ key, _ in
                      ["event.turn.failed", "event.error", "event.unknown", "item.error",
                       "item.command_execution", "item.file_change", "item.mcp_tool_call",
                       "item.collab_tool_call", "item.web_search", "item.unknown"].contains(key)
                  }).values.allSatisfy({ $0 == 0 }), let response = value["response"] as? [String: Any],
                  JSONSerialization.isValidJSONObject(response),
                  let bytes = try? JSONSerialization.data(withJSONObject: response, options: [.sortedKeys]),
                  ComputerDecision.parse(bytes, for: input) != nil else { return .failure(.protocolError) }
            return .success(bytes)
        }
        guard value["response"] is NSNull,
              status == "failed" || status == "cancelled" else { return .failure(.protocolError) }
        if status == "cancelled" && reason != "cancelled" { return .failure(.protocolError) }
        switch reason {
        case "cancelled": return status == "cancelled" ? .failure(.cancelled) : .failure(.protocolError)
        case "deadline": return .failure(.deadline)
        case "cleanup_failed": return .failure(.cleanupUnknown)
        case "forbidden_tool": return .failure(.forbiddenTool)
        case "provider_error", "io_failed": return .failure(.providerError)
        case "spawn_failed": return .failure(.unavailable)
        case "invalid_input", "protocol_error", "output_limit": return .failure(.protocolError)
        default: return .failure(.protocolError)
        }
    }

    nonisolated private static func readDiagnostics(_ raw: Any?, reason: String) -> CodexComputerDiagnostics? {
        guard ["complete", "invalid_input", "provider_error", "protocol_error", "forbidden_tool",
               "deadline", "cancelled", "output_limit", "spawn_failed", "cleanup_failed",
               "io_failed"].contains(reason) else { return nil }
        let events: Set<String> = ["thread.started", "turn.started", "turn.completed", "turn.failed",
            "error", "item.started", "item.updated", "item.completed", "unknown"]
        let items: Set<String> = ["agent_message", "reasoning", "todo_list", "error", "command_execution",
            "file_change", "mcp_tool_call", "collab_tool_call", "web_search", "unknown"]
        guard let value = SystemUIValidation.fields(raw,
                ["counters", "first_rejected_event", "first_rejected_item", "cleanup_failed"]),
              let counters = value["counters"] as? [String: Any],
              Set(counters.keys) == Set(events.map { "event." + $0 } + items.map { "item." + $0 }),
              let failed = SystemUIValidation.boolean(value["cleanup_failed"]) else { return nil }
        var typed: [String: Int] = [:]
        for (key, value) in counters {
            guard let count = SystemUIValidation.integer(value), count <= 65535 else { return nil }
            typed[key] = count
        }
        func fixed(_ raw: Any?, allowed: Set<String>) -> (Bool, String?) {
            if raw is NSNull { return (true, nil) }
            guard let text = raw as? String, allowed.contains(text) else { return (false, nil) }
            return (true, text)
        }
        let event = fixed(value["first_rejected_event"], allowed: events)
        let item = fixed(value["first_rejected_item"], allowed: items)
        guard event.0, item.0 else { return nil }
        return CodexComputerDiagnostics(primaryReason: reason, counters: typed, firstRejectedEvent: event.1,
            firstRejectedItem: item.1, cleanupFailed: failed)
    }
}

private enum CodexComputerWorker {
    static func run(_ invocation: CodexComputerInvocation,
                    _ cancellation: CodexComputerCancellation) -> CodexComputerOutput {
        let process = Process()
        let input = Pipe(), output = Pipe()
        let exited = DispatchSemaphore(value: 0)
        process.executableURL = invocation.configuration.python
        process.arguments = ["-I", "-S", "-B", invocation.configuration.helper.path,
                             "--codex", invocation.configuration.codex.path]
        process.environment = ProcessInfo.processInfo.environment.filter {
            ["HOME", "CODEX_HOME", "PATH", "TMPDIR", "LANG", "LC_ALL", "USER", "LOGNAME",
             "SHELL", "XDG_CONFIG_HOME"].contains($0.key)
        }
        process.standardInput = input; process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        process.terminationHandler = { _ in exited.signal() }
        let reader = output.fileHandleForReading, writer = input.fileHandleForWriting
        let handles = [input.fileHandleForReading, writer, reader, output.fileHandleForWriting]
        guard fcntl(writer.fileDescriptor, F_SETNOSIGPIPE, 1) != -1,
              nonblocking(writer.fileDescriptor), nonblocking(reader.fileDescriptor) else {
            let known = close(handles)
            return CodexComputerOutput(failure: .unavailable, cleanupKnown: known)
        }
        if cancellation.cancelled || ProcessInfo.processInfo.systemUptime >= invocation.deadline {
            let known = close(handles)
            return CodexComputerOutput(failure: cancellation.cancelled ? .cancelled : .deadline,
                                       cleanupKnown: known)
        }
        do { try process.run() } catch {
            let known = close(handles)
            return CodexComputerOutput(failure: .unavailable, cleanupKnown: known)
        }
        let parentClosed = close([input.fileHandleForReading, output.fileHandleForWriting])
        let result = exchange(invocation, cancellation, process, reader, writer)
        var known = parentClosed
        if process.isRunning {
            // Process owns the child relationship; never signal a remembered raw PID.
            process.terminate()
            known = exited.wait(timeout: .now() + 2) == .success && known
        }
        if process.isRunning { known = false }
        // The helper reports cleanup of its own Codex group after handling TERM.
        // Reaping only the helper is not evidence that that group was drained.
        let reply = known ? drain(reader, initial: result.reply ?? Data()) : nil
        let pipesClosed = close(result.writerClosed ? [reader] : [reader, writer])
        known = known && pipesClosed && reply.map(CodexComputerPlanningPort.cleanupAcknowledged) == true
        guard known else {
            return CodexComputerOutput(reply: reply, failure: result.failure ?? .cleanupUnknown,
                cleanupKnown: false, hold: process.isRunning ? CodexComputerProcessHold(process) : nil)
        }
        if let failure = result.failure { return CodexComputerOutput(reply: reply, failure: failure) }
        guard process.terminationReason == .exit, process.terminationStatus == 0 else {
            return CodexComputerOutput(failure: .providerError)
        }
        return CodexComputerOutput(reply: reply)
    }

    private static func drain(_ reader: FileHandle, initial: Data) -> Data? {
        var data = initial
        let deadline = ProcessInfo.processInfo.systemUptime + 0.2
        while ProcessInfo.processInfo.systemUptime < deadline {
            var bytes = [UInt8](repeating: 0, count: 4096)
            let count = Darwin.read(reader.fileDescriptor, &bytes, bytes.count)
            if count == 0 { return data }
            if count > 0 {
                guard data.count + count <= 1048576 else { return nil }
                data.append(contentsOf: bytes.prefix(count))
            } else if errno == EAGAIN || errno == EINTR {
                var descriptor = pollfd(fd: reader.fileDescriptor, events: Int16(POLLIN), revents: 0)
                _ = poll(&descriptor, 1, 10)
            } else { return nil }
        }
        return nil
    }

    private static func nonblocking(_ descriptor: Int32) -> Bool {
        let flags = fcntl(descriptor, F_GETFL)
        return flags != -1 && fcntl(descriptor, F_SETFL, flags | O_NONBLOCK) != -1
    }

    private static func close(_ handles: [FileHandle]) -> Bool {
        var known = true
        for handle in handles {
            do { try handle.close() } catch { known = false }
        }
        return known
    }

    private struct Exchange {
        var reply: Data?
        var failure: ComputerPlannerFailure?
        var writerClosed = false
    }

    private static func exchange(_ invocation: CodexComputerInvocation,
                                 _ cancellation: CodexComputerCancellation,
                                 _ process: Process, _ reader: FileHandle,
                                 _ writer: FileHandle) -> Exchange {
        var result = Exchange()
        var sent = 0
        var received = Data()
        var eof = false
        var previous = ProcessInfo.processInfo.systemUptime
        while true {
            let current = ProcessInfo.processInfo.systemUptime
            if cancellation.cancelled { result.failure = .cancelled; return result }
            guard current.isFinite, current >= previous, current < invocation.deadline else {
                result.failure = .deadline; return result
            }
            previous = current
            if sent == invocation.frame.count && !result.writerClosed {
                do { try writer.close(); result.writerClosed = true }
                catch { result.failure = .cleanupUnknown; return result }
            }
            if eof && !process.isRunning { result.reply = received; return result }
            var descriptors = [
                pollfd(fd: eof ? -1 : reader.fileDescriptor, events: Int16(POLLIN), revents: 0),
                pollfd(fd: result.writerClosed ? -1 : writer.fileDescriptor,
                       events: Int16(POLLOUT), revents: 0)
            ]
            let polled = poll(&descriptors, nfds_t(descriptors.count), 10)
            if polled < 0 {
                if errno == EINTR { continue }
                result.failure = .providerError; return result
            }
            if descriptors[1].revents & Int16(POLLOUT) != 0 {
                let written = invocation.frame.withUnsafeBytes { bytes in
                    Darwin.write(writer.fileDescriptor, bytes.baseAddress!.advanced(by: sent),
                                 min(4096, invocation.frame.count - sent))
                }
                if written > 0 { sent += written }
                else if written < 0 && errno != EAGAIN && errno != EINTR {
                    result.failure = .providerError; return result
                }
            } else if descriptors[1].revents & Int16(POLLERR | POLLHUP | POLLNVAL) != 0 {
                result.failure = .providerError; return result
            }
            if descriptors[0].revents & Int16(POLLIN | POLLHUP) != 0 {
                var bytes = [UInt8](repeating: 0, count: 4096)
                let count = Darwin.read(reader.fileDescriptor, &bytes, bytes.count)
                if count > 0 {
                    guard received.count + count <= 1048576 else {
                        result.failure = .protocolError; return result
                    }
                    received.append(contentsOf: bytes.prefix(count))
                    result.reply = received
                } else if count == 0 { eof = true }
                else if errno != EAGAIN && errno != EINTR {
                    result.failure = .providerError; return result
                }
            } else if descriptors[0].revents & Int16(POLLERR | POLLNVAL) != 0 {
                result.failure = .providerError; return result
            }
        }
    }
}
