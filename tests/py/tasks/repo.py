"""
Pins what the `repo` tasks decide from their inputs, covering:

- The commands `repo:labels` and `repo:rulesets` print for the registries
  the checkout ships, and send once the reader confirms them
- The live labels `repo:labels` lists for adding to the registry or
  deleting by hand
- The part of the version `repo:bump` moves, and the version it writes
  into `CITATION.cff`
- The status `repo:audit` exits with for the findings it prints
- The upload `repo:attach` sends for each file the pack wrote, once the
  reader confirms it
- The flags `repo:lift` reads from mise's variables and the status it exits
  with

Each registry case runs its task script in-process from the worktree
root, where the script reads the shipped files, and the `fp` fixture
pytest-subprocess provides answers every `gh` command, so no case reaches
GitHub. Each `repo:bump` case runs the task through the real `mise` from a
placeholder checkout under `tmp_path`, where the stand-in under `fixtures/`
answers for `uv`. The `repo:audit` case hands the task the findings it
prints in place of the audit's own read, and each `repo:lift` case hands the
task a lift that records what it receives, but for the one running the task
through the real `mise`, whose stand-in `uv` prints the variables mise sets.
"""

from collections.abc    import Callable
from importlib.metadata import version
from json               import dumps
from pathlib            import Path
from pytest             import CaptureFixture, Config, MonkeyPatch, fixture, mark, param, raises
from pytest_subprocess  import FakeProcess
from runpy              import run_path
from shlex              import split
from shutil             import copyfile
from subprocess         import CompletedProcess, run
from syrupy.assertion   import SnapshotAssertion

from squirtl.agent.schemas    import Algorithm
from squirtl.releases.schemas import PackedRun, ReleaseManifest
from squirtl.repo.checks      import Audit
from squirtl.repo.lifts       import Lifts
from squirtl.repo.schemas     import Finding, Labels, Severity


@fixture
def bump(
    checkout          : Callable[..., None],
    confine_mise      : Callable[[Path, Path], None],
    install_stand_ins : Callable[..., Path],
    monkeypatch       : MonkeyPatch,
    pytestconfig      : Config,
    tmp_path          : Path
) -> Callable[..., CompletedProcess[str]]:
    """
    Lays out `tmp_path` as a checkout holding an empty `.mise/config.toml`,
    a link to the worktree's `repo:bump` task, and a placeholder
    `CITATION.cff`, and builds a runner of that task through the real `mise`
    from there, which `confine_mise` confines to that checkout.

    The stand-in answers for `uv`, writing each call it receives to the file
    `CALLS` names, printing `ANSWER` where a case sets it, and exiting 1
    where its call matches the shell pattern `FAILING` holds.

    Returns:
        A function taking the arguments to start the task with.
    """
    checkout(
        {
            ".mise/config.toml" : "",
            "CITATION.cff"      : "cff-version     : 1.2.0\nversion         : 0.1.0\n"
        }
    )
    (tmp_path / ".mise/tasks/repo").mkdir(parents=True)
    (tmp_path / ".mise/tasks/repo/bump").symlink_to(
        pytestconfig.rootpath / ".mise/tasks/repo/bump"
    )

    confine_mise(tmp_path, install_stand_ins("stand-in.sh", "uv"))
    monkeypatch.setenv("CALLS", str(tmp_path / "calls"))

    return lambda *arguments: run(
        ["mise", "run", "repo:bump", *arguments],
        capture_output = True,
        text           = True
    )


@fixture
def task(monkeypatch: MonkeyPatch, pytestconfig: Config) -> Callable[[str], int]:
    """
    Builds a runner of the task script `.mise/tasks/repo/<name>.py` from the
    worktree root, which returns the status the script exits with.
    """
    monkeypatch.chdir(pytestconfig.rootpath)

    def start(name: str) -> int:
        """
        Runs the script as its `__main__` block would.
        """
        with raises(SystemExit) as exited:
            run_path(f".mise/tasks/repo/{name}.py", run_name="__main__")

        return exited.value.code

    return start


