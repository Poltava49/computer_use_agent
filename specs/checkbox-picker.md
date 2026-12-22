# Локальный выбор флажка из каталога

Задача: [issue #22](https://github.com/Poltava49/computer_use_agent/issues/22).
Отдельный CLI убирает ручной checkbox-path. Пользователь выбирает строку
каталога, затем отдельно подтверждает предпросмотр той же удерживаемой цели.

## Контракт

- AC-01. checkbox_picker_cli принимает обязательные --pid, --window-index
  с прежними строгими пределами и --allow-checkbox-catalog. Путь, индекс
  кандидата и подтверждение через аргументы, env, MCP или файл запрещены.
  До native I/O открывается /dev/tty. Нет TTY — отказ без AX и запуска MCP.
- AC-02. Один CheckboxCatalogNative, один scan, один локальный PICK.
  TTY показывает только tuple CatalogEntry: index, role=checkbox, enabled.
  Пустой, неправильный или непоследовательный каталог даёт отказ. Нет
  автоматического выбора первого/доступного флажка. Подписи, тексты, PID,
  пути, AX refs и значения всех флажков не показываются.
- AC-03. Catalog.remaining_seconds — property под прежним lock, без AX I/O.
  До успешного scan, после close/take возвращает 0; иначе
  max(0, expires-clock()). Вызов не продлевает срок и не выполняет cleanup.
  PICK и take ограничены остатком прежнего TTL 10 секунд от начала scan.
  Срок проверяется также после native и cleanup, как в контракте каталога.
- AC-04. Terminal.pick(entries, remaining_seconds)->int принимает ровно
  `PICK N`, где N — одна цифра из показанного каталога. Без пробелов по краям,
  знака, ведущих нулей, Unicode и лишних строк. Затем take(N) передаёт точный
  retained объект. Путь/индексы AXChildren повторно не применяются.
  Перестановка сохраняет цель; подмена отзывает её. Неверный ответ, отказ,
  EOF, timeout и ошибка прекращают запуск, не повторяя выбор.
- AC-05. После take прежний CheckboxReview.preview начинает отдельный
  TTL 10 секунд. Только выбранное булево состояние, writable и случайный
  challenge показываются через прежний Terminal.exchange. В новом CLI
  exchange использует require_empty=True: уже накопленный ввод перед
  prompt отклоняется, включая ввод во время take. Только точный CONFIRM
  создаёт write selection. До confirm нет Session/MCP и вызовов setter.
- AC-06. Общий приватный Terminal._ask обслуживает pick и exchange:
  оставшийся абсолютный срок, 80 ASCII-байт с одним завершающим LF,
  отказ при уже накопленном лишнем хвосте, noncanonical mode только
  на время обмена, восстановление termios до следующего этапа и при ошибке,
  проверка срока после восстановления. Pick всегда требует пустую очередь
  перед prompt. Exchange получает optional require_empty=False по умолчанию;
  прежние вызывающие сохраняют своё поведение. Публичного произвольного ask нет.
  Нельзя гарантировать обнаружение ещё не поступивших байт: следующий этап
  независимо проверяет свою команду и свежий challenge.
- AC-07. Все AX и TTY операции идут вне event loop через retained worker.
  Результат take сохраняется внутри worker до возврата в отменяемый await,
  аналогично confirm. Ownership: catalog -> native -> review -> selection
  -> session. Отмена не бросает worker. Selection сначала отзывается;
  текущий владелец, каталог и fd освобождаются в независимых finally.
  Ошибка cleanup не пропускает остальные ресурсы. Процесс не завершается.
- AC-08. Новый CLI использует прежние serve и Session, T01…T14 и ссылки
  observe. Только MCP использует stdin/stdout. Прежние CLI, ядро, native
  writer/verifier и read-only сервер не меняются. Главная функция выдаёт
  только безопасные ошибки invalid_local_arguments, picker_unavailable
  и picker_cancelled. Никаких моделей, платного API или автоповторов.

## Проверки

- AC-09. Unit проверяют TTL без продления и без AX, строгий каталог/PICK,
  отсутствие prompt/native при неверных входах, очередь до каждой фазы,
  хвосты/две строки, срок/ошибку termios restore, сохранность старого exchange.
  CLI: порядок этапов, no-serve/no-write до confirm, все ошибки, отмена
  и повторная отмена при scan, take, preview, confirm и cleanup.
- AC-10. SDK stdio + настоящий PTY + fake FFI каталог: на PICK и CONFIRM
  MCP ещё недоступен. Normal/reorder дают прежние пять вызовов,
  selected_writes=1, sibling_writes=0; replacement, неверный PICK/CONFIRM,
  лишняя строка и хвост до следующей фазы не запускают MCP и не пишут.
  TTY restored, native/fd closed. make check и Docker обязательны без
  ослабления контрактов, аксиом и снижения порогов.
- AC-11. Разрешённый собственный macOS-стенд: настоящий новый launcher
  через private PTY, два кандидата, PICK 0, CONFIRM и пять AX/MCP вызовов.
  selected_writes=1, sibling_writes=0, forbidden_actions=0. Стенд жив после
  MCP, завершает только владелец. Модель и рабочие окна не используются.

## Ограничения

Без подписей список не доказывает смысл флажка. Нужен controlling TTY.
AX не даёт атомарный check-and-set. Снимки read-only дерева и его UUID
не становятся действиями. Совместимость рабочих приложений не подтверждена.

## Результаты приёмки

2026-12-22: make check прошёл. 533 unit + 48 integration = 581 passed,
покрытие runtime с ветвлениями 90,88%. Ruff, rumdl, strict mypy,
Bandit и pip-audit прошли. Независимые ревью Terminal, CLI, TTL,
ownership и сквозного стенда приняты.

Настоящие SDK stdio и private PTY подтвердили обе фазы до запуска MCP.
Normal и reorder дали confirmed, затем already_set с одной записью.
Invalid PICK, неверный CONFIRM, replacement, лишняя строка и хвост
во время take не дали MCP и записей. Закрытие подтверждено нулевыми
счётчиками FakeAPI refs и EBADF исходного дескриптора TTY. Настройки
TTY восстановлены; только внутренний Darwin PENDIN отделён от настроек.

AC-11 выполнен после разрешения собственных стендов текущего цикла:

```sh
.venv/bin/python tests/manual/selected_checkbox_smoke.py \
  --test-app /private/tmp/cua-selected-checkbox-app \
  --allow-test-window --picker
```

Результат: selected_checkbox_smoke_passed, exit code 0. Новый launcher
прошёл PICK 0, CONFIRM и пять реальных AX/MCP вызовов.
selected_writes=1, sibling_writes=0, forbidden_actions=0. Повтор дал
already_set без новой записи. Стенд оставался жив после MCP; его завершил
только владелец. Отдельная проверка не обнаружила оставшегося процесса.
Модель, рабочие окна и рабочие данные не использовались.
