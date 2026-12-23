"""
Pins the arguments each `py` task hands the program it runs, meaning the
output format `py:lint` chooses for the shell it runs in, the coverage
flags `py:coverage` and `py:split` pass pytest, the plugin `py:snapshots`
loads, the flags and test modules `py:affected` hands pytest for the files
a branch changes, each further argument forwarded after the flags and ahead
of the operands, and the folders `py:lint` and `py:format` name as the
formatter's operands, beside the verdict `py:combine` reaches from the parts
it combines and the unused snapshots syrupy still fails on once the plugin
`py:snapshots` loads skips every test.

`py:combine`'s cases import its script through `load_task`. The stand-in
under `fixtures/` answers for `prose` and `pytest`, printing each argument
it receives on a line of its own, so no task case starts either program,
whereas the plugin's cases start pytest in an interpreter of their own over
a module written under `tmp_path`.
"""

from collections.abc    import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from coverage           import CoverageData
from json               import loads
from os                 import pathsep
from pathlib            import Path
from pytest             import CaptureFixture, Config, MonkeyPatch, fixture, mark, param
from shutil             import copyfile
from subprocess         import CompletedProcess, run
from sys                import executable
from types              import ModuleType

BASE = {
    ".mise/bin/pytest"                : "",
    ".mise/tasks/py/test"             : "",
    "src/squirtl/agent/memory.py"     : "",
    "src/squirtl/docs/references.bib" : "@misc{sutton2018}\n",
    "tests/py/agent/conftest.py"      : '"docs/notes/readme.md"\n',
    "tests/py/agent/fixtures/memory/a.txt" : "",
    "tests/py/agent/memory.py"             : "",
    "tests/py/common/agents.py"            : '"docs/notes/license.md"\n',
    "tests/py/conftest.py"                 : '"docs/notes/setup.md"\n',
    "tests/py/repo/checks.py"              :
        '"src/squirtl/docs/references.bib"\n"src/squirtl/agent/layout.toml"\n',
    "tests/py/tasks/bin.py"                : "",
    "tests/py/tasks/py.py"                 : ""
}


@fixture
def branch(
    checkout : Callable[[Mapping[str, str]], None],
    clone    : Path,
    git      : Callable[..., None]
) -> Callable[[bool, str], None]:
    """
    Builds a checkout whose `origin/main` holds each file `BASE` lists, and
    a function that changes one file on the branch past it, committed or
    left in the working tree.
    """
    def change(committed: bool, path: str):
        """
        Appends a line to the file at `path`, writing it where `BASE` holds
        none, and commits it where `committed` is set.
        """
        checkout({path: BASE.get(path, "") + "changed\n"})

        if committed:
            git("add", "--all")
            git("commit", "--message", "Change")

    checkout(BASE)
    git("add", "--all")
    git("commit", "--message", "Base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")

    return change


def pytest_in(
    pytestconfig : Config,
    root         : Path,
    *args        : str
) -> CompletedProcess[str]:
    """
    Runs pytest with `args` in an interpreter of its own over the module
    folder `root`, whose bare `env` drops `PYTEST_XDIST_WORKER`, under which
    syrupy skips its report.
    """
    return run(
        [executable, "-m", "pytest", *args, "--rootdir", str(root)],
        capture_output = True,
        cwd            = root,
        env            = {"PYTHONPATH": str(pytestconfig.rootpath / "tests/py")},
        text           = True
    )


@fixture(autouse=True)
def stand_in(install_stand_ins: Callable[..., Path]):
    """
    Puts the stand-in ahead of the real `prose` and `pytest` on the path for
    every case.
    """
    install_stand_ins("echo.sh", "prose", "pytest")


