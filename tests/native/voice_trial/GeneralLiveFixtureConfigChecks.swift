// Copyright 2026 Computer Use Agent contributors
// Pure Foundation checks only; no AppKit entry or accessibility calls.
import Foundation

@main
struct GeneralLiveFixtureConfigChecks {
    static func invalid(_ body: () throws -> Void) {
        do { try body(); preconditionFailure("invalid config accepted") }
        catch GeneralLiveFixtureConfig.Error.invalid {}
        catch { preconditionFailure("unclassified config error") }
    }

    static func data(_ first: Any = "Новая подпись", _ second: Any = "Новый сосед",
                     _ reverse: Any = false) -> Data {
        try! JSONSerialization.data(withJSONObject: [
            "first": first, "second": second, "reverse": reverse])
    }

    static func main() throws {
        precondition(CommandLine.arguments.count == 2)
        let folder = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        for reverse in [false, true] {
            let config = try GeneralLiveFixtureConfig.parse(data("first", "second", reverse))
            precondition(config.first == "first" && config.second == "second")
            precondition(config.reverse == reverse)
        }
        _ = try GeneralLiveFixtureConfig.parse(data(String(repeating: "🙂", count: 64)))
        var padded = data()
        padded.append(Data(repeating: 32, count: 4096 - padded.count))
        _ = try GeneralLiveFixtureConfig.parse(padded)
        invalid { _ = try GeneralLiveFixtureConfig.parse(padded + Data([32])) }
        for bad in ["", " ", String(repeating: "x", count: 65),
                    "e" + String(repeating: "\u{0301}", count: 64), "before\u{0}after"] {
            invalid { _ = try GeneralLiveFixtureConfig.parse(data(bad)) }
        }
        for raw in [Data(), Data([255]), Data("[]".utf8),
                    Data(#"{"first":"a","second":"b"}"#.utf8),
                    Data(#"{"first":"a","second":"b","reverse":false,"extra":0}"#.utf8),
                    data(42), data("first", NSNull()), data("first", "second", 1)] {
            invalid { _ = try GeneralLiveFixtureConfig.parse(raw) }
        }
        let file = folder.appendingPathComponent("config.json")
        try data().write(to: file)
        let loaded = try GeneralLiveFixtureConfig.load(file.path)
        precondition(loaded.first == "Новая подпись")
        let link = folder.appendingPathComponent("config-link")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: file)
        invalid { _ = try GeneralLiveFixtureConfig.load(link.path) }
        invalid { _ = try GeneralLiveFixtureConfig.load(folder.path) }
        invalid { _ = try GeneralLiveFixtureConfig.load(folder.appendingPathComponent("missing").path) }
        try (padded + Data([32])).write(to: file)
        invalid { _ = try GeneralLiveFixtureConfig.load(file.path) }
        print("General live config checks OK")
    }
}
