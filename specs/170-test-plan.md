# План проверок #170: Полнота signing fixture

Независимый тестировщик tester158. План до кода и до RED.
Спецификация — [170-signing-fixture-modules.md](170-signing-fixture-modules.md).

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | Существующий run-signing-checks.sh на старом SHA, только его fake tools и isolated source tree. | Независимый RED: cp отсутствующего codex module до ожидаемой успешной signing fixture сборки. Не считать отказ env/network/compiler/ключей RED. Продукт build.sh неизменен. | red_existing_signing_fixture_missing_module |
| AC-02 | Тот же runner послеfix; все существующие success и failure сценарии, все существующие режимы упаковки; шесть текущих модулей. | Прежние проверки и exit expectations сохранены. Каждый упакованный __init__/voice_cycle/voice_trial/codex_events/codex_transport/codex_runner побайтово равен соответствующему source; modules не импортируются и не исполняются. | test_existing_signing_scenarios; test_packaged_module_bytes_all_modes |
| AC-03 | Actual packaging list build.sh или явно перечисленный полный текущий набор; удалить один обязательный module только в собственном temp tree. | Нет молчаливого пропуска текущих модулей; missing обязательный файл вызывает отказ. Source/build.sh не меняются; no skip/xfail; future-list changes становятся видимым расхождением при выбранной list-derived проверке. | test_required_module_completeness; test_missing_module_in_private_tree |
| AC-04 | Diff до/после, fake traces security/codesign/swiftc, format/check, независимое ревью exactSHA и CI. | Меняются только fixture setup/completeness/tests/docs. Identity/strict verify/leaf/DR/ad-hoc/cleanup и отрицательные сценарии не удалены; настоящие Keychain/codesign/model/desktop не запущены. Постоянная подпись/#148/live не приняты. | test_fixture_scope_and_regressions; make_format; make_check; exact_sha_review |

## Изоляция fake tools и отрицательные сценарии

Запускать существующий runner с его собственными fake security/codesign
и компиляторами, не отдельную имитацию ожидаемого результата. До RED
статически сверить PATH и fake dispatch; реальный codesign не вызывать.
Сохранить прежние проверки identity, strict verify, leaf, DR, ad hoc,
interrupt и cleanup с исходными ожидаемыми кодами.

Побайтовая проверка относится к каждому существующему success mode.
Негативный missing-module случай использует только отдельное temp tree;
не удалять и не переименовывать source. Не импортировать packaged Python.
Фиксировать source и test SHA до и после; не менять build.sh.

## Допуск и передача

Этот план не разрешает RED или исправление до независимого review
точной версии spec+plan. После допуска получить RED, сохранить sourceSHA
и те же ожидания, затем повторить GREEN. До всех фактических проверок
formal tester report не создавать. CI/full checks и окончательная
приёмка отдельно привязываются к точному коммиту.

Без моделей, голоса, desktop, Keychain, TCC, установки и BrowserPress.
Успех этого блока не доказывает готовность MVP.
