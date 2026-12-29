# Независимый план проверок интеграции #207

Тестировщик: tester202. Контракт: specs/207-mvp-candidate.md.
Режим: Critical, defect=false. Только локальные автономные проверки.

| AC | Вход | Ожидаемый результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | Base #20011fab06 и перечисленные207spec исходныеcommits #191/#202/#194/#201, actual integrated tree иCIworkflow. | Manifest связывает все точные исходные и полученныеSHA; зависимости не потеряны. Frozen causal files исходных частей byte-equal. Каждый обязательный runner включён ровно один раз; конфликты контрактов не замалчиваются. | git log/show/tree/hash audit, artifacts/207-manifest.json; сравнение frozen causal SHA из доказательств частей; parse workflow count для affected mandatory runners. |
| AC-02 | Один общий integrated head; normal/FASTsource; native suites202/200ordering/194hotkeycleanup/191fixtures/201scroll и прежние guard suites; Python format/check. | Все обязательные compile/native/format/check успешны без skip и ослабления ожидаемых значений. Сверены independent tester/reviewer pins и exact-head CI. До CI/review полная приёмка не объявляется. | Serial bounded native runners с closed logs, normal/FASTbuild logs, make format/check; local verification report; independent reviewer artifact и GitHub exact-head CI evidence отдельно. |
| AC-03 | Normal app и отдельный FAST compile artifact в worktree build, hashes/source commit. Установленное приложение вне worktree. | Созданы только локальные ad hoc artifacts без certificate/Keychain/TCC edits. Прежняя установка не подменена; GUI/микрофон/модель/эффекты не запущены. | Build command/source audit, codesign display verification только generated artifacts при необходимости; artifact hashes и manifests; git diff/scope audit. Не использовать signing identity и не устанавливать app. |
| AC-04 | Итоговые отчёты и manifest без отдельной разрешённой живой пробы и без измерения речи. | Voice/action/verified live result явно NOT_RUN, latency UNKNOWN. Synthetic PASS/компиляция не выдаются за North Star MVP или достижение1s. | Проверка всех status/report fields и user-facing claims; никаких live calls в независимых тестах. |

Перед интеграцией нужен независимый precode reviewer, отличный от root,
voice194 и tester202. При конфликте контракта зависимая интеграция
останавливается. Не менять frozen тесты для прохождения общего дерева.

Комбинированные отказы сохраняют прежние проверки: отмена, deadlines,
смена окна/документа, неизвестный результат, cleanup и повторный install/remove.
Частичные локальные PASS не закрывают exact-head review и CI.
