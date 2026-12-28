# Подготовка общего голосового кандидата

Issue #188. Critical, defect=false. Писатель root, архитектор signing-ready.
Подготовительная база5545bf4; CI186failed142 остаётся release blocker.

## Подготовка

В отдельной worktree normal FAST_RESPONSE=0 build с --computer-use,
codex_plan.py и шестью Python-модулями. Установленная старая копия helper
не содержит. Разрешена только own-staging ad hoc сборка без private key,
скачиваний и запуска app: явно TRIAL_ADHOC=1, удалить signing identity и
keychain из окружения. Manifest: source SHA/config/runtime/resource hashes,
bundle ID/executable hash/Python resolved path/strict/ad hoc status.
Это подготовленный bundle, не install-ready кандидат.

## Ворота

До реальной certificate signing/install нужны точный CI/source/test review
и отдельно согласованные операции: existing identity762EFEC5296318917D5BEFFA635A1367C69C7460
и SamanthaDev, strict/leaf/automatic DR, same-volume sibling staging,
проверяемая backup, atomic install и конкретные разрешённые интерфейсы.
Не менять trust/ACL/TCC/search/default/autolock, не экспортировать ключ,
не создавать новый. Не повторять failure/unknown, не использовать fallback.
На стадии подготовки прежний app и unrelated процессы/данные не трогать.
Atomic swap/rollback требуют exact review; при unknown сначала проверить
фактические hashes/paths, не повторять swap. Backup сохраняется.

General сейчас press/replaceText/scroll через AX; native key unsupported,
screenshot/coordinate fallback отсутствует. Живая приёмка: один binary/prompt,
два интерфейса с новыми labels/perhrases, fresh effect, cancel/stale/deny/
unknown. Speech-end→proposal измеряется отдельно от ожидания человека;
если stage instrumentation отсутствует, скорость остаётся unknown.

## Критерии

- AC-01: отдельная normal own build без private key/скачиваний;
  manifest связывает exact source/config/helper/Python/bundle hashes.
- AC-02: CI/source/test/consent gates отделены от подготовки; реальная
  certificate signing/установка пока не выполняются, прежние запреты сохранены.
- AC-03: reviewable backup/atomic install/rollback план защищает старый
  app и unrelated процессы/данные.
- AC-04: план двухинтерфейсной живой пробы использует общий код, fresh
  postcondition/cancel/stale; unsupported и отсутствие timings не PASS.
- AC-05: отчёт раздельно отмечает build/proof/install/live/latency;
  сборка и fixture proof не доказывают MVP.
