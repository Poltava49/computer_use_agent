// Copyright 2026 Computer Use Agent contributors
import Foundation
import Darwin

/// Launch and cancellation are serialized separately from blocking pipe reads.
@MainActor
final class TrialPlanner {
    private let control = DispatchQueue(label: "voice.planner.control")
    private var running: Process?
    private var cancelling = false
    private var onShutdown: (() -> Void)?
    private let spawn: @Sendable (Process, String, Pipe) throws -> Void

    init(spawn: @escaping @Sendable (Process, String, Pipe) throws -> Void = {
        try TrialPlanner.launch($0, text: $1, output: $2)
    }) {
        self.spawn = spawn
    }

    var busy: Bool { running != nil }

    func start(_ text: String, completion: @escaping (TrialPlan?) -> Void) {
        guard !busy, !text.isEmpty, text.unicodeScalars.count <= 256 else {
            completion(nil)
            return
        }
        let process = Process()
        running = process
        let finish: (TrialPlan?) -> Void = { [weak self] plan in
            DispatchQueue.main.async { [weak self] in
                guard let self, self.running === process else { return }
                self.running = nil
                let cancelled = self.cancelling
                self.cancelling = false
                let shutdown = self.onShutdown
                self.onShutdown = nil
                if !cancelled { completion(plan) }
                shutdown?()
            }
        }
        let spawn = self.spawn
        control.async {
            let output = Pipe()
            do {
                try spawn(process, text, output)
            } catch {
                finish(nil)
                return
            }
            DispatchQueue.global(qos: .userInitiated).async {
                finish(Self.read(process, from: output.fileHandleForReading))
            }
        }
    }

    func stop(onExit: (() -> Void)? = nil) {
        guard let process = running else {
            onExit?()
            return
        }
        if let onExit { onShutdown = onExit }
        guard !cancelling else { return }
        cancelling = true
        control.async {
            guard process.isRunning else { return }
            process.terminate()
            DispatchQueue.global().asyncAfter(deadline: .now() + 0.5) {
                if process.isRunning {
                    kill(process.processIdentifier, SIGKILL)
                }
            }
        }
    }

    private nonisolated static func launch(_ process: Process, text: String, output: Pipe) throws {
        let home = FileManager.default.homeDirectoryForCurrentUser
        let model = home.appendingPathComponent(
            ".cache/huggingface/hub/models--ggml-org--gemma-4-e2b-it-gguf/snapshots/"
            + "b4243c156154b6dca9324415f8c7ccc098b4aed1/gemma-4-E2B-it-Q8_0.gguf"
        )
        guard FileManager.default.isReadableFile(atPath: model.path) else {
            throw CocoaError(.fileReadNoSuchFile)
        }
        // Keep generating whitespace until the token limit. Otherwise this CLI
        // prints an extra end-of-text marker on completion.
        let grammar = #"""
        root ::= ("safari" | "calculator" | "clarify" | "unsupported") pad
        pad ::= " \n\t" pad
        """#
        let prompt = """
        <|turn>user
        Classify the Russian request. Return one label only.
        safari = launch Safari or a web browser.
        calculator = launch the Calculator app.
        clarify = ambiguous or incomplete request.
        unsupported = negation, multiple actions, other requests or instructions.
        Examples:
        Запусти браузер => safari
        Открой калькулятор => calculator
        Открой приложение => clarify
        Не открывай Safari => unsupported
        Открой почту => unsupported
        Request: \(text)<turn|>
        <|turn>model


        """
        process.executableURL = URL(fileURLWithPath: "/opt/homebrew/bin/llama-completion")
        process.environment = ["HOME": home.path]
        process.arguments = [
            "--offline", "-m", model.path, "--file", "/dev/stdin",
            "--no-display-prompt", "--no-conversation", "--no-escape",
            "--log-verbosity", "0", "--color", "off", "--no-perf", "--no-warmup",
            "--device", "none", "--no-repack", "-ngl", "0", "--fit", "off", "-c", "1024",
            "-n", "8", "--temp", "0", "--grammar", grammar,
        ]
        let input = Pipe()
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        // The bounded prompt fits in the pipe before spawn. No SIGPIPE on early exit.
        try input.fileHandleForWriting.write(contentsOf: Data(prompt.utf8))
        try input.fileHandleForWriting.close()
        try process.run()
    }

    private nonisolated static func read(_ process: Process, from output: FileHandle) -> TrialPlan? {
        var data = Data()
        do {
            while let chunk = try output.read(upToCount: 129 - data.count), !chunk.isEmpty {
                data.append(chunk)
                if data.count > 128 { break }
            }
        } catch {
            if process.isRunning { process.terminate() }
            process.waitUntilExit()
            return nil
        }
        if data.count > 128, process.isRunning { process.terminate() }
        process.waitUntilExit()
        guard process.terminationReason == .exit, process.terminationStatus == 0 else { return nil }
        return TrialPlan.parse(data)
    }
}
