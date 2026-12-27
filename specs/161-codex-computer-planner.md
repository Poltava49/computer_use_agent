# Планировщик общего интерфейса через подписку Codex

Issue #161. Писатель root, архитектор codex_protocol_audit.
Режим critical, defect=false. Разработчик dev161.
Зависимости: закреплённый #150 и общий wire #159/#160.

## Цель и границы

Подключить gpt-6.1-terra medium через официальный Codex exec с текущим
ChatGPT login к ComputerPlanningPort. Модель основного агента неизменна.
Не применять API key, экспорт токенов, fallback и retry. Артефакты и marker
задачи #158 неизменны; их семантический результат остаётся неоценённым.
Проверки только synthetic/fake: без inference, desktop, микрофона,
screenshot, установки и Keychain. #148 блокирует final/live приёмку,
но не изолированную реализацию. Скорость ≤1 секунды здесь не принимается.

## Архитектура и wire

Ядро #160 остаётся Swift Foundation. Provider — standard-library Python
transport собственной process group и strict JSON, тонкий Swift
CodexComputerPlanningPort и общий decision validator #160. Использовать
bundled stable Python существующего build-пути, не второй controller/DTO.

Helper получает по stdin закрытый frame schema_version=1, prompt, schema,
timeout_ms. Prompt непустой, до 131072 UTF-8 bytes без NUL. Schema —
доверенная статическая object JSON Schema #160, не ответ модели.
Timeout_ms — int, не bool, 1..10000. Весь frame до 262144 bytes.
Codex executable — доверенная конфигурация: absolute executable regular
file. Модель не задаёт путь. Контент UI не попадает в argv.

Final wire #160: schema_version, task_id, snapshot_id, context_ref,
generation, decision. Все поля required; лишние запрещены. Decision —
вложенный union propose(action,postcondition), clarify(question) или
complete(postcondition). Корень schema имеет type object, не anyOf.
Generation 0..2^53-1. Общий validator #160 проверяет исходные UUID/generation,
refs, action и postcondition перед публикацией. Provider не создаёт permit.

Helper reply — closed schema_version=1, status, reason, response,
diagnostics. Status completed/failed/cancelled; response object только
при completed, иначе null. Completed transport не является успехом действия.
Reason: complete, invalid_input, provider_error, protocol_error,
forbidden_tool, deadline, cancelled, output_limit, spawn_failed,
cleanup_failed, io_failed. Тексты исключений запрещены.

## JSONL и безопасная диагностика

Инкрементально разбирать stdout по полным UTF-8 строкам. Reject duplicate
JSON keys, NaN/Infinity, malformed shape и non-object. Разрешены
thread.started, turn.started, turn.completed и item lifecycle.
Turn.failed/error и item.error дают provider_error, не forbidden_tool.
Agent_message допускает ровно один завершённый final JSON object.
Reasoning и todo_list — metadata; их текст не хранится и не публикуется.
Command_execution, file_change, mcp_tool_call, collab_tool_call, web_search
дают forbidden_tool; unknown discriminator — protocol_error. Exit 0 без
turn.completed и одного корректного final не является успехом.

Diagnostics содержит counters только фиксированных типов и
first_rejected_event/first_rejected_item. Unknown сохраняется как unknown,
никогда как произвольная строка. Counters насыщаются на 65535. Не хранить
контент, account metadata, raw stderr, reasoning и argv/env. Error с
последующим final не заменяется успехом. Первичная причина и отдельный
cleanup_failed сохраняются раздельно, не маскируют друг друга.

## Изоляция, время и отмена

Codex: ignore-user-config, strict-config, ephemeral, read-only empty
workspace, forced_login_method=chatgpt, model_provider=openai, exact model
и medium, web_search disabled. Shell/MCP/hooks/apps/plugins/browser/computer
use/code-mode/skills discovery/snapshot/sleep/tool-suggest/goals отключены.
Builtin plan/request-user-input отключены штатной конфигурацией. Отказ
managed policy не обходить. Env allowlist без API keys/provider overrides.

Prompt живёт в памяти. Собственный temp 0700, schema 0600; schema содержит
типы без UI-контента. После завершения удалить только собственный каталог.
Токены читает только штатный Codex; приложение их не копирует/не читает.

Одна active операция на Swift adapter. Busy не заменяет первую задачу.
Один start — максимум один spawn. Start/stop/generation/completion серийны;
поздний ответ не публикуется. Stop сигнализирует helper; helper завершает
только свою Codex group и выполняет wait. Повторный stop идемпотентен.

Deadline включает launch/stdin/read/wait и общий предел caller. Проверять
cancel/time до spawn и публикации. Stdout+stderr максимум 1 MiB, одна
строка 262144 bytes, максимум 4096 events. Неполная строка EOF — ошибка;
EOF не заменяет exit/reap. Reader/writer bounded; удержанный descendant
pipe не даёт зависнуть. Cleanup: TERM собственной группе, wait до 1 s,
при необходимости KILL и wait до 1 s. ESRCH не заменяет wait. Ошибка
ownership/reap/IO даёт failed, без повтора. Cleanup может добавить до
2 секунд после operation deadline. Никакого широкого pkill.

## Критерии приёмки

- AC-01. Exact Terra/medium/ChatGPT и tool/config/env isolation проверены
  без inference. Никаких токенов/API key/fallback/retry.
- AC-02. Decoder различает final/reasoning/todo/error/tool/unknown,
  UTF-8 fragments, duplicate keys, malformed и late/multiple final.
  Фиксированный тип отказа сохранён; контент не логируется.
- AC-03. Generic wire/binding проходят общий strict validator #160;
  неверные refs/fields/types/generation не дают plan.
- AC-04. Busy, одна попытка, cancel/stop/repeated stop и поздний ответ
  не дают повтор completion либо второй запрос.
- AC-05. Срок/вывод/строка/events имеют точные границы. EOF/unknown/cleanup
  не дают completed. Собственные процессы/fds собраны; чужие не затронуты.
- AC-06. Swift bridge/helper входят в bundle build со stable Python.
  Подменная интеграция использует тот же port/protocol, не live-приложение.
- AC-07. Independent unit/integration покрывают stateful fake процесса,
  cancel, generation и private canaries. Make format/check и две сборки
  выполняются на точном SHA; непрошедшие проверки явно открыты.
- AC-08. Нет inference/desktop/install/Keychain; #158 не повторён.
  #148/live/качество/скорость не объявлены принятыми.

## Передача и откат

Архитектор принимает достижимость и общий wire; независимый tester фиксирует
план; reviewer принимает точную версию до реализации. Отдельные adapter
файлы не меняют core permissions. Откат — не включать provider.
Установленное приложение неизменно.
