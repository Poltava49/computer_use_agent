# Независимый план проверок голосового старта

Issue194. Tester test190191. Writeraccepted spec SHA256:
b96066d4ddc9fb73610c2838cc8db431d6026df05f7248bb06d8d47e51ebff9a.
Реализация запрещена до независимого precode review.
Рабочий стол, hotkey registration, микрофон, AX, модель и ключи не запускать.

## AC-01 — чистая таблица edge/phase

Foundation-only Swift binary с fake host. Полное произведение pressed/released
и unavailable/idle/recording/busy: первый press start/stop/none по контракту;
held=true после первого press, каждый repeat none; release held=false и none.
Последовательности idlepress→recordingrepeat→busyrepeats→release→busypress;
unavailablepress→idlepress без release; release в каждом состоянии и двойной
release. Изменение phase само не вызывает intent. Начальное held=false.

## AC-02 — controller и собственная регистрация

Fake VoiceStartRegistration записывает install/remove и сохраняет callback.
Ready/conflict/unavailable, callback внутри install до возвращения ready,
повторные activate, suspend/resume до activate и после failure, shutdown до
activate/после каждого outcome/повторныйshutdown. Install≤1, remove≤1 только
ready. Failed/unknownremove не запускает повторную install. Late callback
после shutdown и сохранённый callback старой generation не вызывает host.
Все MainActor, callback синхронный; hostclosure счётчики start/stop.

Pure VoiceHotKeyEvent.decode: exact class0x6B657962/signature0x53414D41/id194,
kind5→pressed/kind6→released. Wrongclass/kind/signature/id combinations nil.
Real SystemVoiceHotKey(api:fake VoiceHotKeyAPI) lifecycle: handlerinstall then
keyregister; handlerfalse→unavailable/no register; conflict/unavailable→only
ownhandlerremove, cleanupfalse→unavailable. Readyremove закрываетcallbackgate,
unregister+removeHandler оба по одному даже приfalse. Repeatinstall/remove
не создаютnativecalls; callbackfromsavedfake afterremove ignored.
Fakeclosures вызываются вместо Carbon OS функций; factorynative только
source/compile reviewed, никаких настоящих shortcutregister/remove.

## AC-03 — общий путь и сохранение активного окна

Host-integration fakes: idlepress вызывает существующий begin ровно1;
recording/busypress существующий stop ровно1, не создаёт вторую задачу/mic.
Проверить mapping terminating/noowner→unavailable, recording→recording,
ownerbusyincludingcleanup/quarantine→busy, иначеidle. Кнопки вызывают тот же
begin/stop; begin проверяет terminating. Подключение только --computer-use.
Source/compile проверки: panel orderFrontRegardless без activate/makeKey;
обе build configurations включают файлы, legacy режимы неизменны.

## AC-04 — жизненный цикл и прежние допуски

Fake phase/registration/host callbacks: suspend перед stop на sleep/resign;
resume не вызывает start/stop и не сбрасывает held. Lostrelease sequence не
создаёт auto-recording; новый полный press/release нужен для переармления.
Close вызывает stop и сохраняет регистрацию; новый отдельный press разрешён.
Termination инвалидирует/shutdown до stop; поздние callbacks игнорируются.
Hotkey не получает consent/actionaccept callback и не обходит strict Саманта,
speech/mic/AX/window/provider/action checks. Error permission не autoreties.
Проверить source integration с прежними generation/owner правилами.

## AC-05 — проверки, свидетельства и предел

Независимые Swift policy/controller tests и hostintegration fakes;
compile ограничен прежними native budget, без запуска AppKit/hotkey adapter.
make format/check; нормальная и FAST сборки только compile; source review,
exact-head CI. Pins source/spec/plan/tests и exit/log приложить к report.
Реальные shortcut/GUI/mic/model и latency остаются NOT_RUN/UNKNOWN до живой
проверки. Compile не является доказательством физического hotkey/фокуса/TCC.
Контракт и ожидаемые значения при отказе не ослаблять.
