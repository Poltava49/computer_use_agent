# Ядро подтверждённой замены текста — issue #48

Статус: спецификация принята root и независимым ревью; AC-03 и AC-09
issue #48 обновлены до реализации. Временные и ресурсные границы приняты.
База: контракты #42, commit `cea5e10`. Существующие bool/window схемы и движок
`Session` не меняются.

## Цель и границы

Отдельный переносимый `TextSession` работает с одной удерживаемой целью.
В этом этапе все порты тестовые. Нет AX/native, MCP, GUI, моделей, clipboard,
глобальной клавиатуры и собственных файловых инструментов. Ядро не принимает
имя приложения, путь, PID, координаты, имя поля или клиентский native handle.
Оно не ищет замену потерянному элементу.

Поддерживается одна операция: полная замена текста. Desired text подчиняется
`TextProposal`: точный `str`, до 4096 scalar values и 16384 байтов UTF-8;
пустая строка допустима. Нет trim, Unicode-нормализации или преобразования
переносов. Граница proposal не становится ограничением текущего поля:
baseline длиной 4097 символов разрешён. Для приватного чтения предлагается
отдельная явная граница ниже; она требует принятия до кода.

## Решение до кода: человек и временные границы

Буквальное ограничение всего `prepare` пятью секундами конфликтует с локальным
чтением и подтверждением до 4096 символов. Контрпример: человек подтверждает
на шестой секунде неизменный текст. Это допустимая задача, но общий deadline 5s
уже истёк. Нельзя объявить её успешной через requires «подтверждать быстро».

Принятое уточнение AC-03 issue #48:

1. `observe` и `apply` имеют общий бюджет вызова 5 секунд каждый.
2. `prepare` имеет суммарный бюджет машинной работы 5 секунд. Время ожидания
   локального решения исключается из этого бюджета, но не из проверок отзыва.
   До и после ожидания остаток машинного бюджета один: он не перезапускается.
3. Локальная approval phase имеет отдельный явный предел 300 секунд.
   Это конечное UX-ограничение, не обещание, что пользователь обязан успеть.
   По истечении получается `budget`, без плана и без записи. Пользователь
   может начать новую подготовку с нового наблюдения.
4. Snapshot TTL 10 секунд проверяется при admission `prepare`. Валидный
   snapshot атомарно потребляется. Его TTL больше не ограничивает человеческую
   фазу. После подтверждения всё равно требуется свежее чтение baseline.
5. Plan TTL 10 секунд начинается при выдаче плана **после** подтверждения
   и повторного чтения. `PreparedTextPlan.ttl_ms=10000` обозначает полный срок
   с момента выдачи, а не остаток прежнего snapshot или approval deadline.

Пределы выше приняты до реализации. Их нельзя изменять ради прохождения тестов.

Для `prepare` время `started` фиксируется при admission. До человеческой фазы
`machine_elapsed = now - started`. `approval_started` фиксируется однократно
непосредственно перед ожиданием approval. `approval_finished` фиксируется
однократно при завершении этого ожидания, включая отказ, timeout и отмену.
После фазы `machine_elapsed = (approval_started - started) +
(now - approval_finished)`. На точной границе `machine_elapsed >= 5` бюджет
истёк. Ни повторного вычитания human wait, ни сброса started, ни нового бюджета
после approval нет. Human deadline равен `approval_started + 300`.

Все интервалы используют внедряемые монотонные часы. Равенство
`now >= deadline` означает истечение. Системные async ожидания дополнительно
ограничены реальным timeout. После каждого await часы и допуски проверяются
повторно. Уже истёкший бюджет нельзя восстановить поздним успешным ответом.

В человеческой фазе ожидание решения состязается с `cancelled.wait()`.
При отмене ядро просыпается сразу после доставки Event, инвалидирует nonce
и публикует `cancelled/not_sent`; оно не ждёт 300 секунд или возврата approval.
Одновременное завершение approval и отмены разрешается в пользу отмены.
Внешняя отмена задачи имеет тот же эффект. Поздний grant не возобновляет фазу.
Без отдельного асинхронного сигнала policy revocation обнаруживается при
возврате из await и перед действием; мгновенный детектор отзыва не обещается.

