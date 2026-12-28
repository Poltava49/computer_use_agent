# Двухинтерфейсная приёмка общего голосового цикла

Issue #191. Critical, defect=false. Писатель root, архитектор live191.
Подготовительная зависимость — PR #189, exact base `4af71b7` с успешным
CI52270650840. В main прототип пока отсутствует. Эта задача не выполняет
слияние, установку, подпись или изменение основного приложения.

## Цель и границы

Подготовить минимальные собственные интерфейсы для живой проверки одной
установленной Саманты с `--computer-use`. Одни binary и prompt должны
принимать новые подписи и формулировки без изменения кода. Генератор стенда
не является обработчиком голосовых команд или адаптером конкретного сайта.

Подготовка не открывает Safari, native fixture, Саманту, микрофон, AX,
модель или сеть. Не используется private key. Live остаётся отдельным
разрешённым запуском на точно выбранных собственных окнах. Успех подготовки
не считается успехом голосового поручения или готовностью MVP.

## Минимальный API стенда

`tests/native/voice_trial/general_live_fixture.py` предоставляет
`render(first: str, second: str, *, reverse: bool) -> tuple[str, str]`:
HTML и JSON native-конфигурации. Это чистая функция без файлов и процессов.
Некорректные подписи или reverse не bool дают ValueError, без raw input.

CLI: `python3 .../general_live_fixture.py --first FIRST --second SECOND
--output DIRECTORY [--reverse]`. DIRECTORY создаётся эксклюзивно и содержит
ровно `page.html` и `native.json`. Существующий path, symlink или ошибка
записи не перезаписывает существующие данные; созданные этим вызовом файлы
и пустой собственный каталог удаляются при неуспехе. Родитель каталога
должен существовать. Нет запуска приложения, сети или фонового процесса.
Успех — exit0 без stdout/stderr. Ошибка API/CLI/IO — exit2, stderr ровно
`fixture_invalid_input\n`, stdout пуст. Нет значений аргументов и сырых
системных ошибок. CLI не пишет журнал.

Обе подписи очищаются от краевых пробелов; непустые, различны после
Unicode casefold, не более64 Unicode code points и256UTF-8 bytes каждая.
Unicode Cc запрещены. HTML экранирует текст и атрибуты. JSON содержит только
`first` и `second` (строки) и `reverse` (bool), UTF-8. Имена не становятся
командами, URL, кодом, путями или идентификаторами элементов.

HTML — самостоятельная страница с двумя независимыми обычными
`input type="checkbox"`, связанными подписями и начальными checked=false.
Нет JavaScript, внешних ресурсов, форм, ссылок, iframe или запросов.
CSP: default-src 'none'; form-action 'none'; base-uri 'none'. Reverse меняет
только порядок элементов. Нажатие должно менять checked одной цели;
соседний checkbox остаётся false. Реальная AX-семантика проверяется live.

`tests/native/voice_trial/GeneralLiveFixture.swift` компилируется отдельно
как минимальное AppKit-приложение. Подготовка создаёт собственный `.app`
bundle, а не только голый executable: `Contents/Info.plist` и
`Contents/MacOS/SamanthaGeneralLiveFixture`. CFBundleIdentifier —
`org.computer-use-agent.general-live-fixture`, CFBundleExecutable —
`SamanthaGeneralLiveFixture`, CFBundleName — `Samantha General Live Fixture`,
CFBundlePackageType — `APPL`. Эти значения отличаются от Саманты.
Info.plist хранится как `GeneralLiveFixture.plist` рядом с fixture sources.

