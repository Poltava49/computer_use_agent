# Версии native-наблюдений после действия

Issue #176. Critical, defect=true. Писатель root, архитектор northstar-gap.
База main86c9c7a, интеграционная зависимость231038f.

## Цель и контрпример

Сквозной цикл обязан продолжать планирование после проверенного действия.
SystemUIAXSource меняет generation только при authorize/revoke. Контроллер
принимает observation executor только с новым snapshotID, прежним contextRef
и generation строго больше исходного. Это статический контрпример композиции;
до исправления независимый тест должен подтвердить причинный RED.

## Контракт

Версию наблюдения создаёт native source. Каждое полное успешное capture
получает строго большую версию в диапазоне0..9007199254740991, новый
snapshotID и прежний contextRef действующего grant. Пропуски версий допустимы.
Версия не является разрешением и не меняет identity grant.

Неполное/ошибочное чтение, истечение срока, отмена и переполнение не выдают
нового допустимого observation. Переполнение даёт отказ, без wrap/reset.
Отзыв всегда инвалидирует grant/frames/latestObservation; старые leases
и подтверждения не восстанавливаются. Счётчик отмены SystemUIExecutor
отдельный и не меняется этой задачей.

Сохранить строгий controller guard generation>, native context/identity,
refs, исходное состояние, короткий dispatch token, original atomic permit,
лимиты, unknown/no-retry, privacy и проверку postcondition. Модель не может
задавать или повышать generation источника. Успех требует фактического
verify, а не только нового номера.

Изменения ограничить источником версий capture, минимальным production seam
и регрессиями композиции. До RED допустимо только принятое механическое
выделение прежней логики в pure компонент, который непосредственно вызывает
SystemUIAXSource.capture. Самостоятельная fake реализация счётчика не RED.
Форму seam утверждают архитектор, тестировщик и независимый reviewer до кода.

Проверки используют синтетические наблюдения и fake AX/provider boundaries.
Нет desktop, моделей, микрофона, Keychain, установки, сети или новых прав.
Разрешены компиляция/обычная ad hoc сборка без запуска приложения.

## Критерии приёмки

- AC-01: независимый RED на production механизме версий демонстрирует
  одинаковые generation двух успешных capture и unknown/staleContext
  настоящего controller после одного проверенного действия.
- AC-02: успешные capture дают строго возрастающие версии; failed/expired/
  cancelled/overflow не публикуют ложный снимок; граница диапазона закрыта,
  grant/ref не меняются, revoke не восстанавливает старые leases.
- AC-03: композиция с production механизмом версий проходит observe→plan→
  confirm→send→verify→следующий plan→complete verify, succeeded и send=1.
- AC-04: две новые подписи и обе позиции проходят без нового обработчика.
  Соседняя цель неизменна. Context change, cancellation, stale callback,
  неверный complete и ACK без изменения не становятся успехом.
- AC-05: прежние stale refs, identity, permit, budgets, sticky unknown и
  no-retry проверки сохранены. Production capture действительно использует
  тот же компонент, который тестируется; нет изменения controller guard.
- AC-06: focused159/160/161/162 suites, format/check, обе сборки и независимое
  ревью привязаны к SHA. CI и живые критерии остаются открыты до проверки.

Архитектор уточняет seam до независимого плана. Затем reviewer, commit
контракта, RED, минимальное исправление, тот же GREEN, финальное ревью/CI.
Задача не закрывает #148 и не доказывает задержку1сек. Откат — revert PR.

## Архитектурный seam до RED

Архитектор этапа architect176 (агент northstar_gap), писатель root.
Спецификации #159/#160 определяют generation как доверенную версию
наблюдения в диапазоне, не требуют её равенства во всём grant. Увеличение
версии capture совместимо с ними. Контекст grant и счётчик отмены executor
остаются отдельными сущностями. Строгий `>` controller неизменен.

### Механическое выделение

