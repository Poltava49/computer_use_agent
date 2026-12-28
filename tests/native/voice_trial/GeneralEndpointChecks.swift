// Copyright 2026 Computer Use Agent contributors
import Foundation

#if FAST_RESPONSE
func fast_load(_ path: String) -> Bool { fatalError("unexpected model warmup") }
func fast_label(_ json: String) -> Int32 { fatalError("unexpected prediction") }
func fast_browser(_ prompt: String, _ grammar: String) -> Int32 { fatalError("unexpected browser prediction") }
#endif

@main private struct GeneralEndpointChecks {
    static var count = 0
    static func check(_ value: Bool, _ label: String) {
        count += 1
        precondition(value, label)
    }
    static func arguments() {
        let cases: [([String], Bool, Bool)] = [
            (["app", "--computer-use"], true, true),
            (["/path with spaces/app", "--computer-use"], true, true),
            (["not-a-file", "--computer-use"], true, true),
            ([], false, false), (["app"], false, false),
            (["--computer-use"], false, false), (["", "--computer-use"], false, false),
            (["app", "--computer-use", "extra"], false, false),
            (["app", "--computer-use", "--computer-use"], false, false),
            (["app", "extra", "--computer-use"], false, false),
            (["app --computer-use"], false, false),
            (["app", "--computer-use "], false, false),
            (["app", "--fast-response"], true, true),
            (["--fast-response"], true, true),
            (["app", "--computer-use", "--fast-response"], true, true),
            (["app", "--browser-trial"], false, true),
            (["--browser-trial"], false, true),
            (["app", "--computer-use", "--browser-trial"], false, true)
        ]
        for (args, fast, measure) in cases {
            check(SpeechEnd.fastEndpoint(args) == fast, "endpoint argv")
            check(SpeechEnd.measures(args) == measure, "measurement argv")
        }
    }
    static func silence() {
        check(TrialPlan.request("Саманта, покажи новый отчёт") != nil, "strict request")
        var end = SpeechEnd()
        end.add(peak: 0.012, at: 0)
        end.add(peak: 0, at: 0.249)
        check(end.reliable(at: 0.249) && !end.silent, "249ms")
        end.add(peak: 0, at: 0.250)
        check(end.reliable(at: 0.250) && end.silent, "250ms")
        check(end.reliable(at: 0.400), "freshness boundary")
        check(!end.reliable(at: 0.4001), "expired sample")
        check(!end.reliable(at: 0.249), "clock before sample")
        var resumed = SpeechEnd()
        resumed.add(peak: 0.1, at: 0)
        resumed.add(peak: 0, at: 0.249)
        resumed.add(peak: 0.1, at: 0.250)
        resumed.add(peak: 0, at: 0.499)
        check(resumed.reliable(at: 0.499) && !resumed.silent, "resumed249")
        resumed.add(peak: 0, at: 0.500)
        check(resumed.reliable(at: 0.500) && resumed.silent, "resumed250")
        var neverVoiced = SpeechEnd()
        neverVoiced.add(peak: 0, at: 0.250)
        check(!neverVoiced.reliable(at: 0.250) && !neverVoiced.silent, "unvoiced")
        for (peak, time) in [(Float.nan, 1.0), (Float.infinity, 1.0),
                             (Float(0), Double.nan), (Float(0), Double.infinity)] {
            var invalid = end
            invalid.add(peak: peak, at: time)
            check(!invalid.reliable(at: 1) && !invalid.silent, "invalid resets")
            check(invalid.sampled == nil && invalid.voiced == nil, "invalid clears")
        }
    }
    static func fallbackAndTokens() {
        for name in ["Саманта", " САМАНТА, ", "Саманта."] {
            check(TrialPlan.request(name) == nil, "name not request")
            var pause = TrialPause()
            let token = pause.armPartial(now: 0, partial: name)!
            check(pause.delay == 5 && !pause.consume(token, now: 0.250), "name no fast pause")
            check(!pause.consume(token, now: 4.999), "name before5")
            check(pause.consume(token, now: 5), "name at5")
            check(!pause.consume(token, now: 6), "name one shot")
        }
        let wrong = ["", " \t\n", "\u{0001}", "Samantha открой", "Самантаже открой",
                     "Ой, Саманта открой", "Саманта, ...",
                     "Саманта " + String(repeating: "а", count: 249)]
        for text in wrong { check(TrialPlan.request(text) == nil, "wrong/long request") }
        for text in ["Саманта. открой", "Саманта: открой"] {
            check(TrialPlan.request(text) == "открой", "agreed wake separator")
        }
        var fallback = TrialPause()
        let first = fallback.armPartial(now: 0, partial: "Саманта, покажи отчёт")!
        var missing = SpeechEnd()
        missing.add(peak: 0, at: 0.250)
        check(!missing.reliable(at: 0.250), "fallback no audio evidence")
        check(fallback.delay == 1.5 && !fallback.consume(first, now: 0.250), "fallback not250")
        for blank in ["", " \t\n", "\u{0001}"] {
            check(fallback.armPartial(now: 0.5, partial: blank) == nil, "blank no token")
            check(fallback.matches(first), "blank keeps existing pause")
        }
        check(!fallback.consume(first, now: 1.499), "fallback before due")
        check(fallback.consume(first, now: 1.5), "fallback due")
        let old = fallback.armPartial(now: 2, partial: "Саманта")!
        let next = fallback.armPartial(now: 3, partial: "Саманта, новое поручение")!
        check(!fallback.matches(old) && !fallback.consume(old, now: 7), "stale token")
        check(fallback.matches(next) && !fallback.consume(next, now: 4.499), "new token owns due")
        fallback.clear()
        check(!fallback.matches(next) && !fallback.consume(next, now: 8), "cancelled token")
        let fresh = fallback.armPartial(now: 9, partial: "Саманта, другое поручение")!
        check(!fallback.consume(next, now: 20), "late callback after restart")
        check(fallback.matches(fresh), "late token leaves new token")
    }
    static func main() {
        arguments(); silence(); fallbackAndTokens()
        print("GeneralEndpointChecks PASS checks=\(count)")
    }
}