`build-general-live-fixture.sh OUTPUT_APP` создаёт только новый собственный
non-symlink `.app` внутри заранее выбранного staging/temp каталога.
Existing OUTPUT_APP не заменяется. Компилирует config и AppKit entry,
копирует статический plist и использует только явную ad hoc подпись
`codesign --sign - --timestamp=none`, затем strict verify. Ни identity,
keychain, ни установленное приложение не читаются и не меняются.
Аргументы TRIAL_SIGNING_* не используются. По успеху exit0 без вывода;
неуспех даёт exit2 и только `fixture_build_failed\n`, cleanup только
созданного этим вызовом bundle. Shell wrapper вызывает минимальный
`general_live_build.py`: fixed subprocess calls с отдельными timeout120s
для compiler и15s для sign/verify; stdout/stderr команд не публикуются.
Подготовительный runner дополнительно ограничивает весь builder180s;
один outer timeout не заменяет отдельные budgets. Никаких запусков bundle.
Готовый fixture имеет нормальную bundle identity для NSRunningApplication,
но реальный SystemUIWindowOffer/AX не считается проверенным до live.
Единственный позиционный аргумент —
собственный `native.json`. Pure Foundation source
`GeneralLiveFixtureConfig.swift` предоставляет
`GeneralLiveFixtureConfig.parse(_ data: Data) throws -> Self` и
`GeneralLiveFixtureConfig.load(_ path: String) throws -> Self`; свойства
`first: String`, `second: String`, `reverse: Bool`. Ошибка —
`GeneralLiveFixtureConfig.Error.invalid`, без raw input/error details.
Проверки parser компилируются и выполняются отдельно без AppKit entry.
До NSApplication читается только этот regular
non-symlink файл, не более4096bytes, проверяются точные ключи/типы/границы.
Некорректный ввод — exit2, stderr ровно `fixture_invalid_input\n`, stdout
пуст, без создания окна.
Native проверяет непустые bounded подписи; distinct casefold и канонизация
выполняются генератором, единственным поддерживаемым производителем
конфигурации стенда. Самостоятельно отредактированная конфигурация не даёт
основания для положительной live-приёмки.

Окно содержит два непарольных editable `NSSearchField` с отдельными
accessibilityLabel и соседними видимыми подписями. Начальные значения —
фиксированные синтетические `first seed` и `second seed`. Reverse меняет
только порядок строк. Нет search action/delegate, recents/autosave или
network. Ввод не отправляет формы, не пишет файлы и не выполняет другие
действия. Значения и labels не выводятся в журнал. Закрытие окна завершает
только собственный fixture. Дополнительной автоматизации рабочего стола нет.

## Поддержка наблюдателя и границы доказательства

В текущем `SystemUIAXSource` AXCheckBox с AXPress и бинарным AXValue
соответствует press/checked. Native AXSearchField с непарольным доступным
AXValue и settable AXValue соответствует replace_text/text_equals.
AppKit accessibilityLabel должен попасть в title/description. Это ожидаемые
нативные роли; компиляция и HTML-parser не доказывают их наличие в Safari
или запущенном native окне. Неизвестная роль, protected/settable=false,
отсутствие свежего значения или смена контекста — реальный отказ live,
без ослабления контрактов, координатного обхода или ручного успеха.

`SystemUIBoundary.text` требует явного protection=false либо AXSearchField
при protection!=true. Обычный NSTextField без этих сведений может быть
отклонён. Fixture использует настоящий NSSearchField, не подменяет AX
metadata и не объявляет поддержку всех обычных полей ввода.

General поддерживает press/replaceText/scroll в пределах разрешённого
AX-контекста. Native key и screenshot/coordinate fallback не поддерживаются.
Две положительные пробы не доказывают поддержку scroll, всех приложений
или многошаговых поручений. Старый browser-trial в этой приёмке не включать.

## Сценарий живой проверки после отдельного согласия

1. Зафиксировать installed binary/source/prompt hashes и источник CI.
   После freeze выбрать новые synthetic labels и создать два разных
   комплекта конфигурации. Для Safari использовать page первого комплекта;
   для native — native.json второго, с reverse и другими подписями.
2. Открыть только выбранные свои страницу и окно. Для каждой попытки
   согласовать конкретный интерфейс и передачу ограниченного UI в Codex
   текущей подписки. Строгое отдельное начальное «Саманта». Нажать «Начать»,
   сохранить нужное окно активным, произнести свободное поручение.
