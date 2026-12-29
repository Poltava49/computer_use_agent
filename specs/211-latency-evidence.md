# Частичное измерение ASR final до первого предложения

Issue #211. Standard, defect=false. Writer/developer voice194, architect root,
tester mvp_fast_track, reviewer review194_201. Base20721c9294.
Этот контракт заменяет непринятый offline draft. Нужен полезный реальный
partial замер следующей пробы, а не новый framework или offline collector.

## Граница и API

Добавить Foundation-only native/voice_trial/VoiceLatency.swift с малым
@MainActor VoiceLatencyProbe, injected now:()->TimeInterval, default
ProcessInfo.processInfo.systemUptime. Это отдельные telemetry clocks,
не существующий clock ядра. Нет новых Task/await/timer/задержек/IO/model/GUI
в probe. Чтения часов только на telemetry endpoints; не передавать их
в guards, controller, ASR, owner, deadlines, scheduling или разрешения.

begin(attempt:Int)->UInt64 возвращает private generation token и сбрасывает
старые отметки без часов; attempt допустим1…2147483647. Token внутренний,
не логируется. invalidate() закрывает текущую generation без часов.
finalReceived(generation:UInt64) фиксирует единственный ASR final endpoint.
consentShown(generation:UInt64) и consentReplied(generation:UInt64) фиксируют
один полный window consent interval. firstProposal(generation:UInt64)
->VoiceLatencyEvidence? фиксирует первый proposal endpoint и закрывает emission.
Повторные/stale/inactive вызовы игнорируются, не читают clock и не эмитят.
Второй consent до первого proposal не заменяет первый: human/machine UNKNOWN.
Generation counter не оборачивается: при UInt64.max дальнейший begin остаётся
неактивным до нового объекта. Это внутренний lifetime limit, не productgate.

VoiceLatencyEvidence — immutable Equatable/Sendable value с закрытыми полями:
attempt:Int, asrFinalToProposalMs:Int?, windowConsentMs:Int?, machineMs:Int?.
Formatter TrialLog.voiceLatencyLine(_:) ->String и sink
TrialLog.voiceLatency(_:) используют только эту value, без clockreads.
Line строго:
event=voice_latency phase=first_proposal basis=presenter_return
end_of_speech=unknown asr_final_to_proposal_ms=VALUE window_consent_ms=VALUE
machine_ms=VALUE goal=not_proven (одна строка, пробелы между полями),
плюс attempt=N после event. VALUE decimalint0…60000 либо literalunknown.
Никаких UUID, текстов/окон/URL/путей/ошибок/счётчиков модели/аудио/секретов.
Некорректный externallyconstructed evidence: invalidattempt→unknown;
каждый out-of-boundnumber→unknown отдельно, не произвольный вывод.

## Семантика измерения

ASR final received не является физическим концом речи. Probe не выводит
end_of_speech из final/pause/таймера. Proposal marker — возврат existing show,
не доказанный physical render. Нельзя называть это speech-end→proposal,
чистой model latency, доказательством1s или готовности MVP.

now должен быть finite/nonnegative и не убывать между принятыми отметками.
Любой invalid/backwards/overflow clock делает все длительности текущей
попытки UNKNOWN, не0. Если wall=proposal-final больше60s, все три
длительности этой evidence UNKNOWN; не clamp до60000. Иная вычисленная
длительность вне0…60s также UNKNOWN, без отрицательных значений. Внутри
корректного wall полный consent и machine не превышают wall. Нулевой интервал допустим
лишь по двум реально полученным равным отметкам. Милисекунды — floor(seconds
*1000), преобразование в Int только после проверки finite/range.
Wall=proposal-final. Human=consentReply-consentShown при полном наблюдённом
интервале внутри wall. Machine=wall-human вычислять из исходных секунд,
потом floor в ms, не разность отдельно округлённых чисел. Неизвестный human
даёт machineUNKNOWN, wall может оставаться измеренным. Incomplete/missing/
повторный consent/reply-before-show не превращается в0. Не выдавать
пассивно измеренное окно UI за чистое время размышления человека.

## Минимальные hooks GeneralComputerApp

После existing begin guard создать generation и attempt correlation.
На existing finalText после speech.stop и до owner.final вызвать finalReceived.
Consent: сохранить generation, вызвать existing show с wrapper completion.
Wrapper отмечает reply до originalcompletion, передаёт исходный token ровно
один раз как раньше, ничего не решает и не откладывает. После show отметить
consentShown только если callback ещё не завершился и generation актуальна;
синхронный reply до возврата show означает UNKNOWN human.

В request сначала сохранить прежний guard/invalid completion(nil). После
existing show отметить firstProposal для той же generation и передать
полученную immutable value в TrialLog. При синхронном cancel/reentrant show
устаревший token не даёт measurement. Только первый valid request даёт line.
На accepted begin/stop/failed/cancel закрывать старую generation. Не добавлять
telemetry в owner/controllers/consent decisions/confirmation view. Новые probe
и hooks не читают/не меняют raw inputs. Прежние control clockreads, порядок
существующих эффектов и callbackprotocol сохраняются. Дополнительные telemetry
clockreads/formatting/logging имеют неизвестный overhead; это не нулевая цена.

## Проверки и результат

Fakeclock без реальных ожиданий: normal four endpoints, equal timestamps,
missing/stale/cancel/newattempt/reentrant/repeatedproposal/consent,
NaN/Infinity/negative/backwards/overflow/60s boundaries и formatter canaries.
Обязателен bounded native runner в CI, actual probe + actual TrialLogformatter,
изолированные clock/OS/model. Source wiring review GeneralApp обязателен;
compile не доказывает physical presentation или живой замер.
Прежние native guard/controller/wake tests и normal/FAST compile сохраняются.
Никакого GUI/микрофона/реального ASR/модели/TCC/Keychain в разработке/CI.
Артефакт проверки содержит exact source/binary pins; runtime line — не
самостоятельное доказательство provenance или фактического результата действия.

## AC

- AC-01: маленький injected Foundation probe и closed actual TrialLogformatter;
  strict bounded numbers/unknown/attempt, immutable evidence, без raw inputs.
- AC-02: wall ASRfinal→firstpresenterreturn, полный windowhuman отдельно,
  machine только с известным human; EOSUNKNOWN и goalnot_proven всегда;
  invalid/missing/stale/reentrant не даёт фиктивный0/1sPASS.
- AC-03: fakeclock и generation tests; GeneralApp hooks сохраняют guards,
  originalcallback/owner/controlclock/scheduling/deadlines/permissions;
  отмена не смешивает попытки, overheadUNKNOWN.
- AC-04: independent plan/precode до кода; native runner/normalFAST,
  makeformat/check, source review/exactCI. Live partial timing NOT_RUN,
  physicalEOS/1s goal NOT_PROVEN до отдельного согласованного замера.

Откат — revert только211. Новых Python offline API/CLI и зависимостей нет.
