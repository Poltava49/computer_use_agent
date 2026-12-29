# План проверки отдельного стенда прокрутки

Issue #201. Tester mvp_blockers. Принятая спецификация SHA256:
3bc23595df3a52bb688d84d8b846fd6636593b0b8f761a8a0b68b78e006a8cfa.
Writer root, architect/developer voice194, reviewer mvp_fast_track.
Standard, defect=false: причинный RED не требуется. До независимого precode
не создавать реализацию или новые проверки. План не меняет config или #191.

## AC-01 — геометрия и стандартный AppKit

После реализации проверить полный новый source и diff относительно принятого
base. Единственное окно; обычный NSScrollView с вертикальной прокруткой,
document view 680×1000 и viewport высотой240. Верхний обычный NSSearchField
находится в начальном viewport; нижний checkbox — полностью ниже viewport.
Проверить арифметику frame/constraints и исходный scroll origin после layout,
учитывая flipped document и толщину border/scroller. Не принимать простое
наличие NSScrollView как доказательство нужной геометрии.

У поля seed «first seed», label config.first; у checkbox начальный false и
label config.second. Только стандартные AppKit controls, без переопределений
accessibility actions/visible metadata и без собственных AX providers.
Никакие обработчики Саманты, special labels и новые controller actions не
добавлены. При закрытии последнего окна fixture завершается.

Это compile/source review, не живая проверка: AppKit/AX роли, доступность
scroll actions, AXVisibleChildren и физическая видимость остаются NOT_RUN.
Наличие стандартного control не доказывает OS capability.

## AC-02 — существующий config и границы данных

Сравнить GeneralLiveFixtureConfig.swift, GeneralLiveFixture.swift, browser
fixture/generator и прежние build/check files с exact base: они неизменны.
Запустить существующие чистые Foundation GeneralLiveFixtureConfigChecks и
Python fixture checks. Проверить прежние корректные first/second/reverse,
trim/Unicode64/bytes256, strict keys/boolean, file4096 и ошибки загрузки.
Не добавлять новых требований уникальности labels, coercion или ограничения
старого parser ради стенда. reverse=true и false остаются допустимыми по
старой схеме; спецификация #201 не требует менять роли/позиции first/second.

Source review main: ровно один argument path, существующий load, любой
неверный ввод завершается прежним fixture_invalid_input/exit2 до запуска
NSApplication, без argv/config/error dump. Сам fixture не исполнять даже с
invalid arguments в CI. Проверки config выполняются отдельным Foundation
binary, который не содержит AppKit fixture main.

Проверить отсутствие сети, model provider, clipboard, чтения посторонних
файлов, recents/autosave и target/action отправки текста. Поле не сохраняет
изменения между запусками; checkbox не запускает действие вне своего окна.
Файлы config для проверок только synthetic в owned temporary directories.

## AC-03 — отдельный build и честная ручная приёмка

После source review выполнить sh -n нового builder, затем реальную сборку
только нового owned bundle. Проверить точные compile inputs: новый fixture
и существующий config, без wildcard или native application sources;
warnings-as-errors. Исходники и конфигурацию окружения Саманты не менять.

Новая meaningful compile-only проверка:
`tests/native/voice_trial/run-scroll-live-fixture-checks.sh` и при необходимости
её отдельный Python checker. Проверка строит новый bundle, проверяет regular
executable/Info.plist, CFBundleIdentifier
org.computer-use-agent.scroll-live-fixture, LSUIElement именно false,
CFBundlePackageType APPL и отдельный путь build/scroll-live-fixture.
Сверить отсутствие пересечения output с app Саманты и bundle #191.
Проверить codesign --verify --deep --strict и Signature=adhoc без Authority.
Не вызывать open, app executable, security, TCC API или модель. Source audit
перед запуском builder обязателен: metadata после сборки не доказывает
безопасность произвольных команд build script.

Compile timeout120s, packaging/signature command15s, общий builder180s;
при timeout завершать только owned process group и собирать bounded closed
exit/phase. Config binary runtime10s. Не перезаписывать старые 191 отчёты:
свидетельства имеют префикс201 и новый owned artifacts directory.

В ручной матрице указать separate exact source/binary/config hashes и шаги:
изначально верхний ввод видим, checkbox вне viewport; голосовое поручение
прокрутить к нижнему элементу; явное подтверждение и fresh visible проверка;
ввод/checkbox/соседние элементы не изменены непрошенным действием. До отдельной
разрешённой живой пробы live=NOT_RUN, latency=UNKNOWN. При отсутствии реальной
AX scroll/visibility capability итог BLOCKED_CAPABILITY, без fake handlers,
координатного обхода или ручного изменения вместо действия Саманты.

## AC-04 — регрессии, review и граница результата

Новый mandatory native runner включить в native CI явно, без conditional
exists/skip. Выполнить новый compile-only checker, существующий general-live
fixture runner, config/unit/integration checks, make format и make check.
Любой недоступный запуск отмечать NOT_RUN, а не PASS. Проверить полный diff,
source/config/binary pins, exact commit SHA, independent tester report и
exact-head review/CI. Новый runner не утверждает успех голоса или AX.

Тесты и reviewer не меняют исходники стенда. При нарушении вернуть developer
воспроизводимый результат; при противоречии спецификации не менять ожидаемое
значение без writer/architect и повторного независимого precode.
