# Независимый план диагностики observe и verify

Issue #200. Tester mvp_fast_track. Writer root, architect mvp_blockers.
Принятая спецификация SHA256:
9d7bb183d7401c8d0ce24d2f10ae54345168db8a020f8628c8ddc4882ef6b19f.
Этот план заменяет непринятый offer-only план. Reviewer A — voice194.
До независимого precode разрешён только безопасный binding prototype;
regression tests и production implementation не начинать.

## Изоляция native boundary до RED

Компилировать настоящий SystemUIAXSource/ComputerUseOwner без text transforms.
Local NSWorkspace/NSRunningApplication и все AX symbols shadow imported SDK.
Автоматический аудит AX call names в настоящем source должен совпасть с
полным фиксированным allowlist local stubs: AXIsProcessTrusted,
AXUIElementCreateApplication, AXUIElementGetTypeID,
AXUIElementSetMessagingTimeout, AXUIElementCopyAttributeValue,
AXUIElementCopyAttributeNames, AXUIElementGetAttributeValueCount,
AXUIElementCopyAttributeValues, AXUIElementCopyActionNames,
AXUIElementIsAttributeSettable, AXUIElementSetAttributeValue,
AXUIElementPerformAction. Неизвестный symbol — STOP до запуска.
Никакие stubs не forward в SDK. SetAttributeValue/PerformAction завершают
тест при любом вызове. Их binding проверить typed function reference, не
исполнением. CF-backed fake handles имеют реальный тип CFString;
local GetTypeID соответствует этому типу. CFEqual и type checks остаются
настоящими CF операциями на корректных CF объектах.

Отдельный prototype typechecks весь actual source и runtime проверяет
local class resolution, calls всех разрешённых read stubs, CFEqual/type,
и existing offer failure на synthetic AX cannotComplete. Он не утверждает
будущее число diagnostic events и не является причинным RED.
Никаких TCC, desktop, реальных приложений, модели, голоса или микрофона.
Каждый compiler budget120s, runtime10s, timeout kills только owned session.

## AC-01 — два причинных runtime RED и terminal phases

После precode frozen native regression file принимает baseline source SHA.
TrialLog stub определяет будущие computerTaskFinished/systemUIReadFailed с
Any, поэтому baseline compilation не зависит от нового diagnostic type.
Projection читает только заранее перечисленные closed поля: не raw
String(describing:) объектов/ошибок и не UI metadata.

Первый RED: настоящий source на synthetic offer→authorize→observe получает
metadata/API failure, возвращает прежний nil. Ожидается ровно один immutable
read diagnostic operation=observe с первым соответствующим stage/reason и
реальным AX code, но baseline captured events пусты. Compile0/runtimeFAIL.
Второй RED: настоящий owner/controller с fake grant/port/planner/presenter
получает unsupported initial observation, сохраняя прежний UI/Result;
ожидается один terminal event, baseline отдаёт0. Отдельно valid model complete
и verify=nil создают unsupported с planCount>0, отличимый от planCount0.
Никакой missing-symbol compile failure не засчитывать как RED.

Сохранить source/test hashes, compile/runtime exits и baseline AX/clock
trace до изменения production. Те же файлы/ожидания дают GREEN после fix.
Terminal projection проверяет unsupported plans0→initial_observation,
plans1…11→completion_verification, unsupported с plans вне0…11→invalid_counter,
все прочие status→terminal. Отрицательные
и oversized counters не выводятся. Отдельные synthetic combinations:
plans -1/0/1/11/12, actions -1/0/10/11, observations -1/0/11/12,
elapsedMs -1/0/60000/60001. Некорректный счётчик не должен создавать
выдуманный causal stage или логировать raw значение; использовать точный
invalid_counter согласно принятому уточнению спецификации.

## AC-02 — first fatal, cardinality и reset

