// Copyright 2026 Computer Use Agent contributors
import Foundation

@main struct WhisperArgumentsChecks {
    static func main() {
        let model = "/owned synthetic/model.bin"
        let cases: [(Int, Int)] = [(44, 256), (45, 256),
            (44 + 224 * 640, 256), (45 + 224 * 640, 257),
            (44 + 1467 * 640, 1499), (45 + 1467 * 640, 1500),
            (44 + 1468 * 640, 1500), (Int.max, 1500)]
        for (count, positions) in cases {
            let expected = ["-m", model, "-l", "ru", "--prompt", "Саманта",
                            "-ac", String(positions), "-bs", "1", "-bo", "1",
                            "-nf", "-np", "-nt", "-t", "4", "-f", "-"]
            precondition(TrialWhisper.arguments(modelPath: model, audioByteCount: count) == expected)
        }
        for count in [-1, 0, 43] {
            precondition(TrialWhisper.arguments(modelPath: model, audioByteCount: count) == nil)
        }
        for path in ["", "bad\u{0}path"] {
            precondition(TrialWhisper.arguments(modelPath: path, audioByteCount: 44) == nil)
        }
        precondition(TrialWhisper.arguments(modelPath: " ", audioByteCount: 44)?[1] == " ")
        for text in ["Саманда: проверь", "Samantha. проверь", "проверь состояние"] {
            let transcript = TrialWhisper.transcript(Data(text.utf8))!
            precondition(TrialPlan.request(transcript) == nil)
        }
        precondition(TrialWhisper.transcript(Data([0xff])) == nil)
        precondition(TrialWhisper.transcript(Data("a\u{0}b".utf8)) == nil)
        precondition(TrialWhisper.transcript(Data(String(repeating: "я", count: 257).utf8)) == nil)
        precondition(TrialWhisper.transcript(Data(repeating: 32, count: 4097)) == nil)
        print("Whisper argv checks OK")
    }
}
