# Локальный выбор приложения и окна

Issue #28. Спецификация фиксируется до реализации.

## Область и строгие типы

Новый window_picker_cli --allow-local-window-picker открывает локальный
каталог приложений, затем окон выбранного приложения. После подтверждения
создаёт прежний read-only WindowSession. Старые CLI и MCP-схемы сохраняются.
Допуск относится к локальному чтению имён приложений и заголовков окон
выбранного приложения и передаче только структуры выбранного окна MCP-клиенту.
Он не разрешает запись, скриншоты или чтение содержимого полей.

Application(pid: int, label: str) и PickerEntry(index: int, label: str) —
frozen dataclass с проверкой точных типов. PID: 1…2147483647; индекс: 0…63;
label: 1…64 символа. Native API расширяет прежние call/incarnation методами
applications()->tuple[Application,...] и text(ref)->str. Native строки
декодируются ограниченно; управляющие символы при выводе экранируются JSON.

LocalWindowCatalog(consent, api=None, clock=monotonic):
scan_apps()->tuple[PickerEntry,...], select_app(index)->tuple[PickerEntry,...],
take(index)->NativeWindowReader, remaining_seconds: float, close()->None.
Каждая операция выбора одноразовая. Предельные состояния: NEW, APPS,
WINDOWS, CLOSED. Ошибка отзывает каталог; после CLOSED чтение/выбор запрещены.

## Критерии приёмки

- AC-01. До native I/O открыть /dev/tty. Без platform darwin, явного флага
  или TTY — безопасный отказ. Нельзя передать PID, индекс приложения/окна,
  ответ или подтверждение через argv/env/MCP/файл. Официальный supervisor
  охватывает весь launch. stdin/stdout принадлежат только MCP.
- AC-02. Список приложений строится публичным CGWindowListCopyWindowInfo
  для onscreen окон без desktop elements; извлекаются только ownerPID,
  ownerName и layer. Используются layer0 и уникальные PID, без собственного
  процесса. Нет CGWindowName, изображений, private AX window ID или запроса
  системных разрешений. Сам API возвращает словари метаданных; остальные
  поля не декодируются и не сохраняются. Список не обещает все процессы
  и приложения без onscreen окон.
- AC-03. До 256 исходных CG-записей, до 32 приложений и до 64 AXWindows.
  Превышение, неверная структура или частичное чтение — отказ без частичного
  списка. Нет автоматического выбора. Отсутствующее имя заменяется локальным
  Application/Window N. Длинная строка ограничивается 64 символами; Unicode
  декодируется с заменой некорректного хвоста. Подпись не доказывает личность
  или смысл. Она не используется для сравнения объектов.
- AC-04. scan_apps сохраняет incarnation каждого PID; перед публикацией
  проверяет её повторно. select_app принимает точный локальный индекс,
  проверяет сохранённый экземпляр до и после AX scan, один раз удерживает
  app и все конкретные AXWindows. Читаются AXRole, AXTitle и PID только окон
  выбранного приложения. Нельзя читать дерево детей/значения при выборе.
  Каждое окно — уникальный AXWindow того же PID. Одинаковые заголовки
  допустимы; duplicate AX refs, чужой PID и неправильная роль запрещены.
- AC-05. Срок сканирования — 5 секунд и максимум 384 AX IPC на операцию.
  Каталог приложений живёт 30 секунд от начала scan_apps. Каталог окон —
  30 секунд от начала select_app, включая WINDOW и CONFIRM. remaining_seconds
  не делает native I/O и не продлевает срок. Граница now>=deadline.
  Эти новые сроки не меняют прежние TTL снимков и checkbox-каталогов.
- AC-06. Локальный Terminal показывает JSON ensure_ascii=True с индексами
  и label. Prompt не больше 32768 ASCII-байт. Принимает ровно APP N,
  затем WINDOW N (каноническое десятичное число из показанного списка),
  затем CONFIRM со свежим UUIDv4. Каждая фаза использует прежний _ask:
  не более 10 секунд и оставшегося срока, пустая входная очередь перед
  prompt, один ASCII ответ до 80 байт, без хвостов и автоповторов.
  Неверный ответ/EOF/timeout/SIGTERM — отказ без MCP и записей.
- AC-07. Только после CONFIRM вызывается take выбранного WINDOW.
  Проверяются incarnation, permission, уникальное присутствие сохранённого
  окна в текущем AXWindows и роль. _adopt_retained получает собственные
  CFRetain app/window и проверяет цель, не вызывает индексный конструктор.
  Reorder сохраняет цель, замена/исчезновение/PID reuse отзывают выбор.
  После независимого adoption каталог закрывается; срок проверяется также
  после adoption и cleanup. При позднем отказе reader освобождается.
- AC-08. CLI сохраняет результат take внутри retained worker до возврата
  из отменяемого await. WindowSession получает тот же reader; публикует
  только observe_window. Нет write capability, setter/AXPress/keyboard.
  Названия, PID, local indices, native refs и challenge не попадают в MCP
  или диагностику. Ошибки CLI: invalid_local_arguments, window_picker_unavailable,
  window_picker_cancelled; SIGTERM —143 без traceback, KeyboardInterrupt —130.
