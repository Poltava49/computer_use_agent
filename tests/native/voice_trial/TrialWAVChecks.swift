// Copyright 2026 Computer Use Agent contributors
import AVFoundation

@main
struct TrialWAVChecks {
    static func main() {
        for rate in [44_100, 48_000, 16_000] {
            for channels in [1, 2] {
                let format = AVAudioFormat(standardFormatWithSampleRate: Double(rate),
                                           channels: AVAudioChannelCount(channels))!
                let source = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(rate))!
                precondition(TrialWAV.encode(source) == nil)
                source.frameLength = source.frameCapacity
                for channel in 0..<channels {
                    let samples = source.floatChannelData![channel]
                    for i in 0..<rate {
                        // Exercise the right channel independently when downmixing.
                        let level: Float = channel == channels - 1 ? 0.5 : 0
                        samples[i] = i < rate / 10 ? level : (i >= rate * 9 / 10 ? -level : 0)
                    }
                }
                guard let wav = TrialWAV.encode(source) else {
                    fatalError("Missing WAV for \(rate) Hz, \(channels) channels")
                }
                precondition(wav.count == 32_044)
                func field(_ offset: Int, _ length: Int) -> Int {
                    wav[offset..<(offset + length)].reversed().reduce(0) { ($0 << 8) | Int($1) }
                }
                precondition(wav.prefix(4) == Data("RIFF".utf8))
                precondition(field(4, 4) == wav.count - 8)
                precondition(wav[8..<16] == Data("WAVEfmt ".utf8))
                precondition(field(16, 4) == 16 && field(20, 2) == 1 && field(22, 2) == 1)
                precondition(field(24, 4) == 16_000 && field(28, 4) == 32_000)
                precondition(field(32, 2) == 2 && field(34, 2) == 16)
                precondition(wav[36..<40] == Data("data".utf8))
                precondition(field(40, 4) == wav.count - 44)
                func sample(_ i: Int) -> Int16 {
                    Int16(truncatingIfNeeded: field(44 + i * 2, 2))
                }
                let expected = 16_384 / channels
                precondition(abs(Int(sample(80)) - expected) < 100)
                precondition(abs(Int(sample(8_000))) < 10)
                precondition(abs(Int(sample(15_920)) + expected) < 100)
            }
        }
        let format = AVAudioFormat(standardFormatWithSampleRate: 16_000, channels: 1)!
        let long = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 480_001)!
        long.frameLength = 480_001
        precondition(TrialWAV.encode(long) == nil)
    }
}
