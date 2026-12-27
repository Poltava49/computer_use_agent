import Foundation
import Darwin

#if !REAL_GEMMA
func fast_load(_ path: String) -> Bool { fatalError("unexpected warmup") }
func fast_browser(_ prompt: String, _ grammar: String) -> Int32 { fatalError("unexpected browser prediction") }

func fast_label(_ json: String) -> Int32 { fatalError("unmocked prediction") }
#endif

@main
struct FastChecks {
    @MainActor static func label(_ model: FastResponse, _ input: String) async -> String? {
        await withCheckedContinuation { result in
            model.start(input) { result.resume(returning: $0) }
        }
    }

    @MainActor static func main() async {
        alarm(120)
        var sample = SpeechEnd()
        sample.add(peak: 0.1, at: 1)
        precondition(sample.reliable(at: 1.1) && !sample.reliable(at: 2.5))
        sample.add(peak: 0, at: 1.25)
        precondition(sample.silent && sample.sampled != nil)
        var end = SpeechEnd()
        end.add(peak: 0, at: 1)
        precondition(!end.silent && end.elapsed(at: 1) == nil)
        end.add(peak: 0.012, at: 2)
        end.add(peak: 0, at: 2.249)
        precondition(!end.silent)
        end.add(peak: 0.2, at: 2.25)
        end.add(peak: 0, at: 2.499)
        precondition(!end.silent)
        end.add(peak: 0, at: 2.5)
        precondition(end.silent && end.elapsed(at: 2) == nil)
        precondition(end.elapsed(at: 3.249) == 999)
        precondition(end.elapsed(at: 3.25) == 1000)
        precondition(end.elapsed(at: 3.251) == 1001)
        end.add(peak: .nan, at: 4)
        precondition(!end.silent && end.elapsed(at: 4) == nil)

        let gate = DispatchSemaphore(value: 0)
        let entered = DispatchSemaphore(value: 0)
        let blocked = FastResponse(predict: { _ in
            entered.signal()
            gate.wait()
            return -1
        })
        blocked.start("первый") { _ in fatalError("late result") }
        await withCheckedContinuation { done in DispatchQueue.global().async { entered.wait(); done.resume() } }
        precondition(blocked.busy)
        let parallel = await label(blocked, "второй")
        precondition(parallel == nil && blocked.busy)
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            blocked.stop { done.resume() }
            precondition(blocked.busy)
            gate.signal()
        }
        precondition(!blocked.busy)
        let fake = FastResponse(predict: { json in
            let value = try! JSONDecoder().decode(String.self, from: Data(json.utf8))
            precondition(!value.isEmpty && value.unicodeScalars.count <= 256)
            return value == "строка\n\"" ? 7 : 4
        })
        for (input, expected) in [("", nil), (String(repeating: "я", count: 257), nil),
                                  ("строка\n\"", nil), (String(repeating: "я", count: 256), "minimize_calculator")] {
            let result = await label(fake, input)
            precondition(result == expected && !fake.busy)
        }
        print("FastChecks isolated OK")
        #if REAL_GEMMA
        precondition(!FastResponse.enabled)
        let path = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".cache/huggingface/hub/models--ggml-org--gemma-4-e2b-it-gguf/snapshots/"
                + "b4243c156154b6dca9324415f8c7ccc098b4aed1/gemma-4-E2B-it-Q8_0.gguf").path
        let cold = ProcessInfo.processInfo.systemUptime
        guard fast_load(path) else { exit(2) }
        print("load_ms=\(Int((ProcessInfo.processInfo.systemUptime - cold) * 1000))")
        let model = FastResponse()
        let cases = [("Открой приложение", "clarify"), ("Не сворачивай Safari", "unsupported"),
                     ("Запусти браузер", "open_safari"), ("Открой калькулятор", "open_calculator"),
                     ("Сверни Safari", "minimize_safari"), ("Убери калькулятор в док", "minimize_calculator"),
                     ("Запиши в черновик слово вечер", "edit_draft"), ("Запусти браузер и сверни его", "unsupported")]
        var ok = true
        for (i, item) in cases.enumerated() {
            let start = ProcessInfo.processInfo.systemUptime
            let result = await label(model, item.0)
            let ms = Int(ceil((ProcessInfo.processInfo.systemUptime - start) * 1000))
            print("synthetic=\(i) matched=\(result == item.1) actual=\(result ?? "none") model_ms=\(ms)")
            ok = ok && result == item.1
        }
        if !ok { exit(1) }
        #endif
    }
}