## Решение до кода: граница приватного acquisition

Принят отдельный ресурсный контракт: каждый baseline, prewrite read,
verifier read и reconciliation read ограничен 65536 Unicode scalar values
и 262144 байтами UTF-8. Это **новая явная граница**,
принятая в спецификации и AC issue #48 до реализации. Это не исправление
теста и не молчаливое усиление requires.

Baseline 4097 и baseline ровно 65536 scalar values разрешены, включая строку
из 65536 supplementary-plane символов на 262144 байта. Более длинное значение
даёт `unsupported` до dispatch; оно не передаётся в UI approval и наружу.
После dispatch oversized verifier даёт `mismatch/unknown`; oversized
reconciliation не снимает pending. Нельзя обрезать значение, сравнить префикс
или выдать усечённый текст за полный baseline. Length/hash не выводятся наружу.

Эти пределы ограничивают принятое ядром содержимое и локальную передачу
в approval. Они не доказывают жёсткий общий memory budget ОС. Для будущего
native порта отдельно нужны проверки длины CFString и ограничений выделения
до копирования/декодирования. Сам вызов получения AX/CF attribute может уже
создать объект полного размера в процессе ОС/приложения или bridge; данный
контракт не обещает предотвратить такое выделение. Native acquisition требует
собственной спецификации и проверок. В #48 проверяется fake boundary.

## Публичные методы и типы

```text
observe(cancelled) -> TextObservation | TextActionResult
prepare(proposal: TextProposal, cancelled) -> PreparedTextPlan | TextActionResult
apply(request: TextApplyRequest, cancelled) -> TextActionResult
```

Это внутренний интерфейс ядра, а не новый MCP. Все аргументы проверяются до
обращения к портам. Чужой тип запроса даёт постоянный `ValueError` без данных.

`TextObservation` — frozen strict dataclass с полями ровно `snapshot_id`,
`element_id`, `ttl_ms`, `role`. UUID — canonical lowercase UUIDv4; TTL — exact
int 10000; role — `text_field` или `text_area`. В нём нет текущего текста,
длины, label, title, baseline hash, diff и признаков содержимого.

`observe` и `prepare` возвращают `TextActionResult` только для отказа:
`verified=false`, `effect=not_sent`, status не `completed`. Нельзя вернуть
`confirmed`/`already_set` для обозначения успешно созданного snapshot или
receipt. Эти данные представлены отдельной веткой union. Receipt не approval
и не результат применения. В `prepare` нет ни одного вызова writer.

План выдаётся только после положительного локального решения и успешной
повторной проверки baseline. Decline, invalid grant или отозванный grant дают
`denied`; истечение времени — `budget`; отмена — `cancelled`; stale snapshot —
`stale`; смена baseline — `content_changed`. Исключения портов до записи дают
закрытый безопасный отказ `unsupported`, смена цели — `target_changed`.
Raw исключения и входные аргументы не прикрепляются к публичной ошибке.

## Приватные порты и доверие

Все структуры frozen, строго типизированы, хранятся только в памяти и имеют
безопасный repr. Текст и native identity не сериализуются и не логируются.

- `TargetProbe.inspect()` асинхронно возвращает metadata одной удерживаемой
  цели: приватный identity token, роль, enabled, writable, protected и
  supported. Токен сравнивается по identity; клиент его не создаёт.
- `TextReader.read(identity)` возвращает свежий exact baseline и metadata той
  же цели либо явный неподдерживаемый результат. Порт проверяет secure,
  plain-text семантику и цель **до** извлечения содержимого. Для protected,
  readonly, disabled и unsupported цели содержимое не возвращается.
- `TextVerifier.read(identity)` имеет тот же тип результата, но это отдельный
  независимо вызываемый порт. Он не использует baseline, ACK, кеш reader
  или содержимое самого плана как доказательство. Цель остаётся та же.