Изолированная матрица actual source:
context/trust/window/document; tree names/count/values и тип children;
negative/>512 counts, depth12/13, nodes512/513, duplicate;
role/actions API/type; checkbox binary value; text protected/settable/value;
scroll visiblechildren membership; state/name metadata; parents ambiguity;
publish/clock/deadline; verify lease/goal/fresh capture/role relationship/
postcondition. Missing logical metadata имеет stage/reason без выдуманного
AX code, настоящий API failure сохраняет числовой статус.

Нужны sequences observe failure→другой observe failure→success→failure,
verify nil→verify true→verify false→nil, observe→verify и vice versa.
Ровно1 событие на nil,0 на successful observation и на verify true И false.
False — вычисленное постусловие, не ошибка чтения. Nested capture не сбрасывает
trace. Optional noValue/attributeUnsupported с успешным fallback и отсутствие
необязательной metadata не создают false failure. Optional error, который
не приводит к nil, не должен перехватывать более позднюю fatal причину.

Offer/authorize/prepare/read/send и action verify не включают trace даже
после предыдущего failed observe. Не вызывать настоящий action: synthetic
inputs возвращаются до effects, а action stubs дополнительно fail closed.
Смена операции сбрасывает прошлые stage/AXcode/counts. Первая причина
сохраняется, если после неё наступил deadline или поздний fallback отказ.

## AC-03 — неизменность результатов и call traces

До fix записать точный ordered AX trace, clock read counters, optional
results/statuses и short circuit для causal и representative cases.
После fix сравнить без изменения fixtures/ожиданий. Проверять default
0.2s cap и меньший остаточный timeout, общий deadline, tree12/512,
контекст/URL freshness, grant lifetime, cancel/revoke/cleanup.
Само логирование происходит после вычисления original result; observer
TrialLog stub может намеренно изменить fake clock, но уже вычисленный
result и его причина остаются прежними. Новых AX/clock reads не допускается.
Не получать исходный failure из mutable lastReason после cancel/revoke.
Никаких повторов unknown effects и вмешательства в installed/current app.

## AC-04 — закрытые логи и tainted input

Новый diagnostic имеет только закрытые enum, реальный optional AX code,
nodes0…512/depth0…12/count0…512 или nil. Production terminal log — только
status/reason/effect, закрытый phase, bounded counters/elapsed либо отсутствие
invalid поля. Проверить exact formatter и отсутствие динамических API keys.

Synthetic canaries в app/window title, node title/description/value,
document URL, taskID/request/clarificationQuestion не попадают в diagnostic
или логовую строку. Не печатать test input и raw errors. Owner передаёт
existing result один раз до presenter status, без новых clock reads;
metadata из result не должна попасть в static logger через description.
Review diff подтверждает отсутствие UI/voice файлов, capture, новых моделей,
TCC/sign/Keychain/settings и обходов разрешений.

## AC-05 — runner, полные проверки и границы

После precode тестировщик владеет новыми независимыми checks/runner:
SystemUIReadAndTaskCausalChecks.swift (два режима read/task, один compiler),
SystemUIReadDiagnosticChecks.swift, ComputerTaskDiagnosticChecks.swift,
run-system-ui-read-diagnostic-checks.sh в tests/native/voice_trial.
Окончательные names уточняются без изменения сценариев; causal tests и
baseline traces остаются immutable после RED. Runner перечисляет suites
обязательно, без exists/conditional skip. CI wiring принадлежит developer.

Прежние grant diagnostics/wake/controller native checks, Python unit/
integration, make format/check, normal и FAST compile, exact-head source
review и CI quality/native success. Tester report содержит AC evidence,
source/test/plan pins и actual exits. Compile не заменяет OS/TCC/live.
Live NOT_PROVEN, latency UNKNOWN; принятие диагностики не закрывает MVP или
фактический AX дефект. Противоречие API/formatter/контракта возвращать writer
и reviewer до реализации, не подгонять ожидаемое поведение.
