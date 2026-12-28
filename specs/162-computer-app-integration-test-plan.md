# План проверки запуска общего Computer Use

Issue #162. Независимый тестировщик tester159. Defect=true.
До независимого precode-review нет реализации и RED.

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | Флаги general/legacy/incompatible; actual main factory/callbacks; delayed grant и clock. | Retained general owner, без legacy/focus; единый deadline от final. | CompositionSelectionChecks; ContinuousDeadlineChecks |
| AC-02 | Strict wake, partial/duplicate final; offer pending/deny/late/token mismatch/window change. | До grant только metadata; provider/observation/action=0; invalid/stale не запускает controller. | WakeAndGrantChecks; PregrantPrivacyChecks |
| AC-03 | Две stateful UI, новые имена/позиции; actual coordinator/controller/validator/executor с fake boundaries. | Полный цикл, одна выбранная цель изменена после claim; сосед неизменен; fresh verify и complete predicate. | ActualCompositionEndToEndChecks |
| AC-04 | Stop phases/late/sleep/session loss/unknown; quarantined provider stop без callback; terminateLater. | Ровно один terminal unknown cleanupUnknown, busy/quarantine сохранён, idle запрещён; bounded terminate, RED/GREEN неизменны. | CleanupUnknownRegression; StopAndGenerationChecks; TerminationBoundChecks |
| AC-05 | Concrete proposals, статусы и nonactivating panels. | Action/цель/новое значение показаны; no key/main/activate; настоящий status. | PresenterAndPanelChecks |
| AC-06 | Bundle staging, fake helper; missing Python/helper/Codex/config. | Файлы включены; fake без модели; missing fail-closed без скачивания. | BundleCompositionChecks; MissingRuntimeChecks |
| AC-07 | Exact dependency SHA, format/check, warnings-as-errors, focused native/privacy. | Фактические результаты; без live AX/model/mic/install/Keychain; #148/live/latency открыты. | ExactSHAChecks; ScopeAndPrivacyAudit |

## Обязательный RED до исправления

После approval закрепить HEAD #162 и SHA теста. Настоящий controller и
ComputerPlanningPort; fake provider при Stop переходит в quarantine,
cleanupKnown=false, не вызывает onIdle и подавляет completion. Confirmation
и SystemUI boundary подменены. Никакой модели и реального ожидания таймера.

Детерминированный scheduler продвигается за cleanup deadline 2 секунды.
Ожидать один terminal unknown/reason cleanupUnknown, busy/quarantine true,
idle=0, новых send/start=0. Исходная связка должна дать assertion failure
на отсутствующий terminal, не compile error или timeout среды. Отдельно
проверить обычный planning cleanupUnknown и Stop во время planning.

Сохранить RED stdout/exit/commit. Тот же test и ожидания дают GREEN после
fix. Допустим settle с idle/cleanupUnknown; старый stop/onIdle при quarantine
по-прежнему молчит. При потере settle callback watchdog возвращает unknown,
не освобождая ресурс. Late completion/onIdle не меняют terminal и busy.
TerminateLater отвечает ровно один раз после собственного bounded срока,
что не подтверждает cleanup и не снимает quarantine.

## Реальная композиция с подменными границами

Вызывать тот же factory/owner/callback, который выбирает TrialApp.main.
Отдельно созданный coordinator не доказывает actual composition. Fake speech
даёт final; offer требует consent; fake Codex выдаёт strict current wire.
Настоящие validator/proposal/permit/executor проверяют решение. Mutable
source меняет button/text/visibleChildren только в send после claim.
Verify читает фактический state. Две пары имён и обе позиции целей;
журнал read/plan/confirm/claim/send/verify и неизменность соседа обязательны.

Чужие refs/новое имя не дают retargeting. Повтор final/confirmation и late
callback не дают второго эффекта. Grant и действия входят в одни 60 секунд;
machine5s суммарно, время человека исключено только из machine budget.

## Ограничения

Сейчас только план. RED не выполняется до approval. Полный report не
создаётся по fake tests; live AX/focus/speech/model/signing и одна секунда
не проверены. Отчёт содержит exact SHA, версию и все открытые проверки.
