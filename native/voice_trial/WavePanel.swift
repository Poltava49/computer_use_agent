// Copyright 2026 Computer Use Agent contributors
import AppKit

struct WaveFrame {
    let gain: Double
    let moving: Bool

    init(mode: String, reduceMotion: Bool) {
        switch mode {
        case "listen": gain = 0.64
        case "speak": gain = 1
        default: gain = 0
        }
        moving = gain > 0 && !reduceMotion
    }

    func lines(seconds: Double) -> [[CGPoint]] {
        guard gain > 0 else { return [] }
        let tau = 2 * Double.pi
        let t = moving ? tau * seconds.truncatingRemainder(dividingBy: 6) / 6 : 0
        var strength = 0.66 + 0.16 * sin(3 * t + 0.5)
        strength += 0.10 * sin(7 * t) + 0.07 * cos(11 * t)
        return [0.0, 1.0].map { (i: Double) -> [CGPoint] in
            let amplitude = 65 * gain * strength * (i == 0 ? 1 : 0.88)
            let frequency = tau * (1.17 + 0.065 * sin(t + i))
            let shift = Double.pi + 0.35 * cos(2 * t)
            let phase = -2 * t + 0.45 * sin(3 * t + i) + i * shift
            return (0...128).map { (n: Int) -> CGPoint in
                let u = Double(n) / 128
                let edge = sin(Double.pi * u)
                let envelope = 0.32 + 0.68 * edge * edge
                let y = 130 + amplitude * envelope * sin(frequency * u + phase)
                return CGPoint(x: 20 + 600 * u, y: y)
            }
        }
    }
}

private final class WaveView: NSView {
    override var isFlipped: Bool { true }
    var waves = WaveFrame(mode: "hidden", reduceMotion: false)
    var start = ProcessInfo.processInfo.systemUptime

    @objc func redrawFrame(_ timer: Timer) { needsDisplay = true }

    override func draw(_ dirtyRect: NSRect) {
        guard let context = NSGraphicsContext.current?.cgContext else { return }
        context.clear(dirtyRect)
        context.scaleBy(x: bounds.width / 640, y: bounds.height / 260)
        context.setStrokeColor(NSColor(srgbRed: 1, green: 242/255, blue: 207/255, alpha: 1).cgColor)
        context.setLineWidth(10)
        context.setLineCap(.round)
        context.setLineJoin(.round)
        context.setShadow(offset: .zero, blur: 6, color: NSColor.black.withAlphaComponent(0.55).cgColor)
        for points in waves.lines(seconds: ProcessInfo.processInfo.systemUptime - start) {
            context.addLines(between: points)
            context.strokePath()
        }
    }
}

@MainActor
final class WavePanel: NSObject {
    private let view = WaveView(frame: NSRect(x: 0, y: 0, width: 320, height: 130))
    private let panel: NSPanel
    private var timer: Timer?
    private var mode = "hidden"

    override init() {
        panel = NSPanel(contentRect: view.bounds, styleMask: [.borderless, .nonactivatingPanel],
                        backing: .buffered, defer: true)
        super.init()
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.level = .floating
        panel.hidesOnDeactivate = false
        panel.ignoresMouseEvents = true
        panel.contentView = view
        NSWorkspace.shared.notificationCenter.addObserver(
            self, selector: #selector(refresh), name: NSWorkspace.accessibilityDisplayOptionsDidChangeNotification,
            object: nil)
    }

    func setMode(_ mode: String) {
        guard self.mode != mode else { return }
        self.mode = mode
        refresh()
    }

    @objc private func refresh() {
        timer?.invalidate()
        timer = nil
        view.waves = WaveFrame(mode: mode, reduceMotion: NSWorkspace.shared.accessibilityDisplayShouldReduceMotion)
        guard view.waves.gain > 0, let screen = NSScreen.main else {
            panel.orderOut(nil)
            return
        }
        let area = screen.visibleFrame
        panel.setFrameOrigin(NSPoint(x: area.midX - panel.frame.width/2, y: area.minY + 12))
        view.start = ProcessInfo.processInfo.systemUptime
        view.needsDisplay = true
        panel.orderFrontRegardless()
        if view.waves.moving {
            let tick = Timer(timeInterval: 1.0 / 60, target: view,
                             selector: #selector(WaveView.redrawFrame(_:)), userInfo: nil,
                             repeats: true)
            RunLoop.main.add(tick, forMode: .common)
            timer = tick
        }
    }

    deinit { timer?.invalidate() }
}
