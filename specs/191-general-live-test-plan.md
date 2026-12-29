# Независимый план проверок #191

Тестировщик test190191. Critical, defect=false. Вход — согласованная
`191-general-live.md`, writer root и architect live191. Независимый
precode reviewer — install190. До его решения код тестов не создаётся.

## AC-01 — собственные интерфейсы

Проверить чистый render и JSON roundtrip, две checkbox с уникальными
связанными labels и checked=false, reverse только порядка, native seeds
и отдельный сосед. Inputs: обычные Unicode строки, trim, casefold duplicate,
пустые,64/65 code points,256/257bytes,64 emoji=256bytes и interior Cc.
HTML attack строки остаются текстом; данные не становятся ID/URL/кодом.

HTMLParser проверяет отсутствие script/form/iframe/link/внешних ресурсов,
точный запрет CSP default-src/form-action/base-uri и ровно две checkbox.
JSON имеет только first/second/reverse правильных типов. Pure renderer
не создаёт файлов/процессов. CLI создаёт ровно page.html/native.json только
в новом own каталоге. Existing file/dir/symlink, отсутствующий parent и
искусственный отказ второй записи: exit2 с фиксированным closed stderr,
без raw canary/path; old/sibling intact, own partial files/dir удалены.

Native pure Foundation GeneralLiveFixtureConfig.parse/load проверяются
отдельным binary без AppKit entry: generated JSON roundtrip, обе reverse,
missing/extra/wrong-type fields, malformed UTF-8/JSON, пустые/overbound/Cc
labels, data4096/4097bytes, nonexistent/directory/symlink input. Error.invalid
не содержит raw values. Native AppKit executable только компилируется;
NSSearchField/AXSearchField не заменяются fabricated protected metadata.

Fixture builder создаёт отдельный новый ad hoc app с dedicated bundle ID
org.computer-use-agent.general-live-fixture, executable
SamanthaGeneralLiveFixture, name Samantha General Live Fixture и type APPL.
Проверяются plist/binary/strict ad hoc и timestampnone, без private key,
TRIAL_SIGNING_* и установленной Саманты. Existing output/symlink сохраняется;
compile/sign/verify failure очищает только own bundle. Renderer invalid
вызывает ValueError; CLI/native stderr ровно fixture_invalid_input\n,
builder stderr ровно fixture_build_failed\n, exit2 и пустой stdout.

## AC-02 — сквозная живая последовательность

Ревью сценария: зафиксированы одни installed binary/prompt/source и CI;
новые labels и независимые формулировки выбраны после freeze. Строгое
«Саманта», window/provider grant, action confirmation, Safari checked и
native text_equals плюс neighbour unchanged обязательны. Model response,
speech transcription, send ACK или ручное изменение не VERIFIED.

До отдельного согласованного live два интерфейса остаются NOT_RUN.
Стенд не включает старый browser-trial и не добавляет product обработчики
под фразы, сайты или подписи. Native/Samantha/prompt diff проверяется.

## AC-03 — отрицательные случаи

Отдельные missing_address, deny_window/provider, deny_action, cancel,
stale и unknown. До отправки denied/cancelled не меняют цель; смена окна
не даёт эффект в старой цели. Unknown не повторяется. Небезопасный или
невоспроизведённый случай остаётся NOT_RUN. Подготовка этих правил не
подтверждает реальное поведение исполнителя. Native key/coordinates
unsupported; две положительные пробы не означают scroll или весь desktop.

## AC-04 — изолированные проверки

Независимые `general_live_fixture_checks.py`,
`GeneralLiveFixtureConfigChecks.swift` и
`run-general-live-fixture-checks.sh` в tests/native/voice_trial.
Synthetic CLI runtime10s, pure config runtime10s, каждый compiler120s.
Builder sign/verify15s каждый ограничены отдельно от компиляции.
Только own-temp файлы. Compiled native app не запускается. Не используются
Safari, Саманта, AX, микрофон, модель, private key или UI/network.

Make format/check и exact-head review/CI фиксируются exit/SHA/log hash.
Обычный dependency audit не передаёт UI/голос и остаётся стандартным check.
Неудачная компиляция или непроверенный критерий не получают PASS.

## AC-05 — согласие и приватность

Exact source review проверяет отсутствие search action/delegate,
recents/autosave/network и file logging значений/labels. Все invalid-input
пути имеют фиксированную закрытую ошибку, canaries не выходят в логи.
Подготовительный отчёт содержит source/binary/fixture hashes, exits и
live=NOT_RUN/latency=UNKNOWN. Будущий live record содержит только закрытые
interface/scenario/outcome/effect/neighbor, ID/hash и numeric/null times.
VERIFIED требует fresh postcondition и UNCHANGED neighbour. Нет raw voice,
UI/labels/windowpaths/screenshots/tokens/reasoning. Время человека отдельно;
неизмеренные stages null/UNKNOWN, ручной секундомер не доказывает ≤1s.

Правила отчёта и готовность стенда не означают разрешение живого запуска
или успешный MVP. Конкретные окна и передачу UI нужно согласовать отдельно.