- `TextWriter.write(identity, desired_text)` получает exact удерживаемую цель
  и строку. Exact bool False допустим только при гарантии отсутствия эффекта.
  True — только ACK. Dispatch означает фактический вход в этот порт с правом
  начать эффект; создание coroutine/task не является dispatch. Перед входом
  worker выполняет final guards без следующего await между ними и входом
  в writer. Порт не откладывает отправку в скрытую незащищённую очередь.
  Неверный тип, исключение и потеря ответа после dispatch не доказывают
  отсутствие эффекта. Будущий порт с собственной очередью должен отдельно
  сохранить эти guards на своей фактической границе исполнения.
- `TextPolicy.allowed()` — синхронный актуальный допуск на чтение и запись.
  Отзыв не зависит от клиента или текста приложения.
- `LocalApproval.request(private_request)` асинхронно получает exact target,
  baseline, desired, session generation и уникальный приватный request nonce.
  Отказ возвращает явное отрицательное решение. Grant связывает те же значения
  без нормализации, nonce, session и разрешение **однократной** выдачи плана
  с TTL10s после повторной проверки. Клиент не может передать grant/approved.
- `LocalApproval.valid(grant)` проверяет актуальный отзыв синхронно; она
  обязательна после await и непосредственно перед dispatch. Одноразовая выдача
  плана и отзыв grant — разные состояния. После успешной выдачи grant нельзя
  использовать для второго плана, но `valid(grant)` остаётся True до отзыва:
  она не означает «grant ещё не использован». Подмена target, baseline,
  desired, nonce или generation в grant даёт `denied`.
- Clock и cancellation signal внедряются. Никаких sleep по реальному времени
  в unit-тестах. Локальное подтверждение в #48 представлено fake gates.

Private reading допускает exact scalar `str` без преобразований в пределах
отдельного acquisition bound. Неверный тип, surrogate и oversized значение
дают `unsupported` до dispatch; содержимое не переносится в ошибку.
Токен целевого объекта должен принадлежать session. Нельзя искать «такое же»
поле по label, индексу, desired text или текущему active window.

Локальный approval port доверенный, но его возврат проверяется на точное
соответствие request. Его будущий UI показывает baseline и desired целиком
в безопасном локальном представлении; эта задача UI не реализует.

## План, состояния и одноразовость

Private `SealedTextPlan` содержит plan UUID, identity, exact baseline,
exact desired, grant, generation и монотонный expires_at. Он создаётся только
ядром после local approval. Публичный receipt содержит только plan_id и TTL.

```text
idle -> observed -> preparing -> ready -> applying -> idle
                         |                  |
                         v                  v
                        idle              pending
                                            |
                               read-only reconciliation
                                            v
                                           idle
```

На session есть один admission lock и не более одного live snapshot/plan.
Конкурентный вызов не ждёт неограниченно и не запускает writer: `busy`.
При уже принятой отмене он возвращает `cancelled/not_sent`.

Новый допущенный `observe` гасит старые snapshot и неиспользованный план до
обращения к портам, даже если само наблюдение завершится отказом. Обычное наблюдение
получает только metadata; reconciliation ниже дополнительно читает приватное
состояние без его раскрытия. Оно проверяет доступ, роль и identity после await,
а затем выпускает новую пару UUID; срок начинается при публикации.

`prepare` потребляет совпадающую валидную пару snapshot/element при admission.
Чужой ID не гасит действительную пару. Повторный/истёкший snapshot даёт `stale`.
После чтения baseline создаётся приватный request подтверждения. До публикации
receipt после approval заново проверяются policy, identity, support, writable,
grant и exact baseline. Любое отличие baseline даёт `content_changed`, даже
если новый текст уже равен desired. В этом случае нужен новый snapshot и grant.

