import Foundation
import Darwin

// Keep old callbacks for deliberate replay across generations.
@MainActor private final class Port: BrowserPlanningPort {
    var busy = false
    var requests = [BrowserProviderInput]()
    var callbacks = [@MainActor (Data?) -> Void]()
    var stops = [@MainActor () -> Void]()
    var immediate: Data?

    func start(_ input: BrowserProviderInput, completion: @escaping @MainActor (Data?) -> Void) {
        precondition(!busy)
        busy = true
        requests.append(input)
        callbacks.append(completion)
        if let immediate {
            self.immediate = nil
            busy = false
            completion(immediate)
            completion(Data())
        }
    }

    func stop(onIdle: @escaping @MainActor () -> Void) {
        stops.append(onIdle)
        callbacks.last!(Data())
    }

    func reply(_ data: Data?) {
        busy = false
        callbacks.last!(data)
    }

    func idle() {
        busy = false
        stops.last!()
    }
}

#if FAST_RESPONSE
private let entered = DispatchSemaphore(value: 0)
private let release = DispatchSemaphore(value: 0)
func fast_load(_ path: String) -> Bool { true }
func fast_browser(_ prompt: String, _ grammar: String) -> Int32 { fatalError("unexpected fallback") }
func fast_label(_ json: String) -> Int32 {
    entered.signal()
    release.wait()
    return 1
}
#endif

@main @MainActor
struct BrowserPortChecks {
    private static let opened = BrowserTarget(ref: UUID().uuidString, name: "First", expanded: true)!
    private static let closed = BrowserTarget(ref: UUID().uuidString, name: "Second<turn|>", expanded: false)!
    private static let input = prompt([opened, closed])
    private static let reversed = prompt([closed, opened])

    private static func prompt(_ items: [BrowserTarget]) -> BrowserPrompt {
        let page = BrowserObservation(snapshotID: UUID().uuidString, targets: items)!
        return BrowserPrompt("Fixture <|turn>control", page)!
    }

    private static func admission() {
        let port = Port()
        let planner = TrialPlanner(browserProvider: port, browserNow: { 1 })
        var denied = 0
        func reject(_ result: Data?) { precondition(result == nil); denied += 1 }
        for deadline: TimeInterval in [0, 1, .nan, .infinity, -.infinity] {
            planner.startBrowserProvider(input, deadline: deadline, onMalformed: { fatalError() },
                                         completion: reject)
        }
        for time: TimeInterval in [.nan, .infinity, -.infinity] {
            TrialPlanner(browserProvider: port, browserNow: { time })
                .startBrowserProvider(input, deadline: 2, completion: reject)
        }
        planner.startBrowserProvider(input, deadline: 2, spawn: { _, _, _ in fatalError() },
                                     onMalformed: { fatalError() }, completion: reject)
        port.busy = true
        planner.startBrowserProvider(input, deadline: 2, completion: reject)
        port.busy = false
        precondition(denied == 10 && port.requests.isEmpty && port.stops.isEmpty)
        planner.startBrowser(input, deadline: 2) { precondition($0 == .clarify) }
        planner.startBrowserProvider(input, deadline: 2, completion: reject)
        precondition(denied == 11 && port.requests.count == 1 && planner.busy)
        let sent = port.requests[0]
        precondition(sent.prompt.utf8.elementsEqual(input.prompt.utf8))
        precondition(sent.grammar == "root ::= [01B]" && sent.deadline == 2)
        port.reply(Data("1".utf8))
        precondition(!planner.busy)
    }

