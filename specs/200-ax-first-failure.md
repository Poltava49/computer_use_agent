# Диагностика отказа наблюдения и проверки

Issue #200. Critical, defect=true. Writer root, architect mvp_blockers.
Base #198: `24288e17364abdd7af65d227ae704d6ec35080eb`.
Этот контракт заменяет непринятый offer-only draft. Последний живой отказ
после согласия — task unsupported. Возможны initial observe=nil до модели
и complete verify=nil после модели; конкретная причина пока неизвестна.
Исправляем потерю диагностической причины, не объявляем живой дефект закрытым.

## Закрытый результат задачи

В ComputerUseOwner.completed до показа результата передать существующий
ComputerTaskResult в TrialLog.computerTaskFinished. Не читать новые часы,
не менять результат, отмену, очистку или grant. Сохранить только закрытые
status/reason/effect и bounded counters plans0…11/actions0…10/observations0…11,
elapsedMs0…60000. Вне диапазона число не выводить. Не taskID/request/question.
Для unsupported phase=initial_observation при plans0, completion_verification
при plans1…11; при unsupported и plans вне0…11 phase=invalid_counter.
Для других статусов phase=terminal. Это диагностика существующей
ветки, не новый статус или изменение семантики.

В существующем SystemUIGrantResult.swift добавить pure Sendable/Equatable
SystemUIReadDiagnostic: operation enum observe|verify, stage enum context,
attribute, tree_read, tree_limit, node_role, node_actions, checkbox, text,
scroll, node_state, parents, publish, lease, goal, role_relation, postcondition;
reason enum unavailable, ax_error, invalid_type, missing_value, limit,
duplicate, invalid_metadata, expired; optional AX code Int32 и bounded
nodes0…512/depth0…12/count0…512. Допустим optional enum attribute:
focused_window, role, title, description, enabled, visible, focused, expanded,
value, subrole, protected, url, document, children, visible_children, other.
Все enum закрытые. Никаких произвольных строк API, UI или ошибок.

## Атомарный первый отказ AX source

В SystemUIAXSource tracing действует только внутри public observe и public
verify(postcondition,from,deadline). На входе сбросить worker-local firstFailure,
на выходе выключить trace через defer. Вложенный capture/check не сбрасывает
trace. Существующие offer/authorize/prepare/read/send и action verify не
начинают trace и не дают новых событий. Не расширять протокол исполнителя.

Фиксировать первую причину только когда существующий guard/AX failure
действительно приводит к nil этого traced вызова. Optional noValue и
attributeUnsupported с успешным fallback не являются фатальными.
Детализировать все ветки capture/check: контекст/дерево/лимиты/тип/metadata,
node role/actions/state, checkbox/text/scroll, parents/publish,
lease/goal/role relation/postcondition. Числовой AX status сохранять только
когда он реально получен API, не выдумывать его для логического guard.

После вычисления прежнего optional Result/nil, до возврата из public метода,
на failure ровно один TrialLog.systemUIReadFailed(immutableDiagnostic).
На success ноль. Diagnostic не участвует в принятии решений. При отсутствии
более точного отказа использовать закрытый stage текущего guard с unavailable.
Не читать mutable lastReason после cancel/revoke. Следующий вызов не наследует
причину предыдущего; первый отказ сохраняется, даже если позже истёк deadline.

Разрешены только существующие AX вызовы и чтения часов: их порядок/число,
short circuit, result, statuses, candidate/grant, freshness, URL identity,
проверки целостности, лимиты depth12/nodes512, AX≤0.2s, deadlines, cancellation,
unknown-stop и запрет повтора прежние. Время логирования не должно влиять
на вычисление original result. Никакого ослабления guard ради успеха.

## Проверки и причинный RED

Тесты компилируют настоящий source/owner без изменения их текста. Test-only
shadow NSWorkspace/NSRunningApplication/AX functions и TrialLog stub допустимы.
Каждый используемый native AX symbol перехвачен, CF-backed fake handles не
передаются настоящему API; setter/action stubs аварийно останавливают тест.
Новые будущие методы TrialLog могут принимать Any, чтобы baseline компилировался
до появления diagnostic type. Projection читает только заранее известные
closed поля, не raw description UI. Нет рабочего стола, модели или микрофона.

До кода подтвердить безопасный binding prototype. После принятого precode
baseline offer/authorize/observe на synthetic metadata failure должен вернуть
прежний nil, но дать 0diagnostics вместо ожидаемого1: causal runtime RED.
Отдельный existing owner/controller unsupported результат должен дать 0terminal
событий вместо1. Missing-symbol/compile failure не являются причинным RED.
Тот же неизменный тест и ожидания GREEN после fix; исходные результаты прежние.

## AC

- AC-01: оба causal runtime RED на baseline compilePASS, тот же тест GREEN;
  terminal counters различают initial observe и completion verify без raw UI.
- AC-02: traced observe/verify сохраняют первый fatal guard/AX status, ровно
  одно failure событие; success/fallback ноль; следующий вызов сброшен,
  nested capture не стирает причину; остальные операции не дают событий.
- AC-03: прежние результаты и baseline call traces AX/clock/short circuit/
  cancellation/freshness/URL/grant/limits сохранены. Test boundary никогда
  не обращается к desktop; никакие неизвестные результаты не повторяются.
- AC-04: production logs только fixed event+enum+bounded counters. Synthetic
  tainted metadata/task/request/URL не попадают в diagnostic/log projection.
  Нет файлов записи UI/голоса, настроек TCC, подписи, Keychain или новых моделей.
- AC-05: независимый plan/precode/causal RED, mandatory native runner+CI,
  прежние grant/wake/controller checks, normal/FAST compile, makeformat/check,
  exact-head review и CI. Live NOT_PROVEN, latency UNKNOWN до отдельной пробы.

Root writer/developer, mvp_blockers architect, mvp_fast_track tester,
независимый reviewer назначается до precode. Откат — revert отдельного PR.
Текущая #198 app остаётся неизменной во время разработки и проверок.
