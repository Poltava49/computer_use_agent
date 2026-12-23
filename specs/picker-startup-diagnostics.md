# Диагностика startup window picker — #46

Статус: контракт принят root и независимым reviewer в `66bc9c6` до кода.
Реализация проходит проверки и review в PR #63; приёмка AC фиксируется отдельно.
База: main `abce388`. Цель — объяснимый закрытый failure snapshot в двух
subprocess путях `tests/integration/test_window_picker_stdio.py`: SDK stdio
и direct asyncio. Это не исправление предполагаемой первопричины всех отказов.
В issue #46 сохраняются прежний RED и полный trace: подтверждены пять отказов
на APP; у двух manual prompt failures фаза не установлена. Нельзя назвать их
семью APP failures или объявить startup race доказанной причиной.

## Границы и сохраняемый контракт

Только test helper, его unit/regression fixtures и два названных test paths.
Нет GUI, native AX, модели, сети, новых dependencies или production изменений.
Не меняются public DTO, MCP tools, picker protocol и основные filesystem tools.
Stage FD для всех helpers, общий instrumentation framework и миграция других
PTY tests — отдельные будущие задачи.

Сохраняются: **5 секунд на каждый prompt**, максимум32768 prompt bytes,
запрет ESC, APP/WINDOW phase guards, CONFIRM challenge parsing и точный reply.
Deadline создаётся один раз при входе: `deadline = now + 5`. Проверяется до
ожидания, после readiness/read и непосредственно перед возвратом reply.
На `now >= deadline` поздний правильный prompt не восстанавливает успех.
Чтение дополнительных chunks или возобновление после await не сбрасывает срок.

Все прежние passing-case assertions остаются: initializing ещё не закончен до
reply, tools/snapshot restrictions, SECRET guards, direct Traceback guard,
stdout empty при отказе, ожидаемые exit0/1/143, refs/FD/TTY/owners cleanup,
cleanup_error outcome, closed receipt и неизменность dummy process.
Diagnostics не превращают неизвестное состояние в прошедшую cleanup проверку.

## Предлагаемый test-only интерфейс

Отдельный helper `tests/fixtures/picker_startup_diagnostics.py` предоставляет:

```text
StartupDiagnostics(transport: sdk | direct)
diagnostics.bind_sdk_stderr() -> pipe-backed TextIO
diagnostics.bind_direct_stderr(process.stderr) -> None
diagnostics.observe_child(owned_child) -> retained ExitObserver
await await_prompt(master_fd, phase, child_exit_observer, diagnostics,
                   initializing_task=None) -> private reply bytes
diagnostics.revoke_prompt() -> None                 # synchronous, idempotent
await diagnostics.close(sdk_unwind) -> CleanupSnapshot
diagnostics.failure -> frozen FailureSnapshot | None
diagnostics.cleanup -> frozen CleanupSnapshot | None
```

Phase — exact APP/WINDOW/CONFIRM; transport — exact sdk/direct. FD принадлежит
данному test scope, не поступает из MCP. Observer привязан к уже созданному
owned child: SDK handle из существующего handles seam либо asyncio Process.
Один retained wait task на child используется всеми phase calls. Его await
разрешён: это обычный test child, не pinned runner из #57. `returncode=None`
или незавершённый wait означают **exit_not_observed**, а не доказательство alive.
SDK initializing task наблюдается без чтения/публикации raw exception.

Все операции confined одному owner asyncio loop/thread. До registration FD
настраивается nonblocking; callbacks синхронные, не await и не запускают threads.
Владение задано явно:

- Master/slave остаются у test owner. Helper только временно читает master;
  phase фиксирует прежние file flags и восстанавливает их ровно один раз
  синхронно внутри revoke, до возврата владельцу права закрыть FD.
