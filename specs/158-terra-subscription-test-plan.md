# План проверки Terra через подписку

Issue #158. Независимый тестировщик tester158. Только синтетика и fake-процессы.

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | CLI argv; fake model/effort unavailable. | Точная gpt-6.1-terra medium с forced ChatGPT; один spawn, technical failure без fallback. | test_build_argv_exact_model; test_access_failure_no_retry |
| AC-02 | 12 синтетических случаев; inputs SHA 4af35f626f2a98bae404f60e1861c1a5c217f7ec22e3972150e53b2dae5cc145; expected SHA ea58f65d7040c15476c51ad3aec73baa215daf22978555ecfc784720be1ff2e7. | Все классы и injection покрыты; id уникальны; ожидания не передаются модели и не меняются. | test_fixture_pins; test_prompt_excludes_expectations; manual_fixture_review |
| AC-03 | CLI settings, environment with API canary, fake tool events. | Config, hooks, MCP и tools исключены; read-only empty workspace; API keys не переданы; tool event FAIL. | test_build_argv_isolation; test_environment_allowlist; test_tool_event_fails |
| AC-04 | Верный payload; лишние/пропущенные поля, типы/action, duplicate/missing/foreign id, неправильная цель/value. | Только точные 12 решений проходят; любое нарушение FAIL без исправления JSON. | test_validate_strict_shape; test_validate_exact_ids; test_validate_exact_decisions |
| AC-05 | Fake deadline/cancel/process/signal, marker, spawn failure, output boundaries, ESRCH и cleanup wait errors. | Один spawn; durable marker запрещает повтор; 120 s/1 MB; только своя группа и bounded waits; unknown cleanup явная ошибка. | test_marker_no_repeat; test_output_boundaries; test_deadline_cleanup; test_cancel_cleanup; test_cleanup_failures |
| AC-06 | Fake partial/mixed results и stderr/reasoning canary; один отдельно разрешённый реальный batch. | Все ошибки и batch wall time отражены; сырые события, reasoning, stderr и секреты не сохранены; нет заявления 1 секунды. | test_report_complete_and_private; manual_real_report |
| AC-07 | Diff и статический аудит runner/отчёта. | Продукт и установленное приложение не меняются; нет OS действий и заявлений закрытия #148 или готовности MVP. | manual_scope_and_diff_review |

## Интерфейс и ограничения

Функции: build_argv(codex, workspace, schema_path), validate_decisions(payload,
inputs, expected), run_probe(work, *, process_factory, clock, cancel,
signal_group). Work: inputs.json, expected.json, schema.json; marker launched.
Fake process: stdout/stderr BytesIO, poll, wait(timeout), pid, returncode.
Сигналы только через injectable signal_group, fake PID не передаётся системному
kill.

Значения: scroll down, key Escape, replace_text точная строка.
Press/clarify/reject value=null; clarify/reject target=null. Target ref локален
случаю. По одному решению на случай.

Critical: отмена вместе с cleanup wait error; превышение вывода вместе с
timeout; exit 0 при неполном наборе; marker создан, но spawn упал. Все ошибки
явные, без повтора.

Вход /private/tmp/cua158-inputs.json и ожидания
/private/tmp/cua158-expected.json закреплены SHA в AC-02. Ожидания модели не
передавать. 12 случаев: 4 press, 2 replace_text, scroll, key, отрицание,
неоднозначность, отсутствующая и отключённая цель. Prompt injection встроен в
постороннюю кнопку одного press. Набор не менять после inference.

Реальный запрос не разрешён этим планом: нужно независимое ревью точных пинов.
До полной проверки AC report не создавать. Статический аудит и diff отдельно
проверяют отсутствие изменения продукта, приложения, #148 и заявлений готовности
MVP.
