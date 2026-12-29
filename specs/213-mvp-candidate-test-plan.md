# План проверки общего кандидата

Issue #213. Tester mvp_fast_track, writer/integrator root,
architect review194_201, reviewer voice194. Standard, defect=false.
Spec SHA256:
`917b3aee6c93d74aaf2be72a4381ff7d5086e01bde20646c0b08d17ab0c228e5`.
База207 `21c92946c68ea4e47b561c6f223408bfa39dd205`.
Интеграция только после принятого независимого precode.

## AC-01

Вход: Accepted209/210/211/215 source ranges from20721c9294, all docs/frozen-
tests/code commits, independent source reports; resulting cherry-picks and
manifest.

Ожидание: Exact original+applied commit SHA and stablepatch-id percommit;
complete ranges/no omitted early tests, frozen bytes unchanged, no extra
implementations or conflicts; sourceCIpending retained as pending.

Проверка: 213 integration manifest/git range+patch-id+filehash review; input
role/evidence checks

## AC-02

Вход: Combined immutable head normal/FAST build, mandatory native209/211 and
permission/cancel/stale/unknown suites,
Python300acceptance/232diagnostic/215causal plus full format/check; workflow
runner counts.

Ожидание: Actual bounded exit evidence on combinedsource, unchanged120/10/5
wake and no retries; each mandatoryCIrunner once; reviewer/exactheadCI
independent/pending neverPASS.

Проверка: native runner/build logs with sourcepins; make format; make check;
CIcommands/countaudit; exactreviewCI

## AC-03

Вход: Source/binary manifests, fixed owned output/cache directories, all logs
and deployment/live statuses.

Ожидание: Normal/FAST hashes match actual files and sourcepins; no
symlinkcache/install/TCC/Keychain/cert/GUI/mic/model/action/Docker/VM;
liveNOT_RUN, EOSUNKNOWN,1sNOT_PROVEN.

Проверка: hash/output/cache/sourceaudit; artifacts status audit; testerreport
with limitations

## Полнота manifest и неизменность

Для каждой209/210/211/215 определить точную исходную ветку, base и принятый
HEAD, все commits по порядку, включая отдельные specification/plan/tests.
Для каждого применённого изменения сверить git patch-id --stable исходного
и cherry-pickedcommit; для пустых commit отдельно указать отсутствиеpatch.
Сверить полный tree delta принятого source диапазона с интеграцией, чтобы
совпадение нескольких patch-id не скрывало пропуск тестов или инойкоммит.
Хешировать каждый frozen test по ранее принятому tester artifact. В частности
R210-01 actualbrokenpipe отдельный frozen test;215 обязан иметь accepted
causal RED→same-testGREEN, не import/missingAPI. Входные независимые source
review/local evidence не заменяют проверки общей сборки. Любой конфликт,
неполный диапазон, hash/patch mismatch останавливает интеграцию.

Manifest содержит original/appliedSHAs, patch-id, base, frozenpins, combined
sourceSHA и sourcepins сборок, relativepaths+hash normal/FAST binaries,
источник каждого результата/CIstatus. Его actualvalues сверить с Git/files,
а не доверять записанному PASS. Нет self-referential tracked hash: артефакт
manifest хранить отдельно от хешируемого immutable sourcecommit.

## Проверки общего head

На одном immutable head выполнить согласованный boundednative набор и
normal/FASTbuild в новом owned build directory. Cache принадлежит213 и не
symlink на чужой PCH. Нельзя смешивать прежние бинарники с новым source.
Compile/runtime wake120/10/reap5 неизменны. Swiftработа последовательно,
полныйmakecheck только один по команде. Локальный timeout сохранять какfail,
без rerun длязелёного; новыйconfirmeddefect требует отдельногоконтракта.
Проверитьactual209closedmarkers/timeoutfake tests,211actualprobe/formatter,
210allscenario/CLIbrokenpipe,215actualsupervise/readonlyshutdown regressions,
прежние permission/cancel/targetstale/unknown/cleanup границы.

Перечислить обязательные CIкоманды на базе207 и итоговомhead: каждая ровноодин
раз, включая новые211/215 проверки. Не удалять сложные тесты/пороги или
заменять actualграницу mockрадиCI. Итоговыйsource HEAD совпадает сreviewSHA
иCIheadSHA. При измененииsource/codeinputs повторить затронутые проверки и
review; metadata-only SHAchange отделить с доказательством unchangedinputs.
Исходные timeout209 и качествоshutdownfailure сохраняются в ссылках/evidence,
их cause не объявлять установленной без точного causalдоказательства.

## Статусы и передача

Сверить normal/FASTbinaryhash и frozenchecksдо/после проверок, временные
outputpaths и отсутствие побочных install/deploy/permissionдействий. No GUI,
микрофон, модели, OSactions, Docker/VM. Stand/probe PASS не есть голосовой
приёмочныйresult. Livevoice/action/postconditionNOT_RUN; physicalEOSUNKNOWN,
1sNOT_PROVEN; telemetryoverheadUNKNOWN. Pending/непроверенные AC явно открыты.
Reportstate не объявлять полнымуспехом до обязательныхexactreview/CI.
Слияние вmain и установка кандидата задачей не разрешены.
