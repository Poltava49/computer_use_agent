# План проверки ограниченной диагностики watchdog

Issue #187. Critical, defect=false diagnostic. Независимый tester
release181-tester. База5545bf4; реализация и тесты до независимого
precode approval запрещены.

| AC | Входы и границы | Ожидаемый результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | Закрытые begin/end phase IDs для provider mapping/process, шести diagnostic категорий, timeout-stop, cancelled selection и восьми action modes; завершённая и незавершённая последняя группа. | Только известные метки. Последние begin/end различимы, посторонние строки/поля не выводятся. Записи/байты ограничены в own temp. | Synthetic trace tests и source review recorder/phase calls |
| AC-02 | Synthetic success, exit7, фактическое завершение signal14/status142; canary в stdout/stderr; own temp и соседний sentinel. | Success сохраняет точные stdout и пустой stderr. Failure возвращает исходные7/142, печатает только bounded closed diagnostic. Canary/path/PID/ref не раскрываются. Own temp удалён, соседний sentinel сохранён. | tests/native/voice_trial/browser_watchdog_checks.py и isolated helper harness |
| AC-03 | Diff относительно5545bf4; исходные Swift assertions, alarm20, deadlines, порядок групп и shell compile flags/combined CI. | Production и combined CI побайтно неизменны. Удаление phase calls восстанавливает исходную логику/порядок/assertions. alarm20 остаётся. | Exact source diff и content pins, без исполнения desktop/model/key |
| AC-04 | Missing trace; invalid encoding/unknown ID/лишние поля/неверная grammar; oversized bytes и чрезмерное число записей; частичный trace при failure; success с повреждённым trace; failure reporter error и cleanup. | Только фиксированные статусы missing/invalid/oversize; размер вывода bounded. При отказе нет PASS, status7/142 сохраняется даже при негодной trace/reporting. Success не получает лишний вывод от diagnostic. Один bounded existing runner, make format/check, exact review и один CI учитываются отдельно по факту. | Synthetic injection checks, один существующий browser-press runner, логи full checks и CI |

## Метод

Независимые Python stdlib checks создают собственный TemporaryDirectory
с пробелами и canary, внутри него запускают только собственные короткие
synthetic shell команды через минимальный интерфейс failure reporter.
Они не запускают installed applications, models, real desktop или key tools.
Команды success и exit7 пишут canary в перенаправленные raw stdout/stderr;
signal case посылает ALRM только собственному процессу и проверяет142
на shell boundary. Все synthetic subprocess имеют внешний bounded timeout.

Trace cases включают валидную завершённую пару, последний begin без end,
missing file, пустую/неверно кодированную trace, неизвестный ID и лишние
поля, ровно допустимую границу и один байт/одну запись сверх лимита.
Лимиты и grammar зафиксированы ниже по API спецификации и проверяются
на границе. Trace никогда не используется как shell code. Canary не должен
появиться в diagnostic; проверяется также bounded размер ответа.

Для critical failure сочетаются: child exit7 или142 + повреждённая trace,
child failure + reporter read failure, затем cleanup с соседним sentinel.
Исходный failure status имеет приоритет над диагностикой. Не вводить
автоматические повторы или новую систему управления процессами.

После реализации source review сравнивает production/CI pins, исходные
assertions, alarm20, deadlines, порядок и compile flags. Новый phase recorder
не изменяет ожидаемые результаты существующих проверок. Один local existing
runner может остаться FAIL и предоставить локализацию; такой результат
не объявляется PASS и не повторяется до зелёного.

Полный formal report заполняется только после фактического выполнения
всех AC. Неполные local/CI результаты сохраняются как pending/fail.
Этот diagnostic task не доказывает устранение watchdog или готовность MVP.

## Зафиксированный интерфейс

Основание — раздел «Минимальный test-only API» спецификации #187.
Reporter: `python3 browser_press_diagnostics.py TRACE STATUS`, только чтение
и форматирование. Он не запускает процессы. STATUS0 даёт пустые stdout/stderr;
STATUS1…255 даёт stderr `BrowserPressChecks failure status=N`, затем только
закрытые records/markers. Reporter возвращает0 при успешно выданной
диагностике, а не при успешном child. Неверный CLI возвращает2 без rawdata.

Read bound —8193 bytes, допустимо не более8192 bytes и128 records.
Grammar — ASCII `<label>:begin|end\n`. Closed labels:
provider_mapping, provider_process, provider_success, provider_failure,
diagnostic_0, diagnostic_1, diagnostic_2, diagnostic_3, diagnostic_4,
diagnostic_5, diagnostic_timeout_stop, cancelled_selection,
action_ok, action_stale, action_lost, action_unchanged, action_no_ack,
action_cancelled, action_expired, action_after_send.

Valid records выводятся как `phase=<label>:begin|end`. Missing/empty/invalid/
oversize/unavailable trace даёт только соответствующий `trace=...` marker
после fixed status header. Partial final record не выводится; preceding
valid records допускаются плюс `trace=partial`. Любой invalid nonfinal
record отменяет вывод всей trace. Эти ожидания проверяются точными строками,
а не только поиском подстроки. Включены8192/8193 bytes и128/129 records.

Shell API: source `browser_press_run.sh`, затем
`browser_press_run TMP REPORTER COMMAND...`. Helper captures raw stdout/stderr
в собственный TMP и вызывает reporter только на nonzero child. Он всегда
возвращает child status, включая7/142, даже если reporter вернул2 или
завершился ошибкой. В последнем случае только fixed `reporter=failed`, без
raw stderr reporter. Main harness владеет EXIT trap и проверкой точного
success stdout/пустого stderr. Success case пишет допустимый точный stdout
и пустой stderr; отдельный failure case помещает raw canaries в оба потока.
Отдельно проверяется, что success вообще не вызывает reporter.

Swift recorder получает только `checks PAGE --phase-trace TRACE` (ровно
четыре элемента CommandLine.arguments, включая argv0). Без точного
flag/count не делает file I/O.
Synthetic проверки recorder не создают models, BrowserAction или процессы;
проверяются closed enum/размер/число records и no-I/O invalid argv.
