# Codex CLI smoke, issue #12

Уточнение протокола: ненулевое поле error у любого состояния MCP-вызова
запрещено. Item ID принадлежит одному типу на весь поток; обычное сообщение
не может повторно использовать ID MCP-вызова и наоборот. Завершение одного
item повторно запрещено, включая обычные сообщения и reasoning.

Отдельный manual test проверяет Codex CLI → MCP → собственное окно.
Runtime продукта и его контракты не меняются.

- AC-01. Используется официальный `codex exec`, существующая ChatGPT auth,
  `--ignore-user-config`, `--ephemeral`. Auth/config пользователя не меняются.
  API key, SDK, прямой API и переключение провайдера запрещены.
- AC-02. Только наш MCP stdio, read-only sandbox, явная локальная конфигурация.
  Штатная среда Code Mode официального Codex CLI разрешена, если она нужна
  выбранной модели. Собственная среда исполнения и собственный Tool Calling
  запрещены. Shell/web/agents отключены поддерживаемыми параметрами.
  Неподдерживаемая версия или недоступная обязательная среда дают отказ.
  Разрешение среды не разрешает дополнительные действия в сценарии:
  принимаются только пять прямых MCP-вызовов из AC-04.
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

## Подтверждённая конфигурация

Поддерживается Codex CLI 0.171.0. Сценарий не редактирует файлы авторизации
и конфигурации. Сам официальный CLI может штатно обновить авторизацию
ChatGPT. Auth не копируется и не переносится в новый CODEX_HOME.

Отключены shell, web, agents, hooks, plugins, browser, computer use
и установка зависимостей workspace. Штатный Code Mode host разрешён.
Его наличие и запуск проверяются до принятия живого результата.
Используются read-only
sandbox, approval_policy=never и только MCP-сервер cua с двумя инструментами.
Пользовательские execpolicy rules и managed requirements сохраняются.
В CLI может оставаться встроенный apply_patch: поддерживаемого параметра
его отключения нет. Любые file_change, command_execution и посторонние
вызовы отклоняются проверкой доказательств. Разрешение на запись не выдаётся.

JSONL result использует structured_content. Parser требует пять завершённых
MCP-вызовов, отсутствие незавершённых вызовов и один терминальный
turn.completed. Произвольный текст до итогового JSON не считается ошибкой
или доказательством выполнения.

При тайм-ауте сначала посылается SIGINT, затем ограниченные SIGTERM/SIGKILL.
Завершение вложенного MCP/окна при принудительном завершении Codex
не доказано. State сохраняет cleanup=unknown, автоматического повтора нет.
После живого запуска отдельно проверяется завершение собственного стенда.

Источники: [официальный non-interactive guide][guide],
[схема CLI 0.171.0][schema], [структура JSONL 0.171.0][events].

[guide]: https://learn.chatgpt.com/docs/non-interactive-mode
[schema]: https://github.com/openai/codex/blob/rust-v0.171.0/codex-rs/core/config.schema.json
[events]: https://github.com/openai/codex/blob/rust-v0.171.0/codex-rs/exec/src/exec_events.rs

## Безопасная диагностика отказа

До повторного live запуска runner сохраняет stage, error_code и счётчики
allowlisted JSONL event/item/tool/status/domainreason. Неизвестные строки
заменяются на unexpected. UUID, пути, narration, raw stdout/stderr и токены
в State запрещены. Evidence сообщает только числовой прогресс и код отказа.
Диагностика не меняет ни один критерий успеха. Unit regression с SECRET
обязан показать причину отказа без сохранения исходного содержимого.

Для CLI 0.171.0 `features.code_mode.enabled=false` вместе с
`features.code_mode.direct_only_tool_namespaces=["mcp__cua"]`
выставляет прямую экспозицию только нашего MCP namespace. Эта локальная
настройка не меняет каталог модели, sandbox или критерии приёмки.
Штатный Code Mode host включается поддерживаемым параметром CLI.
Shell остаётся отключён. Следующий live запуск проверяет совместимость;
автоматического повтора нет.

Ошибка MCP может уточняться только конечным безопасным кодом, полученным
из error.message в памяти. Разрешены transport_closed, connection_closed,
timeout, unknown_tool, invalid_arguments, approval_denied, permission_denied,
unsupported, denied и unexpected. Исходная ошибка не сохраняется. Сводка
всего потока строится до приёмки evidence и включает события после первого
отказа. Дополнение словаря диагностических типов не разрешает эти типы
в критерии успеха Evidence.

Для отдельно разрешённого пользователем сценария локальная конфигурация
задаёт `mcp_servers.cua.tools.observe.approval_mode="approve"` и
`mcp_servers.cua.tools.set_checked.approval_mode="approve"`. Остальные инструменты
сохраняют `default_tools_approval_mode="prompt"`; enabled_tools содержит
ровно observe и set_checked. `startup_readiness="connection"` требует
подтверждения подключения. Глобальные approval_policy=never, read-only
sandbox и managed policies не меняются. Устаревший features.multi_agent
не используется: agents.enabled=false и multi_agent_v2=false сохраняются.
Evidence не игнорирует предупреждения item.error.

Создание subprocess удерживается отдельной задачей. Отмена вызывающего
ожидания не теряет handle: runner дожидается результата spawn с лимитом
15 секунд, затем выполняет ограниченную очистку и возвращает отмену.
Повторная отмена не пропускает очистку. Неизвестный результат очистки
по-прежнему не разрешает повтор сценария.
Ошибки создания временного каталога, чтения диагностики и записи State
проходят через внешний безопасный обработчик. При невозможности сохранить
State возвращается только codex_smoke_state_error без traceback и пути.

Контрпример текущего live запуска: Codex выполнил пять MCP-вызовов,
а внешний стенд подтвердил checked=true,writes=1, но до turn.started
пришёл item.error об отсутствии Code Mode. Такой запуск остаётся отказом,
а не успехом. Для диагностики разрешён только конечный код
code_mode_unavailable, если error.message начинается точной строкой
`Code Mode is unavailable because `. Причина после этой строки не сохраняется.
Этот контрпример относится к прежней конфигурации с отключённым host.
Пользователь согласовал исправление избыточного запрета штатной среды Codex.
Перед изменением реализации AC-02 уточнён: официальный host разрешён,
а остальные ограничения и строгие критерии успеха сохранены. Предупреждение
не игнорируется: новый запуск обязан пройти без него. API-ключи, SDK,
платный API fallback и изменение глобальной конфигурации не допускаются.

## Живая приёмка исправленной конфигурации

Codex CLI 0.171.0, текущая авторизация ChatGPT, модель gpt-6.3-astra,
reasoning medium. Включён официальный host; grpc отключён, чтобы CLI
использовал штатный ProcessOwned provider. Остальные ограничения сохранены.

Результат: codex_smoke_passed. Evidence принял пять прямых MCP-вызовов:
observe(false), set_checked(confirmed), observe(true),
set_checked(already_set), observe(true). Незавершённых вызовов нет,
turn.completed один, ошибок и предупреждений запуска нет. Внешний стенд
подтвердил checked=true,writes=1. После запуска отдельно подтверждено
завершение собственного процесса стенда. Ограничение cleanup=unknown для
принудительного завершения остаётся в силе; этот запуск его не доказывает.
