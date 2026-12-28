# Общее нажатие объявленных AXPress-элементов

Issue #179. Critical, defect=false. Писатель root, архитектор northstar-next.
База main86c9c7a, интеграционная зависимость4b890e7.

## Контракт

Добавить закрытый SystemUIState payload `pressable`, wire kind=pressable,
payload={}. Допустимая роль UIElement — ровно other. Не подменять native
элемент кнопкой. Новый state допускает support только press; disabled
элемент не выдаёт capability. Старый other по-прежнему запрещает press.
Существующий запрет неизвестных полей и несовместимых role/state сохраняется.

Специализированные ветки button/checkbox/text/scroll сохраняются.
Только default-ветка native mapper выбирает pressable, если свежий список
действий содержит точный AXPress. Иначе остаётся прежний other без support.
Нет списка фраз, сайтов, имён или rawAXRole для выбора pressable.
Защищённое текстовое поле не может перейти в fallback из-за AXPress.

В retained Node сохранить фактический raw AXRole. При сравнении цели
перед claim/send и проверке результата учитывать rawRole наряду с прежней
native identity, нормализованной ролью, состоянием и actions. Смена rawRole
не становится допустимой из-за одинакового состояния other/pressable.
При verify существующая retained цель или цель действия со сменившейся
rawRole даёт неопределённость, а не absent/успех. Фактически отсутствующая
identity сохраняет прежнюю семантику полного обхода; смена роли не удаляет
identity из поиска retained.

Модель предлагает прежнее действие press по capabilities снимка, без
изменения action/postcondition schema или текста prompt. Прежние
подтверждение, разрешённый контекст, сроки, отмена, atomic permit,
проверка свежего состояния и результата сохраняются. ACK не доказывает
успех. Неизвестный результат не повторяется. Для pressable доступны лишь
прежние совместимые фактически проверяемые постусловия: visible/absent.
Checked/expanded/focus_is для pressable не добавляются.
Навигация в иной документ сохраняет прежний target_changed/unknown.

Проверка SystemUIPlan определяет допустимость по payload цели действия,
а не по роли цели постусловия: если action=press и target.state=pressable,
допустимы только visible/absent. Иначе нельзя обойти ограничение, указав
checked/expanded другой кнопки. Прежние планы для специализированных
payload сохраняют прежнюю совместимость.

Wire state сохраняет прежние общие поля kind, enabled, visible, focused,
payload; у pressable payload — пустой объект. Это канонический вывод
существующего сериализатора, а не новый недоверенный вход наблюдения.
Не добавлять отдельный parser наблюдений или неиспользуемую схему.
В типизированном конструкторе support является подмножеством {press};
key, replaceText и scroll запрещены даже при enabled=false. Native
fallback при объявленном AXPress задаёт support={press}; enabled=false
сохраняет наблюдение, но capabilities остаются пустыми.

Минимальный pure seam для тестов допустим только как непосредственно
используемый native mapper fallback и raw-role comparison. Не создавать
вторую fake-реализацию принятия решений. Изменяемые production файлы:
SystemUIContracts.swift, BrowserObservation.swift, SystemUIAXSource.swift
и при необходимости SystemUIBoundary.swift для pure seam. Новые файлы
подключать ко всем фактическим compile спискам; не менять проверки CI.

Проверки synthetic: новые произвольные роли/подписи/порядок элементов
без изменения prompt проходят настоящий planner parser, executor и
controller до проверенного результата. Нет реальных моделей, рабочего
стола, микрофона, сети, Keychain или установки. Разрешены swiftc и
ad hoc сборка без запуска. Живая приёмка отдельно.

## Критерии

- AC-01: pressable имеет закрытые kind/payload, точную пару other/pressable
  и только press. Старый other, остальные пары и отрицательные проверки
  сохранены; invalid keys/role/support отвергаются.
- AC-02: actual native fallback выдаёт pressable только при объявленном
  AXPress. Disabled не выдаёт capability; специализированные роли и
  защищённый текст не обходят прежние проверки. Нет словаря rawRole/имён.
- AC-03: смена rawRole или fresh actions/identity/state до эффекта блокирует
  отправку. Отмена, expiry и один permit сохраняются. Ошибка после возможной
  отправки даёт unknown без повторной отправки.
- AC-04: две разные синтетические роли с новыми именами и перестановкой
  проходят общий observe/plan/confirm/send/verify/complete. Действие ровно
  одно, успех только после фактического изменения; stale/nochange/нетACK/
  смена контекста не дают ложного успеха. Prompt не меняется.
- AC-05: исходные suites, новый набор, make format/check и normal/FAST
  компиляции проходят на закреплённом SHA; независимое ревью подтверждает
  native wiring и сохранение контракта. Без живой пробы MVP не объявляется.

## Риски и откат

AXPress может иметь последствия; конкретное подтверждение и ограничения
окна сохраняются. Приложение может не предоставлять проверяемого результата;
это отказ или unknown, не фиктивный успех. Откат — revert отдельного PR.
