// Copyright 2026 Computer Use Agent contributors
import AppKit

@main @MainActor private struct ComputerConfirmationChecks {
    static var failures = Set<String>()
    static func check(_ ok: Bool, _ code: String) {
        if !ok { failures.insert(code) }
    }
    static func id() -> String { UUID().uuidString.lowercased() }
    static func proposal(_ name: String, _ replacement: String) -> UIProposal {
        let ref = id()
        let field = UIElement(systemRef: ref, name: name, role: .textField,
            state: SystemUIState(enabled: true, visible: true,
                payload: .text(writable: true, protected: false, value: ""),
                support: [.replaceText])!)!
        let frame = SystemUIObservation(ui: UIObservation(systemSnapshotID: id(), elements: [field])!,
            contextRef: id(), generation: 1, capturedAt: 0, expiresAt: 2)!
        let plan = SystemUIPlan(snapshotID: frame.snapshotID, contextRef: frame.contextRef,
            action: .replaceText(targetRef: ref, text: replacement),
            postcondition: .textEquals(targetRef: ref, desiredText: replacement))!
        return UIProposal(observation: frame, plan: plan, deadline: 60, permit: ActionPermit())!
    }

    static func document(_ view: ComputerConfirmationView) -> String {
        if let scroll = view.subviews.compactMap({ $0 as? NSScrollView }).first,
           let text = scroll.documentView as? NSTextView { return text.string }
        return view.subviews.compactMap { ($0 as? NSTextField)?.stringValue }.first ?? ""
    }

    static func geometry(_ view: ComputerConfirmationView, _ expected: String, _ tag: String) {
        view.layoutSubtreeIfNeeded()
        check(document(view).utf8.elementsEqual(expected.utf8), "document_" + tag)
        guard let scroll = view.subviews.compactMap({ $0 as? NSScrollView }).first,
              let text = scroll.documentView as? NSTextView,
              let layout = text.layoutManager, let container = text.textContainer else {
            if let label = view.subviews.compactMap({ $0 as? NSTextField }).first,
               let cell = label.cell {
                let box = NSRect(x: 0, y: 0, width: label.bounds.width, height: 100000)
                check(cell.cellSize(forBounds: box).height <= label.bounds.height, "clipped_" + tag)
            }
            check(false, "missing_scroll")
            return
        }
        check(!text.isEditable && text.isSelectable && !text.isRichText, "plain_selection")
        check(scroll.hasVerticalScroller && !scroll.hasHorizontalScroller &&
              container.widthTracksTextView && !text.isHorizontallyResizable, "wrap")
        let initialSize = view.frame.size
        layout.ensureLayout(for: container)
        let clip = scroll.contentView
        let range = NSRange(location: text.string.utf16.count - 1, length: 1)
        let glyphs = layout.glyphRange(forCharacterRange: range, actualCharacterRange: nil)
        let rect = layout.boundingRect(forGlyphRange: glyphs, in: container)
            .offsetBy(dx: text.textContainerOrigin.x, dy: text.textContainerOrigin.y)
        let overflow = rect.maxY > clip.bounds.height
        if tag == "replacement" || tag == "multiline" { check(overflow, "long_layout") }
        text.scrollRangeToVisible(range)
        view.layoutSubtreeIfNeeded()
        let visible = text.visibleRect.insetBy(dx: -1, dy: -1)
        check(!rect.isEmpty && visible.contains(rect), "last_glyph_" + tag)
        if overflow { check(clip.bounds.origin.y > 0, "scroll_end_" + tag) }
        check(initialSize == view.frame.size && view.bounds.contains(scroll.frame), "stable_size")
        for button in [view.start, view.stop, view.allow, view.deny] {
            check(button.superview === view && !button.frame.intersects(scroll.frame) &&
                  !button.frame.isEmpty && view.bounds.contains(button.frame), "buttons")
        }
    }

