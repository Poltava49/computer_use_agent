# Codex CLI smoke, issue #12

Отдельный manual test проверяет Codex CLI → MCP → собственное окно.
Runtime продукта и его контракты не меняются.

- AC-01. Используется официальный `codex exec`, существующая ChatGPT auth,
  `--ignore-user-config`, `--ephemeral`. Auth/config пользователя не меняются.
  API key, SDK, прямой API и переключение провайдера запрещены.
- AC-02. Только наш MCP stdio, read-only sandbox, явная локальная конфигурация.
  Shell/web/agents отключены поддерживаемыми параметрами. Неподдерживаемая
  версия или невозможность изоляции дают отказ до GUI/model запуска.
- AC-03. До subprocess обязательны test-app, model, reasoning и явный
  allow-test-window. Запуск через asyncio.create_subprocess_exec, shell=False.
  Prompt содержит только задачу стенда. JSON Schema закрывает final result.
- AC-04. В JSONL должны быть completed MCP calls нашего сервера:
  observe false, set true confirmed, observe, set same already_set, observe true.
  Проверяются tool name, arguments, result и одноразовые ссылки.
  Текст модели не подтверждает успех.
- AC-05. Внешний fixture state строго checked=true,writes=1. Структурированный
  final result также валиден, но сам по себе недостаточен.
- AC-06. Общий deadline 180 секунд, stdout ограничен 1MB. Отмена/timeout
  останавливает CLI, без retry. Quota/auth/protocol error — отдельный отказ,
  без API fallback. Рабочий каталог 0700 сохраняет безопасный State при отказе.
  Raw JSONL/stderr/auth/секреты не сохраняются и не печатаются.
- AC-07. Unit tests fake subprocess проверяют argv/config, schema/evidence,
  malformed events, foreign tools, quota, timeout/cancel и отсутствие fallback.
  Живой сценарий запускает root отдельно после ревью. CI не вызывает модели/ОС.

Точная supported конфигурация CLI и структура JSONL уточняются по текущим
официальным docs и установленной версии до реализации AC-02/04.
