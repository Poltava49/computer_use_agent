// Copyright 2026 Computer Use Agent contributors
import Foundation

@MainActor
private final class FakeRegistration: VoiceStartRegistration {
    var result = VoiceStartAvailability.ready
    var removed = true
    var installs = 0
    var removes = 0
    var duringInstall: VoiceStartEdge?
    var callback: (@MainActor (VoiceStartEdge) -> Void)?
    func install(_ callback: @escaping @MainActor (VoiceStartEdge) -> Void) -> VoiceStartAvailability {
        installs += 1; self.callback = callback
        if let duringInstall { callback(duringInstall) }
        return result
    }
    func remove() -> Bool { removes += 1; return removed }
    func emit(_ edge: VoiceStartEdge) { callback?(edge) }
}

@MainActor
private final class FakeNative {
    var handlerOK = true
    var keyResult = VoiceStartAvailability.ready
    var keyRemoved = true
    var handlerRemoved = true
    var trace = [String]()
    var callback: (@MainActor (VoiceStartEdge) -> Void)?
    var emitDuringInstall = false
    var emitDuringRemove = false
    var api: VoiceHotKeyAPI {
        VoiceHotKeyAPI(installHandler: { callback in
            self.trace.append("handler+"); self.callback = callback
            if self.emitDuringInstall { callback(.pressed) }
            return self.handlerOK
        }, registerKey: {
            self.trace.append("key+"); return self.keyResult
        }, unregisterKey: {
            self.trace.append("key-")
            if self.emitDuringRemove { self.callback?(.pressed) }
            return self.keyRemoved
        }, removeHandler: {
            self.trace.append("handler-")
            if self.emitDuringRemove { self.callback?(.pressed) }
            return self.handlerRemoved
        })
    }
}

@main struct VoiceStartChecks {
    @MainActor static func main() {
        policy(); decoder(); controller(); nativeAdapter(); lifecycle(); removeBeforeInstall()
        print("Voice start checks OK; actual shortcut/GUI/mic/model NOT_RUN; latency UNKNOWN")
    }

    static func policy() {
        for phase in [VoiceStartPhase.unavailable, .idle, .recording, .busy] {
            var policy = VoiceStartPolicy()
            precondition(!policy.held)
            precondition(policy.receive(.released, phase: phase) == .none && !policy.held)
            let expected: VoiceStartIntent = phase == .idle ? .start : phase == .unavailable ? .none : .stop
            precondition(policy.receive(.pressed, phase: phase) == expected && policy.held)
            for next in [VoiceStartPhase.unavailable, .idle, .recording, .busy] {
                precondition(policy.receive(.pressed, phase: next) == .none && policy.held)
            }
            precondition(policy.receive(.released, phase: phase) == .none && !policy.held)
            precondition(policy.receive(.released, phase: phase) == .none && !policy.held)
            precondition(policy.receive(.pressed, phase: phase) == expected)
        }
        var held = VoiceStartPolicy()
        precondition(held.receive(.pressed, phase: .unavailable) == .none)
        precondition(held.receive(.pressed, phase: .idle) == .none)
        precondition(held.receive(.released, phase: .busy) == .none)
        precondition(held.receive(.pressed, phase: .busy) == .stop)
    }

    static func decoder() {
        precondition(VoiceHotKeyEvent.decode(eventClass: 0x6B657962, kind: 5, signature: 0x53414D41, id: 194) == .pressed)
        precondition(VoiceHotKeyEvent.decode(eventClass: 0x6B657962, kind: 6, signature: 0x53414D41, id: 194) == .released)
        for kind in [UInt32(0), 1, 4, 7, UInt32.max] {
            precondition(VoiceHotKeyEvent.decode(eventClass: 0x6B657962, kind: kind, signature: 0x53414D41, id: 194) == nil)
        }
        for kind in [UInt32(5), 6] {
            precondition(VoiceHotKeyEvent.decode(eventClass: 0, kind: kind, signature: 0x53414D41, id: 194) == nil)
            precondition(VoiceHotKeyEvent.decode(eventClass: 0x6B657962, kind: kind, signature: 0, id: 194) == nil)
            precondition(VoiceHotKeyEvent.decode(eventClass: 0x6B657962, kind: kind, signature: 0x53414D41, id: 193) == nil)
        }
    }

    @MainActor static func controller() {
        for result in [VoiceStartAvailability.ready, .conflict, .unavailable] {
            let registration = FakeRegistration(); registration.result = result
            var phase = VoiceStartPhase.idle, starts = 0, stops = 0
            let controller = VoiceStartController(registration: registration, phase: { phase },
                start: { starts += 1; phase = .recording }, stop: { stops += 1; phase = .idle })
            controller.suspend(); controller.resume()
            precondition(controller.activate() == result)
            precondition(controller.activate() == result && registration.installs == 1)
            registration.emit(.pressed); registration.emit(.pressed)
            precondition(starts == (result == .ready ? 1 : 0) && stops == 0)
            registration.emit(.released); phase = .busy; registration.emit(.pressed)
            precondition(stops == (result == .ready ? 1 : 0))
            controller.suspend(); controller.resume()
            let saved = registration.callback
            precondition(controller.shutdown())
            precondition(controller.shutdown())
            precondition(registration.removes == (result == .ready ? 1 : 0))
            saved?(.released); saved?(.pressed)
            precondition(starts == (result == .ready ? 1 : 0))
            precondition(stops == (result == .ready ? 1 : 0))
            precondition(controller.activate() == .unavailable && registration.installs == 1)
        }
        let early = FakeRegistration(); early.duringInstall = .pressed
        var starts = 0
        let beforeReady = VoiceStartController(registration: early, phase: { .idle },
            start: { starts += 1 }, stop: {})
        precondition(beforeReady.activate() == .ready && starts == 0)
        early.emit(.pressed); precondition(starts == 0)
        early.emit(.released); early.emit(.pressed); precondition(starts == 1)
        precondition(beforeReady.shutdown())
        let never = FakeRegistration()
        let ended = VoiceStartController(registration: never, phase: { .idle }, start: {}, stop: {})
        precondition(ended.shutdown() && ended.shutdown())
        precondition(ended.activate() == .unavailable && never.installs == 0 && never.removes == 0)
    }