@mark.parametrize(
    ("task", "shell", "argv"),
    [
        param(
            "coverage",
            {},
            [
                "--cov", "--cov-report", "html", "--cov-report",
                "json", "--cov-report", "term", "--diff"
            ],
            id = "coverage"
        ),
        param(
            "format",
            {},
            ["format", "--diff", ".mise/tasks", "src", "tests/py"],
            id = "format"
        ),
        param(
            "lint",
            {},
            [
                "check", "--output-format", "text", "--diff",
                ".mise/tasks", "src", "tests/py"
            ],
            id = "lint-local"
        ),
        param(
            "lint",
            {"GITHUB_ACTIONS": "true"},
            [
                "check", "--output-format", "github", "--diff",
                ".mise/tasks", "src", "tests/py"
            ],
            id = "lint-actions"
        ),
        param("snapshots", {}, ["-p", "common.skipped", "--diff"], id="snapshots"),
        param(
            "split",
            {},
            ["--cov", "--cov-fail-under=0", "--cov-report=", "--diff"],
            id = "split"
        ),
        param("test", {}, ["--diff"], id="test")
    ],
    indirect = ["shell"]
)
def test_each_task_hands_its_program_its_flags_and_arguments(
    argv    : list[str],
    printed : Callable[..., list[str]],
    shell   : dict[str, str],
    task    : str
):
    """
    Pins the argument list each `py` task hands its program, with `py:lint`
    asking the formatter for annotations under GitHub Actions and for text
    elsewhere, and every task forwarding `--diff` after its own flags and
    ahead of any folders the formatter reads.
    """
    assert printed(f"py/{task}", "--diff") == argv


@mark.parametrize("committed", [False, True], ids=["uncommitted", "committed"])
@mark.parametrize(
    ("path", "modules"),
    [
        param(".mise/bin/pytest", ["tests/py/tasks/bin.py"], id="wrapper"),
        param(".mise/tasks/py/lint", ["tests/py/tasks/py.py"], id="task"),
        param("pyproject.toml", ["tests/py"], id="manifest"),
        param(
            "src/squirtl/docs/references.bib",
            ["tests/py/repo/checks.py"],
            id = "named"
        ),
        param(
            "src/squirtl/agent/layout.toml",
            ["tests/py/agent", "tests/py/repo/checks.py"],
            id = "package-file"
        ),
        param("docs/notes/readme.md", ["tests/py/agent"], id="conftest-named"),
        param("docs/notes/setup.md", ["tests/py"], id="root-conftest-named"),
        param("docs/notes/license.md", ["tests/py"], id="helper-named"),
        param(
            "tests/py/agent/fixtures/memory/a.txt",
            ["tests/py/agent/memory.py"],
            id = "snapshot"
        ),
        param("tests/py/agent/conftest.py", ["tests/py/agent"], id="conftest"),
        param("tests/py/agent/memory.py", [], id="test")
    ]
)
def test_affected_runs_the_modules_reaching_a_file_testmon_does_not_follow(
    branch    : Callable[[bool, str], None],
    committed : bool,
    modules   : list[str],
    path      : str,
    printed   : Callable[..., list[str]]
):
    """
    Pins the test modules and folders `py:affected` hands pytest for one
    file changed since the merge base with `origin/main`, whether committed,
    modified, or untracked, after the arguments it forwards. A manifest, a
    fixture file, a task, the `conftest.py` of a subfolder, or a file a test
    module, helper, or conftest names reaches them by path, while any other
    Python file reaches none, since `pytest-testmon` selects its tests by
    the lines they ran.
    """
    branch(committed, path)

    if modules == ["tests/py"]:
        assert printed("py/affected", "--diff") == ["--diff"]
        return

    assert printed("py/affected", "--diff") == [
        "--testmon-noselect",
        *(["--diff", *modules] if modules else []),
        "--testmon-forceselect", "--testmon-nocollect", "--diff"
    ]


def stand_in_pytest(body: str, monkeypatch: MonkeyPatch, tmp_path: Path):
    """
    Puts a `pytest` running the shell `body` ahead of the echo stand-in on
    the path.
    """
    folder = tmp_path / "stand-in"
    script = folder / "pytest"

    folder.mkdir()
    script.write_text(
        f"""#!/bin/sh
if [ "$1" = --testmon-noselect ]; then
  echo baseline > "$TESTMON_DATAFILE"
fi
{body}
"""
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder), prepend=pathsep)


def test_affected_fails_where_the_modules_it_names_fail(
    branch       : Callable[[bool, str], None],
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    tmp_path     : Path
):
    """
    Pins that `py:affected` exits nonzero where the run of the test modules
    reaching a changed file fails, though the run `pytest-testmon` selects
    passes.
    """
    stand_in_pytest(
        body        = 'case "$*" in *--testmon*) ;; *) exit 1 ;; esac',
        monkeypatch = monkeypatch,
        tmp_path    = tmp_path
    )
    branch(False, "docs/notes/readme.md")

    assert run(
        [pytestconfig.rootpath / ".mise/tasks/py/affected"],
        capture_output = True,
        text           = True
    ).returncode == 1


