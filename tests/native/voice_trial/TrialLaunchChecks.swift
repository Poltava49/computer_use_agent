@main
struct TrialLaunchChecks {
    static func main() {
        var gate = TrialLaunch()
        let initial = gate.generation
        precondition(!gate.submit(generation: initial, now: 0))
        gate.begin(now: 0)
        let first = gate.generation
        precondition(!gate.submit(generation: initial, now: 1))
        precondition(gate.active(first, now: 29.999))
        precondition(gate.submit(generation: first, now: 29.999))
        precondition(!gate.submit(generation: first, now: 29.999))
        precondition(!gate.active(first, now: 30))
        gate.end(systemAcknowledged: true)
        gate.begin(now: 100)
        let second = gate.generation
        precondition(!gate.submit(generation: first, now: 101))
        precondition(!gate.submit(generation: second, now: 130))
        gate.end(systemAcknowledged: false)
        precondition(!gate.locked)
        precondition(!gate.submit(generation: second, now: 129))
        gate.begin(now: 200)
        let third = gate.generation
        precondition(gate.submit(generation: third, now: 201))
        gate.end(systemAcknowledged: false)
        gate.begin(now: 202)
        precondition(gate.locked && !gate.active(third, now: 202))
        precondition(!gate.submit(generation: gate.generation, now: 202))

        var pause = TrialPause()
        let old = pause.arm(now: 0)
        precondition(!pause.consume(old, now: 1.499))
        let fresh = pause.arm(now: 1)
        precondition(!pause.consume(old, now: 1.5))
        precondition(!pause.consume(fresh, now: 2.499))
        precondition(pause.consume(fresh, now: 2.5))
        precondition(!pause.consume(fresh, now: 3))
    }
}
