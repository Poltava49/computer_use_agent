# Точное обращение и подсказка Whisper

Issue #198. Critical, defect=true. Writer root, architect install190.
Base `b35daf385284670776a4e6ca29a7fe5835c8abc3` (#196 dependency; CI отдельно).
Пользователь явно разрешил после точного кириллического «Саманта» пробел,
запятую, точку и двоеточие. До кода writer/plan/precode/causal RED.

## Wake contract

Сохранить нынешние trim и case-insensitive exact wake. Граница после имени:
прежний whitespace либо `,`/`.`/`:` или конец ввода. Latin Samantha, «Саманда»,
склеенное «Самантаоткрой», имя внутри текста и иные знаки границы reject.
Bare name/empty request не исполняются. После удаления ровно одного separator
сохранять нынешний trim и содержание поручения, не strip punctuation и не
переписывать текст. Не добавлять wake, aliases, fuzzy matching или partial
carry. Partial только индикатор/прослушивание, не execution/final.
Прежние256scalars/4096bytes, допуски, отмена, deadline/retries неизменны.

Точные существующие места:

- TrialPlan.entry: whitespace/`,`/`.`/`:` separator; wrongWake/missingRequest
  остаются прежними cases. Можно pure isWakeSeparator(Character)->Bool
  в TrialPlan для него и WakeSession, без нового общего framework.
- WakeSession.partial: та же граница; accepts через TrialPlan.
- TrialPause.arm: добавить «саманта:» в bare-name5s список. Прежние5s/1.5s/
  fast250ms/token guards не менять, новой зависимости TrialPause не создавать.
- Python voice_cycle._WAKE и _COMMAND: добавить только `.`/`:` границы;
  legacy fixed Safari grammar/command не расширять. voice_trial.classify
  сохраняет прежний final gate и normalization. Новых режимов/UI нет.

Apple Speech contextualStrings, другие grammar/provider/policies не менять.

## Один argv builder в existing TrialWhisper.swift

```swift
static func arguments(modelPath: String, audioByteCount: Int) -> [String]?
```

Pure: nil при пустом пути, NUL в нём или audioByteCount<44; FS не читать.
Positions математически min(1500,max(256,ceil((audioByteCount-44)/640)+32)).
Вычислять без Int overflow, Int.max допустим и даёт1500. Реальный encode/
audio guards прежние; нового payload limit не вводить.
Exact argv:

```text
-m MODELPATH -l ru --prompt Саманта -ac POSITIONS
-bs 1 -bo 1 -nf -np -nt -t 4 -f -
```

Production start назначает process.arguments только результатом helper;
nil→прежний finish(nil), без spawn. Второй argv/positions logic не держать.
Helper тестируется из того же файла, без audio/model/process запуска.
Только лексическое имя: без команд/сайтов/инструкции форсировать префикс.
Подсказка не доказывает wake: output проходит strict gate. Убрать -otxt.
CLI help подтвердила --prompt и описала -otxt как output text file;
реальный `-.txt` не найден. Не утверждать историческую запись речи/текста.
Сохранить stdout -np/-nt, langru, env[:], cwd, stdinWAV, threads4/decoding,
read4096/256, UTF8/control checks, busy/writer/reader cleanup/cancel/deadline/
retries. Новых файлов записи/скачиваний/настроек не создавать.

## AC

- AC-01: Swift/Python exact wake принимает согласованные четыре границы;
  bare name/empty request/Latin/typo/substring/other boundary не исполняются;
  partial не выполняется; текст поручения сохраняется после одного separator.
- AC-02: перечисленные gates согласованы; bare-name colon сохраняет5s;
  прежние сроки, limits, разрешения, grammar и cancellation неизменны.
- AC-03: pure helper выдаёт exact argv с prompt, без -otxt; positions на
  границах/Int.max корректны, invalid nil/no spawn. Production использует
  проверяемый builder без дублирующей логики.
- AC-04: output без exact wake остаётся reject; transcript/stdout limits,
  cancel/deadline/retries сохраняются; raw voice/transcript/UI/secrets не
  попадают в Git/log. Нет заявления о прошлой записи или удалении файла.
- AC-05: независимый behavioral RED period/colon на baseline и тот же GREEN;
  helper missing-symbol не подменяет RED. Python unit/integration, native
  pure/voice gates, normal/FAST compile, format/check/review/exact CI.
  Live NOT_RUN, latency UNKNOWN до отдельно разрешённого голоса.

## Передача и старые оракулы

Tester владеет новыми checks/runner. Developer — перечисленные production
файлы и build/CI inputs. Для старых явных period-negative expectations
WakeSessionChecks.swift, GeneralEndpointChecks.swift, ComputerLoopChecks.swift
и voice_entry_checks.py требуется узкое согласованное изменение: только
положительные period/colon после exact имени. TrialWhisperChecks.swift
старый exact-argv oracle обновить только заменой -otxt на --prompt Саманта;
все его pipe/cancel/limits проверки сохранить. Старые остальные negatives
не ослаблять; обязательны отдельные новые неизменные RED tests. Любое иное
противоречие передать writer/reviewer до изменения expectation.
После writer acceptance закрепить API/spec, затем independent plan/precode,
causal RED и минимальный fix. Никаких actual microphone/ASR/model/GUI запусков
при тестах. Откат — revert PR, без создания обработчиков фраз или сайтов.
