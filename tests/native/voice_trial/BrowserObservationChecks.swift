// Copyright 2026 Computer Use Agent contributors
import Foundation

// The test runs on a single thread, including all injected callbacks.
private final class FakeSource: BrowserSource, @unchecked Sendable {
    var clock = 1.0
    var readCost = 0.0
    var checkCost = 0.0
    var targets: [BrowserTarget]?
    var live: BrowserTarget?
    var ack = true
    var events = [String]()
    var presses = [String]()
    var lastDeadline = 0.0

    func read(deadline: TimeInterval) -> [BrowserTarget]? {
        events.append("read")
        clock += readCost
        return targets
    }

    func current(targetRef: String, deadline: TimeInterval) -> BrowserTarget? {
        events.append("current")
        lastDeadline = deadline
        clock += checkCost
        return live
    }

    func press(targetRef: String) -> Bool {
        events.append("press")
        presses.append(targetRef)
        return ack
    }

    func clear() { events.append("clear") }
}

@main
struct BrowserObservationChecks {
    static func main() {
        schema()
        documentScope()
        traversal()
        lifecycle()
        deadlines()
        print("BrowserObservationChecks OK")
    }

    static func schema() {
        let id = UUID().uuidString
        let valid = String(repeating: "🌊", count: 64)
        precondition(BrowserTarget(ref: id, name: valid, expanded: false) != nil)
        for name in ["", " ", valid + "а"] {
            precondition(BrowserTarget(ref: id, name: name, expanded: false) == nil)
        }
        let targets = (1...17).map { BrowserTarget(ref: UUID().uuidString, name: "\($0)", expanded: false)! }
        for count in [0, 1, 16, 17] {
            let snapshot = BrowserObservation(snapshotID: id, targets: Array(targets.prefix(count)))
            precondition((snapshot != nil) == (1...16).contains(count))
        }
        precondition(BrowserObservation(snapshotID: id, targets: [targets[0], targets[0]]) == nil)
        for bad in ["", "bad", id + "-", String(repeating: "z", count: 36)] {
            precondition(BrowserTarget(ref: bad, name: "а", expanded: false) == nil)
            precondition(BrowserObservation(snapshotID: bad, targets: [targets[0]]) == nil)
        }
    }

    static func documentScope() {
        let area = BrowserTreeNode(role: "AXWebArea", children: [])
        let group = BrowserTreeNode(role: "AXGroup", children: [])
        precondition(BrowserTree.webArea(in: [0: group]) == nil)
        precondition(BrowserTree.webArea(in: [0: group, 1: area]) == 1)
        precondition(BrowserTree.webArea(in: [0: group, 1: area, 2: area]) == nil)
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let allowed = root.appendingPathComponent("Local file.html")
        let same = root.appendingPathComponent("child/../Local file.html")
        precondition(BrowserDocument.matches(same, allowed: allowed))
        let hosted = URL(string: "file://example.invalid" + allowed.absoluteString.dropFirst(7))!
        for other in [hosted, root.appendingPathComponent("Other.html"),
                      URL(string: "https://example.invalid/Local%20file.html")!] {
            precondition(!BrowserDocument.matches(other, allowed: allowed))
            precondition(!BrowserDocument.matches(allowed, allowed: other))
        }
    }

    static func traversal() {
        for size in [512, 513] {
            let tree = BrowserTree.walk(root: 0) { id in
                BrowserTreeNode(role: "AXGroup", children: id == 0 ? Array(1..<size) : [])
            }
            precondition(tree?.count == (size == 512 ? 512 : nil))
        }
        for depth in [32, 33] {
            let tree = BrowserTree.walk(root: 0) { id in
                BrowserTreeNode(role: "AXGroup", children: id < depth ? [id + 1] : [])
            }
            precondition((tree != nil) == (depth == 32))
        }
        precondition(BrowserTree.walk(root: 0) { id in
            BrowserTreeNode(role: "AXGroup", children: [1 - id])
        } == nil)
        precondition(BrowserTree.walk(root: 0) { id in
            id == 0 ? BrowserTreeNode(role: "AXGroup", children: [1, 2]) : nil
        } == nil)
    }

    static func lifecycle() {
        let source = FakeSource()
        let port = BrowserObservationPort(source: source, now: { source.clock })
        let ref = UUID().uuidString
        let target = BrowserTarget(ref: ref, name: "Озеро", expanded: false)!
        let expanded = BrowserTarget(ref: ref, name: target.name, expanded: true)!
        source.targets = [target]
        source.live = target
        let first = port.observe(deadline: 12)!
        let id = port.observe(deadline: 12)!.snapshotID
        precondition(first.snapshotID != id)
        func validate() -> BrowserValidation {
            port.validate(snapshotID: id, targetRef: ref, deadline: 20)
        }
        func reject(_ snapshot: String, _ key: String) {
            guard case .notSent = port.press(snapshotID: snapshot, targetRef: key, claim: {
                fatalError("invalid target reached claim")
            }) else { fatalError() }
        }
        precondition(validate() == .ready && source.lastDeadline == 12)
        reject(first.snapshotID, ref)
        reject(id, UUID().uuidString)
        for live in [nil, BrowserTarget(ref: ref, name: "Море", expanded: false),
                     BrowserTarget(ref: UUID().uuidString, name: target.name, expanded: false)] {
            source.live = live
            precondition(validate() == .stale)
            reject(id, ref)
        }
        source.live = expanded
        precondition(validate() == .expanded)
        reject(id, ref)
        source.live = target
        guard case .notSent = port.press(snapshotID: id, targetRef: ref, claim: { false })
        else { fatalError() }
        precondition(source.presses.isEmpty)
        for ack in [false, true] {
            let fresh = port.observe(deadline: 12)!.snapshotID
            source.ack = ack
            source.events = []
            let outcome = port.press(snapshotID: fresh, targetRef: ref) {
                source.events.append("claim")
                return true
            }
            guard case .attempted(let reported) = outcome else { fatalError() }
            precondition(reported == ack && source.events == ["current", "claim", "press"])
            reject(fresh, ref)
            port.clear()
            precondition(source.events.last == "clear")
            reject(fresh, ref)
        }
        precondition(source.presses == [ref, ref])
    }

    static func deadlines() {
        let source = FakeSource()
        let port = BrowserObservationPort(source: source, now: { source.clock })
        let ref = UUID().uuidString
        let target = BrowserTarget(ref: ref, name: "Озеро", expanded: false)!
        source.targets = [target]
        source.live = target
        for time in [1.0, .nan, .infinity] {
            precondition(port.observe(deadline: time) == nil)
        }
        source.readCost = 1
        precondition(port.observe(deadline: 2) == nil)
        source.readCost = 0
        let id = port.observe(deadline: 4)!.snapshotID
        source.checkCost = 1
        precondition(port.validate(snapshotID: id, targetRef: ref, deadline: 3) == .stale)
        guard case .notSent = port.press(snapshotID: id, targetRef: ref, claim: {
            fatalError("deadline passed")
        }) else { fatalError() }
        precondition(source.presses.isEmpty)
        source.targets = nil
        precondition(port.observe(deadline: 5) == nil)
    }
}
