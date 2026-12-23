# Length-aware CFString codec — issue #54

Статус: спецификация принята root и независимыми reviewers **до реализации**
в коммите `30f98de772669d7809480531476399465a55bf16`. База — main `b7d3f234`.
Реализация разделена на `cfstring_units`, `cfstring_ffi`, `cfstring_refs`
и `cfstring_codec`. Unit/fake, installed-package и own-memory/SDK проверки
покрывают критерии ниже. Полный quality gate и ревью точного code HEAD
остаются отдельным условием приёмки; targeted результаты не заменяют его.
Источник требований — выделенный контракт #54; draft #50 даёт контекст,
но его permit, AX, fixture и desktop phases не входят в этот этап.

## Границы

Отдельный Unicode/UTF-16 codec, fake FFI и ленивый CoreFoundation binding.
Нет зависимости от permit #53, AX, AppKit, рабочего стола, модели, MCP,
clipboard и файловых инструментов. Публичные bool/window/text DTO прежние.
Существующие CString helpers для постоянных имён атрибутов не меняются.
Для текстовых значений CString API, `strlen`, `c_wchar_p`, NoCopy API,
нормализация, trim, replacement и усечение запрещены.

Разрешены реальные проверки только **собственных CFString в памяти**.
Это не GUI live-тест: нет окна, чужого приложения или данных пользователя.
Контракт #54 уже разрешает их; дополнительное разрешение на GUI не требуется.
Новые Python/runtime зависимости не добавляются.

## Типизированный интерфейс

Операции отдельного модуля:

```text
encode_desired_units(value: str) -> tuple[int, ...]
decode_units(units: tuple[int, ...]) -> str
CFStringCodec(api).encode_desired(value: str) -> OwnedCFString
CFStringCodec(api).decode(source: BorrowedCFRef) -> str
OwnedCFString.borrow() -> context manager of BorrowedCFRef
OwnedCFString.close() -> None
load_native_codec() -> CFStringCodec
```

Pure-функции не загружают native библиотеку. Tuple, str и каждый int точного
типа; bool и подклассы не принимаются. Все числа code units лежат в 0…65535.
Нет implicit `str(value)`, списков вместо tuple и type coercion.

Refs — внутренние opaque wrappers конкретного backend. Их нельзя создать
из JSON/MCP, передать строкой, int или ctypes pointer вместо wrapper. Только
trusted FFI owner может принять Create/Copy результат через внутренний
ownership factory. Он передаёт ровно одну свою +1 ownership, не произвольный
адрес клиента. Borrowed wrapper привязан к активному lease и backend identity.
Closed/expired lease и другой backend отклоняются до native вызовов.

NULL проверяется до CFGetTypeID. Type check не доказывает, что произвольный
ненулевой адрес является допустимым C-объектом: его разыменование может аварийно
завершить процесс. Поэтому настоящим FFI не передаются fabricated pointers.
Fake API проверяет такие отрицательные случаи безопасно. В продукте native
адреса поступают только из доверенной цепочки владения, не из данных клиента.

## Точная семантика Unicode и границы

| Направление | До собственного buffer | После строгого decode / до encode |
| --- | --- | --- |
| Decode | 0…131072 UTF-16 code units | 0…65536 scalar values и ≤262144 UTF-8 bytes |
| Encode desired | ≤8192 UTF-16 code units | exact str, 0…4096 scalar values и ≤16384 UTF-8 bytes |

На decode количество units проверяется **до** выделения собственного UniChar
buffer. Это отдельная граница: 65537 BMP символов укладываются в unit bound,
но отвергаются по scalar bound. Ровно 131072 units принимаются только если
полный строгий decode и остальные границы проходят; 65536 supplementary
scalars достигают всех decode-границ одновременно. Encode 4096 supplementary
scalars даёт 8192 units и 16384 байта. Пустая строка разрешена в обе стороны.

UTF-16 обрабатывается без транспортного BOM. При использовании Python codec
выбирается явный `utf-16-le` либо `utf-16-be`; generic `utf-16` не используется.
Числовые элементы native UniChar array имеют native byte order; алгоритм не
смешивает byte length, scalar count и count UTF-16 units. `sys.byteorder` либо
явное числовое преобразование задаёт endian, а не первый символ данных.

High+low surrogate даёт один scalar. Lone high, lone low, low+high,
high+high, оборванная пара и surrogate в Python str дают полный отказ.
`surrogatepass`, replacement и частичный результат запрещены.

NUL в начале, середине и конце — данные. CRLF, отдельные CR/LF, combining
sequences, noncharacters U+FFFE/U+FFFF и начальный U+FEFF сохраняются точно.
Начальный U+FEFF не удаляется как BOM. Канонически эквивалентные строки
не считаются равными, если последовательности scalar values различаются.
Нет ограничения grapheme count, нормализации или преобразования управляющих
символов. Результат — полный exact str либо закрытая ошибка.

