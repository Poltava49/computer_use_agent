# Голосовой старт без мыши

Issue #194. Writer root, architect live191. Standard, defect=false.
Dependency base:212dfd708fba1cf4cd3e914f464926814df05417, CI52282017396 SUCCESS.
Ветка feat/194-voice-start, worktree194-voice-start. Primary main старее;
его не использовать как source и не переносить в него незавершённый код.
Сертификатная ветка STOPPED: no keychain/unlock/sign/install/TCC mutation.

## Цель и граница

В general mode пользователь нажимает ⌃⌥Space над текущим приложением,
говорит «Саманта» и свободное поручение. Сочетание запускает существующий
begin(); повторное отдельное нажатие во время записи или задачи вызывает
существующий stop(). Постоянного фонового микрофона нет. Это локальная
обработка одного зарегистрированного OS-hotkey во всех приложениях,
не local-only NSEventmonitor, который требует фокуса Саманты.

Только general mode --computer-use. Не менять wake/STT/model/action/grant/
confirmation контракты, лимиты, разрешения или алгоритмы результата.
Hotkey не подтверждает наблюдение окна или предложенное действие.
Не добавлять eventtap, raw keyboard monitor, Input Monitoring, клавиатурный
логгер, автозапуск, конфигуратор сочетаний, новый provider или новые команды.
Кнопки «Начать»/«Стоп» остаются тем же доступным fallback.

## Замороженный API ядра

Новый Foundation-only native/voice_trial/VoiceStart.swift:

- enum VoiceStartEdge: Equatable { case pressed, released }
- enum VoiceStartPhase: Equatable { case unavailable, idle, recording, busy }
- enum VoiceStartIntent: Equatable { case none, start, stop }
- struct VoiceStartPolicy с private(set) var held=false;
  mutating func receive(_ edge:VoiceStartEdge, phase:VoiceStartPhase)
  ->VoiceStartIntent.

Released всегда held=false и none. Первый pressed устанавливает held=true;
если held уже true, none. Первый pressed при idle ->start; при recording/busy
->stop; при unavailable ->none. Смена phase не превращает удерживаемую клавишу
в новое нажатие. Действие только на press-edge; release сам не запускает ничего.

@MainActor protocol VoiceStartRegistration: AnyObject:
install(_ callback:@escaping @MainActor(VoiceStartEdge)->Void)
->VoiceStartAvailability; remove()->Bool.
VoiceStartAvailability: Equatable { ready, conflict, unavailable }.
Install ready означает одну активную собственную регистрацию+handler;
частичная ошибка откатывает только собственные ресурсы до возврата ошибки.
Remove true означает оба собственных ресурса сняты; false unknown cleanup.
У чужих регистраций нет remove/replace/override; при ошибке нет автоповтора.

@MainActor final class VoiceStartController:
init(registration:any VoiceStartRegistration,
     phase:@escaping @MainActor()->VoiceStartPhase,
     start:@escaping @MainActor()->Void,
     stop:@escaping @MainActor()->Void)
activate()->VoiceStartAvailability; suspend(); resume(); shutdown()->Bool.
Activate вызывает install не более одного раза за lifetime, повтор возвращает
прежний outcome. Install callback синхронно сериализован MainActor; до ready
и при suspend/aftershutdown effective phase unavailable. Controller передаёт
каждый edge через policy, затем вызывает start/stop не более одного раза.
Suspend/resume сами не включают микрофон, не начинают задачу и не очищают held.
Resume только возвращает ранее ready регистрацию; не повторяет failed install.
Shutdown сначала инвалидирует generation и отключает callbacks, затем один
remove если ready; repeated shutdown возвращает прежний Bool без remove.
Late callback после shutdown или от иной generation ничего не делает.
Unknown cleanup не даёт нового activate/recording; callback storage остаётся
живым до завершения процесса, чтобы не создать dangling native pointer.
Ядро не зависит от Carbon/AppKit и тестируется fake registration/host closures.

## Native test seam до кода

В VoiceStart.swift добавить pure VoiceHotKeyEvent.decode(eventClass:UInt32,
kind:UInt32,signature:UInt32,id:UInt32)->VoiceStartEdge?. Exact class0x6B657962
(keyb), signature0x53414D41, id194; kind5 pressed/kind6 released; иначе nil.
Это лишь decoder своих зарегистрированных событий, не raw keyboard listener.

@MainActor struct VoiceHotKeyAPI содержит четыре injected closure:
installHandler:(@escaping @MainActor(VoiceStartEdge)->Void)->Bool;
registerKey:()->VoiceStartAvailability;
unregisterKey:()->Bool; removeHandler:()->Bool.
SystemVoiceHotKey.init(api:VoiceHotKeyAPI) позволяет synthetic native lifecycle
без вызовов OS; production static VoiceHotKeyAPI.native() в Carbon source
создаёт только storage до install, без регистрации при import/init.
Factory/native callbacks применяют exact decoder до передачи edge.

