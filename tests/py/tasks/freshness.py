"""
Pins which tasks declare `sources`, so mise skips a run whose files are
unchanged since the last pass, meaning that each test, check, and build task
the freshness covers declares them, and that no task whose result rests on
more than the tree does, which would let a skip hide a change that no file
records.

Each case reads the header of a task file, never starting mise or the task.
"""

from collections.abc import Callable
from pytest          import Config, mark, param
from re              import MULTILINE, search
from tomllib         import loads

SOURCED = [
    "gha/lint", "lock/check", "py/coverage", "py/lint", "py/snapshots", "py/split",
    "py/test", "site/coverage", "site/cruft", "site/draw", "site/links",
    "site/lint", "site/press", "site/proof", "site/test", "site/typecheck"
]

SOURCELESS = [
    "docs/write", "gha/brief.py", "gha/cut.py", "gha/prune.py", "lock/advisories.py",
    "lock/sync", "py/affected", "py/combine.py", "py/format",
    "py/reach.py", "repo/attach.py", "repo/audit.py", "repo/bump",
    "repo/ci", "repo/labels.py", "repo/lift.py", "repo/rulesets.py",
    "repo/skim", "site/affected", "site/install", "site/serve"
]


def declares(pytestconfig: Config, task: str) -> bool:
    """
    Tells whether the file of `task`, its path under `.mise/tasks/`, opens
    on a header declaring `sources`.
    """
    header = (pytestconfig.rootpath / ".mise/tasks" / task).read_text()
    return bool(search(r"^# ?MISE sources\s*=", header, MULTILINE))


@mark.parametrize("task", SOURCED)
def test_task_declares_sources(pytestconfig: Config, task: str):
    """
    Pins that each test, check, and build task the freshness covers declares
    the files it reads.
    """
    assert declares(pytestconfig, task)


@mark.parametrize(
    ("task", "paths"),
    [
        param(
            "py/coverage",
            lambda coverage: [
                coverage["json"]["output"],
                coverage["html"]["directory"]
            ],
            id = "coverage"
        ),
        param("py/split", lambda coverage: [coverage["run"]["data_file"]], id="split")
    ]
)
def test_task_outputs_are_where_coverage_writes(
    paths        : Callable[[dict], list[str]],
    pytestconfig : Config,
    task         : str
):
    """
    Pins that the outputs a coverage task declares are the paths
    `pyproject.toml` configures coverage to write, which the header can only
    restate, so a moved report leaves the task's skip stale.
    """
    root   = pytestconfig.rootpath
    lines  = (root / ".mise/tasks" / task).read_text().splitlines()
    header = loads(
        "\n".join(
            line.removeprefix("#MISE") for line in lines if line.startswith("#MISE")
        )
    )
    coverage = loads((root / "pyproject.toml").read_text())["tool"]["coverage"]

    assert header["outputs"] == paths(coverage)


def test_every_task_is_listed_once(pytestconfig: Config):
    """
    Pins that each file under `.mise/tasks/` is in exactly one of the two
    lists, so a task added later takes a ruling on its sources.
    """
    folder = pytestconfig.rootpath / ".mise/tasks"
    files  = {
        str(path.relative_to(folder))
        for path in folder.rglob("*")
        if path.is_file() and path.suffix != ".lock"
    }

    assert sorted(SOURCED + SOURCELESS) == sorted(files)


@mark.parametrize("task", SOURCELESS)
def test_task_declares_no_sources(pytestconfig: Config, task: str):
    """
    Pins that a task rewriting the files it reads, reading the network or
    GitHub, printing a finding that does not fail it, selecting by the merge
    base with `main`, or running until stopped declares none, so each run
    reads the state it depends on.
    """
    assert not declares(pytestconfig, task)
