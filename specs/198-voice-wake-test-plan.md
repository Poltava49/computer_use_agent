# Независимый план точного обращения и Whisper argv

Issue198. Tester test190191. Writeraccepted spec SHA256:
7483a26e1bd285c4022c392563d621f622b85b4ee3a5dd18340cd0c897ba67d9.
Разрешено только whitespace/comma/period/colon после точного кириллического
имени. Остальные отрицательные оракулы не ослаблять. Нет реального ASR,
модели, GUI, AX, микрофона или Keychain.

## AC-01 — единая граница и неизменный текст

Immutable causal Foundation test на старом TrialPlan: «Саманта. проверь
состояние» и «Саманта: проверь состояние» должны вернуть «проверь состояние».
До исправления runtimeFAIL после успешной compile, не missinghelper.
Тот же файл и ожидания GREEN послеfix. Полная parsermatrix четырёх separator,
uppercase/trim, отсутствие whitespace после punctuation, сохранение остатка
после ровно одного separator. Repeated/mixed punctuation: «Саманта.. проверь»
возвращает «. проверь», «Саманта:: проверь» возвращает «: проверь»; только
punctuation без alphanumerics→missingRequest. Это не удаление пунктуации.

Exact negative names: Саманда, Samantha, Самантаже, склеенноеСамантаоткрой,
имя внутри/после вводного текста, quote-prefix, иной boundary ;/!/?.
Bare exactname/colon/period/comma и пустойrequest не выполняются. Unicode
scalars256/257, прежний inputlimitbeforetrim, controls/emptyrequest прежние.
Python VoiceCycle _WAKE/_COMMAND принимает новые single ./: с неизменным
Safari-only grammar. General свободныйrequest не подменять narrowPythoncommand.

## AC-02 — все production gates и сроки

Swift WakeSession.partial использует ту же boundary, accepts вызывает final
TrialPlan. После validpartial финал без имени/с typo/Latin остаётся reject;
partial не создаёт execution/AX/provider. TrialPause barecolon получает5s,
name/commaperiod5s остаются, request1.5s/token invalidation и fast250ms
не меняются. Точные прежние boundarynegativecases сохраняются, кроме явно
перечисленного spec изменения periodpositive после exactname.
Python wake→capture→final проверяется настоящим VoiceCycle, в том числе
permissionfalse/timeout/cancel/stale-turn/final-once и no retained transcript.
Прежняя Safari grammar, aliases/retries/deadlines не расширяются.

## AC-03 — проверяемый production argv builder

TrialWhisper.arguments из настоящего existingfile возвращает exactarray.
Проверить counts -1/0/43→nil,44/45→positions256, нижнюю границу
44+224×640 и +1→256/257; верхнюю44+1467×640 и+1→1499/1500;
большиеcounts/Int.max→1500 безoverflow. Empty/NULmodelpathnil;
обычный/с пробелами path сохраняется, FS не читается. Единственный --prompt
со значением Саманта; ни -otxt, ни иного fileoutputflag. Exact language/threads/
stdin/stdout/decoding options совпадают со spec.
Source review: production process.arguments толькоизhelper, nil→finishnil/no
spawn, no duplicate positions/argv logic. Existingfakewhisperchild проверяет
настоящийproductionargv без загрузкиASR/model.

## AC-04 — выход, отмена и приватность

Whisper transcript без exactwake не превращается в validcommand, promptне
является доказательством wake. ExistingTrialWhisperChecks сохраняет brokenpipe,
childfailure,256/257,4096/4097,invalidUTF8,control/empty,cancel,deadline и
singlecompletion. Own-temp fake whispercli допустим, реальный ASR запрещён.
No capture/textfiles/settings/downloads. Никаких исторических утверждений
о найденных/удалённых -.txt. Новые tests используют synthetic strings, closed
PASS/FAIL и no uservoice/UI/transcript logging.

## AC-05 — приёмка и явное изменение старых оракулов

Independent paths: WakeBoundaryChecks.swift (causal immutable),
WakeGateConsistencyChecks.swift, WhisperArgumentsChecks.swift,
run-wake-boundary-checks.sh, tests/unit/test_voice_wake_boundaries.py.
Boundedcompile120/runtime10 на каждый nativebinary, fakechildren ownedonly.
Python unit/integration, existingnativevoicechecks, normal/FASTcompile,
makeformat/check, source review/exactCI. Недоступные проверки не выдавать PASS.
LiveNOT_RUN/latencyUNKNOWN до отдельного голоса; codefix не доказывает ASR.

Узкое согласованное mapping старых ожиданий:

| Файл | Разрешённое изменение | Что сохраняется |
| --- | --- | --- |
| WakeSessionChecks.swift | Exactname+period/colon request positive | Все остальные negatives и limits |
| GeneralEndpointChecks.swift | Exactname+period/colon request positive | Fast/pause/token/negativeguards |
| ComputerLoopChecks.swift | Periodrequest больше не rejected | Latin/alias reject и no partialexecution |
| voice_entry_checks.py | Generated periodrequest positive | Остальные entryreasons/negativechecks |
| TrialWhisperChecks.swift | Exactargv -otxt заменён --prompt Саманта | Все child/pipe/cancel/limit проверки |

Tester меняет только перечисленные oldoracles по этому mapping; разработчик
не подгоняет negatives. До implementation нужны writerfreeze, state.plan и
independentprecode; затем causalRED с pins, потом minimalfix и тот жеGREEN.
