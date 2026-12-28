# План проверки аудиопаузы общего режима

Issue #182. Тестировщик tester182. Critical, defect=false.
Вход — согласованная спецификация `182-general-endpoint.md`.
Версию вычисляет reviewer CLI после включения плана в состояние.
Это расширение endpoint policy, не причинная регрессия дефекта #111.

Новый pure-набор — `tests/native/voice_trial/GeneralEndpointChecks.swift`;
runner — `run-general-endpoint-checks.sh`. Один runner собирает и выполняет
набор в normal и FAST_RESPONSE с fake C-bridge функциями, которые аварийно
завершают тест при вызове модели. Реальные FastResponse.shared, модель,
микрофон и AVFoundation runtime не запускаются.

| AC | Вход и границы | Ожидаемый результат | Проверка |
| --- | --- | --- | --- |
| AC-01 | Exact `[app,--computer-use]`, непустой executable с пробелами; пустой массив, один флаг без executable, пустой executable, отсутствующий флаг, лишний/повторный general-флаг. Отдельно legacy fast-response/browser-trial, включая их прежние malformed сочетания. | Новая general-ветка true только при двух аргументах и непустом первом. Проверки файла/пути нет. Прежний contains fast-response сохраняется даже при лишних флагах; measures сохраняет browser-trial. Ни один общий extra-argument без legacy fast-response не включает fast policy. | `GeneralEndpointChecks.arguments`; independent source comparison app selector |
| AC-02 | Actual SpeechEnd: голосовой peak на пороге0.012, тишина на249/250мс; новое voiced sample перед прежней границей; тихие буферы без голоса. Полная строгая partial на кириллице. | При свежем reliable sample 249мс не silent,250мс silent. Возобновление речи сдвигает отсчёт ещё на250мс. Без voiced sample надёжного endpoint нет. TrialPlan.request принимает строгое поручение. Нет wall-clock ожиданий. | `GeneralEndpointChecks.silence`; production SpeechEnd/TrialPlan |
| AC-03 | Одно имя/запятая/точка; пустые и control-only revisions; неправильный wake, Latin Samantha, слитное имя, отсутствующее поручение,257scalar. Ненадёжное/просроченное/невалидное audio. Старый token после нового arm/clear. | Имя не даёт request, TrialPause не consume до4.999с и consume на5с. При ненадёжном audio fallback TrialPause сохраняет1.5с и не consume раньше. Invalid peak/time сбрасывает sample; stale/before-sample now не reliable. Пустая revision не создаёт новый pause token. Старый/очищенный token не matches/consume. | `GeneralEndpointChecks.fallbackAndTokens`; native receive/scheduleEnd/stop review |
| AC-04 | Сверить actual FastResponse.swift/TrialSpeech.swift с зависимостью b228649; проследить оба call site. Сверить неизменные app selector, model section, retry и permission/deadline guards. | Measures и receive используют actual fastEndpoint. Receive по-прежнему очищает fastToken до armPartial, требует TrialPlan.request и использует прежний token. ScheduleEnd сохраняет active(id), pause.matches, atomic TrialAudio.endIfSilent, reliable check и fallback. Stop сохраняет generation/token invalidation. Другие production файлы и logging/audio privacy не меняются. | Независимый source diff/wiring review; normal/FAST app compile |
| AC-05 | Новый runner в обеих конфигурациях; прежние fast checks без--model и draft checks (включают Wake/TrialLaunch/voice-entry), make format/check, normal/FAST build; CI на итоговом SHA. | Фактические exit/SHA/логи сохранены. Старые assertions/flags не меняются; в CI только дополнительный новый runner. Сборка не устанавливает/не запускает app. Задержка продукта и live speech не объявляются проверенными. | `run-general-endpoint-checks.sh`, `run-fast-checks.sh`, `run-draft-checks.sh`, make/build logs, independent final review/CI |

## Сочетания отказов

- General policy включена и request корректен, но аудио ненадёжно:
  молчание не превращает fallback в250мс; прежний due остаётся1.5с.
- Надёжный sample уже silent, но partial содержит только имя либо неверный
  wake: request отсутствует; native fastToken guard сохраняется.
- Пустая revision после полного поручения: новый pause token не возникает;
  native receive сбрасывает fastToken до возврата из пустой ветки.
- Новый voiced sample после249мс, одновременно новая partial/token:
  прежние silence и token не завершают новый ввод.
- Отмена/clear и поздний callback старого поколения: pure token уже
  не matches; actual active(id)/generation guards подтверждает source review.

## Метод и границы доказательства

Используются непосредственно production SpeechEnd, TrialPause и TrialPlan.
Нельзя копировать endpoint-алгоритм или объявлять fake speech adapter
доказательством работы AVFoundation. Граница private TrialAudio и actual
receive/scheduleEnd проверяется независимым source review и компиляцией;
живое распознавание остаётся отдельной пробой.

Время задаётся числовыми значениями. Нет sleep, microphone, desktop,
настоящей модели, BrowserPress, Keychain, установки, сети или записи голоса.
При ошибке фиксировать контрпример, не менять ожидание ради GREEN.
Поскольку defect=false, прежний неподключённый путь не объявляется
причинным RED и не требует механической extraction до реализации.

## Передача

После положительного независимого precode review тестировщик пишет только
новый набор/runner и свидетельства. Разработчик меняет разрешённые source
файлы и добавляет runner к CI. Перед итоговым отчётом сверяются точный SHA,
все AC и фактический полный прогон; пропуск не записывается как PASS.
