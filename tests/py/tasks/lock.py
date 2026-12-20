"""
Pins what the `lock:check` task decides and prints from the 3-day release
window each manifest holds in the table its tool reads, and from what `uv
lock --check`, `mise lock --check`, the dry run of `mise lock`, the locked
dry-run install, Bun's frozen dry-run install, and `lock:advisories` report,
which lockfiles `lock:sync` re-resolves, and which advisories `mise audit`
reports that `lock:advisories` passes.

Each case runs its task from `tmp_path`, which holds placeholder task
scripts wherever the case reaches their lockfiles. The stand-in under
`fixtures/` answers for `bun`, `mise`, and `uv` in every case, writing each
call it receives to a file and printing the `[]` the dry run of `mise lock`
prints on a lockfile naming no tool the config dropped, unless the case sets
another answer, and pytest-subprocess's `fp` fixture answers `mise audit`
and `mise latest` for `lock:advisories`, so no case reaches the network.
"""

from collections.abc   import Callable, Sequence
from json              import dumps
from pathlib           import Path
from pytest            import CaptureFixture, Config, MonkeyPatch, fixture, mark, param, raises
from pytest_subprocess import FakeProcess
from runpy             import run_path
from subprocess        import CompletedProcess, run
from tomllib           import loads

ADVISORIES = "mise run lock:advisories"
AUDIT      = "uv audit --locked"
BUN = "bun --no-orphans install --config=.mise/bunfig.toml --dry-run --frozen-lockfile"
BUN_AUDIT = "bun --no-orphans audit"
CHECK     = "mise lock --check --json"
DRY_RUN   = "mise lock --dry-run --json --quiet"
INSTALL   = "mise install --dry-run --force"
SCRIPT    = '# /// script\n# [tool.uv]\n# exclude-newer = "3 days"\n# ///\n'
UV        = "uv lock --check"
WINDOWS   = {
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
            "bun --no-orphans install*",
            [UV, CHECK, DRY_RUN, INSTALL, BUN],
            id = "lagging-bun-lockfile"
        ),
        param(AUDIT, [UV, CHECK, DRY_RUN, INSTALL, BUN, AUDIT], id="python-advisory"),
        param(
            BUN_AUDIT,
            [UV, CHECK, DRY_RUN, INSTALL, BUN, AUDIT, BUN_AUDIT],
            id = "bun-advisory"
        ),
        param(
            ADVISORIES,
            [UV, CHECK, DRY_RUN, INSTALL, BUN, AUDIT, BUN_AUDIT, ADVISORIES],
            id = "advisory-against-a-pinned-tool"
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
    installs from, Bun's frozen dry-run install does on a `bun.lock`
    lagging `package.json`, and `lock:advisories`, the last step, does on an
    advisory against a pinned tool, and runs no step after it.
    """
    monkeypatch.setenv("FAILING", failing)

    assert checked().returncode == 1
    assert calls() == reached


def advisory(*fixed: str) -> dict[str, object]:
    """
    Builds an advisory against `python` 3.15.2 as `mise audit --json` lists
    it, fixed in each of `fixed`.
    """
    return {
        "id"       : "CVE-2026-0001",
        "fixed"    : list(fixed),
        "severity" : None,
        "summary"  : "A stand-in advisory",
        "tool"     : "python",
        "url"      : "https://osv.dev/vulnerability/CVE-2026-0001",
        "version"  : "3.15.2",
        "aliases"  : ["GHSA-0000-0000-0001"]
    }


def test_a_failed_audit_stops_the_task(audited: Callable[..., tuple[int | str, str]]):
    """
    Pins that the task stops where `mise audit` fails printing no report,
    rather than reading an empty report as a pass.
    """
    assert audited(reported=False) == ("mise audit printed nothing", "")


def test_a_line_with_no_release_stops_the_task(
    audited: Callable[..., tuple[int | str, str]]
):
    """
    Pins that the task stops where `mise latest` prints no release for the
    line of the pin an ignored advisory affects, as it does on a line it
    cannot resolve, rather than passing the advisory.
    """
    assert audited(advisory(), ignored="CVE-2026-0001", newest="") == (
        "mise latest printed nothing", ""
    )


@mark.parametrize(
    ("failing", "code", "reached"),
    [
        param(
            "",
            0,
            [
                CHECK, DRY_RUN, INSTALL, BUN, AUDIT,
                f"{AUDIT} --script .mise/tasks/gha/brief.py",
                BUN_AUDIT, ADVISORIES
            ],
            id = "current"
        ),
        param(
            f"{AUDIT} --script*",
            1,
            [
                CHECK, DRY_RUN, INSTALL, BUN, AUDIT,
                f"{AUDIT} --script .mise/tasks/gha/brief.py"
            ],
            id = "script-advisory"
        ),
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


@fixture
def audited(
    capsys       : CaptureFixture[str],
    fp           : FakeProcess,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    tmp_path     : Path
) -> Callable[..., tuple[int | str, str]]:
    """
    Builds a runner of the worktree's `lock:advisories` task over a project
    under `tmp_path` pinning `node` and `python`, whose `mise audit` exits 1
    where the runner receives an advisory or an error, as `mise audit` does.

    Returns:
        A function taking the advisories as the mappings `mise audit
        --json` lists, and as keywords the ids `AUDIT_IGNORE` lists, the
        error the audit prints, whether it prints a report, the newest
        release `mise latest` names, the advisories the audit of that
        release lists, and the tools the report lists as unchecked, which
        returns what the task exits with and what it printed to standard
        error.
    """
    config = tmp_path / ".mise/config.toml"

    config.parent.mkdir(exist_ok=True)
    config.write_text(
        '[tools]\nnode = "26.13.1"\npython = "3.15.2"\n',
        encoding = "utf-8"
    )
    monkeypatch.setenv("MISE_PROJECT_ROOT", str(tmp_path))

    def report(
        advisories : Sequence[dict[str, object]],
        unchecked  : Sequence[dict[str, object]] = ()
    ) -> str:
        """
        Writes `advisories` and `unchecked` as the report `mise audit
        --json` prints.
        """
        return dumps(
            {"vulnerabilities": list(advisories), "unchecked": list(unchecked)}
        )

    def audit(
        *advisories : dict[str, object],
        carried     : Sequence[dict[str, object]] = (),
        error       : str  = "",
        ignored     : str  = "",
        newest      : str  = "3.15.2\n",
        reported    : bool = True,
        unchecked   : Sequence[dict[str, object]] = ()
    ) -> tuple[int | str, str]:
        """
        Starts the task with `advisories` as the audit's report, `error`
        as what it prints to standard error, `ignored` as `AUDIT_IGNORE`,
        `newest` as what `mise latest` prints, `carried` as the report of
        the audit of that release, and `unchecked` as the tools the report
        lists as unchecked.
        """
        fp.register(
            ["mise", "audit", fp.any()],
            returncode = int(bool(advisories or error or not reported)),
            stderr     = error,
            stdout     = report(advisories, unchecked) if reported else ""
        )
        fp.register(
            ["mise", "audit", fp.any()],
            returncode = int(bool(carried)),
            stdout     = report(carried)
        )
        fp.register(["mise", "latest", fp.any()], stdout=newest)
        monkeypatch.setenv("AUDIT_IGNORE", ignored)

        with raises(SystemExit) as stopped:
            run_path(
                str(pytestconfig.rootpath / ".mise/tasks/lock/advisories.py"),
                run_name = "__main__"
            )

        return stopped.value.code, capsys.readouterr().err

    return audit


def test_a_lockfile_in_step_with_its_pins_passes(
    calls   : Callable[[], list[str]],
    checked : Callable[[], CompletedProcess[str]]
):
    """
    Pins that the task exits 0 once `uv lock --check` and `mise lock
    --check` pass, the dry run of `mise lock` lists no change, the dry-run
    install finds every tool the project pins, Bun finds `bun.lock` current,
    and `lock:advisories` passes, running the checks in that order and
    printing what each step but the two runs of `mise lock` answers.
    """
    result = checked()

    assert result.returncode == 0
    assert calls() == [UV, CHECK, DRY_RUN, INSTALL, BUN, AUDIT, BUN_AUDIT, ADVISORIES]
    assert result.stdout.splitlines() == ["[]"] * 6


def test_an_audit_error_beside_a_report_stops_the_task(
    audited: Callable[..., tuple[int | str, str]]
):
    """
    Pins that the task stops on the error where `mise audit` writes one
    beside a report naming no advisory, as it does on a pin that resolves to
    no version, rather than reading that report as a pass.
    """
    error = "mise ERROR not checked, the version did not resolve: python@0.0.0"

    assert audited(error=f"{error}\n") == (error, "")


@mark.parametrize(
    ("found", "ignored", "code", "printed"),
    [
        param(advisory(), "CVE-2026-0001", 0, "", id="ignored-with-no-fix"),
        param(
            advisory(),
            "GHSA-0000-0000-0001",
            0,
            "",
            id = "ignored-by-alias-with-no-fix"
        ),
        param(
            advisory(),
            "CVE-2026-0002\nCVE-2026-0001",
            0,
            "",
            id = "ignored-among-several-with-no-fix"
        ),
        param(
            advisory("3.15.3", "3.16.0"),
            "CVE-2026-0001",
            1,
            (
                "CVE-2026-0001 is fixed in 3.15.3, 3.16.0, so delete "
                "CVE-2026-0001 from AUDIT_IGNORE in .mise/config.toml and lift "
                "python 3.15.2 to a fixed version\n"
            ),
            id = "ignored-with-a-fix"
        ),
        param(
            advisory("3.15.3"),
            "GHSA-0000-0000-0001",
            1,
            (
                "CVE-2026-0001 is fixed in 3.15.3, so delete GHSA-0000-0000-0001 "
                "from AUDIT_IGNORE in .mise/config.toml and lift python 3.15.2 "
                "to a fixed version\n"
            ),
            id = "ignored-by-alias-with-a-fix"
        ),
        param(
            advisory("3.15.3"),
            "GHSA-0000-0000-0001 CVE-2026-0001",
            1,
            (
                "CVE-2026-0001 is fixed in 3.15.3, so delete CVE-2026-0001 "
                "GHSA-0000-0000-0001 from AUDIT_IGNORE in .mise/config.toml and "
                "lift python 3.15.2 to a fixed version\n"
            ),
            id = "ignored-by-id-and-alias-with-a-fix"
        ),
        param(
            advisory(),
            "CVE-2026-0002",
            1,
            "CVE-2026-0001 affects python 3.15.2: A stand-in advisory\n",
            id = "unlisted-with-no-fix"
        ),
        param(
            advisory("3.15.3"),
            "",
            1,
            (
                "CVE-2026-0001 affects python 3.15.2, fixed in 3.15.3: "
                "A stand-in advisory\n"
            ),
            id = "unlisted-with-a-fix"
        )
    ]
)
def test_an_ignored_advisory_passes_only_while_no_release_fixes_it(
    audited : Callable[..., tuple[int | str, str]],
    code    : int,
    found   : dict[str, object],
    ignored : str,
    printed : str
):
    """
    Pins that the task passes an advisory `AUDIT_IGNORE` lists by its id
    or an alias while it names no fixed version, and fails on a listed one
    naming a fix, saying which advisory, tool, and versions, and on any
    advisory the list leaves out.
    """
    assert audited(found, ignored=ignored) == (code, printed)


@mark.parametrize(
    ("newest", "carried", "code", "printed", "audits"),
    [
        param("3.15.2\n", (), 0, "", [], id="the-pin-is-the-newest"),
        param(
            "3.15.3\n",
            ({**advisory(), "version": "3.15.3"},),
            0,
            "",
            [["mise", "audit", "--json", "--cd", "/", "python@3.15.3"]],
            id = "the-newest-still-carries-it"
        ),
        param(
            "3.15.3\n",
            (),
            1,
            (
                "CVE-2026-0001 no longer affects python 3.15.3, so delete "
                "GHSA-0000-0000-0001 from AUDIT_IGNORE in .mise/config.toml and "
                "lift python 3.15.2 to 3.15.3\n"
            ),
            [["mise", "audit", "--json", "--cd", "/", "python@3.15.3"]],
            id = "the-newest-no-longer-carries-it"
        ),
        param(
            "3.15.3\n",
            ({**advisory(), "id": "CVE-2026-0002", "version": "3.15.3"},),
            1,
            (
                "CVE-2026-0001 no longer affects python 3.15.3, so delete "
                "GHSA-0000-0000-0001 from AUDIT_IGNORE in .mise/config.toml and "
                "lift python 3.15.2 to 3.15.3\n"
            ),
            [["mise", "audit", "--json", "--cd", "/", "python@3.15.3"]],
            id = "the-newest-carries-another-advisory"
        )
    ]
)
def test_an_ignored_advisory_fails_once_the_newest_release_of_its_line_drops_it(
    audited : Callable[..., tuple[int | str, str]],
    audits  : list[list[str]],
    carried : tuple[dict[str, object], ...],
    code    : int,
    fp      : FakeProcess,
    newest  : str,
    printed : str
):
    """
    Pins that the task looks up the newest release of the line, the first
    two parts, of the pin an ignored advisory naming no fix affects, and
    passes the advisory only while that release is the pin or its audit
    still reports it, failing otherwise on a line naming the release to
    lift to.
    """
    assert audited(
        advisory(),
        carried = carried,
        ignored = "GHSA-0000-0000-0001",
        newest  = newest
    ) == (code, printed)
    assert list(fp.calls)[1:] == [["mise", "latest", "python@3.15"], *audits]


def test_an_unchecked_tool_fails_the_task_naming_its_version(
    audited: Callable[..., tuple[int | str, str]]
):
    """
    Pins that the task exits 1 on a tool the report lists as unchecked,
    printing the tool and its version, though the report holds no advisory.
    """
    assert audited(unchecked=[{"tool": "node", "version": "26.13.1"}]) == (
        1, "node 26.13.1 is unchecked: no advisory was looked up\n"
    )


def test_each_advisory_in_one_report_is_judged_on_its_own(
    audited: Callable[..., tuple[int | str, str]]
):
    """
    Pins that the task prints each advisory `AUDIT_IGNORE` leaves out where
    the report also holds one the list passes, and exits 1 whatever their
    order and number.
    """
    unlisted = {
        **advisory(),
        "id"      : "CVE-2026-0002",
        "tool"    : "node",
        "version" : "26.13.1",
        "aliases" : []
    }

    assert audited(
        unlisted,
        {**unlisted, "id": "CVE-2026-0003"},
        advisory(),
        ignored = "CVE-2026-0001"
    ) == (
        1,
        "CVE-2026-0002 affects node 26.13.1: A stand-in advisory\n"
        "CVE-2026-0003 affects node 26.13.1: A stand-in advisory\n"
    )


@mark.parametrize("tool, version", [("node", "3.15.3"), ("python", "3.15.2")])
def test_an_advisory_id_alone_cannot_confirm_the_newest_release(
    audited : Callable,
    tool    : str,
    version : str
):
    """
    Rejects the right advisory against the wrong tool or release.
    """
    assert audited(
        advisory(),
        ignored = "CVE-2026-0001",
        newest  = "3.15.3",
        carried = (advisory() | {"tool": tool, "version": version},)
    )[0] != 0


def test_each_unchecked_tool_prints_after_the_advisories(
    audited: Callable[..., tuple[int | str, str]]
):
    """
    Pins that the task prints each advisory before each unchecked tool where
    the report holds both, one line per tool in the report's order.
    """
    assert audited(
        advisory(),
        unchecked = [
            {"tool": "node", "version": "26.13.1"},
            {"tool": "uv", "version": "0.13.8"}
        ]
    ) == (
        1,
        "CVE-2026-0001 affects python 3.15.2: A stand-in advisory\n"
        "node 26.13.1 is unchecked: no advisory was looked up\n"
        "uv 0.13.8 is unchecked: no advisory was looked up\n"
    )


def test_failed_latest_with_output_cannot_clear_an_advisory(
    audited : Callable,
    fp      : FakeProcess
):
    """
    Refuses a version printed by a failing lookup.
    """
    fp.register(["mise", "latest", fp.any()], returncode=1, stdout="3.15.2")
    assert audited(advisory(), ignored="CVE-2026-0001")[0] != 0


def test_hk_covers_every_locked_platform_on_one_release(pytestconfig: Config):
    """
    Requires Cargo for Intel Macs and a published binary everywhere else.
    """
    root    = pytestconfig.rootpath
    tools   = loads((root / ".mise/config.toml").read_text())["tools"]
    locked  = loads((root / ".mise/mise.lock").read_text())["tools"]
    version = tools["hk"]["version"]
    assert tools["cargo:hk"] == {"version": version, "os": ["macos/x64"]}
    assert set(tools["hk"]["os"]) == {"linux", "macos/arm64", "windows"}
    assert locked["cargo:hk"][0]["version"] == locked["hk"][0]["version"] == version
    platforms = {key for key in locked["taplo"][0] if key.startswith("platforms.")}
    binaries  = {key for key in locked["hk"][0] if key.startswith("platforms.")}
    assert platforms - binaries == {
        "platforms.macos-x64", "platforms.macos-x64-baseline"
    }
    assert (root / "hk.pkl").read_text().count(f"/v{version}/hk@{version}#/") == 2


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
        "bun --no-orphans install --config=.mise/bunfig.toml --lockfile-only"
    ]


def test_the_audit_reads_only_the_tools_the_project_pins(
    audited : Callable[..., tuple[int | str, str]],
    fp      : FakeProcess
):
    """
    Pins that the task names each tool `[tools]` in `.mise/config.toml` pins
    to `mise audit`, so a tool a global mise config adds stays out of the
    report, and passes where the audit reports no advisory.
    """
    assert audited() == (0, "")
    assert list(fp.calls) == [["mise", "audit", "--json", "node", "python"]]


@mark.parametrize(
    "answer,code",
    [
        ("invalid", 0),
        ("{}", 0),
        ('{"vulnerabilities": {}, "unchecked": []}', 0),
        ('{"vulnerabilities": [], "unchecked": null}', 0),
        ('{"vulnerabilities": [{}], "unchecked": []}', 1),
        ('{"vulnerabilities": [], "unchecked": []}', 1),
        (dumps({"vulnerabilities": [advisory()], "unchecked": []}), 2),
        (dumps({"vulnerabilities": [{**advisory(), "fixed": ""}], "unchecked": []}), 1)
    ]
)
def test_a_malformed_or_failed_audit_never_passes(
    answer  : str,
    audited : Callable,
    code    : int,
    fp      : FakeProcess
):
    """
    Rejects unusable reports and lookup failures even with a listed finding.
    """
    fp.register(["mise", "audit", fp.any()], returncode=code, stdout=answer)
    assert audited(ignored="CVE-2026-0001")[0] != 0


def test_the_audit_reads_past_a_reader_s_logging_settings(
    audited     : Callable[..., tuple[int | str, str]],
    fp          : FakeProcess,
    monkeypatch : MonkeyPatch
):
    """
    Pins that the task sets `MISE_QUIET` and `MISE_VERBOSE` for `mise
    audit`, so a reader's debug logging puts no line on the standard error
    the task reads an error from.
    """
    monkeypatch.setenv("MISE_VERBOSE", "1")

    process = fp.register(
        ["mise", "audit", fp.any()],
        stdout = dumps({"unchecked": [], "vulnerabilities": []})
    )

    assert audited() == (0, "")
    assert process.first_call.kwargs["env"].items() >= {
        "MISE_QUIET"   : "1",
        "MISE_VERBOSE" : "0"
    }.items()
