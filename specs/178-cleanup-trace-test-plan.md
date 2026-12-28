# План проверки ограниченной cleanup-диагностики

Issue #178. Тестировщик tester-next. Critical, defect=false.
Вход — согласованная спецификация `178-cleanup-trace.md`.
Версию вычисляет ролевой CLI после включения этого плана в состояние.
Это проверки наблюдаемости, не причинная регрессия cleanup.

| AC | Вход и границы | Ожидаемый результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | Fake delegate; SIGTERM/SIGKILL, разные synthetic PID; успешный возврат. | Вызов передан ровно один раз с неизменными аргументами; результат неизменён; записи ровно `{signal:term/kill,result:ok,errno:null}`. Вывод отсутствует. | `tests/unit/test_cleanup_signal_trace.py::test_success_forwarding` |
| AC-02 | Один и тот же экземпляр OSError с ESRCH, EPERM, EACCES, EIO и errno=None; затем ValueError. | Точное сопоставление esrch/permission/other; caught exception `is` исходный объект; ValueError проходит наружу без OSError-записи. Исключение не становится успехом. | `test_oserror_classification`, `test_unexpected_exception` |
| AC-03 | Более двух вызовов, чередование успеха/ошибки; OSError с длинными message/filename и canary, synthetic PID; исключение после заполнения trace. | Максимум две записи и только закрытые ключи/значения. Дальнейшие вызовы переданы, identity исключения сохранена. PID/message/path/canary отсутствуют в trace, его сериализации и assertion message. Нет stdout/stderr. | `test_bounded_trace`, `test_privacy_and_overflow_failure`; capsys и проверка ключей/типов |
| AC-04 | Сравнить test и production с зависимостью4b890e7; запустить исходный `test_descendant_pipe_deadline` с helper. | Дельта integration — конструирование/передача callback и сообщение неизменённого assert. Timeout1000, все assertions, исходный synthetic script и production source сохранены. Trace только в failure message. Возможный отказ не скрыт. | Независимый source diff; `tests/integration/test_codex_transport.py::test_descendant_pipe_deadline` |
| AC-05 | Unit/integration, `make format/check` на закреплённом SHA; один штатный CI после review. | Зафиксированы фактические коды/результаты. Полный отказ блокирует приёмку и не заменяется одиночным PASS. Исходный контрпример #178 остаётся открытым. | Логи и SHA отчёта, независимое итоговое ревью и CI |

## Сочетания отказов

Успешный TERM, затем KILL с permission; сначала ESRCH, затем успех;
после двух записей третий вызов с ошибкой. Передача сигналов и identity
исключения неизменны, объём trace ограничен. Unit вызывает только fake
delegate, не посылает сигналы ОС и не создаёт процессы.

Интеграция использует только собственный synthetic-процесс исходного
теста. Ручных повторов ради GREEN нет. Один targeted-прогон новой
наблюдаемости не заменяет штатные integration/coverage этапы `make check`.
При полном отказе сохранить trace и остановить приёмку. Порог покрытия,
timeout и ожидания не изменять. Нет BrowserPress, рабочего стола,
моделей, микрофона, Keychain, установки или новых прав.

## Авторство и передача

Тестировщик не меняет спецификацию и production. После независимого
предкодового одобрения готовит unit-проверки. Test-only helper и подключение
к исходной integration принадлежат разработчику. Reviewer сверяет все AC
и версию до кода; после кода — SHA, assertions и фактические результаты.
