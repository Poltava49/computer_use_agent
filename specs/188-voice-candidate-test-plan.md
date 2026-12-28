# План проверки подготовленного голосового кандидата

Issue188. Critical, defect=false. Tester reviewer182 независимо от writer
root и architect/developer signing-ready. Версию вычисляет reviewer CLI.
До независимого precode approval не выполнять build.

| AC | Вход и границы | Ожидаемый результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | Exact source/config, own staging normal FAST_RESPONSE=0, явный TRIAL_ADHOC=1, identity/keychain unset. Bundle/plist/executable, codex_plan.py/classify.py/python-path, шесть модулей __init__/voice_cycle/voice_trial/codex_events/codex_transport/codex_runner. | Наблюдённые build/strict verify exit0 и именно ad hoc подпись. Manifest source/config/resources/runtime/bundle hashes совпадают с файлами; ID/executable соответствуют plist. Python resolved absolute regular executable >=3.12 вне disposable worktree/staging/temp/venv, hash/path/version фиксируются. Launch argv [executable,--computer-use] планируется, app/helper/Codex не запускаются. Нет private key/download. Missing/hash mismatch/runtime error — FAIL. | candidate_manifest_and_resources: developer evidence и независимое read-only сравнение manifest/source/files |
| AC-02 | Exact release CI/source/test decisions, failed142 и будущий отдельный consent; scope подготовки. | Build может быть готов при release blocked. Ad hoc build/fixture proof не заменяют release/consent. Нет certificate signing/unlock/install/app launch/trust/ACL/TCC/search/default/autolock/export/newkey. | release_and_consent_gates: read-only scope/status review, без CI polling/Keychain |
| AC-03 | Будущий план exact installed path и source/destination hashes, same-volume sibling staging, verified backup, atomic install/rollback; mismatch/interruption/unknown. | Installed app не заменяется при подготовке. Сохранность подтверждается ограниченными before/after hashes/inventory; без evidence остаётся open. Перед будущей записью сверяются цель/backup; backup сохраняется. Mismatch стоп. Unknown требует read-only paths/hashes reconciliation без blind retry/swap/rollback. Unrelated данные/процессы не трогать. | install_plan_and_installed_integrity: review-only план и developer inventory/read-only сверка |
| AC-04 | Два разрешённых интерфейса, новые labels/order/перефразы, один binary/prompt. Native AX press/replaceText/scroll, key/screenshot unsupported. Cancel/stale/deny/ambiguity/unknown и timings. | План voice→observation→actual planner→concrete confirmation→one effect→fresh postcondition, соседняя цель неизменна. Без обращения/при deny/ambiguity нет эффекта; Stop/смена цели останавливают, unknown не повторяется. Unsupported честный. Speech-end→proposal отдельно от ожидания человека; без instrumentation latency unknown. Это план, не live PASS. | two_interface_live_acceptance_plan: сценарии и gate read-only, без mic/model/desktop/app |
| AC-05 | Manifest/report с отдельными build/fixture proof/certificate candidate/install/live/latency/release статусами; отсутствующие evidence. | Каждый статус имеет свой источник/SHA. Старый fixture proof8/8 не доказывает подпись/установку этого bundle. Install/live not_run, latency unknown, release blocked до своих gate. Пропуски не PASS; MVP не объявляется. Нет secrets/voice/UI/frames/rawprovider/tokens в manifest. | separate_readiness_status: все AC/hashes/реальные exits/open limits |

## Сочетания отказов

Build0+missing helper/hash mismatch — FAIL, не запускать/устанавливать.
Build готов+failedCI/нет consent — release blocked. Python в disposable
venv/temp/worktree отвергается. Backup не проверена/target изменился — стоп
до будущей записи. Unknown после swap запрещает retry/слепой rollback.
Будущий ACK без fresh postcondition не complete. Успех без timings не
доказывает одну секунду.

## Метод

Новый framework не нужен. Developer после approval делает одну own normal
ad hoc сборку и сохраняет exact argv/config/source SHA/manifest, реальные
build/strict/ad-hoc exits и limited read-only installed inventory.
Полное окружение, identity list и private данные не журналируются.
Tester только читает manifest/files/plans, независимо сверяет hashes;
не запускает helper/Codex/app/mic/desktop/Keychain. Это не устранение watchdog.
Требуемые format/check свидетельства на exact SHA отмечаются фактически;
не выполненное остаётся open. Live/sign/install требуют отдельного consent.
После build tester передаёт manifest report; precode/final reviewer другой —
release181_review. Tester собственный план не принимает.
