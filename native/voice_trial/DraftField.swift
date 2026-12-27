// Copyright 2026 Computer Use Agent contributors
import AppKit

/// The only editable draft target. No lookup by field contents or focus.
@MainActor
final class DraftField: NSObject, NSTextViewDelegate {
    let scroll = NSScrollView()
    let view = NSTextView(frame: NSRect(x: 0, y: 0, width: 400, height: 72))
    private(set) var revision = 0

    override init() {
        super.init()
        view.isRichText = false
        view.importsGraphics = false
        view.isEditable = true
        view.allowsUndo = false
        view.isAutomaticTextReplacementEnabled = false
        view.isAutomaticSpellingCorrectionEnabled = false
        view.isContinuousSpellCheckingEnabled = false
        view.isHorizontallyResizable = false
        view.isVerticallyResizable = true
        view.autoresizingMask = [.width]
        view.textContainer?.widthTracksTextView = true
        view.textContainer?.containerSize = NSSize(width: 400, height: CGFloat.greatestFiniteMagnitude)
        view.delegate = self
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        scroll.documentView = view
    }

    func textDidChange(_ notification: Notification) {
        revision += 1
    }

    func read(in window: NSWindow) -> String? {
        guard NSApp.isActive, window.isKeyWindow, window.isVisible, !window.isMiniaturized,
              view.window === window, scroll.documentView === view, view.delegate === self,
              !view.isHiddenOrHasHiddenAncestor, !view.visibleRect.isEmpty,
              view.isEditable, !view.isRichText, !view.hasMarkedText() else { return nil }
        let text = view.string
        return DraftPlan.validText(text) ? text : nil
    }

    func write(_ text: String) {
        view.string = text
    }

    func clear() {
        view.string = ""
        revision = 0
    }
}
