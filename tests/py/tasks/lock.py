"""
Pins what the `lock:check` task decides and prints from the 3-day release
window each manifest holds in the table its tool reads, and from what
`uv lock --check`, `mise lock --check`, the dry run of `mise lock`, the
locked dry-run install, and Bun's frozen dry-run install report, and which
lockfiles `lock:sync` re-resolves.

Each case runs its task from `tmp_path`, which holds placeholder task
scripts wherever the case reaches their lockfiles. The stand-in under
`fixtures/` answers for `bun`, `mise`, and `uv` in every case, writing each
call it receives to a file and printing the `[]` the dry run of `mise lock`
prints on a lockfile naming no tool the config dropped, unless the case sets
another answer, so no case reaches the network.
"""

from collections.abc import Callable
from pathlib         import Path
from pytest          import Config, MonkeyPatch, fixture, mark, param
from subprocess      import CompletedProcess, run

BUN     = "bun install --config=.mise/bunfig.toml --dry-run --frozen-lockfile"
CHECK   = "mise lock --check"
DRY_RUN = "mise lock --dry-run --json --quiet"
INSTALL = "mise install --dry-run --force"
SCRIPT  = '# /// script\n# [tool.uv]\n# exclude-newer = "3 days"\n# ///\n'
UV      = "uv lock --check"
WINDOWS = {
    ".mise/bunfig.toml" : "[install]\nminimumReleaseAge = 259200\n",
    ".mise/config.toml" : '[settings]\nminimum_release_age = "3d"\n',
    "pyproject.toml"    : '[tool.uv]\nexclude-newer = "3 days"\n'
}


@fixture
def calls(stand_ins: Path) -> Callable[[], list[str]]:
    """
    Builds a reader of the calls the stand-in wrote, one line each.
    """
    return lambda: stand_ins.read_text(encoding="utf-8").splitlines()


@fixture
def checked(
    pytestconfig : Config,
    tmp_path     : Path
) -> Callable[[], CompletedProcess[str]]:
    """
    Builds a runner of the worktree's `lock:check` task that starts it from
    `tmp_path`, capturing what it prints.
    """
    task = pytestconfig.rootpath / ".mise/tasks/lock/check"

    return lambda: run([task], capture_output=True, cwd=tmp_path, text=True)


@fixture
def scripts(tmp_path: Path) -> str:
    """
    Writes two placeholder task scripts under `tmp_path / ".mise/tasks"`,
    one declaring its own dependencies through inline metadata and one
    carrying none, so a case reads which of them a task locks.

    Returns:
        The path of the script declaring its dependencies, relative to
        `tmp_path`, as the task names it.
    """
    tasks = tmp_path / ".mise/tasks/gha"

    tasks.mkdir(parents=True)
    (tasks / "brief.py").write_text(SCRIPT, encoding="utf-8")
    (tasks / "prune.py").write_text("print()\n", encoding="utf-8")

    return ".mise/tasks/gha/brief.py"


@fixture(autouse=True)
def windows(tmp_path: Path):
    """
    Writes the three manifests `lock:check` holds to a 3-day release-age
    window under `tmp_path`, each carrying the window its tool reads.
    """
    for name, text in WINDOWS.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")


@fixture(autouse=True)
def stand_ins(
    install_stand_ins : Callable[..., Path],
    monkeypatch       : MonkeyPatch,
    pytestconfig      : Config,
    tmp_path          : Path
) -> Path:
    """
    Puts the stand-in ahead of the real `bun`, `mise`, and `uv` on the path
    for every case, under each of their names, so no case reaches any of
    them, sets the stand-in to answer each call with `[]`, and sets the
    `MISE_PROJECT_ROOT` both tasks source `.mise/lib/lock.sh` through.

    The stand-in exits 1 where its call matches the shell pattern `FAILING`
    holds.

    Returns:
        The file the stand-in writes each call it receives to.
    """
    received = tmp_path / "calls"

    install_stand_ins("stand-in.sh", "bun", "mise", "uv")
    monkeypatch.setenv("ANSWER", "[]")
    monkeypatch.setenv("CALLS", str(received))
    monkeypatch.setenv("MISE_PROJECT_ROOT", str(pytestconfig.rootpath))

    return received


@mark.parametrize(
    ("failing", "reached"),
    [
        param(UV, [UV], id="lagging-uv-lock"),
        param(
            CHECK,
            [UV, CHECK],
            id = "request-missing-from-the-lockfile"
        ),
        param(
            DRY_RUN,
            [UV, CHECK, DRY_RUN],
            id = "unresolvable-dry-run"
        ),
        param(
            "*mise install*",
            [UV, CHECK, DRY_RUN, INSTALL],
            id = "tool-missing-from-the-lockfile"
        ),
        param(
            "bun install*",
            [UV, CHECK, DRY_RUN, INSTALL, BUN],
            id = "lagging-bun-lockfile"
        )
    ]
)
def test_a_failing_step_fails_the_task_running_no_step_after_it(
    calls       : Callable[[], list[str]],
    checked     : Callable[[], CompletedProcess[str]],
    failing     : str,
    monkeypatch : MonkeyPatch,
    reached     : list[str]
):
    """
    Pins that the task exits 1 once a step exits 1, as `uv lock --check`
    does on a `uv.lock` lagging `pyproject.toml`, `mise lock --check` does
    on a request `.mise/mise.lock` holds no version for, the dry run of
    `mise lock` does where it cannot resolve a tool, the locked dry-run
    install does on a pinned tool with no entry the running platform
    installs from, and Bun's frozen dry-run install, the last step, does on
    a `bun.lock` lagging `package.json`, and runs no step after it.
    """
    monkeypatch.setenv("FAILING", failing)

    assert checked().returncode == 1
    assert calls() == reached


