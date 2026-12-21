"""
Pins what the `site` tasks decide from the shell and the checkout they
run in, meaning the output format `site:lint` chooses for the shell it
runs in, the ref `site:affected` hands Vitest's `--changed`, each further
argument the tasks forward after their own flags, and the single-file
component `site:typecheck` refuses before `tsc` starts, that `site:lint`
runs its format check after Oxlint whatever Oxlint returns, and the steps
`site:install` runs.

Each case runs its task from `tmp_path`, where the links under
`node_modules/.bin/`, and the `bun` and `node` first on the path, lead to
the stand-in under `fixtures/`, which prints each argument it receives on a
line of its own, so no case starts Bun, Oxlint, `tsc`, Vitest, or Node.
"""

from collections.abc import Callable, Mapping
from pathlib         import Path
from pytest          import Config, MonkeyPatch, fixture, mark, param
from subprocess      import run


@fixture(autouse=True)
def stand_ins(
    install_stand_ins : Callable[..., Path],
    monkeypatch       : MonkeyPatch,
    tmp_path          : Path
):
    """
    Makes `tmp_path`, the root of the checkout every `site` task starts
    its packages from, the working directory, and links Oxlint, `tsc`, and
    Vitest under `node_modules/.bin/` there to the stand-in, and `bun` and
    `node` first on the path.
    """
    install_stand_ins("echo.sh", "bun", "node")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "node_modules/.bin").mkdir(parents=True)

    for program in ("oxfmt", "oxlint", "tsc", "vitest"):
        (tmp_path / "node_modules/.bin" / program).symlink_to(
            Path(__file__).with_name("fixtures") / "echo.sh"
        )


def test_affected_asks_vitest_for_the_files_changed_since_main(
    clone   : Path,
    git     : Callable[..., None],
    printed : Callable[..., list[str]]
):
    """
    Pins that `site:affected` runs Vitest once over the files changed since
    the merge base with `origin/main`, forwarding `--reporter=dot` after
    the configuration.
    """
    git("commit", "--allow-empty", "--message", "Base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    base = run(
        ["git", "rev-parse", "HEAD"],
        capture_output = True,
        check          = True,
        text           = True
    ).stdout.strip()
    assert printed("site/affected", "--reporter=dot") == [
        "run", "--config", "docs/.vitepress/config/vitest.ts",
        "--changed", base, "--reporter=dot"
    ]


@mark.parametrize(
    ("shell", "output"),
    [
        param({}, "default", id="local"),
        param({"GITHUB_ACTIONS": "true"}, "github", id="actions")
    ],
    indirect = ["shell"]
)
def test_lint_asks_oxlint_for_annotations_under_github_actions(
    output  : str,
    printed : Callable[..., list[str]],
    shell   : dict[str, str]
):
    """
    Pins the argument list `site:lint` hands Oxlint, asking for annotations
    under GitHub Actions and for its default format elsewhere, and
    forwarding `--quiet` after its own flags and ahead of the folders Oxlint
    reads, before Oxfmt checks both trees.
    """
    assert printed("site/lint", "--quiet") == [
        "--config", "docs/.vitepress/config/.oxlintrc.json", "--format",
        output, "--quiet", "docs/.vitepress",
        "tests/site", "--check",
        "--config", "docs/.vitepress/config/.oxfmtrc.json",
        "docs/**/*.{ts,tsx,mts,cts}", "tests/site/**/*.{ts,tsx,mts,cts}"
    ]


def test_affected_falls_back_visibly_when_main_is_missing(pytestconfig: Config):
    """
    Runs the suite without a selector if the base cannot be resolved.
    """
    result = run(
        [pytestconfig.rootpath / ".mise/tasks/site/affected"],
        capture_output = True,
        check          = True,
        text           = True
    )
    assert "full site suite" in result.stderr
    assert "--changed" not in result.stdout


