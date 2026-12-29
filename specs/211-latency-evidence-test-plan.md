# План проверки частичной голосовой задержки

Issue #211. Tester mvp_fast_track. Spec SHA256:
`9be9c3e97cd4d09cdb3114bdcd49f084fd75aea1e4db841731a0fbd1597a08b1`.
Writer/developer voice194, architect root, reviewer review194_201.
Новые тесты после independent precode. Defect=false, missing API не causal
RED.

## AC-01

Вход: Actual Foundation VoiceLatencyProbe with injected fakeclock and actual
TrialLog pureformatter; valid and externallyconstructed invalid evidence,
attempt1/max/0/negative/max+1 and duration0/60000/outofbounds.

Ожидание: Immutable closed evidence; exact fixed keys/unknown perfield, no
raw/clock in formatter; telemetry only endpoints, no productclock/dependency
changes.

Проверка: tests/native/voice_trial/VoiceLatencyChecks.swift; actual TrialLog
formatter checks

## AC-02

Вход: Known four endpoints; equal endpoints,
absent/incomplete/duplicate/reversed consent, stalefinal, two proposals,
invalid finite/negative/backwards/overflow clocks;60s and independent
rounding.

Ожидание: Wall final→presenterreturn, fullhuman only, machine from
originalseconds beforefloor; missinghuman leavesmachineunknown; badclock
poisons all; no fabricatedzero/EOS/goal claim.

Проверка: tests/native/voice_trial/VoiceLatencyChecks.swift: fakeclock
semantic matrix

## AC-03

Вход: Begin/invalidate/newattempt/stale/reentrant lifecycle; callback
sync/async and stop during show; exactGeneralApp diff/controlclock/effect
trace source audit plus existing guard suites.

Ожидание: Inactive/stale/repeated events no clocks/emission, firstproposal
once; UInt64 neverwraps. Wrapper always forwards originalcompletion/token as
existingprotocol independent of telemetry acceptance;
originalguards/deadlines/effectorder preserved.

Проверка: fakeclock/generation checks; GeneralComputerApp exactsource wiring
review; existing wake/controller/confirmation checks

## AC-04

Вход: Acceptedplan/precode, mandatorybounded actualprobe/loggernative runner,
normal/FASTcompile, format/check, exactreview/CI and pins.

Ожидание: No actualGUI/mic/model/TCC/keychain; source/binaryproof
distinctfromlive; partialtimingNOT_RUN, physicalEOS/1sNOT_PROVEN,
telemetryoverheadUNKNOWN.

Проверка: tests/native/voice_trial/run-voice-latency-checks.sh; normal/FAST
builds; make format; make check; exactreviewCI

## Матрица и неизменные границы

Fakeclock считает каждое чтение. Begin/invalidate не читают clock; stale,
inactive и повторная emission тоже не читают его. Проверить invalidattempt,
сменуgeneration и latecallbacks. Повторный consent делает
human/machineunknown,
не заменяет первый интервал. Reply-before-show и отсутствующие endpoints не0.
Синхронный completion внутри show отмечается до shown и даёт unknownhuman.
Проверить cancelled/reentrant show: probe игнорирует старый token, но wrapper
передаёт originalcompletion исходный результат независимо от stale/invalid
telemetry. Не использовать generation как новый callbackgate.

Normal: final0,shown0.0002,reply0.0008,proposal1.0014. Wall1001ms,
human0ms по фактическому положительному интервалу; machine1000ms из исходной
разности секунд, а не1001ms из разности округлённых. Отдельно все равные
полученные endpoints дают0. Нет consent → wall известен, остальныеunknown.
Любой NaN/infinity/negative/backwards/overflow clock → всеunknown. Проверить
ровно60s, >60s, большиеfiniteзначения и no unsafe Int conversion. Числа
formatter вне0..60000→unknown по отдельности, invalidattempt→unknown.
Formatter всегда basispresenter_return/end_of_speechunknown/goalnot_proven;
сверить всю строку и точные ключи, без token/canary/raw metadata.

Недостижимую за bounded runtime границуUInt64.max проверить по source:
защита от wrapping, исчерпание оставляетinactive. Не добавлять APIизменения
или test-only setter к productрадиэтойветки безотдельногосогласования.

GeneralApp: сохранив existing guard/invalid completion(nil), probe.begin
после accepted guard; finalReceived после speech.stop до owner.final;
consent wrapper reply до originalcompletion, shown после return если pending;
firstProposal после existing show; stop/failed/cancel invalidate. Проверить
отсутствие newawait/Task/timer, изменения controlclockreads, permissions,
controller/owner и confirmation paths. Wrapper не подавляет оригинальный
callback при stale telemetry. Source review обязателен: compile сам по себе
не доказывает неизменный протокол или физическую отрисовку.

## Приёмка

Тесты immutable до implementation, actualprobe/actualTrialLogformatter
компилируются без вызова sinkOSLog в formattertests. Native runner обязателен
вCI, compile/runtime бюджеты ограничены. Swiftзапуски толькопослекоординации.
Повторить существующие guard/wake/controller suites, normal/FASTcompile,
makeformat/check; сохранить exactpins/exit. Непроверенное явно PENDING.
LivepartialtimingNOT_RUN; physicalEOS и1sNOT_PROVEN. Probe не удостоверяет
эффект действия, provenance, время мысли человека или чистую model latency.

## Уточнение предела wall

Ровно60s допустимо; wall>60s делает все три длительности UNKNOWN,
даже если отдельный human interval короче60s. Не clamp до60000 и не сохранять
частичный human после общей invalidwall. Это касается probe; formatter
externallyconstructed evidence проверяет каждое числовое поле независимо.