- SDK bind создаёт pipe и владеет read end и parent write TextIO. Drain готов
  до spawn. После observe_child parent write end закрывается ровно один раз;
  child stderr duplicate принадлежит SDK Process. Spawn failure закрывает оба
  helper ends. Не подменяется глобальный sys.stderr.
- Direct bind заимствует StreamReader как единственный consumer; transport/FD
  принадлежат asyncio Process. Helper не закрывает этот FD вручную.
- observe_child владеет одним wait task, не самим child. close не посылает
  сигналы; завершение child остаётся у прежнего SDK/direct owner.

## Закрытый failure snapshot

Strict frozen dataclass; exact поля, coercion/missing/extra запрещены.
`to_dict` каждый раз свежий. Generic ошибки не содержат входов или raw context.

| Поле | Тип и значения |
| --- | --- |
| schema_version | exact int1 |
| transport | sdk / direct |
| phase | APP / WINDOW / CONFIRM |
| code | deadline / child_exit / pty_eof / pty_io / prompt_limit / prompt_ansi / phase_guard / challenge_guard / stderr_limit / stderr_io / stderr_decode / stderr_forbidden / initialize_early / cancelled / observer_error |
| pty_bytes | exact int0…32769, min(observed,32769) |
| stderr_bytes | exact int0…32769, min(observed,32769) |
| stderr_eof | exact bool; true только после реального EOF |
| stderr_secret_seen | exact bool |
| stderr_traceback_seen | exact bool |
| exit_state | exit_not_observed / exit_observed / observer_error |
| exit_code | exact int−255…255 только для exit_observed, иначе null |
| initialize_state | not_applicable / pending / finished / cancelled |

32769 — capped overflow marker, не утверждение о точном полном объёме потока.
У direct initialize_state всегда not_applicable. У SDK task.finished не означает
successful initialize. Raw PTY/stderr bytes, challenge, PID, path, argv,
environment, exception text и произвольные keys отсутствуют в snapshot/repr.

При уже принятой cancellation фиксируется cancelled. Иначе после пробуждения
deadline проверяется до принятия reply; при его истечении code=deadline.
Если срок не истёк, наблюдённый child exit не допускает reply и даёт child_exit,
включая одновременную готовность prompt. Затем действуют I/O/bounds/protocol
guards. Это закрытая классификация наблюдений, не доказательство root cause.
Exit evidence фиксируется во всех случаях, даже когда основной code=deadline.

## Bounded concurrent stderr и async prompt

Вместо raw stderr файла SDK получает собственный pipe-backed TextIO errlog.
Drain регистрируется до spawn; после получения SDK child parent write end
закрывается, чтобы не скрывать EOF. SDK сохраняет владение своим Process.
Direct path сразу запускает drain своего process.stderr. Stdio stdout и MCP
transport не перехватываются и не используются как диагностический канал.

Drain работает одновременно с prompt readiness и child wait. Chunks максимум
4096 bytes; сырой stderr не накапливается и не записывается на диск. Счётчик
ограничен32769; после overflow продолжается drain/discard на время cleanup,
чтобы instrumentation не заблокировал child заполненным pipe. Для прежних
SECRET/Traceback assertions сканируется весь поток, включая chunk boundaries;
остаточный matcher buffer не превышает8 bytes. Не только первый32768 prefix.
Overflow/read failure дают закрытый failure, не silently truncated success.

SDK сохраняет strict decode прежнего TextIO.read, без нового UTF-8 requires.
Pipe-backed TextIO создаётся с default encoding и errors=strict, как прежний
файл; effective encoding берётся из его .encoding, не угадывается по locale.
Соответствующий incremental decoder проверяет весь поток и final decode на EOF.
SDK SECRET/Traceback matcher работает с decoded text, direct matcher — с bytes;
остаток каждого matcher не превышает8 элементов. Malformed/truncated данные
дают stderr_decode без replacement/ignore и без raw UnicodeDecodeError context.
Для текущего UTF-8 profile split multibyte должен проходить; default encoding
не становится пользовательским ограничением. Direct bytes не декодируются.
Retained decoder state ограничен32768 bytes, decoded chunks не накапливаются.
При невозможности продолжить bounded decode фиксируется stderr_limit и
incomplete validation; drain/discard продолжается, но успешный text guard
не объявляется. No false pass для необработанного suffix. Тестируется также
другая effective encoding через test-only TextIO seam, без изменения окружения.

