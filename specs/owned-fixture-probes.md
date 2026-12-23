# Own-console functional probes — #57

База ADR: [owned fixture launch](owned-fixture-launch.md), принят root и независимым
reviewer в `1349e3a86c04e0e86dc6de792d106eb7faedb32f` как plan с открытыми gates.
Статус этого probe contract: **SPEC ONLY, ожидает отдельного принятия**.
Нельзя писать или запускать native probe code до root+independent review и
отдельной команды. Принятие документа само по себе не запускает probes.

## Цель и предел наблюдений

Получить ограниченные функциональные observations установленного macOS:
Mach self-message audit trailer; штатная Security self/guest exact-code validation;
parent-owned console child; WNOWAIT/reap; kqueue NOTE_EXEC при одном заданном exec.
Это не реализация native launcher, Cocoa lifecycle или positive proof bridge.

Запрещены Cocoa/AppKit/GUI, рабочие приложения/файлы, AX/TCC, LaunchAgent,
bootstrap registration, network, модель/CLI модели и платный API. Только свои
синтетические source/binaries в отдельном временном каталоге. Никаких shell
команд из данных probe. Fixed compiler/codesign paths и закрытый набор режимов.
Ничего не устанавливается в рабочий проект или пользовательский Login Items.

Пользователь разрешил точную копию с тем же кодом. Same name, bundle identifier,
version или publisher при другом коде не проходит exact-code criterion.
Ни observed adjacent version change, ни один NOTE_EXEC не доказывают отсутствие
ABA/потерь событий во всех schedules. B-EXEC/B-BOOT/B-CLOCK/B-EXIT основного ADR
автоматически не закрываются. No AppKit join claim и no native verified-success.

## Артефакты и входы

До runtime создаётся один private temp root, принадлежащий запуску. Source
fixtures фиксированы в тестовом репозитории после разрешения реализации.
Разрешённые роли: native console runner R, console fixture A и console fixture B.
A/B имеют одинаковые фиксированные identifier/version metadata, но различный
код известной fixture-ветки. A-copy — побайтовая физическая копия уже подписанного
A, без повторного signing. Программа не принимает путь из MCP или пользовательский
файл. Копирование/сборка — внутренняя test harness операция, не файловый tool API.

| Вход | Exact форма / bound |
| --- | --- |
| Run mode | closed enum compile_only либо runtime_observations; runtime только по отдельной команде |
| Cases | fixed sequence SELF, CHILD_OTHER_BUILD, CHILD_SAME_BUILD; без произвольного executable/command |
| Artifact root | один harness-created absolute local temp directory; максимум 1024 UTF8 bytes, без NUL/symlink |
| Artifact names | fixed allowlist R, A, B, A-copy и source/build receipts; никаких directory traversal |
| Fixture argv | fixed internal stage и executable role из allowlist; stage UInt8 из {0,1}; не shell string |
| Environment | explicit sanitized stand env; без model/user secrets, DYLD injection и неизвестных switches |
| Child control | fixed binary messages max64 bytes, opcode UInt8 и query sequence UInt32; extra/short/unknown rejected |
| Native API output | exact documented types/counts/flags; bool/int coercion и fabricated pointer/token запрещены |

Unknown/malformed input даёт фиксированную закрытую ошибку до compiler/spawn/API.
Пути, PID, kernel audit tokens, version numbers, requirements/code identifiers и
native exception text не попадают в stdout/stderr/JSON/repr. Разрешены только
закрытые case/stage/reason, bool/counters, compiler/SDK/OS version metadata.
Machine name, username, boot UUID и environment dump запрещены.

## Compile-only стадия C

C0: проверить headers/prototypes/layout через clang -fsyntax-only или compile/link
собственных fixed console sources, **не исполняя результат**. Разрешены public
mach/task/audit, Security/CoreFoundation, spawn/wait/kqueue declarations.
AppKit/Foundation UI symbols не подключаются. Проверяется доступность C waitid
с WNOWAIT; Python os.waitid не предполагается доступным на macOS.