def test_affected_hands_pytest_no_module_the_branch_deleted(
    branch  : Callable[[bool, str], None],
    git     : Callable[..., None],
    printed : Callable[..., list[str]]
):
    """
    Pins that `py:affected` hands pytest no test module the branch deleted,
    since pytest fails on a path that no longer exists.
    """
    git("rm", "--quiet", "tests/py/tasks/bin.py")
    git("commit", "--message", "Delete")

    assert "tests/py/tasks/bin.py" not in printed("py/affected")


def test_affected_reaches_the_modules_naming_the_old_path_of_a_renamed_file(
    branch  : Callable[[bool, str], None],
    git     : Callable[..., None],
    printed : Callable[..., list[str]]
):
    """
    Pins that `py:affected` reads a committed rename as both of its paths,
    running the test module naming the path the file moved from.
    """
    git("mv", "src/squirtl/docs/references.bib", "src/squirtl/docs/sources.bib")
    git("commit", "--message", "Rename")

    assert "tests/py/repo/checks.py" in printed("py/affected")


def test_affected_reads_each_changed_file_past_one_no_test_module_names(
    branch  : Callable[[bool, str], None],
    printed : Callable[..., list[str]]
):
    """
    Pins that `py:affected` keeps reading the changed files past one no test
    module names, running the module the file after it reaches.
    """
    branch(True, "docs/glossary.md")
    branch(True, "src/squirtl/docs/references.bib")

    assert printed("py/affected") == [
        "--testmon-noselect", "tests/py/repo/checks.py",
        "--testmon-forceselect", "--testmon-nocollect"
    ]


def test_affected_reads_no_file_main_changed_past_the_merge_base(
    branch  : Callable[[bool, str], None],
    git     : Callable[..., None],
    printed : Callable[..., list[str]]
):
    """
    Pins that `py:affected` diffs the branch against its merge base with
    `origin/main` rather than its tip, so a file `main` changed after the
    branch left it reaches no test module.
    """
    git("switch", "--create", "next")
    branch(True, "src/squirtl/docs/references.bib")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("switch", "-")

    assert printed("py/affected") == [
        "--testmon-noselect", "--testmon-forceselect", "--testmon-nocollect"
    ]


def test_affected_records_each_merge_base_once(
    branch  : Callable[[bool, str], None],
    git     : Callable[..., None],
    printed : Callable[..., list[str]]
):
    """
    Pins that `py:affected` records the suite at the merge base on the first
    run, and again only after the merge base moves, since the later runs
    select against the database that run kept.
    """
    branch(True, "src/squirtl/docs/references.bib")
    recorded = [
        "--testmon-noselect" in printed("py/affected"),
        "--testmon-noselect" in printed("py/affected")
    ]
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    recorded.append("--testmon-noselect" in printed("py/affected"))

    assert recorded == [True, False, True]


def test_affected_records_the_merge_base_into_the_database_it_selects_from(
    branch      : Callable[[bool, str], None],
    clone       : Path,
    monkeypatch : MonkeyPatch,
    printed     : Callable[..., list[str]],
    tmp_path    : Path
):
    """
    Pins that `py:affected` records the export of the merge base, whose
    `src/` leads the import path, then selects from a private copy of the
    completed baseline in the checkout's `.cache/testmon/` directory.
    """
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.delenv("TESTMON_DATAFILE", raising=False)
    stand_in_pytest(
        body = 'printf \'%s\\n\' "$1" "$TESTMON_DATAFILE" "$PYTHONPATH" '
        '"$(tail -n 1 src/squirtl/docs/references.bib)"',
        monkeypatch = monkeypatch,
        tmp_path    = tmp_path
    )
    branch(True, "src/squirtl/docs/references.bib")
    cache = clone / ".cache/testmon"

    lines = printed("py/affected")
    record, modules, selected = lines[:4], lines[4:8], lines[8:]

    assert record[0] == "--testmon-noselect"
    assert Path(record[1]).parent.parent == cache
    assert record[2].endswith("/src")
    assert record[2] != str(clone / "src")
    assert record[3] == "@misc{sutton2018}"
    assert modules == ["tests/py/repo/checks.py", "", "", "changed"]
    assert selected == [
        "--testmon-forceselect",
        str(Path(record[1]).with_name("data")),
        "", "changed"
    ]
    assert not Path(record[1]).parent.exists()
    baseline, = cache.iterdir()
    assert baseline.read_text() == "baseline\n"