Prompt helper асинхронный: POSIX loop readiness и nonblocking reads, без нового
to_thread reader. Одна phase владеет readiness registration. PTY chunk до4096,
private prompt buffer до32768; за пределами остаётся только счётчик overflow.
Raw buffers очищаются перед публикацией failure. Callback ошибки превращаются
в закрытый code без raw exception chain. Reply остаётся приватным тесту.

## Failure до cleanup, cleanup отдельно

Первый failure фиксируется **внутри** соответствующего SDK/direct scope до
раскрытия context managers, закрытия stdin, TERM/KILL или отмены initialize.
Snapshot после этого неизменяем. Поздний stderr/exit/cleanup не переписывает его.
Тест сохраняет исходную failure классификацию, даже если SDK cleanup тоже падает.
Никакого child stderr passthrough в assertion message, файл или traceback.
Это правило относится к уже наблюдённой startup failure. Если первый stderr
error/forbidden marker наблюдён только при последующем drain во время cleanup,
он является post-run validation outcome, а не выдуманным pre-cleanup snapshot.
Прежние SECRET/Traceback guards проверяют полный поток; passed требует EOF,
полной необходимой decode/scan validation и отсутствия запрещённых markers.

CleanupSnapshot содержит ровно schema_version:int1, code:completed/error/timeout,
prompt_reader_closed:bool, stderr_joined:bool, exit_observer_joined:bool,
owned_fds_closed:bool и sdk_unwind:not_applicable/completed/error/cancelled/timeout.
Direct имеет sdk_unwind=not_applicable. Это отдельные факты, не дополнение
старого snapshot. SDK exception/group не сериализуется: на границе unwind
сохраняется только его закрытый outcome. При failed unwind code не completed.
Дополнительное exact поле stderr_validation принимает
passed/incomplete/limit/io_error/decode_error/forbidden. Post-run stderr failure
делает cleanup code=error либо timeout; исходный failure остаётся неизменным.
Completed требует все четыре cleanup booleans=true, sdk_unwind только
not_applicable/completed и stderr_validation=passed. Это diagnostic resources,
не утверждение о production refs/owners из прежнего counter receipt.
Прежние cleanup/outcome assertions не заменяются этими booleans.

Primary failure и SDK unwind/cleanup сохраняются раздельно. После unwind тест
поднимает одну безопасную test-only ошибку с failure/cleanup snapshots и
постоянным message; raise происходит вне raw except context, без exception chain.
Если primary отсутствовал, cleanup failure не получает выдуманный startup code.

Стандартный traceback должен показывать закрытые snapshots. StartupDiagnosticError
сохраняет постоянные message/args и добавляет ровно одну exception note:
детерминированный JSON с exact keys failure и cleanup, значениями snapshot.to_dict
либо null. Принимаются только exact FailureSnapshot/CleanupSnapshot, не subclasses
и не произвольный to_dict. Размер ограничен фиксированными полями, enums и counts;
raw данные, challenge, PID, путь и произвольный exception text в note не попадают.
Unit проверяет именно traceback.format_exception: code/exit видимы, исходные
markers отсутствуют, args постоянны, note одна; неверный snapshot даёт generic error.

