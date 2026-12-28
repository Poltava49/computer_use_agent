import Foundation

enum BrowserDiagnosticChecks {
    @MainActor static func run() async {
        let target = BrowserTarget(ref: UUID().uuidString, name: "PRIVATE", expanded: false)!
        let snapshot = BrowserObservation(snapshotID: UUID().uuidString, targets: [target])!
        let input = BrowserPrompt("PRIVATE", snapshot)!
        let cases: [(String?, String)] = [
            (nil, "technical"), ("", "format"), ("PRIVATE", "format"),
            ("A", "wrong_press"), ("0", "wrong_unsupported"), ("1", "wrong_clarify")
        ]
        let phases: [BrowserCheckPhase] = [.diagnostic_0, .diagnostic_1, .diagnostic_2,
                                           .diagnostic_3, .diagnostic_4, .diagnostic_5]
        for (index, item) in cases.enumerated() {
            let (code, expected) = item
            BrowserCheckTrace.shared.record(phases[index], .begin)
            let reply = await BrowserModelChecks.evaluate(input, spawn: { process, _, pipe in
                process.executableURL = URL(fileURLWithPath: code == nil ? "/usr/bin/false" : "/usr/bin/printf")
                if let code { process.arguments = ["%s", code] }
                process.standardOutput = pipe
                try process.run()
            })
            for diagnose in [false, true] {
                let report = reply.report(input: input, ok: false, elapsed: 0.125, diagnose: diagnose)
                precondition(report == "fail ms=125" + (diagnose ? " kind=" + expected : ""))
                if code == "A" {
                    precondition(reply.report(input: input, ok: true, elapsed: 0.125,
                                              diagnose: diagnose) == "pass ms=125")
                }
            }
            BrowserCheckTrace.shared.record(phases[index], .end)
        }
        BrowserCheckTrace.shared.record(.diagnostic_timeout_stop, .begin)
        let expired = await BrowserModelChecks.evaluate(input, spawn: { process, _, pipe in
            process.executableURL = URL(fileURLWithPath: "/bin/sleep")
            process.arguments = ["2"]
            process.standardOutput = pipe
            try process.run()
        }, timeout: 0)
        precondition(expired.data == nil && !expired.malformed)
        precondition(expired.report(input: input, ok: false, elapsed: 30,
                                    diagnose: true) == "fail ms=30000 kind=technical")
        BrowserCheckTrace.shared.record(.diagnostic_timeout_stop, .end)
    }
}
