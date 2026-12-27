// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
struct WavePanelChecks {
    static func main() {
        for mode in ["hidden", "Listen", "", "unknown"] {
            let frame = WaveFrame(mode: mode, reduceMotion: false)
            precondition(!frame.moving && frame.lines(seconds: 0).isEmpty)
        }
        let reference = [[103.31, 175.72], [137.75, 128.77]]
        for mode in ["listen", "speak"] {
            let frame = WaveFrame(mode: mode, reduceMotion: false)
            let reduced = WaveFrame(mode: mode, reduceMotion: true)
            precondition(frame.moving && !reduced.moving)
            precondition(frame.lines(seconds: 0) == frame.lines(seconds: 6))
            precondition(frame.lines(seconds: 0) == reduced.lines(seconds: 1.5))
            for (index, seconds) in [0.0, 1.5].enumerated() {
                let paths = frame.lines(seconds: seconds)
                precondition(paths.count == 2)
                for (line, points) in paths.enumerated() {
                    precondition(points.count == 129)
                    precondition(points.first?.x == 20 && points.last?.x == 620)
                    let gain = mode == "listen" ? 0.64 : 1
                    let expected = 130 + gain * (reference[index][line] - 130)
                    precondition(abs(points[64].y - expected) < 0.01)
                }
            }
        }
    }
}
