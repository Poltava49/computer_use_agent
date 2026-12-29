// Copyright 2026 Computer Use Agent contributors
import Carbon
import Foundation

@MainActor
final class SystemVoiceHotKey: VoiceStartRegistration {
    private let api: VoiceHotKeyAPI
    private var attempted = false
    private var outcome = VoiceStartAvailability.unavailable
    private var callback: (@MainActor (VoiceStartEdge) -> Void)?
    private var active = false
    private var removed: Bool?
    private var generation = UUID()

    init(api: VoiceHotKeyAPI) { self.api = api }

    func install(_ callback: @escaping @MainActor (VoiceStartEdge) -> Void) -> VoiceStartAvailability {
        // Removal is terminal, including removal before the first registration.
        guard removed == nil, !attempted else { return outcome }
        attempted = true; self.callback = callback
        let token = generation
        guard api.installHandler({ [weak self] edge in
            guard let self, self.active, self.generation == token else { return }
            self.callback?(edge)
        }) else { self.callback = nil; removed = false; return .unavailable }
        outcome = api.registerKey()
        if outcome == .ready { active = true }
        else {
            self.callback = nil; generation = UUID()
            let cleaned = api.removeHandler()
            removed = cleaned
            if !cleaned { outcome = .unavailable }
        }
        return outcome
    }

    func remove() -> Bool {
        if let removed { return removed }
        active = false; generation = UUID(); callback = nil
        guard outcome == .ready else { removed = true; return true }
        let key = api.unregisterKey()
        let handler = api.removeHandler()
        let result = key && handler
        removed = result
        return result
    }
}

// A retained native context is released only after its handler is known removed.
// Unknown teardown intentionally retains it until process exit, avoiding a dangling C pointer.
@MainActor
private final class VoiceHotKeyStorage {
    var handler: EventHandlerRef?
    var key: EventHotKeyRef?
    var context: UnsafeMutableRawPointer?
    var callback: (@MainActor (VoiceStartEdge) -> Void)?

    func install(_ callback: @escaping @MainActor (VoiceStartEdge) -> Void) -> Bool {
        self.callback = callback
        let context = Unmanaged.passRetained(self).toOpaque()
        self.context = context
        var types = [EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
                     EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased))]
        var installed: EventHandlerRef?
        let status = InstallEventHandler(GetApplicationEventTarget(), voiceHotKeyCallback,
                                        types.count, &types, context, &installed)
        handler = installed
        if status == noErr, installed != nil { return true }
        self.callback = nil
        if let installed {
            if RemoveEventHandler(installed) == noErr { handler = nil; releaseContext() }
        } else { releaseContext() }
        return false
    }

    func register() -> VoiceStartAvailability {
        guard handler != nil else { return .unavailable }
        var registered: EventHotKeyRef?
        let status = RegisterEventHotKey(49, UInt32(controlKey | optionKey),
            EventHotKeyID(signature: 0x53414D41, id: 194), GetApplicationEventTarget(),
            OptionBits(kEventHotKeyExclusive), &registered)
        if status == noErr, let registered { key = registered; return .ready }
        if let registered, UnregisterEventHotKey(registered) != noErr {
            key = registered; return .unavailable
        }
        return status == OSStatus(eventHotKeyExistsErr) ? .conflict : .unavailable
    }

    func unregister() -> Bool {
        guard let key else { return true }
        guard UnregisterEventHotKey(key) == noErr else { return false }
        self.key = nil
        return true
    }

    func remove() -> Bool {
        callback = nil
        let noRemainingKey = key == nil
        guard let handler else { return noRemainingKey }
        guard RemoveEventHandler(handler) == noErr else { return false }
        self.handler = nil; releaseContext()
        return noRemainingKey
    }

    private func releaseContext() {
        guard let context else { return }
        self.context = nil
        Unmanaged<VoiceHotKeyStorage>.fromOpaque(context).release()
    }
}

private let voiceHotKeyCallback: EventHandlerUPP = { _, event, context in
    guard Thread.isMainThread, let event, let context else { return OSStatus(eventNotHandledErr) }
    var identifier = EventHotKeyID()
    guard GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID),
                            nil, MemoryLayout<EventHotKeyID>.size, nil, &identifier) == noErr,
          let edge = VoiceHotKeyEvent.decode(eventClass: GetEventClass(event), kind: GetEventKind(event),
              signature: identifier.signature, id: identifier.id) else { return OSStatus(eventNotHandledErr) }
    MainActor.assumeIsolated {
        let storage = Unmanaged<VoiceHotKeyStorage>.fromOpaque(context).takeUnretainedValue()
        storage.callback?(edge)
    }
    return noErr
}

extension VoiceHotKeyAPI {
    static func native() -> VoiceHotKeyAPI {
        let storage = VoiceHotKeyStorage()
        return VoiceHotKeyAPI(installHandler: { storage.install($0) }, registerKey: { storage.register() },
            unregisterKey: { storage.unregister() }, removeHandler: { storage.remove() })
    }
}
