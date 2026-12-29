# Явно недоступные действия структурного разделителя

Issue #202. Critical, defect=true. Writer/developer root,
architect mvp_blockers, tester tester202, reviewer voice194.
Base #200 `2a37367`. До кода отдельные plan/precode и причинный runtime RED.

## Контрпример и отдельное согласование

На разрешённой локальной Safari fixture неизменный source #198 проходит
выбор окна и локальный допуск, но observe=nil: CopyActionNames для AXSplitter
даёт .failure(-25200). Один read-only повтор дал тот же код. Структура и
checkbox читаются. Это отдельный helper, не доказательство той же причины
прошлой попытки Саманты. Модель/эффекты не запускались, raw UI не записывался.

Контракт #159 «при неполноте AX-ответа…unsupported» уточняется новым явным
opaque-вариантом только для списка действий структурного AXSplitter.
Ошибку не выдавать за известный пустой список и не скрывать из наблюдения.
Действующие известные состояния и инварианты эффектов остаются прежними.
Это отдельное согласование #202, не ослабление проверок в диагностике #200.

## Контракт состояния и адаптера

SystemUIState получает let actionsKnown:Bool и последний init-параметр
с default true. При false допустимы только payload.other и пустой support;
иначе init возвращает nil. capabilities при false всегда пусты независимо
от enabled. object добавляет actions_known=false только при false; известные
состояния сериализуются точно как раньше. Новых действий/прав/модельных
решений/схемы ответа модели нет.

Только если nativeRole==kAXSplitterRole и CopyActionNames status==.failure,
после прежних required guards сохранить retained узел как role.other,
payload.other, support=[], actionsKnown=false. Его Node.actions пуст, но
неизвестность явно представлена actionsKnown, это не доказанный пустой список.
Все прежние optional noValue/attributeUnsupported остаются optional;
не усиливать requires до «все поля обязаны существовать».

При success/notImplemented прежний generic fallback сохраняется, в том числе
AXPress если он действительно опубликован. Для остальных native roles и
других AX status прежний fatal отказ обязателен. Button/checkbox/text/scroll/
AXWindow не получают новый fallback. Не добавлять API retry в production.

Полное structural tree и все его узлы, лимиты12/512, freshness, URL identity,
контекст, required state, сроки, отмена и unknown-stop сохраняются. Нельзя
выбросить splitter/subtree из снимка. Модель не может придать opaque-узлу
capability. Никакой permit/prepare/send для действия на таком узле.

Все реконструкции/копии состояния сохраняют actionsKnown. В частности,
capture при выводе visibility через AXVisibleChildren обязан передавать
state.actionsKnown, а не превращать false в default true. Unknown→known
изменяет state/equality; свежая проверка не наследует старые capabilities.
Absence требует полного успешного дерева и не считает retained opaque-узел
отсутствующим. Известные видимость/focus могут читаться без прав на действие.

## Проверки

Causal runtime RED на настоящем source #200 с audited AX shadows: window,
splitter .failure и checkbox с доказанным AXPress; baseline compilePASS,
observe=nil вместо ожидаемого полного снимка. Тот же test GREEN после fix.
Будущее actionsKnown читать через closed projection, чтобы baseline не падал
на отсутствующем API. Новые constructor tests отдельно, не подменяют RED.
Frozen #200 causal/matrix/expectations не менять: AXWindow failure остаётся
fatal и его прежний diagnostic проверяется в точности.

## AC

- AC-01: causal RED/GREEN неизменным тестом; snapshot сохраняет весь tree,
  opaque splitter actionsKnown=false/zero capabilities и рабочий checkbox.
- AC-02: false допустим только для payload.other+supportempty; known object
  прежний, unknown object явно маркирован; clone visibility сохраняет false;
  unknown→known state/freshness не наследует старые права.
- AC-03: все прочие role/status/state/tree/context/URL/limit отказы прежние;
  known Splitter success с AXPress прежний; opaque target не проходит
  validate/prepare/send, retained opaque не считается absent. Нет действий
  в unit/CI и нет неподтверждённых эффектов или повторов.
- AC-04: отдельные независимые spec/plan/precode, causal RED, mandatory native
  runner+CI, все неизменные #200 checks, normal/FAST compile, makeformat/check,
  exact-head review и CI. Live NOT_PROVEN до разрешённой пробы одной сборки,
  latency UNKNOWN. Подпись/Keychain/TCC/модель/голосовые правила не меняются.

Результат приёмки — расширение типизированного наблюдения с нулевыми правами
opaque-узла. Готовность голосового MVP требует отдельного живого результата.
Откат — revert #202 без изменения #200.
