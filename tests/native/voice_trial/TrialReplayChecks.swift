// Copyright 2026 Computer Use Agent contributors
import AVFoundation

@main
struct TrialReplayChecks {
    static func main() {
        let mono = AVAudioFormat(standardFormatWithSampleRate: 8_000, channels: 1)!
        let empty = TrialReplay(format: mono)
        precondition(empty.take() == nil)
        let zero = TrialReplay(format: mono)
        zero.append(AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: 1)!)
        precondition(zero.take() == nil)

        for interleaved in [false, true] {
            let stereo = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 48_000,
                                       channels: 2, interleaved: interleaved)!
            let replay = TrialReplay(format: stereo)
            let source = AVAudioPCMBuffer(pcmFormat: stereo, frameCapacity: 5)!
            source.frameLength = 2
            for batch in 0..<3 {
                for channel in 0..<2 {
                    for index in 0..<2 {
                        source.floatChannelData![channel][index * source.stride] =
                            Float(100 * channel + batch * 2 + index)
                    }
                }
                if batch < 2 { replay.append(source) }
            }
            guard let copy = replay.take() else { fatalError("Missing complete replay") }
            precondition(copy.format == stereo && copy.frameLength == 4)
            for channel in 0..<2 {
                for index in 0..<4 {
                    precondition(copy.floatChannelData![channel][index * copy.stride]
                        == Float(100 * channel + index))
                }
            }
            replay.append(source)
            precondition(replay.take() == nil)
        }

        let sample = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: 1)!
        sample.frameLength = 1
        sample.floatChannelData![0][0] = 1
        let changed = TrialReplay(format: mono)
        changed.append(sample)
        let other = AVAudioFormat(standardFormatWithSampleRate: 16_000, channels: 1)!
        let mismatch = AVAudioPCMBuffer(pcmFormat: other, frameCapacity: 1)!
        mismatch.frameLength = 1
        changed.append(mismatch)
        changed.append(sample)
        precondition(changed.take() == nil)

        let full = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: 240_000)!
        full.frameLength = 240_000
        full.floatChannelData![0].initialize(repeating: 0, count: 240_000)
        let exact = TrialReplay(format: mono)
        exact.append(full)
        precondition(exact.take()?.frameLength == 240_000)
        let overflow = TrialReplay(format: mono)
        overflow.append(full)
        overflow.append(sample)
        precondition(overflow.take() == nil)

        // The byte budget applies to all planes together, including at the boundary.
        for frames in [2_097_152, 2_097_153] {
            let format = AVAudioFormat(standardFormatWithSampleRate: Double(frames) / 30,
                                       channels: 2)!
            let input = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 1)!
            input.frameLength = 1
            input.floatChannelData![0][0] = 0
            input.floatChannelData![1][0] = 0
            let replay = TrialReplay(format: format)
            replay.append(input)
            precondition((replay.take() != nil) == (frames == 2_097_152))
        }
    }
}
