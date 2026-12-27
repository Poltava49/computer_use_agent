// Copyright 2026 Computer Use Agent contributors
import Foundation

struct TrialPython {
    let executable: URL
    let arguments: [String]

    init?(resources: URL) {
        let config = resources.appendingPathComponent("python-path")
        guard let path = try? String(contentsOf: config, encoding: .utf8),
              path.hasPrefix("/"), !path.contains("\0"),
              FileManager.default.isExecutableFile(atPath: path) else { return nil }
        executable = URL(fileURLWithPath: path)
        guard (try? executable.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true
        else { return nil }
        arguments = ["-I", "-S", "-B", resources.appendingPathComponent("classify.py").path]
    }
}