3. Проверить окно/провайдера перед разрешением наблюдения и конкретное
   действие перед подтверждением. Safari: включить один новый checkbox.
   Native: заменить текст одного поля новым синтетическим значением.
   Вторая фраза — независимая перефразировка, без изменения binary/prompt.
4. Успех требует фактического эффекта и fresh checked/text_equals проверки
   приложения. Отдельно человек проверяет неизменность соседнего элемента.
   Успешный ответ модели, API send, распознавание речи или ручное изменение
   UI не считаются успехом команды.
5. Проверить отсутствие обращения, отказ window/provider grant, отказ
   action confirmation и stop до отправки: эффекта нет. Сменить активное
   окно после предложения до подтверждения: старая цель не получает эффект.
   Если безопасно воспроизвести unknown нельзя, оставить NOT_RUN; любой
   реально полученный unknown не повторять. Не создавать неизвестный исход
   опасным действием ради заполнения таблицы. Ошибки сохранять как ошибки.

## Закрытый отчёт и время

Результат подготовки содержит source/binary/fixture hashes, build/check
exits и отдельные `live=NOT_RUN`, `latency=UNKNOWN` до реального запуска.
В журнале живой попытки разрешены только ID, хеши, индекс интерфейса,
сценарий, закрытые исходы и числовые времена. Не сохранять голос, текст UI,
labels, пути/адреса окон, screenshot, токены или reasoning.

Для каждой попытки фиксируются `interface=safari|native`,
`scenario=positive|missing_address|deny_window|deny_action|cancel|stale|unknown`,
`outcome=NOT_RUN|VERIFIED|DENIED|CANCELLED|TARGET_CHANGED|UNKNOWN|FAILED`,
`effect=NOT_RUN|NONE|CHANGED|UNKNOWN`,
`neighbor=NOT_RUN|UNCHANGED|CHANGED|UNKNOWN`. Provider denial входит в
`deny_window` как отказ разрешения передачи UI и не запускает модель.
`VERIFIED` допустим только при свежем постусловии и `neighbor=UNCHANGED`.
Времена — миллисекунды либо null: speech→final, final→windowOffer,
humanGrant, grant→proposal, humanAction, dispatch→verify, speech→proposal.
Непубликуемые stages остаются null/UNKNOWN; ручной секундомер не заменяет
инструментальный замер. Время человека отдельно. ≤1s не объявляется
подтверждённым. Неудачи и NOT_RUN не удаляются из результатов.

## Критерии приёмки подготовки

- AC-01: чистый renderer/эксклюзивный генератор создаёт два безопасных
  собственных стенда с новыми bounded labels, обратным порядком и соседями;
  native fixture компилируется в отдельный ad hoc `.app` с собственной
  bundle identity без изменения Саманты или prompt.
- AC-02: сценарий связывает строгий голосовой ввод, window/provider grant,
  action confirmation, fresh effect и неизменность соседа на двух разных
  интерфейсах; до live результат не получает VERIFIED.
- AC-03: сценарии missing address/deny/cancel/stale/unknown раздельны,
  unknown не повторяется, unsupported key/coordinate/scroll evidence не
  маскируются; подготовка не объявляет эти живые проверки пройденными.
- AC-04: независимые offline renderer/config/exclusive-write/structure
  проверки, pure Foundation config-check runtime10s и compile-only native
  (каждый compiler budget120s), make format/check
  и exact review/CI не запускают app/model/AX/desktop/private key/network.
  Обычный security dependency audit в make check остаётся сетевой проверкой,
  но не получает UI/голос и не относится к fixture generator.
- AC-05: live consent для конкретных окон/провайдера отделён от подготовки;
  результат содержит только разрешённые поля, hashes/статусы/неизвестное
  время, без raw voice/UI/screenshots/secrets и без обещания MVP/≤1s.