C1: подготовить ad-hoc подписанные собственные R/A/B стандартным codesign и A-copy.
Это отдельная build/sign стадия, не compile-only observation и не runtime identity
proof. Build receipt различает C0, C1 и все runtime cases. Отсутствие CLT/SDK или
ошибка signing → stage unavailable/failed, не пропуск с общим success.

Используются только штатные code identity/requirement APIs. Expected exact-code
requirement получен от доверенного **static собственного build artifact**:
стандартный OS exact code identity и штатный parser requirement. Никакого
самостоятельного вычисления/исследования подписных/hash алгоритмов. Общий DR,
допускающий другой build, не принимается. Не использовать insecure dynamic→static
origin translation как process proof. Стандартная проверка должна отклонить B
под exact requirement A и принять A-copy. Иначе runtime batch failed.

Security validation явно запрещает network через поддержанный kSecCSNoNetworkAccess;
не устанавливает AllowNetworkAccess и не отключает проверку executable/resources.
Ad-hoc не проверяет publisher trust и не выдаётся за такую проверку. Недоступность
offline exact validation — failed/unavailable; нет сетевого fallback.

## Runtime case SELF: Mach и Security собственного runner

1. R создаёт один собственный Mach receive right и send right. Буфер и все guards
   выделяются до отправки. Нет bootstrap lookup и IPC к рабочему приложению.
2. Отправляет ровно одно fixed self-message max128 bytes. Receiver просит format0
   audit trailer и проверяет actual size, rounded header/body boundary, trailer
   type/size, полный token. Payload не содержит imitation token как evidence.
3. Из **kernel trailer** через libbsm получить sender PID/version. Проверить PID
   равен getpid, current self audit identity доступна через task_info и значения
   согласованы для этого наблюдения. Raw val indices не интерпретируются.
4. SecCodeCopySelf даёт dynamic self ref. SecCodeCopyGuestWithAttributes с audit
   token kernel trailer даёт guest ref. Оба независимо валидируются штатной API
   под exact expected requirement R. Проверяются точные OSStatus/out references.
5. Проверяется static exact A/A-copy/B matrix из build artifacts. Не заявляется,
   что static copy check является runtime process proof.
6. Все CF/requirements/Mach rights освобождаются один раз. После этого SELF receipt
   содержит только закрытые bool/counters, без raw token/code identity.

SELF не создаёт child. Согласование текущего token не обещает бесконечной
уникальности audit version или отслеживание exec процесса R во всех условиях.

## Runtime child cases: фиксированный handshake

Каждый case создаёт ровно одного own child через posix_spawn. Cases выполняются
последовательно; одновременно максимум один fixture child. Всего максимум два
fixture children и два преднамеренных exec за batch. Fixture не делает fork,
setsid, spawn grandchildren, network, file writes или произвольный exec. Это
реализуемые свойства собственных фиксированных source, не requires к пользователю.

CHILD_OTHER_BUILD: A stage0 → один exec B stage1.
CHILD_SAME_BUILD: A stage0 → один exec A-copy stage1.

1. Dedicated R preallocates child record/cleanup guard, устанавливает SIGCHLD
   без SIG_IGN/SA_NOCLDWAIT, создаёт control/status pipes с закрытым ownership.
2. posix_spawn возвращает child PID. R не передаёт child Popen/NSTask/asyncio
   watcher. Только его serial reaper имеет waitpid capability.
3. Stage0 посылает fixed READY и блокируется на control pipe, не exec до GO.
   R регистрирует persistent EVFILT_PROC/NOTE_EXEC|NOTE_EXIT и проверяет registration
   receipt/error. Из current child task_info получает audit observation; выполняет
   штатную dynamic code check exact A. Проблема access → failed/unavailable.
4. R делает nonblocking pre-GO event read для фиксации исходной observation,
   затем отправляет один GO. Это controlled registration schedule, не proof
   произвольного registration gap. Parent не ждёт IPC под reaper mutex.
