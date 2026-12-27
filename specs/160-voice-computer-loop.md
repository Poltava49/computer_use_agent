# Общий голосовой цикл управления интерфейсом

Issue [#160](https://github.com/Poltava49/computer_use_agent/issues/160).
Режим critical, defect=false. Писатель permission_audit, архитектор
architect160,
разработчик dev160. Архитектурный draft готов к независимому плану и ревью.

## Цель, границы и зависимости

«Саманта» → свободное поручение → наблюдение разрешённого интерфейса →
план модели → проверка допуска → общее действие → свежее наблюдение результата.
Один controller работает с разными приложениями, подписями и формулировками.
Нет обработчиков отдельных фраз, кнопок, сайтов и маршрутов Safari.

Изолированная реализация разрешена на закреплённых зависимостях #149/#150:
commit `2ebdbb2ee38ef5b03562170c7d685ab2baed9937`, локально интегрированный
в worktree #160. Это не принятие зависимостей. #148 остаётся блокером
финальной и живой приёмки native-пути. Не менять ожидания прежних проверок.
Новые порты: #159 SystemUI и #161 Codex subscription transport. #158 —
замороженная исследовательская проба, её wire-формат не является API продукта.

Ядро остаётся Swift Foundation. В scope входят bounded controller,
общая wire-схема планировщика и bridge к существующему голосовому callback.
AX, subprocess и модели принадлежат адаптерам. Python transport #161 —
адаптер процесса, не второй controller. Screenshot и координатное исполнение
не реализуются этой задачей. Их отсутствие даёт unsupported без скрытого
fallback. Установка, Keychain и живой запуск в эту задачу не входят.

## Общие типы и вход

`ComputerTaskRequest` — immutable taskID и request после `TrialPlan.entry`.
TaskID — canonical lowercase UUIDv4; request непустой после trim,
не более 256 Unicode scalar и 4096 UTF-8 bytes. Вход не записывается в лог.
`ComputerUseCoordinator` применяет прежний строгий разбор отдельного
начального «Саманта». Латинский alias и новые словари фраз не добавляются.
Controller не получает сырую речь и не повторяет распознавание.

Контекст, grant, generation и приватные AX-идентичности удерживает owner
порта #159. Модель не создаёт grant. Перед AX-read порт проверяет разрешение
окна; перед передачей снимка provider проверяется отдельный disclosure grant.
Системное Accessibility-разрешение не подменяет согласие на передачу данных.
Отсутствующее либо неоднозначное окно не заменяется активным окном.

`SystemUIObservation` из #159 содержит неизменяемые элементы, snapshotID,
contextRef, generation, capturedAt и expiresAt. Generation — целое
0..9007199254740991, без bool/float coercion. Смена snapshot от нового
наблюдения допустима; смена context/grant или native identity цели требует
отказа, а не поиска похожего имени. Приватные binding не передаются модели.

Planning lease снимка не превышает 60 секунд и grant expiry. Lease разрешает
рассмотреть модельное предложение, но не отправить действие по старому
снимку. После подтверждения #159 заново читает точные retained identity,
сверяет исходные состояние/capabilities/контекст и выдаёт новый короткий
исполнительный token со сроком не более двух секунд. Продление старого ref,
перенос подтверждения на другую цель и повторный поиск по имени запрещены.

## API планировщика и wire-схема

Владение файлами: #160 — `ComputerPlanning.swift`,
`VoiceComputerController.swift`, `ComputerUseCoordinator.swift`;
Задача #159 — SystemUI DTO, strict JSON primitives и native execution facade;
Задача #161 — `CodexComputerPlanningPort.swift` и subprocess transport.
Общий JSON parser не дублировать. Существующий DraftJSON допускается
обобщить в одном модуле, сохранив прежний строгий flat-контракт DraftPlan.

`@MainActor ComputerPlanningPort`:

- `busy: Bool`;
- `start(_ input: ComputerPlannerInput, completion: Result<Data,
  ComputerPlannerFailure> -> Void)`;
- `stop(onIdle: () -> Void)`; callback вызывается после bounded cleanup.

Completion и onIdle выполняются на MainActor. На один start не более одного
terminal completion. Новый start до onIdle получает busy, не замещает старый.
`ComputerPlannerInput` содержит taskID, SystemUIObservation, request и trusted
monotonic deadline. Общий renderer выдаёт prompt и JSON Schema. Только
поручение и разрешённые данные снимка попадают в prompt; trusted deadline,
permit и grant модель не получает. Prompt не более 131072 UTF-8 bytes;
ответ не более 65536 bytes. Превышение даёт явный отказ без усечения.

`ComputerPlannerFailure`: busy, unavailable, auth, providerError,
protocolError, forbiddenTool, deadline, cancelled, cleanupUnknown.
Сбой провайдера не превращается в clarify/reject модели. Никакого fallback
на другой провайдер и скрытого повторного запроса.

Точная wire-схема — [160-planner-response.schema.json][schema]. Root object
имеет только обязательные schema_version=1, task_id, snapshot_id, context_ref,
generation и decision. Все объекты запрещают дополнительные поля.
Decision — вложенное закрытое объединение:

- propose: kind, action, postcondition;
- clarify: kind, question (1..512 scalar, непустой после trim, без control);
- complete: kind, postcondition.

Используется вложенный union, чтобы корень JSON Schema оставался object.
Action и postcondition совпадают с #159: press, replace_text, scroll, key;
expanded, checked, text_equals, focus_is, visible, absent. `Type_text` не
является alias. Код, shell, JavaScript, координаты и произвольные modifiers
не являются допустимыми действиями. Task/snapshot/context/generation должны
точно совпадать с конкретным входом текущего поколения controller.

При разборе запрещены duplicate keys, не-UTF-8, дополнительные/пропущенные
поля, float/bool вместо integer, неизвестный tag, неканонические UUID,
чужие refs, action без capability и несовместимое постусловие. Неверный ответ
не исправляется и не переинтерпретируется. Строки текста сохраняются точно;
проверка text_equals использует UTF-8/scalar equality без нормализации.

## Порты исполнения и подтверждения

`@MainActor SystemUIExecutionPort` #159 предоставляет:

- observe(deadline) async → SystemUIObservation?;
- prepare(plan, from: planningSnapshot, deadline) async → UIProposal?;
- execute(confirmed, deadline) async → SystemUIExecution;
- verify(condition, from: planningSnapshot, deadline) async → Bool?;
- cancel() — немедленно отменить текущий оригинальный permit;
- revoke() async — отозвать refs и дождаться завершения собственного worker;
- locked: Bool — sticky unknown-lock общего исполнителя.

Prepare до confirmation удерживает точные native identity, проверяет
предложение и не создаёт UI-эффект. Planning UIProposal живёт до lease;
двухсекундный исполнительный token создаётся только внутри execute после
confirmation и свежей revalidation, не до ожидания человека.
UIProposal.consume(token) возвращает UIConfirmedAction с тем же одноразовым
ActionPermit. Controller не создаёт второй permit и не отправляет action
в обход facade. После возможной отправки неопределённость остаётся unknown.

SystemUIExecution содержит status, effect, фиксированный reason и
observation. Verified обязательно содержит одно новое наблюдение, которым
native-порт проверил постусловие действия. Этот же снимок используется
следующим planner; controller не делает второе дублирующее observe.
Отказ после возможного эффекта без доказательства — unknown, не rejected.

Для каждого предложения используется `ComputerConfirmationPort`:
request(proposal, deadline, completion(token?)), cancel(). Owner показывает
конкретные action, окно, цель и параметры без передачи control модели.
Текущий SystemUI-инкремент #159 требует confirmation каждого предложения.
Controller сохраняет эту границу. Модельный risk flag не может её отменить.
После возможного будущего расширения trusted policy необратимые и внешние
последствия всё равно требуют конкретного подтверждения; неизвестный риск
всегда требует его. Дополнительного confirmation только для complete нет.

## Машина состояний, лимиты и отмена

Controller MainActor: idle, observing, planning, preparing,
awaitingConfirmation, executing, verifying, terminal. Один start активен;
конкурентный
start возвращает busy, не отменяет и не замещает первую задачу.

На задачу: до 10 вызовов execute, до 11 planner requests, до 11
верхнеуровневых наблюдений. Один response предлагает не более одного action.
Одиннадцатый planner нужен для terminal complete/clarify после десятого
действия; новый propose на этом шаге даёт limit без execute. Это уточнение
непринятого draft (ранее 10 planner), а не изменение принятого контракта.
Внутренние native revalidation/verify не подменяются этими счётчиками.

Общий wall deadline — 60 секунд от start, включая подтверждение.
Подтверждение ждёт min(now+30 секунд, общий deadline, planning lease).
Контракт #159 допускает до 60 секунд confirmation, более короткий предел
controller сохраняет его. Deadline наблюдения — min(now+3, общий), planner —
min(now+10, общий, planning lease). Complete verify без действия ограничен
min(now+3, общий, planning lease).

На каждое предложение действует ОДИН machine budget 5 секунд суммарно
на prepare, локальную подготовку отправки, dispatch и native verify #159.
Нельзя выдавать отдельные пять секунд prepare и ещё пять execute.
Controller сохраняет spentMachine и метки монотонных часов:

- Перед prepare: spentMachine=0; deadline prepare — min(start+5, общий,
  planning lease). После prepare накопить всё прошедшее машинное время.
- Вход в awaitingConfirmation приостанавливает только machine budget;
  общий wall deadline и planning lease продолжаются. До входа всё локальное
  время после prepare также относится к spentMachine.
- При возврате confirmation возобновить отсчёт с первой метки callback.
  Remaining=5-spentMachine. Deadline execute — min(resume+remaining, общий,
  planning lease). Consume token и локальные проверки после resume входят
  в remaining; они не начинают новый бюджет.
- Facade получает этот неизменный абсолютный deadline для revalidation,
  dispatch и verify. Двухсекундный dispatch token дополнительно ограничен
  этим deadline; между фазами deadline не продлевается.

SpentMachine >=5 либо remaining <=0 запрещает confirmation/execute/claim
на соответствующей границе и даёт limit без нового эффекта. Non-finite,
отрицательная длительность или регресс часов — failed до следующего эффекта;
после возможного эффекта без доказательства действует прежний unknown.
API prepare/execute #159 не меняются: перенос остатка обеспечивает controller
передачей абсолютных deadlines. Например, prepare 4,9 секунды оставляет
всему execute+verify не более 0,1 секунды независимо от времени человека.

Проверки времени выполняются до и после каждого async callback/await,
а также внутри атомарного claim #159. Равенство deadline означает истечение.
Не finite и регресс монотонных часов дают failed до следующего эффекта.
Clock, cancellation и планировщик deadline задач инъецируются для тестов;
unit-тесты не ждут реальные таймеры. Недисциплинированный поздний callback
не восстанавливает завершённую задачу и не начинает новый эффект.

Ровно одно начальное observe; после verified-action используется ровно одно
новое observation из executor. Invalid plan, clarify, отказ и ошибка
завершают задачу без повтора planner на том же снимке. Clarify возвращает
вопрос; ответ пользователя начинает новую задачу с новым наблюдением.

Complete не доказывает успех само по себе. Его типизированное постусловие
сначала проверяется через #159 verify по retained mapping текущего снимка
и свежему native-чтению. Только true позволяет succeeded. False означает
недостигнутую цель, nil — unsupported/ошибка наблюдения; оба не успех.
Семантическая связь предложенного постусловия с поручением остаётся
проверяемым качеством модели и живой приёмки, не аксиомой controller.
Подменный тест обязан предъявить ошибочное complete и увидеть отсутствие
succeeded. Ни ACK, ни exit 0, ни текст модели не заменяют native predicate.

Cancel немедленно инвалидирует controller generation, отменяет confirmation,
вызывает port.cancel(), planner.stop() и port.revoke(). Busy снимается
после cleanup/onIdle. До claim отмена даёт zero further sends. После
возможного эффекта без доказательства результат cancelled/effect=unknown;
sticky lock сохраняется в исходном executor через stop, clear и новый start.
Новый голосовой запрос не снимает lock. Предыдущие verified эффекты не
скрываются статусом failed/cancelled следующего шага.

## Bridge к голосовому приложению

Coordinator подключает существующий finalText к TrialPlan.entry и controller,
а не к таблице команд. Partial управляет только индикацией. Новый общий путь
не использует BrowserPrompt grammar, AutoPlanner enum Safari/Calculator
или выбор по названию сайта. Старые trial-контракты не переписываются.

Grant точного окна и разрешение передачи выбранному provider выдаёт owner
после конкретного согласия пользователя. До него coordinator не читает AX
и не вызывает модель. Общий путь не активирует окно Саманты после wake,
чтобы не заменить focused context целевого приложения. Confirmation UI —
неактивирующая панель; поведение при реальной смене окна остаётся stale.
Момент фактического подключения и выбор общего режима должны проверяться
интеграционным тестом bridge, а не существованием неиспользуемого класса.
Реальный микрофон, экран и действия этим контрактом не запускаются.

## Результат, приватность и критерии

TaskResult: taskID, status, effect, actionCount, planCount, observationCount,
elapsedMs, fixed reason, optional clarificationQuestion. Status: succeeded,
clarification, cancelled, limit, denied, unsupported, staleContext, failed,
unknown, busy. Effect: none, verified, unknown. Succeeded требует доказанного
постусловия complete; любое неизвестное действие запрещает succeeded.
ActionCount — число вызовов execute, даже при гарантированном notSent.
Effect отражает все выполненные шаги, а не только последнюю ошибку.

Снимки, речь, поручение, текст полей и планы не пишутся в Git/журнал.
Телеметрия содержит только task ID, этап, фиксированные причины, счётчики
и длительности. Screenshot отсутствует: ни отказ AX, ни ответ модели не
разрешают захват/передачу кадра. Будущий window-only fallback требует своего
native-контракта и отдельных window/provider grants; #159 не поддерживает
координатные действия, поэтому controller их не принимает.

- AC-01. Одна машина состояний выполняет две разные последовательности на
  разных интерфейсах с новыми именами/перефразами без изменения кода/prompt;
  succeeded требует native predicate. Подмены не заменяют live-проверку.
- AC-02. Strict wire rejects duplicate/extra/missing fields, чужие refs,
  неверные типы, отсутствие grant/capability и late generations без эффекта;
  clarify завершает задачу без повтора. Bridge сохраняет строгое обращение.
- AC-03. Busy, 10 execute, 11 plan, 11 observe, 60 секунд и deadlines каждой
  операции проверяются на границах; не finite, регресс и late callback
  не создают новую операцию. Одиннадцатый propose не исполняется.
  Machine budget prepare+dispatch+verify суммарно не превышает 5 секунд;
  человек исключён только из machine budget. Проверяются prepare 4,9/5/5,1,
  остаток 0,1/0, смена фаз и отсутствие нового бюджета после confirmation.
- AC-04. Context/process/window/document/target change и истечение
  confirmation запрещают send. Свежая revalidation не выбирает другую цель.
  Исходный permit расходуется один раз; confirmation модели не доверяется.
- AC-05. Cancel до claim даёт zero further sends; после возможного эффекта
  сохраняется unknown-lock через stop/new start. Busy ждёт cleanup, повторов
  нет. Ошибка следующего шага не скрывает уже verified эффекты.
- AC-06. После каждого эффекта используется новое observation executor,
  без двойного observe. Complete требует свежей локальной verify; false/nil,
  ACK, exit 0, limit, отказ и unknown не становятся succeeded.
- AC-07. Без window/provider grants нет чтения/передачи. Нет screenshot,
  координат, shell/JS, hidden fallback и контента в логах. Общий voice bridge
  не перехватывает focus целевого окна и не маршрутизирует по именам.
- AC-08. Независимый план связывает AC с unit/интеграционными и live-сценариями.
  make format/check, обе сборки и native gate проверены на точном SHA;
  #148 и незакрытые зависимости блокируют финальную/live-приёмку.
  Цель ≤1 секунды остаётся открытой до живых замеров актуального контура.

## Передача и откат

Передать этот spec и wire-schema независимому tester, затем reviewer.
До принятия точной версии implementation не начинается. Исследовательские
пробы #158 не повторяются, модель и рабочий стол не запускаются этим этапом.
Откат — не подключать controller к живой сборке; приложение, Keychain,
данные и разрешения не меняются. Непроверенные native/live AC остаются открыты.

[schema]: 160-planner-response.schema.json
