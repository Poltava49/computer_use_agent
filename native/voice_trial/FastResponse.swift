import Foundation

struct SpeechEnd {
    static func measures(_ arguments: [String]) -> Bool {
        arguments.contains("--fast-response") || arguments.contains("--browser-trial")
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
@MainActor
final class FastResponse {
    static let enabled = CommandLine.arguments.contains("--fast-response")
    private let queue = DispatchQueue(label: "samantha.local", qos: .userInitiated)
    private var current: UUID?
    private var cancelled = false
    private var shutdown: (() -> Void)?
    var busy: Bool { current != nil }
    typealias Predict = @Sendable (String) -> Int32
    private let predict: Predict

    init(predict: Predict? = nil) {
        self.predict = predict ?? { fast_label($0) }
        if predict == nil && Self.enabled {
            let path = FileManager.default.homeDirectoryForCurrentUser
                .appendingPathComponent(".cache/huggingface/hub/models--ggml-org--gemma-4-e2b-it-gguf/snapshots/"
                    + "b4243c156154b6dca9324415f8c7ccc098b4aed1/gemma-4-E2B-it-Q8_0.gguf").path
            queue.async { _ = fast_load(path) }
        }
    }

    func start(_ request: String, completion: @escaping (String?) -> Void) {
        guard !busy, !request.isEmpty, request.unicodeScalars.count <= 256,
              let data = try? JSONEncoder().encode(request),
              let json = String(data: data, encoding: .utf8) else { completion(nil); return }
        let id = UUID()
        current = id
        queue.async { [predict] in
            let safe = json.replacingOccurrences(of: "<", with: "\\u003C")
                .replacingOccurrences(of: ">", with: "\\u003E")
            let label = Int(predict(safe))
            DispatchQueue.main.async { [weak self] in
                guard let self, self.current == id else { return }
                self.current = nil
                let stopped = self.cancelled
                self.cancelled = false
                let done = self.shutdown
                self.shutdown = nil
                let actions = ["unsupported", "open_safari", "open_calculator", "minimize_safari",
                               "minimize_calculator", "edit_draft", "clarify"]
                if !stopped { completion(actions.indices.contains(label) ? actions[label] : nil) }
                done?()
            }
        }
    }

    func stop(_ done: (() -> Void)?) {
        guard busy else { done?(); return }
        cancelled = true
        if let done { shutdown = done }
    }
}
#endif
