# План проверки подтверждённого cleanup outcome

Issue #215, active215-cleanup-outcome, Critical, defect=true.
Writer/developer voice194, architect root, tester mvp_fast_track,
reviewer review194_201. Spec SHA256:
`55625bc9ed0ccf059c689db4b1ab5311a23c217ca1cd31a5c34760cc81d70e1b`.
Base207 `21c92946c68ea4e47b561c6f223408bfa39dd205`.
Этот план supersedes rejected215v1; старыеbase207оракулы не меняются.
Тесты только после independent precode, fix только после frozenactualRED.

## AC-01

Вход: Actualbase207supervise+actualwindow_picker_cli.launch with native/TTY
fake owners, controlledserve lateRuntimeError/ExceptionGroup afterSIGTERM;
externalallownersclosed; newreceipt success/failure/unknown/no receipt; await
and task.result exits, repeatedcancel.

Ожидание: Baseline actualruntime RED importsPASS no newhelperAPI; afterfix
sameownedlaunch143 only trustedcompletecleanup. Cleanupfailure/unknown/no
receipt never143; preserve ordinaryerroridentity where required.

Проверка: tests/unit/test_sigterm_cleanup_outcome_causal.py;
tests/unit/test_cleanup_receipts.py; actual owned readonly/production shutdown
tests

## AC-02

Вход: Nested/multiple receipt boundaries/steps, fail→complete and
latergoodscope, active/unknown, cancellation-with-successsteps vsnone/partial,
concurrenttask/workerphase isolation, pipefd/SDKexit/tempdir owners,
nonSIGTERM identity/restoration.

Ожидание: Stickyfailure/unknown across masking; cancel scope success only
allsteps complete; readworkerphasefalse cannot markcleanup;
ownledger/ContextVar restored; original
APIs/errors/suppression/order/timers/cancels unchanged; no Basecatch.

Проверка: tests/unit/test_cleanup_receipts.py; owner-boundary integration
tests with native/TTY/fd/SDK/tempdir seams; exactsource review

## AC-03

Вход: Accepted amendedcontract/plan/precode, frozenactualcausalRED beforecode,
sameGREEN, fullbase207testbytehashinventory, localfocused/fullformatcheck and
exactreviewCI.

Ожидание: Allbaseoraclesunchangedincludingcleanup_error1/closedabsent;
rejectedv1range+frozen35excludedbuthistoryretained; no skippedoracles/no
retrytobegreen; fullgatespending until evidence.

Проверка: frozen causal regression; base207tree/hash audit;
tests/integration/test_production_shutdown.py; make format; make check;
exactreviewCI

## Причинный baseline без нового API

Первый новый файл использует actual supervise и actual
window_picker_cli.launch изbase207, actual WindowSession cleanup workers.
Fake только _catalog/_terminal/NativeWindowReader и controlled serve.
Stand записывает собственные flags: reader/catalog/terminal фактически
закрыты поодному; serve вошёл и после отмены далcontrolledordinaryerror.
Не заменять launch/finally, WindowSession.close, macos._worker или supervise.
Перехватить loop signal registration/restoration, вызвать настоящий callback
вместо отправки реальных сигналов. Дождаться controlledcleanupgate прежде
release; supervisor не должен завершиться раньше. Повторный cancel/SIGTERM
не создаёт operation/cleanup/retry. Runtime baseline возвращаетRuntimeError
или ordinaryExceptionGroup вместоShutdownError после доказанногоallclosed.
Import/collection должныPASS. Этот actualruntimeRED pin/frozenhash нужен
доfix.
Новые helper APIs отсутствуют в этомcausal файле; их отсутствие не RED.

Отдельный supplemental matrix может использовать согласованную facade
lifecycle.cleanup_scope()/cleanup_step()/CleanupError. Его missingAPI доfix
не считаетсяcausalRED. Для alreadydone task.result допускается drainseam,
который лишь дожидается настоящейownedtask и оставляетеёresult supervisor;
это separatebranchcheck, не второеactualcausalдоказательство awaitpath.

## Таблица receipt и terminal outcomes

Проверить lateoperation RuntimeError/ExceptionGroup приSIGTERM:
все scopes/steps complete→ShutdownError143; failed→ordinary1; unknown,
active илиno receipt→ordinary1. ЕслиfailureужеmaskedвCancelledError,
получитьпустойCleanupError/1, не143. Originalordinaryobject сохраняетсятам,
где он ещёдоступен; ShutdownError/CleanupError не показываютrawchain.
Безordinaryerror иfailed/unknown сохранятьстарые success/cancel143без
нового требованияreceipt. NoSIGTERM: identity/type/valueordinaryerror/group
и прежнийcancelpriority; ledgerнепорождаетновыйterminalerror.