@mark.parametrize(
    ("name", "listing", "live"),
    [
        param("labels", ["gh", "label", "list", FakeProcess.any()], [], id="labels"),
        param(
            "rulesets",
            [
                "gh", "api", "repos/{owner}/{repo}/rulesets?includes_parents=false",
                FakeProcess.any()
            ],
            [[
                {"id": 7, "name": "main branch protection"},
                {"id": 9, "name": "release tag protection"}
            ]],
            id = "rulesets"
        )
    ]
)
def test_each_task_sends_the_commands_its_snapshot_holds(
    answered : Callable[[str], None],
    capsys   : CaptureFixture[str],
    fp       : FakeProcess,
    listing  : list[str | FakeProcess.any],
    live     : list[list[dict[str, int | str]]],
    name     : str,
    snapshot : SnapshotAssertion,
    task     : Callable[[str], int]
):
    """
    Pins every command each task prints for the shipped registries, where
    GitHub carries no label and carries both rulesets under the names
    their files declare, and that each command a task sends once the reader
    answers `y` is the one it printed.
    """
    fp.register(listing, stdout=dumps(live))
    answered("y\n")
    fp.register(["gh", fp.any()])
    fp.keep_last_process(True)

    assert task(name) == 0
    assert (printed := capsys.readouterr().out) == snapshot
    assert list(fp.calls)[2:] == [
        split(line.partition(" <<< ")[0])
        for line in printed.splitlines()
        if line.startswith("gh ")
    ]


def test_labels_lists_each_live_label_the_registry_leaves_out(
    capsys : CaptureFixture[str],
    fp     : FakeProcess,
    task   : Callable[[str], int]
):
    """
    Pins that `repo:labels` lists a label GitHub carries that the shipped
    registry leaves out, for adding to the registry or deleting by hand, and
    sends nothing and asks nothing where GitHub carries every shipped label
    as the registry declares it.
    """
    fp.register(
        ["gh", "label", "list", fp.any()],
        stdout = dumps(
            [
                *(label.model_dump() for label in Labels.read().labels),
                {"color": "ffffff", "description": "", "name": "wontfix"}
            ]
        )
    )

    assert task("labels") == 0
    assert capsys.readouterr().out == (
        "Left as they are, since no file under .github/ declares them:\n"
        "  the label wontfix\n"
        "GitHub already matches the files under .github/\n"
    )
    assert len(fp.calls) == 1


@mark.parametrize(
    ("reply", "status"),
    [param("y\n", 0, id="y"), param("n\n", 1, id="n")]
)
def test_attach_uploads_each_packed_file_to_the_draft_once_confirmed(
    answered    : Callable[[str], None],
    fp          : FakeProcess,
    monkeypatch : MonkeyPatch,
    reply       : str,
    status      : int,
    task        : Callable[[str], int]
):
    """
    Pins that `repo:attach` packs the runs, then sends one `gh release
    upload --clobber` to the draft of the package's version carrying each
    tar and then the manifest once the reader answers `y`, and sends nothing
    otherwise.
    """
    listing = PackedRun(
        agent      = Algorithm.PPO,
        curriculum = False,
        name       = "a",
        seed       = 1,
        sha256     = "0"
    )
    manifest = ReleaseManifest(
        demonstrations  = (listing.model_copy(update={"name": "b"}),),
        recommended_run = "a",
        runs            = (listing,)
    )
    monkeypatch.setattr(
        ReleaseManifest,
        "pack",
        classmethod(lambda cls: manifest)
    )
    answered(reply)
    fp.register(["gh", "release", "upload", fp.any()])

    assert task("attach") == status
    assert list(fp.calls)[1:] == [
        [
            "gh", "release", "upload",
            version("squirtl"),
            "dist/runs/a.tar.zst", "dist/runs/b.tar.zst",
            "dist/runs/manifest.json", "--clobber"
        ]
    ][: 1 - status]


