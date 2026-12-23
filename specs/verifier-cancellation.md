# Приоритет отмены при ошибке verifier

Issue #37. Спецификация фиксируется до runtime и регрессий.
Основа — architecture.md: принятая до фиксации результата отмена имеет
приоритет; execution-core.md сохраняет unknown после отправки.

## Контракт

Входы прежние: SetCheckedRequest и asyncio.Event отмены. Session сериализует
запрос, погашает ссылку и отправляет не более одной записи. Изменяется только
выбор исхода ожидаемых TimeoutError/OSError после отправки новой записи.
Если событие отмены установлено к обработке исключения, результат содержит
ровно status=cancelled, verified=false, effect=unknown, reason=cancelled.
Pending не очищается; исход записи не считается известным.

Без принятой отмены сохраняются timeout либо mismatch. Исключения до новой
отправки, неожиданные исключения, TTL, deadline и схема запроса не меняются.
При отмене задачи asyncio сохраняется прежняя обработка CancelledError.
Состояние unknown не разрешает повторную запись. observe может снять блокировку
только после завершения writer и независимой достоверной сверки той же цели.
Последующий запрос должен быть новым явным действием.

## Приёмка

- AC-01. До изменения runtime gated verifier регрессии воспроизводят RED:
  writer отправлен один раз, verifier вошёл, cancel установлен до release,
  после release возникает TimeoutError либо OSError. Часы и production
  deadline не сокращаются; управление порядком задают Events.
- AC-02. Оба исхода имеют точные четыре поля cancelled/false/unknown/cancelled.
  Writer count1, позднее чтение не изменяет терминальный результат.
- AC-03. Независимая сверка чужой identity сохраняет pending_review и count1.
  Достоверная сверка снимает блокировку; новый явный запрос даёт already_set
  без новой отправки. Нет автоматического retry.
- AC-04. Те же gated ошибки без отмены сохраняют timeout/mismatch и unknown.
  Прежние тесты отмены до отправки и отмены asyncio задачи проходят.
- AC-05. make check, независимое ревью и quality итогового HEAD обязательны.
  Нет GUI/моделей, новых зависимостей или ослабления контрактов.

Проверки AC-01…04 — tests/integration/test_verifier_cancel_priority.py,
прежние test_execution.py и test_session_lifecycle.py. Откат — revert PR.
