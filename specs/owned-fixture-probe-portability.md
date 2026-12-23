# Own-console probe portability — #57

Дополнение к [probe ABI](owned-fixture-probe-abi.md), до portable adapter fix.
Native source `199766f` и ранее записанный single actual batch не меняются.
Новые native/signing/runtime observations не нужны и не запускаются.

## Контракт

Linux CI должен импортировать и typecheck development-only Python harness,
хотя public select.kqueue/kevent доступны только на Darwin/BSD. Portable fake
тесты остаются доступны. Typeshed Linux не обязан объявлять Darwin symbols.

Concrete `_SystemRunner` поддерживается только на Darwin. Его start/observe/
arm методы проверяют sys.platform до lazy imports и любых process/queue/FD
операций. На неподдерживаемой платформе — existing generic ValueError, без
select import, Popen, shim load, signal mutation или fallback. Concrete runtime
admit остаётся false вне Darwin/dedicated entry. Это внутреннее platform
ограничение native adapter, не новое requires к пользователю или fake Runtime.

Darwin ветка использует штатные select.kqueue/kevent с конкретными typeshed
типами. Статический sys.platform guard должен отделять эту ветку для Linux
mypy. Не вводить Any, новые type ignores, reflection/getattr capability fallback,
непроверенный dynamic module cast или замену kqueue ранним poll/wait/reap.
Admission, deadlines, pinned ownership, one-shot wait и cleanup не ослабляются.
Импорт модуля остаётся pure на обеих платформах.

## AC → проверка

| AC | Проверка |
| --- | --- |
| PORT-01 | mypy --platform linux src tests и --platform darwin src tests проходят |
| PORT-02 | Pure import при simulated Linux не загружает select/ctypes/subprocess |
| PORT-03 | Concrete runner start/observe/arm на Linux дают generic error до ports |
| PORT-04 | Runtime admit на Linux false даже при dedicated-entry fake; shim0 |
| PORT-05 | Existing portable unit/installed fake tests и Ruff проходят |

Regression tests используют monkeypatch platform и forbidden fake ports; не
запускают native binary, не меняют реальные signals и не выполняют live retry.
Статическая Linux RED сохраняется до исправления. Native C/receipts не меняются.
