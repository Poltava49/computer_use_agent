# Общий AX-наблюдатель и исполнитель действий

Issue [#159](https://github.com/Poltava49/computer_use_agent/issues/159).
Статус: архитектура уточнена; независимые план и ревью ожидаются.
Режим critical, defect=false. Писатель northstar_gap, архитектор architect159.
Разработчик dev159. База main 86c9c7a.

## Цель и границы

Подключить общий цикл «наблюдение разрешённого окна → typed action →
проверенный результат» к press, replace_text, scroll и ограниченному key.
Названия приложений, подписи элементов и формулировки не являются кодом
маршрутизации. Действия выбираются по свежим capabilities и непрозрачным ref.

Это native-порт и контракт. Выбор модели, голос, многошаговый контроллер,
установка, Keychain и screenshot fallback находятся в других задачах.
Отсутствие AX-цели возвращает unsupported; эта задача не делает слепой клик.
Реальный рабочий стол доступен только в отдельно разрешённой живой проверке.

Зависимости: общие неизменяемые типы #149 и одноразовый исполнитель #150.
В worktree закреплён commit #150
`2ebdbb2ee38ef5b03562170c7d685ab2baed9937`, содержащий #149.
После независимого принятия этой spec разрешены изолированная реализация
и проверки. Это не приёмка зависимостей. Не копировать код в параллельную
иерархию. #148 остаётся блокером финальной интеграционной и живой приёмки.

## Полномочие окна

Владелец сессии создаёт предложение доступа к точному активному окну.
Локальное подтверждение пользователя выдаёт WindowGrant; модель и текст
интерфейса не могут создавать grant. Сохранённое разрешение Accessibility
является системным условием, а не новым запросом доступа на каждое действие.

Grant связан с PID и поколением процесса, скрытой удержанной AX-идентичностью
окна и монотонным сроком. Срок grant — 300 секунд от выдачи; отзыв и смена
задачи инвалидируют grant и все ref. Одновременно действует один grant.
Новое окно или замена процесса требуют нового конкретного подтверждения.
Для браузера grant не отменяет контракт документа: навигация/смена вкладки
инвалидируют refs и требуют нового разрешённого контекста документа.

Перед observe и последним dispatch проверять Accessibility, grant, активное
приложение, focused window и retained native identity. Отказ чтения, потеря
контекста или неоднозначность запрещают эффект. Нельзя найти другую цель
по тому же имени после потери retained identity.

## Typed DTO и закрытая схема

Общие DTO не содержат AX-объекты, адреса памяти, PID как полномочие или
исполняемый код. Все внешние JSON-объекты запрещают дополнительные поля,
coercion, неизвестные enum и нечисловые/нефинитные значения. UUID имеют
каноническую lowercase UUIDv4 форму. Строки не содержат control/surrogate.

Observation: schema_version=1, snapshot_id, context_ref, captured_at,
expires_at, elements. Время — конечные монотонные секунды, expires_at не
позже captured_at+2 и grant expiry. Все refs уникальны внутри снимка.
Captured_at <= expires_at; просроченное наблюдение не публикуется.

Element: ref, role, name, capabilities, state. Name: 0..256 Unicode scalar;
пустое имя не запрещает наблюдение, но не разрешает угадывать цель.
Role: button, checkbox, text_field, text_area, scroll_area, other.
Capabilities выводятся из fresh AX metadata, а не из ответа модели.
State — закрытый tagged union роли: button(enabled,expanded:bool|null),
checkbox(enabled,checked:bool), text(enabled,writable,protected,value),
scroll(enabled,vertical,horizontal), other(enabled). Value допустим только
для unprotected writable plain text, не более 4096 scalar/16384 UTF-8 bytes;
более длинное значение не обрезать: capability replace_text отсутствует.
Пароль/secure-role/неизвестная защита запрещают чтение value и запись.

Обход дерева ограничен 512 узлами и глубиной 12. При превышении,
неполноте AX-ответа или неоднозначной структуре возвращать unsupported,
а не публиковать частичный снимок с видом полного. Лимиты затрагивают
возможности первого инкремента; их изменение требует изменения контракта.
Нет захвата других окон, буфера обмена и изображения экрана.

Proposal: schema_version=1, snapshot_id, context_ref, action, postcondition.
Владелец выводит binding, native identity, deadline и permit из наблюдения.
Модельные deadline, grant и разрешение исполнения запрещены.
Ни один proposal не исполняется до конкретного локального подтверждения.

Action — ровно одна из форм:

- press: {kind:"press", target_ref}.
- replace_text: {kind:"replace_text", target_ref, text}.
- scroll: {kind:"scroll", target_ref, direction, steps:1}.
- key: {kind:"key", target_ref, key, modifiers:[]}.

Target_ref всегда относится к текущему снимку. Text имеет те же пределы,
что value; пустая строка допустима как явная очистка. Direction имеет
значения up/down/left/right. Key допускает только tab/shift_tab/escape;
modifiers должен быть пустым. Это фокус/отмена, без Enter, сочетаний ОС,
команд shell, clipboard, отправки формы или удаления данных.

Postcondition — ровно одна закрытая форма:

- expanded: {kind:"expanded", target_ref, desired:bool}.
- checked: {kind:"checked", target_ref, desired:bool}.
- text_equals: {kind:"text_equals", target_ref, desired_text}.
- focus_is: {kind:"focus_is", target_ref}.
- visible: {kind:"visible", target_ref}.
- absent: {kind:"absent", target_ref}.

Точное правило связи action/postcondition проверяет владелец: replace_text
только text_equals той же цели и того же text; press только наблюдаемое
изменение состояния/видимости; key только focus/visible/absent;
scroll только visible ранее не видимой цели. Цель проверки связана с
retained identity, не повторно выбирается по подписи после действия.
Произвольные выражения, код и общий model verdict не принимаются.
Отклонять уже выполненное постусловие до эффекта: это не успех действия.

## Native dispatch и проверка результата

Native source реализует bounded read/revalidate/send/verify и revoke;
точный внешний facade API указан ниже. Grant принадлежит владельцу source.
Все AX refs принадлежат одной serial worker. Никакого SDK модели в ядре.
Перед effect повторять контекст, native identity, capabilities, enabled,
срок, отмену и исходное состояние. Единственный исходный ActionPermit
атомарно claim-ится непосредственно перед отправкой. Копии confirmed
делят один permit; повторный confirm/send не создаёт второй эффект.

Press использует доступный AXPress; replace_text — только поддерживаемый
AXValue setter той же writable unprotected цели, без клавиатурной подмены.
Scroll — один доступный AXScrollUp/Down/Left/Right; недоступное направление
не заменяется глобальным колесом мыши. Key использует window-bound
keyboard dispatch только после свежей проверки focus и target; если ОС
не даёт гарантировать доставку в точный контекст, capability отсутствует.
Нельзя объявлять key готовым на основании одного posted CGEvent.

Свежая verify после ACK читает фактическое состояние той же привязки.
Для absent нужен полный успешный обход исходного контекста, который
доказывает отсутствие цели; ошибка AX не доказывает отсутствие.
Для visible нужен AXVisible=true либо членство retained цели в свежем
AXVisibleChildren выбранной scroll-области. Во втором случае цель —
непосредственный retained ребёнок области; это видимость в viewport,
а не доказательство отсутствия перекрытия окна. Frame-эвристика запрещена. Если
платформа не подтверждает свойство,
действие не предлагается с таким постусловием. Не заменять это ожиданием
таймера. После возможной отправки отсутствие доказательства даёт unknown.

Machine deadline — 5 секунд на подготовку+dispatch+verify, время человека
исключено. Подтверждение ждёт не более 60 секунд; перед dispatch требуется
новое наблюдение и совпадение исходной привязки, не продление старого ref.
Не выполняется скрытый второй model request или повтор action.

Результат: status=verified/rejected/cancelled/limit_reached/unknown,
effect=not_sent/attempted, reason из закрытого перечня denied, stale,
unsupported, invalid_input, target_changed, cancelled, expired, mismatch,
ack_failed, complete. Только verified означает успех. До claim отмена
даёт cancelled/not_sent; после возможного эффекта и без verify — unknown.
После unknown сессия блокируется. Stop/revoke и новый голосовой запуск
не сбрасывают sticky unknown. Механизм разрешения неизвестного исхода
находится вне этой задачи.

## Приватность и ошибки

Имена, значения, текст задачи и планы — недоверенные данные в памяти.
Не писать их в Git, OSLog, stdout, crash diagnostics или test snapshots
из реальных приложений. Журналы содержат только session ID, stage,
фиксированный reason, длительности и счётчики. Ошибки не включают raw AX.
Облачному провайдеру данные отсюда не передаются без отдельного разрешения.
Все content fixtures синтетические. Ошибки ОС и модели не маскируются
под успешное действие. При неизвестной доставке нет автоматического retry.

## Критерии приёмки

- AC-01. Grant связан с точным процессом/окном/документом; смена, отзыв,
  потеря AX и истечение запрещают observe/dispatch, без поиска замены.
- AC-02. Схема закрыта, refs уникальны и свежи; границы дерева, строки,
  времени, ролей и capabilities проверяются без coercion/обрезки.
- AC-03. Общий press работает по AX capability с новым именем и порядком,
  проверяет выбранное постусловие; нет таблиц фраз, сайтов и кнопок.
- AC-04. Replace_text меняет точную unprotected writable цель; verify
  читает desired_text. Secure/неполные/длинные значения не читаются/не пишутся.
- AC-05. Scroll отправляет ровно один supported AX шаг и доказывает visible
  цель; отсутствие изменения, AX-сбой и другая область не дают verified.
- AC-06. Key ограничен разрешёнными значениями и точным focused контекстом;
  проверка результата обязательна. Нет поддержанного безопасного dispatch —
  явный unsupported и открытый AC, а не фиктивная готовность key.
- AC-07. Все действия используют исходный одноразовый permit и свежую
  revalidation до claim; копии, поздний callback, отмена и повтор не удваивают
  эффект. После возможного эффекта неверный ACK/verify дают sticky unknown.
- AC-08. Проверки доказывают фактическое изменение в stateful fake и точный
  порядок read/revalidate/claim/send/verify, включая соседнюю неизменённую
  цель, отрицательные и граничные входы. Прежние контракты #149/#150 сохранены.
- AC-09. Живая приёмка отдельно разрешена: разные окна/интерфейсы и ранее
  не виденные имена/формулировки проходят через один контракт. Непроверенные
  native-возможности явно открыты; fake и CI не заменяют реальный результат.
- AC-10. Нет новых утечек данных, screenshot, облачных передач и изменений
  Keychain. Make format/check, обе сборки и native gate проходят на точном
  SHA. #148 и незакрытые зависимости не скрыты успешным частным тестом.

## Архитектура и совместимость

Реализация — Swift. Foundation-контракты и движок не импортируют AppKit
или SDK модели. AX загружается native-адаптером, без второго Python-engine
и без процесса на каждое действие. Существующие browser JSON, prompt,
document grants и поведение #149/#150 сохраняются.

Расширить те же UIElement/UIObservation/UIAction/UIProposal,
UIConfirmedAction/UIActionPort/UIActionExecutor. Старые initializer,
role/state/capability матрицы и пределы 64/16 не ослабляются. Новый
UIElementState.system(SystemUIState) и отдельный general initializer
дают SystemUI-пути пределы 256/512. Browser-проекции повторно проверяют
старые пределы и допустимые состояния. SystemUIObservation хранит
ui:UIObservation, а не второй параллельный список элементов.

Старый UIElement.init не принимает .system. Новый
init(systemRef:name:role:state:) проверяет новую матрицу. SystemUIState
имеет wire поля kind, enabled, visible, focused, payload. Visible/focused —
Bool|null. Payload закрыт: button(expanded:Bool|null), checkbox(checked:Bool),
text(writable:Bool,protected:Bool,value:String|null),
scroll(vertical:Bool,horizontal:Bool), other(empty object).
Kind согласован с role: text соответствует text_field/text_area, остальные
совпадают с ролью. Внутренний SystemUIState хранит также trusted support
из списка native actions/settable metadata; он задаёт capabilities элемента,
а не модельный input. Parser планов не принимает observation/state.
Неизвестная защита запрещает value и запись.
Новые capabilities press/replaceText/scroll/key выводятся только из fresh
native metadata; старые capability матрицы не меняются.

UIAction получает .system(SystemUIAction). UIPostcondition хранит ровно
один вариант: старое state либо SystemUIPostcondition. Старый init(state:)
сохранён. UIBinding дополняется contextRef, nil для старого пути.
Новый UIProposal init связывает system plan, snapshot, context и исходный
ActionPermit. Consume остаётся единичным; confirmed-копии делят permit.

UIActionPort получает verify(confirmed,deadline). Default implementation
делает прежнее fresh read и сравнение ref/name/role/desired state, сохраняя
старое число чтений. System-адаптер проверяет сложное постусловие по retained
identity и полному новому наблюдению. UIActionExecutor сохраняет одну
последовательность read/revalidate/claim/send/verify, общий persistent
unknown-lock и исходный ActionPermit. Второй похожий executor запрещён.

### API для контроллера #160

Facade и UIProposal принадлежат MainActor; AX-объекты и вызовы — одному
serial worker. Async facade не блокирует MainActor. DTO immutable Sendable.

SystemUIObservation: ui, contextRef, generation, capturedAt, expiresAt.
Generation — доверенный Int в 0..9007199254740991, не полномочие модели.
SystemUIPlan: snapshotID, contextRef, action, postcondition.
SystemUIExecution: status, effect, reason, observation.
Wire использует snake_case; все объекты закрыты.

MainActor protocol SystemUIExecutionPort имеет locked:Bool и async методы:

- observe(deadline:) -> SystemUIObservation?;
- prepare(_:from:deadline:) -> UIProposal?;
- execute(_:deadline:) -> SystemUIExecution;
- verify(_:from:deadline:) -> Bool?;
- revoke().

Prepare принимает SystemUIPlan и planning SystemUIObservation. Execute
принимает UIConfirmedAction. Verify принимает SystemUIPostcondition
и planning observation; nil — невозможно проверить, false — доказанное
невыполнение. Grant удержан доверенным владельцем source, не моделью.
Синхронный MainActor cancel() немедленно отменяет исходный ActionPermit
и запрещает поздний claim; revoke() затем drain-ит worker и refs.
Отмена до proposal использует generation/task cancellation.
Verified execution содержит одно свежее observation для следующего plan;
прочие статусы не подменяют его старым снимком. Complete проверяется
локальным verify с fresh чтением; значение model verdict не является verify.

### Lease, подтверждение и dispatch

Captured snapshot истекает за две секунды и не продлевается. Отдельная
retained planning lease хранит identity/context, baseline и refs до
min(grant expiry, task deadline, capturedAt+60). Это не право на dispatch.
Prepare после модели и execute после подтверждения читают точный retained
контекст, target и все цели постусловия заново. Требуются те же identity,
имя, role, capabilities и relevant baseline. При смене — stale без эффекта.
Нельзя искать по имени, выбирать замену или делать второй model request.
Успех создаёт новый двухсекундный dispatch snapshot для тех же identities;
старый ref и expiry не продлеваются. Подтверждение связано с точными
параметрами и baseline, mapping выполняет доверенный владелец.
Controller вправе сократить confirmation до min(now+30, task deadline)
и machine deadline до остатка общего бюджета. Старый browser-путь неизменен.

### Файлы и native ограничения

SystemUIContracts.swift: строгие DTO/parser и общие system state/action.
SystemUIAction.swift: MainActor facade и адаптер к общему engine.
SystemUIAXSource.swift: metadata-only offer активного окна, local grant,
полный bounded обход, retained refs и native actions. BrowserObservation.swift
и BrowserAction.swift изменяются только для общего расширения выше.
Stateful tests — tests/native/voice_trial/SystemUIChecks.swift и runner.
SystemUIContracts не зависит от UIProposal; facade protocol находится
в SystemUIAction. Старые native runners добавляют общий contracts source
в compile inputs, не меняя ожиданий и alarm.
Нет allowlist по имени приложения, фразе или подписи кнопки.

Press использует объявленный AXPress, text — проверенный AXValue setter,
scroll — ровно один объявленный AXScroll* action. Missing attribute не
заменяется глобальным событием. Browser document scope остаётся отдельным;
старый Safari grant не становится универсальным grant окна.

Key/tab/shift_tab/escape есть в schema и fake-проверках. Native backend
пока не выдаёт key capability: AXUIElementPostKeyboardEvent привязан к
приложению, а CGEvent не гарантирует доставку точному окну. Native AC-06
остаётся открытым до принятого window-bound механизма. Unsupported не
засчитывается готовностью. Остальные части можно реализовать и проверить,
но полный #159 и North Star до этого не принимаются.

## Передача и откат

Writer draft передаётся architect159. После уточнения контракта независимый
tester фиксирует план и reviewer принимает точную версию. Реализация до
этого запрещена. Откат — не подключать SystemUIPort; прежний browser-путь
сохраняет собственный допуск, tests и поведение без ослабления контрактов.
