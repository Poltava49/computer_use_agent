# Закрытая диагностика таймаута Whisper

Issue #209. Standard, defect=false: диагностическая возможность, не заявление
об исправлении неустановленного дефекта. Writer/developer root,
architect voice194, tester mvp_fast_track, reviewer review194_201.
Base #207 `21c92946c68ea4e47b561c6f223408bfa39dd205`.

## Подтверждённые данные и границы

CI52520894015 attempt1: первые три wake suites PASS, затем runtime TIMEOUT
в TrialWhisperChecks. Общий runtime budget10s охватывает несколько helper
запусков. Каждый внутренний waitUntil тоже имеет10s. Возможная накопленная
задержка не доказана. Неизменный локальный набор PASS не доказывает случайность
удалённого сбоя. Attempt2 не получил hosted macOS runner; это не productdefect.

Изменить только диагностику теста и обработку уже захваченного вывода runner.
Production TrialWhisper, аудио960044bytes, helper argv/stdout/env, strict wake,
все проверки результата, pipe/cancel/cleanup/restart и порядок неизменны.
Compile120s/runtime10s/reap5s остаются прежними. Никаких retry внутри runner,
пропусков, новых допусков или деления теста ради обхода общего лимита.

## Контракт маркеров

Только родительская ветвь TrialWhisperChecks пишет немедленно сбрасываемые
маркеры до и после ожиданий. Дочерняя whisper-cli ветвь не пишет маркеров
в свой stdout/stderr и сохраняет существующий протокол. Фиксированный ASCII:
`whisper_check case=CASE stage=STAGE elapsed_ms=N` плюс newline.

CASE: exit, valid, limit256, limit257, overflow, invalid, control, empty,
cancel, restart, suite. STAGE: begin, complete, helper_ready, stop_requested,
cleanup_complete, accepted. Использовать фиксированные пары по смыслу теста;
complete выводить только после прежних assert/precondition.

N — canonical unsigned decimal:0 либо1..5 цифр без начального нуля.
Это целые миллисекунды из одних monotonic часов относительно начала теста,
не время речи и не performance метрика продукта. Допустимо0..60000;
некорректные часы не выдумывать: маркер не формируется. Счётчик не влияет
на product clocks/deadlines и не передаётся дочернему процессу.
Не выводить фразу, audio/modelpath, PID, UI, argv или произвольные строки.
Маркеры могут влиять на scheduling; первоначальный uninstrumented CI log
сохраняется, отсутствие повторного сбоя не означает установленную причину.

## Контракт runner и чистого фильтра

В test-only tests/native/voice_trial/wake_boundary_runner.py:
closed_markers(data: bytes) -> list[str] — чистый фильтр уже захваченных bytes.
Читает первые65536bytes, возвращает не более32 последних полных маркеров
из этого окна в исходном порядке. Оборванная на границе строка отбрасывается.
Принимает только точный ASCII формат, перечисленные
CASE/STAGE и целоеN указанного диапазона. Malformed/unknown/truncated lines
игнорируются; произвольные данные не возвращаются. Фильтр не выполняет
сеть, файлы и spawn. Отдельная boundary функция того же test-only модуля:
run_step(argv: list[str], budget: int, phase: str) -> int. Она сохраняет
прежний subprocess.Popen(start_new_session=True, stdout/stderr=PIPE) и
возвращает исходный child exit либо124 при timeout. Четыре suite и команды
по-прежнему задаёт shell orchestration; compile120/runtime10 остаются.
Тесты подменяют Popen/killpg и не ждут реальных таймеров. Это внутренний
runner, не новый CLI исполнения произвольного пользовательского ввода.

При runtime timeout runner убивает только свой process group, reap<=5s,
берёт результат второго communicate и печатает только закрытые маркеры,
затем прежний `phase=runtime status=TIMEOUT` и exit124. Пустая/некорректная
диагностика не превращает timeout в PASS. На обычном завершении прежний
exitcode/assertion остаётся решающим. Прежние suite PASS выводятся после
успешной compile/runtime, не по наличию маркеров. Все четыре suites остаются.
Проверка timeout с fake subprocess не ждёт реальных таймеров.

## Критерии приёмки

- AC-01: на неизменных fakechild сценариях видны закрытые parent stage
  маркеры до ожиданий и после прежних проверок. Helper stdout/argv неизменны;
  synthetic phrase не попадает в новые маркеры. Production файлы неизменны.
- AC-02: фильтр принимает только closed bounded строки; overflow, malformed,
  arbitrary input, truncated/non-ASCII и неизвестные значения не утекут.
  Timeout сохраняет доступный этап и исходный exit124, без marker→PASS.
- AC-03: прежние audio/pipe/limit/cancel/cleanup/restart assertions, порядок,
  четыре suites и бюджеты120/10/5 сохранены. Нового productfix нет без
  отдельного принятого defectspec/plan и causalRED на реальном дефекте.
- AC-04: независимые spec/plan/precode, unit/integration фильтра/timeout,
  actual native runner, make format/check, source review/exactCI. Cause
  UNKNOWN пока нет доказательства. Voice/MVP/latency не объявлять готовыми.

Выход: diagnostic source, закрытые логи, исходные pins, сравнение оракулов,
отчёт проверок и актуальный статус CI. Откат — revert #209; приложение207
и его разрешения не меняются. Никаких GUI/микрофона/реального ASR/модели.
