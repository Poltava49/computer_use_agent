# Явный допуск к native dispatch

Проект для [issue #53](https://github.com/Poltava49/computer_use_agent/issues/53).
База: main `b7d3f234c3facf422e75585ea1b74fb9979e528a`.
Статус: **принято root и независимым reviewer до кода**.
Принятый HEAD: `2e609bea578a67768a42dd58f311552fd47a6d13`.
Реализация этого этапа остаётся fake-only; real native factory не проверяется.
Сохраняются [ядро запуска](application-launch-core.md), [ядро текста](text-edit-core.md),
публичные DTO и полные таблицы 14/15 исходов. Checkbox/window код не меняется.

## Цель и границы

Python entry writer/launcher больше не считается фактической отправкой:
после него возможны очередь потока AX или очередь AppKit helper. Между входом
и действием требуется явный одноразовый final claim с текущим допуском.

Этап содержит только private типы, переходы обоих ядер и fake/thread/subprocess
проверки. Нет AX, AppKit, GUI, модели, observer, clipboard и файловых инструментов.
Native [#49](https://github.com/Poltava49/computer_use_agent/issues/49) и
[#50](https://github.com/Poltava49/computer_use_agent/issues/50) остаются заблокированы
до принятия и проверки этого amendment. CFString codec не получает права записи.

## Выбор authority: final claim на owner loop

Единственный источник native-разрешения — **LoopOwnedAuthority** доверенного
владельца сеанса. Он создаёт отдельную запись и permit для одного принятого
запроса. Запись связывает subject, исходные сроки, текущую lease generation,
latched stop и единственный claim. Client/MCP не создаёт authority или grant.

У authority есть явные owner-команды `revoke(lease)` и `stop(permit, reason)`.
Revocation увеличивает generation и навсегда инвалидирует старую lease;
последующее allowed=true её не оживляет. Латч stop нельзя очистить Event.clear.
Native worker получает только permit с узкими методами, а не authority owner API.

App lease создаётся из доверенной prepare выбранного asset. Text lease создаётся
только после принятия точного LocalApproval grant, уже проверенного ядром.
Новая lease не получается из копии allowed/valid bool или клиентского receipt.
Generation хранится в owner registry; immutable OwnerLease старого поколения
после revoke остаётся недействительной. Новая generation требует нового явного
owner mint. Владелец передаёт своей UI/CLI только owner control handle,
отдельный от MCP.
Source policy/grant revision — эти typed owner-команды; не inferred revision
по сравнению двух bool. В этом этапе команды проверяются fake owner.

Одновременно **в final claim заново вызываются исходные** `Policy.allowed()`
и, для текста, `LocalApproval.valid(exact_grant)`. Оба вызываются только на
owner event loop, как в существующих ядрах. Generic ports и generic Clock
не обязаны быть thread-safe. Их не копируют как live bool в worker и не вызывают
из native thread. False/revoked/исключение не заменяется старым положительным
результатом. Для app исключение policy даёт denied, для text — unsupported,
как в существующих правилах обработки; false grant/policy даёт denied.

Непубликуемое внешнее изменение generic bool не становится событием само:
final claim видит его актуальное значение при вызове, а явный owner revoke
непосредственно закрывает свои leases/permits. После claim возможна гонка
с новым отзывом; мгновенный distributed revoke не обещается. Не добавляется
requires «все старые policy/approval implementations должны уведомлять worker».
Их прежние live checks сохраняются. Нативный owner использует явный revoke API.

Синхронный участок owner claim не содержит await: fresh guards, проверка subject,
затем короткая общая lock и переход OPEN→CLAIMED. Owner revoke и claim выполняются
последовательно на одном loop. Thread-safe lock защищает только ledger/stop,
не удерживается при чтении generic ports, native preflight, ожидании IPC или ОС.
При reentrant owner revoke во время callback перед commit перепроверяется generation.

## Точные private типы

Типы frozen и strict, без coercion. Содержимое исключено из repr, ошибок и логов.
Ошибки формы — ValueError с фиксированным текстом без входов. Subject comparison
использует owner-minted token identity и точные строки, без нормализации.

| Тип | Поля и смысл |
| --- | --- |
| OwnerLease | owner token, subject token, generation: exact nonnegative int; создаёт и отзывает только authority |
| AppSubject | asset: exact AssetIdentity, subject token; один выбранный asset |
| TextSubject | identity: exact TextIdentity, baseline, desired, exact TextGrant, plan token, subject token; прежние scalar/UTF-8 bounds сохраняются |
| PermitRecord | owner/lease/subject, request token, исходные deadline/expiry, stop-latch, phase, generation; в памяти authority |
| AppAuthoritySource | один owner loop и исходные exact references LaunchPolicy, LaunchClock; привязка неизменна |
| TextAuthoritySource | один owner loop и исходные exact references TextPolicy, LocalApproval, Clock; привязка неизменна |
| StopSource | owner loop, original Event либо None, необратимые consumed-event/task-cancel latches одного accepted request |
| DispatchPermit[S] | непрозрачный фасад одного PermitRecord, отдельный на запрос, без constructor из DTO |
| DispatchTicket | request/adapter ticket tokens; связывает одну queue-ready попытку с permit, не является разрешением |
| AppReady | exact ticket, reading: ApplicationReading либо None; helper registry generation приватна |
| TextReady | exact ticket, info: TextTargetInfo, reading: TextReading либо None; fresh evidence одной выбранной цели |
| DispatchGrant[S] | owner-minted одноразовый claim receipt, exact permit/subject/ticket/generation и исходные сроки |
| DispatchDenied[S] | owner-minted receipt закрытого unclaimed permit, exact permit/subject/ticket/generation и закрытый reason |
| StopReceipt | exact permit/owner/generation и authoritative phase только STOPPED либо CLAIMED; не разрешает dispatch |
| StopUnavailable / ReadStateUnavailable | фиксированный reason unavailable; отсутствие authoritative proof, не ledger phase и не denial receipt |
| NativeStatus | thread-safe snapshot phase, latched stop и generation только этого permit; не копия live policy/approval |
| NativeInstant | exact domain token, epoch token, ticks: exact int в диапазоне 0…2**63-1; bool запрещён |
| NativeDeadlines | request и expiry: NativeInstant одного domain/epoch; исходные абсолютные сроки |
| DomainUnavailable | фиксированный reason unavailable, без входов |
| ClockBridge | trusted adapter, привязанный к исходному owner Clock по object identity; native domain/epoch и проверенное отображение сроков |

AppReady.reading=None означает unsupported. Полное reading должно содержать
точный выбранный asset; иной asset даёт target_changed. Любой instance!=None
в final queue даёт target_changed, включая незавершённый или terminated instance:
поздняя ready-ветка не превращается в already_running и не запускает копию.

TextReady.info проверяется до capture. При защищённой/неподдерживаемой metadata
reading отсутствует и authority отказывает unsupported. При usable metadata
полное bounded reading обязательно; его info согласовано с отдельным info по
точным значениям metadata и выбранной TextIdentity, а не по identity Python
wrapper. Несогласованное evidence не допускает claim. Запрещены prefix, truncate
и замена ошибки пустой строкой. Baseline/desired не выходят в MCP.

Производитель grant/denial — authority. Kernel принимает только точный receipt,
связанный с его ledger; worker не может назначить phase, approved или dispatch.
Внутренние control tokens не заменяются client launch_id/plan_id. Python private
объекты — граница trusted code, а не защита от произвольного вредоносного кода
внутри того же процесса; MCP не получает доступ к этим объектам.

## Уточнение trusted owner control и доказательства закрытия

Session.owner_control возвращает owner-only OwnerControl текущего принятого
запроса. OwnerControl.current_request() возвращает bound RequestControl либо None,
если permit ещё не создан. RequestControl.revoke() и RequestControl.stop(reason)
используют сохранённые exact lease/permit; UI не читает private Session fields
и не передаёт client ID. Handle старого запроса действует только на старый запрос,
включая его retiring worker; новый запрос не подменяет его bound references.
Новый accepted request получает отдельный control handle. MCP этих handles не видит.

StopReceipt принимается как not_sent proof только после проверки exact объекта,
созданного ledger этого permit, owner/generation binding и authoritative phase
STOPPED. Совпадения типа или полей недостаточно. Foreign или сконструированный
receipt без actual seal не доказывает отсутствие claim: unknown/pending,
без retry. То же правило действует для receipt, возвращённого control seam.
DispatchDenied отдельно требует собственного ledger receipt закрытого unclaimed
permit. Очередной claim после ложного receipt не превращает terminal в not_sent.

Явные owner stop/revoke являются живым источником разрешения. Финальные guards
обоих ядер читают их latched state/generation до terminal commit, даже если generic
policy/approval всё ещё true. До claim это прежний closed not_sent reason;
после claim cancelled даёт cancelled/unknown, остальные принятые owner stops —
mismatch/unknown либо timeout/unknown по прежним приоритетам и таблицам DTO.
Независимый verifier не отменяет принятый stop. После terminal commit его
исторический результат не переписывается. Технический seal завершённого permit
для запрета late claim не является новым owner revoke готового результата.

Дополнительные regressions AC-02/06/08: UI получает current RequestControl без
private reads; stale handle не отзывает следующий запрос; owner stop/revoke после
claim перед ACK/verification не даёт verified success; forged/foreign StopReceipt
без actual seal плюс queued late claim никогда не даёт not_sent proof.

## Сигнатуры и completion

```text
LoopOwnedAuthority(source: AppAuthoritySource | TextAuthoritySource)
OwnerControl.mint_app_lease(subject: AppSubject) -> OwnerLease
OwnerControl.mint_text_lease(subject: TextSubject) -> OwnerLease
OwnerControl.mint_permit(subject, lease, request_deadline, expiry, stop: StopSource)
    -> DispatchPermit[S]

ApplicationLauncher.launch(
    subject: AppSubject, permit: DispatchPermit[AppSubject]
) -> await LaunchAccepted | LaunchRejected | DispatchDenied[AppSubject]

TextWriter.write(
    subject: TextSubject, permit: DispatchPermit[TextSubject]
) -> await bool | DispatchDenied[TextSubject]

DispatchPermit.claim(ready: AppReady | TextReady)
    -> await DispatchGrant[S] | DispatchDenied[S]
DispatchPermit.wait_stopped() -> await None
DispatchPermit.stop_unclaimed(reason) -> StopReceipt | StopUnavailable
DispatchPermit.native_status(grant: DispatchGrant[S])
    -> NativeStatus | ReadStateUnavailable

OwnerControl.revoke(lease: OwnerLease) -> None
OwnerControl.stop(permit: DispatchPermit[S], reason) -> StopReceipt | StopUnavailable

ClockBridge.translate_owner_deadlines(request_deadline, expiry)
    -> NativeDeadlines | DomainUnavailable
ClockBridge.native_now() -> NativeInstant | DomainUnavailable
```

Source создаётся явно из уже привязанных Session ports. Mint выполняет только
доверенный Session owner в существующей принятой prepare/apply/launch ветке;
он повторно проверяет соответствие lease, subject и source. Worker не получает
OwnerControl, source ports или mint методы. Deadline/expiry берутся из текущих
private request/offer/plan, не из новых аргументов клиента. Source привязан к
одному owner loop и исходным конкретным объектам policy/approval/clock; mint
не принимает замену source или этих references. ClockBridge связан с тем же
объектом Clock, а не только с совпавшим численным показанием.

StopSource создаётся при принятии запроса и принадлежит тому же owner loop.
На нём owner регистрирует ожидание original Event и читает Event.is_set;
завершённое ожидание необратимо фиксирует consumed-event latch. Принятая
Task.cancel фиксирует отдельный latch. Event.clear не сбрасывает ни один latch.
Pulse set→clear до регистрации/потребления ожидания не обещается обнаружить;
уже потреблённая отмена теряться не может. Worker читает только thread-safe
status permit; original Event и asyncio Task ему не передаются.

Сигнатуры обязательны для обоих mutator ports и всех их fake adapters.
Нет необязательного permit, legacy fallback, ContextVar, globals, singleton,
чтения private Session fields или writer с неявным бесконечным разрешением.
Text desired передаётся только внутри exact TextSubject, без второй копии args.
App LaunchAccepted остаётся только instance hint; Text bool True — только ACK.
False/LaunchRejected сохраняют гарантию отказа без применения после claim.

`claim` планируется на owner loop. Native thread использует явный bridge через
`asyncio.run_coroutine_threadsafe` и получает concurrent Future; owner loop
никогда не блокируется на её result или на join worker. IPC adapter читает READY
на owner loop и вызывает тот же claim. См. [Python threading handoff](https://docs.python.org/3/library/asyncio-dev.html#concurrency-and-multithreading).

Allowlist DispatchDenied.reason:

| Сценарий | Причины до claim |
| --- | --- |
| App | cancelled, denied, budget, stale, target_changed, unsupported |
| Text | cancelled, denied, budget, stale, target_changed, unsupported, content_changed |

Busy/pending_review и неверные public references по-прежнему проверяются admission
ядра до mutator. Структурный foreign/malformed ready не разрешает dispatch;
unclaimed permit закрывается с unsupported. Наблюдённая иная цель даёт
target_changed; изменившийся текст даёт content_changed. Причины не расширяют DTO.

Completion **не является источником dispatch truth**. Ядро сверяет ledger:

| Ledger/proof | Completion | Итог |
| --- | --- | --- |
| OPEN→STOPPED атомарно либо собственный DispatchDenied | Доказан unclaimed отказ | reason/not_sent из allowlist; принятая отмена имеет приоритет |
| OPEN и неожиданный ACK/ошибка формы | Сначала atomic close | Если закрытие доказало unclaimed — unsupported/not_sent; успех и rejected запрещены |
| CLAIMED | Валидный LaunchAccepted либо exact True | Только затем отдельный verifier; ACK сам не успех |
| CLAIMED | Валидный LaunchRejected либо exact False | rejected/not_applied при действительной гарантии; отмена всё равно выигрывает |
| CLAIMED | Foreign DispatchDenied, malformed ACK, ошибка, потеря ответа | mismatch/unknown либо timeout/cancelled/unknown по приоритету |
| Phase не установлен достоверно или atomic close не подтверждён | Любой неподтверждённый ответ | mismatch/unknown, pending; not_sent/rejected запрещены |

Значения 0/1 вместо bool отвергаются. DispatchDenied после claim никогда не
превращает результат в not_sent. Даже совпавшее независимое состояние не делает
некорректный unclaimed ACK успешной попыткой записи/запуска.

## Переходы, отмена и потерянный claim response

Ledger имеет фазы OPEN, STOPPED и CLAIMED. Final claim успешен максимум один раз.
После STOPPED claim невозможен. Повторный/чужой ticket не выдаёт нового grant.
После CLAIMED повторный claim не выдаёт denial proof отсутствия эффекта.

Создание worker/READY/request claim — reservation, а не отправка. До claim отмена,
TTL или budget атомарно закрывают OPEN→STOPPED и дают not_sent. Latched consumed
Event и task.cancel имеют прежний приоритет; Event.clear не отменяет stop.
Retiring worker удерживает busy до завершения и drain даже после not_sent.
Новая операция не начинает второй queue/claim поверх retiring worker.

**Контрпример timeout handoff:** worker отправил claim в owner queue; его ожидание
истекло, но callback owner ещё не выполнялся. Просто отменить Future и вернуть
not_sent нельзя: поздний callback мог бы выдать grant. Поэтому любой abandon
сначала вызывает stop_unclaimed под общей lock. Если OPEN, он навсегда ставит
STOPPED и получает owner-bound StopReceipt; queued callback позднее откажет.
Если CLAIMED уже выиграл, receipt говорит claimed: исход unknown с 0–1 попыткой.
Отмена Future не меняет этот порядок и сама не доказывает not_sent.

StopReceipt не разрешает действие; его узкая thread-safe операция может только
запретить будущий claim или сообщить, что claim уже состоялся. Native thread
не получает право grant/mint/regrant/revoke чужих leases. Пока authoritative
close/readstate не завершён, завершать запрос как not_sent запрещено.
StopUnavailable/ReadStateUnavailable дают unknown/pending с прежним приоритетом
cancel/timeout/mismatch; они не добавляют UNDECIDED в ledger и не разрешают
повтор. Только authoritative STOPPED доказывает отсутствие claim.

После claim worker не повторяет действие при исключении, EOF, позднем ACK или
неопределённости. Historical terminal остаётся неизменным. Неизвестный эффект
хранится как pending; прежняя read-only reconciliation и fresh explicit request
сохраняются. Drain ждёт и извлекает ошибки без повторов и без снятия pending.
Поздний protocol violation не объявляется успехом и блокирует повторное действие;
исторический terminal не переписывается.

## Финальные проверки двух сценариев

AppReady принимается только для того же asset/request/ticket. Новая running
candidate в dispatch queue — target_changed, без fallback или запуска копии.
Owner claim заново проверяет permission, stop, budget, TTL и свежую asset evidence.
После grant helper ещё раз проверяет свои asset/stop/deadline непосредственно
перед OS-open. Это не связывает URL с inode атомарно. Wrong/unsupported asset
после claim не становится доказанным not_sent. Callback hint проверяется прежним
отдельным verifier точного NSRunningApplication instance; missing hint не угадывается.

TextReady имеет точную identity, usable metadata и свежий baseline. Проверяются
role/subrole/protection/enabled/writable/plain-text semantics перед capture.
Owner final claim сначала требует current==approved baseline; current==desired
не обходит content_changed. Точные Unicode строки не нормализуются.
После grant native worker повторно проверяет локальные metadata/identity/baseline
и control/time непосредственно перед setter. Если отказ уже после claim,
публичный outcome не маскирует это как preclaim content_changed/not_sent.
Read/claim/set не являются CAS: concurrent edit после проверки может быть
перезаписан. Нет нового requires «пользователь не редактирует».

Прежние already_running/already_set ветки не входят в mutator и не делают claim.
Они по-прежнему требуют независимого чтения, неизменного baseline для текста
и действующих live guards. Новые permit не дают права читать другой объект.

## Два native профиля и clock domains

**AX thread profile:** worker проходит очередь/lock, выполняет fresh native
preflight и передаёт TextReady через явный owner-loop handoff. После grant
native local guard читает только thread-safe control record и согласованные
native часы; он не вызывает generic policy/approval/Clock. Между локальным
финальным guard и setter нет новой очереди/await. Thread preemption всё же
возможен; после claim это claimed uncertainty, а не обещание атомарного revoke.

**Порядок locks и close:** native worker не удерживает selection lock или permit
lock, пока ждёт owner Future/IPC. Fresh preflight читает под selection lock,
затем освобождает её до handoff. После grant worker заново получает selection
lock и перепроверяет identity/metadata/baseline/time перед действием. Эта пауза
не скрывается как CAS. Broker использует только owner ports и короткую permit
lock; он не требует native selection lock от worker. Generic callback остаётся
на прежнем owner loop, даже если его собственная реализация использует lock:
worker не ждёт claim, удерживая ту же lock. Иначе получился бы deadlock.

Close сначала nonblocking seal/revoke authority, затем async shield-drain;
удерживаемые native references освобождаются только после worker. Owner loop
не делает синхронный join потока. Невозможность bounded OS close не заменяется
таймером, который объявляет отсутствие эффекта. Read/drain не повторяют действие.

**AppKit IPC profile:** READY связан с helper session/request/ticket. Owner claim
выдаёт ограниченный grant, helper проверяет его на main run loop после своей
очереди. Stop/revoke имеют адресный control channel, не ждут completion handler.
Grant уже может обогнать revoke в другом процессе: мгновенного distributed stop
нет. Потеря связи после claim — unknown независимо от числа реальных OS attempts.

Clock generic core остаётся injectable и читается только owner loop. При mint
permit сохраняет исходные request deadline и offer/plan expiry, не now+5/10
после READY. Apply text не добавляет human-approval pause в новый machine budget.
Owner claim проверяет now>=deadline и now>=expiry после очереди и fresh callbacks.
Ожидания используют remaining time; queue/handoff не создают новый полный срок.

Для native local timecheck нужен явный **ClockBridge**, принадлежащий trusted
adapter. NativeInstant содержит непрозрачные exact domain/epoch tokens и exact
int ticks 0…2**63-1. NativeDeadlines содержит два instant одного domain/epoch.
NativeStatus/grant связывает эту пару с exact permit; foreign domain/epoch,
неизвестный token, bool, отрицательные ticks и overflow отвергаются до claim.
NaN/inf и неподдержанные owner сроки дают DomainUnavailable, без coercion.

Bridge связан с исходным Clock по object identity. Его операция
translate_owner_deadlines получает исходные абсолютные owner deadline/expiry,
возвращает immutable NativeDeadlines либо DomainUnavailable. native_now читает
только конкретные native часы и возвращает NativeInstant либо DomainUnavailable;
generic Clock callback из thread не вызывается. Сравнение допускается только
в одном domain/epoch; now>=request либо now>=expiry запрещает действие.

Связь часов — обязанность проверенного trusted adapter, а не runtime-доказательство
произвольной supplied converter function. Округление допускается только к более
раннему сроку. Перенос не может продлить ни исходный request deadline, ни expiry.
Получение grant/READY позже срока не создаёт новый remaining TTL/5s бюджет.
Произвольный float Clock нельзя сравнивать с helper monotonic ns. Без проверенного
bridge native profile отказывает unsupported до claim.

В #53 отдельный deterministic TestClockBridge задаёт фиксированную integer tick
связь с TestClock и exact domain/epoch tokens. Проверяются чужой Clock object,
разные domain/epoch, неизвестные tokens, bool/NaN/inf/overflow и converter,
продлевающий исходный срок: каждый случай закрывается до claim. Это тестовый
adapter с известной связью, а не одобрение любого пользовательского converter.
Настоящий concrete macOS factory/mapping входит в #49/#50 и здесь не объявляется
проверенным. Pure loop-only fake ports продолжают работать с прежним generic
Clock; его thread-safety и native epoch не становятся requires этих ядер.
Owner-only cutoff без bridge не обещает remote deadline guard и не допускается
как готовый native adapter.

## Уточнение распознанного clock domain

ClockBridge явно предоставляет recognized_domain_token и recognized_epoch_token
проверенного trusted adapter. При создании NativeProfile эти exact object
references один раз захватываются в frozen profile; caller не может заменить
их отдельными аргументами или обновить после bind. Нет глобального реестра.
При claim оба NativeDeadlines instant и native_now должны принадлежать этому
захваченному domain/epoch. Взаимного совпадения трёх новых неизвестных tokens
недостаточно: согласованная foreign pair тоже даёт unsupported до claim.
Смена epoch требует нового явного profile bind проверенного adapter.

Это runtime-проверка recognition и устойчивой привязки, не доказательство
корректности tick conversion. Связь сроков по-прежнему обязанность проверенного
trusted adapter/TestClockBridge; real native factory остаётся вне #53.
Прежние требования generic Clock/Policy/Approval не усиливаются. AC-04 дополнен
тестами согласованной foreign pair для now и обоих deadlines, mutable bridge
pair после profile bind и запретом передать captured tokens через constructor.

## AC и детерминированные проверки

Каждый gate проверяет ledger, точный public result, attempts и retiring/pending.
На актуальной main воспроизводятся все прежние тесты, AC и таблицы #47/#48.
Тесты threads используют настоящие threading gates и управляемые часы; временные
задержки не создаются sleep. Внешний real-time watchdog ограничивает зависание
регрессии независимо от fake clock; subprocess имеет отдельный timeout.

| AC | Проверки |
| --- | --- |
| AC-01: owner mint/exact subject | T01: чужой owner/subject/ticket/lease/grant, подмена baseline/desired, попытка approved/dispatch от клиента; OSattempts0 |
| AC-02: authority live и revoke source | T02: generic callbacks исполняются на owner thread; реальные thread IDs проверены; late policy/approval false и explicit generation revoke отклоняют claim; true не оживляет старую lease |
| AC-03: stop/claim linearization | T03: Event set→consumed→clear и task.cancel до claim; STOPPED vs CLAIMED race обе очередности; retiring busy; одна победа claim, duplicate не создаёт второй attempt |
| AC-04: budget/TTL/domain | T04: actual-thread backlog и IPC READY gate пересекают deadline/expiry ровно на границе; admission/handoff charge входит в старый бюджет; foreign Clock object, unknown/different domain/epoch, bool/NaN/inf/overflow и extending conversion не проходят; задержанный grant не обновляет срок |
| AC-05: App и Text evidence | T05: AppReady None/иной asset/любой instance; TextReady usable требует согласованный полный reading без требования wrapper identity; secure/readonly/unsupported metadata не читает baseline; foreign identity/current!=baseline даже при current==desired => no claim; после claim mismatch не становится not_sent |
| AC-06: completions/proofs | T06: собственный/чужой DispatchDenied, True/False и 0/1, ACK без claim, claimed malformed response, потеря claim response и StopUnavailable/ReadStateUnavailable без подмены ledger phase; только closed unclaimed receipt даёт not_sent |
| AC-07: исходные инварианты | T07: прежние 14/15 outcomes, one-shot, independent proof, cancelled priority, content_changed прежде already_set, unknown/pending/read-only reconcile и новый явный запрос |
| AC-08: abandon и lifecycle | T08: selection lock освобождена до handoff; legacy owner callback с той же lock не deadlock; close seal→async drain→release; owner claim callback задержан до worker timeout; atomic close выигрывает => late callback не grant; обратный порядок => unknown0/1; cancel/timeout late worker+drain не повторяет action и terminal |
| AC-09: граница процесса и данных | T09: установленный пакет с python -I вне source tree, fake thread и fake helper, safe repr/errors без secret markers; queues/read buffers bounded, без GUI/native/model |
| AC-10: приёмка | T10: make check, независимое ревью и quality exact HEAD; только после этого #49/#50 могут ссылаться на реализованный permit |

## Приёмка проекта спецификации

До кода root и независимый reviewer должны принять: owner-loop authority,
owner revoke source, обязательные signatures/completion allowlist, atomic
stop/readstate при потерянном handoff, два clock profiles и сохранение старых AC.
Этот документ не является native security proof, CAS, атомарным URL launch
или разрешением на живые приложения. Новые native гарантии не выводятся
из успешных fake/thread tests.
