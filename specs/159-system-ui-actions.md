# Общий AX-наблюдатель и исполнитель действий

Issue [#159](https://github.com/Poltava49/computer_use_agent/issues/159).
Статус: writer draft; архитектурное принятие и независимый план отсутствуют.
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
Их ветки ещё не приняты. Повторно использовать принятые commits после
интеграции; не копировать реализации в новую параллельную иерархию.
До принятия этих зависимостей возможны только draft и подменные проверки
контракта. #148 остаётся блокером итоговой интеграционной приёмки.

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

SystemUIPort реализует observe(grant,deadline), revalidate(binding),
send(confirmed,claim), verify(binding,postcondition,deadline) и revoke().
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
Для visible нужен AXVisible=true либо эквивалентный принятый native
контракт, не эвристика из имени. Если платформа не подтверждает свойство,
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
После unknown сессия блокируется до явного нового пользовательского запуска.
Stop/revoke не сбрасывают sticky unknown и не повторяют попытку.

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

## Открытые решения до приёмки draft

Архитектор проверяет достижимость window-bound key и AXVisible на macOS,
связь scroll с целью вне viewport и точное представление полной AX-области.
Потребуются ли отдельные списки observed и actionable — уточнить до плана.
Согласовать snapshot TTL 2 секунды против 60 секунд подтверждения и правило
нового чтения перед dispatch; оно не должно создавать новую цель/permit.
Уточнить закрытые role/state JSON keys и полную матрицу status/effect/reason
до реализации. Выбор конкретного native backend для key не принят.
Недостижимый обязательный критерий нельзя подменять unsupported как успехом.

## Передача и откат

Writer draft передаётся architect159. После уточнения контракта независимый
tester фиксирует план и reviewer принимает точную версию. Реализация до
этого запрещена. Откат — не подключать SystemUIPort; прежний browser-путь
сохраняет собственный допуск, tests и поведение без ослабления контрактов.
