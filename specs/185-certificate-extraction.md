# Префикс извлечения публичного сертификата

Issue #185. Critical, defect=true. Писатель root, архитектор reviewer182.
Зависимость — проверенный PR #183, SHA88b9f38. В main86c9c7a ещё нет
native/voice_trial; отдельный PR направляется в ветку зависимости,
без слияния в main. Критерии зафиксированы в issue до кода.

## Контрпример

Сборщик передаёт `--extract-certificates PREFIX APP`. На текущем codesign
это optional argument: отдельный PREFIX становится лишней целью. Чтение
публичной подписи установленного VSCode вне sandbox воспроизвело exit1
и отсутствие leaf. Форма `--extract-certificates=PREFIX` вернула0 и создала
PREFIX0 в собственном temp. Закрытый ключ не использовался, код не менялся.
В sandbox цепочка недоступна; его неполные результаты не объявляются PASS.
Текущая подмена инструмента скрывает дефект: безусловно shift-ит PREFIX.

## Контракт

Входы и выбор режима signing.sh остаются прежними. Только команда чтения
leaf получает один quoted argv `--extract-certificates=<temp-prefix>`.
APP остаётся отдельным argv. Префикс находится в уже созданном собственном
временном каталоге. Пробелы и опционные символы не разделяют аргументы.
При чтении публичных данных private key не нужен. Любой отказ extraction,
отсутствие/несовпадение leaf, ошибка verify или прерывание завершаются
без успешного пути и без повтора. Временные данные очищаются.

Не менять sign/strict verify, точный SHA-1 selector/leaf comparison,
режимы certificate/ad hoc, keychain, порядок вызовов, stdout/stderr,
trap, trust, ACL, search/default, TCC или DR. Не запускать новую реальную
подпись, модель, рабочий стол, установку или скачивание в рамках исправления.
Production scope — одна строка native/voice_trial/signing.sh.

## Критерии

- AC-01: extraction получает один attached option с полным temp-prefix;
  APP отдельный. Пути с пробелами не разбиваются, default codesign0 не
  создаётся в cwd.
- AC-02: выбор signing identity/keychain, sign/verify/order, точный leaf hash,
  отказы, вывод, no-retry, temp cleanup и прерывание сохраняются.
- AC-03: независимый tester приводит mock к фактической optional-argument
  семантике и фиксирует регрессию. Прежний production даёт RED до исправления,
  новый GREEN. Старые failure matrix, normal/FAST certificate/ad hoc,
  границы путей и проверки cleanup не ослабляются.
- AC-04: make format/check, native signing и portable checks, независимое
  exact-head review и CI проходят. Public-only реальный контрпример не
  подменяет согласованную подпись, стабильность TCC или готовность MVP.

## Риски и откат

CLI специфичен для macOS. Строгий mock сверяется с воспроизведённой
семантикой; CI не требует установленного VSCode или private identity.
Откат — revert отдельного PR. После исправления живой proof и установка
требуют отдельного допуска. Предыдущий failed proof остаётся failed.
