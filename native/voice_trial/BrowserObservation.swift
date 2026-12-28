// Copyright 2026 Computer Use Agent contributors
import Foundation

enum UIRole: Sendable { case button, checkbox, text, textField, textArea, scrollArea, other }
enum UIElementState: Equatable, Sendable {
    case expandable(Bool), checked(Bool), readOnly
    case system(SystemUIState)
}
enum UICapability: Hashable, Sendable { case expand, setChecked, press, replaceText, scroll, key }
enum UIBooleanProperty: Sendable { case expanded, checked }

struct UIElement: Equatable, Sendable {
    let ref: String
    let name: String
    let role: UIRole
    let state: UIElementState

    var capabilities: Set<UICapability> {
        switch (role, state) {
        case (_, .system(let value)): return value.capabilities
        case (.button, .expandable(false)): return [.expand]
        case (.checkbox, .checked): return [.setChecked]
        default: return []
        }
    }

    init?(ref: String, name: String, role: UIRole, state: UIElementState) {
        guard UUID(uuidString: ref) != nil, ref.utf8.count == 36,
              !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              name.unicodeScalars.count <= 64,
              !name.unicodeScalars.contains(where: CharacterSet.controlCharacters.contains)
        else { return nil }
        switch (role, state) {
        case (.button, .expandable), (.checkbox, .checked), (.button, .readOnly), (.checkbox, .readOnly), (.text, .readOnly): break
        default: return nil
        }
        self.ref = ref
        self.name = name
        self.role = role
        self.state = state
    }
    init?(systemRef: String, name: String, role: UIRole, state: SystemUIState) {
        guard SystemUIValidation.identifier(systemRef),
              SystemUIValidation.text(name, limit: 256, bytes: 1024) else { return nil }
        switch (role, state.payload) {
        case (.button, .button), (.checkbox, .checkbox), (.textField, .text),
             (.textArea, .text), (.scrollArea, .scroll), (.other, .other),
             (.other, .pressable): break
        default: return nil
        }
        self.ref = systemRef; self.name = name; self.role = role; self.state = .system(state)
    }

}

struct UIObservation: Equatable, Sendable {
    let snapshotID: String
    let elements: [UIElement]

    init?(snapshotID: String, elements: [UIElement]) {
        guard UUID(uuidString: snapshotID) != nil, snapshotID.utf8.count == 36,
              (1...16).contains(elements.count),
              Set(elements.compactMap { UUID(uuidString: $0.ref) }).count == elements.count,
              !elements.contains(where: { UUID(uuidString: $0.ref) == UUID(uuidString: snapshotID) })
        else { return nil }
        self.snapshotID = snapshotID
        self.elements = elements
    }
    init?(systemSnapshotID: String, elements: [UIElement]) {
        guard SystemUIValidation.identifier(systemSnapshotID), elements.count <= 512,
              elements.allSatisfy({ if case .system = $0.state { return true }; return false }),
              Set(elements.map(\.ref)).count == elements.count,
              !elements.contains(where: { $0.ref == systemSnapshotID }) else { return nil }
        self.snapshotID = systemSnapshotID; self.elements = elements
    }

}

protocol UIObservationPort: AnyObject, Sendable {
    func observeUI(deadline: TimeInterval) -> UIObservation?
    func clear()
}

struct BrowserHTTPSDocument: Equatable, Sendable {
    let origin: String
    private let address: Data

    init?(_ raw: String) {
        guard !raw.isEmpty,
              !raw.unicodeScalars.contains(where: CharacterSet.controlCharacters.contains),
              let parts = URLComponents(string: raw),
              parts.scheme?.lowercased() == "https", let host = parts.host, !host.isEmpty,
              !host.unicodeScalars.contains(where: CharacterSet.whitespacesAndNewlines.contains),
              parts.user == nil, parts.password == nil, parts.url != nil else { return nil }
        var source = URLComponents()
        source.scheme = "https"
        source.host = host
        source.port = parts.port
        guard let origin = source.string else { return nil }
        self.origin = origin
        address = Data(raw.utf8)
    }

