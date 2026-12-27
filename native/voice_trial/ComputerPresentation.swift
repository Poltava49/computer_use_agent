import Foundation

@MainActor
enum ComputerPresentationText {
    static func grant(_ offer: SystemUIWindowOffer) -> String {
        "Приложение: \(offer.application)\nОкно: \(offer.title)\n\nПоручение и разрешённые данные интерфейса будут переданы OpenAI через Codex по текущему входу ChatGPT. Доступ только для этой команды, до 60 секунд."
    }
    static func proposal(_ proposal: UIProposal) -> String? {
        guard case .system(let action) = proposal.action else { return nil }
        if case .replaceText(_, let text) = action {
            return "Заменить текст.\nЦель: \(proposal.binding.original.name)\nНовое значение:\n\(text)"
        }
        let detail: String
        switch action {
        case .press: detail = "Нажать"
        case .replaceText: return nil
        case .scroll(_, let direction):
            let directions: [SystemUIDirection: String] = [
                .up: "вверх", .down: "вниз", .left: "влево", .right: "вправо"]
            detail = "Прокрутить: " + directions[direction]!
        case .key(_, let key):
            let keys: [SystemUIKey: String] = [.tab: "Tab", .shiftTab: "Shift + Tab", .escape: "Escape"]
            detail = "Нажать клавишу: " + keys[key]!
        }
        let expected: String
        switch proposal.postcondition.system {
        case .expanded(_, let desired)?: expected = "После действия раскрыто: " + (desired ? "да" : "нет")
        case .checked(_, let desired)?: expected = "После действия отмечено: " + (desired ? "да" : "нет")
        case .textEquals(_, let text)?: expected = "Ожидаемое значение:\n\(text)"
        case .focusIs?: expected = "Проверить фокус на цели"
        case .visible?: expected = "Проверить видимость цели"
        case .absent?: expected = "Проверить отсутствие цели"
        case nil: return nil
        }
        return "\(detail)\nЦель: \(proposal.binding.original.name)\n\(expected)"
    }
    static func result(_ result: ComputerTaskResult) -> String {
        if result.reason == .cleanupUnknown {
            return "Очистка не подтверждена. Результат неизвестен. Повтор запрещён."
        }
        switch result.status {
        case .succeeded: return "Готово. Результат проверен."
        case .clarification:
            return "Нужно уточнение." + (result.clarificationQuestion.map { "\n" + $0 } ?? "")
        case .cancelled: return "Команда отменена."
        case .limit: return "Достигнут предел времени или действий. Выполнение остановлено."
        case .denied: return "Действие не разрешено."
        case .unsupported: return "Это действие пока не поддерживается."
        case .staleContext: return "Окно или цель изменились. Команда остановлена."
        case .failed: return "Не удалось подтвердить результат команды."
        case .unknown: return "Результат неизвестен. Повтор запрещён."
        case .busy: return "Предыдущая команда ещё выполняется или завершает очистку."
        }
    }
}
