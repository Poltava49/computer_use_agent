# Own-console probe ABI — #57

Дополнение к [probe contract](owned-fixture-probes.md) `0ea05c4`.
Статус: SPEC ONLY, ожидает root и independent acceptance до исходников.
Этот документ фиксирует границу C runner / Python harness. Он не разрешает
compile, signing или runtime и не закрывает B gates [ADR](owned-fixture-launch.md).

## Файлы и роли

| Путь в репозитории | Роль |
| --- | --- |
| `tests/native/owned_fixture_probe.c` | C console runner R, Mach/Security/child observations |
| `tests/native/owned_fixture_child.c` | fixed console A/B, один stage0 → stage1 exec |
| `tests/native/owned_fixture_wire.h` | private frame/constants, не production ABI |
| `tests/native/owned_fixture_sigchld.c` | public sigaction reset/readback shim, без child |

Harness собирает runner в `R`; fixture source дважды в `A` и `B` с exact
compiler definition `CUA_FIXTURE_VARIANT=1` или `=2`. Другие значения запрещены
compile-time. Вариант меняет reachable fixed fixture code. A/B получают одинаковые
fixed signing identifier и version metadata; различие кода проверяет штатная
Security matrix. Нельзя полагаться только на compiler definition как identity.
`A-copy` копируется после signing A и не подписывается заново.

В одном private artifact root находятся fixed `R`, `A`, `B`, `A-copy`,
`sigchld_guard.dylib` и harness build/validation artifacts из
закрытого allowlist. Source находится
в репозитории; runtime не компилирует и не изменяет artifacts. Root absolute,
UTF8, максимум1024 bytes без NUL. Harness создаёт private directory; native
проверяет directory и regular executable artifacts без symlink. Source/path
checks не объявляются атомарными и не доказывают physical-file origin.

Python ownership paths: `tests/manual/owned_fixture_probe.py`,
`tests/unit/test_owned_fixture_probe.py`,
`tests/fixtures/owned_fixture_probe_stand.py` и
`tests/integration/test_owned_fixture_probe_installed.py`.
Это development-only harness, не production src/MCP adapter.

## Exact argv и environment

Ни один executable не принимает command string или произвольный child path.
Все аргументы до API/spawn проверяются exact length/closed enum. `argv[0]` не
является evidence кода; actual executable проверяется Security API отдельно.

```text
R:       [absolute_R, "runtime_observations", absolute_root]
stage0:  [absolute_A, "stage0", "other" | "same", absolute_root]
stage1:  [absolute_B | absolute_A_copy, "stage1", case, absolute_root]
```

R не имеет SELF-only/debug/fault/launch modes. Только полный fixed batch.
Compile-only и build/sign — Python harness stages; не аргументы native runner.
Fixture допускает stage0 только в A, stage1 other только в B, stage1 same только
в A/A-copy. Fixture roles проверяют fixed compile variant и exact case. Stage0
выбирает следующий executable только как root + fixed `B` либо `A-copy`.
Stage1 не вызывает exec. Никаких execvp, PATH lookup, shell, fork или grandchildren.

Harness задаёт R, а R задаёт child exact environment:

```text
PATH=/usr/bin:/bin
LANG=C
LC_ALL=C
TZ=UTC
```

Никаких унаследованных HOME, TMPDIR, DYLD, model credentials или switches.
R получает stdin `/dev/null`, stdout/stderr bounded harness pipes. Child получает
stdin/stdout/stderr `/dev/null`; status идёт только по своему fixed descriptor.
Чужие descriptors не наследуются. Child сохраняет только descriptors0…4;
свои лишние pipe/kqueue/Mach descriptors R закрывает или помечает close-on-exec.
Native sources не читают пользовательские файлы или environment defaults.

## Pipe layout и handshake

R владеет control write end и status read end. Child владеет control read FD3
и status write FD4; posix_spawn file actions явно задают эти numbers. Source
pipe FDs до remap находятся вне0…4, чтобы порядок dup/close не терял endpoint.
После spawn каждый процесс закрывает чужие ends; при exec только FD3/FD4 остаются.
Child inherits собственную R session/group; setsid/setpgid отсутствуют.

Frame — ровно8 octets; не packed C struct и не host-endian сериализация:

