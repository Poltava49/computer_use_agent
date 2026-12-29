# План проверки закрытой диагностики Whisper

Issue #209. Независимый tester mvp_fast_track. Production не изменять.
Спецификация SHA256:
`9a47b3669b3ed2523836a2ba5d43308514fb583dde9e401d638059d7b13a55f9`.
Base #207 `21c92946c68ea4e47b561c6f223408bfa39dd205`.
Диагностическая возможность, defect=false. Runtime RED продуктового дефекта
не заявляется. Новые тесты писать только после независимого precode.

## Проверки

| AC | Вход и проверка | Ожидаемый результат | Свидетельство |
| --- | --- | --- | --- |
| AC-01 | Исходный TrialWhisperChecks с parent маркерами, actual unchanged synthetic child и source comparison с base207. | Закрытые begin до ожиданий, complete после прежних проверок; cancel ready/stop/cleanup и restart accepted/complete по фактическому порядку. Маркеры не попадают в helper branch/stdout/argv. Все production bytes прежние. | Actual native runner log; source/oracle comparison; unit source boundary checks. |
| AC-02 | Pure filter: все CASE/STAGE, N=0/60000; отрицательные, 60001, huge integer, float, sign, leading zeros, лишние поля/пробелы, unknown enum, non-ASCII, CR, arbitrary canary, частичная строка, пустые bytes; >32 маркеров и граница65536 bytes. Fake subprocess timeout и обычный exit. | Только полные допустимые ASCII строки; последние32 в исходном порядке из bounded input. Некорректные данные не возвращаются. Timeout сохраняет marker из второго communicate, завершает только owned group и возвращает124 независимо от маркеров. | Изолированные Python unit/integration tests, без таймеров/spawn/сети. |
| AC-03 | Diff helper/argv/env/audio/assertions/order; четыре suite и budget120/10/reap5. Fake child success, nonzero, timeout с running/already exited child. | Прежний child code решающий; нет retry/skip/split/PASS по marker. Все прежние pipe/limit/cancel/cleanup/restart assertions сохранены. Никакой коррекции production или лимита. | Frozen baseline source pins; source review; fake boundary tests и actual native runner. |
| AC-04 | Принятые spec/plan/precode, Python checks, actual bounded native runner, make format/check, exact review/CI. | Все фактически выполненные checks отражены с SHA/exit. Причина UNKNOWN без воспроизведения. GUI/ASR/model NOT_RUN; product latency UNKNOWN; неподтверждённое CI отдельно PENDING. | Tester report с pins/logs, CI facts и перечнем открытых проверок. |

## Изолированные границы

Pure API `closed_markers(data: bytes) -> list[str]` получает только уже
захваченные bytes. Функция не читает файлы, часы, сеть или subprocess.
Проверить first65536-byte window, полную строку точно на границе и строку,
пересечённую границей: последняя отвергается. N остаётся целым в0..60000;
Канонический N: 0 либо1..5 цифр без leading zeros и не более60000;
huge digit strings отвергать до int conversion. Не требовать новых семантических
ограничений CASE/STAGE сверх спецификации.

Отдельный runner seam `run_step(argv, budget, phase) -> int` допускает замену
module subprocess.Popen/os.killpg в unit tests. Fake communicate сначала
выбрасывает TimeoutExpired, затем возвращает stdout/stderr с закрытым marker
и canary raw. Проверить budget10, owned process group SIGKILL только если
жив, второй communicate budget5, marker сохранён один раз из второго ответа,
raw отброшен, fixed timeout line последняя, code124. Пустой и malformed ответ
тоже124. Обычный exit0/nonzero не меняется. Compile budget120 неизменен.
Реальный reap failure не превращать в PASS; не ослаблять текущий fail-closed.

Новые unit tests закрепить до реализации. Это проверки новой диагностической
функции, не доказательство исходного runtime defect. Runtime failure baseline,
вызванный отсутствием новой API/import, не считать causal RED.

## Actual запуск и ограничения

После реализации запустить неизменные четыре native suites один раз,
последовательно с остальными Swift задачами. Сохранить exact head, source pins,
все closed stage markers, реальные exit и последний этап при timeout.
Таймаут не обходить увеличением бюджета, повтором, разделением suites или
изменением ожиданий. Повтор требует отдельного решения оркестратора.
Сравнить helper branch и все прежние assertions с base207. Marker timing —
диагностика теста, не голосовая задержка. Ни модель, ни микрофон, ни GUI
не запускаются. Подтверждённый новый product defect требует отдельной принятой
defect specification/plan и frozen runtime RED до исправления.