5. Child выполняет единственный fixed exec. Stage1 посылает READY1 и ждёт EXIT.
   R в исходном deadline получает NOTE_EXEC и необратимо фиксирует exec_seen.
   Повторное чтение/EV_CLEAR не очищает application latch. Не считать число
   events числом exec; coalescing допускается.
6. R заново получает current audit observation, сравнивает same PID и observed
   version inequality с pre-exec observation. CHILD_OTHER_BUILD проверяет
   exact B
   и отвергает A; CHILD_SAME_BUILD валидирует exact A для A-copy. Это observations
   одного controlled exec, не общий execution identity proof.
7. R отправляет один EXIT. Child stage1 нормально завершает работу. R читает exit
   двумя waitid(WEXITED|WNOHANG|WNOWAIT): оба результата должны указывать того же
   child и normal exit0. Это наблюдение waitability без reap.
8. R закрывает identity lookups/leases, выполняет ровно один final waitpid(child).
   Затем record Reaped, никакого PID/security lookup более. Контрольный wait*
   может подтвердить ECHILD только как закрытие собственного record, не alive.

Pipe messages здесь — **test control**, не authenticated lifecycle evidence
production adapter. Их нельзя использовать для закрытия B-BOOT/sender proof.
Kernel audit read и code checks делаются отдельно. Смена/исчезновение child,
неполный output, ECHILD до final reap, missing event или wrong build — failed.
Две успешные observations не устанавливают универсальную NOTE_EXEC stickiness,
exec-in-progress ordering, no-loss или 32-bit no-ABA гарантию.

## Watchdog и cleanup

Runtime batch запускает external harness как один own process group/session с R
как leader. Supervisor удерживает unreaped R handle до завершения всех group
cleanup signals. Он не poll/wait/context-close R до этого; PID leader остаётся
pinned. Fixture inherits только этот own session/group и не выходит из него.

Нормальные deadlines: SELF ≤5s, каждый child case ≤8s; batch ≤25s. Все native
ожидания Mach/kevent/control используют remaining monotonic time. Security calls
могут задержаться в ОС; in-process deadline не объявляется способным прервать
любой native call. Compiler/sign commands имеют отдельные outer timeouts ≤30s
каждая; их результаты не входят в runtime batch success.

Outer runtime watchdog: 30s. При превышении supervisor помечает batch failed,
посылает SIGTERM **своему ещё pinned own process group**, через 2s SIGKILL тому
же group без poll/wait R; лишь затем reaps R. ESRCH фиксируется как отсутствие
доступной group, не как доказательство child reap. Ни одного сигнала по child PID
после reap/потери ownership. Нет killall/pkill, поиска по имени или сигналов
процессу вне созданной private session. Нормальный parent cleanup сначала
останавливает протокол, завершает только owned blocked console child, затем reap.

Если родитель завершён watchdog до child-reap receipt, результат
cleanup_unknown, а не «все child reaped». Supervisor не может waitpid внука и
не объявляет ОС cleanup мгновенно доказанным. Процесс/ОС могут не завершиться
за ограниченное время: bounded native close не обещается. При такой ошибке
исследование останавливается; следующие child cases не стартуют. Отдельная
ручная диагностика нужна только если есть конкретный оставшийся unknown.

Normal acceptance требует children_spawned=2, children_reaped=2, active_children=0,
all_owned_rights_closed=true и cleanup_unknown=false. На каждом partial failure
R использует own bound record, не теряет PID при allocation/mint ошибке и не
повторяет spawn/exec. Release/close с неизвестным результатом не retry вслепую.
SIGCHLD disposition и child ownership проверяются в isolated R, не меняются
глобально в пользовательском Python/IDE процессе.

## Строгий итоговый receipt

Harness формирует свежий immutable JSON result, exact fields, extra запрещены.
Нет raw native stdout passthrough. Native R выводит максимум1024 bytes JSON,
одна строка, stderr пустой при success. Слишком длинный/неполный/неизвестный JSON
считается failed; не дополняется ожидаемыми значениями. Все counters exact int,
в указанных диапазонах; bool не int. Status/closed reason — exact finite enums.