| Offset | Размер | Значение |
| --- | --- | --- |
| 0 | 1 | opcode: READY0=1, GO=2, READY1=3, EXIT=4 |
| 1 | 3 | reserved, все нули |
| 4 | 4 | unsigned sequence big-endian, ровно1 в каждом case |

Разрешён только порядок READY0 → GO → READY1 → EXIT. У каждой pipe свой
единственный writer. R накапливает ровно8 bytes с remaining deadline; short EOF,
неизвестный opcode/reserved/sequence или лишний frame — protocol failure.
Child делает exact frame writes, ждёт ровно expected control frame, не пишет
receipt/stdout и не принимает внеочередной GO. R не считает pipe evidence
kernel sender identity или production lifecycle. Fixture exit0 только после
EXIT; malformed input/control даёт exit1 без raw diagnostics.

Stage0 пишет READY0 до ожидания GO. R регистрирует observer и делает pre-GO
observations. Затем отправляет GO ровно раз. Stage1 после fixed exec пишет READY1
и ждёт EXIT. R считает intentional_execs только после подтверждённого READY1
в ожидаемом case; это observed controlled count, не универсальный exec counter.
EOF, timeout или exec failure не превращаются в successful count/child proof.

## Native receipt и exit codes

R выдаёт одну JSON строку не более1024 bytes **включая newline**, без BOM.
Fields/types/enums — ровно receipt основного probe contract; JSON extra fields
запрещены. `stage` всегда `runtime_observations`, `native_bridge_proof=false`.
Нет PID, paths, code identity, audit values, OS error text или trace output.
Native stderr пустой при любом штатно обработанном outcome. Необработанный crash,
неполный receipt или неизвестный exit code — harness failure, не invented receipt.

| Exit | Receipt status | Reason |
| --- | --- | --- |
| 0 | passed | none; все три cases и normal cleanup подтверждены |
| 1 | failed | input, identity, event, deadline, protocol, ownership, cleanup_unknown либо api |
| 2 | unavailable | api; необходимая public API/permission отсутствует до наблюдения |

Input проверяется до Mach/Security/spawn. При runtime error уже полученные
observations/counters не сбрасываются. Следующий case не запускается. Если
cleanup неизвестен, reason=cleanup_unknown и status=failed имеют приоритет над
исходной ошибкой. `all_owned_rights_closed=true` означает подтверждённое закрытие
всех приобретённых native resources, а не только Mach rights. Пустое множество
до acquisition допускает true. `active_children` — количество unreaped owned
records, не доказательство OS alive. Значение0 требует отсутствие такого record;
неизвестный reap не выдаёт0. Нельзя подделывать runtime case bool.
Harness сравнивает exit/status/reason и все cross-field invariants. Compile/build
receipts создаёт только harness и не выдаёт их за результат R.

Отдельный normal exit child0 проверяется через два WNOWAIT observations и один
final waitpid. Если runtime API недоступна после spawn, cleanup всё равно
обязателен. Unavailable не означает successful partial batch.

## Harness envelope и pinned supervisor

Native receipt остаётся exact14 fields из принятого probe contract. Harness не
может создать native counters, если R убит, receipt потерян или malformed.
Для этого его отдельный immutable результат имеет exact fields:

```text
schema_version: int == 1
stage: compile_only | build_sign | runtime_observations
status: passed | failed | unavailable
reason: existing closed probe reason enum
native_receipt: valid ProbeReceipt | null
cleanup_unknown: bool
```

Это уточняет внешний результат без nullable counters внутри native receipt.
Compile/build envelope имеет native_receipt=null и cleanup_unknown=false;
никаких runtime case/counters туда не добавляют. Runtime passed требует valid
passed native receipt, cleanup_unknown=false, EOF stdout/stderr и exit0 после
единственного final wait. Runtime failure без valid receipt имеет
native_receipt=null; после spawn при отсутствии достоверного child cleanup
cleanup_unknown=true. Достоверный failed receipt сохраняется без изменения
counters. Watchdog/cleanup failure envelope может иметь failed status даже при
более раннем native passed receipt; envelope не переписывает native observation.
Если native counters действительно неизвестны, native_receipt=null; нельзя
выдавать guessed count. Compile/build passed с null разрешён только как
самостоятельный non-runtime stage, runtime passed с null запрещён.
Schema extra/missing/types/coercion/duplicate JSON keys/NaN/constants запрещены.