**No-more-FD-reader не зависит от async cleanup budget.** На success, failure
и cancellation каждой phase await_prompt в синхронном finally отзывает active
generation и вызывает remove_reader до любого await/return/raise. Отложенный
callback/continuation проверяет active generation непосредственно перед каждым
FD read и без неё не делает os.read; одного remove_reader недостаточно.
Restore original flags входит в тот же synchronous revoke до owner FD close.
Повторный revoke и stale phase finally/callback/continuation после него не
выполняют ни read, ни set_blocking/fcntl, ни другие операции над этим FD.
Флаг restore-attempted фиксируется до syscall: uncertain restore не retry,
а закрытый cleanup error. Нельзя отложить восстановление до async phase finally.
Single-loop confinement исключает параллельно выполняющийся callback во время
revoke. revoke_prompt повторяется первым действием outer finally: test owner
может закрыть master/slave только после него, даже если последующий close timeout.
Таким образом queued callback не прочтёт заново выданный номер FD. Если remove
даёт ошибку, irreversible generation guard всё равно запрещает новые чтения;
ошибка остаётся закрытым cleanup error, а не silent completed.

Diagnostic close использует один общий абсолютный срок2s внутри существующего
outer test budget; он не продлевает prompt5s или прежние child wait assertions.
SDK child закрывает SDK owner, direct child — существующий test owner.
Drain остаётся активным, пока owner завершает child. На diagnostic close его
read registration тоже синхронно отзывается с generation guard; потом tasks
cancel/join и закрываются собственные pipe ends. Direct StreamReader transport
закрывает только Process owner. Новых reader threads нет. При deadline join
cleanup не completed: retained task/owned record и закрытый timeout отражают
неопределённость, но не сохраняют разрешение читать master/helper read FD.
Асинхронный timeout не разрешает пропустить synchronous revoke или FD guard.

## AC и воспроизводимая проверка

| AC | Проверка |
| --- | --- |
| AC-01 | Strict schema, safe repr/errors, fresh dictionaries; marker inputs не раскрываются |
| AC-02 | Fake clock: fixed5s, equality expiry, post-read expiry, несколько chunks без reset; old phase/ANSI/challenge guards |
| AC-03 | stderr limit/overflow, full-stream chunk-split markers/EOF/error; SDK effective strict encoding, UTF-8 split-valid/malformed/truncated и иной encoding; direct malformed bytes сохраняют прежнюю семантику |
| AC-04 | SDK pipe writer closure и direct drain; process exit конкурирует с prompt, None не alive; success/exit same turn не reply |
| AC-05 | Gated subprocess regression ниже; ни sleep, ни продления deadline для green |
| AC-06 | Frozen failure до cleanup; primary + SDK unwind отдельно без raw chain; late stderr error/marker только post-run outcome, cleanup-only не выдумывает startup failure |
| AC-07 | Success/failure/cancel/forced-close-timeout: synchronous revoke+flags restore once до owner FD close; после reuse stale callback/phase finally не выполняют read/set_blocking/fcntl; uncertain restore не retry, join timeout честный |
| AC-08 | Оба старых subprocess пути и все прежние assertions сохранены; targeted/quality и exact-HEAD review отдельно |

Один fixed synthetic stand имеет два закрытых режима: early_exit и hold_no_prompt.
Private bounded control/status pipes gates подтверждают setup; это не новый
production stage FD. Early exit выпускается после arm observer. Hold режим не
пишет prompt и ждёт control gate; fake deadline driver продвигает часы ровно
к5s и будит helper. Real outer watchdog защищает сам тест от зависания.
Early exit даёт exit_observed/known code; hold failure — exit_not_observed/null.
Это не вывод alive из None. После snapshot owner освобождает gate и завершает
child; результат cleanup не меняет исходный failure. Реальный SDK/direct
regression и fake-clock tests не зависят от scheduler sleeps.

Порядок: spec commit → root+independent acceptance → координационная команда
главного агента на RED/implementation в уже разрешённом пользователем цикле.
Новое подтверждение пользователя для offline кода/тестов не требуется.
Команда root на реализацию выдана после принятия `66bc9c6`.
Документ не объявляет первоначальную причину startup failures устранённой.
