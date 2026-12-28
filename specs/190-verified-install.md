# Одноразовая установка голосового кандидата

Issue190. Critical, defect=false. Writer root, architect install190.
Dependency base4af71b7, PR189, CI52270650840 SUCCESS. Main не меняется.

## Цель и разрешённая подготовка

Минимальная reviewable процедура подписывает свою копию normal candidate
и атомарно заменяет только ~/Applications/Samantha Voice Trial.app.
До отдельного согласованного запуска: только ad hoc build, fake-port tests
и own-temp filesystem boundary. Private key, installed app, model, desktop
не использовать. Не создавать identity и не менять trust/ACL/TCC/search/
default/autolock. Не вводить общий deployment framework.

## Замороженный API

`InstallRequest`: candidate/target paths, source/review/CI SHA, полный
candidate digest, old target digest либо null, payload hashes, Python
path/digest, уникальный attempt marker path внутри own artifacts.
Все три source/review/CI SHA равны; binding проверен по actual sources.
Manifest не означает разрешение операции. Входы закрытые, extra запрещены.

`install(request, port, cancelled, now) -> InstallResult`.
Port methods: validate(request,deadline), snapshot(path,deadline),
running(deadline), claim_attempt(marker,deadline),
stage(candidate,target,deadline), sign(stage,deadline),
verify(stage,deadline), atomic_replace(stage,target,replacing,deadline),
discard(stage,deadline). Snapshot returns full digest либо null.
Stage returns уникальный own same-volume sibling; имя сразу backup.
Verify returns full signed digest после strict/leaf/auto DR проверки.
Остальные методы возвращают None либо закрытый InstallError category.
Running returns bool, неизвестный результат raises error. Now monotonic,
cancelled callable bool, подменяются в тестах. API импорт не делает IO.

Result status: installed/rejected/failed/cancelled/unknown.
Phase: validate/candidate/old_target/running/attempt/stage/sign/verify/
precommit/swap/postcheck. Error: invalid/changed/unavailable/timeout/
command_failed/atomic_result/postcondition/cancelled либо null.
Также backup path и доступные digests, без raw exception/command output.

## Порядок и инварианты

1. Validate exact source/review/CI, normal FAST_RESPONSE=0/ad hoc candidate,
   полный payload/Python binding, fixed target и canonical own candidate.
   Symlink компоненты/содержимое и неожиданные file kinds отвергаются.
   Snapshot ограничен4096entries/256MiB на bundle. CLI/manifest не принимает
   пароль, token, identity list или произвольную команду.
2. Сверить old digest/absence, running false. Pgrep exit1 значит absent,
   exit0 running, остальные unknown. Не закрывать и не убивать приложения.
3. Exclusive-create attempt marker до первой подписи/установки. Existing
   marker отказывает. Marker сохраняется при любом исходе, включая interrupt.
   Повтор с тем же attempt не вызывает sign/swap; marker не разрешает key.
4. Copy candidate в own same-volume sibling и сверить полный digest.
   Sign один раз fixed identity762EFEC5296318917D5BEFFA635A1367C69C7460
   в существующей .local/signing/SamanthaDev.keychain-db проекта.
   --timestamp=none, без TSA, fallback и ручного DR. Не менять source app.
5. Verify codesign --verify --deep --strict, non-ad-hoc, bundle ID и exact
   leaf SHA-1; extraction --extract-certificates=PREFIX. Auto DR содержит
   exact certificate root/leaf/0 либо anchor hash; identifier alone rejected.
   Resource/payload неизменны, кроме Mach-O подписи и _CodeSignature.
6. Сохранить signed digest, ещё раз old snapshot/running/cancel до dispatch.
   Один renameatx_np(RENAME_SWAP) для existing target: old сразу backup.
   При absent target один exclusive rename, без overwrite нового target.
   Нет two-mv/copy-over/delete fallback при API/volume failure.
7. Installed только после fresh signed target digest/strict/leaf/DR,
   backup==old digest при замене и original candidate unchanged.
   Автоматически приложение не запускается.

## Отказы и границы

До atomic dispatch target неизменен; own stage можно удалить. Cancel до
swap: cancelled. После dispatch любая ошибка/timeout/cancel/неясный syscall
или postcondition failure: unknown, stage/backup сохранить. Нет retry sign/
swap, auto rollback/cleanup. Повторный запуск с тем же marker отвергается.
Rollback только отдельный согласованный reverse swap после read-only digests.

Subprocess output bounded, codesign60s/read15s/global180s; own child
kill/wait при timeout, не искать и не убивать чужие PID/группы/securityd.
Runtime uses fake clock tests. Статусы/phase/category только closed output;
никаких voice/UI/screenshots/secrets/reasoning/rawstderr в Git или логах.
Первая смена old ad hoc на cert может потребовать ручное разрешение macOS.
TCC retention/MVP/latency не объявляются проверенными.

## AC

- AC-01: normal ad hoc exact source/resources/Python/signature manifest;
  installed copy unchanged during preparation.
- AC-02: fixed identity/keychain, strict leaf/auto DR, attached extraction;
  no fallback/settings mutations/secrets/hidden retry.
- AC-03: payload/old target checks, same-volume own staging, one atomic
  replace/backup, persistent attempt no retry, unknown retained.