SystemVoiceHotKey installHandler один раз, затем registerKey один раз; при
ошибке handler ->unavailable/no register. Register conflict/unavailable вызывает
только remove собственного handler один раз; cleanupfalse ->unavailable.
При partialnativefail сам factory сохраняет/снимает только созданные handles,
не освобождает живойcallbackstorage при неизвестном teardown. Remove ready
сначала закрывает callback gate, затем один unregisterKey и один removeHandler
(оба даже при первом false), result conjunction. Повторные install/remove
возвращают сохранённый результат без новых native calls. Fake API проверяет
этот реальный adapter lifecycle, а не только fake port controller.

## Native adapter

Новый SystemVoiceHotKey.swift: @MainActor final class SystemVoiceHotKey:
VoiceStartRegistration. Single ⌃⌥Space: virtual key49, modifiers controlKey|
optionKey, fixed signature0x53414D41 и ID194. Carbon RegisterEventHotKey с
kEventHotKeyExclusive, GetApplicationEventTarget и handler только
kEventClassKeyboard/kEventHotKeyPressed+kEventHotKeyReleased. Реакция лишь
после проверки exact signature/id/class/kind; остальные события not handled.
Никаких произвольных клавиш/текста/argv или записи вводимых данных.

SDK допускает exclusive registration и возвращает ошибку при existing key;
eventHotKeyExistsErr ->conflict, другие ошибки ->unavailable. Конфликт не
обходить другим сочетанием и не перехватывать чужую регистрацию. Host явно
показывает недоступность shortcut и сохраняет кнопки. Register/handler remove
только MainActor; callback synchronous, не очередь отложенных новых start.
Нативные handles принадлежат только этому adapter. Teardown failure закрывает
callback gate, не освобождает используемый callbackcontext; no retry/escalation.

## Подключение существующего приложения

GeneralComputerApp после успешной compose создаёт controller с weak callbacks
к своим begin()/stop(). phase unavailable при terminating/noowner, recording
при recording=true, busy при owner.busy=true (включая cleanup/quarantine),
иначе idle. Begin дополнительно проверяет !terminating. Controller не ведёт
собственный конкурирующий recording/task state. Кнопки вызывают те же методы.

При hotkey start panel можно orderFrontRegardless без activate/makeKey:
активное окно пользователя не меняется. Закрытая панель может вернуться по
новому press. Регистрировать shortcut до старта микрофона; только после
явного press begin вызывает существующий TrialSpeech.start с прежними
permission checks и deadline60. Ошибка разрешений не создаёт auto retry.
Busy press вызывает cancel/stop, никогда второе begin или подтверждение.

На sleep/sessionDidResignActive: suspend затем существующий stop. На
wake/sessionDidBecomeActive: resume без микрофона/задачи. Held не сбрасывать,
чтобы поздний repeat не стартовал новую запись. Closing panel вызывает stop,
но сохраняет shortcut для нового явного press. Termination: shutdown затем
существующий stop. Ошибки callback/late speech/model результатов остаются
отсечёнными существующими generation/owner правилами. Одно нажатие не может
превратиться в accept/подтверждение UI, повтор неизвестного эффекта запрещён.

## AC

- AC-01: pure press/release policy ровно по таблице фаз; autorepeat/held,
  phasechange и release не создают лишний start/stop.
- AC-02: controller+native single exact shortcut, MainActor/generation,
  install/remove не более одного раза, closed conflict/unavailable и owned
  cleanup; неизвестные events и late callbacks игнорируются.
- AC-03: general-only shared begin/stop wiring, idle start и busy cancel без
  второго task/mic, nonactivating panel; кнопки остаются fallback.
- AC-04: start только после явного edge; suspend/close/termination stop;
  resume без mic; OS speech/mic/AX/window/action permissions и strict wake
  не ослабляются, hotkey никогда не подтверждает действие.
- AC-05: независимые fake policy/controller integration cases, bounded native
  compile/source review, make format/check и exact-head review+CI. Реальные
  shortcut/GUI/mic/model и задержка отдельно NOT_RUN/UNKNOWN до live согласия.

## Проверки и риски

Тестировщик владеет своим планом/тестами, не этот architect. Fake callbacks
проверяют registrationfault/partialcleanup/unknownremove, repeated activate,
held phasechanges, suspend/resume и queued stale callbacks. Compile только
проверяет SDK/API/link, не выдаётся за реально нажатый shortcut. Нативную
регистрацию не запускать как побочный эффект тестов. Native callback decoder
может иметь pure seam для class/kind/signature/id без отправки OS events.

Риски: конфликт с другой программой, SecureInput/system policies, потерянный
release при session switch (первый цикл press/release может только переармить),
Carbon compatibility и слабые AX данные остаются live предположениями.
OS-hotkey event не доказывает физический ввод; он лишь запускает speech с
прежними permission checks, а не действие ОС без подтверждения. Новая подпись
не требуется для подготовки кода; фактическое удержание TCC не заявляется.
MVP, непрерывный wake и цель1с этим issue не объявляются достигнутыми.
