import Foundation
import OSLog

struct SpeechEnd {
    static func fastEndpoint(_ arguments: [String]) -> Bool {
        arguments.contains("--fast-response") ||
            (arguments.count == 2 && !arguments[0].isEmpty && arguments[1] == "--computer-use")
    }

    static func measures(_ arguments: [String]) -> Bool {
        fastEndpoint(arguments) || arguments.contains("--browser-trial")
    }

    private(set) var voiced: TimeInterval?
    private(set) var sampled: TimeInterval?

    mutating func add(peak: Float, at time: TimeInterval) {
        guard peak.isFinite, time.isFinite else { self = Self(); return }
        sampled = time
        if peak >= 0.012 { voiced = time }
    }

    func reliable(at now: TimeInterval) -> Bool {
        guard let sampled, voiced != nil else { return false }
        return now >= sampled && now <= sampled + 0.15
    }

    var silent: Bool {
        guard let voiced, let sampled else { return false }
        return sampled >= voiced + 0.250
    }

    func elapsed(at now: TimeInterval) -> Int? {
        guard let voiced, now >= voiced else { return nil }
        return Int(ceil(((now - voiced) * 1_000_000_000).rounded() / 1_000_000))
    }
}

#if FAST_RESPONSE
// Cancellation retains the serial owner until prediction and context cleanup end.
private final class FastJob: @unchecked Sendable {
    private let lock = NSLock()
    private var cancelled = false
    func cancel() { lock.lock(); cancelled = true; lock.unlock() }
    func valid() -> Bool { lock.lock(); defer { lock.unlock() }; return !cancelled }
}

@MainActor
final class FastResponse {
    enum State: Equatable { case loading, ready, failed }
    enum Phase: String, Sendable { case load, browser }
    typealias Predict = @Sendable (String) -> Int32
    typealias BrowserPredict = @Sendable (String, String) -> Int32
    typealias Load = @Sendable () -> Bool
    typealias Clock = @Sendable () -> TimeInterval
    typealias Measure = @Sendable (Phase, Int) -> Void

    static let enabled = CommandLine.arguments.contains("--fast-response")
    static let shared = FastResponse()
    private let queue = DispatchQueue(label: "samantha.local", qos: .userInitiated)
    private var current: (UUID, FastJob)?
    private var waiters: [() -> Void] = []
    private(set) var state: State
    var busy: Bool { current != nil }
    private let predict: Predict
    private let browserPredict: BrowserPredict
    private let now: Clock
    private let measure: Measure

    init(predict: Predict? = nil, browserPredict: BrowserPredict? = nil,
         load: Load? = nil,
         now: @escaping Clock = { ProcessInfo.processInfo.systemUptime },
         measure: @escaping Measure = { phase, ms in
             let logger = Logger(subsystem: "org.computer-use-agent.samantha-voice-trial", category: "trial")
             logger.notice("event=resident_\(phase.rawValue, privacy: .public) ms=\(ms, privacy: .public)")
         }) {
        self.predict = predict ?? { fast_label($0) }
        self.browserPredict = browserPredict ?? { fast_browser($0, $1) }
        self.now = now
        self.measure = measure
        // Explicit predictors are test adapters and require no real warmup.
        if load == nil && (predict != nil || browserPredict != nil) {
            state = .ready
        } else if load != nil || Self.enabled {
            state = .loading
            let warm: Load = load ?? {
                let path = FileManager.default.homeDirectoryForCurrentUser
                    .appendingPathComponent(".cache/huggingface/hub/models--ggml-org--gemma-4-e2b-it-gguf/snapshots/"
                        + "b4243c156154b6dca9324415f8c7ccc098b4aed1/gemma-4-E2B-it-Q8_0.gguf").path
                return fast_load(path)
            }
            queue.async { [weak self] in
                let started = now()
                let loaded = warm()
                let ended = now()
                if started.isFinite, ended.isFinite, ended >= started {
                    measure(.load, Int(ceil(((ended - started) * 1_000_000_000).rounded() / 1_000_000)))
                }
                DispatchQueue.main.async { [weak self] in self?.state = loaded ? .ready : .failed }
            }
        } else {
            state = .failed
        }
    }

    func start(_ request: String, completion: @escaping (String?) -> Void) {
        guard !busy, (state == .ready || !Self.enabled), !request.isEmpty,
              request.unicodeScalars.count <= 256,
              let data = try? JSONEncoder().encode(request),
              let json = String(data: data, encoding: .utf8) else { completion(nil); return }
        let safe = json.replacingOccurrences(of: "<", with: "\\u003C")
            .replacingOccurrences(of: ">", with: "\\u003E")
        perform(deadline: .infinity, phase: nil, work: { [predict] in predict(safe) }) { label in
            let actions = ["unsupported", "open_safari", "open_calculator", "minimize_safari",
                           "minimize_calculator", "edit_draft", "clarify"]
            completion(label.flatMap { actions.indices.contains(Int($0)) ? actions[Int($0)] : nil })
        }
    }

    func startBrowser(_ prompt: String, grammar: String, deadline: TimeInterval,
                      completion: @escaping (Data?) -> Void) {
        guard !busy, state == .ready, deadline.isFinite, now() < deadline,
              !prompt.isEmpty, prompt.utf8.count <= 32768,
              !prompt.utf8.contains(0), !grammar.utf8.contains(0),
              grammar.utf8.count <= 32 else { completion(nil); return }
        perform(deadline: deadline, phase: .browser,
                work: { [browserPredict] in browserPredict(prompt, grammar) }) { code in
            guard let code, code >= 0, code <= 127 else { completion(nil); return }
            completion(Data([UInt8(code)]))
        }
    }

    private func perform(deadline: TimeInterval, phase: Phase?,
                         work: @escaping @Sendable () -> Int32,
                         completion: @escaping (Int32?) -> Void) {
        let id = UUID()
        let job = FastJob()
        current = (id, job)
        queue.async { [now, measure] in
            let started = now()
            let computed = job.valid() && started < deadline
            let output: Int32? = computed ? work() : nil
            let ended = now()
            if computed, let phase, started.isFinite, ended.isFinite, ended >= started {
                measure(phase, Int(ceil(((ended - started) * 1_000_000_000).rounded() / 1_000_000)))
            }
            DispatchQueue.main.async { [weak self] in
                guard let self, self.current?.0 == id else { return }
                self.current = nil
                let waiters = self.waiters
                self.waiters = []
                if job.valid() { completion(self.now() < deadline ? output : nil) }
                waiters.forEach { $0() }
            }
        }
    }

    func stop(_ done: (() -> Void)?) {
        guard let (_, job) = current else { done?(); return }
        job.cancel()
        if let done { waiters.append(done) }
    }
}
#endif
