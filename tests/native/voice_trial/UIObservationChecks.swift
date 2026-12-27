import Foundation
import CryptoKit

let snapshot = "01234567-89ab-cdef-0123-456789abcdef"

func reference(_ index: Int) -> String {
    String(format: "ABCDEF01-1234-5678-9876-%012d", index)
}

func fixture(_ variant: Int) -> BrowserObservation {
    let targets = (0..<16).map { index -> BrowserTarget in
        let key = variant == 1 ? 15 - index : index
        let name = key == 1 ? "Раздел \"<|turn>\" / e\u{301}" : "Пункт \(key)"
        return BrowserTarget(ref: reference(key), name: name,
                             expanded: variant == 2 || key == 0 || key == 5)!
    }
    return BrowserObservation(snapshotID: snapshot, targets: targets)!
}

func query(_ observation: BrowserObservation) -> BrowserPrompt {
    BrowserPrompt("Открой <turn|> \"раздел\"", observation)!
}

func digest(_ input: BrowserPrompt) -> String {
    SHA256.hash(data: Data(input.prompt.utf8)).map { String(format: "%02x", $0) }.joined()
}

private func typeChecks() {
    func requireSendable<T: Sendable>(_: T.Type) {}
    requireSendable(UIElement.self)
    requireSendable(UIObservation.self)

    let ref = reference(1)
    func button(_ name: String, _ id: String = reference(1)) -> UIElement? {
        UIElement(ref: id, name: name, role: .button, state: .expandable(false))
    }
    let limit = String(repeating: "e\u{301}", count: 32)
    for invalid in ["", "  ", "a\nb", "a\u{0}b", limit + "a"] {
        precondition(button(invalid) == nil)
    }
    precondition(button(limit)?.name.utf8.elementsEqual(limit.utf8) == true)
    precondition(button("A", "not-a-uuid") == nil)
    let first = button("A")!
    precondition(UIObservation(snapshotID: "bad", elements: [first]) == nil)
    precondition(UIObservation(snapshotID: ref.lowercased(), elements: [first]) == nil)
    for duplicate in [ref, ref.lowercased()] {
        precondition(UIObservation(snapshotID: snapshot,
                                   elements: [first, button("B", duplicate)!]) == nil)
    }
    for count in [0, 1, 16, 17] {
        let elements = (0..<count).map { button("A", reference($0))! }
        let result = UIObservation(snapshotID: snapshot, elements: elements)
        precondition((result != nil) == [1, 16].contains(count))
        if let result { precondition(result.elements == elements) }
    }
    let names = [first, button(" a ", reference(2))!]
    let sameNames = UIObservation(snapshotID: snapshot, elements: names)!
    let ambiguous = BrowserObservation(ui: sameNames)!
    precondition(BrowserPrompt.ambiguous(ambiguous) && BrowserPrompt("test", ambiguous) == nil)

    let states: [UIElementState] = [.expandable(false), .expandable(true),
                                    .checked(false), .checked(true), .readOnly]
    let expected: [(UIRole, [Set<UICapability>?])] = [
        (.button, [[.expand], [], nil, nil, []]),
        (.checkbox, [nil, nil, [.setChecked], [.setChecked], []]),
        (.text, [nil, nil, nil, nil, []])
    ]
    for (role, matrix) in expected {
        for (index, state) in states.enumerated() {
            let item = UIElement(ref: reference(9), name: "test", role: role, state: state)
            precondition(item?.capabilities == matrix[index])
            guard let item else { continue }
            let mixed = UIObservation(snapshotID: snapshot, elements: [first, item])!
            let supported = role == .button && index < 2
            precondition((BrowserTarget(ui: item) != nil) == supported)
            precondition((BrowserObservation(ui: mixed) != nil) == supported)
        }
    }
}

