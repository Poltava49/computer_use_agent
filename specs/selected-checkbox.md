# Действие с выбранным флажком, issue #16

## Границы

Новый локальный адаптер связывает существующие Session и MCP observe/set_checked
с одним флажком выбранного внешнего окна. Старое ядро сохраняет 14 исходов,
TTL 10 секунд, deadline 5 секунд и максимум одну попытку записи.
Read-only NativeWindowReader и observe_window остаются без setters/actions.
UUID структурного дерева никогда не становятся ссылками действия.

## Локальный выбор

- AC-01. Новый selected_checkbox_cli требует --pid (int 1…2147483647),
  --window-index (int 0…63), --checkbox-path и --allow-checkbox-write.
  Путь — 1…4 индекса 0…15 через `/` от выбранного AXWindow.
  Флаг разрешает чтение и передачу только булева состояния и запись одного
  выбранного флажка. Параметры выбора и права через MCP не принимаются.
  Неверный ввод и неподдерживаемая ОС отклоняются до native I/O.
- AC-02. Путь и индекс используются только при первоначальном выборе.
  Удерживаются точные CF refs app/window/всех предков/checkbox и libproc
  incarnation процесса. Далее проверяется членство тех же объектов, включая
  AXParent, AXWindow, PID и каждое ребро цепочки. Перестановка детей не меняет
  выбор. При замене процесса, окна, предка или элемента выбор отзывается
  навсегда. Повторного поиска по PID/пути/подписи нет. Приложение не завершается.

## Чтение и запись

- AC-03. SelectedCheckboxNative имеет trusted(), matches(), read_value(),
  settable(), set_value(*, desired: bool), close(). Читается только AXCheckBox.
  Допустимы CFBoolean и целое CFNumber 0/1; float, mixed-state и неизвестные
  значения не поддерживаются. Для действия требуются enabled=true и прямой
  AXValue setter. Названия, тексты полей, AXIdentifier и clipboard не читаются.
- AC-04. Только один AXUIElementSetAttributeValue(AXValue, CFBoolean).
  AXPress, клавиатура, координаты, слепое переключение и запасной ввод запрещены.
  Перед setter повторно проверяются разрешение и точная цель. Независимый
  verifier заново читает ту же цель после записи. Уже достигнутое значение
  даёт already_set без записи. Соседние элементы не меняются.
- AC-05. AX не предоставляет атомарный check-and-set. Контракт обещает проверки
  до и после записи, но не неподвижность интерфейса. После возможной передачи
  setter любая ошибка означает неизвестный эффект. Нет повторной записи,
  фиктивного Reading или гарантированного rejected после неизвестного эффекта.
  Pending блокирует зависимые записи до фактического завершения writer и свежей
  сверки той же идентичности. Поздний результат не меняет терминальный статус.

## Адаптеры ядра

- AC-06. Новый TargetChangedError(OSError) безопасно сообщает потерю цели.
  Observe возвращает только reason=target_changed; set до pending возвращает
  T05 target_changed/not_sent, после pending — mismatch/unknown. Общие OSError
  сохраняют прежнюю обработку. Ни одна строка таблицы T01…T14 не меняется.
  Неожиданные исключения внутри native read/write boundary адаптер переводит
  в безопасный OSError: до pending это unsupported/not_sent, после pending —
  mismatch/unknown. Ошибка проверки разрешения отзывает допуск. Неожиданная
  ошибка самого MCP/Session вне native boundary остаётся internal_error MCP.
- AC-07. Новый SelectedCheckboxSelection хранит локальное разрешение, случайную
  внутреннюю identity, native и lock. Отдельные reader/verifier/writer/policy
  подключаются к существующему Session. Нет имитации Popen или owned-child.
  Read не блокирует event loop. Writer удерживается до реального завершения
  даже при повторной отмене. Revoke происходит до cleanup; close ждёт все
  native операции под lock и освобождает CF refs. Чужой процесс не завершается.
- AC-08. Обход и проверки ограничены: цепочка до 4 рёбер, до 16 детей
  на проверяемого предка, до 64 окон, до 384 AX IPC на операцию,
  timeout каждого точного AX ref 0,1 секунды. Массивы читаются count и
  ограниченным CopyAttributeValues. Короткий массив, цикл, неоднозначное
  членство и выход за пределы дают отказ, без частичного выбора и записи.
  Ошибки ABI и native не выводят пути, PID или значения в ответах и логах.

## Приёмка

- AC-09. Unit и SDK stdio integration проверяют T01…T14, новый TargetChangedError,
  PID reuse, замену каждого звена, порядок детей, чужую/tree/stale/повторную
  ссылку, роль, disabled/read-only/mixed/float, потерю разрешения, native error
  после эффекта, отмену/timeout/поздний writer и отсутствие повторной записи.
  Нужны негативные проверки отсутствия setter в read-only режиме и отсутствия
  неразрешённых данных. make check и Docker обязательны без снижения порогов.
- AC-10. Отдельный manual smoke только после явного согласия на этот live
  запуск: собственный стенд с выбранным и соседним флажком, реальные AX/MCP
  observe(false), set(true)=confirmed, observe(true), set(true)=already_set,
  observe(true). Независимые счётчики: selected_writes=1, sibling_writes=0,
  forbidden_actions=0. После MCP внешний процесс остаётся жив; завершает его
  только владеющий им стенд. Модель и рабочие окна не используются.

## Интерфейсы

selected_checkbox_native.py: SelectedCheckboxNative(pid, window_index,
path: tuple[int, ...], *, consent: bool, api=None), методы AC-03.
selected_checkbox.py: SelectedCheckboxSelection(native, *, consent: bool),
revoke(), close(); SelectedCheckboxSession(selection).session — существующий
Session. Close сессии — async close(), который дожидается cleanup.
selected_checkbox_cli.py: launch(pid,index,path), main() — отдельный launcher.
Существующий MCP сервер не получает новых инструментов и аргументов.

## Результат живой приёмки

2026-12-22, AC-10 выполнен на macOS после явного разрешения пользователя
на собственные тестовые стенды текущего цикла. Команда завершилась
с `selected_checkbox_smoke_passed`, exit code 0:

```sh
.venv/bin/python tests/manual/selected_checkbox_smoke.py \
  --test-app /private/tmp/cua-selected-checkbox-app --allow-test-window
```

Пять реальных AX/MCP вызовов подтвердили selected_checked=true,
selected_writes=1, sibling_checked=false, sibling_writes=0,
forbidden_actions=0. Повторный set(true) дал already_set без новой записи.
После закрытия MCP приложение оставалось живым; его завершил владелец
стенда. Отдельная проверка не обнаружила оставшегося процесса стенда.
Модель, рабочие окна и рабочие данные не использовались.
