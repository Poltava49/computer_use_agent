// Copyright 2026 Computer Use Agent contributors
import AVFoundation

/// Encode a complete, bounded recording for the local recognizer's stdin.
enum TrialWAV {
    static func encode(_ source: AVAudioPCMBuffer) -> Data? {
        let rate = source.format.sampleRate
        let frames = Double(source.frameLength)
        guard rate.isFinite, rate > 0, frames > 0, frames <= rate * 30,
              let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16_000,
                                         channels: 1, interleaved: true),
              let converter = AVAudioConverter(from: source.format, to: format) else { return nil }
        converter.downmix = true
        let expected = frames * format.sampleRate / rate
        let capacity = AVAudioFrameCount(expected.rounded(.up)) + 1
        guard let output = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: capacity) else {
            return nil
        }

        var supplied = false
        let status = converter.convert(to: output, error: nil) { _, state in
            if supplied {
                state.pointee = .endOfStream
                return nil
            }
            supplied = true
            state.pointee = .haveData
            return source
        }
        guard status != .error, supplied, output.frameLength > 0,
              abs(Double(output.frameLength) - expected) < 1,
              let samples = output.int16ChannelData?[0] else { return nil }

        let bytes = output.frameLength * 2
        var wav = Data(capacity: 44 + Int(bytes))
        func write<T: FixedWidthInteger>(_ number: T) {
            withUnsafeBytes(of: number.littleEndian) { wav.append(contentsOf: $0) }
        }
        wav.append(contentsOf: "RIFF".utf8)
        write(36 + bytes)
        wav.append(contentsOf: "WAVEfmt ".utf8)
        write(UInt32(16))
        write(UInt16(1))
        write(UInt16(1))
        write(UInt32(16_000))
        write(UInt32(32_000))
        write(UInt16(2))
        write(UInt16(16))
        wav.append(contentsOf: "data".utf8)
        write(bytes)
        // AVAudioPCMBuffer uses native byte order, little-endian on macOS.
        wav.append(Data(bytes: samples, count: Int(bytes)))
        return wav
    }
}