@mark.parametrize(
    ("severity", "status"),
    [
        param(Severity.ERROR, 1, id="an-error"),
        param(Severity.WARNING, 0, id="a-warning")
    ]
)
def test_audit_exits_with_the_verdict_its_findings_carry(
    capsys      : CaptureFixture[str],
    monkeypatch : MonkeyPatch,
    severity    : Severity,
    status      : int,
    task        : Callable[[str], int]
):
    """
    Pins that `repo:audit` prints each finding the audit reads as an
    annotation and exits 1 where a finding is an error and 0 where every
    finding is a warning.
    """
    finding = Finding(
        file     = Path("pyproject.toml"),
        line     = 3,
        message  = "Diverges",
        severity = severity
    )

    monkeypatch.setattr(
        Audit,
        "read",
        classmethod(lambda cls: cls(findings=(finding,)))
    )

    assert task("audit") == status
    assert capsys.readouterr().out == f"{finding.annotation}\n"


def test_lift_parses_its_flags_under_its_alias_through_the_real_mise(
    checkout          : Callable[..., None],
    confine_mise      : Callable[[Path, Path], None],
    install_stand_ins : Callable[..., Path],
    pytestconfig      : Config,
    tmp_path          : Path
):
    """
    Pins the `#USAGE` block mise parses for the `lift` alias, a repeated
    `--hold` arriving as one spaced value, by reading the variables mise
    hands the stand-in answering for `uv`.
    """
    checkout({".mise/config.toml": ""})
    (tmp_path / ".mise/tasks/repo").mkdir(parents=True)
    (tmp_path / ".mise/tasks/repo/lift.py").symlink_to(
        pytestconfig.rootpath / ".mise/tasks/repo/lift.py"
    )
    confine_mise(tmp_path, install_stand_ins("variables.sh", "uv"))

    assert run(
        ["mise", "run", "lift", "--hold", "python", "--hold", "uv", "--try", "--write"],
        capture_output = True,
        text           = True
    ).stdout.splitlines() == [
        "usage_hold=python uv", "usage_try=true", "usage_write=true"
    ]


def test_taplo_checks_the_mise_lockfile_without_formatting_it(
    clone        : Path,
    pytestconfig : Config
):
    """
    Checks that the repository task accepts a valid lockfile that Taplo
    would reformat.
    """
    (clone / ".mise").mkdir()
    copyfile(pytestconfig.rootpath / ".mise/taplo.toml", clone / ".mise/taplo.toml")
    (clone / ".mise/mise.lock").write_text("a=1\n")
    result = run(
        [pytestconfig.rootpath / ".mise/tasks/repo/toml", ".mise/mise.lock"],
        capture_output = True,
        text           = True
    )
    assert result.returncode == 0


def test_taplo_checks_the_staged_formatting_of_a_literal_path(
    clone        : Path,
    git          : Callable[..., None],
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config
):
    """
    Checks that the repository task checks the formatting of the index copy
    of a path holding glob characters, naming the path in its failure.
    """
    (clone / ".mise").mkdir()
    copyfile(pytestconfig.rootpath / ".mise/taplo.toml", clone / ".mise/taplo.toml")
    (clone / "[t].toml").write_text("abc=7\n")
    git("add", "--all")
    (clone / "[t].toml").write_text("abc = 7\n")
    monkeypatch.setenv("SQUIRTL_TOML_STAGED", "1")
    result = run(
        [pytestconfig.rootpath / ".mise/tasks/repo/toml", "[t].toml"],
        capture_output = True,
        text           = True
    )
    assert result.returncode == 1
    assert "TOML check failed for [t].toml" in result.stderr


def test_taplo_reads_the_mise_lockfile_on_standard_input(
    clone        : Path,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config
):
    """
    Checks that the hook and repository task send Taplo the lockfile
    contents.
    """
    (clone / ".mise").mkdir()
    (clone / ".mise/mise.lock").write_text("invalid = [")
    (clone / ".mise/config.toml").touch()
    taplo = clone / "taplo"
    taplo.write_text('#!/bin/sh\nif [ "$*" = "check -" ]; then cat; exit 1; fi\n')
    taplo.chmod(0o755)
    monkeypatch.setenv("PATH", str(clone), prepend=":")
    result = run(
        [pytestconfig.rootpath / ".mise/tasks/repo/toml"],
        capture_output = True,
        text           = True
    )
    assert result.returncode == 1
    assert result.stdout == "invalid = ["
    hook = (pytestconfig.rootpath / "hk.pkl").read_text()
    assert 'glob = List("**/*.toml", ".mise/mise.lock")' in hook
    assert 'argv = List("./.mise/tasks/repo/toml", "{{files}}")' in hook


