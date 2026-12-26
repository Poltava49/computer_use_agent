import Foundation

extension TrialPlanner {
    @MainActor
    func startWindow(_ request: String, completion: @escaping (WindowPlan?) -> Void) {
        guard !busy, !request.isEmpty, request.unicodeScalars.count <= 256,
              let data = try? JSONEncoder().encode(request),
              let encoded = String(data: data, encoding: .utf8) else {
            completion(nil)
            return
        }
        let prompt = """
        <|turn>user
        Выбери одну метку для просьбы свернуть окно.
        Свернуть Safari или браузер — minimize_safari.
        Свернуть калькулятор — minimize_calculator.
        Неясная цель — clarify.
        Закрытие, запуск, отрицание, несколько действий, прочее — unsupported.
        Просьба: \(encoded.replacingOccurrences(of: "<", with: "\\u003C"))<turn|>
        <|turn>model


        """
        run(prompt, limit: 128, spawn: { process, text, output in
            let grammar = #"""
            root ::= ("minimize_safari" | "minimize_calculator" | "clarify" | "unsupported") pad
            pad ::= " \n\t" pad
            """#
            try Self.launchConfigured(process, prompt: text, output: output, grammar: grammar,
                                      tokens: 12, context: 1024, stopAtMarker: false)
        }) { completion($0.flatMap(WindowPlan.parse)) }
    }
}
