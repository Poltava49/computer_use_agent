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
