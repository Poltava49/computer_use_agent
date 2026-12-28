# Независимый план проверок #190

Тестировщик: test190191. Режим Critical, defect=false. Вход — согласованная
спецификация `190-verified-install.md`; writer root, architect install190.
Независимый precode reviewer — live191. Код до его одобрения не начинается.

## AC-01 — привязка кандидата

На exact CI-source подготовить normal FAST_RESPONSE=0/TRIAL_ADHOC1 bundle
без identity/keychain в окружении. Сверить manifest source/config/native/
resources/Python и полный bundle digest. Установленный app читается только
для before/after inventory; изменение не допускается.

Unit/integration cases: несовпадающие source/review/CI SHA, payload/Python/
candidate digest, изменённый либо неожиданно появившийся old target,
symlink в компонентах/дереве, не regular file, bounds4096entries/256MiB.
Ожидание: rejected до sign/swap, old и соседние файлы неизменны. Реальный
build остаётся отдельной подготовительной проверкой, fake build не PASS.

Source и authority roots различаются в own-temp tests. Fake git runner
возвращает canonical common-dir/git-dir/backlink relation; source HEAD/native
берутся из source worktree, keychain только из проверенной shared authority.
Неверная связь, source-local подмена keychain, override/search/copy и GIT_*
injection не принимаются. Tests не читают реальную keychain или Git secrets.

## AC-02 — подпись и границы команд

Synthetic adapter tests подменяют только собственный command runner.
Проверяются точные argv fixed identity/keychain, timestampnone, attached
extract-certificates=PREFIX, strict verify, leaf, non-ad-hoc, bundle ID,
автоматический cert-bound DR и неизменность resource payload. Canonical
root/leaf/0/anchor hash принимаются только с exact identity; identifier-only,
другая leaf, ad hoc и испорченные payload отвергаются.

Sign failure/timeout, verify failure и canary в stdout/stderr не дают swap,
повтора, fallback или сырого вывода. Никаких trust/ACL/TCC/search/default/
autolock операций. Existing signing checks не ослабляются. Тесты не имеют
доступа к private key и не подписывают реальные certificate bundles.

## AC-03 — одно действие, backup, unknown

Fake InstallPort изолирует OS и часы. Проверяются installed для replacement
и first install; порядок validation/candidate/old/running/attempt/stage/
sign/verify/precommit/swap/postcheck и deadline180s. Fresh target совпадает
с signed digest; backup replacement совпадает с old; source candidate intact.

Fault/cancel matrix: каждый pre-dispatch этап; changed old/running на втором
чтении; existing attempt marker; ошибка discard до swap; sign timeout;
atomic failure; cancel после dispatch вместе с отказом postcheck; fresh
verify/backup/candidate mismatch после swap; неклассифицированный Exception.

До dispatch target intact, known faults имеют согласованный rejected/failed
или cancelled. После dispatch — unknown, sign/swap не повторяются, discard
и rollback не вызываются, marker сохраняется. Повтор того же attempt не
вызывает sign/swap. Отдельная own-temp macOS boundary проверяет RENAME_SWAP,
backup и exclusive first rename без пользовательских приложений. При
неизвестном результате запись не заменяется успехом или автоматическим retry.

## AC-04 — фактические проверки

Независимые `tests/unit/test_trial_install.py` и
`tests/integration/test_trial_install_boundary.py`; macOS own-temp runner
`tests/native/voice_trial/run-install-boundary-checks.sh`. Unit tests не
ожидают реального времени. Synthetic subprocess ограничены и не запускают
модель, app, AX, desktop или private key. Полные make format/check и exact
CI фиксируются exit/SHA/log hash. Непроверенный критерий остаётся открытым.

## AC-05 — согласие и отчёт

Проверить entry и закрытый результат: только status/phase/error и разрешённые
paths/digests, без raw exception/command canaries, паролей и токенов. До
отдельного согласованного запуска certificate/install/live NOT_RUN,
latency UNKNOWN. Manifest/marker не заменяет согласие на ключ и установку.
Ошибки и unknown сохраняются; TCC retention/MVP/1s не объявляются доказанными.

Этапы report отдельно: preparation, certificate, install, live, latency.
Ни unit PASS, ни own-temp atomic check не подтверждают установленный продукт.
