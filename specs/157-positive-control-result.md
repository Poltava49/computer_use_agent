# Контрольная проба #157: отказ

Единственный runtime-допуск использован. Повтор не выполнялся.
Script SHA: 0da24b6e76a548193aa10de93792a6942849eacf5db3dac154d6a9bd15a79f52.
Manifest SHA: ed685964f793010a2fb0a62b4dd76f4aec44622ef485feecd600b233a055cffd.
Точное ревью: /private/tmp/cua157-runtime-review.json.
Свидетельства: /private/tmp/cua157-visibility-lxymof5t.

Проверены пины скрипта, исходного guard, Python, пяти тестов, manifest,
inode/права входов и отсутствие marker. Выполнен один принятый argv.

Результат summary: status=fail, reason=no_fixture_record. Shell сообщил
Killed:9 для собственной копии sleep. Runner завершился с137, reaped=true,
cleanup.errors пуст. Sample не запускался, стека нет. Причина SIGKILL
не установлена. Нулевой код диагностического CLI не означает успех:
оценка выполнена по status и полным свидетельствам.

runtime.json ссылается на путь внутри своего work и ожидаемый SHA.
actual_tmp_inside_work=false означает отсутствие подтверждения observer,
а не доказанный выход за границы work. Eligible records0, outside_work4.

AC-06 не принят. Cleanup runner подтверждён; cleanup sampler не проверен,
поскольку sampler не запускался. Прежние fake GREEN не заменяют реальную
приёмку. #148, #149, #150 и MVP этой пробой не закрыты.

Независимый контрпример: /private/tmp/cua157-positive-control-counterexample.json.
Следующая диагностика требует отдельного плана. Не удалять marker,
не повторять пробу и не расширять наблюдение. BrowserPress, native capture,
рабочий стол, модели и Keychain не выполнялись.
