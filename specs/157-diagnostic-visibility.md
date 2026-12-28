# Проверка наблюдаемости собственного процесса на Darwin

Issue [#157](https://github.com/Poltava49/computer_use_agent/issues/157).
Режим critical, defect=true. Писатель root, архитектор architect157.
Разработчик dev157. База документов — main 86c9c7a.

## Цель и подтверждённый дефект

До следующего BrowserPress capture проверить фактическую наблюдаемость
собственного процесса: размещение внутри work, живую цепочку identity
и непустой стек. Успешный exit команды не заменяет эти свидетельства.

В #154 все 16 результатов имеют пустые processes. Стеков нет. Сохранённый
путь команды 02 находится в пользовательском temp вне work. На Darwin
`mktemp -d` без шаблона не гарантирует выбор TMPDIR. Прежний observer
правильно исключает такой executable, но не сохраняет причину отказа.
Это дефект подготовки диагностики, а не установленная причина BrowserPress
exit 142. Смена identity корня при exec остаётся гипотезой.

## Область изменений и неизменяемые входы

Создать только новый одноразовый исследовательский артефакт
`/private/tmp/cua157-visibility.py`, его закрытые fixtures, shim и независимые
проверки. В Git входят спецификация, план и отчёт с SHA артефактов.
Не создавать продуктовый CLI, сервис или постоянную установку shim.

Исходник #153 `/private/tmp/cua153-native-capture.py` неизменяем. Его SHA-256:

```text
937e87f9756293606e4a3852a3d4f5d1ba516574fb78d813f2b0bf9271b8a350
```

Старый capture `cua148-native-capture-cffmzrxk`, manifest, marker и результаты
задачи #154 не изменяются и не используются повторно. Swift, C++, native-тесты,
fixtures проекта, OSLog, alarm, ожидаемые результаты и ожидания неизменны.
Запрещены targeted BrowserPress, полный native suite, живой UI, модели,
сеть, Keychain и поиск прежних бинарников в пользовательском temp.

## Этапы и разрешения

1. Писатель и архитектор фиксируют этот контракт. Независимый тестировщик
   готовит план. Ревьюер принимает точную версию до реализации.
2. Тестировщик сохраняет RED на неизменном 937 до исправления. Допустимы
   подменённые процессы и короткая проверка фактического Darwin mktemp:
   создавать только новые собственные пустые каталоги, удалять только их.
   Если штатный temp недоступен, это ограничение проверки, а не RED/GREEN.
   Никакого sleep, sample или запуска native на этом этапе.
3. Разработчик реализует новый артефакт. Независимые проверки дают GREEN.
   Исходные 39+3 регрессии повторяются без изменения файла и ожиданий.
4. Отдельное независимое ревью принимает точные SHA script, manifest,
   shim, fixtures, интерпретатора и тестов, а также один реальный запуск.
   До этого допуска запуск sleep/sample запрещён.
5. Одна реальная positive-control проба создаёт собственный sleep-процесс
   и один sample. Повтора при любом результате нет. Следующий BrowserPress
   capture требует другого контракта и отдельного точного допуска.

## Интерфейс исследовательского артефакта

Сохранить формы `--prepare` и
`--run WORK --approved-manifest SHA256`. Иные сочетания — ошибка до spawn.
Prepare создаёт новый уникальный work и сохраняет manifest.json. Он не
запускает fixture или sample. Возвращает JSON с work: absolute-path string
и manifest_sha256: 64 lowercase hex. Run принимает только этот manifest,
его SHA и независимый допуск на одну пробу. Внешние команды не принимаются.

Manifest содержит schema_version: 1, purpose: "visibility-positive-control",
script_sha256, baseline_sha256, interpreter_path, interpreter_sha256,
work, tools_path, tmp_path, shim_sha256, fixture_sha256,
sleep_source_path, sleep_source_sha256, sleep_copy_path,
sleep_copy_sha256, base_path, limits и полный перечень подготовленных
неизменяемых входных файлов с SHA-256, размером, правами и inode.
Перечень не включает сам manifest: его SHA передаётся отдельно,
поэтому рекурсивного хеша нет.
Пути абсолютные и canonical. Источник sleep — только `/bin/sleep`.
SHA script и фактического интерпретатора проверяются до запуска.
Поле sleep_copy_path обозначает только подготовленную staging-копию
`WORK/inputs/sleep`, существующую уже после prepare, а не случайный runtime
путь. Её SHA должен совпадать с sleep_source_sha256. Каталог inputs имеет
права 0700, staging-копия — 0500. Она не исполняется и не является целью sample.
Её путь, SHA, размер, права и inode проверяются перед запуском fixture.
До допуска reviewer получает полный перечень с правами и размерами.

В work расположены command-1/tmp, command-1/tools/mktemp, fixture.sh,
manifest.json и последующие свидетельства. Все каталоги имеют права 0700.
Не допускаются symlink, подмена inode между проверкой и использованием,
внешний tools/tmp или неизвестный входной файл. Исполняемые файлы имеют только
необходимые права владельца. Sleep должен быть обычным Mach-O файлом.
Проверки повторяются непосредственно перед spawn. Нарушение пина — FAIL
без spawn. Marker `launched` создаётся эксклюзивно и durable до spawn;
наличие marker всегда запрещает run. Ошибка после marker его не удаляет.

Shim принимает только единственный аргумент `-d`. Он вызывает абсолютный
`/usr/bin/mktemp` с `-d` и заранее встроенным абсолютным шаблоном
`WORK/command-1/tmp/tmp.XXXXXXXX`. Использовать корректное shell quoting,
в том числе для work с пробелами. Запрещены eval, произвольный TMPDIR,
передача неподдержанных аргументов дальше и fallback в пользовательский temp.
Неподдержанные аргументы дают ненулевой exit без создания каталога.
Только окружение дочерней fixture получает PATH с tools первым; базовый
PATH фиксирован как `/usr/bin:/bin:/usr/sbin:/sbin`. Внешнее окружение
не меняется и не сохраняется. Системный mktemp не заменяется.

Fixture запускается ровно вектором `/bin/sh`, `-c`, fixture_text,
где fixture_text — точные UTF-8 байты pinned fixture.sh без завершающего
перевода строки. Так сохраняется механизм runner #153; нет внешней команды
из аргументов пользователя. Fixture получает temp через единственный вызов
`mktemp -d`. Его единственный canonical результат обязан быть новым обычным
каталогом непосредственно в WORK/command-1/tmp, без symlink и с правами 0700.
Затем fixture копирует staging-копию ровно в `<actual_tmp>/sleep` с правами
0500, проверяет SHA против sleep_source_sha256 и только после успеха
запускает эту runtime-копию. Вектор её запуска содержит ровно два элемента:
canonical runtime path и строку `8`. Никаких дополнительных параметров нет.
Shell запускает ребёнка в фоне, выполняет wait его точного PID и возвращает
его exit; после wait есть явное завершение shell. Это предотвращает
оптимизацию последней команды в exec без обхода исходного механизма запуска.
Запрещены exec, прямой Popen sleep, broker, перепривязка anchor
и обход exec отдельным root.
Точный текст fixture и все вспомогательные входные файлы входят в manifest.

Случайный actual_tmp и runtime sleep отсутствуют в подготовленном перечне:
они появляются только после durable marker. Manifest отдельно фиксирует
разрешённые runtime outputs: один tmp.<8 символов> непосредственно в tmp,
его единственный файл sleep, runner stdout/stderr, observation records,
один каталог sample с stack.txt и sample-result.json, results.json,
summary.json и marker launched. Дополнительные неизвестные входы или
executable запрещены. При проверке перед attach observer обязан сверить
canonical runtime path с зарегистрированным actual_tmp, отсутствие symlink,
тип обычного Mach-O файла, права, размер, inode и SHA с runtime записью
после копирования и SHA staging/source. Подмена или иной executable означает
FAIL без sample. Нельзя выбирать цель по argv или сканировать внешний temp.
Проверенные runtime_tmp_path, runtime_sleep_path, runtime_sleep_inode и
runtime_sleep_sha256 записываются только как разрешённые пути внутри work
в results.json; произвольные строки stdout не являются доказательством scope.

## Наблюдение, лимиты и завершение

Сохранить решения identity, same_identity и confirmed_scope исходного 937:
UID, PID, PPID, start, executable path, принадлежность work и обе проверки
живой цепочки перед attach. Изменение root identity, в том числе exec,
или initial identity=None означает FAIL. Не менять anchor, не игнорировать
path и не расширять область до внешнего temp. Диагностика не меняет допуск.

Пределы: poll 0,15 секунды; sample только после возраста более 3 секунд;
sample 1 секунда; первое ожидание sampler 4 секунды; cleanup wait каждого
собственного runner/sampler 4 секунды; command deadline 15 секунд;
suite deadline 20 секунд. Cleanup уже созданных процессов может добавить
до 4 секунд на владельца. Новых действий после deadline нет. Собственный
sleep длится 8 секунд. Native alarm и ожидания проекта не затрагиваются.

Разрешён только один sample точного pinned sleep, не его родителей
или произвольных потомков. Сохранить запрет повторного sample одного
PID/start/path. Root exec/None, потеря цепочки, отмена, timeout, неизвестный
исход и ошибки записи/cleanup завершают этап с FAIL. Отмена проверяется
перед spawn, перед attach и при polling. Только собственные созданные
группы runner/sampler получают не более одного SIGKILL каждая. После него
обязателен bounded wait. ESRCH не заменяет wait. Сохранить обработку #153
для PermissionError, OSError и неизвестного reaping. Нет широкого pkill.

## Формат свидетельств

Сохранить прежние поля runner exit: int|null, deadline: bool,
cleanup: {reaped: bool, errors: [{stage, type, errno}]} и processes: list.
Для sampler — sample_exit, sample_deadline, sample_cleanup и sample_status.
Stage/type — фиксированные коды, errno — int|null, без текста исключения.

В results.json добавить observation: объект schema_version: 1,
counters и root_changed_fields. Counters — словарь только фиксированных
ключей ниже с целыми значениями 0..65535; при насыщении значение остаётся
65535. Все ключи присутствуют и при пустом processes:

```text
initial_identity_missing, identity_ps_nonzero, identity_parse_failed,
identity_uid_mismatch, root_identity_changed, parent_identity_changed,
child_identity_missing, child_parent_mismatch, executable_outside_work,
executable_not_regular, not_macho, eligible, scope_changed_before_attach
```

Root_changed_fields — уникальные имена из pid, ppid, uid, start, path.
Отказ получения identity различает nonzero, parse и UID фиксированным
счётчиком. Диагностика не получает права на sample. Допустимы PID, UID,
start собственного корня и проверенных потомков. Запрещены argv, env,
сырые строки ps, произвольные внешние пути и тексты ошибок. Фиксированный
`/bin/sleep` и разрешённые canonical пути work не являются внешними данными.

Для успешного sleep record обязательны PID/PPID/UID/start, canonical path,
binary_sha256, полная проверенная цепочка root→sleep и обе свежие проверки
до attach. Сохранить stack.txt, его ненулевой размер и SHA-256,
sample-result.json, results.json и summary.json. Summary содержит
manifest_sha256, status: "pass"|"fail", reason: фиксированный код,
actual_tmp_inside_work: bool, fixture_observed: bool,
live_chain_verified: bool, stack_sha256: string|null и reaped: bool.
Коды reason: complete, pin_failed, scope_rejected, no_fixture_record,
stack_missing, sample_failed, deadline, cancelled, evidence_write_failed,
cleanup_failed. Несколько отказов сохраняются в исходных полях результата;
reason выбирает первый по времени, без маскирования последующих ошибок.

Pass требует все свидетельства одновременно: temp внутри work;
совпадение source, staging и runtime SHA; record
точной копии sleep с совпадающим SHA; живая разрешённая цепочка; ровно один
sample с exit 0 без deadline; непустой стек и его SHA; runner exit 0;
подтверждённый reap без ошибок. Иначе FAIL, даже при exit 0 fixture.
Ошибка записи может сделать отчёт неполным: это явный FAIL, а не pass.

## Критерии приёмки

- AC-01. Замороженные #153/#154 и код продукта неизменны. Новый артефакт
  ограничен этим контрактом; отдельные manifest/work не дают повторить #154.
- AC-02. Независимый RED на исходном 937 до исправления связывает реальное
  Darwin размещение `mktemp -d` вне work с отказом прежнего guard. Scope
  не расширяется; собственные пустые каталоги удалены; sleep/sample нет.
- AC-03. GREEN проверяет фактическое размещение shim внутри work, quoting
  пробелов и отказ unsupported argv, symlink, внешних путей и неверных пинов.
  При отказе нет spawn; каталогам назначены права 0700.
- AC-04. Неизменные 39+3 регрессии #153 проходят. Сохраняются PID reuse,
  UID/PPID/start/path, root exec/None, обе свежие проверки, no-repeat,
  обработка write/sample/cleanup и остановка при неизвестном результате.
- AC-05. Каждый тип отказа наблюдения даёт ограниченный фиксированный код.
  При пустых processes счётчики присутствуют. Секреты argv/env и сырые
  данные ps не попадают в свидетельства. Guard не ослаблен.
- AC-06. После отдельного точного допуска одна реальная проба даёт все
  постусловия pass, включая record, живую цепочку и непустой stack SHA.
  Пустые records/stack и один exit 0 дают FAIL без повторной попытки.
- AC-07. Отмена, deadline, запись, ошибка cleanup и неизвестный исход
  останавливают этап; собственные runner/sampler завершаются и ожидаются
  по правилам #153. Marker запрещает повтор; нет последующего capture.
- AC-08. Независимый отчёт связывает AC с доказательствами и точными SHA.
  Непроверенные критерии остаются открытыми. Эта проба не закрывает #148,
  не принимает #149/#150 и не разрешает targeted/full native capture.

## Риски, откат и передача

Polling не доказывает полноту наблюдения коротких процессов. Positive control
не доказывает причину BrowserPress timeout или работоспособность продукта.
Signing fixture с env -i и своим mktemp не перехватывается shim; менять её
и обещать наблюдаемость всех процессов suite запрещено.

Если guard отвергает реальный root exec/None, остановиться с наблюдаемой
причиной. Возможное изменение механизма запуска требует другого контракта.
Откат — не использовать новый артефакт; продукт и старые данные неизменны.
После writer и architect проверки передать точную spec независимому tester.
Реализация начинается после принятия spec и плана reviewer. Runtime допускается
только после отдельного ревью точных пинов и лимита одной попытки.
