import Foundation

@MainActor
enum ComputerPresentationText {
    static func grant(_ offer: SystemUIWindowOffer) -> String {
        "Приложение: \(offer.application)\nОкно: \(offer.title)\n\nПоручение и разрешённые данные интерфейса будут переданы OpenAI через Codex по текущему входу ChatGPT. Доступ только для этой команды, до 60 секунд."
    }
    static func proposal(_ proposal: UIProposal) -> String? {
        guard case .system(let action) = proposal.action else { return nil }
        let detail: String
        switch action {
        case .press: detail = "Нажать"
        case .replaceText(_, let text): detail = "Заменить текст на: \(text)"
        case .scroll(_, let direction): detail = "Прокрутить: \(direction.rawValue)"
        case .key(_, let key): detail = "Нажать клавишу: \(key.rawValue)"
        }
        let expected: String
        switch proposal.postcondition.system {
        case .expanded(_, let desired)?: expected = "Раскрыто: \(desired)"
        case .checked(_, let desired)?: expected = "Отмечено: \(desired)"
        case .textEquals(_, let text)?: expected = "Новое значение: \(text)"
        case .focusIs?: expected = "Проверить фокус на цели"
        case .visible?: expected = "Проверить видимость цели"
        case .absent?: expected = "Проверить отсутствие цели"
        case nil: return nil
        }
        return "\(detail)\nЦель: \(proposal.binding.original.name)\n\(expected)"
    }
    static func result(_ result: ComputerTaskResult) -> String {
        "Статус: \(result.status.rawValue). Действий: \(result.actionCount). " +
            (result.reason == .cleanupUnknown ? "Очистка не подтверждена. Повтор запрещён." : "") +
            (result.clarificationQuestion.map { "\n" + $0 } ?? "")
    }
}
