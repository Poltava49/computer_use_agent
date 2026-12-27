# План проверок native-границ #164

Независимый тестировщик tester158. Critical, defect=true.
База fe94e4dd68cbd3588bd3438fa18244ab111c4312. Только pure/seam и fake.
Без AX, desktop, моделей, BrowserPress, Keychain и TCC.

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | Actual boundary с lazy AXValue reader-счётчиком; search с protected=true, secure role/subrole; setter=true; plain search, unknown field, metadata read failure. | Защита безусловна: readCount=0, value=nil, writable=false, protected=true, replaceText и write отсутствуют. Plain search без защиты допустим; неизвестное поле и metadata failure отказ. | test_protected_search_no_read; test_secure_variants_no_read; test_plain_and_unknown_controls |
| AC-02 | Две retained identity через actual policy: scrollArea и child; direct membership меняется отдельно на original/prepare/send/verify; visible=true при reparent; область потеряна/заменена одноимённой. | До send invalid scope даёт ноль sends; после ACK reparent не verified, а unknown и no-repeat. Неизменные identities+membership с корректной видимостью verified; общая non-scroll verify не требует области. | test_scroll_reparent_prepare; test_scroll_reparent_send; test_scroll_reparent_verify; test_scroll_scope_identity_and_controls |
| AC-03 | Настоящий ActionPermit; fake monotonic clock внутри atomic claim; fresh capture=100 expiry=102; now=D−ε/D/D+ε/NaN/±Infinity/доcapture; более ранние caller/lease/grant; новая send capture после долгого подтверждения; cancel и copied permit. | D=min confirmed.deadline,original lease,grant,fresh.expiresAt; dispatchContext и AX budget используют D. Внутри claim finite capturedAt<=now<D, иначе ноль sends. Успех максимум один, копия/отмена не создают permit. Verify использует исходный остаток machine budget. | test_fresh_claim_boundary; test_claim_inside_atomic_clock; test_deadline_minimums; test_human_pause_and_new_send_snapshot; test_cancel_and_copied_permit |
| AC-04 | Отдельный behavior-preserving extraction commit от fe94e4d; actual source calls seam; независимые RED для трёх дефектов; тот же suite после fix; strict native compile, #159 regressions, format/check, CI SHA. | Три причинных RED до исправления, исходные ожидания неизменны, затем GREEN. Extraction не исправляет политику. Все source call sites передают факты identity/membership/phase/deadlines; нет regex/дублированной policy/готового verified. Ограничения открыты, #148/live/native key не приняты. | red_protected_search; red_scroll_reparent_verify; red_fresh_claim_expiry; same_suite_green; strict_compile; regressions159; make_format; make_check; exact_sha_review |

## Порядок и независимость

После принятия spec+plan отдельный коммит переносит прежние решения в
SystemUIBoundary без исправления. Production source реально вызывает
эти функции. До тестов ревью сверяет перенос с fe94e4d и все call sites.
Tester использует lazy value reader, счётчик чтений, факты retained identity
и direct membership из native source, реальный ActionPermit и fake clock.
Тесты не содержат копии выражений policy и не ищут regex в исходниках.

Сначала отдельно доказать RED защищённого search, RED reparent после ACK
при visible=true и RED claim при now=D. После фикса повторить именно эти
тесты, не меняя ожиданий. Дефект окружения не засчитывать RED.

Critical сочетания: защита при search+setter; reparent+visible=true;
потеря области после ACK; смена контекста и истечение непосредственно
в lock claim; cancel+копия permit. До claim sendCount=0; возможный эффект
после send требует unknown с блокировкой повторного действия.

Границы D: взять ε=0,001 с и проверить D−ε, D, D+ε; нижнюю границу
fresh.capturedAt; NaN и ±Infinity. Каждый источник min проверить как
единственный ранний предел, включая fresh expiry и original lease.
Длительную паузу человека моделировать сменой fake clock без sleep;
свежий send snapshot отличается от prepare. Проверка TTL не продлевает
исходные refs/grant/lease и не выдаёт второй permit.

До приёмки кода открыты все непроверенные проверки. Нужны результаты
strict compile, изолированных регрессий #159, format/check и exact SHA CI.
Успех этого блока не закрывает #148, native key или живую приёмку.