@mark.parametrize(
    ("variables", "held", "trying", "writing"),
    [
        param({}, [], False, False, id="no-flag"),
        param({"usage_hold": "python"}, ["python"], False, False, id="one-hold"),
        param(
            {"usage_hold": "python uv"},
            ["python", "uv"],
            False,
            False,
            id = "two-holds"
        ),
        param({"usage_try": "true"}, [], True, False, id="try"),
        param({"usage_write": "true"}, [], False, True, id="write"),
        param(
            {"usage_try": "true", "usage_write": "true"},
            [],
            True,
            True,
            id = "try-and-write"
        )
    ]
)
def test_lift_passes_each_flag_mise_sets_to_the_lift_and_exits_with_its_status(
    held        : list[str],
    monkeypatch : MonkeyPatch,
    task        : Callable[[str], int],
    trying      : bool,
    variables   : dict[str, str],
    writing     : bool
):
    """
    Pins that `repo:lift` reads each flag from the variable mise sets for
    it, a repeated `--hold` arriving as one spaced value, and exits with the
    status the lift returns.
    """
    received = {}

    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    monkeypatch.setattr(Lifts, "read", classmethod(lambda cls: cls(found=())))
    monkeypatch.setattr(
        Lifts,
        "lift",
        lambda self, **flags: received.update(flags) or 7
    )

    assert task("lift") == 7
    assert received == {"held": held, "trying": trying, "writing": writing}


@mark.parametrize(
    ("arguments", "part", "version"),
    [
        param([], "minor", "0.2.0", id="minor-by-default"),
        param(["patch"], "patch", "0.1.1", id="patch")
    ]
)
def test_bump_moves_the_part_its_argument_names(
    arguments   : list[str],
    bump        : Callable[..., CompletedProcess[str]],
    monkeypatch : MonkeyPatch,
    part        : str,
    tmp_path    : Path,
    version     : str
):
    """
    Pins that `repo:bump` hands `uv version` the minor part where it is
    given no argument and the patch part where it is given `patch`, unlocked
    and unsynced so uv rewrites `uv.lock` and leaves `.venv` alone. The
    task then writes the version uv prints onto the `version` line of
    `CITATION.cff`, keeping that line's alignment and leaving `cff-version`
    as it was.
    """
    monkeypatch.setenv("ANSWER", version)

    assert bump(*arguments).returncode == 0
    assert (tmp_path / "calls").read_text(encoding="utf-8") == (
        f"uv version --bump {part} --no-locked --no-sync --short\n"
    )
    assert (tmp_path / "CITATION.cff").read_text(encoding="utf-8") == (
        f"cff-version     : 1.2.0\nversion         : {version}\n"
    )


@mark.parametrize(
    ("arguments", "shell", "reached"),
    [
        param(["major"], {}, False, id="major"),
        param([], {"FAILING": "uv version*"}, True, id="uv-fails")
    ],
    indirect = ["shell"]
)
def test_a_refused_bump_leaves_the_citation_as_it_was(
    arguments : list[str],
    bump      : Callable[..., CompletedProcess[str]],
    reached   : bool,
    shell     : dict[str, str],
    tmp_path  : Path
):
    """
    Pins that `repo:bump` exits nonzero and leaves `CITATION.cff` as it was
    where mise refuses a part other than `minor` or `patch` before calling
    uv, and where `uv version` fails.
    """
    citation = (tmp_path / "CITATION.cff").read_text(encoding="utf-8")

    assert bump(*arguments).returncode != 0
    assert (tmp_path / "calls").exists() is reached
    assert (tmp_path / "CITATION.cff").read_text(encoding="utf-8") == citation
