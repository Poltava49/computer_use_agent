# План проверки общего AXPress

Issue #179. Тестировщик tester-next. Critical, defect=false.
Вход — согласованная спецификация `179-generic-press.md`.
Версию вычисляет ролевой CLI после включения этого плана в состояние.
Новый набор — `tests/native/voice_trial/GenericPressChecks.swift`, отдельный
runner `run-generic-press-checks.sh`. Существующие ожидания не изменяются.

| AC | Вход и границы | Ожидаемый результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | pressable с role other; enabled true/false, пустой support и press; support key/scroll/replaceText; иные role. Прежний other с press. | Только other/pressable; support подмножество press даже disabled. Канонический wire содержит прежние общие поля, kind=pressable, payload={}; прежний other+press недопустим. | `GenericPressChecks.contracts`; прежние SystemUIChecks |
| AC-02 | Production fallbackState: неизвестные rawRole/имена; actions пусто, AXPress, похожая строка, AXPress плюс иное; enabled true/false. Source review специализированных веток и protected text. | Только точный AXPress даёт новый payload/support; disabled не даёт capability. Нет словаря ролей/имён; text/scroll/button/checkbox не уходят в fallback. Native вызывает проверенный seam. | `GenericPressChecks.mapping`; native wiring review |
| AC-03 | Retained identity: rawRole сменён до prepare/send или после возможной отправки; исчез AXPress, изменились state/identity; отмена, expiry, повтор permit. | До эффекта sends=0; rawRole смена после эффекта => unknown, sends=1. Lookup не подменяет смену роли отсутствием. Фактически отсутствующая identity после полного обхода сохраняет absent. Отмена/expiry не обходят permit, повтор не даёт второй эффект. | `GenericPressChecks.rolesAndFaults`; прежние UIAction/SystemUIBoundary/composition suites; native guard review |
| AC-04 | Два новых произвольных rawRole, два новых названия, обе позиции среди соседей. Stateful source с production fallback/publisher; настоящий parser, executor, controller. План press с visible/absent на retained цели, мутация только в send. | observe→plan→confirm→send→verify→следующий plan→complete приводит к succeeded/complete, sends=1, сосед неизменён. Нет словаря фраз и правки prompt. Complete без изменённого UI не даёт успеха. | `GenericPressChecks.composition` |
| AC-05 | Новый набор и прежние system-ui, boundary, boundary-extended, ui-action, observation-generation, computer-loop, composition, grant-drain, computer-planning, computer-cleanup; make format/check, normal/FAST build. | Фактические результаты закреплены SHA; old expectations сохранены. Review подтверждает native mapping/guards и неизменный prompt/action schema. Живая проба и ≤1s не объявляются проверенными. | Логи runner/build/full checks и независимое ревью |

## Production seams

В SystemUIBoundary добавить непосредственно используемые native кодом
`fallbackState(actions:Set<String>,enabled:Bool,visible:Bool?,focused:Bool?)`
и `sameRole(_ original:String,_ fresh:String)->Bool`. Первый возвращает
SystemUIState?; точный AXPress даёт pressable/[press], иначе other/[];
второй сравнивает rawRole. Тест вызывает именно эти production функции.
Native default вызывает fallbackState, native same и verify guard используют
sameRole; retained остаётся CFEqual identity. Wiring проверяется отдельно
по исходникам, fake сама не доказывает native доставку.

## Отрицательные планы и wire

Для pressable action target отвергать checked/expanded, в том числе когда
постусловие указывает на другую специализированную цель. Focus_is для press
не добавлять. Прежние специализированные планы проходят как ранее.
Existing parser отвергает лишние ключи action/decision и недействительные
refs; prompt/action/postcondition schemas сравниваются с базой4b890e7.
Канонический state проверяется через существующий сериализатор; отдельный
parser недоверенного observation не создавать.

## Сочетания отказов

- Смена rawRole одновременно со state, сохранённой identity и AXPress:
  до send нет эффекта; после send нет ложного absent/complete.
- Отмена перед atomic claim и потеря актуальности: sends=0.
- Отмена во время verify вместе с noAck/noChange: нет succeeded и повтора.
- После одного send noChange, noAck, stale generation либо context change:
  отдельный неизвестный/отказной результат по действующему контракту.
- Повтор confirmed action и поздний callback старого plan: второй send
  запрещён, состояние нового задания не меняется.
- Для visible значение до эффекта false, после true; заранее true
  отвергается, неизвестная видимость не превращается в false.

## Метод и границы

Source моделирует только собственные AX-данные/identity и мутацию UI.
Нормализацию fallback, rawRole predicate и поколения берёт из production
seams; parser/executor/controller настоящие. Если wiring нельзя доказать
pure-тестом, это обязательная source review, не фиктивный runtime PASS.

До предкодового одобрения тесты не пишутся. Для defect=false не заявляется
причинный RED. После кода tester фиксирует каждый AC и итоговый SHA.
Существующие suites, fixtures и assertions не переписываются под новое
поведение. BrowserPress локально не запускать. Нет рабочего стола,
моделей, микрофона, сети, Keychain или установки. Build не запускает app.
При полном отказе сохранить лог и остановить приёмку, не повторять до GREEN.
