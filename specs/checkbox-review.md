# Локальный предпросмотр и подтверждение флажка

Задача: [issue #18](https://github.com/Poltava49/computer_use_agent/issues/18).
Отдельный launcher добавляет локальное подтверждение перед MCP-сеансом.
Существующие launcher, read-only дерево, ядро и T01–T14 не меняются.

## Контракт

- AC-01. Локальный CLI принимает обязательные PID, window-index,
  checkbox-path с прежними строгими пределами и --allow-checkbox-preview.
  Это разрешает чтение выбранной цели для предпросмотра, но не запись.
  До native I/O открывается доверенный /dev/tty. Нет TTY — отказ.
  Подтверждение нельзя получить из MCP stdin, аргумента, файла или сети.
- AC-02. SelectedCheckboxNative создаётся ровно один раз. Preview удерживает
  эту же цепочку, не вызывает setter, не создаёт MCP или write-selection.
  Разрешены только role=checkbox, checked:boolean, writable=true и случайный
  локальный challenge UUIDv4. PID, путь, подписи и тексты не выводятся.
  Disabled, mixed-state, read-only и native ошибки дают отказ.
- AC-03. CheckboxReview(native, clock=monotonic).preview() возвращает
  неизменяемый ReviewPreview(challenge:str, checked:bool, writable:bool).
  Preview однократен. Срок 10 секунд начинается перед native-проверками.
  Граница now >= expires означает expired. Срок и данные не обновляются
  при повторном обращении. До и после чтения проверяются trusted и matches.
- AC-04. confirm(reply:str) принимает ровно `CONFIRM <challenge>` текущего
  preview. Один ответ: EOF, отказ, лишние символы, другой challenge, повтор,
  истечение срока или отмена закрывают выбор. TTY принимает не более
  80 ASCII-байт с одним завершающим LF; LF удаляется до confirm.
  Чтение ограничено оставшимся сроком и не оставляет фонового reader.
- AC-05. Перед выдачей SelectedCheckboxSelection повторно проверяются
  trusted, matches, settable, bool-значение и срок после native-проверок.
  Изменившееся значение даёт changed; потеря идентичности — target_changed.
  Используется тот же native, без повторного PID/window/path выбора.
  Только успешный confirm передаёт владение selection с consent=true.
  Затем создаются SelectedCheckboxSession и обычный MCP observe/set_checked.
  UUID дерева и локальный challenge не заменяют ссылки действия observe.
- AC-06. ReviewError имеет только безопасные причины denied, target_changed,
  unsupported, expired, declined, closed, changed. Native diagnostics
  не проходят границу CLI/MCP. Ошибка, отказ, отмена и close освобождают
  refs ровно один раз. После передачи их освобождает session, а не review.
  Внешний процесс не завершается. Все native операции и TTY ожидание идут
  вне event loop с удержанием worker до фактического завершения.
- AC-07. Новый launcher checkbox_review_cli использует /dev/tty только
  для локального preview/confirm; stdout/stdin сохраняются для MCP.
  После EOF/timeout/отмены/ошибки MCP не стартует. Отмена revoke происходит
  до cleanup; никаких повторов, модели или платного API нет.
  На время обмена отключается построчное накопление TTY. Исходные настройки
  восстанавливаются до MCP и при ошибке; лишний ввод в очереди отклоняется.

## Проверки

- AC-08. Unit проверяют успешную передачу того же native, TTL на границе
  до/после native, изменение значения, роль/тип/допуск, stale/foreign/replay
  challenge, ошибки каждого шага и однократный cleanup. Негативные проверки
  требуют setter=0 и serve=0 до успешного подтверждения. CLI тесты проверяют
  TTY isolation, лимит ввода, EOF, timeout и повторную отмену worker.
- AC-09. Настоящий SDK stdio integration использует собственный fake-native
  стенд и отдельный терминал: до подтверждения observe недоступен; неверный
  ответ не запускает MCP и не пишет. После подтверждения пять вызовов дают
  confirmed, затем already_set, writes=1. Чужие UUID отклоняются без записи.
  make check и Docker проходят без снижения порогов и отключения проверок.
- AC-10. Отдельный собственный macOS-стенд проверяет реальный launcher
  через private PTY и тот же AX/MCP цикл: selected_writes=1,
  sibling_writes=0, forbidden_actions=0. Приложение живо после MCP, только
  владелец стенда завершает его. Нужно явное разрешение пользователя;
  разрешение собственных стендов текущего цикла получено 2026-12-22.
  Модель, рабочие окна и рабочие данные не используются.

## Ограничения

Путь пока вводится локально. Предпросмотр без подписей не доказывает смысл
флажка. Автоматического выбора из дерева и преобразования его UUID нет.
AX не даёт атомарный check-and-set; проверки не обещают неподвижность UI.
После подтверждения действуют все прежние ограничения Session и native,
включая unknown после возможной записи и запрет автоматического повтора.