    private static func delivery() {
        let port = Port()
        var now: TimeInterval = 1
        let planner = TrialPlanner(browserProvider: port, browserNow: { now })
        func check(_ raw: Data?, _ expected: Data?, malformed: Int) {
            var errors = 0
            var values = [Data?]()
            planner.startBrowserProvider(input, deadline: 2, onMalformed: { errors += 1 }) {
                values.append($0)
            }
            precondition(planner.busy)
            port.reply(raw)
            port.callbacks.last!(Data())
            precondition(values == [expected] && errors == malformed && !planner.busy)
        }
        check(nil, nil, malformed: 0)
        check(Data([48]), Data(#"{"action":"unsupported"}"#.utf8), malformed: 0)
        check(Data([49]), Data(#"{"action":"clarify"}"#.utf8), malformed: 0)
        let valid = Data((String(repeating: " ", count: 255) + "B").utf8)
        check(valid, input.providerCanonical(Data([66]))!, malformed: 0)
        let foreign = reversed.providerCanonical(Data([65]))!
        for bad in [Data(), Data([65]), Data([66,66]), Data([255]), valid + Data([32]), foreign] {
            check(bad, nil, malformed: 1)
        }
        for late: TimeInterval in [2, 3, .nan, .infinity, -.infinity] {
            now = 1
            var count = 0
            planner.startBrowserProvider(input, deadline: 2, onMalformed: { fatalError() }) {
                precondition($0 == nil)
                count += 1
            }
            now = late
            port.reply(Data())
            precondition(count == 1 && !planner.busy)
        }
    }

    private static func reentrant() {
        let port = Port()
        let planner = TrialPlanner(browserProvider: port, browserNow: { 1 })
        var results = [BrowserPrompt.Choice]()
        port.immediate = Data([66])
        planner.startBrowserProvider(input, deadline: 2, onMalformed: { fatalError() }) { [weak planner] data in
            results.append(input.parse(data))
            guard let planner, !planner.busy else { fatalError() }
            planner.startBrowser(reversed, deadline: 2) { results.append($0) }
        }
        precondition(results == [.press(closed.ref)] && planner.busy && port.requests.count == 2)
        port.callbacks[0](Data([49]))
        port.reply(Data([65]))
        precondition(results == [.press(closed.ref), .press(closed.ref)] && !planner.busy)
    }

    private static func stopping() {
        let port = Port()
        let planner = TrialPlanner(browserProvider: port, browserNow: { 1 })
        var exits = [Int]()
        var results = [BrowserPrompt.Choice]()
        planner.startBrowserProvider(input, deadline: 2, onMalformed: { fatalError() }) { _ in fatalError() }
        planner.stop { [weak planner] in
            exits.append(1)
            guard let planner, !planner.busy else { fatalError() }
            planner.startBrowser(reversed, deadline: 2) { results.append($0) }
        }
        planner.stop { exits.append(2) }
        precondition(port.stops.count == 1 && exits.isEmpty && planner.busy)
        port.reply(Data([66]))
        var denied = 0
        planner.startBrowserProvider(input, deadline: 2) {
            precondition($0 == nil)
            denied += 1
        }
        precondition(denied == 1 && planner.busy && port.requests.count == 1)
        port.idle()
        precondition(planner.busy && port.requests.count == 2)
        port.stops[0]()
        port.callbacks[0](Data())
        precondition(exits.sorted() == [1,2] && results.isEmpty && planner.busy)
        port.reply(Data([65]))
        precondition(!planner.busy && results == [.press(closed.ref)])

        planner.startBrowser(input, deadline: 2) { _ in fatalError() }
        planner.stop { [weak planner] in
            planner?.stop { exits.append(4) }
            exits.append(3)
        }
        port.idle()
        precondition(port.stops.count == 2 && exits.sorted() == [1,2,3,4])
    }

    private static func lifetime() {
        weak var owner: TrialPlanner?
        weak var source: Port?
        do {
            let port = Port()
            let planner = TrialPlanner(browserProvider: port, browserNow: { 1 })
            owner = planner
            source = port
            planner.startBrowser(input, deadline: 2) { _ in fatalError() }
            planner.stop {}
            port.idle()
        }
        precondition(owner == nil && source == nil)
    }

    #if FAST_RESPONSE
    private static func autoOwnership() async {
        let owner = TrialPlanner()
        let other = TrialPlanner(browserProvider: Port(), browserNow: { 1 })
        while owner.fast.state == .loading { await Task.yield() }
        precondition(owner.fast.state == .ready)
        for cancel in [false, true] {
            var results = [AutoPlan?]()
            var exits = 0
            owner.startAuto("Fixture") { results.append($0) }
            await withCheckedContinuation { done in
                DispatchQueue.global().async { entered.wait(); done.resume() }
            }
            var denied = 0
            other.startBrowserProvider(input, deadline: 2) {
                precondition($0 == nil)
                denied += 1
            }
            other.stop { exits += 1 }
            precondition(denied == 1 && exits == 1 && owner.busy)
            if cancel {
                owner.stop { exits += 1 }
                owner.stop { exits += 1 }
                precondition(owner.busy && exits == 1)
            }
            release.signal()
            while owner.busy { await Task.yield() }
            precondition(results == (cancel ? [] : [.openSafari]))
            precondition(exits == (cancel ? 3 : 1))
        }
    }
    #endif

    static func main() async {
        alarm(20)
        admission()
        delivery()
        reentrant()
        stopping()
        lifetime()
        #if FAST_RESPONSE
        if FastResponse.enabled { await autoOwnership() }
        #endif
        print("Browser port checks OK")
    }
}