## ABI: только публичные C функции

На поддерживаемом macOS LP64 (arm64/x86_64):

| C type | ctypes | Размер / layout |
| --- | --- | --- |
| CFTypeRef / CFStringRef / CFAllocatorRef | c_void_p | 8 bytes |
| CFIndex | c_long | signed 8 bytes |
| CFTypeID | c_ulong | unsigned 8 bytes |
| UniChar | c_ushort | unsigned 2 bytes, native endian |
| CFRange | Structure без pack | CFIndex location, затем CFIndex length |

`CFRange` имеет размер 16, alignment 8 и offsets 0/8 на macOS LP64.
Он передаётся **по значению**, не как pointer. `_pack_` не задаётся.
`POINTER(UniChar)` — точный тип char buffer. `c_int` для CFIndex/CFTypeID,
`c_char_p` и `c_wchar_p` для текста не используются.

| Символ | argtypes | restype |
| --- | --- | --- |
| CFGetTypeID | [c_void_p] | c_ulong |
| CFStringGetTypeID | [] | c_ulong |
| CFStringGetLength | [c_void_p] | c_long |
| CFStringGetCharacters | [c_void_p, CFRange, POINTER(UniChar)] | None |
| CFStringCreateCopy | [c_void_p, c_void_p] | c_void_p |
| CFStringCreateWithCharacters | [c_void_p, POINTER(UniChar), c_long] | c_void_p |
| CFRelease | [c_void_p] | None |

Allocator — NULL, то есть default. Type ID получается из CFStringGetTypeID,
не хранится в файле и не задаётся константой. Fake результаты ID и length
также требуют exact int: bool/float/None не преобразуются. Raw ref result
из c_void_p binding — None для NULL либо exact int в диапазоне положительных
uintptr_t. Bool/float/строка вместо ref отвергаются без разыменования/release
такого значения. Это проверка представления, не доказательство lifetime.

У CFStringGetCharacters результат void: нет ACK, byte count или guaranteed
partial-write detector. Native CF копирует полный допустимый range по своему
контракту. Fake должен копировать полный range либо поднимать ошибку; ошибка
после частичного заполнения не публикует префикс. Придуманный return count
не добавляется к ABI. CFRelease также void, а не bool/status.

Точная таблица сверена с установленными Apple SDK CFBase.h/CFString.h.
Реализация связывает только эти symbols отдельным CF binding; существующий
общий API с преобразованием результатов к int не меняется молча.

## Immutable snapshot и lifetime

Decode не читает length/characters прямо из потенциально mutable source.
Под активным borrowed lease он проверяет source type и вызывает
CFStringCreateCopy. Apple гарантирует immutable результат этой функции.
Если source уже immutable, Copy может вернуть **тот же адрес с новым +1**.
Это полноценная независимая ownership; адреса не используются для dedup release.

После успешного Copy исходный borrowed lease больше не нужен для чтения
snapshot. Codec держит собственный immutable owned ref до конца decode.
Именно на нём проверяются тип, length и CFRange; source mutation после Copy
не меняет snapshot. Независимая сверка длины исходного mutable объекта не
заменяет snapshot и не доказывает отсутствие промежуточного изменения.

Lease удерживает исходного owner/container и синхронизирует его локальные
мутации на время source type check и CreateCopy. Это механизм доверенного
adapter/backend, а не requires об отсутствии пользовательского редактирования.
CFString type сам не различает mutable/immutable backing. Если источник не
имеет подтверждённого lifetime и совместной синхронизации, codec не принимает
его за безопасный borrowed wrapper. Codec не обещает безопасно копировать
объект, который другой нативный поток одновременно изменяет вне owner lock.
Подключение AX source и доказательство его local-value ownership — следующий
этап, а не скрытое предположение этого codec.

Borrowed view действует только в породившем его контексте и потоке. Передача
работы другому потоку переносит owner, который создаёт новый lease внутри
своего потока, а не прежний borrowed view. Все wrapper diagnostics скрывают refs.

Owner сериализует borrow и close своей блокировкой. Другой поток не может
освободить объект до выхода активного lease. Close из того же потока внутри
активного lease даёт закрытый `busy` без release, а не преждевременно освобождает
объект или объявляет cleanup успешным. Это определённый отказ библиотеки,
а не непроверяемое предусловие для пользователя. Истёкший borrowed view нельзя
повторно оживить новым lease того же owner.

## Порядок decode и encode

Decode:

1. Проверить wrapper, backend и активный lease. Проверить непустой source ref
   и CFString type. Wrong type: Copy/length/characters/buffer calls 0.
2. Создать immutable Copy; NULL — ошибка. Принять отдельный +1 owned ref.
   Защитить его finally сразу, до последующих проверок или allocation.
3. Проверить snapshot type и CFStringGetLength. Отрицательная, неверно
   типизированная или >131072 длина отвергается до buffer allocation/GetCharacters.
4. Если units==0, вернуть пустой str без GetCharacters и без zero-size buffer
   access. Иначе выделить ровно units элементов UniChar, вызвать
   CFStringGetCharacters(snapshot, CFRange(0, units), buffer).
5. Строго декодировать **все** units, проверить scalar/UTF-8 bounds,
   затем освободить временный snapshot и вернуть str.

Encode:

1. Проверить exact desired contract до любых native функций.
2. Получить полную UTF-16 последовательность без добавления BOM/терминатора.
3. Передать CFStringCreateWithCharacters явный count units. Буфер живёт
   до возврата C-функции; она копирует его содержимое во внутреннее хранилище.
   NoCopy не используется, lifetime Python buffer не становится lifetime CFString.
4. Для empty используется действительный sentinel UniChar buffer на один
   элемент с count=0; sentinel не входит в данные. Для остальных значений
   buffer содержит ровно units элементов, без дополнительного NUL.
5. Проверить непустой результат и CFString type. Вернуть OwnedCFString с одним
   +1. Если проверка после Create не прошла, освободить этот ref в finally.

Ни один отказ не возвращает усечённый текст, частичный owner или «успешный» NULL.
Codec не знает о policy, grant, permit, UI или setter и не меняет desktop state.

## Владение, close и ошибки

Каждый успешный Create/Copy даёт одну ownership, которая передаётся ровно
одному OwnedCFString либо освобождается в finally при ошибке. Borrow не создаёт
новый +1, codec никогда не release исходный borrowed ref. Если требуется
пережить чужой Get-container, lifetime должен быть обеспечен владельцем до
захода в codec; получение такого контейнера не входит в #54.

OwnedCFString.close делает ровно одну попытку CFRelease на принадлежащий +1.
Успешный повторный close — no-op. Закрытый owner не выдаёт новые borrows.
Если fake/native boundary поднимает исключение release, wrapper переходит
в необратимое failed-close состояние: новые операции запрещены, повторного
CFRelease нет, close повторяет только безопасную ошибку cleanup_failed.
Нельзя объявить ресурс освобождённым при неизвестном результате или retry
release, который уже мог освободить объект. На настоящем void CFRelease
нет отдельного error status; исключения проверяются через fake API.

Если основная операция и cleanup обе завершились ошибкой, публичный исход —
cleanup_failed без raw chained exception; основная ошибка не превращается
в успешную очистку. Все остальные ошибки — CFStringCodecError с постоянным
сообщением без данных и закрытым reason: invalid_input, invalid_reference,
wrong_type, limit, invalid_unicode, unavailable, native_error, closed, busy,
cleanup_failed. Строки, адреса, counts и buffer repr не попадают в сообщение,
обычный formatted traceback, stdout/stderr и wrapper repr. Native авария из-за
нарушения trusted pointer provenance не объявляется перехватываемой Python
ошибкой. Содержимое не записывается в файлы/логи и не передаётся моделям.

Предел buffer ограничивает собственный UniChar массив максимум 262144 байта,
не весь heap. Результирующий str/tuple и временные UTF-8 bytes тоже требуют
память. CFStringCreateCopy, исходный AX Copy вне #54, framework и источник могут
выделить полный объект **до** проверки length. Общий hard memory budget ОС
и атомарность snapshot относительно пользовательского приложения не обещаются.

## Lazy load и проверки

Импорт codec, ABI declarations и pure/fake tests не вызывает CDLL. Native
CoreFoundation загружается только явным load_native_codec на поддерживаемом
macOS LP64 по фиксированному системному пути. На другой платформе этот factory
даёт unavailable без native load. Linux fake tests остаются полноценными.
Codec не загружает ApplicationServices/AppKit и не вызывает AX/TCC/window API.
Не обещается контроль над внутренними transitive dependencies системной dylib.

Native macOS integration создаёт свои CFString, проверяет type/length/exact
roundtrip и закрывает все owners. Проверки проводят только synthetic данные.
Для ABI дополнительно сравниваются ctypes sizes/alignment/offsets с маленьким
C probe, собранным установленным Apple SDK, без AX/AppKit. CLT/SDK нужны только
для этой developer-проверки, не для runtime codec. Если SDK отсутствует,
ABI-проверка фиксируется как непроведённая; результат native quality не
объявляется полным. Linux использует fake и не требует compiler/framework.