Scopes: нормальныйпустойsuccess; несколькоsteps; вложенныеграницы; failзатем
complete; failedchild затемgoodouter; unknownchild затемgoodouter;
activechild;
повторныеcomplete/fail не снимаютfailure. ScopeCancelledError безstep→unknown;
сcompletedallsteps/children→success; сpartial/failed/unknown→notsuccess.
Шаг регистрируется доработы и complete толькопосле фактическогорезультата.
Проверитьдваsuperviseпараллельно сразнымиoutcomes, tokenrestoration
иstandalone
helperвнеsupervise/cleanup-phase: инертен, обычноеисключениепрежнее.

Phaseизоляция: реальныйreadworker стартует доfinally сphasefalse, parent
входитcleanup_scope, workerпоздноошибается; этоoperationerror,
неcleanupfailed.
Реальныйcleanupworker сcopy_context phase=true приerror ставитstickyfailed
до_existing_cancelmask. Обе errorветкиmacos._worker иWindowSession.close:
cancelво времяretainedwork + latecleanupfailure + latergoodcleanup не143.
Сохранить прежнее подавление/cancellation самой границы, менятьтолькоledger.
Context/handler/_STOP/finally восстановлены
приsuccess/cancel/error/installfail;
unstartedcoroutineзакрыта. Sourceaudit: не добавленыBaseException/barecatch,
clocks/sleep/retry/extra cancellation/operations/новыеOSactions.

## Полные владельцы и внешние границы

Шестьownerfinally: macos_cli, selected_checkbox_cli, window_cli,
checkbox_review_cli, checkbox_picker_cli, window_picker_cli. Каждаяполная
граница включает всеnestedfinally впрежнемпорядке; receiptнельзяпоставить
послеодногоресурса, если следующийещёpending/fails. Проверитьпервуюошибку,
последнююошибку иnormal/cancel-successsteps; независимыепоследующиеclose
всёравновыполняются. Native/TTYstand только своиownedfakeowners, безdesktop.

TemporaryDirectory вmacos_cli — отдельныйfinalreceipt послеchild/bridge.
Fakecleanupfailure каталога послеуспешногоinnerclose не143, cleanup_once и
orderchild/bridge→tempdir сохраняются. NoSIGTERM erroridentityнеоборачивается.

Ownedpipefinally: проверять реальныйtemporarypipe/readFD, successfulreceipt
только послеclosed/fdclosed. Closeошибка, незакрытыйfd илиunknownне143;
позднийдругойsuccessнеснимаетoutcome. Без пользовательскихfd/буфера.

SDKobserver: fakeasynccontextmanager, actualstdio_inputadapter. Переданная
__aexit__ triple objectidentity иsuppressionresult неизменны. Normalexit,
suppressedbodyerror, exactincomingexceptionpassthrough, новаяexitException,
новаяordinaryExceptionGroup иCancelledexit. Incomingpassthroughнеfailure,
ноегоstepподтверждаетсяпослеexit; новая/неизвестнаяexitошибкаfailed/unknown.
Позднийpipe.close-successнеочищаетэтотlatch. No
traceback/message/groupcontents
inference, noSDKpatchinternals; все SDKseams толькоownedfakecontext.

## Проверки и supersession

Новыйmanifesthashinventory всехtrackedtestфайловbase207 до/после: байты
неизменны. Existingtest_production_shutdown cleanup_error: SIGTERMexit1,
.closedabsent, секреты/tracebackневыводятся; cleanup_gate143послеactualclose.
Existingreadonlyworker success/error сохраняют143, отсутствиеlateSuccess и
owners/fds/ttycleanup. Полныйmakecheck безослабленияпорогов/таймаутов/skips.

Rejectedv1 branch201c3abb/frozen35SHA996dd783… сохраняютсяисторически и не
cherry-pickятся вactive215/213. Явнаякарта: восемьoldgenericerror143ожиданий
безtrustedreceipt заменены acceptedunknown/no-receipt1 и explicit-success143;
остальныеbase207tests не заменяются. Не называтьv1целевые43PASSприёмкойv2.
Сохранить отдельные RED/GREEN/pins/source-review/fullcheck/review/CIстатусы.
RemoteCIexceptionUNKNOWN; live/desktop/model/API/install/TCCNOT_RUN.
Любойfailedgateостанавливает215/213; sourceизменениятолькопослепринятия
этогоплана/precode иactualfrozenruntimeRED. Fullcheck/Swift координируются.

## Вложенный supervisor

Начать inner supervisor во время активного parentcleanup_scope. Inner ledger,
phase иcurrent scope независимы: parentstep не получаетinnerreceipt, innerfail
неподменяетparentoutcome, outertokensпослеinnerвосстановлены. Этоsameper-owner
isolationoracle бездополнительныхресурсов. Послеfix actual unchangedreadonly
error143 обязателен: SDKadaptergroupunknownpolicy нельзяподменятьfakeclaim
обуспехе или анализомсоставаgroup.
