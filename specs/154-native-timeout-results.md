# Результат единственного диагностического прогона

Issue #154. Приёмка документов — commit fcf6f58 до запуска.
Исследуемый revision:

```text
b852fbe189c933d8291b508c5af5fd2041b346ae
```

Root выполнил ровно один одобренный прогон. Все 16 команд завершились,
исходные файлы остались неизменными. Общий результат отрицательный:
команда Browser combined завершилась кодом 142. Повтора не выполнялось.
Исправление продукта и причина ожидания этим исследованием не доказаны.

## Результаты команд

Время включает компиляцию и выполнение команды; это не длительность
ожидания конкретного native-бинарника.

| № | Команда workflow | Exit | Секунды |
| --- | --- | --- | --- |
| 1 | run-signing-checks.sh | 0 | 3.328 |
| 2 | run-portable-checks.sh | 0 | 38.404 |
| 3 | run-draft-checks.sh | 0 | 43.187 |
| 4 | run-window-checks.sh | 0 | 2.715 |
| 5 | run-fast-checks.sh | 0 | 1.108 |
| 6 | run-fast-auto-checks.sh | 0 | 1.755 |
| 7 | run-resident-model-checks.sh | 0 | 0.951 |
| 8 | run-resident-browser-checks.sh | 0 | 26.671 |
| 9 | run-browser-rejection-checks.sh | 0 | 28.185 |
| 10 | run-browser-regression-checks.sh | 0 | 2.388 |
| 11 | run-browser-port-checks.sh | 0 | 4.439 |
| 12 | run-active-browser-checks.sh | 0 | 28.494 |
| 13 | run-browser-binding-checks.sh | 0 | 1.125 |
| 14 | run-resident-browser-checks.sh | 0 | 3.815 |
| 15 | run-browser-checks.sh --combined | 142 | 25.865 |
| 16 | Компиляция приложения | 0 | 10.275 |

DraftProcessChecks в этом запуске прошёл. Прежний Draft-таймаут не
воспроизведён; это не считается его исправлением.

В Browser combined stdout содержит успех fixture/DOM и снимка браузера.
Stderr указывает строку 17 run-browser-press-checks.sh, PID 46726,
Alarm clock. У этого бинарника main устанавливает alarm(20).
Подтверждён таймаут BrowserPressChecks, но его внутренний подэтап неизвестен.

У команды 15 deadline=false, cleanup.reaped=true, ошибки cleanup отсутствуют.
Harness не остановил её своим лимитом. Все harness_failed=false и
watcher_errors пусты. Финальная компиляция приложения прошла.

## Почему стек не получен

Во всех 16 результатах processes пуст, stack.txt отсутствует.
Все command-*/tmp пусты. Command-02/stderr содержит путь фактической
сборки в пользовательском temp вне разрешённого work.

Сохранённые runner используют mktemp -d. Локальная man-страница Darwin
mktemp описывает выбор пользовательского temp прежде TMPDIR для этого
вызова. Одного TMPDIR оказалось недостаточно для размещения бинарников
внутри work. Observer исключает executable вне work до добавления records.
Граница безопасности сохранена, но полезное наблюдение не подтверждено.

Это объясняет слепую зону temp-размещения. Точный temp команды 15 не
сохранён, поэтому ему нельзя приписать произвольный найденный позже каталог.
Начальная root identity также не записана. Дополнительная потеря дерева
при exec или identity=None остаётся гипотезой, а не установленной причиной.

## Статус критериев

- AC-01 подтверждён: script/manifest/source/interpreter pins проверены
  независимо, изменены только 18 EXIT cleanup traps; финальные исходники
  совпадают с зафиксированными SHA.
- AC-02 подтверждён: 16 исходных команд, исходный порядок с повтором
  Resident, один durable launch, отсутствие собственных параллельных
  native/compiler/model запусков по сохранённому preflight.
- AC-03 подтверждён частично: guard не разрешал attach вне work, но
  фактические native targets и связанные бинарники не зарегистрированы.
- AC-04 не выполнен: длительный BrowserPress не дал stack и состояния
  дочерних fixture-процессов. Отсутствие exception observer этого не заменяет.
- AC-05: настоящий отказ сохранён, факты отделены от гипотез. Причина
  BrowserPress-ожидания и общая причина двух старых таймаутов не установлены.

Формальный успешный report для #154 не выдаётся. #148 остаётся открытым;
блокер приёмки #149/#150 сохраняется. Полный suite текущим manifest
повторно не запускается. Новый контроль наблюдаемости выделен в #157.
Сначала он должен доказать регистрацию собственного synthetic-процесса
и получение его стека; новый targeted capture требует отдельного допуска.

## Локальные свидетельства

Каталог: /private/tmp/cua148-native-capture-cffmzrxk.
JSON и native stdout/stderr остаются локальными; в Git записан отчёт.
SHA-256 manifest:

```text
f4a270ea7ca8712face4b9829ce39b46c4be19865d4b16c518a6373e26bcb640
```

SHA-256 results.json и summary.json соответственно:

```text
f6701f9e9ee8c6405d3faa66c18a2c2921f573da56e82f38d132c952b070262c
9147e34763d35dbc22188c66d11aa28a97c6caf85fb466cbee46cf500cc86c1f
```

Независимый анализ: /private/tmp/cua154-capture-analysis.md.
Подготовка инструмента и независимые RED/GREEN записаны отдельно
в [отчёте #153](https://github.com/Poltava49/computer_use_agent/pull/155).
Ветка документов от main до запуска прошла make format/check:
1579 тестов, покрытие ветвей 91,55%, security audit без уязвимостей.
Приложение не устанавливалось, живой UI и модели не запускались.