def test_affected_reports_a_selection_testmon_leaves_empty(
    branch      : Callable[[bool, str], None],
    monkeypatch : MonkeyPatch,
    printed     : Callable[..., list[str]],
    tmp_path    : Path
):
    """
    Pins that `py:affected` exits 0 with a line naming the merge base where
    `pytest-testmon` selects no test, which pytest reports as exit status 5.
    """
    stand_in_pytest(
        body = "printf '%s\\n' \"$@\"\n"
        'case "$*" in *--testmon-forceselect*) exit 5 ;; esac',
        monkeypatch = monkeypatch,
        tmp_path    = tmp_path
    )
    branch(False, "docs/glossary.md")

    assert printed("py/affected")[-1].startswith("No test runs a line changed since ")


@mark.parametrize("failure", ["--testmon-noselect", "--testmon-forceselect"])
def test_selection_failure_runs_the_full_suite_and_reports_it(
    branch       : Callable,
    failure      : str,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    tmp_path     : Path
):
    """
    Rejects a failed recording or selection and returns the full suite's
    status.
    """
    branch(False, "docs/glossary.md")
    stand_in_pytest(
        body = f"""case "$1" in
  {failure}) exit 3 ;;
  --testmon-noselect) exit 0 ;;
  *) echo "$@"; exit 1 ;;
esac""",
        monkeypatch = monkeypatch,
        tmp_path    = tmp_path
    )
    result = run(
        [pytestconfig.rootpath / ".mise/tasks/py/affected", "--diff"],
        capture_output = True,
        text           = True
    )
    assert "full Python suite" in result.stderr
    assert (result.returncode, result.stdout) == (1, "--diff\n")


def test_combine_requires_exactly_the_expected_shards_before_reporting(
    load_task : Callable,
    tmp_path  : Path
):
    """
    A local coverage file cannot fill in for a missing shard in CI.
    """
    combine = load_task(".mise/tasks/py/combine.py").combine
    parts   = tmp_path / "parts"
    assert combine(parts, 3) == 1
    for group in (1, 3, 4):
        folder = parts / f"coverage-data-{group}"
        folder.mkdir(parents=True)
        (folder / "data").touch()
    assert combine(parts, 3) == 1


