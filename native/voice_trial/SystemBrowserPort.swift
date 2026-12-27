// Copyright 2026 Computer Use Agent contributors
import AppKit
import ApplicationServices

final class SystemBrowserPort: BrowserPort, @unchecked Sendable {
    private let core: BrowserObservationPort

    init?(allowedDocument: URL) {
        guard allowedDocument.isFileURL, allowedDocument.host?.isEmpty != false,
              allowedDocument.path.hasPrefix("/"),
              (try? allowedDocument.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true
        else { return nil }
        core = BrowserObservationPort(source: SystemBrowserSource(
            document: allowedDocument.standardizedFileURL.resolvingSymlinksInPath()))
    }

    func observe(deadline: TimeInterval) -> BrowserObservation? { core.observe(deadline: deadline) }
    func validate(snapshotID: String, targetRef: String, deadline: TimeInterval) -> BrowserValidation {
        core.validate(snapshotID: snapshotID, targetRef: targetRef, deadline: deadline)
    }
    func press(snapshotID: String, targetRef: String, claim: @Sendable () -> Bool) -> BrowserPressAttempt {
        core.press(snapshotID: snapshotID, targetRef: targetRef, claim: claim)
    }
    func clear() { core.clear() }
}

// Every AX reference lives on the owning BrowserAction's serial worker.
private final class SystemBrowserSource: BrowserSource, @unchecked Sendable {
    private let document: URL
    private var retained: (NSRunningApplication, AXUIElement, AXUIElement)?
    private var targets = [String: AXUIElement]()
    private var expiry: TimeInterval = 0
    private var now: TimeInterval { ProcessInfo.processInfo.systemUptime }

    init(document: URL) { self.document = document }

    private func budget(_ element: AXUIElement, _ deadline: TimeInterval) -> Bool {
        let remaining = deadline - now
        return remaining > 0 && AXUIElementSetMessagingTimeout(element, Float(min(0.2, remaining))) == .success
    }

    private func value(_ element: AXUIElement, _ key: String, _ deadline: TimeInterval) -> CFTypeRef? {
        guard budget(element, deadline) else { return nil }
        var result: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, key as CFString, &result) == .success,
              now < deadline else { return nil }
        return result
    }

    private func element(_ raw: CFTypeRef?) -> AXUIElement? {
        guard let raw, CFGetTypeID(raw) == AXUIElementGetTypeID() else { return nil }
        return unsafeBitCast(raw, to: AXUIElement.self)
    }

    private func boolean(_ raw: CFTypeRef?) -> Bool? {
        guard let raw, CFGetTypeID(raw) == CFBooleanGetTypeID() else { return nil }
        return CFEqual(raw, kCFBooleanTrue)
    }

    private func children(_ item: AXUIElement, _ deadline: TimeInterval) -> [AXUIElement]? {
        guard budget(item, deadline) else { return nil }
        var rawNames: CFArray?
        guard AXUIElementCopyAttributeNames(item, &rawNames) == .success,
              let names = rawNames as? [String], now < deadline else { return nil }
        guard names.contains(kAXChildrenAttribute) else { return [] }
        guard budget(item, deadline) else { return nil }
        var count: CFIndex = 0
        guard AXUIElementGetAttributeValueCount(item, kAXChildrenAttribute as CFString, &count) == .success,
              count >= 0, count <= 512, budget(item, deadline) else { return nil }
        if count == 0 { return [] }
        var raw: CFArray?
        guard AXUIElementCopyAttributeValues(item, kAXChildrenAttribute as CFString, 0, count, &raw) == .success,
              let entries = raw as? [CFTypeRef], entries.count == count, now < deadline else { return nil }
        let result = entries.compactMap(element)
        return result.count == entries.count ? result : nil
    }

    private func frontmost() -> NSRunningApplication? {
        guard AXIsProcessTrusted(), let app = NSWorkspace.shared.frontmostApplication,
              app.bundleIdentifier == "com.apple.Safari", app.processIdentifier > 0,
              !app.isTerminated, !app.isHidden else { return nil }
        return app
    }

    private func allowed(_ area: AXUIElement, _ deadline: TimeInterval) -> Bool {
        guard let url = value(area, kAXURLAttribute, deadline) as? URL else { return false }
        return BrowserDocument.matches(url, allowed: document)
    }

    private func sameContext(_ app: NSRunningApplication, _ window: AXUIElement,
                             _ area: AXUIElement, _ path: [AXUIElement], _ deadline: TimeInterval) -> Bool {
        guard let active = frontmost(), active.isEqual(app),
              let focused = element(value(AXUIElementCreateApplication(app.processIdentifier),
                                          kAXFocusedWindowAttribute, deadline)),
              CFEqual(focused, window), allowed(area, deadline), now < deadline else { return false }
        guard path.count >= 2, CFEqual(path[0], window), CFEqual(path.last!, area) else { return false }
        for index in 0..<(path.count - 1) {
            guard let current = children(path[index], deadline),
                  current.contains(where: { CFEqual($0, path[index + 1]) }) else { return false }
        }
        return true
    }

