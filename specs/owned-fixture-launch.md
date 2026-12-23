# ADR: запуск собственного fixture с удержанием child identity — #57

Проект для [issue #57][issue]. База: main `e48d83f`.
Статус: **SPEC-ONLY, не принят; код запрещён до root и независимого ревью**.
Native success дополнительно заблокирован proof gates ниже. Документ не является
разрешением устанавливать LaunchAgent, запускать Mach/AppKit/GUI или fixture.

## Контекст и принятое пользователем уточнение

Пользователь явно выбрал: **«Да. Разрешить точную копию с тем же кодом»**.
Поэтому для этого отдельного режима AssetIdentity нормативно означает выбранный
**логический exact-build subject собственного fixture и trusted owner profile**.
Происхождение исполняемого кода из первоначального inode не требуется.
Это осознанное уточнение native identity, сделанное до реализации, а не
подгонка проверки под готовый код. Выбор пути, имени или bundle ID недостаточен.

Доверенный registry создаёт immutable FixtureBuildSubject из результата
собственной сборки и штатного точного code requirement. Другой физический
экземпляр с тем же проверенным кодом может принадлежать этому же logical asset.
Клиент не задаёт requirement, путь, argv/env, PID или profile. Имя, version string,
publisher/TeamID, произвольный client hash и общий designated requirement не
заменяют exact build. Рабочие приложения и произвольные `.app` не входят в режим.

Source admission остаётся отдельной проверкой. Registry удерживает выбранный
source entry; fresh inspector не следует symlink, alias или неожиданной замене
только по прежнему имени/пути. Изменённый source lease до final preflight даёт
потерю цели, даже если на новом пути находится похожее приложение. Новая явно
выбранная копия может получить новый source lease того же logical asset.
Если замена происходит после final preflight, runtime exact-build validation
определяет принадлежность logical asset; atomic pathname→inode launch не
обещается. Копия того же кода допустима; код другого build не подтверждается.

## Решение ADR и границы

Для первого cooperative fixture предлагается отдельный **OwnedFixtureMode**:
fixed Swift helper создаёт прямого child через posix_spawn и удерживает его
kernel lifetime. InstanceIdentity связывается с owned execution record,
а не с NSRunningApplication callback, URL или одним PID.

Это отдельное решение относительно [ADR #40][adr40], где предусмотрен NSWorkspace.
Оно **не является реализацией generic AppKit bridge #49**, не заменяет его
автоматически при отказе и не включает произвольные приложения. Generic #49
остаётся unsupported для verified success до собственного identity proof.
Accepted #47/#53 и public DTO не редактируются этим документом.

| Контракт | Совместимость | Обязательство этого режима |
| --- | --- | --- |
| #47 opaque AssetIdentity | Уточнён выше до реализации | Logical exact build + trusted owner profile; source freshness отдельно |
| #47 opaque InstanceIdentity | Уточняется native adapter | Exact owned execution, не PID-only и не другой процесс того же build |
| #47 ready/terminated | Семантика сохраняется | Fresh independent lifecycle query и current child evidence |
| #47 одноразовая попытка / pending | Сохраняется | 0–1 spawn, unknown не повторяется, hint не угадывается |
| #53 permit / final guards | Сохраняется | Mandatory claim до spawn, cancel/authority/time после очередей |
| ADR40 NSWorkspace | Отдельный explicit profile | Не fallback и не поддержка всех сценариев ADR40 |
| Public DTO / 14 исходов | Не меняются | ACK не success, не вводить denied/unknown вне таблицы |
| Прямое происхождение из original inode | Пользователь разрешил копию | Не требовать и не заявлять physical origin proof |

Нет SDK модели, multi-agent runtime, MCP, AX, clipboard, глобального ввода,
файловых read/write/list инструментов или новых Python runtime dependencies.
Inspector читает только метаданные доверенного fixture для допуска.

## Exact build: только штатная проверка ОС

Первый artifact — thin executable текущей поддерживаемой architecture собственного
fixture. Универсальные builds/Rosetta/скрипты/plugins не входят в первый profile.
Trusted build step создаёт стандартную code signature и получает штатное exact
code requirement для конкретного program. Ad-hoc допустим для собственного
fixture, но не заявляет publisher identity. Requirement должен отличать иной
build с тем же bundle ID, version и publisher. Generic DR, допускающий обновления,
для этой цели непригоден. Требования не конструируются из данных модели.

Положительное runtime evidence требует dynamic SecCode по kernel-authenticated
sender/current execution и успешный SecCodeCheckValidity с exact expected
requirement. Ошибка проверки, неизвестный формат или unsupported platform дают
отказ, не ослабление requirement. Не использовать insecure dynamic→static origin
связь SecCodeCopyStaticCode как доказательство runtime identity.

Это functional verification поддержанных Security APIs. Собственные подписи,
хэш-алгоритмы, доказательства криптостойкости и анализ подписных алгоритмов
не входят в проект. Точный build здесь — тот же program в смысле принятого
штатного OS exact-code requirement. Не обещаются идентичность всех незапечатанных
данных, полнота проверки каждой runtime memory page или отсутствие исполнения
другого кода до проверки. Отдельный proof gate B-BUILD проверяет корректность
выбранного requirement/profile, а не предполагает её по имени API.

## Доверенные private контракты

Все value records frozen/strict. Числа exact int, bool не принимается вместо int.
Opaque tokens сравниваются по identity. Поля кодов/строк имеют exact builtin type;
типы проверяются до сравнений с недоверенным объектом. Конструкторы reject
missing/extra/coercion одним фиксированным ValueError без входов. Форматируемые
ошибки/repr/logs не включают пути, PID, requirements, code identity, audit tokens,
UUID и содержимое fixture. Нет factory из client JSON для private capabilities.

| Тип | Поля / инвариант |
| --- | --- |
| FixtureBuildSubject | trusted owner token; exact OwnedFixtureMode profile token; owner-minted build token; retained OS expected requirement; native architecture enum |
| FixtureSourceLease | exact BuildSubject; retained source/parent-chain refs; fresh admission generation; trusted private executable reference |
| OwnedSpawnRecord | owner/session/request tokens; logical asset; source lease; private PID после spawn; phase; current execution proof; lease count; reap state |
| OwnedExecution | exact SpawnRecord; attested kernel execution stamp; exact BuildSubject; owner-minted instance token |
| IdentityLease | exact SpawnRecord; active owner-managed lease; запрещает reap до release; не mutex через await |
| KernelSender | только receipt native receiver: authenticated audit token, native transport epoch; payload не создаёт такой receipt |
| ExecutionProof | bound OwnedExecution; fresh source/code/lifetime evidence; exact query nonce; finite checked observation interval; не launcher ACK |
| LifecycleReading | exact OwnedExecution и query nonce; finished: exact bool; terminated: exact bool; receipt current code/lifetime verification |
| NativeUnavailable | фиксированная закрытая причина; не false, не empty и не proof отсутствия эффекта |
| ClosePolicy | drain_only либо terminate_owned_fixture; второй режим требует заранее явного допуска собственного live stand |

PID остаётся приватным lookup key внутри доказанного owned-child lifetime;
это не InstanceIdentity. Несколько экземпляров одного build имеют разные
OwnedSpawnRecord/OwnedExecution. Exec не переназначает старый instance token
новой execution. Generation/stamp семантика не выводится из имени pidversion:
положительное использование требует закрытого B-EXEC proof gate.

Runtime signatures адаптера сохраняют существующие типы:

```text
reader.inspect(asset) -> ApplicationReading | None
launcher.launch(AppSubject, DispatchPermit)
    -> LaunchAccepted | LaunchRejected | DispatchDenied
verifier.read(asset, instance) -> InstanceReading | None
owner.close(policy: ClosePolicy) -> await None
```

Launcher и verifier — отдельные фасады с разными capabilities. Verifier не имеет
spawn/kill права, не читает launcher ACK как lifecycle state и не вызывает launch.

## Isolated helper и ownership reaper

Python создаёт только fixed helper через asyncio.create_subprocess_exec, без shell
и model-controlled arguments/environment. Helper — отдельный процесс, чьими
signal handlers, child creation и wait operations управляет эта библиотека.
Это обеспечиваемая архитектура, не requires к пользователю.

Fixture создаётся одним posix_spawn в helper. До OS вызова preallocated record
и cleanup guard уже существуют. После успешного spawn ownership PID записывается
без незащищённого allocation gap. Ошибка mint/дальнейшего read не теряет child
и не допускает повтор. При неоднозначном spawn outcome сохраняется pending.

Helper устанавливает SIGCHLD не SIG_IGN и без SA_NOCLDWAIT. Он не использует
NSTask/Process, Python Popen или asyncio child watcher для fixture. Их poll/wait,
context manager/destructor могут reap child вне identity lease. Все wait/reap
операции helper доступны только одному owner; нет waitpid(-1) из стороннего
handler. Неизвестный ECHILD трактуется как потеря ownership, не alive.

Чтение life state: C waitid(P_PID,p,...,WEXITED|WNOHANG|WNOWAIT), с проверкой
результата/si_pid/status. WNOWAIT оставляет exit state waitable. stopped/continued
не считаются exited. EINTR не меняет фазу; повторяется только чтение в исходном
budget, не spawn. Python os.waitid на macOS не предполагается доступным.
Пока child не reaped, его PID не переиспользуется даже после exit/zombie.

IdentityLease запрещает reaper освобождать PID во время query. Mutex держится
только на коротких state transitions; нельзя ждать IPC/claim под permit/selection
lock. Reaper ждёт release всех leases. Перед конечным waitpid record помечается
Reaping; после него Reaped является необратимым. Новые PID-based lookups старого
record запрещены. Helper restart инвалидирует старые refs и не rebind PID.
Нельзя просить пользователя «не вызывать wait» или «не завершать fixture».

## Kernel execution stamp и exec: обязательный proof gate

Child lifetime сам по себе не предотвращает exec внутри того же PID.
Положительная execution identity должна связать authenticated sender stamp с
текущим owned child и доказать отсутствие подмены execution между relevant reads.
Для candidate используются public task_name_for_pid, task_info(TASK_AUDIT_TOKEN),
libbsm accessors и Security guest validation. Не применять task_for_pid,
private proc flavor, raw layout parsing audit token или entitlement bypass.
Отказ доступа / malformed count / неизвестная semantics → unavailable.

B-EXEC требует первичного supported контракта, связывающего выбранный stamp
с exec transitions. audit_token_to_pidversion документирует process ID version;
это **не объявляется аксиомой execution generation**. Если достаточная гарантия
не установлена, даже совпавшие tokens до/после и fake tests не разрешают native
verified-success. Нужен другой поддержанный execution-binding механизм либо
дальнейший design review, без усиления requires «fixture никогда не exec».

В частности, old lifecycle reply → exec того же build → новый process image,
который ещё не закончил Cocoa launch, не должен подтвердить новый execution.
Старый query nonce, старая execution identity и новый instance не смешиваются.
Ни signed build, ни совпавший PID не исключают этот контрпример автоматически.

### Проверенное implementation evidence и гипотеза observer

[Apple public XNU exec source][execsource] обновляет pidversion при exec так,
чтобы новое значение отличалось от непосредственно предыдущего; затем обновляет
task identity/audit data. Это implementation evidence соседнего exec transition,
не API-гарантия бесконечной уникальности 32-bit version и не proof отсутствия ABA.
Читаемый main не сопоставлен с установленным exact kernel build
`25.6.0 / xnu-12377.161.14~5`; runtime private proc API из source не заимствуются.

Возможное дополнение B-EXEC — persistent per-child kqueue EVFILT_PROC/NOTE_EXEC
observer, зарегистрированный до mint attested hint. Любое наблюдённое NOTE_EXEC
навсегда запрещает использовать этот OwnedExecution; coalescing не требует
подсчёта exec. Нет reset/rearm для продолжения старого instance. Observer error,
registration gap или неоднозначность дают unavailable, не «exec не было».

Это **гипотеза для отдельного proof review**, не принятый механизм. [kqueue][kqueue]
документирует initial filter evaluation и aggregation событий, но общего факта
coalescing недостаточно для доказательства отсутствия потерянного NOTE_EXEC.
Нужно обосновать registration/exec ordering, sticky pending flags до retrieval,
final drain и exec-in-progress, удаление filter при exit, а также соответствие
поддержанного kernel profile. Adjacent-token change и queued exec notification
могут дополнять друг друга, но пока не объявляются полным proof или новой аксиомой.
До этого B-EXEC остаётся открыт; old reply + same-build exec остаётся negative AC.

## Bootstrap: явная infrastructure часть

Выбранный candidate transport — public XPC rendezvous для передачи Mach rights,
затем bounded Mach lifecycle protocol с kernel audit trailer каждого message.
Raw pipe/socketpair не объявляется аутентификацией child после exec/fork.
XPC connection PID не является actual message sender identity.

Для runtime потребуется отдельный собственный тестовый LaunchAgent broker с
объявленным MachServices name в текущем user session. ProgramArguments фиксированы,
нет root privilege или произвольного процесса. Его установка/загрузка/удаление
не выполняются этим spec этапом и требуют отдельного явного live допуска.

1. Python запускает fixed helper. Helper соединяется с объявленным broker.
2. Helper создаёт свой Mach receive right и send right, регистрирует ограниченную
   session/request запись и передаёт send right настоящим XPC object через
   xpc_dictionary_set_mach_send. Endpoint/right не кодируется числом в pipe.
3. Перед spawn helper передаёт fixture только trusted broker service name,
   session/request correlation и ожидаемый profile. Это закрытый stand argv/env,
   не поле публичного LaunchRequest. Correlation token не выдаёт права действия.
4. Cooperative fixture соединяется с broker и получает exact request send right
   через xpc_dictionary_copy_mach_send. Broker peer code requirements проверяют
   expected helper/fixture programs до обработки запросов. Ошибка → отказ.
5. Fixture шлёт HELLO с reply send right helper-у. Helper проверяет **kernel audit
   trailer этого message**, owned child PID, current execution/code binding,
   session/request и права. Только затем reply right связывается с record.
6. Lifecycle replies идут напрямую fixture→helper; подпись broker не подменяет
   identity sender. Fork/delegated sender, даже того же build, отвергается.

Broker registry: максимум 1 session, 1 request и 1 active right в первом profile.
Дубликат registration, чужой owner, истёкший request и restart не заменяют запись.
XPC dictionaries имеют exact allowlist keys/type/size; reply errors закрытые.
Public API требует реально объявленный service: произвольный listener name не
считается registration. Deprecated bootstrap_register и private spawn attr
layout не используются. B-BOOT подтверждает concrete topology перед native кодом.

## Минимальный wire contract

Все каналы private и локальные. Публичный MCP не получает frames/handles.
Ни peer authentication, ни permit ledger не выводятся из совпадения wire UUID.

Python↔helper: UInt32 big-endian payload length, затем ровно payload.
Payload максимум 16384 байта. Ноль/oversize/EOF внутри frame/extra bytes/unknown
opcode полностью отвергаются, без resync или replay. Общий header: magic4,
version UInt8=1, opcode UInt8, reserved UInt16=0, session UUID16, request UUID16.
UUID — RFC4122 v4 bytes с exact version/variant. До request допускается только
нулевой request в HELLO/REGISTER; в остальных frames он ненулевой.

| Opcode | Body после common header |
| --- | --- |
| HELLO=1 | profile UInt8=1; transport epoch UUID16; clock profile code UInt16; остальные clock данные определяет #58 |
| REGISTER=2 | source UTF8 length UInt16 + bytes≤1024; requirement blob length UInt16 + bytes≤8192; architecture UInt8; trusted registry generation UInt64 |
| READY=3 | helper ticket UUID16; registry generation UInt64; fresh selected-asset result UInt8 из {absent,changed,unsupported} |
| GRANT=4 | exact ticket UUID16; generation UInt64; два исходных NativeInstant и domain/epoch mapping из #58 |
| STOP=5 | exact ticket UUID16; closed reason UInt8; latched owner control sequence UInt64 |
| ACK=6 | exact ticket UUID16; instance token UUID16 либо явный no_hint marker; closed native outcome UInt8 |
| READ=7 | instance token UUID16; query nonce UInt64>0 |
| READING=8 | exact instance token UUID16; exact query nonce UInt64; evidence result UInt8 из {ready,terminated,unavailable,identity_changed} |
| CLOSE=9 | policy UInt8; authoritative close state возвращается отдельным ACK без fake closed |

REGISTER поступает только от trusted owner с immutable build artifact metadata.
Source exact UTF8 без NUL/surrogates, без normalization, only trusted local fixture.
Requirement blob opaque OS-format, не arbitrary code/script и не model input.
Проверка trusted value bounds выполняется до native allocation. Repeat REGISTER
не меняет активный subject. Полный точный clock sub-layout из #58 — B-CLOCK:
GRANT/HELLO native serialization запрещена до принятия этого layout, не inferred
по похожим числам. Неполная clock спецификация не заменяется permissive parser.

Mach lifecycle wire: fixed max4096 bytes включая header/descriptors/payload,
плюс отдельно проверенный kernel audit trailer. Нет OOL memory. Header body
содержит magic4/version1/opcode1/reserved2/session16/request16/querynonce8.
HELLO=1 содержит ровно один reply send-right descriptor; QUERY=2 и REPLY=3
не имеют descriptors. REPLY содержит exact execution token UUID16 и status
UInt8 из {not_finished,finished,unavailable}. Unknown opcode/type/size/rights
сбрасывает query как unavailable. Payload token — correlation, не kernel proof.

Receiver запрашивает MACH_MSG_TRAILER_FORMAT_0/MACH_RCV_TRAILER_AUDIT.
Проверяет actual receive size, rounded msgh_size offset, trailer type/size,
наличие полной audit structure. Данные берутся из kernel trailer, никогда из
payload imitation. Audit token интерпретируется libbsm, не raw val indices.
Все полученные rights, включая error paths, имеют ровно один owner и cleanup.
B-WIRE требует окончательного ABI/layout/descriptor table до native marshaller.

## Dispatch, hint и независимый verifier

1. Reader делает fresh source/asset inspection; неизвестное состояние не выдаётся
   за отсутствие. Он видит только supported owned registry; отсутствие наблюдаемого
   instance не доказывает отсутствия чужого параллельного запуска, как в #47.
2. Helper очередь завершает preflight; выдаёт READY с exact ticket и current asset.
3. Python вызывает mandatory owner-loop permit.claim(AppReady). Отказ принадлежит
   ledger #53; ни helper ACK, ни wire bool не создают grant/not_sent proof.
4. После GRANT helper снова проверяет ticket/generation, local latched stop,
   source и native deadline/expiry из [#58][clock]. Между финальными проверками
   и единственным posix_spawn нет новой очереди/await. Thread preemption возможен.
5. Child record принадлежит owner до reaping. Launcher может вернуть только
   bound OwnedExecution hint после необходимой attestation. Без hint нельзя
   находить «единственный PID» и приписывать его запросу.
6. Verifier отправляет новый QUERY с новым nonce, не читает launcher ACK.
   Fixture отвечает после отдельного main-loop чтения своего lifecycle state.
7. Helper независимо проверяет current child lifetime, actual message sender,
   exact current code/execution binding и deadlines до/после query. Несовпадение
   не заменяется previously cached positive bool. Owner final guards #53 идут
   после await и после любых reentrant source callbacks до terminal commit.

Fixture lifecycle source — реально полученный own NSApplication
DidFinishLaunching notification. Known fixture не фабрикует notification и не
принимает WRITE_STATE opcode. QUERY выполняет отдельное read текущего lifecycle;
готовность означает только эту Cocoa стадию и живой bound execution.
AppKit callback не primary instance identity. NSApplication.shared/URL/PID
не заменяют execution proof. Состояние может измениться после последнего чтения;
непрерывная работоспособность, foreground и окно не обещаются.

## Исходы, отмена и повтор

До claim только authentic #53 stopped/denial proof даёт not_sent. После claim
нет переобозначения эффекта как not_sent. Отказ native preflight после claim,
потеря IPC, неверный build, missing hint и malformed ACK дают прежний unknown
с pending; не automatic retry. При допустимом documented guaranteed rejection
допустим прежний rejected/not_applied, но обычная errno spawn к такому proof
не приравнивается без отдельного платформенного обоснования.

Принятая отмена имеет приоритет. Owner stop/revoke после claim до terminal не
допускает verified success: cancelled/unknown либо mismatch/timeout/unknown
по таблице #47/#53. После terminal historical result неизменен. STOP не ждёт
Cocoa callback и не стоит за READ в общей blocking queue. Потеря STOP ACK после
claim не доказывает отсутствие эффекта. Helper не regrant/replay запрос.

Послепроверка другого build не отменяет уже исполненный код. Path race остаётся:
другой executable мог начать работу до Security validation. Не обещается
never-executed-wrong-code, atomic open или автоматический rollback. Пользователь
может менять/удалять/завершать fixture; это обрабатывается отказом/unknown,
а не запрещается requires. START_SUSPENDED не добавляется скрытым workaround.

## Cleanup и reconciliation

Default close policy — drain_only: nonblocking seal/revoke #53, затем shield-drain
retained workers/queries и leases. Repeated owner cancellation не отменяет reaper
или worker, не объявляет unknown closed и не меняет terminal/pending.

Если child жив, drain_only не убивает его. Helper/record могут оставаться
удерживаемыми до естественного exit; bounded OS close не обещается. Live stand
может заранее явно разрешить terminate_owned_fixture: тогда отдельный bound
cleanup protocol завершает только owned fixture. Возможный forced kill требует
явного допуска этого stand, target/lifetime recheck и точного own record.
Нельзя наследовать право kill из generic пользовательского «открыть приложение».

Reap выполняется один раз после leases. Exit wait-status — необратимое lifecycle
proof owner record, не launcher ACK; после Reaped нельзя обращаться к старому PID.
Detail B-EXIT должен обосновать reconciliation old execution после exec/exit:
asset/instance binding сохраняется, другой image не подменяет старый hint.
Без достаточного proof pending остаётся. Helper restart не снимает pending.

Mach rights/CF refs/file descriptors/broker registrations очищаются ровно один
раз; при неизвестном cleanup outcome нет слепого повторного освобождения.
Close/read/drain никогда не вызывают второй spawn. Ненадёжное bounded shutdown
не превращается в успех или отсутствие эффекта.

## Proof gates, которые ещё блокируют native success

| Gate | Что не подтверждено одним spec/compile | Требуемый результат до native positive path |
| --- | --- | --- |
| B-BUILD | Exact requirement для выбранного fixture/architecture | Проверить штатные API против другого build с теми же ID/version и точной копии |
| B-EXEC | Audit execution stamp при exec, включая exec same build | Первичное supported обоснование; иначе positive path остаётся запрещён |
| B-BOOT | Реальный supported broker/MachServices bootstrap | Отдельная принятая topology/setup spec; runtime только по явному разрешению |
| B-CLOCK | Concrete native clock и точный wire layout | Принять и проверить отдельный #58; generic fake clock не native proof |
| B-WIRE | ABI/descriptor/trailer/ownership layout | Compile-only prototypes/layout плюс fake malformed/cleanup matrix |
| B-EXIT | Old execution reconciliation и close/reap ordering | Exact state table, no PID rebind; unknown при неподтверждённой связи |

Gates — открытые задачи, а не аксиомы. Их нельзя пометить passed только после
fake green. Acceptance этого ADR может разрешить отдельный pure/fake этап;
она не создаёт разрешение на native positive implementation или живой запуск.
Закрытие gate фиксируется отдельным reviewable evidence/spec commit до кода,
который использует соответствующее предположение.

## AC → тесты и порядок разработки

| AC | Контракт | RED / проверка |
| --- | --- | --- |
| AC-01 | Пользователь разрешил exact-code copy, не arbitrary app | Разные physical copies одного validated build accepted; иной build same ID/version rejected |
| AC-02 | Source freshness без follow-by-name | Symlink/alias/parent/source replacement до preflight отказ; post-preflight wrong build unknown |
| AC-03 | Strict private types и no disclosure | Missing/extra/types/subclasses/hostile equality; markers отсутствуют в repr/error/traceback/stdout |
| AC-04 | Реальный permit #53, одна попытка | Queue before claim; forged/foreign grant/denial/receipt; cancel/TTL/revoke/reentrant callbacks |
| AC-05 | Owned PID lifetime | Child exit retained WNOWAIT; concurrent query/reap; SIG_IGN/NOCLDWAIT/ECHILD не дают alive |
| AC-06 | Exact execution, не PID/build-only | Wrong PID same build; fork/delegated sender; exec same/different build; stale old reply после exec |
| AC-07 | Kernel-authenticated sender | Поддельный payload audit token, short trailer, wrong offset/type/size, raw connection PID не proof |
| AC-08 | Bounded wire/rights | 0/max/+1 lengths, UTF8/NUL, frame EOF/extra/unknown; right cleanup на каждом partial failure |
| AC-09 | Независимый fresh lifecycle | ACK ready + verifier not_finished отказ; new nonce; known Cocoa event; dead child/stale response отказ |
| AC-10 | Deadline без reset | Fake native queue/READY/GRANT/READ delay, exact cutoff, foreign domain/epoch; #58 isolated tests |
| AC-11 | Stop и unknown/pending | Preclaim authentic stop not_sent; postclaim stop unknown; lost hint/IPC no replay, terminal неизменен |
| AC-12 | Cleanup/reaping | Repeated cancellation, allocation gap, unknown cleanup, lease удерживает PID, old record never rebind |
| AC-13 | Installed package | Isolated fake subprocess из tmp без GUI; one attempt + denial/unknown + lifecycle proof + no disclosure |
| AC-14 | Native proof gates | Только после отдельного разрешения own fixture Mach/Security/Cocoa tests; фактические результаты отдельно |
| AC-15 | Quality и независимость | Spec commit до code; deterministic RED; lint/types/security/unit/integration/coverage; exact-HEAD review |

Порядок: spec-only commit → root+independent spec review → отдельное разрешение
pure/fake code → RED → implementation → targeted checks → coordinated full check
и review. Native stages допускаются только после закрытия нужных proof gates и
отдельного live разрешения. Нет автоматической установки service или app launch
в unit/integration. Tests не заменяют необоснованный OS identity contract.

## Первичные источники и выполненные проверки

Прочитаны Apple SDK declarations и документы; compile-only probes подтвердили
наличие signatures, не runtime semantics/access rights:

- [Apple wait][wait] и [signal][signal] — child wait/SIGCHLD auto-reap исключения.
- [Python subprocess][popen] — poll/wait/context manager reaping side effects.
- [Guest Security lookup][guest], [dynamic validation][valid], [requirements][req].
- [XPC per-message requirement][xpc] и [Apple DTS summary][dts].
- [Mach audit trailer][audit], [public message.h][message].
- [Cocoa finishLaunching][finish] и [didFinishLaunching notification][finished].
- [XPC services][services] — объявленный MachServices/endpoint bootstrap.

Локальные headers: spawn.h; sys/{wait.h,signal.h}; mach/{message.h,task.h,
task_info.h,mach_traps.h}; bsm/libbsm.h; xpc/{connection.h,xpc.h};
Security/SecCode.h; AppKit/{NSApplication.h,NSRunningApplication.h}.

Compile-only feasibility probes вне репозитория:
`/private/tmp/cua-fixture57-api-probe.m` и
`/private/tmp/cua-fixture57-owned-child-api-probe.m`, clang -fsyntax-only exit0.
Ни main, ни runtime calls/GUI не запускались. Native proof gates остаются открыты.

[issue]: https://github.com/Poltava49/computer_use_agent/issues/57
[clock]: https://github.com/Poltava49/computer_use_agent/issues/58
[adr40]: desktop-workflows.md
[wait]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/wait.2.html
[signal]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man3/signal.3.html
[popen]: https://docs.python.org/3.12/library/subprocess.html#subprocess.Popen
[guest]: https://developer.apple.com/documentation/security/seccodecopyguestwithattributes(_:_:_:_:)
[valid]: https://developer.apple.com/documentation/security/seccodecheckvalidity(_:_:_:)
[req]: https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements/
[xpc]: https://developer.apple.com/documentation/xpc/xpc_connection_set_peer_code_signing_requirement(_:_:)
[dts]: https://developer.apple.com/forums/thread/681053
[audit]: https://developer.apple.com/documentation/kernel/mach_msg_audit_trailer_t
[message]: https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/message.h
[finish]: https://developer.apple.com/documentation/appkit/nsapplication/finishlaunching()
[finished]: https://developer.apple.com/documentation/appkit/nsapplication/didfinishlaunchingnotification
[services]: https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingXPCServices.html

[execsource]: https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_exec.c
[kqueue]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/kqueue.2.html
