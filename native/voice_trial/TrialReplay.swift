// Copyright 2026 Computer Use Agent contributors
import AVFoundation

/// The caller serializes access with the live request's audio lock.
final class TrialReplay {
    private var storage: AVAudioPCMBuffer?

    init(format: AVAudioFormat) {
        let frames = (format.sampleRate * 30).rounded(.down)
        let planes = format.isInterleaved ? 1 : Int(format.channelCount)
        let stride = Int(format.streamDescription.pointee.mBytesPerFrame)
        guard format.streamDescription.pointee.mFormatID == kAudioFormatLinearPCM,
              planes > 0, stride > 0, frames >= 1,
              frames <= Double((16 * 1024 * 1024) / planes / stride) else { return }
        storage = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(frames))
    }

    func append(_ buffer: AVAudioPCMBuffer) {
        guard let copy = storage else { return }
        let count = buffer.frameLength
        guard buffer.format == copy.format, count > 0,
              count <= copy.frameCapacity - copy.frameLength else {
            storage = nil
            return
        }
        let stride = Int(copy.format.streamDescription.pointee.mBytesPerFrame)
        let offset = Int(copy.frameLength) * stride
        let size = Int(count) * stride
        copy.frameLength += count
        let source = UnsafeMutableAudioBufferListPointer(buffer.mutableAudioBufferList)
        let target = UnsafeMutableAudioBufferListPointer(copy.mutableAudioBufferList)
        guard source.count == target.count, !source.isEmpty else {
            storage = nil
            return
        }
        // Copy each plane before the tap can reuse its backing memory.
        for index in target.indices {
            guard let src = source[index].mData, let dst = target[index].mData,
                  source[index].mNumberChannels == target[index].mNumberChannels,
                  source[index].mDataByteSize >= size,
                  target[index].mDataByteSize >= offset + size else {
                storage = nil
                return
            }
            dst.advanced(by: offset).copyMemory(from: src, byteCount: size)
        }
    }

    func take() -> AVAudioPCMBuffer? {
        defer { storage = nil }
        guard let copy = storage, copy.frameLength > 0 else { return nil }
        return copy
    }
}
