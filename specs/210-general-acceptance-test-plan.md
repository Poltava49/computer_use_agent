# План проверки offline общей приёмки

Issue #210. Tester mvp_fast_track; writer/developer review194_201,
architect voice194, reviewer root. Base20721c9294.
Spec SHA256:
`158168922505dc82d5606edde795a93883c7126264c4df1985eb98ddae1b6557`.
Новые тесты только после независимого precode; defect=false.

## AC-01

Вход: plan with null and full candidate/five fixture pins; repeat, mutate
returned nested template; all16scenarios in fixed order.

Ожидание: Exact scenario/fixture mapping, deterministic canonical16IDs, no
entropy/clock/native IO; all not_run templates; fresh mutable copies, input
unchanged.

Проверка: tests/unit/test_general_acceptance.py: plan matrix and ownership

## AC-02

Вход: All3pure APIs and real stdioCLI: exact nested keys/enums/types,
UUID/SHA,256/257attempts, duplicateIDs/JSONkeys,1MiB boundary, UTF8,
NaN/Infinity, malformedargs and IO failures.

Ожидание: Strict bounded schema, no coercion/bool-as-int, null retained;
closed AcceptanceInputError/exit2, CtrlC130; validate only declarations
schema/count; no files/network/subprocess/native reads by API.

Проверка: tests/unit/test_general_acceptance.py;
tests/integration/test_general_acceptance_cli.py

## AC-03

Вход: Complete positive oracle per16scenario plus one-field negatives/missing
values; pins mismatches, nativebinarynull, sameA/Binstance, consent gate
progression, retries/lateeffects across every result, repeated failures
thenpass.

Ожидание: Scenario-specific declaredpass only full operator_live facts;
knowncontradictions failure before blocked/not_run/unknown; missing required
facts unknown; allattempts counted; fixed summary fields/readiness/timing
not_proven, evidence declarations_only.

Проверка: tests/unit/test_general_acceptance.py:
verdict/precedence/allscenario table; CLI summarize crosscheck

## AC-04

Вход: Frozen accepted documents, independent tests before dev, isolated
unit/CLI integration, format/check, source review and exactCI.

Ожидание: No GUI/mic/model/action/secret or production/fixture/build changes;
real statuses and pins recorded; declarationtool not called liveMVP evidence.

Проверка: make format; make check;
tests/integration/test_general_acceptance_cli.py; exact-head review/CI

## Границы и таблица оракулов

Для каждого из16scenario создать независимую полную запись declared_pass.
Затем по одному изменить каждый обязательный факт и отдельно заменить null:
известная ошибка даёт failure, отсутствие факта unknown. C01..05 проверяют
все три согласия, task1/model>=1/observe>=2/dispatch1, verified/expected,
неизменного соседа и fresh satisfied. C06 все три варианта без task/model/
dispatch; C07 два правильных reason; C08 три точные цепочки consent и zero
model до provider/window отказа; C09 два разных этапа с cleanup; C10 stale.
Общие негативы: unknown retry, late dispatch, mismatched known pins,
unexpected target, changed neighbor, dispatch при denied/not_requested gate,
ненулевые task/model/dispatch при not_run. Проверить приоритет этих фактов
даже поверх blocked/not_run/unknown и evidence synthetic/none. result failed
всегда failure. Полные synthetic/none не превращаются в declared_pass.
Проверить неполные pins, native/scroll binary=null и browser binary=null,
разные A/B instance и неизвестные instance. Счётчики0/1/512/513/-1/bool/null.

Каждое поле каждого объекта: missing/extra/wrongtype; UUID uppercase,
version/variant, length; SHA uppercase/nonhex/length; enum неизвестный.
Проверить empty attempts,256accepted/257rejected и duplicateID. CLI получает
только stdin: JSONduplicatekeys/NaN/Infinity/invalidUTF8/oversize отвергаются.
Для interrupted/IOfault использовать fake stdin/stdout без реальных сигналов;
для обычных valid/invalid CLI — собственный stdio subprocess, без GUI/network.
API не меняет вход и возвращает несвязанные nested copies. Summary содержит
все16slots, counts всех попыток и исходный порядок; failure не скрыт новым
pass, not_run_scenarios следует исходным result, а не verdict. Проверить
пустой session и повторные попытки, mixed statuses и точные summary keys.
Наличие latencyhash не меняет timing_claim=not_proven. Validate не проверяет
правдивость оператора; все успешные выходы declarations_only/not_proven.

## Передача

Сохранить frozen test hashes до реализации; отсутствие нового API не считать
causal product RED. После dev повторить тесты, проверить неизменность native,
fixtures/builds и выполнить make format/check. Exact review/CI отражать
отдельно.
Ни запуска desktop/model, ни замеров задержки; live NOT_RUN, latency UNKNOWN.

## Ошибки вывода и interrupt

Fake stdout.write: частичный prefix, затем BrokenPipeError/OSError; flush
ошибка после полного write. Exit2, без retry/второгоJSON/traceback; partial
outputUNKNOWN, не successfulreport. Fake stdin ошибка до output даётclosed
invalidinput JSON еслиstdoutдоступен. KeyboardInterrupt доначалаwrite даёт
exit130/cancelled, еслиstdoutдоступен; interrupt внутриwrite/flush даёт130
безretry. Fake IO изолирует реальные stdout и сигналы. Протокол не обещает
атомарность stdout или откат уже отправленного prefix.

## Область пар A/B

Только C03 требует разных browserA/B instance hashes; только C04 требует
разных nativeA/B instance hashes. C01/C02/C05 и отрицательные пробы требуют
полноты своей fixture, без зависимости от несвязанных интерфейсов. Проверить
эти положительные записи с null у всех остальных fixtures. Равные известные
A/B hashes соответствующей пары не доказывают новые labels: declaredfailure;
неизвестный обязательный pair hash остаётсяunknown.
