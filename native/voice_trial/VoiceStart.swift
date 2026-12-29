// Copyright 2026 Computer Use Agent contributors
import Foundation

enum VoiceStartEdge: Equatable { case pressed, released }
enum VoiceStartPhase: Equatable { case unavailable, idle, recording, busy }
enum VoiceStartIntent: Equatable { case none, start, stop }
enum VoiceStartAvailability: Equatable { case ready, conflict, unavailable }

struct VoiceStartPolicy {
    private(set) var held = false

    mutating func receive(_ edge: VoiceStartEdge, phase: VoiceStartPhase) -> VoiceStartIntent {
        if edge == .released { held = false; return .none }
        guard !held else { return .none }
        held = true
        switch phase {
        case .unavailable: return .none
        case .idle: return .start
        case .recording, .busy: return .stop
        }
    }
}

enum VoiceHotKeyEvent {
    static func decode(eventClass: UInt32, kind: UInt32, signature: UInt32,
                       id: UInt32) -> VoiceStartEdge? {
        guard eventClass == 0x6B657962, signature == 0x53414D41, id == 194 else { return nil }
        switch kind {
        case 5: return .pressed
        case 6: return .released
        default: return nil
        }
    }
}

@MainActor
protocol VoiceStartRegistration: AnyObject {
    func install(_ callback: @escaping @MainActor (VoiceStartEdge) -> Void) -> VoiceStartAvailability
    func remove() -> Bool
}

@MainActor
struct VoiceHotKeyAPI {
    let installHandler: (@escaping @MainActor (VoiceStartEdge) -> Void) -> Bool
    let registerKey: () -> VoiceStartAvailability
    let unregisterKey: () -> Bool
    let removeHandler: () -> Bool
}

@MainActor
final class VoiceStartController {
    private let registration: any VoiceStartRegistration
    private let phase: @MainActor () -> VoiceStartPhase
    private let start: @MainActor () -> Void
    private let stop: @MainActor () -> Void
    private var policy = VoiceStartPolicy()
    private var outcome = VoiceStartAvailability.unavailable
    private var attempted = false
    private var suspended = false
    private var ended = false
    private var generation = UUID()
    private var shutdownResult: Bool?

    init(registration: any VoiceStartRegistration,
         phase: @escaping @MainActor () -> VoiceStartPhase,
         start: @escaping @MainActor () -> Void,
         stop: @escaping @MainActor () -> Void) {
        self.registration = registration; self.phase = phase
        self.start = start; self.stop = stop
    }

    @discardableResult
    func activate() -> VoiceStartAvailability {
        guard !ended else { return .unavailable }
        guard !attempted else { return outcome }
        attempted = true
        let token = generation
        outcome = registration.install { [weak self] edge in
            guard let self, !self.ended, self.generation == token else { return }
            let effective = self.outcome == .ready && !self.suspended ? self.phase() : .unavailable
            switch self.policy.receive(edge, phase: effective) {
            case .none: break
            case .start: self.start()
            case .stop: self.stop()
            }
        }
        return outcome
    }

    func suspend() { suspended = true }
    func resume() { if !ended { suspended = false } }

    @discardableResult
    func shutdown() -> Bool {
        if let shutdownResult { return shutdownResult }
        ended = true; generation = UUID()
        let result = outcome == .ready ? registration.remove() : true
        shutdownResult = result
        return result
    }
}
