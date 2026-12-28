// Copyright 2026 Computer Use Agent contributors
import CoreFoundation
import Foundation
import Darwin

struct GeneralLiveFixtureConfig {
    enum Error: Swift.Error { case invalid }
    let first: String
    let second: String
    let reverse: Bool

    private static func label(_ raw: Any?) -> String? {
        guard let value = raw as? String else { return nil }
        let text = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, text.unicodeScalars.count <= 64,
              text.utf8.count <= 256,
              !text.unicodeScalars.contains(where: { $0.properties.generalCategory == .control })
        else { return nil }
        return text
    }

    static func parse(_ data: Data) throws -> Self {
        guard data.count <= 4096,
              let raw = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              Set(raw.keys) == ["first", "second", "reverse"],
              let first = label(raw["first"]), let second = label(raw["second"]),
              let reverse = raw["reverse"] as? NSNumber,
              CFGetTypeID(reverse) == CFBooleanGetTypeID() else { throw Error.invalid }
        return Self(first: first, second: second, reverse: reverse.boolValue)
    }

    static func load(_ path: String) throws -> Self {
        let fd = open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
        guard fd >= 0 else { throw Error.invalid }
        defer { close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
              info.st_size >= 0, info.st_size <= 4096 else { throw Error.invalid }
        var bytes = [UInt8](repeating: 0, count: 4097)
        var total = 0
        while total < bytes.count {
            let count = bytes.withUnsafeMutableBytes {
                read(fd, $0.baseAddress!.advanced(by: total), $0.count - total)
            }
            guard count >= 0 else { throw Error.invalid }
            if count == 0 { break }
            total += count
        }
        guard total <= 4096 else { throw Error.invalid }
        return try parse(Data(bytes.prefix(total)))
    }
}