Installed-package subprocess запускается из временного каталога через
изолированный Python, использует fake API, проверяет exact roundtrip, bound
refusal и ownership counters. Его stdout содержит только закрытый итог и
счётчики вызовов, не текст/длины/адреса. Внешний timeout ограничивает тест.
Real-CF subprocess на macOS также ограничен внешним watchdog; это не обещание
прервать любой зависший C-вызов внутри процесса codec.

## AC → тесты

| AC | Критерий | Проверка |
| --- | --- | --- |
| AC-01 | Length-aware ABI | Fake argtypes/restype; CFRange by value; CString/NoCopy calls 0 |
| AC-02 | Exact pure Unicode | Empty, NUL в трёх позициях, CRLF/CR/LF, combining, U+FEFF/U+FFFE/U+FFFF |
| AC-03 | Strict surrogate handling | Valid pair, lone high/low, low-high/high-high, truncated pair; no partial result |
| AC-04 | Desired public bounds | Scalar4096/4097, UTF8=16384, units8192, types/subclasses/coercion |
| AC-05 | Private acquisition bounds | Units131072/131073 до allocation; negative/bool/float; BMP65537 отказ |
| AC-06 | Immutable Copy | Source изменён после Copy; snapshot прежний; Copy alias same address с новым +1 |
| AC-07 | Borrowed lifetime | Close другого потока gated; no early release; same-thread close busy; expired/cross-backend views |
| AC-08 | Owned cleanup | Create/Copy NULL/wrong type/exception; failed decode; каждый +1 release ровно один раз |
| AC-09 | Close failure state | Повторный successful close no-op; release exception без retry/fake success |
| AC-10 | Нет disclosure | Private markers отсутствуют в repr/ошибках/traceback/stdout/stderr |
| AC-11 | Переносимость и lazy load | Import/CDLL spy calls0; Linux fake; unsupported native factory calls0 |
| AC-12 | Installed package | Isolated fake subprocess: exact roundtrip, negative bound, ownership balance |
| AC-13 | Реальная CF ABI | macOS own-memory create/copy/get/release; SDK layout probe; без AX/AppKit |
| AC-14 | Качество | RED до кода, make check, независимое ревью и quality точного HEAD |

## Решения, принятые до кода

- Принят immutable Copy до length с честным исключением общего OS memory
  bound. Только buffer allocation bounded; исходный Copy может быть больше.
- Принят owner lease/thread confinement для borrowed, без raw pointer
  пользовательского ввода и без requires об отсутствии правок пользователя.
- Принят failed-close: одна release attempt, безопасная повторная ошибка,
  без автоматического retry после неизвестного результата.
- Принят CF-only SDK C probe как developer-проверку. Это не новый runtime
  dependency и не запрос разрешения на GUI. Фактические результаты проверок
  фиксируются отдельным validation receipt без текстов и native адресов.

## Первичные источники

Проверены 2026-12-23. [CFStringCreateCopy][copy] задаёт immutable snapshot,
включая допустимый alias с дополнительной ownership. [Ownership Policy][own]
задаёт Create/Copy/Get правила. [Thread Safety Summary][threads] требует
синхронизации mutable объектов; immutable Copy не исправляет гонку во время
самого Copy. Это обязанности владельца локального объекта, не пользователя.

[CFStringCreateWithCharacters][create] копирует заданный UniChar count.
[CFStringGetCharacters][get] использует CFRange и output UniChar pointer;
[CFStringGetLength][length] измеряет UTF-16 units. [CFIndex][index] и
[CFRange][range] задают signed long и layout range. Дополнительно прочитаны
локальные Apple SDK headers CFBase.h (typedef/layout) и CFString.h (prototypes).
Поведение непубличных CF symbols и эвристики mutable type не используются.

[copy]: https://developer.apple.com/documentation/corefoundation/cfstringcreatecopy(_:_:)
[create]: https://developer.apple.com/documentation/corefoundation/cfstringcreatewithcharacters(_:_:_:)
[get]: https://developer.apple.com/documentation/corefoundation/cfstringgetcharacters(_:_:_:)
[length]: https://developer.apple.com/documentation/corefoundation/cfstringgetlength(_:)
[index]: https://developer.apple.com/documentation/corefoundation/cfindex?language=objc
[range]: https://developer.apple.com/documentation/corefoundation/cfrange
[own]: https://developer.apple.com/library/archive/documentation/CoreFoundation/Conceptual/CFMemoryMgmt/Concepts/Ownership.html
[threads]: https://developer.apple.com/library/archive/documentation/Cocoa/Conceptual/Multithreading/ThreadSafetySummary/ThreadSafetySummary.html
