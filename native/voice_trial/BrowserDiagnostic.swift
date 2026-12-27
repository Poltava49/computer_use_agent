import Foundation

enum BrowserStage: String, Sendable {
    case begin, observe, input, select, deadline
    case validateExpanded = "validate_expanded"
    case validateStale = "validate_stale"
    case validateDenied = "validate_denied"
    case validateUnavailable = "validate_unavailable"
    case pressNotSent = "press_not_sent"
}

enum BrowserReason: String, Sendable, CaseIterable {
    case busy, locked, expired, expanded, stale, denied, unavailable
    case observationFailed = "observation_failed"
    case invalidInput = "invalid_input"
    case selectionRejected = "selection_rejected"
    case invalidTarget = "invalid_target"
    case alreadyExpanded = "already_expanded"
    case notSent = "not_sent"
    case accessDenied = "access_denied"
    case safariInactive = "safari_inactive"
    case windowUnavailable = "window_unavailable"
    case documentMismatch = "document_mismatch"
    case treeOrAXReadFailed = "tree_or_ax_read_failed"
    case noTargets = "no_targets"
    case targetLimit = "target_limit"
    case contextChanged = "context_changed"
    case targetChanged = "target_changed"
    case unknownReason = "unknown_reason"
}

struct BrowserDiagnostic: Sendable, Equatable {
    let stage: BrowserStage
    let reason: BrowserReason

    func line(attempt: Int) -> String {
        "event=browser_rejected attempt=\(attempt) stage=\(stage.rawValue) reason=\(reason.rawValue)"
    }

    var message: String {
        switch reason {
        case .accessDenied, .denied:
            return "macOS не разрешила доступ к окну Safari. Проверьте «Универсальный доступ»."
        case .safariInactive:
            return "Safari неактивен. Откройте тестовую страницу в Safari и начните заново."
        case .windowUnavailable:
            return "Не удалось получить активное окно Safari."
        case .documentMismatch:
            return "В активной вкладке Safari открыта другая страница. Откройте тестовую страницу."
        case .contextChanged:
            return "Активное окно или вкладка изменились. Начните заново."
        case .targetChanged, .invalidTarget:
            return "Выбранная кнопка изменилась или недоступна. Начните заново."
        case .expanded, .alreadyExpanded:
            return "Выбранная кнопка уже раскрыта."
        case .selectionRejected:
            return "Не получен допустимый выбор кнопки от локальной модели."
        case .noTargets:
            return "На разрешённой странице не найдены подходящие кнопки."
        case .targetLimit:
            return "На странице больше допустимого числа кнопок."
        case .expired:
            return "Время попытки истекло. Начните заново."
        case .busy:
            return "Предыдущая попытка ещё не завершена."
        case .locked:
            return "Результат предыдущего действия неизвестен. Проверьте Safari и перезапустите Саманту."
        case .invalidInput:
            return "Не удалось подготовить запрос выбора кнопки."
        case .treeOrAXReadFailed, .observationFailed:
            return "Не удалось прочитать кнопки активной вкладки Safari."
        case .stale, .unavailable, .notSent, .unknownReason:
            return "Не удалось повторно проверить кнопку Safari. Нажатие не отправлено."
        }
    }
}