private func projectionChecks() throws {
    // SHA-256 of prompt.utf8 from the same fixtures compiled at b852fbe.
    let hashes = [
        "9f01e1b14890b5dafe002a0980ce6e09149062d656a860b2f2513f6e9f9f97e3",
        "4ecc68a735ac144b1ddbf08edf9c14edc901032dd04acecfc047495c1fd5cd45",
        "be41900cf684260acf4c35670798b7f0ce9b9b2d0276d7d54a09b06937a51644"
    ]
    for (variant, expected) in hashes.enumerated() {
        let original = fixture(variant)
        let restored = BrowserObservation(ui: original.ui)!
        precondition(restored == original && restored.snapshotID == snapshot)
        let input = query(restored)
        precondition(digest(input) == expected)
        var grammar = "01"
        for (index, item) in restored.targets.enumerated() {
            let encoded = try JSONEncoder().encode(item)
            let json = try JSONSerialization.jsonObject(with: encoded) as! [String: Any]
            precondition(Set(json.keys) == ["ref", "name", "expanded"])
            precondition(BrowserTarget(ui: item.ui) == item)
            let code = UInt8(ascii: "A") + UInt8(index)
            let result = input.providerCanonical(Data([code]))
            if item.expanded {
                precondition(result == nil)
            } else {
                grammar.append(Character(UnicodeScalar(code)))
                precondition(input.parse(result) == .press(item.ref))
            }
        }
        precondition(input.providerGrammar == "root ::= [\(grammar)]")
        precondition(input.providerCanonical(Data("0".utf8)) == Data(#"{"action":"unsupported"}"#.utf8))
        precondition(input.parse(input.providerCanonical(Data("1".utf8))) == .clarify)
    }
}

// Reuse the target ref so that only the snapshot distinguishes attempts.
private final class CountingSource: BrowserSource, @unchecked Sendable {
    let target = BrowserTarget(ref: reference(4), name: "test", expanded: false)!
    var time: TimeInterval = 2
    var afterRead: TimeInterval = 2
    var fail = false
    var reads = 0
    var validations = 0
    var retained = false

    func read(deadline: TimeInterval) -> [BrowserTarget]? {
        precondition(deadline == 3 && !retained)
        reads += 1
        retained = true
        time = afterRead
        return fail ? nil : [target]
    }

    func current(targetRef: String, deadline: TimeInterval) -> BrowserTarget? {
        validations += 1
        precondition(retained && targetRef == target.ref && deadline == 3)
        return target
    }

    func press(targetRef: String) -> Bool { fatalError("unexpected send") }
    func clear() { retained = false }
}

private func portChecks() {
    let source = CountingSource()
    let port = BrowserObservationPort(source: source, now: { source.time })
    let ui: any UIObservationPort = port
    func revoked(_ id: String) {
        source.time = 2
        let calls = source.validations
        guard case .stale = port.validate(snapshotID: id, targetRef: source.target.ref, deadline: 3),
              case .notSent = port.press(snapshotID: id, targetRef: source.target.ref,
                                         claim: { fatalError("stale claim") }) else { fatalError() }
        precondition(source.validations == calls)
    }

    let initial = ui.observeUI(deadline: 3)!
    precondition(source.reads == 1 && initial.elements == [source.target.ui])
    guard case .ready = port.validate(snapshotID: initial.snapshotID,
                                      targetRef: source.target.ref, deadline: 4) else { fatalError() }
    let next = port.observe(deadline: 3)!
    precondition(source.reads == 2 && initial.snapshotID != next.snapshotID)
    revoked(initial.snapshotID)
    source.fail = true
    precondition(ui.observeUI(deadline: 3) == nil && source.reads == 3 && !source.retained)
    revoked(next.snapshotID)
    source.fail = false
    let third = ui.observeUI(deadline: 3)!
    ui.clear()
    precondition(!source.retained)
    revoked(third.snapshotID)

    let invalid: [TimeInterval] = [3, 4, .nan, .infinity, -.infinity]
    for time in invalid {
        let reads = source.reads
        source.time = time
        precondition(ui.observeUI(deadline: 3) == nil && source.reads == reads)
    }
    source.time = 2
    for deadline: TimeInterval in [2, 1, .nan, .infinity, -.infinity] {
        let reads = source.reads
        precondition(port.observe(deadline: deadline) == nil && source.reads == reads)
    }
    for time in invalid + [1] {
        source.afterRead = 2
        let old = port.observe(deadline: 3)!
        let reads = source.reads
        source.afterRead = time
        precondition(ui.observeUI(deadline: 3) == nil && source.reads == reads + 1)
        precondition(!source.retained)
        revoked(old.snapshotID)
    }
}

@main
struct UIObservationChecks {
    static func main() throws {
        typeChecks()
        try projectionChecks()
        portChecks()
        print("UIObservationChecks OK")
    }
}