    static func results(_ view: ComputerConfirmationView) {
        let question = String(repeating: "я", count: 509) + "е\u{301}🌙"
        precondition(question.unicodeScalars.count == 512)
        let cases: [(ComputerTaskStatus, ComputerTaskReason)] = [
            (.succeeded, .complete), (.clarification, .complete), (.cancelled, .cancelled),
            (.limit, .deadline), (.denied, .denied), (.unsupported, .unsupported),
            (.staleContext, .staleContext), (.failed, .providerFailure), (.unknown, .executorRejected),
            (.busy, .busy), (.unknown, .cleanupUnknown),
        ]
        var unique = Set<String>()
        for (status, reason) in cases {
            let item = ComputerTaskResult(taskID: id(), status: status,
                effect: status == .succeeded ? .verified : status == .unknown ? .unknown : .none,
                actionCount: 1, planCount: 2, observationCount: 2, elapsedMs: 125,
                reason: reason, clarificationQuestion: status == .clarification ? question : nil)
            let message = ComputerPresentationText.result(item)
            check(unique.insert(message).inserted, "distinct_status")
            check(message.range(of: "[А-Яа-яЁё]", options: .regularExpression) != nil &&
                  !message.contains(status.rawValue) && !message.contains(reason.rawValue) &&
                  !message.contains(item.taskID), "raw_status")
            if status == .clarification {
                check(Data(message.utf8).range(of: Data(question.utf8)) != nil, "question")
                view.status(message)
                geometry(view, message, "question")
            }
            if status == .unknown {
                let lower = message.lowercased()
                check(!lower.contains("готово") && !lower.contains("повторите") &&
                      !lower.contains("успешно"), "unknown_success")
                if reason == .cleanupUnknown {
                    check(lower.contains("очист") && lower.contains("повтор") &&
                          lower.contains("запрещ"), "cleanup_notice")
                }
            }
        }
    }

    static func callbacks(_ view: ComputerConfirmationView) {
        let first = UUID(), second = UUID()
        var replies = [UUID?]()
        view.show("A", token: first) { replies.append($0) }
        let oldButton = view.allow, oldAction = oldButton.action!, oldTarget = oldButton.target!
        view.status("Состояние")
        check(document(view) == "A", "status_overwrite")
        view.show("B", token: second) { replies.append($0) }
        check(replies == [nil] && document(view) == "B", "replacement")
        NSApp.sendAction(oldAction, to: oldTarget, from: oldButton)
        check(replies == [nil] && document(view) == "B", "late_accept")
        let current = view.allow
        let action = current.action!, target = current.target!
        NSApp.sendAction(action, to: target, from: current)
        NSApp.sendAction(action, to: target, from: current)
        check(replies == [nil, second], "single_confirm")
        view.show("C", token: first) { replies.append($0) }
        let deny = view.deny, reject = deny.action!, recipient = deny.target!
        NSApp.sendAction(reject, to: recipient, from: deny)
        NSApp.sendAction(reject, to: recipient, from: deny)
        check(replies == [nil, second, nil], "single_deny")
        view.show("D", token: second) { replies.append($0) }
        view.cancel()
        view.cancel()
        check(replies == [nil, second, nil, nil] &&
              (view.allow.isHidden || !view.allow.isEnabled), "single_cancel")
        view.show("E", token: first) { result in
            replies.append(result)
            view.show("F", token: second) { replies.append($0) }
        }
        let accept = view.allow
        NSApp.sendAction(accept.action!, to: accept.target!, from: accept)
        check(document(view) == "F" && !view.allow.isHidden, "reentry")
        view.cancel()
        check(replies == [nil, second, nil, nil, first, nil], "reentry_tokens")
    }

    static func main() {
        _ = NSApplication.shared
        let view = ComputerConfirmationView()
        let panel = ComputerPanel(contentRect: view.bounds,
            styleMask: [.titled, .closable, .nonactivatingPanel], backing: .buffered, defer: true)
        panel.contentView = view
        let original = panel.frame
        let name = String(repeating: "ц", count: 255) + "🔎"
        let text = String(repeating: "ю", count: 4093) + "е\u{301}🌙"
        precondition(name.unicodeScalars.count == 256 && text.unicodeScalars.count == 4096)
        let item = proposal(name, text)
        let message = ComputerPresentationText.proposal(item)!
        check(message.components(separatedBy: text).count == 2, "duplicate_value")
        check(Data(message.utf8).range(of: Data(text.utf8)) != nil &&
              Data(message.utf8).range(of: Data(name.utf8)) != nil, "value_or_target")
        view.show(message, token: item.token) { _ in }
        geometry(view, message, "replacement")
        view.cancel()
        let offer = SystemUIWindowOffer(token: UUID(), application: name, title: name + "!")
        let grant = ComputerPresentationText.grant(offer)
        check(grant.contains(offer.title) && grant.contains("OpenAI") && grant.contains("Codex")
              && grant.contains("60") && grant.contains("команд"), "grant")
        view.show(grant, token: offer.token) { _ in }
        geometry(view, grant, "grant")
        view.cancel()
        for (tag, value) in [("short", "<b>е\u{301}</b>"),
                             ("multiline", String(repeating: "Строка\n", count: 55) + "🌙")] {
            view.status(value)
            geometry(view, value, tag)
        }
        results(view)
        callbacks(view)
        check(panel.styleMask.contains(.nonactivatingPanel) && !panel.canBecomeKey &&
              !panel.canBecomeMain && !panel.isVisible && panel.frame == original, "panel")
        if !failures.isEmpty {
            print("failed: " + failures.sorted().joined(separator: ","))
            exit(1)
        }
        print("ComputerConfirmationChecks OK")
    }
}
