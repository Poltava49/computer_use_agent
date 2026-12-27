// Copyright 2026 Computer Use Agent contributors
import AppKit
import ApplicationServices

enum WindowPlan: String, Sendable {
    case safari = "minimize_safari"
    case calculator = "minimize_calculator"
    case clarify, unsupported

    static func parse(_ data: Data) -> WindowPlan? {
        guard data.count <= 128, let text = String(data: data, encoding: .utf8) else { return nil }
        return WindowPlan(rawValue: text.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    var title: String {
        switch self {
        case .safari: return "Safari"
        case .calculator: return "Калькулятор"
        default: return ""
        }
    }
}

enum WindowObservation: Sendable { case ready, minimized, denied, unavailable }

protocol WindowPort: AnyObject, Sendable {
    func observe(_ plan: WindowPlan) -> WindowObservation
    func minimize() -> Bool
    func settle(milliseconds: Int, cancellation: DispatchSemaphore)
    func clear()
}

// All mutable AX state is confined to the action's serial worker.
private final class SystemWindowPort: WindowPort, @unchecked Sendable {
    private var retained: (NSRunningApplication, AXUIElement)?

    private func value(_ element: AXUIElement, _ key: String) -> CFTypeRef? {
        var result: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, key as CFString, &result) == .success
        else { return nil }
        return result
    }

    func observe(_ plan: WindowPlan) -> WindowObservation {
        let identifier: String
        switch plan {
        case .safari: identifier = "com.apple.Safari"
        case .calculator: identifier = "com.apple.calculator"
        default: return .unavailable
        }
        guard AXIsProcessTrusted() else { return .denied }
        let matches = NSRunningApplication.runningApplications(withBundleIdentifier: identifier)
        guard matches.count == 1, let app = matches.first, !app.isTerminated,
              !app.isHidden, app.processIdentifier > 0 else { return .unavailable }
        let owner = AXUIElementCreateApplication(app.processIdentifier)
        guard AXUIElementSetMessagingTimeout(owner, 0.4) == .success,
              let windows = value(owner, kAXWindowsAttribute) as? [AXUIElement],
              windows.count == 1, let window = windows.first,
              AXUIElementSetMessagingTimeout(window, 0.4) == .success else { return .unavailable }
        if let (original, target) = retained {
            guard !original.isTerminated, original.isEqual(app), CFEqual(target, window)
            else { return .unavailable }
        }
        let target = retained?.1 ?? window
        var pid: pid_t = 0
        var settable = DarwinBoolean(false)
        guard AXUIElementGetPid(target, &pid) == .success, pid == app.processIdentifier,
              value(target, kAXRoleAttribute) as? String == kAXWindowRole,
              value(target, kAXSubroleAttribute) as? String == kAXStandardWindowSubrole,
              AXUIElementIsAttributeSettable(target, kAXMinimizedAttribute as CFString,
                                             &settable) == .success, settable.boolValue,
              let flag = value(target, kAXMinimizedAttribute),
              CFGetTypeID(flag) == CFBooleanGetTypeID(), !app.isTerminated,
              !app.isHidden, AXIsProcessTrusted() else { return .unavailable }
        if retained == nil { retained = (app, target) }
        return CFEqual(flag, kCFBooleanTrue) ? .minimized : .ready
    }

    func minimize() -> Bool {
        guard let (_, window) = retained else { return false }
        return AXUIElementSetAttributeValue(window, kAXMinimizedAttribute as CFString,
                                            kCFBooleanTrue) == .success
    }

    func settle(milliseconds: Int, cancellation: DispatchSemaphore) {
        _ = cancellation.wait(timeout: .now() + .milliseconds(milliseconds))
    }

    func clear() { retained = nil }
}

// The permit linearizes cancellation against the last step before the setter.
final class ActionPermit: @unchecked Sendable {
    private let lock = NSLock()
    private var cancelled = false
    private var claimed = false
    private var restrictedInterval: (TimeInterval, TimeInterval)?

    let cancellation = DispatchSemaphore(value: 0)
    var isCancelled: Bool { lock.withLock { cancelled } }
    var sent: Bool { lock.withLock { claimed } }

    func cancel() -> Bool {
        lock.withLock {
            cancelled = true
            cancellation.signal()
            return claimed
        }
    }

    func restrictClaim(lower: TimeInterval, upper: TimeInterval) {
        lock.withLock {
            guard lower.isFinite, upper.isFinite, lower <= upper else {
                cancelled = true
                return
            }
            if let previous = restrictedInterval {
                restrictedInterval = (max(previous.0, lower), min(previous.1, upper))
            } else { restrictedInterval = (lower, upper) }
        }
    }

