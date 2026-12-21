# Контракты ядра, issue #3

Границы — неизменяемые модели stdlib без I/O. ValueError сообщает только
об общем нарушении контракта, без вывода входных данных.

- AC-01. ObserveRequest принимает пустой объект. SetCheckedRequest
  принимает ровно snapshot_id, element_id, desired. Идентификаторы —
  строки canonical lowercase UUID4 с RFC variant. desired только bool.
- AC-02. ActionResult принимает ровно status, verified, effect, reason.
  Допустимы только 14 строк T01–T14 архитектуры. Только confirmed и
  already_set имеют completed и verified=True. Остальные verified=False.
- AC-03. Прямой конструктор и from_dict одинаково проверяют инварианты.
  from_dict отвергает лишние и отсутствующие поля, неверные типы и coercion.
  to_dict возвращает новый JSON-совместимый словарь строк и bool.
- AC-04. Unit-тесты покрывают входы, все исходы и неправильные комбинации.
  Integration-тест установленного пакета в subprocess проверяет JSON
  roundtrip. Штатный make check проходит без ослабления правил.

Таблица исходов — confirmed/completed/applied, already_set/completed/not_sent,
denied/failed/not_sent, stale/failed/not_sent,
target_changed/failed/not_sent, cancelled/cancelled/not_sent,
cancelled/cancelled/unknown, timeout/unverified/unknown,
budget/limit_reached/not_sent, rejected/failed/not_applied,
mismatch/unverified/unknown, busy/failed/not_sent,
unsupported/failed/not_sent, pending_review/failed/not_sent.

Существующие Status и is_success сохраняются. Модели сами не подтверждают
фактический результат исполнения. Независимую проверку добавит следующий этап.
