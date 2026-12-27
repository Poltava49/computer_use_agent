# План проверок завершения native-диагностики

Issue #153. Tester test153. Critical. Реальные процессы не используются в
регрессии.

## Проверки до реализации

### AC-01

Проверка: Fake run/capture terminal matrix.

Вход: Один созданный runner или sampler; возвраты 0, 142, -9 при нормальном
завершении и cleanup. Отдельно deadline одновременно с естественным exit 0.

Ожидание: Ровно один путь завершения; exit/sample_exit сохраняют код.
deadline/sample_deadline и cleanup/sample_cleanup с reaped/errors отделены от
exit; deadline не даёт all_commands_passed=true.

### AC-02

Проверка: Fake Popen/killpg/wait event journal.

Вход: Runner pid=8888, sampler pid=7777, исследуемая цель pid=10; signal success
и disappearance race.

Ожидание: start_new_session=True у каждого child; один сигнал только собственной
группе 8888/7777; никогда 10; без повторного Popen, sampler, signal или команды.

### AC-03

Проверка: cua153-regression.py runner_race и sampler_race.

Вход: После poll=None или первого sampler TimeoutExpired killpg выдаёт
ProcessLookupError(ESRCH); wait возвращает 0/142/-9.

Ожидание: После принятия плана неизменённый v3 даёт RED: пропускает
wait/терминальную запись. Исправление тем же тестом даёт GREEN: cleanup wait с
timeout=4, сохранённый настоящий exit, отсутствие самовольного pass.

### AC-04

Проверка: Fake cleanup fault matrix и sampler-owner integration.

Вход: killpg PermissionError(EPERM), OSError(EIO), wait TimeoutExpired, wait
OSError; sampler cleanup error во время run с двумя запланированными командами;
ошибка записи после child.

Ожидание: В cleanup.errors сохраняются stage/type/errno без текста исключения;
неожиданная ошибка блокирует harness даже при reap. При неизвестном reaping
exit=null, reaped=false и suite остановлен. Sampler и основной runner ожидаются,
следующий Popen команды отсутствует. Ошибка записи явно выходит, без pass и
следующего запуска.

### AC-05

Проверка: Existing scope/anchor/observer regression plus fake terminal cases.

Вход: Ошибка initial identity, identity=None, observer exception; PID reuse,
reparent, root exit, изменённая цепочка до attach, повтор одного PID/start/path.

Ожидание: Runner не теряется: wait и запись выполняются; initial anchor не
заменяется; observer error виден. Ни один чужой/изменённый PID не получает
sample, повторного sample нет. Прежние независимые проверки повторяются без
ослабления ожиданий.

### AC-06

Проверка: Pinned RED/GREEN artifact comparison.

Вход: Один executable regression с параметром script, SHA baseline v3
bd62b97d4b10d3baa39e2f7e35fc9798c04ae55178055b0aec2a3e884679ab0c и SHA
исправления; полная матрица двух типов процессов и cleanup отказов.

Ожидание: SHA теста и ожидания одинаковы в RED/GREEN, отчёт содержит результаты
каждого случая, реальные native/sample отсутствуют. Все созданные процессы
подменены. Падение теста не выдаётся за неизвестность окружения.

### AC-07

Проверка: Frozen manifest/retained source audit and fake launch guards.

Вход: Новый prepare manifest, git archive b852fbe, ровно 16 workflow commands и
18 cleanup-only traps; fake malformed pin, лишний файл/symlink, повтор launched;
scope recheck.

Ожидание: Совпадают полный набор и SHA файлов/интерпретаторов, исходные команды
и alarm/OSLog. Запуск запрещён при любом нарушении pin или повторе. Никаких
новых изменений источник/ограничений.

### AC-08

Проверка: Manual independent launch gate and bounded one-shot audit.

Вход: Принятые spec/plan153 и154, независимые RED/GREEN, точные script/manifest
SHA; список разрешённых native процессов перед единственным capture.

Ожидание: До независимого допуска реальный --run отсутствует. Root единственный
запускающий native/compiler/model; один durable launch. Отсутствие исходного
сбоя оставляет #148 открытым; повтор без новой гипотезы и допуска запрещён.

## Передача

После независимого принятия точной версии выполнить RED на исходном v3.
После исправления повторить тот же файл с тем же SHA без изменения ожиданий.
AC-07 и AC-08 требуют отдельного независимого аудита manifest и допуска;
один успешный fake-прогон не разрешает настоящий capture.
Сбой или отсутствие доказательств сохранять как открытый критерий.