    func matches(_ raw: String) -> Bool { address == Data(raw.utf8) }
}

struct BrowserDocumentOffer: Sendable, Equatable {
    let token: UUID
    let origin: String
}

protocol BrowserDocumentAuthorizer: AnyObject, Sendable {
    func prepareDocument(deadline: TimeInterval) -> BrowserDocumentOffer?
    func authorizeDocument(token: UUID, deadline: TimeInterval) -> Bool
    func revokeDocument()
}

struct BrowserTarget: Sendable, Encodable, Equatable {
    let ui: UIElement
    var ref: String { ui.ref }
    var name: String { ui.name }
    var expanded: Bool { ui.state == .expandable(true) }

    init?(ref: String, name: String, expanded: Bool) {
        guard let ui = UIElement(ref: ref, name: name, role: .button,
                                 state: .expandable(expanded)) else { return nil }
        self.ui = ui
    }

    init?(ui: UIElement) {
        guard ui.role == .button, case .expandable = ui.state,
              UIElement(ref: ui.ref, name: ui.name, role: ui.role, state: ui.state) != nil else { return nil }
        self.ui = ui
    }

    private enum CodingKeys: String, CodingKey { case ref, name, expanded }

    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(ref, forKey: .ref)
        try container.encode(name, forKey: .name)
        try container.encode(expanded, forKey: .expanded)
    }
}

struct BrowserObservation: Sendable, Equatable {
    let ui: UIObservation
    var snapshotID: String { ui.snapshotID }
    // The constructor admits only browser-compatible immutable elements.
    var targets: [BrowserTarget] { ui.elements.map { BrowserTarget(ui: $0)! } }

    init?(snapshotID: String, targets: [BrowserTarget]) {
        guard let ui = UIObservation(snapshotID: snapshotID, elements: targets.map(\.ui))
        else { return nil }
        self.ui = ui
    }

    init?(ui: UIObservation) {
        guard !ui.elements.isEmpty, ui.elements.count <= 16,
              ui.elements.allSatisfy({ BrowserTarget(ui: $0) != nil }) else { return nil }
        self.ui = ui
    }
}

enum BrowserValidation: Sendable { case ready, expanded, stale, denied, unavailable }
enum BrowserPressAttempt: Sendable { case notSent, attempted(ack: Bool) }

protocol BrowserPort: AnyObject, Sendable {
    var lastFailure: BrowserReason? { get }
    func observe(deadline: TimeInterval) -> BrowserObservation?
    func validate(snapshotID: String, targetRef: String, deadline: TimeInterval) -> BrowserValidation
    func press(snapshotID: String, targetRef: String, claim: @Sendable () -> Bool) -> BrowserPressAttempt
    func clear()
}

// The source retains native identities. It must revalidate their context on every read.
extension BrowserPort { var lastFailure: BrowserReason? { nil } }

protocol BrowserSource: AnyObject, Sendable {
    var lastFailure: BrowserReason? { get }
    func read(deadline: TimeInterval) -> [BrowserTarget]?
    func current(targetRef: String, deadline: TimeInterval) -> BrowserTarget?
    func press(targetRef: String) -> Bool
    func clear()
}

extension BrowserSource { var lastFailure: BrowserReason? { nil } }

// The owner confines this object and its source to a single serial worker.
final class BrowserObservationPort: BrowserPort, UIObservationPort, @unchecked Sendable {
    private(set) var lastFailure: BrowserReason?
    private let source: BrowserSource
    private let now: @Sendable () -> TimeInterval
    private var snapshot: BrowserObservation?
    private var expiry: TimeInterval = 0
    private var attempted = false

