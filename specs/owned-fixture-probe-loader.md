# Own-console probe initialization order — #57

Дополнение к [ABI](owned-fixture-probe-abi.md) `07c4d9f` после source checkpoint
`82762c2`. Статус: SPEC ONLY, root+independent review до loader implementation.
Не разрешает signing, real native runtime или повторный full fake execution.

## Причина и неизменный контракт

Root fake execution выявил failure до fake allocation: CoreFoundation startup
добавляет environment entry до main. Own synthetic diagnostic с теми же linked
frameworks подтвердил argv/root/mode=true, env count5, exact4 matches4 и один
framework-associated key; значения не записаны. Без framework link diagnostic
подтвердил exact4/count4. Это ограниченные observations установленной ОС.

**Supplied environment и native admission остаются exact4**, как ABI. Нет extra
key allowlist, удаления unknown entries или assumption об их происхождении.
Не вводится требование к пользователю менять environment. Исправляется порядок
инициализации собственного test executable.

## Строгий порядок и loader

R и fault executable не имеют startup dependency на Security/CoreFoundation.
SDK headers допустимы только для declarations/types/constants без dynamic symbol
references. До любого explicit framework load R выполняет pure guards:
argc/closed argv/mode/role, UTF8 root bound и exact4 environment. Invalid input
даёт failed/input до dlopen, Mach, Security или spawn. Root filesystem checks
и остальная orchestration выполняются после successful pure admission.

Потом production-only factory загружает public system libraries ровно по paths:

```text
/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation
/System/Library/Frameworks/Security.framework/Security
```

Используются public dlopen(RTLD_NOW | RTLD_LOCAL), dlsym и dlclose. Нет search
по leaf name, пользовательского path, RTLD_DEFAULT/NEXT, private dyld API или
network fallback. Supplied exact4 исключает DYLD/HOME overrides. Поддержка
installed system profile проверяется resolution, а не угадывается.

Каждая требуемая CF/Sec функция разрешается в typed CuaAPI field по exact public
SDK signature. Нужные data symbols тоже разрешаются через explicit handle:

| Symbol | Typed использование |
| --- | --- |
| kSecCodeInfoUnique | address of exported CFStringRef, затем borrowed value |
| kSecGuestAttributeAudit | address of exported CFStringRef, затем borrowed value |
| kCFTypeDictionaryKeyCallBacks | address of public callback struct |
| kCFTypeDictionaryValueCallBacks | address of public callback struct |

CFRelease — typed resolved function, не direct linked reference. Ни одна CF/Sec
функция/global/callback не должна оставить undefined startup import в R/faults.
Таблица не публикуется наружу и не получает runtime user callbacks. Production
factory отсутствует в CUA_PROBE_TESTING; fake table содержит свои constants,
callbacks и functions, без реального loader fallback.

После admission framework initializers могут менять **собственное** process
environment. R не перечитывает его как input, не использует производные значения
и не переносит его в child. Child получает заново constructed exact4 environment.
Собственные fixture A/B не загружают frameworks и сохраняют exact4 admission.
Не утверждается, что initializers вообще не имеют OS side effects или что
loader-derived environment является authenticated evidence.

## Ownership и отказ

Каждый successful dlopen немедленно создаёт owned handle record до дальнейшего
resolution. Даже если два calls вернули одинаковый address, это два acquired
references. NULL handle, отсутствующий symbol, NULL required exported value или
partial resolution → closed failed/api до Mach/Security/spawn. Нет обращения к
NULL function pointer или частично принятой таблице. Raw dlerror не выводится.

Borrowed exported constants/callbacks и function pointers живут не дольше owned
handles. Handles удерживаются до завершения orchestration и всех CF releases.
Если освобождение всех acquired CF refs подтверждено, API table retired;
handle records закрываются в обратном порядке, каждый ровно одной dlclose
попыткой. Если outcome хотя бы одного CF release неизвестен, handles сохраняются
owned до завершения isolated R, без dlclose: возможно живые CF refs ещё требуют
их code/data. Таблица retired, больше CF API не вызываются; результат
failed/cleanup_unknown/resources_closed=false. Неизвестный CF release не retry.
Сохранённые handles не выдаются за закрытые и не теряются из owned record.
Нельзя использовать таблицу после close или
повторять uncertain close. Successful dlclose означает release ссылки, не
обещает физическую выгрузку system shared-cache image или bounded OS close.

Если dlclose failure, result failed/cleanup_unknown, resources_closed=false;
наблюдённые case booleans/counters сохраняются. Cleanup uncertainty имеет
приоритет над исходной loader/case ошибкой. При partial loader failure ещё нет
child/resources кроме acquired handles. Уверенный close всех acquired handles
позволяет cleanup_unknown=false. Никакого fabricated runtime success.

## Проверки до принятия кода

| AC | Проверка |
| --- | --- |
| L-01 | Malformed argv/syntactic root/UTF8/env rejected до loader; FS checks позже |
| L-02 | C0/link R/faults без framework flags; nm без CF/Sec undefined symbols |
| L-03 | otool -L R/faults не содержит Security/CoreFoundation dependency |
| L-04 | Every required symbol typed; fake constants/callbacks без real fallback |
| L-05 | Fake partial open/resolution failure closes acquired handles1, spawn0 |
| L-06 | Fake alias handles each +1 balanced; close failure1/no retry, unknown |
| L-07 | Confirmed CF release до dlclose; uncertain CF retains handles, table retired |
| L-08 | Ранее failed fullfake не повторяется до exact code review/root command |

C0/nm/otool проверяют artifact linkage, не выполняют native probe. Fake loader
seam использует те же acquisition/retirement branches с typed fake dlopen/
dlsym/dlclose; не открывает реальные frameworks. P10/H10 actual execution и
native observations остаются отдельными root gates. Основные B gates открыты.

## Источники

- [Apple dlopen][open]: initializer execution до return, handle references.
- [Apple dlsym][symbol]: code/data symbols через explicit image handle.
- [Apple dlclose][close]: release reference, return/error и shared-cache limits.
- [Apple CF source][cf]: initialization с возможным ранним setenv; это source
  evidence, не exact installed build proof.

[open]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man3/dlopen.3.html
[symbol]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man3/dlsym.3.html
[close]: https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man3/dlclose.3.html
[cf]: https://github.com/apple-oss-distributions/CF/blob/main/CFRuntime.c
