# План проверки наблюдаемости Darwin #157

Независимый тестировщик tester158. Critical, defect=true.
Контракт — [157-diagnostic-visibility.md](157-diagnostic-visibility.md).
Текущий этап — только план, без RED и runtime.

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | SHA baseline937, frozen153 tests39+3, старый154manifest/marker/results; diff нового artifact и work. | Все старые байты неизменны; новый отдельный artifact/work не может повторить154; нет продукта/CLI/сервиса/нового scope. | test_frozen_artifacts_and_separate_work |
| AC-02 | После approval до кода: frozen937, собственный новый пустой work с TMPDIR; фактический Darwin mktemp -d создаёт только новый пустой каталог; identity/observer вызовы подменены. | Получить причинный RED требования размещения/наблюдаемости: фактический executable path вне work отвергается настоящим старым guard. Scope не ослабляется; свои пустые каталоги удалены; нет sleep/sample/native. Недоступность штатного temp не RED. | red_darwin_mktemp_scoped_visibility |
| AC-03 | Новый prepare/shim; work с пробелами/кавычкой, неподдержанные argv, symlink, external paths, inode/SHA/mode/interpreter pins; source/staging/runtime различаются. | Shim только -d создаёт новый прямой tmp child0700; unsupported не создаёт; staging0500 pinned не исполняется; runtime0500 SHA=source=staging. Нарушение пина/identity до fixture или sample даёт ноль соответствующих spawn. | test_shim_paths_and_pins |
| AC-04 | Исходные39+3 теста неизменными файлами/ожиданиями против нового artifact; PID reuse/UID/PPID/start/path/root exec/None; две проверки цепочки. | 42 регрессии проходят; root exec/None и scope loss FAIL; нет reanchor и второго sample; cleanup/write поведение153 сохранено. | test_unchanged_153_regressions_and_scope_guards |
| AC-05 | Каждый фиксированный отказ discovery; пустые records; 65534/65535/65536 попыток; unknown error, argv/env/ps/path canaries. | Все13counter keys присутствуют, int0..65535 saturated; root_changed_fields только закрытый набор уникальных имён; unknown/raw/canary не публикуются; diagnostics не разрешает sample. | test_observation_counters_and_privacy |
| AC-06 | Сначала fakes полного success и каждого missing evidence; позднее отдельный exact runtime approval всехSHA и max_runs1. | Реальная проба только после отдельного допуска. PASS требует own runtime record/chain/two checks, единственный sample pinned sleep8, nonempty stack SHA, runner0/reap. Exit0 или пустой record/stack не PASS; повтора нет. Пока runtime AC открыт. | test_positive_control_evidence_and_runtime_gate |
| AC-07 | Fake cancel до spawn/attach/poll; command15s/suite20s; sampleage3s/sample1s/wait4s/cleanup4s; marker, ESRCH, OSError, write failure, cleanup unknown. | Не более одного SIGKILL каждой собственной группе и обязательный bounded wait; ESRCH не заменяет reap; первичный отказ и cleanup сохранены; write/unknown прекращает этап, нет второго capture; marker durable и no-repeat. | test_deadline_cancel_write_and_owned_cleanup |
| AC-08 | Независимые evidence SHA и AC mapping; итоговый diff/report, фактическое состояние runtime gate. | Все проверенные/открытые AC указаны честно; нет принятия148/149/150/MVP либо нового full/targeted capture. Отчёт не объявляет причину BrowserPress по одному positive control. | test_report_scope_and_exact_evidence |

## Точный RED и границы доверия

После независимого precode approval вызвать только штатный mktemp
для собственного пустого каталога и frozen937 observer на подменённых
процессах. Старый guard проверяется настоящий, не его копия. Отказ
scope сам по себе правильный: RED доказывает слепую зону подготовки,
когда прежний placement не обеспечивает разрешённый executable внутри
work. Не заменять RED отсутствием нового API, compile error или sandbox
ошибкой. Удалять только созданные этой проверкой пустые каталоги,
не сканировать пользовательский temp и не искать прежние бинарники.

SHA frozen baseline:

```text
937e87f9756293606e4a3852a3d4f5d1ba516574fb78d813f2b0bf9271b8a350
```

Исходные39+3 regression files не изменять. Новые проверки самостоятельны.
Read-only пины до/после отделены от fake subprocess/clock/identity/IO.
Системные sleep, sample, native fixture и shell fixture не запускать
на стадии RED или fake GREEN. Короткий shim test после допуска создаёт
только собственные пустые каталоги, не исполняет runtime sleep.

## Runtime inputs и факты для fake проверок

Подготовленная staging-копия WORK/inputs/sleep закреплена до запуска
и не является sample target. Runtime actual_tmp создаётся после marker
ровно одним mktemp; canonical direct child, права0700, без symlink.
Runtime copy имеет0500, совпадающий source/staging SHA и собственный
inode record. До attach проверяется именно зарегистрированный runtime
path и полный live identity chain, не stdout/argv или совпадение имени.
Подмена inode/size/mode/SHA на любой фазе даёт FAIL без sample.

Тестировать CLI формы, unknown input file и manifest без self-hash.
Никакая подмена manifest не удаляет marker. Работа с пробелами и кавычкой
не использует eval; неверный argv shim не пробрасывается в mktemp.

## Critical сочетания и положительный контроль

Sample вышел между poll и kill; ESRCH вместе с wait failure; отмена
перед attach после успешной первой проверки; изменение root identity
между проверками; timeout плюс ENOSPC при записи evidence. Эти случаи
не становятся PASS и не дают следующего действия. Собственный cleanup
проверяется fake ownership: чужой PID/group не сигнализируется.

Позднейший реальный запуск требует отдельного review точных script,
manifest, shim, fixture, interpreter, tests SHA и лимита одной попытки.
Нынешний план такого допуска не даёт. При любом результате реального
запуска повтор запрещён; следующий BrowserPress capture требует другого
контракта. AC-06 открыт до этого отдельного запуска и проверки stack.

Итоговый отчёт не скрывает пропуски и не принимает #148 или149/150.
Без desktop, моделей, Keychain, сети, полного native suite и продукта.