    init(source: BrowserSource,
         now: @escaping @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }) {
        self.source = source
        self.now = now
    }

    func observe(deadline: TimeInterval) -> BrowserObservation? {
        guard let ui = observeUI(deadline: deadline) else { return nil }
        return BrowserObservation(ui: ui)
    }

    func observeUI(deadline: TimeInterval) -> UIObservation? {
        clear()
        lastFailure = nil
        guard deadline.isFinite else { return nil }
        let started = now()
        guard started.isFinite, started < deadline,
              let targets = source.read(deadline: deadline)
        else {
            lastFailure = source.lastFailure
            source.clear()
            return nil
        }
        let finished = now()
        guard finished.isFinite, finished >= started, finished < deadline,
              let result = BrowserObservation(snapshotID: UUID().uuidString, targets: targets)
        else {
            lastFailure = source.lastFailure
            source.clear()
            return nil
        }
        snapshot = result
        expiry = deadline
        return result.ui
    }

    func validate(snapshotID: String, targetRef: String, deadline: TimeInterval) -> BrowserValidation {
        lastFailure = nil
        guard deadline.isFinite, now() < min(deadline, expiry),
              let snapshot, snapshot.snapshotID == snapshotID,
              let original = snapshot.targets.first(where: { $0.ref == targetRef }) else { return .stale }
        guard let current = source.current(targetRef: targetRef, deadline: min(deadline, expiry)) else {
            lastFailure = source.lastFailure
            return .stale
        }
        guard current.ref == original.ref, current.name == original.name else {
            lastFailure = .targetChanged
            return .stale
        }
        guard now() < min(deadline, expiry) else { lastFailure = .expired; return .stale }
        return current.expanded ? .expanded : .ready
    }

    func press(snapshotID: String, targetRef: String, claim: @Sendable () -> Bool) -> BrowserPressAttempt {
        lastFailure = nil
        guard !attempted, let snapshot, snapshot.snapshotID == snapshotID,
              let original = snapshot.targets.first(where: { $0.ref == targetRef }),
              !original.expanded else { return .notSent }
        let validation = validate(snapshotID: snapshotID, targetRef: targetRef, deadline: expiry)
        guard validation == .ready else {
            if lastFailure == nil {
                switch validation {
                case .expanded: lastFailure = .expanded
                case .stale: lastFailure = .stale
                case .denied: lastFailure = .denied
                case .unavailable: lastFailure = .unavailable
                case .ready: break
                }
            }
            return .notSent
        }
        guard now() < expiry, claim() else { return .notSent }
        attempted = true
        return .attempted(ack: source.press(targetRef: targetRef))
    }

    func clear() {
        lastFailure = nil
        snapshot = nil
        expiry = 0
        attempted = false
        source.clear()
    }
}

struct BrowserTreeNode {
    let role: String
    let children: [Int]
}

enum BrowserTree {
    static func webArea(in tree: [Int: BrowserTreeNode]) -> Int? {
        let areas = tree.filter { $0.value.role == "AXWebArea" }.map(\.key)
        return areas.count == 1 ? areas[0] : nil
    }

    static func walk(root: Int, read: (Int) -> BrowserTreeNode?) -> [Int: BrowserTreeNode]? {
        var result = [Int: BrowserTreeNode]()
        var pending = [(root, 0)]
        while let (id, depth) = pending.popLast() {
            guard depth <= 32, result.count < 512, result[id] == nil,
                  let node = read(id), node.children.count <= 512,
                  result.count + pending.count + node.children.count < 512 else { return nil }
            result[id] = node
            pending.append(contentsOf: node.children.map { ($0, depth + 1) })
        }
        return result
    }
}

enum BrowserDocument {
    static func matches(_ candidate: URL, allowed: URL) -> Bool {
        candidate.isFileURL && allowed.isFileURL &&
            candidate.host?.isEmpty != false && allowed.host?.isEmpty != false &&
            candidate.standardizedFileURL.resolvingSymlinksInPath() ==
                allowed.standardizedFileURL.resolvingSymlinksInPath()
    }
}
