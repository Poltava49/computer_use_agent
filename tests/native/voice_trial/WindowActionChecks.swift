import Foundation
import Darwin

// The worker owns observations. Main reads counters after clear and delivery.
private final class Fixture: WindowPort, @unchecked Sendable {
    private let lock = NSLock()
    private var time = 0.0
    var clock: Double {
        get { lock.withLock { time } }
        set { lock.withLock { time = newValue } }
    }
    var replies: [WindowObservation]
    var writes = 0
    var reads = 0
    var clears = 0
    var waits = 0
    var animating = false
    var ack = true
    var barrier = 0
    var lateRead = 0
    let reached = DispatchSemaphore(value: 0)
    let resume = DispatchSemaphore(value: 0)

    init(_ replies: [WindowObservation]) { self.replies = replies }

    func observe(_ plan: WindowPlan) -> WindowObservation {
        dispatchPrecondition(condition: .notOnQueue(.main))
        precondition(plan == .safari)
        reads += 1
        if reads == lateRead { clock = 30 }
        if reads == barrier {
            reached.signal()
            resume.wait()
        }
        let next = replies.removeFirst()
        if reads == 3 && animating && waits == 0 { return .ready }
        return next
    }

    func settle(milliseconds: Int, cancellation: DispatchSemaphore) {
        dispatchPrecondition(condition: .notOnQueue(.main))
        precondition(milliseconds == 350 && writes == 1 && reads == 2 && waits == 0)
        waits += 1
        if barrier == -1 {
            reached.signal()
            cancellation.wait()
        }
        clock = lateRead == -1 ? 15 : clock + Double(milliseconds) / 1000
    }

    func minimize() -> Bool {
        dispatchPrecondition(condition: .notOnQueue(.main))
        precondition(reads == 2 && writes == 0)
        writes += 1
        return ack
    }

    func clear() { clears += 1 }
}

@main
struct WindowActionChecks {
    @MainActor
    static func main() async {
        alarm(20)
        typealias Result = WindowAction.Result
        func check(_ replies: [WindowObservation], _ expected: Result, writes: Int = 0,
                   ack: Bool = true, start: Double = 5, click: Double = 6,
                   lateRead: Int = 0, animating: Bool = false,
                   expectedWaits: Int? = nil, plan: WindowPlan = .safari) async {
            let fake = Fixture(replies)
            fake.clock = start
            fake.ack = ack
            fake.animating = animating
            fake.lateRead = lateRead
            let action = WindowAction(port: fake, now: { fake.clock })
            let actual: Result = await withCheckedContinuation { done in
                action.prepare(plan, generation: 1, deadline: 30) { result in
                    guard case .proposed(let token) = result else {
                        done.resume(returning: result)
                        return
                    }
                    precondition(action.busy && !action.sent && fake.writes == 0)
                    action.confirm(UUID(), generation: 1)
                    action.confirm(token, generation: 2)
                    fake.clock = click
                    action.confirm(token, generation: 1)
                    action.confirm(token, generation: 1)
                }
            }
            precondition(actual == expected && !action.busy, "Expected \(expected), got \(actual)")
            if let expectedWaits { precondition(fake.waits == expectedWaits) }
            precondition(fake.writes == writes && fake.replies.isEmpty)
            precondition(fake.clears == (replies.isEmpty ? 0 : 1))
        }
        await check([], .unavailable, plan: .clarify)
        await check([], .unavailable, plan: .unsupported)
        await check([.unavailable], .unavailable)
        await check([.denied], .denied)
        await check([.minimized], .alreadyMinimized)
        await check([.ready, .minimized], .alreadyMinimized)
        await check([.ready, .unavailable], .stale)
        await check([.ready, .denied], .denied)
        await check([.ready, .ready], .stale, lateRead: 2)
        for (start, expiry) in [(5.0, 15.0), (25.0, 30.0)] {
            await check([.ready], .stale, start: start, click: expiry)
            await check([.ready], .stale, start: start, click: expiry.nextUp)
            await check([.ready, .ready, .minimized], .verified, writes: 1,
                        start: start, click: expiry.nextDown)
        }
        await check([.ready, .ready, .minimized], .verified, writes: 1,
                    click: 14.649, animating: true, expectedWaits: 1)
        await check([.ready, .ready, .minimized], .verified, writes: 1,
                    click: 14.65, expectedWaits: 0)
        await check([.ready, .ready], .unknown, writes: 1, lateRead: -1, expectedWaits: 1)
        await check([.ready, .ready, .minimized], .unknown, writes: 1, ack: false,
                    expectedWaits: 0)
        await check([.ready, .ready, .minimized], .unknown, writes: 1, lateRead: 3)
        for failure in [WindowObservation.ready, .denied, .unavailable] {
            await check([.ready, .ready, failure], .unknown, writes: 1)
        }
        for barrier in [2, 3, -1] {
            let fake = Fixture([.ready, .ready, .unavailable])
            fake.barrier = barrier
            let action = WindowAction(port: fake, now: { 5 })
            await withCheckedContinuation { done in
                action.prepare(.safari, generation: 1, deadline: 30) { result in
                    guard case .proposed(let token) = result else { fatalError("late delivery") }
                    action.confirm(token, generation: 1)
                    fake.reached.wait()
                    let sent = action.stop { done.resume() }
                    precondition(sent == (barrier != 2) && action.busy)
                    action.prepare(.calculator, generation: 2, deadline: 30) {
                        precondition($0 == .unavailable)
                    }
                    fake.resume.signal()
                }
            }
            precondition(!action.busy && fake.writes == (barrier == 2 ? 0 : 1) && fake.clears == 1)
            if barrier == -1 { precondition(fake.reads == 2) }
        }
        alarm(0)
    }
}
