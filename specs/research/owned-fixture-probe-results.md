# Own-console probes: результаты #57

Root выполнил один контролируемый runtime batch собственных console fixtures.
Все три cases прошли. `native_bridge_proof=false`: positive native bridge не
реализован и не доказан. Этот отчёт фиксирует evidence, не меняет спецификацию.
Повторного запуска при подготовке отчёта не было.

## Проверенные версии

- [Probe contract](../owned-fixture-probes.md):
  `0ea05c4458eded349093faaa1f6970fa37948cf1`.
- [ABI](../owned-fixture-probe-abi.md):
  `07c4d9f96d039d7fe5921db20883ae05a93ed307`.
- [Loader contract](../owned-fixture-probe-loader.md), включая ownership:
  `3d91b72d1601344eac74297dff071b17bf2c1c58`.
- Native source: `199766fedd3d17c5dccd374ee96063eda6203d07`.
- Python supervisor: `9e58e37df5ed0e4410d7b68e135efd9db241d7d5`.
- Checkout фактической валидации и [runbook](../owned-fixture-probe-runbook.md):
  `dee7660813d836f0dc9b2d74742b3e6b809490c3`.

## Стадии и evidence

Имена ниже обозначают локальные validation receipts. Raw native данные и
артефакты запуска в Git не добавлены.

| Стадия | Наблюдённый результат | Receipt |
| --- | --- | --- |
| C0 | Пять compile/link targets: exit0, diagnostics0; binaries не исполнялись | `cua-fixture57-loader-validation.json` |
| Link inspection | У R/faults нет CF/Security imports и startup dependencies | тот же C0 receipt |
| Native fakes | P-10/H-10/L-01…07: exit0, stdout/stderr пустые; real Mach/Security/spawn отсутствуют | `cua-fixture57-fault199-execution.json` |
| Python fakes | 70 unit + один installed subprocess test прошли; реальные shim/probes не вызывались | `cua-probe57-python-validation.json` |
| C1 | Четыре ad-hoc signing команды прошли offline с timestamp=none; A-copy создан после signing A и совпадает | `cua-fixture57-c1-validation.json` |
| Runtime | Один batch, dedicated Python с `-I -S`, exit0, stderr пустой, strict JSON passed | `cua-fixture57-runtime-validation.json` |

C0, fake execution и C1 не выдаются за runtime identity proof. Подпись ad-hoc
не устанавливает publisher trust. Full `make check`/CI — отдельная проверка;
этот отчёт не утверждает её результат.

## Три контролируемых runtime observations

| Case | Что подтвердил принятый native receipt |
| --- | --- |
| SELF | Kernel self-message audit trailer и независимые штатные Security self/guest checks; static A/A-copy/B matrix |
| CHILD_OTHER_BUILD | A stage0 → один fixed exec B stage1; NOTE_EXEC latch, audit observation и штатные exact-code checks |
| CHILD_SAME_BUILD | A stage0 → один fixed exec A-copy stage1; exact copy принят при том же контролируемом протоколе |

A/B имеют одинаковые identifier/version metadata и различный код. Различный
build отвергнут под exact requirement A; подписанная точная копия A принята.
Child cases выполнялись последовательно. Две WNOWAIT observations и один final
reap каждого child входят в прошедший case contract.

Итоговые counters: `children_spawned=2`, `children_reaped=2`,
`active_children=0`, `intentional_execs=2`. Все три case booleans равны true.
`all_owned_rights_closed=true`, native и supervisor `cleanup_unknown=false`.
Ни GUI, ни модель, ни LaunchAgent, ни пользовательские файлы не использовались.

## Сохранённый RED и исправление

Исходный fake запуск на `82762c2b4d86036db13d8d4e8fb395c51a4c61bf` завершился
ошибкой. Его receipt `cua-fixture57-fault-execution.json` сохранён как RED.
Диагностика установила: linked framework startup добавлял environment entry
до main. Без startup framework linkage admission видел исходные exact4 entries.

Контракт не ослаблялся: нет extra-key allowlist, фильтрации неизвестных entries
или нового `requires` к пользователю. После принятой loader specification
собственные R/faults лишены startup CF/Security dependencies. Production R
загружает public frameworks только после strict admission; fakes не имеют
реального loader fallback. Handle ownership сохраняется при неопределённом
CF cleanup. Исправленная версия прошла отдельные fake и runtime stages.

## AC и предел вывода

| Критерии | Evidence и граница |
| --- | --- |
| P-01/ABI-06 | Спецификации приняты до соответствующего кода; runtime разрешён отдельно |
| P-02/L-02…03 | C0 и symbol/dependency inspection отделены от execution |
| P-03…09 | Один runtime receipt подтверждает три заданных cases и cleanup этого batch |
| P-10/H-10/L-04…07 | Same-source fault tests проверяют приобретение, отказ и cleanup через fake API |
| P-11/H-01…09 | Python schema/supervisor tests и installed subprocess проверяют закрытые outputs и порядок supervision |

Универсальная B-EXEC гарантия, отсутствие ABA/потерь NOTE_EXEC во всех schedules,
B-BOOT sender bootstrap, Swift wire/clock mapping и полная Cocoa resource
identity **не доказаны**. Console observations не заменяют эти доказательства.
Исходное ограничение #57 для generic #49 сохраняется; generic #49 остаётся
blocked. Positive bridge остаётся false. Автоматический повтор runtime не нужен.
