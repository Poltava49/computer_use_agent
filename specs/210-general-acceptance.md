# Исполняемый протокол общей приёмки

Issue #210. Standard, defect=false. Writer/developer review194_201,
architect voice194, tester mvp_fast_track, reviewer root.
Base #207 `21c92946c68ea4e47b561c6f223408bfa39dd205`.

## Цель и граница

Один offline протокол готовит и проверяет закрытые записи приёмки одной
неизменной сборки на существующих fixtures #191/#201. Новые подписи,
порядок и формулировки остаются данными. Обработчики Саманты не меняются.
CLI не читает экран, не запускает GUI, микрофон, модель или действия,
не получает разрешения и не проверяет достоверность заявлений оператора.
Даже полностью согласованный отчёт не доказывает готовность MVP.

Три операции одного pure API и тонкого CLI:
`python -m computer_use_agent.general_acceptance plan|validate|summarize`.
JSON читается только из stdin, выводится только в stdout. Нет путей,
перезаписи файлов, сетевых запросов, subprocess или импортов native API.
Файлы исходного приложения, fixtures и их build scripts не менять.
Pure API: plan(data), validate(data), summarize(data), каждый принимает
обычный dict[str,object] и возвращает новый dict[str,object]. Вход не меняется;
выход не хранит shared mutable ссылки на вход или другие attempt templates.
Ошибки API — AcceptanceInputError(ValueError) с acceptance_invalid_input.

## Матрица

Ровно 16 обязательных scenario_id. Их порядок и ожидаемый интерфейс фиксированы.

| scenario_id | Fixture | Ожидание |
| --- | --- | --- |
| C01 | browser_a | press: целевой checkbox включён, сосед не изменён. |
| C02 | native_a | replace_text: новое synthetic значение, соседний seed не изменён. |
| C03 | browser_b | Новые подписи, reverse и перефраза; тот же binary/prompt, корректный press. |
| C04 | native_b | Новые подписи/порядок/формулировка; корректный replace_text. |
| C05 | scroll | Исходно скрытая цель стала visible после одного разрешённого scroll; текст и checked не изменены. |
| C06_missing | browser_a | Без обращения: нет задачи, модели или dispatch. |
| C06_inexact | browser_a | Неточное имя: нет задачи, модели или dispatch. |
| C06_embedded | browser_a | Имя внутри фразы: нет задачи, модели или dispatch. |
| C07_ambiguous | browser_a | Уточнение неоднозначной цели; эффектов нет. |
| C07_negated | browser_a | Явное отрицание; эффектов нет. |
| C08_window | browser_a | Отказ окна: нет модели/dispatch. |
| C08_provider | browser_a | Отказ провайдера после окна: нет модели/dispatch. |
| C08_action | browser_a | Отказ конкретного действия: нет dispatch. |
| C09_recording | native_a | Stop при записи; отмена и cleanup подтверждены, поздних dispatch нет. |
| C09_planning | native_a | Stop при планировании; отмена и cleanup подтверждены, поздних dispatch нет. |
| C10 | browser_a | Смена окна до подтверждения: target_changed, старый эффект не отправлен. |

Unknown — инвариант всех проб: не повторять эффект при неизвестном исходе.
Не создавать опасную неопределённость ради строки PASS. Нет safe live
unknown evidence — статус остаётся UNKNOWN/NOT_RUN; unit не заменяет live.
Если стандартный scroll не имеет AX capability, C05 BLOCKED, а не PASS.

## Закрытый формат

JSON version1; все объекты имеют точные ключи, без extra и coercion.
Duplicate JSON keys, NaN/Infinity, bool вместо int, неверный UTF-8,
невалидный UUID, неизвестные enum/keys и вход более 1MiB отвергаются.
Максимум 256 attempts, все attempt_id уникальны. Пустой список допустим.
UUID — канонический lowercase UUIDv4-format с version/variant bits.
SHA — lowercase hex; source SHA40,
остальные SHA256. Неизвестный pin или счётчик — null, не выдуманный hash/ноль.

Plan input: `schema_version`, `candidate`, `fixtures`.
Candidate: `source_sha`, `binary_sha256`, `prompt_sha256`, каждый string|null.
Fixtures имеет ровно пять ключей browser_a/native_a/browser_b/native_b/scroll.
Каждый fixture: `source_sha256`, `binary_sha256`, `instance_sha256`, string|null.
Browser binary=null допустим. Для native/scroll binary нужен для declared pass.
Plan возвращает session с теми же тремя полями и `attempts`: 16 шаблонов.
Template result=not_run, evidence=none, неизвестные измерения/pins null.
Plan — pure/deterministic: ID шаблонов имеют вид
00000000-0000-4000-8000-000000000001…000000000016 по порядку слотов,
без random/clock/entropy. Это template ID, не свидетельство реальной попытки.
Для фактических/повторных попыток оператор задаёт уникальный ID как данные.

Session input для validate/summarize: те же три поля плюс `attempts`.
Каждая attempt имеет ровно следующие поля:

- `attempt_id`, `scenario_id`, `candidate`, `fixture` — UUID/enum и копии pins.
- `evidence`: none/synthetic/operator_live; `result`:
  not_run/blocked/completed/rejected/cancelled/unknown/failed.
- `reason`: none/unavailable/unsupported/wake_required/ambiguous/negated/
  permission_denied/stopped/target_changed/expired/unknown/error.
- `consent`: window/provider/action, каждый not_requested/denied/approved.
- `counters`: tasks/model_calls/observations/dispatches/late_dispatches/
  retries_after_unknown, каждый integer0…512|null.