`apply` атомарно потребляет совпадающий plan до первого await. При свободном
admission без pending совпадающий plan потребляется раньше
проверки уже установленного cancellation Event. Такой вызов даёт
`cancelled/not_sent`; повтор с новым Event — `stale`, writer calls 0. Любой
исход допущенной попытки, включая cancel/denied/stale, не восстанавливает plan.
Busy, pending и чужой plan ID не потребляют другую действительную capability.
Чужой ID не потребляет другой live plan. Без pending повтор даёт `stale`.
При pending любой новый запрос записи получает `pending_review` до проверки
plan ID; после reconciliation старый plan всё равно даёт `stale`.
Истёкший plan гасится. Busy не создаёт второй попытки и не обходит pending.
При отзыве выбора session не принимает новый target автоматически.

## Применение и подтверждение

До записи заново проверяются policy, grant, plan TTL, deadline, отмена,
точная identity, supported plain-text роль, enabled/writable/protected
и baseline. Для отмены, принятой до публикации терминального результата,
действует приоритет над одновременным ACK, verifier, исключением и таймером.
Если writer ещё не dispatch, эффект отмены `not_sent`; иначе — `unknown`.
Обычная внешняя `asyncio.CancelledError` имеет тот же смысл.

Порядок содержимого неизменяем:

1. `current != approved baseline` => `content_changed`, writer calls 0.
2. Только при `current == baseline == desired` возможен `already_set`.
   Для него обязательно **новое независимое чтение** verifier. При смене
   baseline в этой проверке возвращается `content_changed`, а не успех.
3. Для возможной записи создаётся не более одной retained worker task.
   Её создание не означает dispatch и не переводит эффект в unknown.
   Worker начинает с повторной проверки stop latch, cancellation Event,
   policy, grant, clock, TTL и binding удерживаемой цели. Затем он выполняет
   fresh probe и fresh baseline read. После **каждого** await повторяются
   guards, metadata/identity и baseline проверяются заново. Предварительное
   чтение вызывающей задачи не заменяет проверку внутри worker.
4. Непосредственно перед входом в writer повторяются final guards и exact
   baseline; до writer после этих guards нет ни await, ни постановки нового
   задания в очередь. Флаг dispatch меняется атомарно на этой границе, а не
   при `create_task`. При одном event loop отмена не может вклиниться между
   финальными синхронными guards и входом в writer. Это не CAS с приложением
   и не обещание атомарности внешнего отзыва policy.
5. ACK не успех. После завершения writer необходим fresh independent read
   exact identity и exact desired. Повторно проверяются policy, grant, TTL,
   deadline и отмена. Эти final guards повторяются также вызывающей стороной
   после завершения worker и до публикации терминального результата. Между
   ними и публикацией нет await. Отзыв policy/grant или истечение TTL в окне
   worker-completed→owner-resumed не разрешает поздний успех: после dispatch
   результат unknown с pending, до dispatch — соответствующий not_sent.
   Только затем возможен `confirmed`.

Контекст worker содержит приватный монотонный stop latch, dispatch flag
и удерживаемую task. При любом терминальном отказе до dispatch, если worker
ещё не завершён, вызывающая сторона сначала ставит stop latch,
затем публикует терминальный результат `not_sent`. Это включает внешнюю
отмену, cancellation Event, budget, TTL и обнаруженный отзыв допуска.
Очистка/повторная установка
внешнего Event не снимает уже принятую отмену. Поздно запущенный worker видит
latch и никогда не вызывает writer. То же правило действует, если worker
ещё ожидает probe/read: после возврата await он обязан остановиться.

До dispatch ошибка reader/worker даёт безопасный `unsupported/not_sent`,
а изменение baseline — `content_changed/not_sent`. Отмена даёт
`cancelled/not_sent`, budget — `budget/not_sent`, TTL — `stale/not_sent`.
Наличие retained task само по себе не разрешает `unknown`. Только фактическая
граница dispatch позволяет классификацию unknown и установку pending barrier.
Task, остановленная до dispatch, остаётся удерживаемой до завершения для
очистки, но не считается pending неизвестного эффекта. Пока она не завершена,
cleanup admission barrier возвращает `busy`; новые worker не накапливаются.

