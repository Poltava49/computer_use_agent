# Own-console probes: runbook — #57

Это **документация будущих команд, не разрешение на выполнение**.
Runtime здесь не объявлен прошедшим. Каждую стадию отдельно разрешает root.
Основа: [контракт](owned-fixture-probes.md) и [ABI](owned-fixture-probe-abi.md).
Работать из проверенного checkout exact SHA. Не использовать пользовательские
файлы, GUI, модели, сеть, LaunchAgent или произвольные executable.

## C0: только compile/link и inspection

Создать отдельный собственный каталог. Не переиспользовать прежний запуск:

```sh
probe_root="$(/usr/bin/mktemp -d /private/tmp/cua-owned-probe.XXXXXX)"
/bin/chmod 700 "$probe_root"
/usr/bin/clang -std=c11 -Wall -Wextra -Werror \
  tests/native/owned_fixture_probe.c -lbsm -o "$probe_root/R"
/usr/bin/clang -std=c11 -Wall -Wextra -Werror \
  tests/native/owned_fixture_probe_faults.c -lbsm -o "$probe_root/probe_faults"
/usr/bin/clang -std=c11 -Wall -Wextra -Werror -DCUA_FIXTURE_VARIANT=1 \
  tests/native/owned_fixture_child.c -o "$probe_root/A"
/usr/bin/clang -std=c11 -Wall -Wextra -Werror -DCUA_FIXTURE_VARIANT=2 \
  tests/native/owned_fixture_child.c -o "$probe_root/B"
/usr/bin/clang -std=c11 -Wall -Wextra -Werror -dynamiclib -fvisibility=hidden \
  tests/native/owned_fixture_sigchld.c -o "$probe_root/sigchld_guard.dylib"
```

Не добавлять `-framework Security` или `-framework CoreFoundation`.
Наличие header/type declarations не разрешает framework startup до admission.
Для каждого из пяти fixed artifacts выполнить только inspection:

```sh
for artifact in R A B probe_faults sigchld_guard.dylib; do
  /usr/bin/nm -u "$probe_root/$artifact"
  /usr/bin/otool -L "$probe_root/$artifact"
done
```

Не должно быть CF/Security imports или startup dependencies этих frameworks.
Ожидаемые зависимости R/faults: libbsm и libSystem. C0 не исполняет binaries,
не загружает shim и не является runtime evidence. При ошибке остановиться.
Отдельный C0 receipt: exact SHA, compiler/SDK версии, пять exit codes,
diagnostic bounds и факт `executed_binaries=0`; никаких host identifiers.

## Отдельное разрешение: deterministic native fakes

Только после review источников и отдельной команды root:

```sh
.venv/bin/python -I -S - "$probe_root/probe_faults" <<'PYTHON'
import subprocess, sys
env = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}
result = subprocess.run([sys.argv[1]], env=env, capture_output=True, timeout=30)
assert result.returncode == 0 and result.stdout == b"" and result.stderr == b""
PYTHON
```

Ожидаются exit0 и пустые stdout/stderr; wrapper ограничивает запуск30s.
Fake build не вызывает real Mach/Security/shim fallback и не создаёт children.
Этот результат относится к fake control flow, не к runtime observations.

## C1: отдельное разрешение на ad-hoc signing и exact copy

A/B содержат одинаковые identifier `com.poltava49.computer-use-agent.fixture`,
CFBundleVersion `1`, CFBundleShortVersionString `1.0`, но различный код.

```sh
/usr/bin/codesign --force --sign - --timestamp=none \
  --identifier com.poltava49.computer-use-agent.probe "$probe_root/R"
/usr/bin/codesign --force --sign - --timestamp=none \
  --identifier com.poltava49.computer-use-agent.probe.sigchld \
  "$probe_root/sigchld_guard.dylib"
/usr/bin/codesign --force --sign - --timestamp=none \
  --identifier com.poltava49.computer-use-agent.fixture "$probe_root/A"
/usr/bin/codesign --force --sign - --timestamp=none \
  --identifier com.poltava49.computer-use-agent.fixture "$probe_root/B"
/bin/cp -p "$probe_root/A" "$probe_root/A-copy"
/usr/bin/cmp -s "$probe_root/A" "$probe_root/A-copy"
```

A-copy создаётся только **после** signing A; повторно не подписывать.
Сохранить отдельный build/sign receipt. Signing не доказывает runtime identity.

## Отдельное разрешение: own-console runtime observations

```sh
.venv/bin/python -I -S tests/manual/owned_fixture_probe.py \
  runtime_observations "$probe_root"
```

Dedicated stdlib-only main использует `-I -S`, без site startup/watchers.
Он проверяет SIGCHLD через собственный shim до R spawn. R получает только
fixed argv и четыре sanitized environment entries из ABI. Не запускать R напрямую.
Stdout — только строгий HarnessResult JSON; native receipt ограничен1024 bytes.
Passed требует трёх cases, counters2/2/0/2, закрытых ресурсов и exit0.
Supervisor: outer30s, TERM→2s→KILL своей pinned group, затем единственный reap.
Failed/unavailable не выдавать за success; неизвестные counters не заполнять.
При cleanup_unknown остановиться, сохранить собственные artifacts и receipt.
Не удалять каталог, не повторять запуск и не посылать новые сигналы автоматически.
Сохранять только закрытые outputs; не копировать raw token/code identity/OS errors.