Runtime supervisor работает только как dedicated standalone isolated Python
interpreter/main entry, не в пользовательском Python/IDE. Admission проверяет
main thread и isolated mode до shim load/spawn; иначе ownership failure.
Импорт harness pure:
не меняет signals, не загружает dylib, не создаёт threads/children/watchers.
Fixed runtime source — sole reaper R: нет competing waitpid handler, asyncio
watcher, других threads или внешнего child watcher в этом interpreter.
Это обеспечивается внутренним устройством stand, не requires к пользователю.

Compile/sign stages уже завершены вне runtime supervisor. В runtime main нет
compiler/sign/helper subprocess, active prior child или watchers.
До первого R Popen runtime main явно загружает через ctypes.CDLL только
fixed собственный `sigchld_guard.dylib`, собранный из fixed source.
У shim нет constructor, init side effects или зависимости от Python ABI.
Единственный exported interface:

```text
int cua_probe_reset_sigchld(void);
0 = reset и readback полностью подтверждены
1 = ошибка reset/readback; R spawn запрещён
```

Python binding: argtypes=[], restype=ctypes.c_int, только exact0 принимается.
Через public SDK `struct sigaction` C задаёт SIGCHLD handler=SIG_DFL,
empty sa_mask, sa_flags=0, проверяет sigaction return и отдельный readback:
handler exact SIG_DFL, mask empty по public sigismember, flags exact0, в том
числе нет SA_NOCLDWAIT. Если ОС добавляет неизвестный flag, нет success assumption.
Failure → unavailable/ownership до spawn; никаких fallback signal.signal или
недокументированного ctypes layout. Изменённое состояние принадлежит только
короткоживущему dedicated interpreter. Host/IDE signal state не меняется.
Readback выполняется до spawn, дальнейший fixed source не меняет SIGCHLD.
Сильный Popen handle сам по себе no-auto-reap не доказывает.

Python supervisor использует lazy macOS select.kqueue EVFILT_PROC|NOTE_EXIT;
уведомление не reap. Python os.waitid не предполагается. Ledger состояния:
Success ledger: SPAWNED_PINNED → EXIT_OBSERVED (nonreap) →
GROUP_CLEANUP_DONE → REAPED. Failure/registration error допускает
SPAWNED_PINNED → GROUP_CLEANUP_DONE → REAPED без invented exit notification.
После TERM/KILL final wait может ждать реальное завершение; bounded OS close
не обещается.
До cleanup decision запрещены Popen.poll/wait/communicate/context manager и
asyncio child watchers. Сильная Popen reference остаётся до final wait.

Success path: valid native passed receipt + оба EOF + runner exit notification
подтверждают normal cleanup; затем ровно один final wait проверяет exit0.
Failure/timeout/registration error: ещё unreaped R удерживает leader PID; только
own group получает TERM → 2s grace → KILL, потом final wait. Даже observed exit
не разрешает early reap до group cleanup. ESRCH не доказывает reap child.
Если observer недоступен/registration fails, нет fallback через early poll.
Потерянный native child-reap receipt оставляет cleanup_unknown. Никаких group
signals после reap. Уведомления, EOF и deadline могут приходить в любом порядке.

## План реализации и ownership

1. До API создать fixed result, bounded paths/buffers, cleanup records и timers.
   RED fake tests harness проверяют argv/frame/receipt/exit/cancellation contract.
2. Pure helpers: closed input validation, frame bytes, bounded JSON emission,
   monotonic remaining deadlines. Никаких runtime fault switches.
3. SELF: явный ownership CF refs, requirements и Mach receive/send rights.
   Проверять kernel trailer boundaries до чтения token. Security exact expected
   identity извлекается только из trusted own static artifact; no-network flags.
4. Spawn: заранее подготовить pipe/actions/record, записать returned PID прежде
   следующих allocations; один serial owner реапит child. Observer register до GO.
5. Event/audit/code observations по accepted probe contract; no positive bridge
   и no universal execution-generation inference. task/audit access failure
   остаётся api unavailable/failed, без private kernel API fallback.
6. Cleanup идёт в обратном ownership порядке. Закрыть control, завершить только
   unreaped owned child при failure, затем waitpid; больше не сигналить/не искать
   PID после reap. Close/release с неизвестным outcome не повторять вслепую.
