# Независимые проверки границ #164

Тестировщик tester158. Проверенный исходный код:
`8927682ec97594e8df03c1f7ec57bd805b211688`.
Статус — частичный инженерный результат, не final/live приёмка.

## Результаты

Дополнительный suite `SystemUIBoundaryExtendedChecks.swift` проверяет
настоящую SystemUIBoundary и настоящий ActionPermit. Строгая компиляция
`swiftc -warnings-as-errors` прошла. Результат — 124 проверки PASS.

- AC-01: 10 комбинаций с lazy-reader счётчиком. Protected search, secure
  role/subrole, metadata failure и неизвестное поле не читают значение.
  Контрольные plain/search и недоступный setter проверены отдельно.
- AC-02: prepare/send/verify, поочерёдная потеря каждого факта области,
  retained identity и непосредственного членства. Неизменные факты
  проходят; reparenting и подмена области не проходят. Non-scroll
  не требует scroll-области. Живой AX и фактическая видимость не проверялись.
- AC-03: capturedAt, D−ε, D, D+ε; каждый источник min; NaN/±Infinity
  в часах и каждом сроке; TTL больше двух секунд; expiry до capture;
  отмена; копия permit; позднее чтение часов внутри реального claim;
  свежий send после моделируемой паузы человека; запрет расширения
  уже суженного интервала. В тестах нет sleep и второго permit для копии.
- AC-04: дополнительный runner компилирует реальные исходники, не копию
  policy. Три исходных RED и их ожидания сохранены отдельно без изменения.
  Полные проверки, CI и окончательный SHA принимает оркестратор/ревьюер.

## Ограничения

Полный цикл AX observation→dispatch→verification не запускался. Контроль
счётчиков физической записи, неизвестного результата и machine budget
опирается на отдельные интеграционные проверки #159 и ревью call sites.
Этот suite проверяет действительную policy и permit, но не подменяет
проверку передачи фактов из Accessibility.

Нет запуска desktop, моделей, микрофона, BrowserPress, Keychain и TCC.
Issue #148, native key, качество модели и цель задержки остаются открытыми.
Установленное приложение не менялось. Успешный formal report не создавался.

## Воспроизведение

```sh
sh tests/native/voice_trial/run-system-ui-boundary-extended-checks.sh
sh tests/native/voice_trial/run-system-ui-boundary-checks.sh
```