    @MainActor static func nativeAdapter() {
        for result in [VoiceStartAvailability.ready, .conflict, .unavailable] {
            let fake = FakeNative(); fake.keyResult = result; fake.emitDuringInstall = true
            let adapter = SystemVoiceHotKey(api: fake.api)
            var callbacks = 0
            precondition(adapter.install { _ in callbacks += 1 } == result && callbacks == 0)
            precondition(adapter.install { _ in preconditionFailure("second callback installed") } == result)
            let expected = result == .ready ? ["handler+", "key+"] : ["handler+", "key+", "handler-"]
            precondition(fake.trace == expected)
            fake.callback?(.pressed)
            precondition(callbacks == (result == .ready ? 1 : 0))
            fake.emitDuringRemove = true
            precondition(adapter.remove() && adapter.remove())
            precondition(fake.trace == (result == .ready ? expected + ["key-", "handler-"] : expected))
            fake.callback?(.released); fake.callback?(.pressed)
            precondition(callbacks == (result == .ready ? 1 : 0))
        }
        let handlerFailure = FakeNative(); handlerFailure.handlerOK = false
        let failed = SystemVoiceHotKey(api: handlerFailure.api)
        precondition(failed.install { _ in preconditionFailure("failed handler callback") } == .unavailable)
        precondition(handlerFailure.trace == ["handler+"] && !failed.remove() && !failed.remove())
        let partial = FakeNative(); partial.keyResult = .conflict; partial.handlerRemoved = false
        let unknown = SystemVoiceHotKey(api: partial.api)
        precondition(unknown.install { _ in preconditionFailure("failed cleanup callback") } == .unavailable)
        precondition(!unknown.remove() && !unknown.remove())
        precondition(partial.trace == ["handler+", "key+", "handler-"])
        for key in [false, true] {
            for handler in [false, true] {
                let cleanup = FakeNative(); cleanup.keyRemoved = key; cleanup.handlerRemoved = handler
                let adapter = SystemVoiceHotKey(api: cleanup.api)
                precondition(adapter.install { _ in } == .ready)
                precondition(adapter.remove() == (key && handler))
                precondition(adapter.remove() == (key && handler))
                precondition(cleanup.trace == ["handler+", "key+", "key-", "handler-"])
            }
        }
    }

    @MainActor static func removeBeforeInstall() {
        var handlerLive = false, keyLive = false, callbacks = 0
        var saved: (@MainActor (VoiceStartEdge) -> Void)?
        let api = VoiceHotKeyAPI(installHandler: { callback in
            handlerLive = true; saved = callback; return true
        }, registerKey: {
            keyLive = true; return .ready
        }, unregisterKey: {
            keyLive = false; return true
        }, removeHandler: {
            handlerLive = false; return true
        })
        let adapter = SystemVoiceHotKey(api: api)
        precondition(adapter.remove())
        _ = adapter.install { _ in callbacks += 1 }
        let removed = adapter.remove()
        saved?(.pressed)
        if !removed || handlerLive || keyLive || callbacks != 0 {
            print("FAIL R194-01 cleanup_postcondition handler_live=\(handlerLive) key_live=\(keyLive) callbacks=\(callbacks)")
            exit(1)
        }
        print("R194-01 cleanup postcondition PASS")
    }

    @MainActor static func lifecycle() {
        let registration = FakeRegistration(); registration.removed = false
        var phase = VoiceStartPhase.idle, starts = 0, stops = 0
        let controller = VoiceStartController(registration: registration, phase: { phase },
            start: { starts += 1; phase = .recording }, stop: { stops += 1; phase = .idle })
        precondition(controller.activate() == .ready)
        registration.emit(.pressed); precondition(starts == 1)
        controller.suspend(); phase = .idle
        registration.emit(.pressed); controller.resume(); registration.emit(.pressed)
        precondition(starts == 1 && stops == 0)
        registration.emit(.released); registration.emit(.pressed)
        precondition(starts == 2)
        registration.emit(.released); phase = .busy; registration.emit(.pressed)
        precondition(stops == 1)
        precondition(!controller.shutdown() && !controller.shutdown())
        registration.emit(.released); registration.emit(.pressed); controller.resume()
        precondition(controller.activate() == .unavailable && registration.installs == 1)
        precondition(starts == 2 && stops == 1 && registration.removes == 1)
    }
}
