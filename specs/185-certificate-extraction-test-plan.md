# План проверки attached certificate prefix

Issue #185. Critical, defect=true. Независимый tester signing-ready.

| AC | Входы и границы | Ожидаемый результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | Attached prefix с пробелами и опционным basename; отдельный APP. Bare flag с последующими PREFIX и APP. | Attached option передаёт один полный prefix; только один positional APP. Bare flag не поглощает PREFIX и две positional цели дают отказ. Нет default codesign0 в cwd. | Строгий mock и прямые synthetic аргументные проверки в run-signing-checks.sh |
| AC-02 | Все прежние sign/keychain/strict/order/output/leaf/error/cleanup/interrupt случаи, normal/FAST, certificate/ad hoc. | Прежние assertions и число вызовов не меняются; exact hash, no success/no retry при отказе; temp очищен. | Вся исходная матрица run-signing-checks.sh без удаления/ослабления |
| AC-03 | Тот же frozen строгий mock на старом signing.sh, затем одно production исправление. | RED до правки: старый separated PREFIX становится лишним target. После attached option весь тот же набор GREEN. | run-signing-checks.sh, SHA mock, old RED/new GREEN логи |
| AC-04 | make format/check, signing/portable runners; exact source review и CI. | Зафиксированы фактические результаты на SHA; production delta одна строка. Нет реальных ключей/подписи/desktop, live и TCC не объявляются проверенными. | Логи полного набора/portable, independent review/CI отдельно |

## Метод

Mock различает --extract-certificates=PREFIX и bare flag. Bare flag задаёт
стандартный prefix codesign и не shift-ит следующий аргумент. Positional
операнды подсчитываются независимо; лишняя цель до любой записи даёт отказ.
После чтения опций APP проверяется отдельно. Direct synthetic checks
подтверждают attached prefix с пробелами/опционным basename и отказ при
разделённом PREFIX. Они не вызывают установленный codesign.

Старые проверки сохраняются буквально; добавляются проверки отсутствия
codesign0 и точной optional-argument семантики. Комбинации extraction failure,
missing/wrong leaf, broken tr, interrupt и no-success/temp cleanup остаются.
Тестировщик не меняет production. После допуска: сначала test-only правка,
исходный runner RED, затем передача developer; ожидания после RED заморожены.