- AC-09. Каталог, reader/session и TTY закрываются независимо при любой
  ошибке/отмене. Начатый worker удерживается до завершения. Каждый owned
  ref освобождается один раз; отказ CFRelease не пропускает остальные.
  Прежний NativeWindowReader получает безопасную очистку partial adoption
  и всех refs без прекращения после первого исключения. Ошибка cleanup
  не маскируется успешной квитанцией. Приложение пользователя остаётся живым.
- AC-10. Unit проверяют схемы, публичный FFI ABI, bounds, escaping,
  состояния/TTL, reorder/replace/PID reuse/foreign/duplicate, ошибки retain
  и release, передачу владения и повторную отмену. SDK+process+private PTY
  вызывает настоящий main с fake native seams без подмены serve/transport/
  supervisor. До трёх локальных ответов MCP недоступен. Два observe дают
  свежие ID того же окна; записей0, refs0, owned fd EBADF, termios восстановлен,
  dummy-процесс жив. Есть отрицательные выбор/подтверждение и SIGTERM.
- AC-11. make check, Docker, независимое ревью и quality точного HEAD
  обязательны до слияния. GUI и модели не запускаются автоматически.
  Совместимость CG/AX на настоящем macOS отмечается отдельно: fake FFI
  и переносимый CI её не доказывают. Разрешение на рабочие окна не получено.

## Публичные API и ограничения

[CoreGraphics window info](https://developer.apple.com/documentation/coregraphics/cgwindowlistcopywindowinfo(_:_:)),
[owner PID](https://developer.apple.com/documentation/coregraphics/kcgwindowownerpid),
[owner name](https://developer.apple.com/documentation/coregraphics/kcgwindowownername),
[AX array](https://developer.apple.com/documentation/applicationservices/1462060-axuielementcopyattributevalues).
Нет транзакции между перечислением CG, AX и действиями пользователя.
Действительная цель определяется incarnation и удерживаемым AX объектом,
а не текстом или порядком. Потеря цели не запускает поиск замены.
Откат — revert отдельного PR.

## Связь с проверками

- AC-01/AC-06: test_window_picker_cli.py проверяет строгие APP/WINDOW,
  экранирование ESC/bidi, новый challenge, порядок confirm/take/serve,
  отказ без TTY и запрет внешнего PID. Используется прежний Terminal._ask.
- AC-02/AC-03: test_window_discovery.py проверяет реальные объявления
  публичного ABI через fake CDLL, flags/keys, типы CF, bounds, layer/self
  filter, dedup, missing labels и ограниченное UTF-16 декодирование.
- AC-04/AC-05/AC-07: test_window_catalog.py проверяет incarnation,
  роли/PID/duplicate, reorder/replace, TTL до/после adoption и cleanup,
  partial CFRetain, два вида отказа CFRelease, fallback и строгие типы.
- AC-08/AC-09: CLI unit сохраняет результат take при повторной отмене,
  закрывает независимые owner/catalog/TTY при ошибках. WindowSession.close
  сохраняет прежний контракт: ошибка reader становится internal_error.
  Новый constructor regression сначала воспроизвёл утечку app/window
  при ошибке final temporary release. Перенос _clear_temps внутрь try
  направил отказ в существующий close; после исправления все refs равны0.
- AC-10: test_window_picker_stdio.py запускает настоящий main с native
  и private TTY seams. Initialize отправлен до APP и остаётся незавершённым
  до CONFIRM. 13 процессных вариантов охватывают EOF/SIGTERM, reorder,
  неверные команды, replacement/PID reuse, SIGTERM на каждой фазе и
  cleanup_error. Последний требует owners_closed=false и отсутствия .closed.
  Проверяются readonly tools, свежие ID, отсутствие SECRET в MCP/stderr,
  структура именно удержанного окна, ноль записей, fd count/EBADF,
  refs0, termios и живой выбранный dummy-процесс.

## Ревью и ограничения проверки

Независимые runtime и process ревью приняты. Найденные крайние случаи
освобождения attribute key и app/window при ошибке constructor cleanup
исправлены с регрессионными тестами без ослабления контрактов.
Один ранний параллельный SIGTERM-прогон не принят. Полная диагностика
не сохранилась, причина не установлена. Отдельный повтор, восемь изолированных
повторов и полный независимый набор 37 случаев прошли. Сроки и assertions
не менялись. Этот факт сохранён в PR как ограничение диагностики.

На момент исходной проверки настоящий CG/AX запуск нового picker
не выполнялся. Последующая [приёмка собственного стенда][native-acceptance]
зафиксирована отдельно. Приложения пользователя,
их метаданные и модели в разработке этого этапа не использовались.
Переносимые тесты не заменяют нативную приёмку. До слияния обязательны
make check, изолированный Docker и quality точного итогового HEAD.

[native-acceptance]: native-window-picker-smoke.md#результат-23122026
