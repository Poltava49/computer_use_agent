# Приоритет SIGTERM с подтверждённым результатом очистки

Issue #215. Critical, defect=true. Writer/developer voice194, architect root,
tester mvp_fast_track, reviewer review194_201. Активная ветка
`fix/215-cleanup-outcome`, base207 `21c92946c68ea4e47b561c6f223408bfa39dd205`.

## Причина и принятое уточнение

Пользователь подтвердил: SIGTERM даёт143 после успешной очистки; ошибка очистки
сохраняет1. Ошибка очистки не должна становиться успешным завершением.
Старые тесты base207, ожидаемые коды, таймауты и проверки закрытия неизменны.

Предыдущий вариант215v1 не принят полностью и не интегрируется. Его historical
worktree `215-sigterm-late-error` остаётся на201c3abb. Там полный check
обнаружил
контрпример: `test_signal_during_work_or_failed_cleanup[cleanup_error]`
требует1,
а v1 вернул143. История RED/GREEN и frozen35 SHA996dd783… сохраняется отдельно;
она не доказывает принятый здесь уточнённый контракт. Точная удалённая ошибка
CI UNKNOWN. Запрещены догадки по тексту, типу, traceback или названию coroutine.

## Границы изменений

Допустим один малый чистый внутренний cleanup_state.py для ledger/receipts,
если это отделяет ответственность; lifecycle сохраняет facade APIs для тестов.

Публичные supervise(operation)->None, stop_event и существующие CLI mappings
не меняются. Разрешены lifecycle, полные owner finally в macos_cli,
selected_checkbox_cli, window_cli, checkbox_review_cli, checkbox_picker_cli,
window_picker_cli, owned pipe_input finally в stdio_input; только отметка
ошибки до существующего подавления в двух ветках macos._worker и в
WindowSession.close. Дополнительно допустим только тонкий наблюдатель выхода
SDK context manager в stdio_input, без изменения SDK. Новые изолированные
проверки допустимы после precode.

Не менять provider/SDK internals, GUI, модели, ASR, guards, permissions,
протокол, сроки, количество операций/owners/cancellation, stop/context/signal
restoration и порядок existing cleanup. Не добавлять timer/retry/действия.
Новые события не пишутся в логи. Ошибки, голос и данные интерфейса не выводятся.

macos_cli TemporaryDirectory — отдельный владелец: его cleanup происходит
после прежнего inner finally и тоже обязан иметь receipt. Допустимо заменить
неявный with на явное acquisition и outer finally с temporary.cleanup ровно
один раз; порядок child/bridge → temporary directory и поведение без SIGTERM
сохраняются. Успех inner close не подтверждает успех удаления каталога.

SDK context exit в stdio_server выполняется раньше pipe_input finally.
Тонкий адаптер наблюдает именно __aexit__, отдельно от yield/body, передаёт
те же type/value/traceback и результат suppression без изменения. Ошибка,
которая идентична входящему объекту исключения, — passthrough body, а не
доказательство новой cleanup failure. Новая/неклассифицированная exit ошибка
даёт failed/unknown, не success; не анализировать сообщения, traceback или
состав ExceptionGroup. Успех позднего pipe close не стирает эту отметку.

## Доверенная классификация очистки

Малый внутренний ledger принадлежит одному supervise. Mutable state в отдельном
ContextVar разделяется с его дочерними задачами и retained workers через
существующий copy_context. Параллельные supervise не смешивают состояние;
token восстанавливается на всех прежних путях finally. Нет process-global flag.

Отдельный cleanup-phase ContextVar локален контексту задачи. Это не общий
active count ledger: поздняя ошибка read worker, захватившего phase=false,
не становится cleanup error, когда родитель вошёл в finally. Существующий
copy_context переносит phase вместе с ledger в настоящий cleanup worker.

Синхронный cleanup_scope() — внутренний context manager. Его ставят вокруг
полного тела каждого перечисленного owner finally, включая все вложенные
независимые finally. Это явная декларация происхождения cleanup, не inference
из обычного исключения. Вход регистрирует отдельную границу в ledger и
устанавливает task-local phase;
выход восстанавливает прежний phase token. Полный нормальный выход выдаёт
success receipt именно этой границы. Нормально завершённая пустая граница
допустима, когда владельцев не было. Общий успех требует полного подтверждения
всех зарегистрированных границ, а не одного успешного close. Pipe receipt
выдаётся только после фактических pipe.closed/fdclosed проверок.
Exception/ordinary ExceptionGroup внутри границы
даёт sticky failed и пробрасывается тем же объектом. Прерванная граница без
достоверного нормального завершения даёт unknown. Последующий success не
стирает failed/unknown. Незавершённая граница не является успешной. Отсутствие
receipt не доказывает успешную очистку при обычной поздней ошибке.

Failure marker — Handle.fail() из step API ниже либо эквивалентная внутренняя
функция — действует только в cleanup-phase собственного контекста. Её вызывают
до существующего преобразования ошибки worker в CancelledError: обе error
ветки macos._worker и error ветка WindowSession.close. Worker operation error
вне cleanup не классифицируется как cleanup failure. Только status, без
сохранения/печати текста исключения. Вызовы helper вне supervise не меняют
standalone поведение; исключения из scope пробрасываются как прежде.

Эта граница не ловит BaseException/bare except. CancelledError допускается
обработать явно для unknown, без новой отмены или смены terminal semantics
вне supervise. Не подавлять SystemExit/KeyboardInterrupt/mixed
BaseExceptionGroup.

## Terminal outcomes

