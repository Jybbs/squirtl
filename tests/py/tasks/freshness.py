"""
Pins which tasks declare `sources`, so mise skips a run whose files are
unchanged since the last pass, meaning that each test, check, and build task
the freshness covers declares them, and that no task whose result rests on
more than the tree does, which would let a skip hide a change that no file
records.

Each case reads the header of a task file, never starting mise or the task.
"""

from collections.abc import Callable
from pathlib         import PurePath
from pytest          import Config, mark, param
from re              import MULTILINE, search
from tomllib         import loads

PYTEST_TASKS = ["py/coverage", "py/snapshots", "py/split", "py/test"]
SITE_PATHS   = [
    "bun.lock", "docs/pages/index.md", "package.json",
    "pyproject.toml", "tests/site/clock.test.ts", "vite.config.ts",
    "vitest.config.mjs", "web/.vitepress/lib/rendered/theme.css", "web/bun.lock",
    "web/package.json", "web/pyproject.toml"
]
SITE_TASKS = ["site/coverage", "site/test"]
SOURCELESS = [
    "docs/write", "gha/brief.py", "gha/cut.py", "gha/prune.py", "gha/paths.py",
    "gha/reuse.py", "repo/toml", "lock/advisories.py", "lock/check", "lock/sync",
    "py/affected", "py/combine.py", "py/format", "repo/attach.py", "repo/audit.py",
    "repo/bump", "repo/ci", "repo/labels.py", "repo/lift.py", "repo/rulesets.py",
    "repo/skim", "site/affected", "site/cruft", "site/serve"
]
SUITE_PATHS = [
    ".github/workflows/ci.yml", ".mise/tasks/py/test", "docs/pages/index.md",
    "pyproject.toml", "src/squirtl/cli/__init__.py",
    "tests/py/common/agents.py", "uv.lock"
]
SOURCED = [
    "gha/lint", "py/lint",
    *PYTEST_TASKS,
    *SITE_TASKS,
    "site/draw", "site/install", "site/links", "site/lint",
    "site/press", "site/proof", "site/typecheck"
]


def coverage_config(pytestconfig: Config) -> dict:
    """
    Reads the `[tool.coverage]` table of `pyproject.toml`.
    """
    manifest = (pytestconfig.rootpath / "pyproject.toml").read_text()
    return loads(manifest)["tool"]["coverage"]


def declares(pytestconfig: Config, task: str) -> bool:
    """
    Tells whether the file of `task`, its path under `.mise/tasks/`, opens
    on a header declaring `sources`.
    """
    header = (pytestconfig.rootpath / ".mise/tasks" / task).read_text()
    return bool(search(r"^# ?MISE sources\s*=", header, MULTILINE))


def header(pytestconfig: Config, task: str) -> dict:
    """
    Parses the `#MISE` lines opening the file of `task`, its path under
    `.mise/tasks/`, as the TOML table mise reads them as.
    """
    lines = (pytestconfig.rootpath / ".mise/tasks" / task).read_text().splitlines()
    return loads(
        "\n".join(
            line.removeprefix("#MISE") for line in lines if line.startswith("#MISE")
        )
    )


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
                coverage["run"]["data_file"],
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
    assert header(pytestconfig, task)["outputs"] == paths(coverage_config(pytestconfig))


def test_every_run_loads_the_unskipped_plugin(pytestconfig: Config):
    """
    Pins that `pyproject.toml` loads the plugin that fails each skip on
    every run, so no passing run prints a skip a later run would hide.
    """
    assert pytestconfig.pluginmanager.has_plugin("common.unskipped")


@mark.parametrize(
    ("task", "path"),
    [
        param(task, path, id=f"{task}-{path}")
        for task in PYTEST_TASKS
        for path in SUITE_PATHS
    ] + [
        param(task, path, id=f"{task}-{path}")
        for task in SITE_TASKS
        for path in SITE_PATHS
    ] + [
        param("site/install", ".mise/bunfig.toml", id="bun-settings"),
        param("site/typecheck", ".gitignore", id="ignored"),
        param("site/typecheck", "Card.vue", id="component"),
        param("site/typecheck", "web/Card.vue", id="nested-component"),
        param("site/lint", "docs/.vitepress/dist/page.ts", id="built-script"),
        param("site/links", ".vitepress/lib/config/manifest.ts", id="link-config")
    ]
)
def test_task_sources_reach_the_files_it_reads(
    path         : str,
    pytestconfig : Config,
    task         : str
):
    """
    Pins that a path the task reads matches a `sources` glob, so an edit to
    that path never leaves the task skipped.
    """
    sources = header(pytestconfig, task)["sources"]
    skipped = [glob.removeprefix("!") for glob in sources if glob.startswith("!")]
    reached = [glob for glob in sources if not glob.startswith("!")]

    assert any(PurePath(path).full_match(glob) for glob in reached)
    assert not any(PurePath(path).full_match(glob) for glob in skipped)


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


@mark.parametrize("task", [*SITE_TASKS, "site/draw", "site/links", "site/press"])
def test_task_reads_the_coverage_report(pytestconfig: Config, task: str):
    """
    Pins that each task loading the project facts lists the JSON report
    among its sources, relative to its working directory.
    """
    report = PurePath(coverage_config(pytestconfig)["json"]["output"])
    config = header(pytestconfig, task)
    folder = config.get("dir", ".")

    assert str(report.relative_to(folder, walk_up=True)) in config["sources"]


@mark.parametrize("task", SOURCELESS)
def test_task_declares_no_sources(pytestconfig: Config, task: str):
    """
    Pins that a task rewriting the files it reads, reading the network or
    GitHub, printing a finding that does not fail it, selecting by the merge
    base with `main`, or running until stopped declares none, so each run
    reads the state it depends on.
    """
    assert not declares(pytestconfig, task)