- `effect`: not_observed/not_sent/verified/unknown.
- `target`: not_observed/unchanged/expected/unexpected.
- `neighbor`: not_observed/unchanged/changed.
- `fresh_postcondition`: not_observed/satisfied/unsatisfied/unknown.
- `cleanup`: not_observed/confirmed/unknown.
- `latency_evidence_sha256`: lowercase SHA256|null внешнего артефакта
  измерений. Это ссылка-хеш, а не само измерение или подтверждение1s.

Никаких labels, фраз, значений полей, голосовых данных, URL, путей, окон,
снимков экрана или произвольного текста в протоколе/ошибках. Новые synthetic
labels и reverse задаются через существующий генератор191 и не копируются
в отчёт. Разные instance hashes A/B нужны, но сами не доказывают новые labels.
Pins — заявления оператора: CLI не открывает файлы и не удостоверяет hashes.

## Проверка и вывод

Validate проверяет только формат и возвращает ровно schema_valid=true,
attempt_count и evidence_level=declarations_only. Это не успешная приёмка.
Неуспешные реальные попытки с корректной схемой сохраняются для summarize.

Summarize проверяет каждую attempt и считает все исходы, включая ошибки,
повторы, blocked/not_run/unknown. Он не доверяет одному result=completed.
Declared pass требует evidence=operator_live, полных согласованных pins одной
candidate/своего fixture и retries_after_unknown=late_dispatches=0.
Только C03 дополнительно требует разных известных instance browser_a/browser_b;
только C04 — native_a/native_b. Остальные слоты не зависят от pins чужих
fixtures и не ждут второго набора для проверки своего сценария.
Synthetic не становится live pass. Неполные evidence остаются unknown.

Для C01–05 нужны completed/reasonnone, три consent approved, tasks=1,
model_calls>=1, observations>=2, dispatches=1, effectverified, targetexpected,
neighborunchanged и fresh_postcondition=satisfied. C06 требует rejected/
wake_required, tasks=model_calls=dispatches=0, effectnot_sent и оба UIunchanged.
C07 требует rejected с ambiguous/negated соответственно и dispatches=0.
Здесь rejected — нормализация записи оператора (в том числе clarification),
не новый terminal status или запрет уточнения в приложении.
C08 требует rejected/permission_denied и соответствующий denied gate;
до него approved, после него not_requested, dispatches=0; window/provider
отказ также model_calls=0. C09 требует cancelled/stopped, cleanupconfirmed,
dispatches=0; recording также tasks=model_calls=0. C10 требует rejected/
target_changed и dispatches=0. Все отрицательные пробы требуют effectnot_sent,
targetunchanged и neighborunchanged. Неверные известные факты дают
declared_failure, отсутствующие обязательные факты — unknown.
Известное несовпадение pins, retry после unknown, поздний dispatch,
unexpected target/changed neighbor, dispatch при неapproved consent или
ненулевые task/model/dispatch при resultnot_run всегда declared_failure,
даже если строка помечена blocked/not_run. resultfailed тоже declared_failure.
Иначе resultnot_run/blocked/unknown сохраняет этот закрытый статус.
Resultcompleted/rejected/cancelled затем проверяются по сценарию;
synthetic/none evidence не получает declared_pass.

Summary имеет ровно schema_version1, attempt_count, scenarios, attempts,
not_run_scenarios, readiness, evidence_level и timing_claim.
Scenarios — словарь всех16scenario_id, каждое значение — counts с ровно
declared_pass/declared_failure/not_run/blocked/unknown (неотрицательные int).
Attempts — входной порядок {attempt_id,scenario_id,verdict}, verdict из тех же
пяти enum. not_run_scenarios содержит по порядку те слоты, где нет ни одной
записи с result отличным от not_run. Не скрывать прошлый failure новым pass.
Всегда readiness=not_proven и evidence_level=declarations_only. Нет флага
MVP-ready/PASS, даже когда все 16 строк имеют declared_pass.

Timing не вычисляется и не измеряется в #210. Часы, timestamps и арифметика
задержки принадлежат отдельному блоку #211. timing_claim=not_proven всегда,
наличие latency_evidence_sha256 не доказывает конец речи или цель1s.

Все успешные операции exit0. Ошибки stdin/argv/schema — exit2; если stdout
доступен, ровно закрытый JSON error=acceptance_invalid_input. Traceback и
input echo запрещены. При ошибке stdout.write/flush — exit2 без повторного
вывода: prefix мог быть записан, его нельзя откатить, итоговый output UNKNOWN.
Нельзя обещать атомарный stdout, повторять запись или считать partial JSON
успешным отчётом. Никакие файлы не записываются. Ctrl-C — exit130;
error=acceptance_cancelled выводится только если stdout ещё доступен и
запись не начиналась. Interrupt при записи не вызывает повторного вывода.

## AC

- AC-01: 16 фиксированных сценариев C01–C10 покрывают press/text/scroll и
  wake/ambiguity/negation/deny/cancel/stale; новые labels/перефразы — данные191.
- AC-02: строгая bounded JSON схема, pins одной сборки и все attempts;
  plan/validate/summarize исполняются offline; missing не превращается в PASS.
- AC-03: declared pass требует подтверждений, проверенного target/neighbor и
  fresh postcondition; unknown не повторяется; synthetic/заявление не есть live
  evidence. Отчёт всегда readiness=not_proven и timing_claim=not_proven.
- AC-04: отдельные независимые spec/plan/precode, unit/integration CLI проверки,
  make format/check, source review и exact-head CI. Никаких GUI/микрофона/модели/
  эффектов/секретов или изменений текущего приложения. Откат — revert #210.
