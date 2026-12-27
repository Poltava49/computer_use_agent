// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
struct TrialPythonChecks {
    static func main() throws {
        let resources = URL(fileURLWithPath: CommandLine.arguments[1])
        let runtime = TrialPython(resources: resources)
        precondition(runtime != nil)
        precondition(runtime?.arguments == [
            "-I", "-S", "-B", resources.appendingPathComponent("classify.py").path
        ])
        let fixture = URL(fileURLWithPath: CommandLine.arguments[2])
        let config = fixture.appendingPathComponent("python-path")
        precondition(TrialPython(resources: fixture) == nil)
        for invalid in ["python3", fixture.path, fixture.appendingPathComponent("absent").path] {
            try invalid.write(to: config, atomically: true, encoding: .utf8)
            precondition(TrialPython(resources: fixture) == nil)
        }
    }
}
