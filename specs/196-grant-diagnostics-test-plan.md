# Независимый план диагностики допуска окна

Issue196, Critical, defect=true. Tester test190191.
Spec8481f30210989be1a7e503802ca4286b330345679ccb4b46294da2e1aa74e921
принят writerroot. Никаких AX/UI/model/key/voice.
Все clocks/schedulers/grants/presenter/diagnostic заменяются тестовыми портами.

## AC-01 — атомарный typed outcome и совместимость

Foundation pure checks: stage offer/authorize, reason→code exact1…7.
Старый source/port с optional nil/Boolfalse и lastReason=denied/stale/rawcanary
возвращает только expectedstage/unknown; lastReason не читается. Старые
success wrappers вызываются ровно1, typed override не уходит в рекурсию.
Typed source failure сохраняет текущий outcome при последующем изменении
lastReason/revoke и следующем успешном/неуспешном вызове. Wrongstage maps
expectedstage/unknown. Fake production executor работает через настоящий
serialworker, не через отдельную модель алгоритма.

## AC-02 — текущие причины и приоритет guards

Fake source + настоящий executor: denied/stale/unsupported/expired/busy/
unknown delivery. До worker expiry раньшеbusy; invalidclock/unsupportedsource
unknown. После await generationmismatch→cancelled раньше иныхoutcomes,
затемinvalidclock→unknown, expiry→expired, затем capturedtypedoutcome.
Сочетания дляCritical: cancel+expired+sourcefailure; revoke+failure;
invalidclock+busy; stale lastReason после текущегоopaque nil. Не допускается
дополнительный sourcecall/capture/retry. Native source ветки проверяет
независимый source reviewer: AXtrustedfalse→denied, доказаннаяidentitychange
→stale, явнаяструктура→unsupported, opacity→unknown. Fakechecks не выдаются
за проверку настоящего AX.

## AC-03 — owner order и причинный RED

Неизменный behavioralregression на существующем optionalgrantAPI: offernil,
consentcalls0/authorize0/planner0/action0; послеcleanup точный status
«Выбор окна: Не удалось проверить доступ к окну. Причина неизвестна.».
На исходном212dfd7 реальноисполняется и падает на genericcollapse, не на
missingnewtype compile. Тот же test послеfix GREEN. Typed owner fake matrix:
каждый stage/reason даёт точный prefix+fixedtext послеcancel/revoke, busy
сохраняется доcleanup, диагностический event/code ровно1. Offernil не
изображает показ согласия; decline пользователем остаётся прежнимgeneric,
не AXdenied. Authorizefailure после1consent не запускает controller/provider.

## AC-04 — wake, приватность и late callbacks

Missingrequest и wrongwake различаются exactfixedtext и existingevent/codeNone;
parser strictкириллица/oversized unchanged. Для обоих offer/AX/model/action0.
Один finalentrycheck, partialСаманта indicator не считается распознаванием
поручения. Fake diagnostic принимает только TrialLog.Event+Int? и никогда
request/title/URL/AXvalue/canary. Typedfailure послеStop не публикуется;
lateoffer/authorize/cleanup и stale scheduler не заменяют более новый status.
Проверить двойнойStop и cancellation+cleanupunknown, новуюоперацию после
подтверждённойcleanup; никаких stale lastReason mutable channels.

## AC-05 — evidence и реальные границы

Независимые Foundation pure+executor+owner checks с настоящими productionfiles,
fakeports/clocks. Свой boundedrunner: compile120/runtime10, ownchild cleanup;
никаких реальных приложений/AX/model/mic/Keychain. Сохранить исходный causalRED
с source/test/spec/plan SHA и тот же GREEN. Затем normal/FAST compile,
makeformat/check, source review, exact-head CI. Непроверенные OSграницы
оставить открытыми. LiveNOT_RUN/latencyUNKNOWN, диагнозне равен fixдопуска.

## Файлы и передача

Планируемые независимые tests/native/voice_trial/GrantDiagnosticsChecks.swift
и GrantDiagnosticsTypedChecks.swift с run-grant-diagnostics-checks.sh.
Первый файл использует старыеAPI для причинногоRED, второй typed API после
precode/реализации. Нельзя ослаблять ожидания радиGREEN или выдавать compile
missingtype за дефект воспроизведения. Spec/state.plan freeze и независимое
approval предшествуют productioncode. ПослеполногоPASS testerreport, затем
независимый finalreview иCI; никаких GUI-проверок отtester.
