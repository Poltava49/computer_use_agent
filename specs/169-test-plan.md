# План проверок #169: Читаемое подтверждение

Независимый тестировщик tester158. План до кода и до RED.
Спецификация — [169-readable-confirmation.md](169-readable-confirmation.md).

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | Actual renderer и offscreen widget, предложение replaceText4096scalars с последним Unicode marker, максимальные подписи, grant, question512scalars; короткая строка, non-normalized Unicode. | Полный документ содержит исходные значения без нормализации/обрезки; значение ровно один раз с назначением; последний marker и строка доступны; grant сохраняет OpenAI/Codex/одну команду; полный вопрос. | test_full_confirmation_document; test_unicode_last_scalar; test_question512_and_grant |
| AC-02 | Настоящий NSTextView/NSTextField document/layout, scroll до конца; multiline только widget test; panel properties, button frames; без orderFront/app.run. | Readonly selectable plain text; vertical scroll и width wrapping; конец доступен при неизменном размере; кнопки вне viewport; nonactivating,key=false,main=false; окно не показано. Недоступный WindowServer — ограничение, не RED. | test_actual_widget_scroll_geometry; test_readonly_selectable_plain; test_offscreen_panel_properties |
| AC-03 | Actual ComputerTaskResult всех existing status/reason: succeeded,clarification,cancelled,limit,denied,unsupported,staleContext,failed,unknown,busy,cleanupUnknown. | Русские различимые сообщения без raw enum/taskID/reasonID; только succeeded сообщает проверенный успех; вопрос целиком; unknown/cleanupUnknown не обещают готовность/повтор. Результат ядра неизменен. | test_actual_status_renderer_matrix; test_unknown_no_retry_wording; test_result_unchanged |
| AC-04 | Actual presenter с A token, status update, confirm/deny/cancel twice; replacement B token; late A callback; callback reentry. | Status не заменяет параметры A; один terminal callback с исходным token илиnil; после cancel confirm unavailable; replacement отменяет A перед публикациейB; lateA не трогает B; новых actions/timers нет. | test_status_proposal_isolation; test_callback_once_and_cancel; test_replacement_and_late_callback |
| AC-05 | Approved extraction со старой компоновкой и formatting/callback безfix; actual widget RED; те же тесты GREEN; строгая компиляция; focused UI/composition/cleanup, format/check, source callsites. | RED причинный: clipped конец или отсутствие scroll/полного вопроса/русских статусов, не compile/env error. GeneralComputerApp использует тот же renderer/widget; все регрессии неизменны, exactSHA и ограничения сохранены. | red_actual_confirmation_scroll; red_status_and_question; same_suite_green; strict_compile; composition_cleanup_regressions; make_format; make_check |

## Actual offscreen проверка

Проверять настоящие document string, layout и clip/document geometry,
а не дубликат renderer или готовое значение everythingVisible.
Unicode ввод строится синтетически в памяти: 4096 скаляров с end marker
внутри предела; 512 скаляров вопроса; сочетания combining и non-BMP.
Полные параметры в test log не печатать. Переносы/newline для widget
не расширяют допустимые входы ядра. Marker остаётся доступен после
scrollToEnd при неизменных размере панели и доступности кнопок.

Пока ждём ответ, status update, повторный cancel и late callback
совмещаются с заменой proposal. Original token и порядок callback
проверяются записью событий; callback не вызывает действие ОС.

При невозможности offscreen вызова сначала после review разрешён
механический extraction прежней компоновки без исправления. Затем RED
на настоящем widget и renderer, только потом fix. Error компиляции,
недоступность AppKit/WindowServer и timeout не доказывают дефект.

## Допуск и передача

Этот план не разрешает RED или исправление до независимого review
точной версии spec+plan. После допуска получить RED, сохранить sourceSHA
и те же ожидания, затем повторить GREEN. До всех фактических проверок
formal tester report не создавать. CI/full checks и окончательная
приёмка отдельно привязываются к точному коммиту.

Без моделей, голоса, desktop, Keychain, TCC, установки и BrowserPress.
Успех этого блока не доказывает готовность MVP.