Если plan TTL истёк после dispatch, применённость неизвестна: `timeout/unknown`,
не `stale/not_sent`. Любое истечение до dispatch даёт `stale/not_sent` для
plan TTL либо `budget/not_sent` для бюджета запроса. Для snapshot TTL admission
и времени local approval используются отдельные правила выше.

AX read/set не CAS. Между чтением и записью возможна правка пользователя,
которую setter перезапишет. Post-read не доказывает её сохранность.
Не требуется отсутствие пользователя. Проверяемый контракт — exact baseline
на известных точках проверки, единственная попытка и независимое постусловие.
Это ограничение не должно быть скрыто ни в документации, ни через requires.

## Полная таблица apply

| status | verified | effect | reason | Условие |
| --- | --- | --- | --- | --- |
| completed | true | applied | confirmed | Независимый desired после setter |
| completed | true | not_sent | already_set | Baseline неизменен, независимый desired |
| failed | false | not_sent | denied | Policy/grant отозван до dispatch |
| failed | false | not_sent | stale | Чужой, повторный или истёкший plan |
| failed | false | not_sent | target_changed | Потеря exact target до dispatch |
| failed | false | not_sent | busy | Другая операция владеет admission |
| failed | false | not_sent | unsupported | Secure/readonly/invalid read до dispatch |
| failed | false | not_sent | pending_review | Предыдущий эффект ещё неизвестен |
| failed | false | not_sent | content_changed | Current отличается от approved baseline |
| cancelled | false | not_sent | cancelled | Принятая отмена до dispatch |
| cancelled | false | unknown | cancelled | Принятая отмена после dispatch |
| unverified | false | unknown | timeout | Deadline/TTL после dispatch |
| limit_reached | false | not_sent | budget | Deadline до dispatch |
| failed | false | not_applied | rejected | Exact False, гарантированно без эффекта |
| unverified | false | unknown | mismatch | Не подтверждён exact эффект после dispatch |

После dispatch `mismatch` также покрывает исключение writer/verifier,
неверный ACK, отозванный policy/grant, подмену цели и невозможность чтения.
После dispatch запрещено возвращать denied/unsupported/target_changed с
`not_sent`. Отмена имеет приоритет и при позднем False, ACK или совпадении.
Если нет отмены, при admission сначала проверяется pending barrier; затем
permission/grant, reference/target, временные границы, metadata и baseline.
Исход не зависит от текста
исключения. Изменение baseline всегда проверяется раньше `already_set`.

## Unknown, поздний worker и очистка

Retained worker защищён от автоматической отмены вместе с вызывающей задачей.
При pre-dispatch остановке его неизменяемый stop latch запрещает позднюю запись;
после dispatch прерывание ожидания не доказывает остановку эффекта.
Core не запускает повтор,
не отбрасывает task и извлекает её позднее исключение без вывода текста.
Опубликованный терминальный результат неизменяем: поздний ACK/desired не
превращает `cancelled`/`timeout`/`mismatch` в успех.

Каждый `unknown` сохраняет pending barrier. До безопасного reconciliation
новая запись невозможна, даже если worker уже завершён. Read-only reconciliation
происходит в `observe`: сначала проверяет завершение retained worker, затем
выполняет независимое fresh read exact прежней цели под актуальным допуском.
Если dispatched worker ещё работает, observe возвращает `pending_review`
без новой пары. Pre-dispatch retiring worker даёт `busy`, не pending_review.

Pending снимается только если worker завершён и independent read дал валидный
plain-text reading той же цели. Текст может быть baseline, desired или третьим
значением: reconciliation фиксирует **известное текущее состояние**, а не успех
старого действия. Само содержимое не раскрывается. После очистки observe
выпускает новую пару; следующий setter требует новый явный proposal и approval.
При policy denial, target swap, unsupported read, отмене или budget pending
сохраняется. Ни pending, ни поздний worker не переиспользуют старый plan.

