# Ограниченная диагностика BrowserPress watchdog

Issue #187. Critical, defect=false diagnostic. Писатель root,
архитектор reviewer182. База5545bf4, зависимость PR #186.

## Факты и границы

CI52259921787: fixture и observation прошли, checks в browser-press runner
получил Alarm clock14/exit142. В BrowserPressChecks действует alarm20.
Runner при set-e удаляет redirected stdout/stderr своим EXIT trap, поэтому
последняя фаза неизвестна. Причина ожидания не установлена.

Только тестовая диагностика. Production, timeout20, deadlines, порядок,
assertions, compileflags и mandatory combined CI не менять. Нельзя повторять
запуск до зелёного, превращать alarm в успех или увеличивать таймаут.

## Контракт

Тест фиксирует закрытые begin/end phase IDs для существующих групп:
provider mapping/process, шести diagnostic категорий и timeout-stop,
cancelled selection, восьми action modes. Числовые или статические метки
не содержат имён, текста команд, refs, PID, paths или сырых выводов процесса.
Trace только в собственном temp runner, ограничен размером и числом записей.

При nonzero runner до cleanup печатает только закрытую ограниченную
диагностику. Исходный numeric status, включая142, сохраняется. Нет blind dump
stdout/stderr. Успех сохраняет прежний точный stdout и пустой stderr.
Trace missing/invalid/oversize сообщает только фиксированный статус и не
может превратить исходный отказ в PASS. Cleanup только собственного temp.

Реализация минимальная: phase recorder и небольшой failure reporter,
без нового process framework/исполнителя. Диагностические tests могут
использовать собственные synthetic commands, но не desktop/model/key.

## Критерии

- AC-01: закрытые begin/end метки позволяют определить последнюю начатую
  и завершённую группу; данные только в own temp, bounded/no sensitive data.
- AC-02: failure reporter сохраняет numeric exit/signal142, не раскрывает
  raw вывод; success stdout/stderr и own-temp cleanup сохраняются.
- AC-03: production, alarm20, исходные deadlines/assertions/порядок/flags
  и combined CI побайтно неизменны, кроме добавления тестовых phase calls.
- AC-04: независимые проверки success/failure/signal/missing/invalid/oversize
  и cleanup; один bounded local existing runner, make format/check,
  exact-head review и один CI. PASS не объявляется при невыполненном критерии.

Если локализация выявит дефект production или test scheduling, до исправления
нужны отдельная спецификация и causal RED→same GREEN. Этот diagnostic commit
сам по себе не закрывает исходный watchdog или живую приёмку MVP.

## Минимальный test-only API

Reporter `tests/native/voice_trial/browser_press_diagnostics.py TRACE STATUS`
не запускает процессы. Читает максимум8193bytes для bound8192 и128records;
ASCII `<label>:begin|end\n`. Labels: provider_mapping, provider_process,
provider_success, provider_failure, diagnostic_0…diagnostic_5,
diagnostic_timeout_stop, cancelled_selection и action_ok/action_stale/
action_lost/action_unchanged/action_no_ack/action_cancelled/action_expired/
action_after_send. Только эти фиксированные строки допустимы.

На failure stderr содержит fixed numeric status header и closed trace.
Missing/empty/invalid/oversize/unavailable дают фиксированные marker без rawdata.
Partial final record не печатается, preceding valid records допускаются плюс
marker partial. Nonfinal invalid record отменяет вывод всей trace. Reporter
exit0 означает только успешную печать диагностики; invalid CLI exit2.

Небольшой shell helper `browser_press_run.sh` предоставляет функцию
`browser_press_run TMP REPORTER COMMAND...`: captures в ownTMP stdout/stderr,
вызывает reporter только на nonzero, возвращает исходный status даже при
ошибке reporter. Main runner по-прежнему владеет EXITcleanup и точными
success assertions. Synthetic tests source helper и запускают только own
fakecommands. Это test runner utility, не новый production process executor.
