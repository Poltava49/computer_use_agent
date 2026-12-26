import AppKit

/// Never order a window on screen. Positive key-window checks belong to V1.
@main
struct DraftFieldChecks {
    @MainActor
    static func main() {
        _ = NSApplication.shared
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 400, height: 100),
                              styleMask: .borderless, backing: .buffered, defer: true)
        let field = DraftField()
        window.contentView = field.scroll
        precondition(field.scroll.documentView === field.view)
        precondition(field.view.window === window && !window.isVisible)
        precondition(field.view.isEditable && !field.view.isRichText && !field.view.allowsUndo)
        let original = "e\u{301}\n \t"
        field.write(original)
        precondition(field.view.string.utf8.elementsEqual(original.utf8))
        precondition(field.read(in: window) == nil)
        let initial = field.revision
        for text in ["B", original] {
            let range = NSRange(location: 0, length: field.view.string.utf16.count)
            precondition(field.view.shouldChangeText(in: range, replacementString: text))
            field.view.replaceCharacters(in: range, with: text)
            field.view.didChangeText()
        }
        precondition(field.view.string.utf8.elementsEqual(original.utf8))
        precondition(field.revision >= initial + 2)
        field.clear()
        precondition(field.view.string.isEmpty && !window.isVisible)
    }
}