Отмена/timeout человеческой фазы инвалидируют nonce/generation; поздний grant
не может создать план. Незавершённый approval task не имеет доступа к writer.
Его callback извлекает исключения; новое подтверждение не использует его grant.
Незавершённая retiring task ограничена cleanup barrier: новые задачи не
накапливаются. Trusted owner имеет async `drain()` для всех удерживаемых
worker, approval и cancellation-wait tasks. Он ждёт их завершения и извлекает исключения,
но не вызывает writer повторно, не снимает pending, не выдаёт новый план
и не меняет опубликованный терминальный результат. Drain не является
клиентским разрешением и не доступен через MCP. Принудительное завершение
чужого await и bounded OS close не обещаются.

## AC и матрица проверок

Все unit-тесты используют fake clock, управляемые async gates и счётчик writer.
Никаких native тестов, рабочих документов или реального подтверждения.

| AC | Контракт | Unit / integration |
| --- | --- | --- |
| AC-01 | observe без содержимого; точная цель | Новые UUID; нет текста/длины/hash; target swap; secure |
| AC-02 | Строгий вход до портов | Wrong type/extra/coercion; reader/approval/writer calls 0 |
| AC-03 | Полный exact локальный grant | Decline; wrong nonce/target/baseline/desired/session; revoked grant |
| AC-04 | Snapshot TTL только admission | now<10; now==10; crossed while waiting; consumed replay |
| AC-05 | Approval phase и бюджет | Human6s допустимо; human300s budget; Event пробуждает без grant; machine total5s |
| AC-06 | Plan TTL после approval | Выдача после human wait; TTL10; now==expires; crossing после каждого await |
| AC-07 | Одноразовость и busy | Same plan concurrent/repeated; wrong ID не гасит другой; setter<=1 |
| AC-08 | Baseline раньше already_set | current==desired!=baseline => content_changed, writes0; пустые/combining/CRLF |
| AC-09 | Независимый success | False ACK; cached reader не verifier; already_set требует verifier; exact identity |
| AC-10 | До/после dispatch | Все15исходов; exception/invalid ACK; policy/target/grant revocation |
| AC-11 | Принятая отмена приоритетна | Cancel+ACK; cancel+False; cancel+matching verifier; outer task cancellation |
| AC-12 | Pending и поздние задачи | Writer gated; no retries; late success immutable; third value reconciliation |
| AC-13 | Защищённые и неверные данные | Secure/readonly/disabled/unsupported; surrogate; baseline4097 разрешён |
| AC-14 | Диагностика без данных | repr/error/callback не содержат markers text/UUID/identity; fresh DTO outputs |
| AC-15 | Граница установленного пакета | Isolated subprocess: observe→prepare→apply с fake ports; cancel/pending/reconcile |
| AC-16 | Полная проверка | make check; независимое ревью; quality exact HEAD; пределы не ослаблены |
| AC-17 | Task creation не dispatch | Cancel/policy/grant/TTL до worker entry; late entry writes0; probe/read gated; no hidden queue |
| AC-18 | Приватный acquisition bound | 65536 scalar/262144 byte принят; 65537 отказ без approval; no truncate; oversized postread unknown |
| AC-19 | Revocation и одноразовый grant | valid после issue True; second issue запрещён; revoke после issue запрещает write |

## Принятые решения

- Отдельная bounded approval phase 300s исключается из машинного бюджета 5s.
- Private acquisition bound: 65536 scalar / 262144 UTF-8 bytes.
- Snapshot TTL проверяется при admission; plan TTL начинается после approval.
- Observe/prepare возвращают union с отдельным DTO и только отрицательным
  `TextActionResult`, без fabricated action success.
- Read-only reconciliation допускает третье текущее значение, но не объявляет
  успех старого setter и не повторяет его.

Native local selection, UI approval и отдельный текстовый MCP требуют
следующих issue и отдельных проверок.
