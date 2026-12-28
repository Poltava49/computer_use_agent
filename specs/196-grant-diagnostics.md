# Диагностика допуска окна

Issue #196. Critical, defect=true. Writer root, architect install190.
Base `212dfd708fba1cf4cd3e914f464926814df05417`, exact CI PASS; main старый.
До кода: writer acceptance, independent plan/precode и causal RED.
Не менять safety checks, бюджеты, strict wake, подпись или установщик.

## API и атомарность

Новый Foundation-only SystemUIGrantResult.swift определяет:

```swift
enum SystemUIGrantStage: String, Equatable, Sendable {
    case offer, authorize
}
enum SystemUIGrantReason: String, Equatable, Sendable {
    case denied, stale, unsupported, expired, cancelled, busy, unknown
}
struct SystemUIGrantFailure: Error, Equatable, Sendable {
    let stage: SystemUIGrantStage
    let reason: SystemUIGrantReason
    var code: Int { /* fixed mapping below */ }
}
typealias SystemUIWindowOfferResult =
    Result<SystemUIWindowOffer, SystemUIGrantFailure>
typealias SystemUIWindowAuthorizationResult =
    Result<Void, SystemUIGrantFailure>
```

SystemUIAuthorizationSource получает sync offerWindowResult(deadline:) и
authorizeWindowResult(_:taskDeadline:deadline:), первый аргумент UUID,
результаты соответственно offer/authorization выше. ComputerWindowGrantPort
и executor получают те же async методы. Owner использует typed methods.
Старые методы оставить; default typed implementation вызывает старый один
раз и maps value/true→success, nil/false→unknown с правильным stage.
Native source override typed methods, старые могут unwrap без рекурсии.
Никогда не читать lastReason для grant. Failure формируется текущей веткой
той же serial worker операции. Нет нового mutable «последнего result».
Wrong stage→expectedStage/unknown. Opaque AX nil/error всегда unknown,
если отдельная текущая проверка не доказывает конкретную причину.

Denied только текущий AXIsProcessTrusted=false; stale только доказанная
смена candidate token/PID/launch/window/document; unsupported только явно
проверенная структура/ambiguity/bounded fields/generation exhaustion;
expired только finite clock>=deadline/taskDeadline; busy только прежние
working/revoking/gate/locked. Invalid clock/unsupported source→unknown.
После await generation mismatch→cancelled раньше любых других результатов,
потом invalid clock→unknown, expiry→expired, затем атомарный outcome.
До worker expiry раньше busy. Никаких дополнительных captures/retries.

## UI и журнал

Pure ComputerPresentationText.grantFailure(_:SystemUIGrantFailure)->String
и wakeRejection(_:TrialPlan.Rejection)->String. Фиксированные grant тексты:

- denied: «Разрешите Саманте «Универсальный доступ» в настройках macOS.»
- stale: «Окно изменилось. Повторите команду для нужного окна.»
- unsupported: «Это окно пока не поддерживается.»
- expired: «Время ожидания доступа истекло.»
- cancelled: «Остановлено.»
- busy: «Дождитесь завершения предыдущей операции.»
- unknown: «Не удалось проверить доступ к окну. Причина неизвестна.»

Префиксы offer «Выбор окна: », authorize «Допуск окна: ».
WrongWake «Начните с отдельного слова «Саманта».»; missingRequest
«После «Саманта» произнесите поручение.». Owner один раз вызывает entry;
parser не менять, oversized остаётся wrongWake. Rejection до offer.
Человеческий consent отказ сохраняет прежний общий текст, не системный denied.
После typed failure прежний cancel/revoke cleanup, затем конкретный статус;
controller/provider не запускаются. Late callback не заменяет Stop/new status.

TrialLog.Event добавить generalOfferFailed/generalAuthorizeFailed с rawValue
соответственно general_offer_failed/general_authorize_failed. Wake использует
existing wrongWake/missingRequest. Failure.code: denied1/stale2/unsupported3/
expired4/cancelled5/busy6/unknown7. Stage определяется Event, wake code nil.
Owner.compose последний параметр diagnostic: (TrialLog.Event, Int?)->Void
с default { TrialLog.record($0, code:$1) }. Fake собирает enum/code в памяти.
Ровно одно событие на текущий отказ; late failure после Stop не текущий отказ.
Без voice/request/token/app/title/PID/URL/AX text/payload/reasoning/rawerror.
Consent entry проверяет fake presenter: nil offer не изображает показ consent.

## AC и seams

- AC-01: strict types/stage и conservative defaults не используют lastReason;
  outcome не смешивается с последующим revoke/другим вызовом.
- AC-02: native/executor выдают только доказанные причины; opaque AX unknown;
  cancellation dominates late delivery; прежние checks/сроки сохранены.
- AC-03: owner показывает typed stage/reason offer/authorize, сохраняет
  cleanup/busy; после отказа нет controller/provider или лишнего consent.
- AC-04: wake причины различимы без изменения parser; fixed event/code без
  raw canary; late callback не перезаписывает Stop/new operation status.
- AC-05: независимый causal RED потери причины, тот же GREEN; pure/fake
  integration, normal/FAST compile, make format/check, source review/exact CI.
  Actual AX/voice/UI только с отдельным согласием; live NOT_RUN, latency UNKNOWN.

Fake source выдаёт typed failure и независимо меняет lastReason до доставки;
настоящий executor сохраняет result, cancellation меняет его на cancelled.
Fake grant/presenter/diagnostic проверяют owner order/тексты/entrycount/privacy;
clock/scheduler прежние, без sleep/AX/model. Native ветки требуют source review,
fake не доказывает OS reason. При необходимости testability extraction —
отдельный механический commit после precode, затем immutable RED до fix.
Менять только result types/general source/executor/owner/presentation/TrialLog
и test/build lists. Legacy Speech/TrialPlan semantics/guards не менять.
Откат — revert PR. Это диагностика, не изменение политики допусков.
