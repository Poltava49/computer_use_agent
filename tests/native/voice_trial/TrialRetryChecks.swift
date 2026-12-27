@main
struct TrialRetryChecks {
    static func testEmptyFinalAfterPauseReplaysAudioOnce() {
        var retry = TrialRetry<Int>()
        precondition(retry.take(allowed: true) == nil)
        retry.paused(42)
        precondition(retry.take(allowed: true) == 42)
        precondition(retry.take(allowed: true) == nil)
        retry.paused(43)
        precondition(retry.take(allowed: false) == nil)
        precondition(retry.take(allowed: true) == nil)
        retry.paused(44)
        retry.clear()
        precondition(retry.take(allowed: true) == nil)
    }

    static func main() {
        testEmptyFinalAfterPauseReplaysAudioOnce()
    }
}
