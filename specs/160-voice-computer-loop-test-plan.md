# План проверки общего голосового цикла

Issue #160. Независимый тестировщик tester159. Принятая архитектура:
spec d0b0fb03ae030a7ee5f2d77688961ebaf6c8ff0ff7d83249c3527fb2ea36a1e4;
schema 562a38ed4ecaaded74915a24704ff6343567a53a852a029b0535a03de22af96f.

## Проверки критериев

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | Две последовательности press→text и text→scroll, новые имена/позиции; stateful source и fake planner, потом отдельный live допуск. | Один общий controller, свежие снимки; succeeded только после native predicate. Подмены не закрывают live. | StatefulWorkflowChecks; ManualVoiceWorkflowOpen |
| AC-02 | Strict wire mutation matrix: duplicate/extra/missing, refs/UUID/generation/type/capability; clarify; wake alias/пунктуация/пустой request. | Неверное не исправляется; zero execute; clarify без повторного plan. Только строгое начальное «Саманта». | PlanningWireChecks; CoordinatorEntryChecks |
| AC-03 | Concurrent start; 9/10/11 execute, 10/11/12 plan, 11/12 observe; deadlines/equality; NaN/Inf/regression; late callbacks. | Busy не замещает owner; 11-й propose даёт limit. Нет операций после срока и восстановления terminal задачи. | BudgetChecks; DeterministicDeadlineChecks |
| AC-04 | Смена context/target/generation; истёкший/неверный confirmation token; копия/повтор consume. | Prepare/revalidation не ищут по имени; нет send при stale. Один исходный permit и конкретное подтверждение. | ConfirmationBindingChecks; ContextDriftChecks |
| AC-05 | Cancel до claim, во время send и verify; repeated cancel/stop; cleanup задержан; следующая ошибка после verified шага. | До claim zero further sends; после возможного эффекта unknown sticky. Busy до cleanup; verified эффекты не теряются. | CancelAndCleanupChecks; EffectAccumulationChecks |
| AC-06 | Executor возвращает fresh observation; complete true/false/nil; ACK без proof; unknown; истёкший fresh snapshot. | Без двойного observe. Только true fresh native verify даёт succeeded; прочее различимо и без повтора. | CompleteVerificationChecks; ObservationReuseChecks |
| AC-07 | Нет window/provider grant; AX failure; попытка screenshot/coordinates/shell; canaries; bridge focus. | Zero read/transfer без grant. Нет fallback/capture/контента; voice path не активирует окно Саманты и не ветвится по названиям. | GrantAndPrivacyChecks; BridgeIntegrationChecks |
| AC-08 | Exact SHA, прежние тесты, новые unit/integration, format/check, обе сборки/native gate; future live. | Фактические команды/результаты; #148/key/live/latency отдельно открыты. | ExactSHABuildChecks; DependencyAndLiveOpen |

## Изолированные сценарии

Clock и deadline scheduler подменены. Тест не использует sleep и реальную
модель. Scripted planner передаёт Data общего wire; каждый запрос проверяет
исходный snapshot/context/generation. Stateful SystemUI fake меняет state
только после claim и возвращает один новый снимок с фактическим результатом.
Нельзя заставить весь fake execute просто вернуть verified без изменения.

Confirmation fake хранит показанные параметры и callback. В тесте вызван
неверный token, правильный token, повтор callback и ответ после истечения.
Глобальный журнал фиксированных этапов доказывает observe→plan→prepare→
confirmation→execute/verify; отсутствует второй observe после verified шага.
Для каждого допустимого workflow две пары имён и обе позиции целей.

Совместить cancel после возможного send с verify error, late planner после
stop/new start, deadline при confirmation с repeated callback и десятый
verified effect с одиннадцатым propose. Unknown lock сохраняется в исходном
executor, а не только в состоянии controller. Новый task сам lock не снимает.

## Wire и bridge

JSON mutation matrix проверяет корень и каждый union, bool/float вместо
integer, UUID регистр/variant/version, NaN, duplicate keys, несовместимый
postcondition, чужой ref и action без capability. Renderer и response parser
используют общие #159 DTO, без отдельной копии типов в тесте.

Bridge integration вызывает тот же finalText callback, которым будет
пользоваться общий режим. Счётчик подтверждает вызов controller после
TrialPlan.entry и отсутствие AutoPlanner/BrowserPrompt маршрутизации.
До window/disclosure grants model и AX не вызываются. Partial text меняет
только индикацию и не начинает controller. Реальный микрофон не включается.

## Ограничения

Сейчас нет live AX/desktop/model/Keychain/install. Stateful fake подтверждает
машину состояний, но не реальное качество модели, native key или задержку.
AC-01 live и скорость остаются открыты. Нет успешного report по всем AC
до фактических проверок и снятия #148/зависимостей. Дальнейший отчёт содержит
exact SHA, версию spec+plan и все ограничения без подмены пропуска успехом.

## Единый машинный бюджет предложения

SharedMachineBudgetChecks используют подменные clock/scheduler. На prepare,
локальную подготовку отправки, dispatch и native verify выделено суммарно
5 секунд. Prepare 4,9 секунды оставляет execute не более 0,1 секунды.
Prepare 5 и 5,1 секунды запрещает execute: равенство означает истечение.
Отдельно проверить остаток 0,1/0 и истечение ровно в момент claim/verify.
Время человека в awaitingConfirmation исключается только из machine budget;
общий wall deadline и planning lease продолжают действовать. После ответа
confirmation нельзя выдать новый пятисекундный бюджет. Время локальных
переходов до/после confirmation расходует исходный остаток.

Сценарий: prepare 4,9; confirmation 10; local dispatch preparation 0,1 —
send запрещён. Сценарий: prepare 4,9; confirmation 10; dispatch+verify
строго меньше 0,1 — возможен verified при соблюдении общего срока.
Ни один сценарий не использует sleep или изменение ожидаемых результатов.