Отдельный атомарный commit только для тестируемости до RED: малый
Foundation-only SystemUIObservationPublisher в отдельном файле. Он не
содержит AX, очередей, таймеров, provider, retry или новых execution ports.
Владелец — serial worker native source. Новый файл включить в существующие
явные списки swiftc без изменения опций и expectations.

API:

- init?(generation:Int=0): failable внутренний вход, принимающий ровно
  0..9007199254740991; неверный seed даёт nil без trap. Source использует
  доверенный seed 0. Внешнего wire/config нет.
- advanceForAuthorization(): прежнее увеличение после проверки grant.
- advanceForRevocation(): прежнее увеличение при revoke.
- make(ui:contextRef:capturedAt:expiresAt:now:deadline:):
  SystemUIObservation? из исходных полей, с прежними проверками времени.

Механическая версия меняет generation только двумя advance-методами;
make использует текущее значение без увеличения. Source authorize/revoke
переносят вызовы один к одному. Actual capture непосредственно вызывает
make и возвращает его DTO внутри прежнего Frame. Старый приватный счётчик
source удаляется. Нет второго конструктора observation с другим счётчиком.
Now — инъецированная closure `() -> TimeInterval`, а не одна заранее
вычисленная метка. Make сохраняет исходный порядок: конструктор DTO, затем
`now() < expiresAt`, затем отдельный `now() < deadline` с прежним short-circuit.
Это два clock read при успешном первом сравнении; при его отказе второго
нет. Source сохраняет исходный порядок `!failed → current(context) → UI →
make`; AX-чтения, current guards и момент capturedAt не переставляются.

Механический diff не переставляет native проверки/отмену и не меняет
claim/send/verify. Новые защитные условия, семантика overflow и увеличение
при make относятся к исправлению после RED. Исходная достижимая семантика
сохраняется; init нужен только для задания корректной граничной версии.

### Причинный RED

Независимый тест использует production publisher в fake AX источнике
SystemUISource/AuthorizationSource. Две успешные make одного grant дают
новые snapshotID, но одинаковые generation. Stateful fake меняет выбранную
цель после настоящего claim и строит post-action DTO тем же publisher.
Настоящие executor/controller/composition дают unknown/staleContext после
send=1 и до второго planner call.

Проверяются обе стороны: source выдаёт равные версии, композиция отвергает
результат. Ожидания регрессии — строгий рост версий и полный succeeded,
поэтому на прежней семантике они падают. После исправления эти же ожидания
не меняются. Тест не меняет controller guard и не дублирует generation+=1.
Native wiring подтверждает независимый diff/review: capture действительно
использует тот же make. Один GREEN fake с собственным счётчиком не RED.

### Исправление после RED

Успешная make выдаёт следующую строго большую версию. UI/snapshotID/context
берутся из прежнего source, publisher их не перепривязывает. Кандидат DTO
проверяется до изменения счётчика; nil из конструктора/временных guards не
публикует снимок. Пропуски вследствие authorize/revoke допустимы.

Максимум 9007199254740991 включён. Если следующая версия не представима,
make возвращает nil, без wrap/reset/публикации старого номера. Authorization
при исчерпании даёт отказ; Bool advance и обработка source добавляются
только в исправлении. Revoke всегда очищает grant, candidate, frames и
latestObservation даже при максимальном номере. Номер остаётся на максимуме,
не trap; новый grant/make невозможны до нового владельца сессии. Сам счётчик
не является механизмом отзыва.

Failed native capture не вызывает make. Отмена после make до доставки
отвергает результат прежними executor cancellation-generation guards.
Потреблённый номер не откатывается, старый снимок не делается свежим.
Счётчик отмены не подменяется wire generation. Нет публикации после revoke.
Все исходные revalidation, сроки, identity и atomic permit сохраняются.

### Передача

Готово к независимому плану. После принятия точного контракта/плана разрешить
extraction commit. Reviewer проверяет механичность до RED. Tester закрепляет
SHA extraction/тестов/ожиданий. Затем разработчик меняет только publisher и
bounded overflow обработку. Код, AX/runtime и модель этим документом не
запускались. Extraction не принимает #176 и не снимает native/live ворота.