7. Watchdog и group cleanup остаются у external harness; R не меняет process
   group/session и не reap своего supervisor. Native deadline не обещает
   прервать зависший OS call. Только отдельная команда разрешит compile/runtime.

## P-10: test-only C fault seam

Python fake receipts не доказывают cleanup C orchestration. Для P-10 отдельный
compile/link test variant включает **тот же C orchestration**, а platform calls
через private typed boundary заменяет deterministic fake implementation.
Production R не имеет fault CLI, environment switches или mutable dispatch API.
Test-only build definition не включается в R/A/B/shim. Test source/artifact:
`tests/native/owned_fixture_probe_faults.c` → `probe_faults`; fake declarations
`tests/native/owned_fixture_probe_fake.h`. Это не дополнительный production role.
Компиляция/исполнение test variant требует отдельного разрешения, как другие
native source checks; наличие spec не запускает fake binary.

Boundary покрывает resource-acquiring/releasing operations, allocation, spawn,
wait, registration, Mach receive/send и Security return/out refs. Fakes не
вызывают real OS fallback: test variant не должен создавать child, rights или
Security refs. Если изоляция operation не обеспечена, fake test blocked, а не
реальное выполнение под названием fake. Test driver вызывает те же private
case/cleanup routines через compile-only entry seam вместо main; replacement
handlers проверяют порядок и counts, двойное release и use-after-release.

Минимальная matrix до принятия реализации:

| Fault | Проверяемый реальный C control flow с fake API |
| --- | --- |
| Allocation до acquisition | Closed error, no acquired resources, spawn0 |
| Mach insert после receive acquire | Receive right cleanup1, no invented send ownership |
| CF requirement/API partial failure | Каждый полученный +1 ref released1, NULL не release |
| Pipe/actions partial creation | Закрыты только acquired FDs/actions, no spawn retry |
| Observer registration после spawn | Owned unreaped child stop/reap1, FDs закрыты, no GO |
| Short frame/missing event | No next case; serial cleanup без повторного exec |
| Close/release/wait uncertainty | Failed/cleanup_unknown, no blind retry, no fake closed |

Test variant проверяет transitions production orchestration, не копию cleanup
алгоритма в fake driver. Точная API factoring может меняться при реализации,
но matrix/изоляция/ownership assertions остаются критерием. Пока fake executable
не собран и не прошёл, P-10 не объявляется закрытым.

## Дополнительные AC

| AC | Проверка |
| --- | --- |
| ABI-01 | Fixed source/artifact paths и definitions; unknown argv/env/role rejected до API |
| ABI-02 | FD3/4 remap без alias collision, other ends закрыты, child stdout не receipt |
| ABI-03 | Exact8-byte frame, reserved/sequence/order/short/extra rejection |
| ABI-04 | Exit/status/strict receipt consistent; no raw output или fabricated counters |
| ABI-05 | Allocation/partial API failure не теряет acquired ref/PID/descriptor |
| ABI-06 | Root+independent acceptance до C source; отдельная compile/runtime команда |
| H-01 | Receipt duplicate keys/NaN/UTF8/size/newline/stderr/types/extra/exit rejected |
| H-02 | Passed exact3 cases/counters; reap≤spawn, active=spawn−reap≤1, sequence |
| H-03 | Null receipt на lost/malformed output, никаких invented counters |
| H-04 | Fake ledger nonreap notification → cleanup → wait, no early Popen reap |
| H-05 | Early exit/EOF/error/oversize/ESRCH/reap failure сохраняют honest cleanup |
| H-06 | Valid receipt+EOF+exit note → единственный final wait exit0 |
| H-07 | Fixed argv/env/paths, no command/source arguments |
| H-08 | Installed -I subprocess с portable fake ports, без native calls |
| H-09 | Pure import; dedicated main reset/readback до spawn; shim failure → spawn0 |
| H-10 | Shim fake flags/mask/handler/reset failure не проходит; no host mutation |

Это уточнение тестового интерфейса. Contract основного ADR, user-approved exact
copy scope и открытые B gates сохраняются. Generic apps/NSWorkspace не добавлены.

Python API: [kqueue objects](https://docs.python.org/3/library/select.html#kqueue-objects).
Notification используется только как nonreaping observation, не process identity.

Public signal contract: [Apple sigaction](https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/sigaction.2.html).
