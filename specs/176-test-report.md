# Независимый отчёт #176

Тестировщик tester176. Принятая версия:
89edf7da37b67e44ec0a5bfef1d593d5ead10451aa4d163066b9ecf6adeff08e.
Исправление: 7bfac08abc5df9a09049be923ce88a91ab27bf5b.
Механическое выделение для RED: b3efe3188ed74b44f271569635d6aa7f6b65c325.
Frozen tests: commit26c8391. Отчёт не меняет production и ожидания.

## Результаты AC

| AC | Свидетельство | Результат |
| --- | --- | --- |
| AC-01 | RED: production publisher1→1; actual controller unknown/staleContext, send1/planner1, exit1. Независимый GREEN: publisher2→3; succeeded/complete, send1/planner2; failures0. | Локально принят. |
| AC-02 | Frozen bounds/invalid seed/invalid DTO/clock short-circuit/expiry/deadline/NaN/infinity/max/overflow проверки GREEN. Отказы не продвигают доступный номер. | Pure механизм проверен. Native guards/revoke на max подтверждены diff, без реального AX. |
| AC-03 | Actual owner/executor/controller с production publisher; original claim1, send1, planner2, captures4. Сравнение точного post-action DTO executor со вторым planner input. | Локально принят. Дополнительного controller observe нет. |
| AC-04 | Две новые Unicode подписи в обеих позициях, сосед неизменен. noChange/noAck/contextChange/cancelOnVerify/overflow дают unknown/send1. cancelBeforeClaim даёт cancelled/none/send0. Late callbacks и ложный complete не дают успеха. | Четыре допустимых сценария и отрицательные сценарии GREEN. |
| AC-05 | Frozen Swift/runner SHA неизменны. Diff controller/executor/planning/coordinator/owner пуст. Прежние boundary/cleanup/no-retry suites GREEN. Native capture использует единственный production publisher. | Локально принят; native identity/read остаются source-only доказательством. |
| AC-06 | Независимо9/9focused suites GREEN. Root выполнял format/check и обе compile-only сборки. Их логи сохранены отдельно. | Локальные проверки завершены; CI и live OPEN. |

## Независимые прогоны

artifacts/176-independent/results.json содержит exit0 и SHA логов:

- run-system-ui-generation-checks.sh;
- run-system-ui-checks.sh;
- run-system-ui-composition-checks.sh;
- run-computer-loop-checks.sh;
- run-computer-grant-drain-checks.sh;
- run-system-ui-boundary-checks.sh;
- run-system-ui-boundary-extended-checks.sh;
- run-computer-cleanup-checks.sh;
- run-codex-computer-planning-checks.sh с fake transport.

В RED было17 ожидаемых отказов. Compile warnings в подготовке теста не
считались RED. После исправления повторён тот же frozen suite: failures0.
Swift SHA: e59128e50ec6e48bd366fa3575466d4d96dfbc0ebf6a5ae1a5f9c3ec28cb0526.
Runner SHA: 2a3c27c5b6152df43825377da37b0480115bf38f5217edd4140077448e2af88b.

## Отдельные прогоны root

Root не поручал тестировщику повторять full checks и сборки. В логах:

- artifacts/176-format.log:186 файлов без изменения;
- artifacts/176-check.log:1665 tests+29subtests,90.35%,bandit/audit PASS;
- artifacts/176-build-normal.log и176-build-fast.log: compile/ad hoc bundle.

Оркестратор подтвердил exit0: format/check session46151, последовательные
normal/FAST session50911, root GREEN session23725. Проверяемый product SHA
7bfac08; последующий commit отчёта меняет только этот документ. Ни один
bundle не запускался и не устанавливался в рамках этого отчёта.

## Ограничения

Реальные AX, voice, provider, focus/window/document и отмена на desktop не
проверялись. Native revoke/authorization при max проверены source diff и
pure механизмом; synthetic source не доказывает macOS-поведение.
Нет BrowserPress, sleep/sample/capture, микрофона, Keychain, модели и установки.
CI, живая приёмка, #148 и цель1сек остаются OPEN. Formal acceptance=false.
