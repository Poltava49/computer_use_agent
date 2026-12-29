# План проверок #202

Тестировщик: tester202. Спецификация SHA-256:
`d49ee3241b9ce2fa835c74e1d918172bb76b5b17254a1065f219d1a8460b34c7`.

Окружение: macOS, Swift, actual production source с локальными AX shadows.
Без рабочего стола, микрофона, моделей, сети и действий. Все AX вызовы
перехвачены; неизвестный вызов завершает тест. Synthetic handles не передаются SDK.

| AC | Вход и условия | Ожидаемый результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | Неизменный actual source #200; локальные audited AX shadows: window→splitter(.failure)→checkbox(AXPress), дерево и optional поля валидны. | Baseline компилируется и падает только runtime: observe=nil. После исправления тот же frozen test получает полное дерево, retained splitter other/actionsKnown=false без capabilities и checkbox с прежним press. | SystemUIOpaqueSplitterCausalChecks.swift: causal runtime RED/GREEN; actionsKnown читается через closed Mirror projection Any для совместимости baseline. |
| AC-02 | Матрица SystemUIState: false с каждым payload/support/enabled; известная сериализация; capture с AXVisibleChildren и отсутствующим direct visible; повторное наблюдение opaque→known. | False разрешён лишь other+empty support; capabilities пусты; known JSON байт-в-байт прежний; unknown содержит actions_known=false; visibility clone сохраняет false; equality/freshness различают новое known состояние без переноса старых прав. | SystemUIOpaqueSplitterStateChecks.swift и actual-source matrix: constructor/object, visibility reconstruction, fresh-state transition. |
| AC-03 | Native-role/status cross-product; splitter success/notImplemented; optional noValue/attributeUnsupported; required state/tree/context/URL/12-depth/512-node failures; opaque target plans/postconditions; отмена/deadline и tolerated splitter перед настоящим fatal metadata failure. | Исключение только splitter+.failure; прежние guards и optional semantics сохранены; published AXPress известного splitter работает как ранее; opaque validate/prepare/send отклонены и retained узел не absent; поздний первый fatal диагностируется верно; никаких perform/set/GUI вызовов. | SystemUIOpaqueSplitterMatrixChecks.swift; immutable #200 causal/matrix/baseline suites; closed AX call counters и fatal stubs любых effect API; существующие cancel/context/URL/limit suites. |
| AC-04 | Принятая версия spec+plan, immutable RED hash/base SHA, implementation head; mandatory native runner/CI wiring; normal и FAST build; make format/check. | Роли независимы, precode до RED/code; точный frozen RED проходит после fix; #200 тесты/ожидания не изменены; обязательные проверки без skip. Exact-head review и CI отдельно подтверждены; live NOT_PROVEN, latency UNKNOWN, signing/TCC/model/voice без изменений. | 202 test report, role CLI tester, hashes/git diff, mandatory runner, normal/FAST compile, make format/check, independent exact-head review и CI evidence (не выдавать pending за PASS). |

До независимого precode тесты регрессии и продуктовый код не меняются.
RED запускается только после precode на исходном SHA. Ошибка компиляции
из-за нового API не является RED. Хеш причинного теста фиксируется до кода.
Неизменные #200 тесты и ожидания остаются обязательными.

При несовпадении реализации и контракта возвращаю дефект разработчику.
Недоступные live/CI проверки остаются открытыми.
