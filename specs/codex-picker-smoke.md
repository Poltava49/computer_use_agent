# Проверка локального выбора через Codex CLI

Issue #24. Спецификация фиксируется до реализации.

## Область и контракт

Отдельный manual runner tests/manual/codex_picker_smoke.py запускает
собственный SelectedCheckboxApp и один codex exec через существующую
авторизацию ChatGPT. Нужны явные --test-app, --model, --reasoning,
--allow-test-window. Реальная модель требует отдельного разрешения.
Нет API-ключей, платного API, автоматических повторов и смены провайдера.
Старые arguments/validate/counter и CLI сохраняют контракты.

MCP подключается только к фиксированному tests/fixtures/picker_stand.py,
с приватным TTY и PID дочернего стенда. До PICK 0 и CONFIRM свежего UUID
MCP не доступен. Driver служит только тестовым оператором этого стенда.
В продукте выбор и подтверждение выполняет пользователь.

## Критерии приёмки

- AC-01: до приложения и модели проверить Codex 0.171.0 и ChatGPT login.
  Неподдерживаемый CLI или отсутствие авторизации не запускают модель.
- AC-02: конфигурация сохраняет sandbox read-only, strict config,
  ignore-user-config, JSON Schema, разрешает только observe/set_checked.
  Все прежние запреты инструментов сохранены; входной environment по allowlist.
- AC-03: собственное приложение запускается с удержанием process handle при
  отмене; initial counter строгий: selected_checked=false, sibling_checked=false,
  selected_writes=0, sibling_writes=0, forbidden_actions=0. Лишние ключи,
  bool вместо int, int вместо bool и файл больше 4096 байт запрещены.
- AC-04: private PTY driver ждёт первый prompt не более 30 секунд.
  Проверяет полный каталог ровно двух enabled checkbox с индексами 0 и 1,
  отправляет только PICK 0; затем не более 5 секунд ждёт preview и подтверждает
  канонический UUID v4. Ввод/вывод ограничен 4096 байт на фазу. До полного
  prompt ответ не отправляется. Нет повторов, чтения stdin и чужого TTY.
- AC-05: ровно один модельный codex exec; максимум 180 секунд на основной
  сценарий, ограниченный вывод. Существующий Evidence проверяет ровно пять
  вызовов observe/set_checked/observe/set_checked/observe, свежие ссылки,
  confirmed затем already_set. Итог строго {"status":"completed"}.
- AC-06: независимый конечный counter имеет точные ключи AC-03:
  selected_checked=true, sibling_checked=false, selected_writes=1,
  sibling_writes=0, forbidden_actions=0. Чтение ограничено 4096 байт.
- AC-07: успех требует .served, .closed, восстановления termios и живого
  приложения после окончания MCP. Только владелец завершает приложение.
  На Darwin допускается только системный бит PENDIN при сравнении termios.
- AC-08: удерживать subprocess, driver и cleanup при повторной отмене.
  Завершать всю группу Codex, дождаться driver, затем независимо закрывать
  оба PTY fd и завершать приложение. Ошибка одного cleanup не пропускает
  остальные. Cleanup ограничен; результат фиксируется. Нет сиротских задач.
- AC-09: при auth/quota (включая turn.failed с exit 0), timeout, отмене,
  ошибке протокола/счётчика/cleanup сохранить безопасный State с этапом,
  статусом, accepted_steps, pending_calls, конечными безопасными счётчиками
  событий и cleanup. retry_allowed=false. Не сохранять raw JSONL, stderr,
  TTY transcript, содержимое окна, токены или пути пользовательских данных.
- AC-10: unit-тесты покрывают builder/driver/counter/ошибки/отмену/State;
  интеграционный тест использует fake Codex subprocess, настоящий private PTY
  и MCP fixture без модели/GUI. Доказывает порядок подтверждений, пять вызовов,
  cleanup и отсутствие повторов. Прежние тесты неизменны по контракту.
- AC-11: make check, независимое ревью и CI обязательны. Реальная приёмка
  отдельной конкретной командой после разрешения пользователя. До неё PR
  остаётся черновиком, AC-11 отмечается частично открытым.

## Ошибки и ограничения

Статусы конечны: passed, unsupported_cli, auth_required, quota_exhausted,
timeout, cancelled, execution_failed, invalid_evidence, invalid_counter,
confirmation_failed, cleanup_failed. Неопределённый исход записи не повторять.
State хранить в приватном временном каталоге, не в Git. Контракт не доказывает
совместимость рабочих приложений. Откат — revert отдельного PR.

## Связь с проверками

- AC-01, AC-03: test_preflight_and_initial_counter_block_model и строгий counter.
- AC-02: test_fixed_builder и прежний test_isolated_arguments.
- AC-04: unit полного prompt, неверных типов, лимита и остановки driver.
- AC-05, AC-06: прежний Evidence, новый strict counter и настоящий MCP
  в test_codex_picker_process.py; отдельный malformed counter.
- AC-07, AC-08: процессный тест повторной отмены, .served/.closed,
  проверка fd, termios и независимого cleanup в unit и integration.
- AC-09: partial_quota и отмена после первого observe сохраняют
  accepted_steps=1, pending_calls=0. State не содержит SECRET и raw-данных.
- AC-10: make check — 558 unit + 58 integration = 616 passed;
  coverage 90,88%, Ruff/rumdl/mypy/Bandit/pip-audit clean.
- AC-11: независимое ревью принято. Реальная модель не запускалась.
  Живая приёмка остаётся открытой до отдельного разрешения пользователя.
