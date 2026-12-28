# Частичный отчёт #157: изолированная наблюдаемость

Статус: **runtime не разрешён и не запускался; принятие задачи открыто**.
Этот отчёт не принимает #148, #149, #150, BrowserPress или MVP. Он не
устанавливает причину зависания по одной positive-control пробе.

Контракт и план проверок зафиксированы до реализации коммитом `962d95d`.
Developer gate принят для версии
`e6f281f8b2cfd30fe89e46665b1a468b9a6af3e9dfc51f5dafdd7feab9ab3298`.
Независимый причинный RED Darwin placement получен до кода на frozen937.

## Реализация и границы

Артефакт находится только в `/private/tmp/cua157-visibility.py`, права0700.
Prepare создаёт отдельные pinned staging, shim, helper, fixture и manifest;
не запускает fixture, sleep или sample. Единственный реальный shim smoke
создавал собственные пустые каталоги и удалял только их. Все каталоги0700,
входы0500, JSON и тестовые свидетельства0600. Продукт не менялся.

Frozen #153 проверяется по SHA до загрузки отдельного namespace без
`__main__`. Legacy API экспортирован только для неизменных регрессий.
Новый CLI отвергает старый manifest. Новая positive-control композиция
использует те же `confirmed_scope`, `capture`, `finish_owned`, которые
проверяются старыми42 тестами. Wrapper перед attach только усиливает
runtime inode/SHA/mode, отмену и deadline; решение frozen guard сохранено.
Scoped normalization закрывает stage/type ошибок и восстанавливает прежний
namespace после capture/cleanup; неизвестный тип становится `Exception`.

Независимые fake RED выявили передачу manifest вместо nested limits,
отсутствие fsync родителя marker и раскрытие имени custom exception class.
Исправлены только эти дефекты; CLI SIGINT/SIGTERM подключены к cancel flag
с восстановлением handlers и существующим bounded owned cleanup.
Независимый итоговый отчёт подтвердил GREEN: исходные42 регрессии,
matrix6/6, composition matrix18/18 и privacy canary на том же SHA.
Composition matrix использует настоящие frozen capture/guard/cleanup;
подменены только Popen runner/sampler, identity/children, clock и killpg.
Реальных процессов эта matrix не создавала.

## Проверки и открытые критерии

| Критерий | Результат |
| --- | --- |
| AC-01 | Frozen #153 и исходные39+3 сохранили SHA; продукт не менялся. Старые work/marker #154 не использованы. |
| AC-02 | Независимый фактический Darwin placement RED сохранён до реализации. |
| AC-03 | GREEN: shim quoting с пробелами/кавычкой, direct child0700, unsupported argv без каталогов, pin/unknown input без spawn. Независимая matrix подтвердила отказ unknown file, symlink, SHA, inode и mode до marker/spawn. Реальные гонки Darwin не проверялись. |
| AC-04 | 39+3 исходных регрессии GREEN без изменения файлов/ожиданий. Дополнительно новая композиция прошла полный fake success с настоящим frozen capture/guard/cleanup и fake OS/clock. Независимая composition matrix18 GREEN: initial None, root change, missing child, parent mismatch, outside work, not Mach-O и fresh guard rejection. |
| AC-05 | GREEN13 keys/saturation и независимый privacy canary. Сериализация проверена независимым тестировщиком; observer rejection случаи включены в composition matrix. |
| AC-06 | Fake actual-run success: 1 runner/1 sampler, проверенные runtime pins, stack SHA, chain checks и reap; внешние процессы заменены fakes. Реальный runtime открыт и запрещён без отдельного допуска. |
| AC-07 | Frozen ownership/write42 GREEN; CLI cancellation/restoration и durable marker GREEN. Независимая composition matrix GREEN: cancel до marker/на poll/во время sample, deadline, sample timeout/spawn failure, empty stack, unknown cleanup, ENOSPC, ESRCH с bounded wait и marker no-repeat. Реальный cleanup остаётся OPEN. |
| AC-08 | Частичный отчёт явно сохраняет открытые критерии; нет принятия MVP либо нового capture. |

`make check` не запускался: продукт и его код не менялись, native действия
на этом этапе запрещены. Проверки: pycompile, короткий shim smoke,
неизменные42 fake регрессии, независимые matrix6 и composition matrix18,
privacy canary и fake полный success. Ни fixture, ни sleep, ни sample реально не запускались.

## Точные свидетельства

Все перечисленные файлы расположены в `/private/tmp`; код и тестовые
материалы не включены в Git. SHA-256:

| Файл | SHA-256 |
| --- | --- |
| cua157-independent-test-report.json | 7020d609ab2aafcb4965cd2caabdfb3155cba4055acdf811c9c0179e2ceb162b |
| cua157-independent-composition-matrix.py | 7560194fa9fc7c0e94b3983f0b2e48bf5b8497634db80ad789184c33ec4cdf9f |
| cua157-independent-composition-matrix.json | 98d24d2593ffe536019721802440489a738fc68f70cd6df3b3415435229e309e |
| cua157-independent-39-green0da.log | 3a0c1507007cd53b4075aa413c89fa2b0ab8098c0dbf7a840de142e0025dd337 |
| cua157-independent-3-green0da.log | 9964bf537d6e5392398a8570abd3a9d4963f72a10870e76d34e265b1ac800aa7 |
| cua157-visibility.py | 0da24b6e76a548193aa10de93792a6942849eacf5db3dac154d6a9bd15a79f52 |
| cua157-independent-placement-red.json | 0208cabff13008b42d07ca70483ae20d22aceca7ff119fb3533efe466d0cbb86 |
| cua157-independent-new-tests.py | 556eddee19a651ad530ab70009a84f77936833bc27e45cb2460e163b276dc4df |
| cua157-independent-new-tests.json | 9e66f8a21bda054af9076c8b69bed4086c12df524b14c5c7c0894e4fabcd3332 |
| cua157-independent-new-tests-green0da.json | a36b55e5ff7461602393d13ef9c8b7104ff50390971d658fd029b49c587cbcc1 |
| cua157-independent-privacy.py | 3574dd5b91f862370c17454e5f0faf7820ca6ab86e0c66be99bbe48d734ee436 |
| cua157-independent-privacy-red528.json | a4c2a4e1edf3cf14dd70238d5d0b73774b9752206058217b33cc7c2335d67bb8 |
| cua157-independent-privacy-green0da.json | 8b237710be46cb1bb77d2f48a355183e6b97922a7bfbb9b8d4884d2800850851 |
| cua157-smoke.py | 15999a4e4df1eaca399a94a76d7660066bd770a976010d06d21745e27ce1daf9 |
| cua157-smoke.json | 6843ba565732af6a56a6e0ef434aa4d6b74d2a5116c95cf4772925ec061a4931 |
| cua157-fake-success.py | 68b3427423653dc523f5e3f37eddd9741e2722548c9e70337d49eb9f1429c50d |
| cua157-fake-success.json | 73b165cdfb669ca52e66795aa558693a023c3ef1ec385c7ea81fc4a30f42abf8 |
| cua157-regression.jsonl | cb734641526b1f1b23e1b47623c3ffaf5b88506b20eacccd237ff876fc74eca4 |
| cua157-write-regression.jsonl | 9964bf537d6e5392398a8570abd3a9d4963f72a10870e76d34e265b1ac800aa7 |

Frozen baseline SHA:
`937e87f9756293606e4a3852a3d4f5d1ba516574fb78d813f2b0bf9271b8a350`.
Исходные39 tests:
`2f292f8feede9883f0445eae887e8b95f95c61e60ab679284f73d4f5881c4fb1`.
Исходные3 write tests:
`ab571b02189170c059e8f7dea91178a5029281aa74b946aded0917aa67fb1865`.

## Подготовленные входы для отдельного ревью

Work: `/private/tmp/cua157-visibility-lxymof5t`.
Manifest SHA: `ed685964f793010a2fb0a62b4dd76f4aec44622ef485feecd600b233a055cffd`.
Marker отсутствует. Подготовка сама по себе не разрешает runtime.
Предыдущие manifests после смены script SHA недействительны.

Интерпретатор: `/Users/trofimchukden/.local/share/uv/python/cpython-3.12.13-macos-aarch64-none/bin/python3.12`.
SHA: `a395f264e5612a2819662ed3e37fd30d39ed61179b98e5f86c3c783a008d8623`.
Источник: `/bin/sleep`, SHA `c30e72b2e2d6a4eb32b6f38f07815346bc734d031d3c712d9123f28d8b237051`.
Staging совпадает с источником; staging никогда не исполняется.

| Вход относительно work | SHA-256 | Размер | Права | inode |
| --- | --- | --- | --- | --- |
| command-1/tools/mktemp | c568f0dfce828734d21693514dbc160a2da6f0c6eddb164a6345bf60cc56604d | 141 | 0500 | 110543127 |
| fixture.sh | 8b2a0c6fee2d2477ddbb5c3eb9c33d979a8305896776af54ab53be4e1833ba79 | 256 | 0500 | 110543129 |
| inputs/sleep | c30e72b2e2d6a4eb32b6f38f07815346bc734d031d3c712d9123f28d8b237051 | 100976 | 0500 | 110543126 |
| register.py | ab2a019110afbf3faf9561ab7557320fef2ffc8e4db82d61a18d8a5585ffb608 | 1304 | 0500 | 110543128 |

Fake этап подтверждён независимым отчётом; это не подтверждает реальную
Darwin visibility, cleanup или непустой реальный stack AC-06.
Перед runtime нужны полное source review и
отдельное независимое принятие точных script/manifest/shim/helper/fixture/
interpreter/tests SHA. Затем отдельный явный допуск может разрешить ровно
одну реальную пробу. Повтор при любом результате запрещён. Следующий
BrowserPress capture требует другого контракта и отдельного допуска.
