# План проверки общего AX-исполнителя

Issue #159. Независимый тестировщик tester159. Основа — принятая spec
4f995608ec9bed5a38bed1f91984cbe15640eb18ecb3b79d4acb1d157af469d0.

## Проверки критериев

| AC | Вход | Результат | Проверки |
| --- | --- | --- | --- |
| AC-01 | Grant absent/expired/revoked; иной PID/process generation/window/document; потеря AX. | Observe/prepare/dispatch запрещены, send=0. Совпадение имени не заменяет identity. | GrantChecks; ContextChecks; LeaseChecks |
| AC-02 | Closed DTO, поля/типы/enum/UUID; 0/1/512/513 узлов, depth 12/13; имена 0/256/257; text 0/4096/4097 scalar, 16384/16385 bytes; NaN/Inf; старые 16/64 bounds. | Exact bounds; invalid input rejected без coercion/обрезки. Browser сохраняет прежние пределы и prompt. | DTOBoundaryChecks; LegacyProjectionChecks |
| AC-03 | Две пары имён × две позиции; stateful press; noAck/noChange/иная цель. | Один effect, fresh expanded verify, неизменный сосед; read/revalidate/claim/send/verify. | StatefulPressChecks |
| AC-04 | Stateful text replace/clear; protected/unknown/read-only/oversize; соседнее поле. | Меняется только цель в send; verify читает фактический text. Secure value не читается/не пишется. | StatefulTextChecks; ProtectedReadChecks |
| AC-05 | Scroll region с retained детьми; before вне viewport, after в AXVisibleChildren; другая region/noChange/AX error. | Один шаг одной region; фактическое membership. Mismatch/error не дают verified. | StatefulScrollChecks |
| AC-06 | Tab/shift_tab/escape, неизвестный key/modifiers; native без window-bound capability. | Invalid rejected; unsupported без event. Fake focus не закрывает native AC. | KeyContractChecks; native_key_open |
| AC-07 | Copies/repeat/cancel до claim и после send; deadline; noAck/verify failure; stop/revoke/new request после unknown. | Один исходный permit, максимум один effect. Sticky unknown не сбрасывается. | SharedPermitChecks; CombinedFaultChecks |
| AC-08 | Stateful press/text/scroll и прежние 149/150 tests. | Мутация только в send, state/order assertions и неизменный сосед. Прежние ожидания и reads сохранены. | SystemUIChecks; UIActionChecks; UIObservationChecks |
| AC-09 | Будущая отдельно разрешённая voice/live проба на разных интерфейсах. | NOT RUN до допуска. Реальное изменение UI и проверенный результат; fake/CI не замена. | ManualGeneralUILiveChecks |
| AC-10 | Diff/canaries; format/check; normal+FAST build; exact-SHA native CI. | Нет private content; фактические результаты; #148/key/live открыты отдельно. | PrivacyAndScopeAudit; BuildChecks; ExactSHAReview |

## Stateful fake и границы

Тесты вызывают настоящий UIProposal, UIActionExecutor и system adapter.
Fake хранит mutable button/text/visibleChildren и независимого соседа.
Read только возвращает state. Только send после claim изменяет цель.
Verify читает сохранённое состояние, не фабрикует желаемое постусловие.
Reads/claims/sends/writes и fixed-stage events доказывают порядок.
Имена и позиции меняются без изменения реализации.

Для facade требуется injectable source с context, retained identities,
capabilities и state. Точный seam уточняется до компиляции тестов;
ожидания неизменны. Без seam engine tests не заменяют facade/AX AC.
Fake facade, который просто возвращает ready success, недопустим.

## Время и совмещённые отказы

Часы подменены; sleep нет. Проверить capturedAt+2, lease+60, grant+300,
equality deadline и не-finite time. Модель/подтверждение не продлевают
snapshot: prepare/execute получают fresh baseline той же identity.
Изменённый baseline даёт stale и send=0. Иное совпадающее имя не подходит.
Cancel после отправки вместе с verify error даёт sticky unknown.
ACK false с late callback не создаёт вторую отправку.
Не-finite время при claim запрещает effect, после effect исключает verified.

## Ограничения и передача

Никаких live AX, desktop, моделей, Keychain и установки. Native source
проверяется static review и metadata seams, что не доказывает live работу.
Старые runners могут добавить contracts source, но не менять alarm и
ожидания. До независимого ревью плана реализация не принимается.

Полный report не создаётся до закрытия всех AC. Native AC-06, live AC-09
и #148 не закрываются fake tests. Частичный отчёт содержит exact SHA,
версию spec+plan, команды и незакрытые допущения.

Независимая матрица `tests/fixtures/system_ui_cases.json`: 12 сценариев
press/replace_text/scroll × две пары имён × две позиции. SHA-256:

```text
73d0fc4ed8b550d7aa7bc8d37cec3399e4a33f124f6d29100dd75e8cdfff3de9
```

Fixture задаёт before, action, postcondition, expected_after, unchanged
neighbor, ожидаемые counts/order. Это тестовые данные, не доказательство
исполнения. Наличие fixture не заменяет stateful Swift test.
