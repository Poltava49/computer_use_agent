# Динамические проверки: матрица пробелов

Issue #31. База аудита — main0870de1. Спецификация зафиксирована до новых тестов.
Изменение не создаёт очередь действий, observer или продуктовый журнал.
GUI и модели не запускаются. Все gates относятся к тестовым адаптерам.

## Матрица контракт → существующий тест → пробел

| Контракт | Существующая проверка | Решение |
| -------- | --------------------- | ------- |
| Отмена до отправки, writes0 | test_execution.py::test_refusals[cancelled] | Добавить отмену внутри ожидающего preflight read |
| Доступ и идентичность до отправки | test_refusals[target_changed], test_invalid_observation_revocation_and_private_identity | Добавить изменение policy/identity после входа в read |
| Cancel после отправки, unknown, без повтора | test_session_lifecycle.py::test_cancelled_write_cannot_be_repeated; test_mcp_stdio.py::test_protocol_cancellation | Уже покрыто; не дублировать |
| Приоритет отмены при ошибке verifier | test_verifier_timeout_and_bounded_observation не сочетает отмену и ошибку | Подтверждённый дефект вынесен в отдельный fix #37 |
| Pending после завершённой записи | test_cancelled_write_cannot_be_repeated; test_timeout_preserves_live_write | Добавить недостоверную сверку completed writer |
| Позднее поколение окна | test_window_session.py::test_cancel_busy_and_close сначала отменяет первый вызов | Добавить второй busy observe при неотменённом первом |
| EOF/SIGTERM idle и prompts | test_entrypoint_shutdown; test_picker_refuses_before_mcp_and_cleans | Уже покрыто |
| Удержание worker при shutdown | test_sigterm_retains_initializing_worker; test_signal_during_work_or_failed_cleanup | Добавить in-flight readonly observe_window в production CLI |
| Поздняя ошибка readonly worker | test_timeout_and_unexpected_error без отмены | Добавить shutdown с поздним SECRET-исключением |
| Sticky cleanup/fd/TTY | test_signal_during_work_or_failed_cleanup; picker cleanup_error; native smoke | Переиспользовать квитанции, не создавать новый framework |
| Замена окна/PID reuse | test_window_picker_stdio replace/pid_reuse; test_window_catalog.py | Уже покрыто |

Названия без пути относятся к существующим tests/unit/ либо tests/integration/.
Перечень файлов с точными ссылками приведён ниже. Матрица описывает пробелы,
а не заявляет отсутствие всех иных дефектов.

## Новые детерминированные сценарии

- AC-01. Gated preflight в test_dynamic_session.py: после observe запустить
  set_checked, дождаться входа в повторное read, затем отдельно установить
  отмену, отозвать policy или заменить identity. После release полный
  результат соответственно cancelled/not_sent, denied/not_sent или
  target_changed/not_sent; verified=false, writes0. Пару ссылок нельзя повторить.
- AC-02. Completed writer + pending в test_dynamic_session.py: после одной
  неподтверждённой записи независимая сверка с чужой identity, None или OSError
  не снимает pending_review. Требуется достоверное чтение той же цели и новый
  явный запрос. Никакого автоматического повторного write.
- AC-03. Active generation в test_window_generation.py: удержать первый read
  threading gate, второй observe получает busy. Первый не отменять; после
  release он также получает busy без cache. Следующий observe выдаёт свежий
  snapshot. close вызывается после завершения worker.
- AC-04. Process readonly shutdown в test_window_picker_read_shutdown.py:
  настоящий main/SDK/transport/supervisor, fake native и private PTY.
  Worker входит в gate; родитель посылает SIGTERM и ждёт .stopping ACK,
  опубликованный worker по настоящему stop_event, затем посылает второй
  SIGTERM и release. Нет таймерного sleep как доказательства приёма отмены.
  После release варианты return_tree и raise_SECRET. Нет позднего успешного
  MCP-результата; exit143, writes0, fake refs0, ownedfd EBADF, terminal restored,
  sticky owner cleanup и живой dummy-процесс до остановки владельцем.
- AC-05. Диагностика process отказа использует только закрытые stage/status,
  счётчики и состояния cleanup passed/failed/not_observed. Нет raw MCP,
  prompt, UUID, labels или stderr на диске. stderr и предупреждения проверяются
  в ограниченной памяти на отсутствие SECRET/traceback/unhandled future.
  Если случай не достигнут, это не означает failed cleanup и не даёт success.
- AC-06. Gate ожидания ограничены только как watchdog теста. Production
  TTL/deadline и assertions не меняются. Генератора случайных расписаний нет,
  поэтому seed неприменим. Задержка ответа на отмену и завершение удержанного
  worker различаются логически: до release cleanup не объявляется завершённым.
  SLA для зависшего системного native call не вводится.
- AC-07. make check, независимое ревью и quality итогового HEAD обязательны.
  До слияния эта ветка включает принятый fix #37, сохраняя один PR на каждый issue.

## Неоднозначность, не входящая в исправление

TTL crossing: snapshot получен в t0, запрос допущен в t9,9, свежее preflight
read завершено в t10,1 до собственного request deadline. Документы допускают
трактовку TTL как срока допуска запроса либо срока исходной capability до
отправки. Сейчас не добавляется повторная проверка исходного TTL и не меняется
requires. До реализации иной семантики нужен отдельный уточнённый контракт.
Этот вопрос не блокирует проверку существующих правил отмены и идентичности.

## Ссылки

- [Контракт исполнения](execution-core.md), [архитектура](architecture.md).
- [Shutdown](production-shutdown.md), [picker](local-window-picker.md).
- [Session unit](../tests/unit/test_execution.py).
- [Session integration](../tests/integration/test_session_lifecycle.py).
- [MCP integration](../tests/integration/test_mcp_stdio.py).
- [WindowSession unit](../tests/unit/test_window_session.py).
- [Production process](../tests/integration/test_production_shutdown.py).
- [Picker process](../tests/integration/test_window_picker_stdio.py).
- [Catalog unit](../tests/unit/test_window_catalog.py).
- [Новые Session scenarios](../tests/integration/test_dynamic_session.py).
- [Active generation](../tests/unit/test_window_generation.py).
- [Readonly shutdown](../tests/integration/test_window_picker_read_shutdown.py).
- [Нативная приёмка](native-window-picker-smoke.md).
- [Fix #37](https://github.com/Poltava49/computer_use_agent/issues/37).

Откат новых тестов — revert отдельного PR. Исправление #37 откатывается отдельно.
