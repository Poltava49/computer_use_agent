# Конкретные часы macOS для native permit

Проект для [issue #58](https://github.com/Poltava49/computer_use_agent/issues/58).
База: main `e48d83f137a366903b37892561db1b5d303d78dc`.
Статус: **принято root и независимым reviewer до реализации**.
Принятый spec HEAD: `b6a7f546dd75fbe6fac0947a444ac654167f9b94`.
Сохраняются [permit #53](native-dispatch-permit.md), generic Clock/Policy/Approval,
публичные DTO, 14/15 исходов и все прежние assertions.

## Цель и границы

Дать явный clock/profile для native потоков того же Python-процесса на macOS.
Часы не дают права на действие. Permit, owner controls, one-shot, final guards,
независимая проверка и unknown/pending остаются обязательными.

Этап содержит concrete clock, bridge, factory и проверки их границ. Нет AX,
AppKit, Security, Mach FFI, helper IPC, запуска приложений, GUI, модели, сети
или новых зависимостей. Разрешены только чтения собственных системных часов.
Swift/Mach описан отдельно; межпроцессная связь здесь не доказана.

## Фиксированный источник и admission

Имя профиля: `macos_cpython_mach_absolute_ns_v1`. Native ticks — целые ns,
возвращённые официальным `time.monotonic_ns()`, а не raw Mach ticks.
Python документирует ns-интерфейс и общий macOS источник процессов с 3.10.
[Python time](https://docs.python.org/3/library/time.html#time.monotonic).

В проверенном CPython 3.12.13 macOS branch использует `mach_absolute_time()`
и integer timebase conversion; clock info сообщает `mach_absolute_time()`.
[CPython pytime.c](https://github.com/python/cpython/blob/v3.12.13/Python/pytime.c).
Эта ссылка объясняет источник, но не проверяет Swift helper или другой binary.

Public factory `create_macos_clock_profile()` не принимает source, callback,
готовый generic Clock, domain/epoch или override параметр. До выдачи binding:

1. Проверяет `sys.platform == 'darwin'`, CPython и Python >=3.12.
2. Берёт только стандартные builtin `time.monotonic_ns` и `time.get_clock_info`
   с ожидаемыми точными module/name. Подмена Python callable не поддерживается.
3. Проверяет clock info: exact str implementation `mach_absolute_time()`, exact
   bool monotonic=True/adjustable=False, конечную положительную resolution.
4. Захватывает concrete builtin ns-reader, проверяет первый bounded sample
   и создаёт одну связанную пару owner clock / NativeProfile.

Проверки типов предшествуют equality, arithmetic и атрибутам чужих объектов.
Неподдержанная среда, source или probe error дают DomainUnavailable. Нет fallback
на wall clock, `perf_counter`, `CLOCK_UPTIME_RAW`, сторонний callable или paid API.
Runtime admission выбирает документированный stdlib source; он не доказывает
корректность произвольного monkeypatch, interpreter binary или converter.

Импорт модуля не читает часы, clock info и не создаёт binding. Нет explicit
framework/CDLL/FFI loading. Stdlib imports не требуют macOS. Неподдержанная
платформа может импортировать модуль и получить закрытый отказ при factory call.

## Точные интерфейсы и ownership

```text
create_macos_clock_profile() -> MacOSClockBinding | DomainUnavailable

MacOSClockBinding.clock: MacOSOwnerClock
MacOSClockBinding.profile: NativeProfile

MacOSOwnerClock.__call__() -> float
MacOSClockBridge.bound_owner_clock -> exact MacOSOwnerClock
MacOSClockBridge.recognized_domain_token -> object
MacOSClockBridge.recognized_epoch_token -> object
MacOSClockBridge.translate_owner_deadlines(deadline, expiry)
    -> NativeDeadlines | DomainUnavailable
MacOSClockBridge.native_now() -> NativeInstant | DomainUnavailable
```

Binding — immutable private capability с безопасным repr, без serializing API.
Поддерживаемый public способ его создания — zero-argument factory. Extra args/
kwargs отклоняются fixed ValueError до probe, без имён и значений входов.
Внутренний fake-backend builder доступен только для deterministic tests; public
factory его не выбирает. Fake builder не объявляет fake source системным.

Clock и bridge удерживают один backend context. Bridge.bound_owner_clock **is**
binding.clock; Session получает этот же объект. Иной Clock с совпавшими значениями
не становится допустимым source. NativeProfile один раз захватывает recognized
pair bridge по #53; tokens — exact object references этого binding, immutable.
Factory не использует глобальный token/clock registry. Новый binding имеет новую
pair и не совместим со старым только из-за общего OS clock source.

Epoch обозначает lifetime локального binding. Это не UTC, boot ID или wire nonce.
Чужая/согласованная неизвестная pair и попытка constructor override не дают claim.
Перезапуск процесса или новый native epoch требует нового явного binding.

Factory фиксирует owner thread. `Clock.__call__` и translate_owner_deadlines
исполняются на этом thread; неверный thread даёт fixed error / DomainUnavailable
соответственно. Factory не требует активного event loop. Generic Clock contract
не меняется: affinity относится только к этому concrete owner clock.
Native_now допускается на owner и native threads. Он читает concrete backend,
**никогда не вызывает owner `Clock.__call__`**, policy, approval или Event.

Backend context сериализует короткое чтение builtin reader и проверку last sample.
Clock module не приобретает permit/selection locks и не ждёт owner callback/Future.
Нет async join или worker lifecycle в clock module. Равный sample допустим;
уменьшение sample закрывает context. Линеаризация относится к sample acquisition,
а не порядку возврата результатов разных preempted threads.

## Integer ns и ошибки

Для каждого source sample N:

```text
type(N) is int
0 <= N <= MAX_NS
MAX_NS = 2**63 - 1
SCALE = 1_000_000_000
```

Bool, float, subclass, negative, overflow и source exception отвергаются.
Нельзя clamp, saturate, truncate, заменить ошибку нулём или использовать старый
положительный sample. Source failure/regression необратимо закрывает context:
следующие clock/bridge reads не восстанавливают его автоматически.

Owner clock возвращает только float либо fixed ValueError без inputs/source
exception. Bridge/factory дают DomainUnavailable с прежним fixed reason.
Malformed deadline также даёт DomainUnavailable. Safe repr/error/traceback
не содержат samples, tokens, caller data или secret marker исходного exception.
Ни ошибка часов, ни новый binding не повторяют действие и не снимают pending.
После возможного claim native failure не превращается в not_sent proof.

## Консервативный owner float

Для валидного N определён C(N), exact finite nonnegative float seconds:

```text
p, q = C(N).as_integer_ratio()
p * SCALE <= N * q
C(0) = 0.0
```

Отношение проверяется целыми. Float-кандидат N/SCALE при округлении вверх
корректируется вниз через math.nextafter; нельзя проверять это приблизительным
float comparison, epsilon или `int(C(N) * SCALE)`.
[Exact ratio](https://docs.python.org/3/library/stdtypes.html#float.as_integer_ratio),
[nextafter](https://docs.python.org/3/library/math.html#math.nextafter).

Коррекция не заменяет exact postcondition. Реализация должна обеспечить его
для всего допустимого signed63 диапазона; валидный sample не требует нового
caller requires. C(N) не убывает при неубывающем N. Это конкретный owner clock,
а не утверждение о conservative rounding любого `time.monotonic()` или fake.
Исходная float precision дедлайнов ядра сохраняется; ns-профиль её не повышает.

## Перевод исходных абсолютных сроков

Принимаются только exact int либо exact finite float D >=0. Bool/subclasses,
NaN/inf, negative, unsupported object и out-of-range результат дают
DomainUnavailable без coercion. Числовые +0.0/-0.0 дают cutoff 0, который уже
не разрешает dispatch при любом валидном now. Generic type guards #53 сохраняются.

Для каждого исходного deadline и expiry:

```text
p, q = D.as_integer_ratio()
K(D) = (p * SCALE) // q
0 <= K(D) <= MAX_NS
```

У exact int отношение D/1. Intermediate Python ints имеют точную арифметику;
range проверяется перед созданием NativeInstant. `int(D * 1e9)` запрещён:
например, у float 0.3 такой multiply может дать 300000000 вместо rational
floor 299999999. На границах нельзя сначала округлить D или уменьшить precision.

Bridge выдаёт NativeDeadlines с captured pair и K(deadline)/K(expiry).
Translation не читает now и не вычисляет новый now+budget/TTL. Задержка READY,
grant или native очереди не меняет K. Сравнение в native guard — now>=K для
любого из двух сроков; domain/epoch должны совпадать с captured pair.

Связь, которую надо сохранить:

```text
C(N) >= D  => N >= D*SCALE => N >= K(D)
N < K(D)  => C(N) < D
```

Следовательно, native cutoff может закрыть допуск раньше, но не продлевает
исходный owner deadline. Это вывод из двух exact numeric contracts, а не
аксиома о произвольной converter function. Private fake использует те же
numeric functions, но отдельный явно synthetic backend.

## Swift/Mach: отдельная граница

Будущий Swift helper должен проверить собственные timebase numer/denom и
compute ns по точным integer операциям с overflow checks:

```text
N(T) = (T // denom) * numer + ((T % denom) * numer) // denom
```

Это описание направления совместимости с проверенным CPython source, а не
реализованный IPC mapping. #58 не вызывает Mach APIs, не читает timebase через
FFI и не подтверждает handshake, host/epoch binding или Swift overflow handling.
Для helper понадобятся отдельные AC, registered pair, session/ticket binding
и проверка обеих absolute cutoffs после его очереди. Никакой round-trip offset
calibration или переноса fresh remaining TTL здесь не создаётся.

Mach absolute budget не обещает календарное время со sleep. Apple отличает
continuous clock, который продвигается во сне, от absolute clock. Это также
подтверждено установленным public `mach/mach_time.h`.
[Apple mach_absolute_time](https://developer.apple.com/documentation/kernel/1462446-mach_absolute_time).
Тихая замена continuous source изменила бы смысл профиля и требует отдельной
спецификации. Не обещаются мгновенный distributed stop и атомарность OS dispatch.

## AC → тесты

Каждый gated thread/subprocess ограничен независимым real-time watchdog.
Unit не зависит от ОС, sleeps, wall-clock тайминга или GUI.

| AC | Проверки |
| --- | --- |
| AC-01: fixed source / lazy import | T01: isolated import с запрещёнными clock/probe/framework calls; factory zero args; darwin/CPython/version/source/info rejection matrix; отсутствие fallback/deps |
| AC-02: exact binding / threads | T02: same-object clock, captured pair, distinct factory bindings, frozen fields/constructor override; worker native_now при запрещённом generic owner Clock; actual concurrent native reads и owner-thread affinity |
| AC-03: strict signed63 / conservative float | T03: 0/1/MAX_NS, границы 2**53 и соседние ns, exact finite nonnegative float; rational inequality и monotonic C(N) на deterministic adversarial/grid values; bool/subclass/negative/overflow/source exception/backwards sample fail closed без old-value reuse |
| AC-04: original cutoffs | T04: 0.3 upward multiply regression; соседние representable floats и integer deadlines; underflow floor0, signed63 boundary, NaN/inf/huge int/hostile object; same K после fake queue/time advances; exact boundary now==K запрещён, no new budget |
| AC-05: package / real source | T05: installed package python -I вне source tree; synthetic backend success/failure/threads; на macOS явная factory и несколько own-clock reads с conservative bracket checks; на других платформах closed factory result, portable units обязательны |
| AC-06: процесс и совместимость | T06: RED до implementation; targeted lint/types/unit/integration, затем exact-HEAD make check по root-команде, независимое ревью и quality; старые 14/15 DTO/AC/assertions не изменены |

Bracketing real clock проверяет интеграцию и порядок sample, но не объявляется
доказательством произвольного source/converter или межпроцессного протокола.
Spec commit, root review и независимое принятие обязательны **до кода**.
