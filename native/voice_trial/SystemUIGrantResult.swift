import Foundation

enum SystemUIGrantStage: String, Equatable, Sendable {
    case offer, authorize
}
enum SystemUIGrantReason: String, Equatable, Sendable {
    case denied, stale, unsupported, expired, cancelled, busy, unknown
}
struct SystemUIGrantFailure: Error, Equatable, Sendable {
    let stage: SystemUIGrantStage
    let reason: SystemUIGrantReason
    var code: Int {
        switch reason {
        case .denied: return 1
        case .stale: return 2
        case .unsupported: return 3
        case .expired: return 4
        case .cancelled: return 5
        case .busy: return 6
        case .unknown: return 7
        }
    }
    func normalized(for expected: SystemUIGrantStage) -> Self {
        stage == expected ? self : Self(stage: expected, reason: .unknown)
    }
}
typealias SystemUIWindowOfferResult = Result<SystemUIWindowOffer, SystemUIGrantFailure>
typealias SystemUIWindowAuthorizationResult = Result<Void, SystemUIGrantFailure>

struct SystemUIReadDiagnostic: Equatable, Sendable {
    enum Operation: String, Sendable { case observe, verify }
    enum Stage: String, Sendable {
        case context, attribute
        case treeRead = "tree_read", treeLimit = "tree_limit"
        case nodeRole = "node_role", nodeActions = "node_actions"
        case checkbox, text, scroll
        case nodeState = "node_state"
        case parents, publish, lease, goal
        case roleRelation = "role_relation", postcondition
    }
    enum Reason: String, Sendable {
        case unavailable
        case axError = "ax_error", invalidType = "invalid_type"
        case missingValue = "missing_value", limit, duplicate
        case invalidMetadata = "invalid_metadata", expired
    }
    enum Attribute: String, Sendable {
        case focusedWindow = "focused_window", role, title, description, enabled
        case visible, focused, expanded, value, subrole
        case protectedContent = "protected", url, document, children
        case visibleChildren = "visible_children", other
    }
    let operation: Operation
    let stage: Stage
    let reason: Reason
    let axCode: Int32?
    let attribute: Attribute?
    let nodes: Int?
    let depth: Int?
    let count: Int?

    init(operation: Operation, stage: Stage, reason: Reason, axCode: Int32? = nil,
         attribute: Attribute? = nil, nodes: Int? = nil, depth: Int? = nil,
         count: Int? = nil) {
        self.operation = operation; self.stage = stage; self.reason = reason
        self.axCode = axCode; self.attribute = attribute
        self.nodes = nodes.flatMap { (0...512).contains($0) ? $0 : nil }
        self.depth = depth.flatMap { (0...12).contains($0) ? $0 : nil }
        self.count = count.flatMap { (0...512).contains($0) ? $0 : nil }
    }
    var line: String {
        var fields = ["event=system_ui_read_failed", "operation=\(operation.rawValue)",
                      "stage=\(stage.rawValue)", "reason=\(reason.rawValue)"]
        if let axCode { fields.append("ax_code=\(axCode)") }
        if let attribute { fields.append("attribute=\(attribute.rawValue)") }
        if let nodes { fields.append("nodes=\(nodes)") }
        if let depth { fields.append("depth=\(depth)") }
        if let count { fields.append("count=\(count)") }
        return fields.joined(separator: " ")
    }
}
