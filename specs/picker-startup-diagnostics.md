# Диагностика startup window picker — #46

Статус: **SPEC ONLY**, ожидает root и независимого review до кода.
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
await await_prompt(master_fd, phase, child_exit_observer, diagnostics,
                   initializing_task=None) -> private reply bytes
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

## Закрытый failure snapshot

Strict frozen dataclass; exact поля, coercion/missing/extra запрещены.
`to_dict` каждый раз свежий. Generic ошибки не содержат входов или raw context.

| Поле | Тип и значения |
| --- | --- |
| schema_version | exact int1 |
| transport | sdk / direct |
| phase | APP / WINDOW / CONFIRM |
| code | deadline / child_exit / pty_eof / pty_io / prompt_limit / prompt_ansi / phase_guard / challenge_guard / stderr_limit / stderr_io / stderr_forbidden / initialize_early / cancelled / observer_error |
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

CleanupSnapshot содержит ровно schema_version:int1, code:completed/error/timeout,
prompt_reader_closed:bool, stderr_joined:bool, exit_observer_joined:bool,
owned_fds_closed:bool. Это отдельные факты, не дополнение старого snapshot.
Прежние cleanup/outcome assertions не заменяются этими booleans.

Diagnostic close использует один общий абсолютный срок2s внутри существующего
outer test budget; он не продлевает prompt5s или прежние child wait assertions.
SDK child закрывает SDK owner, direct child — существующий test owner.
Drain остаётся активным, пока owner завершает child. Затем tasks отменяются/
ожидаются, readiness callbacks снимаются и только после их quiescence
закрываются принадлежащие helper descriptors. Новых reader threads нет.
Нельзя закрыть FD при активном reader и затем выдать его переиспользованный
номер другой операции. При deadline cleanup не объявляется completed: retained
owned record и закрытый timeout сохраняют неопределённость без ложного success.

## AC и воспроизводимая проверка

| AC | Проверка |
| --- | --- |
| AC-01 | Strict schema, safe repr/errors, fresh dictionaries; marker inputs не раскрываются |
| AC-02 | Fake clock: fixed5s, equality expiry, post-read expiry, несколько chunks без reset; old phase/ANSI/challenge guards |
| AC-03 | stderr limit/overflow, chunk-split SECRET/Traceback, EOF/error, zero raw files и bounded matcher |
| AC-04 | SDK pipe writer closure и direct drain; process exit конкурирует с prompt, None не alive; success/exit same turn не reply |
| AC-05 | Gated subprocess regression ниже; ни sleep, ни продления deadline для green |
| AC-06 | Frozen failure до cleanup; поздний exit/stderr/cleanup error остаются отдельным report |
| AC-07 | Cancellation/readiness/FD reuse gates: tasks joined и callbacks сняты до FD close; cleanup deadline честный |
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

Порядок: этот spec commit → root+independent acceptance → отдельное разрешение
RED/implementation. Этот документ не разрешает код или объявление #46 solved.