```text
schema_version: int == 1
stage: compile_only | build_sign | runtime_observations
status: passed | failed | unavailable
reason: none | input | toolchain | signing | api | identity | event
        | deadline | protocol | ownership | cleanup_unknown
self_case_passed: bool
other_build_case_passed: bool
same_build_case_passed: bool
children_spawned: int 0..2
children_reaped: int 0..2
active_children: int 0..1
intentional_execs: int 0..2
all_owned_rights_closed: bool
cleanup_unknown: bool
native_bridge_proof: bool == false
```

Compile/build стадия имеет child/exec counters0 и runtime case bool=false; passed
относится только к названной стадии. Runtime passed требует все3 case bool=true,
счётчики spawn/reap/exec=2/2/2, active_children=0, rightsclosed=true,
cleanup_unknown=false и reason=none. Failed или
unavailable никогда не получает native_bridge_proof=true. Счётчики не
подделываются для expected shape; неизвестное cleanup честно отражается.
SDK/compiler/kernel version metadata хранится отдельным bounded harness receipt
без host identifiers. Raw code identities/token values в artifact не сохраняются.

## AC → validation

| AC | Проверка |
| --- | --- |
| P-01 | Root+independent accepted spec commit до кода; отдельная команда перед любым probe code/runtime |
| P-02 | Compile-only C0 не исполняет бинарник; build/sign и runtime receipts различаются |
| P-03 | Собственные artifacts, same ID/version different code rejected, exact copy accepted штатной API |
| P-04 | Self-message ровно1, kernel trailer boundary/type/count checked, payload token не evidence |
| P-05 | Security self+audit guest validation, no network/DoNotValidate fallback, error не success |
| P-06 | Два child последовательно, one exec per case, no grandchildren/arbitrary commands |
| P-07 | Registration до GO; NOTE_EXEC latches, same/different-build observations отдельно |
| P-08 | WNOWAIT twice, final reap once, no lookups after Reaped, ECHILD/refusal не alive |
| P-09 | Watchdog independent от fake time; own pinned group cleanup; timeout не fake cleanup proof |
| P-10 | Fault fakes: short frame, unavailable API, allocation/release/registration failure, no double cleanup |
| P-11 | Installed-package fake subprocess, unit boundaries/types/disclosure до настоящего runtime |
| P-12 | Exact-HEAD quality/review; реальные own-console results отдельно от универсальных B gates |

Порядок: этот spec commit → root+independent review → отдельная команда на probe
implementation → deterministic fake RED/implementation/static checks → отдельная
команда на native compile/build/runtime observations. При необходимости root может
разрешить только C0. До этого никаких новых native sources, signing или child.

## Источники и открытые вопросы

- [Основной ADR][adr] — logical copy scope, открытые native gates.
- [Mach public message.h][mach] — audit token/trailer declarations.
- [Apple kqueue][kqueue] — registration/filter aggregation/NOTE_EXEC.
- [Apple wait][wait], [signal][signal] — child ownership и auto-reap exceptions.
- [Security dynamic check][valid], [exact requirements][req].
- [Python subprocess][popen] — poll/wait/context cleanup side effects.

Установленные SDK declarations отдельно подтверждают kSecCSNoNetworkAccess,
waitid/WNOWAIT, NOTE_EXEC и Mach audit trailer. Их наличие не закрывает B-EXEC.
Открыты: exact supported OS profile для observer ordering; полноценный sender
bootstrap production adapter; universal execution binding/ABA; resource-set
семантика exact build. Probes ограничены executable identity собственных
console artifacts и не объявляют проверку Cocoa bundle resource identity.

[adr]: owned-fixture-launch.md
[mach]: https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/message.h
[kqueue]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/kqueue.2.html
[wait]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/wait.2.html
[signal]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man3/signal.3.html
[valid]: https://developer.apple.com/documentation/security/seccodecheckvalidity(_:_:_:)
[req]: https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements/
[popen]: https://docs.python.org/3.12/library/subprocess.html#subprocess.Popen