Owned task удерживается до фактического завершения. request_stop/stop_event,
одна первоначальная cancel и retention при повторной внешней cancel прежние.

При SIGTERM:

- Обычная поздняя Exception/ExceptionGroup операции превращается в пустой
  ShutdownError from None только при полном trusted success receipt и
  отсутствии failed/unknown/активной cleanup границы. CLI143.
- Обычная поздняя ошибка при failed/unknown/отсутствии receipt пробрасывается
  исходным объектом. CLI1. Нельзя принять отсутствие failure flag за success.
- Любой recorded cleanup failed имеет приоритет, даже если _worker/close
  уже преобразовал исходную ошибку в CancelledError или внешний finally
  завершился нормально. Если исходная Exception уже недоступна, малый пустой
  внутренний CleanupError(Exception) даёт CLI1 from None. Unknown от начатой,
  но не завершённой границы также не даёт143.
- Success/CancelledError без ordinary late error и без recorded failed/unknown
  сохраняет прежний ShutdownError/143 после retention. Это совместимость
  существующего supervisor API, а не receipt для классификации late Exception.

Без SIGTERM прежнее поведение неизменно: обычные ошибки сохраняют identity,
тип и приоритет; внешняя cancel после успешного/Cancelled cleanup остаётся
CancelledError; существующая worker error sanitization неизменна. Ledger не
создаёт новых terminal ошибок на этих путях. finally handlers/ContextVar и
закрытие unstarted coroutine при installation failure прежние.

## Ограниченные step receipts и cancellation

Каждый cleanup_scope владеет только зарегистрированными steps/child scopes.
cleanup_step() регистрирует малый внутренний handle в ТЕКУЩЕЙ task-local
cleanup границе до начала существующей работы. Handle.complete() отмечает
фактический успешный результат, Handle.fail() защёлкивает failure; повторные
отметки не снимают failure/unknown. Вне cleanup-phase handle инертен. Не
создавать framework, новые ресурсы, awaits, clocks или IDs с энтропией.

macos._worker регистрирует step перед существующим retained work и отмечает
complete только после действительного успешного task.result. Ошибку отмечает
fail до прежнего преобразования в CancelledError. WindowSession.close делает
то же для фактического завершения reader close. Pipe finally отмечает complete
только после реальных closed/fd проверок. Step принадлежит контексту запуска
cleanup, не переезжает в поздний read worker с phase=false.

Scope, выходящий через CancelledError, считается успешным только при наличии
хотя бы одного зарегистрированного step/child и success ВСЕХ его steps/children,
без active/unknown/failed. Иначе outcome unknown и143 запрещён. Нормальное
завершение scope даёт success только без recorded failed/unknown. Все полные
finally структурно сохраняют вложенное независимое закрытие последующих
владельцев. Поэтому SIGTERM во время cleanup_gate после успешного retained
close даёт143 по положительному receipt, а не по отсутствию ошибки.

SDK exit observer регистрирует собственный step/scope до прежнего __aexit__.
Для точного incoming object passthrough допускается узкий параметр incoming
у cleanup_scope или эквивалентный внутренний token: этот же объект не считается
новой cleanup failure; step подтверждается только после завершения exit.
Новые/неизвестные ошибки выхода дают failed/unknown. Обычная ошибка тела сама
не становится ошибкой cleanup. Прочие scopes не используют incoming exemption.
Никакого сравнения сообщений/traceback/group contents, нового BaseException
catch или изменения suppression/передаваемой тройки.

## Независимое воспроизведение и supersession

Новый causal RED нужен на actual base207 supervise и actual owned launch
finally. Подменяются только native/TTY seams и controlled serve lateerror;
внешние closed-owner receipts стенда доказывают, что фактическая очистка
завершена. Baseline импорт/collection успешны; actual runtime возвращает
ordinary error вместо требуемого ShutdownError. Missing helper API не RED.
Дополнительный existing cleanup_error subprocess по-прежнему требует1.

Старый v1 frozen35 не переносится в активную ветку и не поставляется: его
восемь широких SIGTERM ordinaryerror143 ожиданий без доказанного cleanup
несовместимы с уточнением пользователя. Это явная supersession отклонённого
контракта, а не смена старого base207 оракула ради PASS. Новый независимый
план обязан разделить operationerror+success receipt143, cleanupfailure1,
unknown/no receipt1 и неизменные success/cancel/nonSIGTERM пути. Все файлы
тестов base207 и их ожидаемые значения остаются byte-exact.

## AC

- AC-01: actual operation lateerror после доказанной успешной owned cleanup
  даёт143; cleanupfailure/unknown/no receipt не превращаются в143. Обе точки
  выхода _drain await/task.result, ExceptionGroup и повторная cancel проверены.
- AC-02: failed latch не теряется при worker/WindowSession masking, вложенных
  scopes или последующем success. Изоляция ledger и cleanup/context/handlers
  прежние; без SIGTERM identity/priority/cancellation неизменны, BaseException
  не получает нового broad catch. Нет новых действий, таймеров или повторов.
- AC-03: новый независимый spec/plan/precode и actual runtime RED до fix;
  тот же frozen regression GREEN после fix; все base207 тесты byte-exact,
  включая cleanup_error1/closed absent. Format/check, exact review/CI отдельно.
  История v1 сохранена, no install/GUI/model/API и remote cause UNKNOWN.

После writer/architect принятия независимый tester фиксирует план; после
independent precode создаёт causal RED. До этих этапов реализация запрещена.
Откат — revert только accepted215 range, без глобальной очистки окружения.