    func claim(before expiry: TimeInterval, now: () -> TimeInterval) -> Bool {
        lock.withLock {
            guard !cancelled, !claimed else { return false }
            let instant = now()
            guard instant < expiry else { return false }
            if let (lower, upper) = restrictedInterval {
                guard lower.isFinite, upper.isFinite, instant.isFinite,
                      lower <= instant, instant < upper else { return false }
            }
            claimed = true
            return true
        }
    }
}

@MainActor
final class WindowAction {
    enum Result: Equatable, Sendable {
        case proposed(UUID), denied, unavailable, stale, alreadyMinimized, verified, unknown
    }

    private let worker = DispatchQueue(label: "samantha.window.action")
    private let port: WindowPort
    private let now: @Sendable () -> TimeInterval
    private var permit: ActionPermit?
    private var approval: (UUID, Int, WindowPlan, TimeInterval)?
    private var callback: ((Result) -> Void)?
    private var waiters: [() -> Void] = []
    private var stopping = false
    var busy: Bool { permit != nil }
    var sent: Bool { permit?.sent ?? false }

    init(port: WindowPort = SystemWindowPort(),
         now: @escaping @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }) {
        self.port = port
        self.now = now
    }

    func prepare(_ plan: WindowPlan, generation: Int, deadline: TimeInterval,
                 completion: @escaping (Result) -> Void) {
        guard !busy, plan == .safari || plan == .calculator else {
            completion(.unavailable)
            return
        }
        guard deadline.isFinite, now() < deadline else { completion(.stale); return }
        let gate = ActionPermit()
        permit = gate
        callback = completion
        worker.async { [port] in
            let observation = port.observe(plan)
            DispatchQueue.main.async {
                guard self.permit === gate, !self.stopping else { return }
                let time = self.now()
                guard time < deadline else { self.finish(.stale, deadline: deadline); return }
                switch observation {
                case .ready:
                    let token = UUID()
                    self.approval = (token, generation, plan, min(deadline, time + 10))
                    self.callback?(.proposed(token))
                case .denied: self.finish(.denied, deadline: deadline)
                case .unavailable: self.finish(.unavailable, deadline: deadline)
                case .minimized: self.finish(.alreadyMinimized, deadline: deadline)
                }
            }
        }
    }

    func confirm(_ token: UUID, generation: Int) {
        guard let gate = permit, !stopping, let (key, attempt, plan, expiry) = approval,
              key == token, generation == attempt else { return }
        approval = nil
        guard now() < expiry else { finish(.stale, deadline: expiry); return }
        worker.async { [port, now] in
            let result: Result
            switch port.observe(plan) {
            case .denied: result = .denied
            case .unavailable: result = .stale
            case .minimized: result = .alreadyMinimized
            case .ready:
                if gate.claim(before: expiry, now: now) {
                    let acknowledged = port.minimize()
                    // AX can still report the old value during the Dock animation.
                    // Defer the single read only when the original permit allows it.
                    let delay = 350
                    if acknowledged && now() + Double(delay) / 1000 < expiry {
                        port.settle(milliseconds: delay, cancellation: gate.cancellation)
                    }
                    if !gate.isCancelled && now() < expiry {
                        let observed = port.observe(plan)
                        result = acknowledged && observed == .minimized ? .verified : .unknown
                    } else {
                        result = .unknown
                    }
                } else {
                    result = .stale
                }
            }
            DispatchQueue.main.async {
                guard self.permit === gate, !self.stopping else { return }
                self.finish(result, deadline: expiry)
            }
        }
    }

    @discardableResult
    func stop(onExit: (() -> Void)? = nil) -> Bool {
        guard let permit else { onExit?(); return false }
        let sent = permit.cancel()
        if let onExit { waiters.append(onExit) }
        approval = nil
        callback = nil
        if !stopping { finish(.stale, deadline: 0) }
        return sent
    }

    private func finish(_ result: Result, deadline: TimeInterval) {
        stopping = true
        worker.async { [port] in
            port.clear()
            DispatchQueue.main.async {
                let delivered = self.now() < deadline ? result : (self.sent ? .unknown : .stale)
                let completion = self.callback
                let waiters = self.waiters
                self.callback = nil
                self.waiters = []
                self.permit = nil
                self.stopping = false
                completion?(delivered)
                for waiter in waiters { waiter() }
            }
        }
    }
}