def test_affected_preserves_a_failed_selection(
    clone        : Path,
    git          : Callable[..., None],
    pytestconfig : Config
):
    """
    Fails the changed run even though a second, unfiltered run would pass.
    """
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    script = clone / "vitest"
    script.write_text(
        '#!/bin/sh\necho "$@"\nif [ "$4" = --changed ]; then exit 7; fi\n'
    )
    script.chmod(0o755)
    script.replace(clone / "node_modules/.bin/vitest")
    result = run(
        [pytestconfig.rootpath / ".mise/tasks/site/affected"],
        capture_output = True,
        text           = True
    )
    assert result.returncode == 7
    assert len(result.stdout.splitlines()) == 1


def test_install_installs_from_the_lockfile_then_prunes(
    printed: Callable[..., list[str]]
):
    """
    Pins that `site:install` installs from the lockfile and then prunes each
    package the lockfile no longer names.
    """
    assert printed("site/install") == [
        "--no-orphans", "install", "--config=.mise/bunfig.toml",
        "--frozen-lockfile", "--no-orphans", "prune"
    ]


def test_install_preserves_a_legacy_install_beside_existing_backups(
    printed  : Callable[..., list[str]],
    tmp_path : Path
):
    """
    Pins that repeated migrations never overwrite an earlier install.
    """
    legacy = tmp_path / "docs/node_modules"
    for value in ("old", "older"):
        legacy.mkdir(parents=True)
        (legacy / "file").write_text(value)
        assert printed("site/install")[-1] == "prune"
        assert not legacy.exists()
    assert sorted(
        file.read_text() for file in tmp_path.glob(".cache/legacy.*/node_modules/file")
    ) == ["old", "older"]


def test_lint_exits_1_when_the_format_check_fails_after_oxlint_passes(
    pytestconfig : Config,
    tmp_path     : Path
):
    """
    Asserts that `site:lint` exits 1 once the format check fails though
    Oxlint passes, Oxlint having read `docs/.vitepress` and `tests/site`
    first.
    """
    node = tmp_path / "node_modules/.bin/oxfmt"

    node.unlink()
    node.symlink_to("/usr/bin/false")

    result = run(
        [pytestconfig.rootpath / ".mise/tasks/site/lint"],
        capture_output = True,
        text           = True
    )

    assert (result.returncode, result.stdout.splitlines()[-1]) == (1, "tests/site")


def test_lint_runs_the_format_check_after_oxlint_fails_and_exits_1(
    pytestconfig : Config,
    tmp_path     : Path
):
    """
    Asserts that `site:lint` still starts the format check once Oxlint exits
    1, and exits 1 itself though the check passes.
    """
    oxlint = tmp_path / "node_modules/.bin/oxlint"

    oxlint.unlink()
    oxlint.symlink_to("/usr/bin/false")

    result = run(
        [pytestconfig.rootpath / ".mise/tasks/site/lint"],
        capture_output = True,
        text           = True
    )

    assert (result.returncode, result.stdout.splitlines()[0]) == (1, "--check")


@mark.usefixtures("clone")
def test_typecheck_hands_tsc_its_project_and_arguments(
    printed: Callable[..., list[str]]
):
    """
    Pins that `site:typecheck` starts `tsc` on the site's project in a
    checkout holding no single-file component, forwarding `--noEmit` after
    the project.
    """
    assert printed("site/typecheck", "--noEmit") == [
        "-p", "docs/.vitepress/tsconfig.json", "--noEmit"
    ]


@mark.usefixtures("clone")
def test_typecheck_refuses_a_single_file_component_before_tsc_starts(
    checkout     : Callable[[Mapping[str, str]], None],
    pytestconfig : Config
):
    """
    Asserts that `site:typecheck` exits 1 on a checkout holding a `.vue`
    file git lists, naming the file, and starts no `tsc`.
    """
    checkout({"Card.vue": "<template />\n"})

    result = run(
        [pytestconfig.rootpath / ".mise/tasks/site/typecheck"],
        capture_output = True,
        text           = True
    )

    assert (result.returncode, result.stdout, result.stderr) == (
        1,
        "",
        "The site declares every component as a .tsx module, so Card.vue has no "
        "place\n"
    )
