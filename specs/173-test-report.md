# Результаты #173

Независимый тестировщик root. Код f7eb3a019c43fefbcfc062b3810a546570b9970e.
Предварительное ревью: /private/tmp/cua173-precode-review.json.

- AC-01: RED на d824823: прежний portable runner завершился с кодом1,
  cp не нашёл codex_events.py в собственной fixture. Компиляция дошла
  до упаковки. Лог /private/tmp/cua173-red.log. Первичная попытка с
  отсутствующим .venv была ошибкой окружения и не считается RED.
- AC-02: тот же runner с Python3.12 завершился с кодом0 и
  Portable trial checks OK. Лог /private/tmp/cua173-green.log.
- AC-03: все шесть cmp выполняются до Python/classify и успеха.
  Неизменные отрицательные проверки #170 повторены:
  /private/tmp/cua173-signing-regressions.log, Signing checks OK.
- AC-04: production build/runtime не менялись. Перемещение bundle,
  strict verify, четыре результата classify, TrialPythonChecks и отказ
  временного base interpreter сохранены и прошли в прежнем runner.
- AC-05: make format без изменений, make check PASS1665tests+29subtests,
  покрытие90.35%, bandit/audit PASS. Логи /private/tmp/cua173-format.log
  и /private/tmp/cua173-check.log. Независимое source review точного SHA
  одобрено: /private/tmp/cua173-final-review.json. CI остаётся OPEN.

Коммит отчёта меняет только этот документ. Реальные приложения, desktop,
модели, микрофон, Keychain и установка не выполнялись. Этот результат
не закрывает #148, постоянную подпись, живую приёмку и задержку1сек.
