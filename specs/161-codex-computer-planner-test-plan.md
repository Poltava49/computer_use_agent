# План проверок общего Codex-планировщика

Issue #161. Независимый тестировщик tester158. Только synthetic/fake.
Спецификация — 161-codex-computer-planner.md. Не менять её ожидания.

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | CLI config и env с API/provider canaries; fragment prompt. | Exact Terra medium forced ChatGPT; инструменты/config отключены; prompt только stdin; один spawn; нет секретов. | test_argv_and_environment; test_prompt_stdin_only |
| AC-02 | UTF-8 фрагменты; item.error/todo/reasoning/tool/unknown; duplicate keys, NaN, non-object; multiple/late final. | Error→provider_error; tool→forbidden_tool; unknown→protocol_error; metadata отброшены; ровно один final и turn.completed. | test_decoder_event_matrix; test_decoder_fragments; test_decoder_strict_json; test_decoder_final_order; test_private_diagnostics |
| AC-03 | Общий wire #160, неверные refs/task/snapshot/context/generation, лишние поля и типы. | Только общий strict validator публикует plan; generation bool/overflow и чужие UUID отвергнуты. | test_swift_generic_binding; test_swift_invalid_wire |
| AC-04 | Stateful fake Swift helper: busy, stop twice, generation change, late response, completion reentry. | Один active и spawn, busy не заменяет; stop идемпотентен; поздний ответ не публикуется; completion однократен. | test_swift_adapter_lifecycle |
| AC-05 | Fake clock/cancel/fds/process; 1 MiB ±1, line262144 ±1, events4096 ±1; descendant удержал pipe; ESRCH, wait error. | Deadline включает stdin/read/wait; неполный EOF error; свои fd/process закрыты; TERM/KILL bounded1s; cleanup separate, без повтора. | test_transport_boundaries; test_transport_deadline_cancel; test_transport_cleanup; test_descendant_pipe_bound |
| AC-06 | Fake CLI integration того же Python port; обычный и FAST build. | Closed input/reply protocol; bundled stable Python/helper и Swift bridge; приложение не запускается. | test_fake_cli_protocol; build_normal; build_fast |
| AC-07 | Independent unit/integration, canaries; точный SHA, format/check и две сборки. | Все обязательные проверки проходят либо явно open; контент/error/raw stderr не записаны. | test_private_canaries; make_format; make_check; exact_sha_report |
| AC-08 | Diff, runtime scope, pinned #158 marker/artifacts. | Нет inference/desktop/install/Keychain и повтора #158; нет заявления закрытия #148/live/качества/скорости. | manual_scope_diff; test_frozen_158_pins |

## Интерфейс проверок

Предлагается StreamingDecoder.feed(bytes), finish(exit_code), diagnostics.
Ошибки фиксированные; rejected discriminator только из закрытого enum.
Transport принимает закрытый frame и injectable process, clock, cancel,
selector/IO и group signal. Fake CLI — отдельный синтетический executable,
не Codex, без сети. Точный публичный API согласуется до реализации.
Swift tests дополняются после фиксации API #160 без изменения AC.

## Critical сочетания

Provider error с последующим корректным final остаётся provider_error.
Cancel вместе с wait failure сохраняет primary cancelled и cleanup_failed.
Deadline вместе с удержанным descendant pipe не зависает. ESRCH требует
wait. Nonzero exit при правильном final не completed. Первый unknown
с canary не публикует canary в diagnostics.

Точные границы: timeout_ms 0/1/10000/10001 и bool; prompt пустой/NUL/
131072/131073 UTF-8 bytes; frame262144 ±1; суммарный вывод1048576 ±1;
строка262144 ±1; events4096 ±1; generation0/2^53−1/2^53 и bool.

План не разрешает реальную модель. До полного report остаются open все
непроверенные Swift/build/integration критерии. #148 остаётся блокером
final/live. Сырые события, reasoning, prompt и stderr не сохраняются.