def test_a_locked_tool_the_config_dropped_fails_the_task(
    calls       : Callable[[], list[str]],
    checked     : Callable[[], CompletedProcess[str]],
    monkeypatch : MonkeyPatch
):
    """
    Pins that the task exits 1, prints the dry run's report, and runs
    no step after it when the dry run of `mise lock` lists a change,
    as it lists with no new versions a tool `.mise/mise.lock` holds and
    `.mise/config.toml` no longer declares, which `mise lock --check`
    passes.
    """
    report = (
        '[{"name": "jq", "backend": "aqua:jqlang/jq", "old_versions": ["1.8.1"],'
        ' "new_versions": []}]'
    )
    monkeypatch.setenv("ANSWER", report)

    result = checked()

    assert result.returncode == 1
    assert report in result.stderr
    assert calls() == [UV, CHECK, DRY_RUN]


def test_a_lockfile_in_step_with_its_pins_passes(
    calls   : Callable[[], list[str]],
    checked : Callable[[], CompletedProcess[str]]
):
    """
    Pins that the task exits 0 once `uv lock --check` and `mise lock
    --check` pass, the dry run of `mise lock` lists no change, the dry-run
    install finds every tool the project pins, and Bun finds `bun.lock`
    current, running the five in that order and printing what each step but
    the two runs of `mise lock` answers.
    """
    result = checked()

    assert result.returncode == 0
    assert calls() == [UV, CHECK, DRY_RUN, INSTALL, BUN]
    assert result.stdout.splitlines() == ["[]"] * 3


@mark.parametrize(
    ("failing", "code", "reached"),
    [
        param("", 0, [CHECK, DRY_RUN, INSTALL, BUN], id="current"),
        param(f"{UV} --script*", 1, [], id="stale")
    ]
)
def test_each_task_script_lockfile_is_checked_before_mise_lock(
    calls       : Callable[[], list[str]],
    checked     : Callable[[], CompletedProcess[str]],
    code        : int,
    failing     : str,
    monkeypatch : MonkeyPatch,
    reached     : list[str],
    scripts     : str
):
    """
    Pins that the task checks the lockfile beside each task script declaring
    its own dependencies, and no other script, between `uv lock --check`
    and `mise lock --check`, and exits 1 without running `mise lock --check`
    once one lags its script.
    """
    monkeypatch.setenv("FAILING", failing)

    assert checked().returncode == code
    assert calls() == [
        UV,
        f"{UV} --script {scripts}",
        *reached
    ]


def test_relock_re_resolves_every_lockfile(
    calls        : Callable[[], list[str]],
    pytestconfig : Config,
    scripts      : str,
    tmp_path     : Path
):
    """
    Pins that `lock:sync` re-resolves `.mise/mise.lock`, then `uv.lock`,
    then the lockfile beside each task script declaring its own
    dependencies, the two uv calls lifting the `UV_LOCKED` the `[env]` block
    sets, then `bun.lock`, which Bun writes without installing.
    """
    run([pytestconfig.rootpath / ".mise/tasks/lock/sync"], check=True, cwd=tmp_path)

    assert calls() == [
        "mise lock", "uv lock --no-locked",
        f"uv lock --no-locked --script {scripts}",
        "bun install --config=.mise/bunfig.toml --lockfile-only"
    ]


@mark.parametrize(
    ("name", "text"),
    [
        param("pyproject.toml", '[tool.uv]\nexclude-newer = "7 days"\n', id="uv-wider"),
        param(
            "pyproject.toml",
            '[tool.uv]\n[tool.uv.pip]\nexclude-newer = "3 days"\n',
            id = "uv-in-the-pip-table"
        ),
        param("pyproject.toml", None, id="uv-missing"),
        param(
            "pyproject.toml",
            '[tool.uv]\n# exclude-newer = "3 days"\n',
            id = "uv-commented"
        ),
        param(
            ".mise/bunfig.toml",
            "[install]\nminimumReleaseAge = 86400\n",
            id = "bun-shorter"
        ),
        param(
            ".mise/bunfig.toml",
            "[install]\nminimumReleaseAge = 2592000\n",
            id = "bun-longer"
        ),
        param(
            ".mise/bunfig.toml",
            "minimumReleaseAge = 259200\n[install]\n",
            id = "bun-above-its-table"
        ),
        param(
            ".mise/config.toml",
            '[settings]\nminimum_release_age = "1d"\n',
            id = "mise-shorter"
        ),
        param(
            ".mise/config.toml",
            '[env]\nminimum_release_age = "3d"\n',
            id = "mise-in-the-env-table"
        ),
        param(".mise/tasks/gha/brief.py", "# /// script\n# ///\n", id="script-unset")
    ]
)
def test_a_manifest_off_the_three_day_window_fails_the_task_before_any_step(
    checked   : Callable[[], CompletedProcess[str]],
    name      : str,
    scripts   : str,
    stand_ins : Path,
    text      : str | None,
    tmp_path  : Path
):
    """
    Pins that the task exits 1 naming the manifest, and runs no step, where
    `pyproject.toml`, `.mise/bunfig.toml`, `.mise/config.toml`, or a task
    script declaring its own dependencies sets a window other than 3 days or
    none, or where a manifest is missing.
    """
    path = tmp_path / name

    if text is None:
        path.unlink()
    else:
        path.write_text(text, encoding="utf-8")

    result = checked()

    assert result.returncode == 1
    assert f"{name} does not match" in result.stderr
    assert not stand_ins.exists()
