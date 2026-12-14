"""
Pins which tasks declare `sources`, so mise skips a run whose files are
unchanged since the last pass, meaning that each test, check, and build task
the freshness covers declares them, and that no task whose result rests on
more than the tree does, which would let a skip hide a change that no file
records.

Each case reads the header of a task file, never starting mise or the task.
"""

from pytest import Config, mark
from re     import MULTILINE, search

SOURCED = [
    "gha/lint",
    "lock/check",
    "py/coverage",
    "py/lint",
    "py/snapshots",
    "py/split",
    "py/test",
    "site/coverage",
    "site/cruft",
    "site/draw",
    "site/links",
    "site/lint",
    "site/press",
    "site/proof",
    "site/test",
    "site/typecheck"
]

SOURCELESS = [
    "docs/write",
    "gha/cut.py",
    "gha/prune.py",
    "lock/advisories.py",
    "lock/sync",
    "py/affected",
    "py/format",
    "repo/attach.py",
    "repo/audit.py",
    "repo/bump",
    "repo/ci",
    "repo/labels.py",
    "repo/lift.py",
    "repo/rulesets.py",
    "repo/skim",
    "site/affected"
]


def declares(pytestconfig: Config, task: str) -> bool:
    """
    Tells whether the file of `task`, its path under `.mise/tasks/`, opens on
    a header declaring `sources`.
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


@mark.parametrize("task", SOURCELESS)
def test_task_declares_no_sources(pytestconfig: Config, task: str):
    """
    Pins that a task rewriting the files it reads, reading the network or
    GitHub, printing a finding that does not fail it, or selecting by the
    merge base with `main` declares none, so each run reads the state it
    depends on.
    """
    assert not declares(pytestconfig, task)
