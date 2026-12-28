# План независимого тестировщика #176

Тестировщик tester176. Critical. Вход: согласованная спецификация #176.
До разработки требуется independent precode review.

## RED и GREEN

После принятия spec/plan reviewer проверяет mechanical extraction production
publisher и actual capture wiring. Независимые frozen тесты требуют строгого
роста generation и succeeded actual controller после одного verified send.
На старой семантике фиксируются оба отказа: равные версии и unknown/staleContext,
send=1, planner=1. После fix те же ожидания должны пройти. Ошибка среды,
compile failure или timeout не RED. Сохранить SHA extraction и тестов.

Synthetic AX source не вычисляет generation: каждый DTO выдаёт production
publisher, который вызывает native capture. Старый FixtureSource неизменен.
Часы синтетические, только bounded Task.yield. Ни AX, ни Process.run/provider,
ни desktop, sleep/sample, BrowserPress, Keychain и запуск bundle не разрешены.

## Матрица AC

| AC | Вход | Результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | Production publisher two makes; actual controller after verified send | RED equal generations and unknown/staleContext; GREEN strict increase and succeeded/send1 | test_native_capture_generation_continuation |
| AC-02 | Valid/invalid DTO; now sequences; expiry/deadline/NaN/infinity; seeds0,max-1,max; revoke/cancel | Preserve two short-circuit clock reads; invalid DTO zero reads/advance; max included, next nil; no reset; revoke clears grant/frames/latest; late delivery rejected | test_publisher_bounds_and_failed_make |
| AC-03 | Actual owner/executor/controller with production publisher and synthetic AX state | succeeded/verified, planner2, send1, original permit; exact executor post-action DTO, no extra controller observe | test_controller_continuation |
| AC-04 | Two unseen Unicode names in both positions; drift/cancel/late callback/false complete/ACK without change | Four valid cases succeeded, neighbour unchanged; faults never gain authority or extra send | test_unseen_names_and_positions |
| AC-05 | Actual capture wiring/diff and unchanged boundary/permit/budget/unknown/no-retry suites | Single production publisher path; controller strict greater and executor cancellation generation unchanged; unknown sticky/no retry | source_wiring_review_and_unchanged_regressions |
| AC-06 | Frozen runner; focused159/160/161/162; format/check; normal/FAST compile-only; exact SHA review/CI | Local evidence tied to SHA; CI/live/latency OPEN until actual verification | focused_regressions_make_checks_builds |

## Совместные отказы Critical

Cancel при post-action verify плюс unknown: один эффект, нет retry/успеха.
Cancel до claim плюс late confirmation: send0. Overflow после send плюс
failed verify: unknown, один эффект, нет ложного DTO. Revoke на max не trap
и не восстанавливает grant/lease. False complete при свежем номере не успех.

## Команды и ограничения

Новый SystemUIObservationGenerationChecks.swift и
run-system-ui-generation-checks.sh используют actual publisher/executor/
controller/owner и добавляются в CI без удаления старых шагов. Сохранить
system-ui, composition, computer-loop, grant-drain, boundary, boundary-extended,
computer-cleanup, codex-computer-planning с fake transport. make format/check
и normal/FAST compile-only сборки обязательны; bundle не запускать.

Failed native AX read проверяется pure отказом/синтетикой и native guard/diff.
Reviewer подтверждает wiring; fake GREEN не доказывает настоящий desktop.
Init вне диапазона даёт nil без trap. #148 и цель1сек остаются OPEN.