- AC-04: independent unit/integration faults + own-temp macOS boundary;
  make format/check, exact review+CI; actual key/install NOT_RUN.
- AC-05: preparation/certificate/install/live/latency reported separately;
  actual execution only after separate agreed run.

## Exact Python symbols для независимых тестов

Pure module: `src/computer_use_agent/trial_install.py`.
Fixed macOS entry point: `native/voice_trial/install_candidate.py`.
Entry point не меняет source binary/prompt; execute не запускается в CI.

Frozen dataclasses: `InstallRequest(candidate: Path, target: Path,
source_sha: str, review_sha: str, ci_sha: str, candidate_digest: str,
installed_digest: str | None, payload_hashes: tuple[tuple[str, str], ...],
python_path: Path, python_digest: str, attempt: Path)`;
`InstallResult(status: str, phase: str, error: str | None,
staging: Path | None, backup: Path | None, signed_digest: str | None)`.
Status/phase/error принимают только закрытые значения выше. Backup reference
при unknown не доказывает содержимое backup. Installed означает проверенную
backup. Request JSON parser отвергает duplicate/extra/missing keys и неверные
типы; payload_hashes JSON object превращается в immutable sorted tuple.

`InstallError(category: str)` хранит только закрытую category. Другой текст
не принимается. `InstallPort` — Protocol с методами выше; path args Path,
deadline float, request InstallRequest, replacing bool. Snapshot/verify
return str (snapshot может None), running bool, stage Path, остальные None.
`install(request: InstallRequest, port: InstallPort,
cancelled: Callable[[], bool], now: Callable[[], float]) -> InstallResult`.

До dispatch invalid/changed дают rejected, иной known fault failed.
Running true даёт rejected/unavailable. Pre-dispatch cancel cancelled.
После dispatch все отказы unknown; ни один port method не повторяется
автоматически. Before-dispatch discard допускается ровно один раз для
созданного stage; его отказ сохраняет reference, не меняет target.
Неклассифицированный Exception закрывается unavailable, не печатается.

## Adapter test seam

Pure helpers в `trial_install.py`: `decode_request(data: bytes) ->
InstallRequest` и `dr_is_bound(requirement: str) -> bool`. Неверный request
raises InstallError("invalid"). DR predicate требует expected bundle ID
и exact fixed certificate binding; неверный hash, identifier-only, extra
OR/true arm или malformed requirement не принимаются. Это не общий язык DR.

В `native/voice_trial/install_candidate.py` importable `MacInstallPort`:
`MacInstallPort(project_root: Path, home: Path, runner: CommandRunner,
now: Callable[[], float], atomic: AtomicReplace)`.
`CommandRunner = Callable[[list[str], float], CompletedProcess[bytes]]`:
deadline absolute monotonic; OS runner bounded stdout/stderr и own child.
`AtomicReplace = Callable[[Path, Path, bool], None]`: один вызов, no retry.
CLI передаёт actual project root, Path.home(), bounded runner и macOS atomic
функцию, без пользовательского переключения home/root в execute args.
Tests передают own temp root/home, fake runner и записывающий atomic.

Importable filesystem helpers adapter:
`snapshot_bundle(path: Path, deadline: float,
now: Callable[[], float]) -> str | None`;
`atomic_replace(source: Path, target: Path, replacing: bool) -> None`.
Snapshot включает отсортированные relative path, file mode и bytes, не
mtime; любые symlink/special files отвергаются, absence возвращает None.
Digest алгоритм одинаков для request/copy/precommit/postcheck.
Actual macOS helper проверяется только на своих temp bundles; Linux unit
не подставляет реальный syscall и не обращается к Applications/keychain.

## Source root и существующая authority

`MacInstallPort.project_root` — source root текущей worktree, не primary
checkout. CLI получает его только из собственного `__file__`:
`Path(__file__).resolve().parents[2]`. HEAD, native/resources, candidate
containment и manifest source binding проверяются по этой worktree.

Authority root для существующего keychain определяется отдельно read-only
`git -C SOURCE rev-parse --path-format=absolute --git-common-dir`.
Command использует absolute `/usr/bin/git`; execute не принимает git/keychain
path от пользователя. Результат — существующий canonical directory `.git`;
его parent — primary authority root. Дополнительно absolute `--git-dir`
должен совпадать с common dir либо быть его собственным worktrees child;
для linked worktree gitdir backlink обязан указывать на SOURCE/.git.
Неверная/недоступная связь отказывает, без поиска других root или keychain.
Не доверять унаследованным GIT_DIR/GIT_WORK_TREE/GIT_COMMON_DIR overrides.

Единственный keychain path: AUTHORITY/.local/signing/SamanthaDev.keychain-db.
В текущем проекте authority — /Users/trofimchukden/Desktop/computer_use_agent,
source — artifacts/worktrees/190-verified-install этого проекта. Не копировать
и не создавать keychain в worktree; отсутствие exact keychain — отказ.
Tests моделируют разные own-temp source/authority roots через fake runner
и проверяют, что source HEAD/native читаются в source, sign --keychain
указывает только на authority. Existing primary checkout без native не
используется как source. Constructor API/AC остаются прежними.
