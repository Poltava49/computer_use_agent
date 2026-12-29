# Локальный стенд прокрутки

Issue #201. Standard, defect=false. Writer root, architect voice194,
developer voice194, tester mvp_blockers, reviewer mvp_fast_track.
Base #191 b923967dd2c7a58eb62728bcd078c8418bc3d6da.

## Цель и границы

Добавить отдельный стандартный нативный scroll-стенд для блока C быстрого
трека. Существующие браузерный/нативный стенды #191, их API, отчёты и исходники
Саманты не менять. Никаких специальных обработчиков в приложении Саманты.

Новый tests/native/voice_trial/ScrollLiveFixture.swift использует AppKit:
одно окно с обычным NSScrollView, вертикальная прокрутка, content document
NSView с высотой1000 и шириной680, viewport высотой240. Верхний обычный
NSSearchField с accessibility label config.first и seed «first seed», нижний
обычный checkbox NSButton с label config.second и начальным false расположен
далеко ниже viewport. Document view может быть flipped для устойчивой геометрии.
Исходное положение сверху, после layout. Не писать собственные accessibility
scroll/action/visible handlers, не объявлять отсутствующие у ОС capabilities.
Если стандартный AppKit не предоставляет нужные AX действия/visibility,
живая проверка остаётся BLOCKED_CAPABILITY; стенд не подгонять под исполнителя.

Конфигурация загружается существующим GeneralLiveFixtureConfig, без изменения
его схемы или лимитов; нужен ровно один argument path. Некорректный ввод —
прежняя закрытая fixture_invalid_input/exit2, без вывода argv или данных.
Не загружать сеть, модель, clipboard, пользовательские файлы или секреты.
Приложение читает только указанную оператором synthetic config. Без автосохранения
вводимых значений, recents или поиска; обработчиков отправки текста нет.
При закрытии окна приложение завершается. Стенд не управляет другими окнами.

Отдельный tests/native/voice_trial/build-scroll-live-fixture.sh компилирует
два точных Swift source (new fixture и существующий config) warnings-as-errors
в свой build/scroll-live-fixture/Scroll Live Fixture.app с отличным bundleID
org.computer-use-agent.scroll-live-fixture, LSUIElement=false. Собственный
каталог build не пересекается с app Саманты или принятым #191 bundle.
Только локальная ad-hoc подпись; не обращаться к сертификатам/Keychain,
не устанавливать, не запускать GUI и не менять TCC из build/CI.

## AC

- AC-01: отдельный стандартный scroll UI имеет исходно видимый верхний ввод
  и нижний checkbox вне viewport. Нет custom AX handlers или controller logic;
  существующие fixture191 и appСаманты неизменны. Live пока NOT_RUN.
- AC-02: строгая существующая config используется без расширения/ослабления;
  labels остаются данными, ввод и конфигурация не записываются/не передаются.
  Ошибка input закрытая, эффектов вне собственного окна нет.
- AC-03: build только отдельный ownedbundle/source/config, normal compile
  warnings-as-errors и ad-hoc verify; не запускать fixture, модель или TCC.
  Документирована ручная проба scroll→freshvisible и запрет заявлять успех
  при неподдерживаемой ОС capability. Старые отчёты не перезаписываются.
- AC-04: независимые plan/precode, existing config/unit/integration checks,
  новый meaningful build/source-boundary check, makeformat/check, exact review/CI.
  Никакой fake live приёмки. Полный голосовой MVP и latency открыты.

Связать новый стенд с матрицей приёмки быстрого трека. Откат — revert PR.