    private func context(_ deadline: TimeInterval) -> (NSRunningApplication, AXUIElement, AXUIElement, [AXUIElement], [AXUIElement])? {
        guard now < deadline, let app = frontmost() else { return nil }
        let owner = AXUIElementCreateApplication(app.processIdentifier)
        guard let window = element(value(owner, kAXFocusedWindowAttribute, deadline)),
              value(window, kAXRoleAttribute, deadline) as? String == kAXWindowRole else { return nil }
        var elements = [window]
        let tree = BrowserTree.walk(root: 0) { id in
            let item = elements[id]
            guard let role = self.value(item, kAXRoleAttribute, deadline) as? String else { return nil }
            // Authorise the document before reading any of its descendants.
            if role == "AXWebArea" && !self.allowed(item, deadline) { return nil }
            guard let children = self.children(item, deadline) else { return nil }
            var ids = [Int]()
            for child in children {
                if let existing = elements.firstIndex(where: { CFEqual($0, child) }) {
                    ids.append(existing)
                } else {
                    guard elements.count < 512 else { return nil }
                    ids.append(elements.count)
                    elements.append(child)
                }
            }
            return BrowserTreeNode(role: role, children: ids)
        }
        guard let tree else { return nil }
        guard let areaID = BrowserTree.webArea(in: tree) else { return nil }
        var pathIDs = [areaID]
        while let child = pathIDs.last, child != 0 {
            guard let parent = tree.first(where: { $0.value.children.contains(child) })?.key else { return nil }
            pathIDs.append(parent)
        }
        let path = pathIDs.reversed().map { elements[$0] }
        guard sameContext(app, window, elements[areaID], path, deadline) else { return nil }
        var descendants = [AXUIElement]()
        var pending = [areaID]
        while let id = pending.popLast() {
            descendants.append(elements[id])
            pending.append(contentsOf: tree[id]!.children)
        }
        return (app, window, elements[areaID], descendants, path)
    }

    private func target(_ item: AXUIElement, ref: String, deadline: TimeInterval) -> BrowserTarget? {
        guard value(item, kAXRoleAttribute, deadline) as? String == kAXButtonRole,
              boolean(value(item, kAXEnabledAttribute, deadline)) == true,
              let expanded = boolean(value(item, kAXExpandedAttribute, deadline)),
              budget(item, deadline) else { return nil }
        var rawActions: CFArray?
        guard AXUIElementCopyActionNames(item, &rawActions) == .success,
              let actions = rawActions as? [String], actions.contains(kAXPressAction) else { return nil }
        let name = (value(item, kAXTitleAttribute, deadline) as? String)
            .flatMap { $0.isEmpty ? nil : $0 }
            ?? (value(item, kAXDescriptionAttribute, deadline) as? String)
        guard let name, now < deadline else { return nil }
        return BrowserTarget(ref: ref, name: name, expanded: expanded)
    }

    func read(deadline: TimeInterval) -> [BrowserTarget]? {
        clear()
        guard let (app, window, area, elements, path) = context(deadline) else { return nil }
        var result = [BrowserTarget]()
        for item in elements {
            guard now < deadline else { clear(); return nil }
            let ref = UUID().uuidString
            if let entry = target(item, ref: ref, deadline: deadline) {
                result.append(entry)
                targets[ref] = item
                guard result.count <= 16 else { clear(); return nil }
            }
        }
        guard !result.isEmpty, sameContext(app, window, area, path, deadline) else { clear(); return nil }
        retained = (app, window, area)
        expiry = deadline
        return result
    }

    func current(targetRef: String, deadline: TimeInterval) -> BrowserTarget? {
        let deadline = min(deadline, expiry)
        guard let (originalApp, originalWindow, originalArea) = retained,
              let item = targets[targetRef],
              let (app, window, area, elements, path) = context(deadline),
              !originalApp.isTerminated, originalApp.isEqual(app),
              CFEqual(originalWindow, window), CFEqual(originalArea, area),
              elements.contains(where: { CFEqual($0, item) }) else { return nil }
        guard let result = target(item, ref: targetRef, deadline: deadline),
              sameContext(app, window, area, path, deadline) else { return nil }
        return result
    }

    func press(targetRef: String) -> Bool {
        guard let item = targets[targetRef], budget(item, expiry) else { return false }
        return AXUIElementPerformAction(item, kAXPressAction as CFString) == .success
    }

    func clear() {
        retained = nil
        targets = [:]
        expiry = 0
    }
}