def test_combine_stops_on_a_part_it_cannot_read(
    load_task   : Callable[[str], ModuleType],
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that `py:combine` returns the failing status of the combine and
    writes no report where the one part it finds is a folder rather than
    a data file, even though a data file covering every line sits where a
    report would read.
    """
    source = tmp_path / "module.py"

    monkeypatch.chdir(tmp_path)
    source.write_text("a = 1\n")
    (tmp_path / "parts/1/data").mkdir(parents=True)

    recorded = CoverageData()
    recorded.add_lines({str(source): [1]})
    recorded.write()

    assert load_task(".mise/tasks/py/combine.py").combine(tmp_path / "parts") == 1
    assert not (tmp_path / "htmlcov").exists()


def test_concurrent_selectors_receive_independent_copies(
    branch       : Callable,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    tmp_path     : Path
):
    """
    Verifies distinct writable data files and an unchanged published
    baseline.
    """
    branch(False, "docs/glossary.md")
    stand_in_pytest(
        body = """if [ "$1" = --testmon-forceselect ]; then
  echo "$TESTMON_DATAFILE"
  echo changed > "$TESTMON_DATAFILE"
fi""",
        monkeypatch = monkeypatch,
        tmp_path    = tmp_path
    )
    task = pytestconfig.rootpath / ".mise/tasks/py/affected"
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = list(
            pool.map(
                lambda _: run(
                    [task],
                    capture_output = True,
                    check          = True,
                    text           = True
                ).stdout,
                range(2)
            )
        )
    assert len(set(runs)) == 2
    baseline, = (tmp_path / ".cache/testmon").iterdir()
    assert baseline.read_text() == "baseline\n"


@mark.parametrize(
    ("files", "status", "percent"),
    [
        param(
            {
                "parts/coverage-data-1/data" : [1, 2],
                "parts/coverage-data-2/data" : [3, 4]
            },
            0,
            100,
            id = "combined"
        ),
        param(
            {"parts/coverage-data-1/data": [1, 2], "parts/coverage-data-2/data": [3]},
            2,
            75,
            id = "below"
        ),
        param({"data": [1, 2, 3, 4]}, 0, 100, id="local")
    ]
)
def test_combine_reports_the_combined_data_and_gates_its_total(
    capsys       : CaptureFixture[str],
    files        : dict[str, list[int]],
    load_task    : Callable[[str], ModuleType],
    monkeypatch  : MonkeyPatch,
    percent      : int,
    pytestconfig : Config,
    status       : int,
    tmp_path     : Path
):
    """
    Pins that `py:combine` combines every machine's data file under
    `.cache/coverage/parts/` before it writes the HTML report, the JSON
    report, and the terminal table and gates the total, so the lines each
    machine ran add up, exits 2 where the combined total falls below the
    `fail_under` that `pyproject.toml` sets, and reports on the data file a
    local run wrote where no part exists.
    """
    source = tmp_path / "src/squirtl/module.py"
    data   = tmp_path / ".cache/coverage"

    monkeypatch.chdir(tmp_path)
    source.parent.mkdir(parents=True)
    source.write_text("a = 1\nb = 2\nc = 3\nd = 4\n")
    copyfile(pytestconfig.rootpath / "pyproject.toml", tmp_path / "pyproject.toml")

    for name, lines in files.items():
        (data / name).parent.mkdir(exist_ok=True, parents=True)
        recorded = CoverageData(basename=str(data / name))
        recorded.add_arcs({str(source): [(-1, line) for line in lines]})
        recorded.write()

    combine = load_task(".mise/tasks/py/combine.py").combine
    assert combine(data / "parts", None if "data" in files else 2) == status
    assert (data / "html/index.html").is_file()
    assert "TOTAL" in capsys.readouterr().out
    assert loads(
        (data / "coverage.json").read_text()
    )["totals"]["percent_covered"] == percent


@mark.parametrize(
    ("snapshots", "returncode"),
    [
        param(["test_kept"], 0, id="borne"),
        param(["test_gone", "test_kept"], 1, id="unborne")
    ]
)
def test_snapshots_fails_on_a_snapshot_no_collected_test_bears(
    pytestconfig : Config,
    returncode   : int,
    snapshots    : list[str],
    tmp_path     : Path
):
    """
    Pins that the plugin `py:snapshots` loads skips every collected test
    while syrupy still fails the run on a snapshot whose name no collected
    test bears, and keeps the snapshot of a test it skipped.
    """
    fixtures = tmp_path / "fixtures/test_sample"

    fixtures.mkdir(parents=True)
    (tmp_path / "test_sample.py").write_text(
        "def test_kept(snapshot):\n    assert snapshot == 'kept'\n"
    )

    for name in snapshots:
        (fixtures / f"{name}.txt").write_text("kept")

    finished = pytest_in(
        pytestconfig,
        tmp_path,
        "-p",
        "common.skipped",
        "--snapshot-default-extension=common.snapshots.PlainFile",
        "--snapshot-dirname=fixtures"
    )

    assert (finished.returncode, "1 skipped" in finished.stdout) == (returncode, True)


@mark.parametrize(
    ("plugins", "returncode", "source"),
    [
        param([], 0, "def test_kept():\n    pass\n", id="passed"),
        param(
            [],
            1,
            "from pytest import skip\n\n\ndef test_gone():\n    skip('later')\n",
            id = "skipped"
        ),
        param(
            [],
            1,
            "from pytest import mark\n\n\n@mark.skip\ndef test_gone():\n    pass\n",
            id = "marked"
        ),
        param(
            [],
            2,
            "from pytest import skip\n\nskip('later', allow_module_level=True)\n",
            id = "module"
        ),
        param(
            ["-p", "common.skipped"],
            2,
            "from pytest import skip\n\nskip('later', allow_module_level=True)\n",
            id = "snapshots-module"
        ),
        param(
            [],
            0,
            (
                "from pytest import mark\n\n\n@mark.xfail\ndef test_gone():\n"
                "    raise ValueError\n"
            ),
            id = "expected"
        ),
        param(
            ["-p", "common.skipped"],
            0,
            "def test_kept():\n    pass\n",
            id = "snapshots"
        )
    ]
)
def test_unskipped_fails_each_skip_but_the_snapshots_task_and_an_expected_failure(
    plugins      : list[str],
    pytestconfig : Config,
    returncode   : int,
    source       : str,
    tmp_path     : Path
):
    """
    Pins that the plugin `pyproject.toml` loads fails a test that skips,
    a marked one, and a module that skips at collection, so no passing run
    prints a skip for a later run to hide, while it fails neither a test
    expected to fail nor a collected test skipped by `py:snapshots`.
    """
    (tmp_path / "test_sample.py").write_text(source)

    finished = pytest_in(pytestconfig, tmp_path, "-p", "common.unskipped", *plugins)

    assert finished.returncode == returncode
