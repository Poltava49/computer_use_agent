# Контракты замены текста — issue #42

## Границы

Чистые неизменяемые контракты. Эта задача не запускает ОС, AX, GUI, MCP,
модели и файловые операции. Существующие bool/window контракты не меняются.
Receipt подготовки не означает подтверждение пользователя или успех действия.

## Схемы и критерии приёмки

- AC-01: `TextProposal` содержит ровно `snapshot_id`, `element_id`,
  `desired_text`. Идентификаторы — точные строки UUIDv4 RFC 4122 в каноническом
  нижнем регистре. Повторное использование одного UUID между полями разрешено:
  разрешение цели проверяет будущий исполнитель.
- AC-02: `desired_text` — точный `str`, не более 4096 Unicode scalar values
  и 16384 байтов UTF-8. Пустая строка разрешена. Surrogate запрещён.
  Пробелы, NUL, переносы, combining characters и регистр сохраняются точно.
  Нормализации, trim и coercion нет. Подклассы встроенных типов запрещены.
- AC-03: `TextApplyRequest` содержит ровно `plan_id` с тем же UUID-контрактом.
  `PreparedTextPlan` содержит ровно `plan_id`, `ttl_ms`; TTL — точный `int`
  со значением 10000. Boolean не является TTL. Receipt не содержит approval.
- AC-04: `TextActionResult` содержит ровно `status`, `verified`, `effect`,
  `reason`. Допустима только таблица ниже. Прямой конструктор принимает
  точный `Status`, wire parser — точный `str` со значением перечисления.
- AC-05: прямые конструкторы и `from_dict` одинаково отклоняют лишние,
  отсутствующие поля, неверные типы и coercion. Ошибка — `ValueError`
  с постоянным сообщением без входных текстов, идентификаторов и ключей.
  `from_dict` принимает только точный `dict`. Конструкторы допускают поля
  по порядку либо по имени, но не повторную передачу одного поля.
- AC-06: все экземпляры frozen; `to_dict` каждый раз возвращает новый словарь
  только с публичными полями. Wire roundtrip сохраняет точные значения.
  Автоматический repr скрывает desired text и opaque UUID; сериализация proposal
  явно содержит desired text, поэтому её нельзя использовать как лог.
- AC-07: unit-тесты проверяют каждый критерий, границы, Unicode, UUID,
  полную таблицу и запрещённые сочетания. Интеграционный тест запускает
  установленный пакет из другого каталога в изолированном Python-процессе.

## Полная таблица исходов

| status | verified | effect | reason |
| --- | --- | --- | --- |
| completed | true | applied | confirmed |
| completed | true | not_sent | already_set |
| failed | false | not_sent | denied |
| failed | false | not_sent | stale |
| failed | false | not_sent | target_changed |
| failed | false | not_sent | busy |
| failed | false | not_sent | unsupported |
| failed | false | not_sent | pending_review |
| failed | false | not_sent | content_changed |
| cancelled | false | not_sent | cancelled |
| cancelled | false | unknown | cancelled |
| unverified | false | unknown | timeout |
| limit_reached | false | not_sent | budget |
| failed | false | not_applied | rejected |
| unverified | false | unknown | mismatch |

## Будущий исполнитель: обязательства, без реализации в #42

Локальное подтверждение связывает sealed plan с exact retained native target,
baseline и desired text. План одноразовый, имеет ограниченный срок жизни.
Клиент не может назначить approval. До записи исполнитель заново проверяет
полномочия, идентичность цели и baseline. Изменение baseline даёт
`content_changed` без записи, даже если current уже равен desired: нужен новый
план и новое подтверждение. `already_set` не обходит эту проверку. После
единственной попытки записи независимый
fresh read того же элемента должен точно совпасть с desired text.
Отмена, потеря цели и неизвестный исход не разрешают автоматический повтор.
Текущий текст не передаётся через MCP и не попадает в ошибки или логи.

AX read/set не предоставляет compare-and-swap. Проверка baseline не исключает
правку пользователя между чтением и записью. Post-read не доказывает сохранность
всех concurrent edits. Требования нельзя считать выполненными через усиление
предусловий или предположение об отсутствии пользователя.

## Связь AC с проверками

| AC | Проверка |
| --- | --- |
| AC-01 | `test_invalid_identifiers`, `test_closed_frozen_contracts` |
| AC-02 | `test_exact_text_roundtrip`, `test_invalid_text` |
| AC-03 | `test_exact_fixed_ttl`, `test_closed_frozen_contracts` |
| AC-04 | `test_full_outcome_table`, `test_forbid_every_other_outcome_combination` |
| AC-05 | `test_closed_frozen_contracts`, `test_direct_outcome_types` |
| AC-06 | `test_closed_frozen_contracts`, `test_private_fields_are_absent_from_repr` |
| AC-07 | `test_installed_text_contract_roundtrip`, полный `make check` |

При 4096 scalar values максимум UTF-8 составляет 16384 байта. Тест с 4096
символами из supplementary plane достигает обеих границ одновременно.
