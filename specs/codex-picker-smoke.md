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
- AC-10: до живого запуска make check — 558 unit + 58 integration = 616 passed;
  coverage 90,88%, Ruff/rumdl/mypy/Bandit/pip-audit clean.
- AC-11: независимое ревью принято. Итог живого запуска после исправления
  записан в разделе «Успешная живая приёмка» ниже.

## Уточнение завершения после живого запуска

Первый разрешённый запуск gpt-6.3-astra/medium на собственном стенде
дал accepted_steps=5, pending_calls=0 и внешний counter 1/0/0.
Он завершился cleanup_failed: .served есть, .closed отсутствует.
Оставшихся собственных процессов не найдено. AC-07/AC-11 не приняты.
Следующий запуск выполнен только после нового отдельного разрешения;
его результат приведён ниже.

Codex 0.171.0 при обычном shutdown сохраняет transport во время terminate,
посылает SIGTERM группе MCP и предусматривает SIGKILL через 2 секунды.
См. [rmcp client](https://github.com/openai/codex/blob/rust-v0.171.0/codex-rs/rmcp-client/src/rmcp_client.rs#L1353-L1373)
и [launcher](https://github.com/openai/codex/blob/rust-v0.171.0/codex-rs/rmcp-client/src/stdio_server_launcher.rs#L637-L715).
Точный сигнал живого запуска не трассировался. В прежнем Python fixture
не было обработчика SIGTERM. Обычное завершение по сигналу обходило finally.

- AC-12: только тестовый picker fixture регистрирует SIGTERM в event loop,
  отменяет удерживаемую задачу run и дожидается прежней полной очистки.
  Повторный SIGTERM не отменяет владельца cleanup. Обработчик снимается
  после завершения. Штатный SDK EOF остаётся поддержан. При ошибке cleanup
  .closed не создаётся. Native Session/TTY контракты сохраняются.
- AC-13: offline fake Codex после пяти настоящих MCP-вызовов посылает SIGTERM
  группе собственного MCP, не закрывая stdin предварительно. Дожидается
  выхода в пределах 2 секунд, без принудительного убийства на успешном пути.
  Требуются .closed, строгий counter 1/0/0, termios и отсутствие процессов.
- AC-14: отдельный offline SIGKILL после пяти вызовов обязан давать
  cleanup_failed. .closed отсутствует, accepted_steps=5, pending_calls=0.
  Независимый fake FFI recorder публикует counter при setter, поэтому
  уже выполненная единственная запись сохраняется даже без finally.
  Нет повторного exec, повторной записи и ложного успешного результата.

Новые AC фиксируются до исправления. Они добавляют проверки жизненного цикла
и не заменяют прежние AC-07/AC-11 или живую приёмку.

### Дополнительные доказательства очистки

Offline SIGTERM воспроизвёл отсутствие .closed до исправления. После первой
версии обработчика .closed создаётся, но процесс не выходит за 2 секунды,
пока stdin открыт. Стандартный SDK stdin использует потоковый blocking read.
Ревью также выявило: тип ReviewError/WindowReadError не доказывает успех
cleanup, поскольку тот же тип может обозначать ошибку освобождения.

- AC-15: тестовый fixture передаёт официальному SDK stdio_server собственный
  отменяемый async stdin. Он читает тот же pipe, сохраняет UTF-8 replace,
  JSON/MCP parsing и stdout SDK. Не добавляет инструменты, protocol parser
  или изменения product transport. При завершении закрываются его transport
  и принадлежащий ему fd. EOF и SIGTERM не оставляют блокирующий reader.
  Нельзя заменять очистку os._exit, продлевать grace или ослаблять .closed.
- AC-16: .closed требует независимого успешного возврата всех начатых
  стадий cleanup: выбранный owner, каталог и TTY. Исключения по типу
  не считаются свидетельством успешной очистки. Отказ выбора с успешным
  cleanup по-прежнему создаёт .closed. Типизированная ошибка именно cleanup
  не создаёт маркер, даже когда fd закрыт и fake refs уже нулевые.
  Требуются регрессии ReviewError и WindowReadError, включая api=None.

### Проверка завершения по process handle

На macOS offline SIGTERM выявил EPERM именно в killpg(pid, 0), после
создания .closed. Linux-контейнер выполнил 638 тестов без ошибок.
EPERM не подтверждает исчезновение процесса и не считается успехом.

- AC-17: offline клиент удерживает фактический Process, созданный SDK,
  сверяет PID с собственным recorder и посылает прежний сигнал группе.
  Ожидает Process.wait() в прежние 2 секунды, проверяет exit code 0 для
  SIGTERM и -SIGKILL для SIGKILL. stdin внешнего stdio контекста открыт
  до завершения ожидания. Нельзя считать EPERM равным ESRCH, пропускать
  закрытие, увеличивать grace или перехватывать OS waitpid у SDK.

## Область исправления

Изменён только проверочный стенд и offline тесты. Product Session, native
writer, MCP schemas и production transport сохранены. Отменяемый stdin
и обработчик SIGTERM проверяют жизненный цикл собственного стенда.
Завершение остальных production CLI требует отдельной проверки.
Новые offline проверки не заменяют AC-07/AC-11 на реальной модели.

## Результаты offline исправления

После исправления make check выполнил 638 тестов. Дополнительно прошли две
новые unit-регрессии EPERM/process handle; итоговый набор — 580 unit и
60 integration, всего 640. Покрытие — 90,88%. Ruff, rumdl, strict mypy,
Bandit и pip-audit прошли. Независимое ревью AC-12…AC-17 принято.
Живая приёмка после исправления записана ниже.

## Успешная живая приёмка

На runtime commit 860697b7ff22fa72218801acd8b2e436009a84a9 выполнен
один новый явно разрешённый запуск официального Codex CLI 0.171.0:

```sh
.venv/bin/python tests/manual/codex_picker_smoke.py \
  --test-app /private/tmp/cua-selected-checkbox-app \
  --model gpt-6.3-astra --reasoning medium --allow-test-window
```

Результат — codex_picker_smoke_passed, exit 0. Строгий Evidence и final
прошли проверку: accepted_steps=5, pending_calls=0, stage=complete,
error_code=none. Внешний counter: selected_checked=true, selected_writes=1,
sibling_checked=false, sibling_writes=0, forbidden_actions=0.

Маркеры .served и .closed присутствуют. Termios восстановлен. Приложение
оставалось живым после MCP и закрыто владельцем. cleanup=complete;
отдельная проверка не нашла процессов собственного приложения и MCP.
retry_allowed=false. API-ключи и платный API не использовались.

Независимое ревью безопасного State приняло AC-07 и живую часть AC-11.
640 offline тестов, Docker и CI runtime commit прошли. Итоговое слияние
требует зелёного CI на последнем коммите документации. Эти результаты
не подтверждают завершение остальных production CLI или рабочие приложения.
