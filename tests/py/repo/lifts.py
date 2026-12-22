"""
Pins what `repo:lift` reads from each tool's report and writes into a
checkout, covering:

- The open alerts Dependabot lists and the lift clearing each
- The line `Checkout` writes a version on and what refuses the write
- What a scratch clone holds and the variables its commands run under
- The lifts crossing a major version, and the table every lift prints in
- The lift each manager names from its tool's report and what it writes
- What an attempt leaves behind, the verdict a trial reaches, and the status
  each route through `Lifts.lift` exits with

Each case writes the files it reads under `tmp_path` through the `checkout`
fixture, and the `fp` fixture pytest-subprocess provides answers every
command but the `git` a scratch clone runs, so no case reaches a registry
or GitHub.
"""

from collections.abc   import Callable, Mapping
from datetime          import UTC, datetime, timedelta
from io                import BytesIO, StringIO, TextIOWrapper
from itertools         import chain
from json              import dumps, loads
from os                import defpath, pathsep
from packaging.version import Version
from pathlib           import Path
from pytest            import (
    CaptureFixture, MonkeyPatch, fixture, mark, param, raises
)
from pytest_subprocess import FakeProcess
from subprocess        import CalledProcessError
from syrupy.assertion  import SnapshotAssertion
from sys               import executable
from sysconfig         import get_path
from textwrap          import dedent
from types             import SimpleNamespace
from typing            import ClassVar, Self

from squirtl.repo.lifts import (
    ActionLift, ActionLifts, Alert, Attempt, Checkout, HeldPackageMoved, Holds, Lift, Lifts, Manager, PackageLifts,
    Pylock, PylockPackage, RequirementLifts, SiteLifts, ToolLifts, Trial,
    Waiting, concurrently, table_text, version_of
)

ALERTS = [
    "gh", "api", "repos/{owner}/{repo}/dependabot/alerts", "--method",
    "GET", "--paginate", "--slurp", "-f",
    "per_page=100", "-f", "state=open"
]
COMPILE = [
    "uv", "pip", "compile", "--format",
    "pylock.toml", "--no-header", "--quiet", "--universal"
]
DRY_RUN = ["uv", "lock", "--color", "never", "--dry-run", "--no-locked", "--upgrade"]
PINNED  = "a" * 40
TARGET  = "b" * 40
QUIET   = {
    ".mise/tasks/repo/bare.py"  : dedent(
        """\
        #!/usr/bin/env -S uv run --exact --locked
        # /// script
        # dependencies = []
        # ///
        """
    ),
    ".mise/tasks/repo/plain.py" : "#!/usr/bin/env python3\n"
}
SCRIPT = dedent(
    """\
    #!/usr/bin/env -S uv run --exact --locked
    # /// script
    # dependencies = ["pyyaml==6.0.2"]
    # requires-python = ">=3.14"
    # ///
    """
)
SITE = dumps(
    {
        "devDependencies": {
            "@types/node" : "26.6.5",
            "knip"        : "5.60.0",
            "oxlint"      : "1.0.0",
            "vitepress"   : "2.0.0-alpha.20"
        }
    }
)
WORKFLOW = dedent(
    f"""\
    name: Pages
    on: push
    jobs:
      deploy:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@{PINNED}
          - uses: cloudflare/wrangler-action@{PINNED}
            with:
              wranglerVersion : 4.151.3
    """
)


class Reporting(Manager):
    """
    A manager whose report names one lift, which it writes into `lifted.txt`
    at the root of the checkout, one name per line.
    """

    ecosystem: ClassVar[str | None] = "pip"

    @classmethod
    def read(cls) -> Self:
        """
        Reports the lift of `setuptools` past the release an alert names.
        """
        return cls(lifts=(lift_of("setuptools 84.0.0 84.2.1"),))

    def write(self, checkout: Checkout):
        """
        Writes the name of each lift, raising `ValueError` where a lift is
        named `broken`.
        """
        names = [lift.name for lift in self.lifts]

        if "broken" in names:
            raise ValueError("`uv.lock` matches nothing")

        (checkout.root / "lifted.txt").write_text("\n".join(names), encoding="utf-8")


@fixture
def pinact(monkeypatch: MonkeyPatch):
    """
    Stands in for `pinact run --update`, running a script that moves every
    commit pin under `.github`, or each one an `-i` pattern matches, to
    `TARGET` with the comment `# v5.0.0`.
    """
    monkeypatch.setattr(
        ActionLifts,
        "pinact",
        (
            executable, "-c",
            dedent(
                f"""\
                import re, sys
                from pathlib import Path

                only = sys.argv[2::2] or [""]

                def move(line):
                    found = re.search(r"uses *: *(\\S+?)@[0-9a-f]{{40}}", line)
                    if found and any(
                        re.search(pattern, found[1]) for pattern in only
                    ):
                        updated = re.sub(
                            r"@[0-9a-f]{{40}}( *#.*)?$", "@{TARGET} # v5.0.0", line
                        )
                        if updated != line:
                            sys.stderr.write(f"-{{line}}\\n+{{updated}}\\n")
                        return updated
                    return line

                for file in Path(".github").rglob("*.yml"):
                    file.write_text(
                        "\\n".join(map(move, file.read_text().split("\\n")))
                    )
                """
            )
        )
    )


@fixture
def refused(monkeypatch: MonkeyPatch):
    """
    Fails a case where the lift goes on to a trial or a write.
    """
    def refuse(*_: object):
        """
        Raises where the case reaches either step.
        """
        raise AssertionError("The lift reached a trial or a write")

    monkeypatch.setattr(Lifts, "tried", refuse)
    monkeypatch.setattr(Lifts, "write", refuse)


@fixture
def relocked(fp: FakeProcess) -> Callable[..., None]:
    """
    Builds a stand-in for the `uv lock` upgrading each package a case names,
    which writes the text the case gives as `uv.lock` in the folder it runs
    in, or as the lockfile beside the script the case names. No other `uv
    lock` is registered, so `fp` refuses one naming anything else.
    """

    def register(text: str, *upgrades: str, script: str | None = None):
        """
        Registers the command, naming `script` where given and each of
        `upgrades`, to write `text`.
        """
        lockfile = f"{script}.lock" if script else "uv.lock"

        fp.register(
            [
                "uv", "lock", "--no-locked",
                *(("--script", script) if script else ()),
                *chain.from_iterable(
                    ("--upgrade-package", name) for name in upgrades
                )
            ],
            callback = lambda process: (
                Path(process.kwargs["cwd"]) / lockfile
            ).write_text(text, encoding="utf-8")
        )

    return register


def alert_of(
    ecosystem : str        = "pip",
    package   : str        = "setuptools",
    patched   : str | None = "84.1.0"
) -> dict[str, object]:
    """
    Builds an alert as Dependabot's endpoint reports it, nesting each field
    the record reads among fields it leaves out.
    """
    return {
        "number" : 3,
        "state"  : "open",

        "dependency": {
            "manifest_path" : "uv.lock",
            "package"       : {"ecosystem": ecosystem, "name": package}
        },

        "security_advisory": {"ghsa_id": "GHSA-xmj3-9gf7-h52w"},

        "security_vulnerability": {
            "first_patched_version"    : {"identifier": patched} if patched else None,
            "vulnerable_version_range" : ">= 38.2.2, < 84.1.0"
        }
    }


def lift_of(pin: str, **fields: object) -> Lift:
    """
    Builds the lift `pin` spells as its name, its current version, and its
    newest version, under `uv.lock` where `fields` names no other home.
    """
    name, current, newest = pin.split()

    return Lift(
        **{"home": Path("uv.lock")} | fields,
        current = current,
        name    = name,
        newest  = newest
    )


def lifts_of(*lifts: Lift, **fields: object) -> Lifts:
    """
    Gathers `lifts` under one manager.
    """
    return Lifts(found=(Reporting(lifts=lifts),), **fields)


def lock_of(*rows: str) -> str:
    """
    Writes the `uv.lock` holding each of `rows`, which spells a package's
    name, its version, and the name of each package it depends on.
    """
    return "".join(
        f'[[package]]\nname = "{name}"\nversion = "{version}"\ndependencies = ['
        + ", ".join(f'{{ name = "{dependency}" }}' for dependency in dependencies)
        + "]\n"
        for name, version, *dependencies in map(str.split, rows)
    )


def pylock_of(*packages: tuple[str, str]) -> str:
    """
    Writes the lockfile `uv pip compile` prints for each name and version in
    `packages`, each release's one wheel uploaded on the first of October.
    """
    return "".join(
        f'[[packages]]\nname = "{name}"\nversion = "{version}"\n'
        f"wheels = [{{ upload-time = 2026-10-01T00:00:00Z }}]\n"
        for name, version in packages
    )


def test_a_checkout_raises_where_a_command_it_must_run_fails(
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Pins that `run` turns a nonzero exit into `CalledProcessError` holding
    the command's own status, the failure an attempt reports as failing.
    """
    fp.register(["mise", "lock"], returncode=3)

    with raises(CalledProcessError) as caught:
        Checkout(root=tmp_path).run("mise", "lock")

    assert caught.value.returncode == 3


@mark.parametrize(
    ("text", "version"),
    [
        param("1.2.3", Version("1.2.3"), id="plain"),
        param("v4.2.2", Version("4.2.2"), id="leading-v"),
        param("2.0.0-alpha.21", Version("2.0.0a21"), id="npm-prerelease"),
        param("latest", None, id="tag-naming-no-version"),
        param(PINNED, None, id="commit")
    ]
)
def test_version_of_parses_a_version_and_returns_none_for_anything_else(
    text    : str,
    version : Version | None
):
    """
    Pins which texts name a version, the rest being the tags and commits a
    pin can hold instead.
    """
    assert version_of(text) == version


def test_a_checkout_runs_each_command_at_its_root_under_its_variables_into_its_log(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Pins that a command starts at the checkout's root, under the variables
    the checkout names alone, with both of its streams in the log, which
    keeps a trial's `mise ci` in the scratch clone and free of the calling
    `uv run`.
    """
    log = tmp_path / "log"

    monkeypatch.setenv("UNSEEN", "set")

    with log.open("w", encoding="utf-8") as output:
        Checkout(
            env  = {"PATH": defpath, "SEEN": "seen"},
            log  = output,
            root = tmp_path
        ).run("sh", "-c", 'pwd -P; echo "$SEEN ${UNSEEN-absent}"; echo failed >&2')

    assert log.read_text(encoding="utf-8").splitlines() == [
        str(tmp_path.resolve()),
        "seen absent", "failed"
    ]


def test_a_clean_clone_applies_no_change(clone: Path):
    """
    Pins that a checkout with nothing uncommitted clones as it was
    committed, `git apply` refusing an empty patch were it to run.
    """
    copied = Checkout(root=clone).cloned(clone / "data/scratch", StringIO()).root

    assert (copied / "uv.lock").read_text(encoding="utf-8") == "version = 1\n"


@mark.parametrize(
    ("alert", "ecosystem", "lift", "clears"),
    [
        param(
            alert_of(),
            "pip",
            lift_of("setuptools 84.0.0 84.1.0"),
            True,
            id = "newest-at-the-first-patched-release"
        ),
        param(
            alert_of(),
            "pip",
            lift_of("setuptools 84.0.0 84.2.1"),
            True,
            id = "newest-past-the-first-patched-release"
        ),
        param(
            alert_of(),
            "pip",
            lift_of("setuptools 83.0.0 84.0.9"),
            False,
            id = "newest-below-the-first-patched-release"
        ),
        param(
            alert_of(),
            "pip",
            lift_of("setuptools 84.1.0 84.2.1"),
            False,
            id = "current-already-at-the-first-patched-release"
        ),
        param(
            alert_of(package="PyYAML", patched="6.0.3"),
            "pip",
            lift_of("pyyaml 6.0.2 6.0.3"),
            True,
            id = "names-compared-as-pep-503-normalizes-them"
        ),
        param(
            alert_of(),
            "pip",
            lift_of("hatchling 84.0.0 84.2.1"),
            False,
            id = "another-package"
        ),
        param(
            alert_of(),
            "npm",
            lift_of("setuptools 84.0.0 84.2.1"),
            False,
            id = "another-ecosystem"
        ),
        param(
            alert_of(),
            None,
            lift_of("setuptools 84.0.0 84.2.1"),
            False,
            id = "a-tool-whose-pins-no-alert-names"
        ),
        param(
            alert_of(patched=None),
            "pip",
            lift_of("setuptools 84.0.0 84.2.1"),
            False,
            id = "no-patched-release-published"
        ),
        param(
            alert_of(),
            "pip",
            lift_of(f"setuptools {PINNED} 84.2.1"),
            False,
            id = "a-commit-names-no-version"
        )
    ]
)
def test_an_alert_is_cleared_by_a_lift_crossing_its_first_patched_release(
    alert     : dict[str, object],
    clears    : bool,
    ecosystem : str | None,
    lift      : Lift
):
    """
    Pins that a lift clears an alert only where it moves the package the
    alert names, in the alert's ecosystem, from below the first release past
    the vulnerability to that release or later.
    """
    assert Alert.model_validate(alert).clears(ecosystem, lift) is clears


@mark.parametrize(
    ("text", "key", "current", "prefix", "written"),
    [
        param(
            'min_version = "2026.9.18"\n',
            "min_version",
            "2026.9.18",
            "",
            'min_version = "9.9.9"\n',
            id = "toml"
        ),
        param(
            'node   = "26.12.1"\nuv     = "0.12.13"\n',
            "uv",
            "0.12.13",
            "",
            'node   = "26.12.1"\nuv     = "9.9.9"\n',
            id = "toml-aligned"
        ),
        param(
            'required-version = "==0.12.13"\n',
            "required-version",
            "0.12.13",
            "==",
            'required-version = "==9.9.9"\n',
            id = "toml-behind-a-prefix"
        ),
        param(
            "        wranglerVersion : 4.151.3\n",
            "wranglerVersion",
            "4.151.3",
            "",
            "        wranglerVersion : 9.9.9\n",
            id = "yaml-unquoted"
        ),
        param(
            '# requires-python = ">=3.14"\n',
            "requires-python",
            "3.14",
            ">=",
            '# requires-python = ">=9.9.9"\n',
            id = "inline-metadata"
        )
    ]
)
def test_a_checkout_writes_a_version_on_the_line_assigning_its_key(
    checkout : Callable[[Mapping[str, str]], None],
    current  : str,
    key      : str,
    prefix   : str,
    text     : str,
    tmp_path : Path,
    written  : str
):
    """
    Pins that the pattern `assigned` builds finds the version in each form
    a home writes it in, and that `respell` leaves the rest of the file as
    it stands.
    """
    checkout({"file": text})

    Checkout(root=tmp_path).respell(
        Path("file"),
        Checkout.assigned(current, key, prefix),
        "9.9.9"
    )

    assert (tmp_path / "file").read_text(encoding="utf-8") == written


@mark.parametrize(
    ("text", "times"),
    [
        param('uv = "0.11.0"\n', 0, id="no-match"),
        param('uv = "0.12.13"\n[other]\nuv = "0.12.13"\n', 2, id="two-matches")
    ]
)
def test_a_checkout_refuses_a_write_matching_other_than_once(
    checkout : Callable[[Mapping[str, str]], None],
    text     : str,
    times    : int,
    tmp_path : Path
):
    """
    Pins that a home matching the pattern zero times or twice raises before
    the file changes, so a write never lands in a line it did not identify.
    """
    checkout({"file": text})

    with raises(ValueError, match=f"{times} times rather than once"):
        Checkout(root=tmp_path).respell(
            Path("file"),
            Checkout.assigned("0.12.13", "uv"),
            "9.9.9"
        )

    assert (tmp_path / "file").read_text(encoding="utf-8") == text


def test_a_clone_holds_the_tree_as_it_stands_without_any_ignored_file(
    checkout : Callable[[Mapping[str, str]], None],
    clone    : Path,
    git      : Callable[..., None]
):
    """
    Pins that a scratch clone carries a modified tracked file, a staged
    binary file, an untracked file in a new folder, and an untracked link
    kept as a link, and leaves out a file `.gitignore` excludes, with the
    checkout left as it stood.
    """
    checkout(
        {
            "data/ignored.txt"  : "ignored\n",
            "new/untracked.txt" : "untracked\n",
            "uv.lock"           : "version = 2\n"
        }
    )
    (clone / "link").symlink_to("uv.lock")
    (clone / "staged.bin").write_bytes(b"\0\1")
    git("add", "staged.bin")

    copied = Checkout(root=clone).cloned(clone / "data/scratch", StringIO()).root

    assert (copied / "uv.lock").read_text(encoding="utf-8") == "version = 2\n"
    assert (copied / "new/untracked.txt").read_text(encoding="utf-8") == "untracked\n"
    assert (copied / "link").readlink() == Path("uv.lock")
    assert (copied / "staged.bin").read_bytes() == b"\0\1"
    assert not (copied / "data").exists()


def test_a_clone_runs_its_commands_free_of_the_calling_uv_run(
    clone       : Path,
    monkeypatch : MonkeyPatch
):
    """
    Pins that each variable the calling `uv run` sets, and the folder of its
    environment's scripts, stay out of the clone's commands, whereas mise
    trusts the clone and the rest of the task's variables pass through.
    """
    variables = ("UV", "UV_RUN_RECURSION_DEPTH", "VIRTUAL_ENV")

    for name in variables:
        monkeypatch.setenv(name, "set")

    monkeypatch.setenv("KEPT", "kept")
    monkeypatch.setenv("PATH", get_path("scripts"), prepend=pathsep)

    destination = clone / "data/scratch"
    environment = Checkout(root=clone).cloned(destination, StringIO()).env

    assert environment.keys().isdisjoint(variables)
    assert get_path("scripts") not in environment["PATH"].split(pathsep)
    assert environment["KEPT"] == "kept"
    assert environment["MISE_TRUSTED_CONFIG_PATHS"] == str(destination)


def test_a_compile_resolves_its_requirements_through_standard_input(fp: FakeProcess):
    """
    Pins the flags and the requirements `uv pip compile` receives, and that
    the lockfile keys each package by the name PEP 503 normalizes.
    """
    received = []

    fp.register(
        [*COMPILE, "--no-deps", "-"],
        stdin_callable = received.append,
        stdout         = pylock_of(("PyYAML", "6.0.3"))
    )

    named = Pylock.compiled(["PyYAML==6.0.3", "torch"], "--no-deps").named

    assert received == ["PyYAML==6.0.3\ntorch"]
    assert named["pyyaml"].version == Version("6.0.3")


def test_a_held_package_a_new_script_pin_moves_puts_back_the_script_and_its_lockfile(
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Pins that the write locks a script's lockfile again after the script's
    new pin lands, even with no lift homed there, so a held package the
    new pin moves stops the write, which then puts back the script and its
    lockfile as they stood.
    """
    script = Path(".mise/tasks/repo/tool.py")
    home   = Path(f"{script}.lock")
    before = {
        script : 'dependencies = ["b==1.0.0"]\n',
        home   : lock_of("b 1.0.0 c", "c 1.0.0")
    }

    (tmp_path / script).parent.mkdir(parents=True)

    for file, text in before.items():
        (tmp_path / file).write_text(text, encoding="utf-8")

    fp.register(
        ["uv", "lock", "--no-locked", "--script", str(script)],
        callback = lambda process: (Path(process.kwargs["cwd"]) / home).write_text(
            lock_of("b 2.0.0 c", "c 2.0.0")
            if '"b==2.0.0"' in (tmp_path / script).read_text(encoding="utf-8")
            else before[home],
            encoding = "utf-8"
        )
    )

    managers = {
        PackageLifts: PackageLifts(
            lifts = (lift_of("c 1.0.0 2.0.0", home=home),)
        ).holding({"c"}),

        RequirementLifts: RequirementLifts(
            lifts = (lift_of("b 1.0.0 2.0.0", home=script),)
        )
    }

    with raises(HeldPackageMoved):
        Lifts(
            found = tuple(
                managers[manager] for manager in Lifts.managers if manager in managers
            )
        ).write(Checkout(root=tmp_path))

    assert {p: (tmp_path / p).read_text(encoding="utf-8") for p in before} == before


@mark.parametrize(
    ("held", "holds", "leaving"),
    [
        param(
            ("vitest",),
            {},
            [
                "Leaving vitest at 5.0.5, because `--hold` names it for this run",
                "Leaving @vitest/coverage-v8 at 5.0.5, because it moves with vitest"
            ],
            id = "the-lead-through-a-run-hold"
        ),
        param(
            ("@vitest/coverage-v8",),
            {},
            [
                "Leaving vitest at 5.0.5, because it moves with @vitest/coverage-v8",
                (
                    "Leaving @vitest/coverage-v8 at 5.0.5, because `--hold` names it "
                    "for this run"
                )
            ],
            id = "a-partner-through-a-run-hold"
        ),
        param(
            (),
            {"vitest": "the reason"},
            [
                "Leaving vitest at 5.0.5, because the reason",
                "Leaving @vitest/coverage-v8 at 5.0.5, because it moves with vitest"
            ],
            id = "the-lead-through-the-tracked-file"
        )
    ]
)
def test_a_hold_on_a_paired_pin_holds_every_pin_moving_with_it(
    capsys      : CaptureFixture[str],
    held        : tuple[str, ...],
    holds       : dict[str, str],
    leaving     : list[str],
    monkeypatch : MonkeyPatch
):
    """
    Pins that a hold along either route leaves the pins paired with the held
    pin out of the write, each beside a line naming why, since a partner
    left moving fails `repo:audit`.
    """
    written = []

    monkeypatch.setattr(
        Lifts,
        "write",
        lambda self, checkout: written.extend(lift.name for lift in self.lifts)
    )

    lifts = lifts_of(
        lift_of("vitest 5.0.5 6.0.0"),
        lift_of("@vitest/coverage-v8 5.0.5 6.0.0"),
        lift_of("b 1.0.0 2.0.0"),
        holds = holds
    )

    assert lifts.lift(held=held, trying=False, writing=True) == 0
    assert written == ["b"]
    assert [
        line for line in capsys.readouterr().out.splitlines()
        if line.startswith("Leaving")
    ] == leaving


@mark.usefixtures("refused")
def test_a_hold_on_a_paired_pin_whose_partner_the_table_does_not_list_passes():
    """
    Pins that a partner standing at its newest release counts as no unlisted
    hold, so the run passes rather than exiting 2.
    """
    lifts = lifts_of(lift_of("vitest 5.0.5 6.0.0"))

    assert lifts.lift(held=("vitest",), trying=True, writing=True) == 0


def test_a_held_package_moving_in_a_script_lockfile_puts_every_lockfile_back(
    relocked : Callable[..., None],
    tmp_path : Path
):
    """
    Pins that a held package a script's lockfile moves raises a sentence
    naming only the lifts of that lockfile depending on it, leaving out a
    package that depends on it there but lifts only in `uv.lock`, and that
    the write puts `uv.lock` back as well as the script's lockfile.
    """
    script = ".mise/tasks/repo/tool.py"
    home   = Path(f"{script}.lock")
    before = {
        "uv.lock" : lock_of("a 1.0.0 c", "c 1.0.0"),
        str(home) : lock_of("a 1.0.0 c", "b 1.0.0 c", "c 1.0.0")
    }

    (tmp_path / script).parent.mkdir(parents=True)

    for file, text in before.items():
        (tmp_path / file).write_text(text, encoding="utf-8")

    relocked(lock_of("a 2.0.0 c", "c 1.0.0"), "a")
    relocked(lock_of("a 1.0.0 c", "b 2.0.0 c", "c 2.0.0"), "b", script=script)

    with raises(HeldPackageMoved) as caught:
        PackageLifts(
            lifts = (
                lift_of("a 1.0.0 2.0.0"),
                lift_of("b 1.0.0 2.0.0", home=home),
                lift_of("c 1.0.0 2.0.0", home=home)
            )
        ).holding({"c"}).write(Checkout(root=tmp_path))

    assert str(caught.value) == (
        "`uv lock` moved c in .mise/tasks/repo/tool.py.lock from the 1.0.0 it is "
        "held at to 2.0.0, so hold each lift depending on it as well: b"
    )
    assert {p: (tmp_path / p).read_text(encoding="utf-8") for p in before} == before


def test_a_held_package_moving_stops_the_write_before_any_other_manager(
    relocked : Callable[..., None],
    tmp_path : Path
):
    """
    Pins that the failure leaves every other manager unwritten and runs no
    `mise lock`, which `fp` refuses since no case registers it.
    """
    (tmp_path / "uv.lock").write_text(lock_of("a 1.0.0", "b 1.0.0"), encoding="utf-8")
    relocked(lock_of("a 2.0.0 b", "b 2.0.0"), "a")

    with raises(HeldPackageMoved):
        Lifts(
            found = (
                PackageLifts(
                    lifts = (lift_of("a 1.0.0 2.0.0"), lift_of("b 1.0.0 2.0.0"))
                ).holding({"b"}),
                Reporting(lifts=(lift_of("c 1.0.0 2.0.0"),))
            )
        ).write(Checkout(root=tmp_path))

    assert not (tmp_path / "lifted.txt").exists()


def test_a_held_package_stays_held_through_a_second_hold():
    """
    Pins that `holding` adds to the lifts it already holds, since a trial's
    attempt holds its own lifts on top of the holds the run read.
    """
    manager = PackageLifts(
        lifts = (
            lift_of("a 1.0.0 2.0.0"),
            lift_of("b 1.0.0 2.0.0"),
            lift_of("c 1.0.0 2.0.0")
        )
    ).holding({"a"}).holding({"b"})

    assert [lift.name for lift in manager.held] == ["a", "b"]
    assert [lift.name for lift in manager.lifts] == ["c"]


def test_a_held_pin_stays_out_of_the_trial_and_the_write_while_the_table_lists_it(
    capsys      : CaptureFixture[str],
    monkeypatch : MonkeyPatch
):
    """
    Pins that the table still lists a held pin beside the line saying why it
    stays, whether the tracked file or `--hold` names it, and that the write
    takes every other lift alone.
    """
    written = []

    monkeypatch.setattr(
        Lifts,
        "write",
        lambda self, checkout: written.extend(lift.name for lift in self.lifts)
    )

    lifts = lifts_of(
        lift_of("a 1.0.0 2.0.0"),
        lift_of("b 1.0.0 2.0.0"),
        lift_of("c 1.0.0 2.0.0"),
        holds = {"a": "the reason"}
    )

    assert lifts.lift(held=("b",), trying=False, writing=True) == 0

    printed = capsys.readouterr().out.splitlines()

    assert written == ["c"]
    assert [line.split()[0] for line in printed[2:-2]] == ["a", "b", "c"]
    assert printed[-2:] == [
        "Leaving a at 1.0.0, because the reason",
        "Leaving b at 1.0.0, because `--hold` names it for this run"
    ]


def test_a_hold_names_each_row_of_its_pin_at_the_version_that_row_holds(
    capsys: CaptureFixture[str]
):
    """
    Pins that a pin the table lists twice, in two files holding two
    versions, prints one line per row, and that the tracked reason stands
    where `--hold` names the pin too.
    """
    lifts = lifts_of(
        lift_of("a 1.0.0 2.0.0"),
        lift_of("a 1.5.0 2.0.0", home=Path("pyproject.toml")),
        holds = {"a": "the reason"}
    )

    assert lifts.lift(held=("a",), trying=False, writing=False) == 0
    assert capsys.readouterr().out.splitlines()[-2:] == [
        "Leaving a at 1.0.0, because the reason",
        "Leaving a at 1.5.0, because the reason"
    ]


@mark.parametrize(
    ("name", "current", "newest", "major"),
    [
        param("uv", "1.2.3", "1.2.4", False, id="patch"),
        param("uv", "1.2.3", "1.3.0", False, id="minor-past-a-non-zero-major"),
        param("uv", "1.2.3", "2.0.0", True, id="major"),
        param("uv", "0.12.13", "0.12.14", False, id="patch-below-1"),
        param("uv", "0.12.13", "0.13.0", True, id="minor-below-1"),
        param("uv", "0.0.4", "0.0.5", True, id="patch-below-0.1"),
        param("uv", "0.0.0", "0.0.1", True, id="patch-of-an-all-zero-version"),
        param("mise", "2026.9.18", "2026.10.25", False, id="calendar-within-its-year"),
        param("mise", "2026.9.18", "2027.1.0", True, id="calendar-past-its-year"),
        param("python", "3.14.6", "3.14.10", False, id="python-patch"),
        param("python", "3.14.6", "3.15.1", True, id="python-minor"),
        param("node", "3.14.6", "3.15.1", False, id="minor-of-anything-but-python"),
        param("vitepress", "2.0.0-alpha.20", "2.0.0-alpha.21", False, id="prerelease"),
        param("actions/checkout", PINNED, "v5.0.0", False, id="commit-no-tag-names")
    ]
)
def test_a_lift_is_major_where_the_left_most_non_zero_part_changes(
    current : str,
    major   : bool,
    name    : str,
    newest  : str
):
    """
    Pins what crosses a major version for each kind of version a pin holds,
    the minor standing in for the `python` pin.
    """
    assert lift_of(f"{name} {current} {newest}").major is major


@mark.parametrize(
    ("released", "age"),
    [
        param(timedelta(days=3, hours=1), 3, id="whole-days-rounded-down"),
        param(timedelta(hours=1), 0, id="under-a-day"),
        param(None, None, id="the-manager-names-no-time")
    ]
)
def test_a_lift_counts_the_whole_days_since_its_newest_release(
    age      : int | None,
    released : timedelta | None
):
    """
    Pins the age a row prints, empty where the manager names no release
    time.
    """
    checked = datetime(2026, 10, 4, tzinfo=UTC)
    lift    = lift_of(
        checked  = checked,
        pin      = "uv 1.0.0 1.0.1",
        released = released and checked - released
    )

    assert lift.age == age


def test_a_hold_on_a_package_two_lockfiles_lift_holds_it_in_both():
    """
    Pins that a hold names a package rather than one lockfile's lift of it,
    so a package `uv.lock` and a script's lockfile both lift stays where it
    stands in each.
    """
    home    = Path(".mise/tasks/repo/tool.py.lock")
    manager = PackageLifts(
        lifts = (lift_of("a 1.0.0 2.0.0"), lift_of("a 1.0.0 2.0.0", home=home))
    ).holding({"a"})

    assert manager.lifts == ()
    assert [lift.home for lift in manager.held] == [Path("uv.lock"), home]


def test_a_lift_prints_each_release_the_window_holds_back_beside_when_it_clears(
    capsys: CaptureFixture[str]
):
    """
    Pins that the report prints a second table of each waiting release with
    the instant it ages past the window, and prints none where no release
    waits.
    """
    released = datetime(2026, 10, 1, 8, 30, tzinfo=UTC)
    waiting  = (Waiting(name="uv", released=released, version="0.13.1"),)

    Lifts(found=(Reporting(lifts=(), waiting=waiting),)).lift(
        held    = (),
        trying  = False,
        writing = False
    )
    output = capsys.readouterr().out

    assert "Every pin stands" not in output
    assert " uv  | 0.13.1  | 2026-10-04 08:30 UTC" in output

    Lifts(found=(Reporting(lifts=()),)).lift(held=(), trying=False, writing=False)

    assert "Release" not in capsys.readouterr().out


def test_a_lift_setting_no_instant_counts_its_age_to_the_utc_clock(
    monkeypatch: MonkeyPatch
):
    """
    Asserts that a lift built with no `checked` counts its age to the
    clock's reading in UTC as it is built, as every manager's lift does.
    """
    checked = datetime(2026, 10, 4, tzinfo=UTC)
    naive   = checked.replace(tzinfo=None)
    monkeypatch.setattr(
        "squirtl.repo.lifts.datetime",
        SimpleNamespace(now=lambda tz=None: checked.astimezone(tz) if tz else naive)
    )

    assert lift_of("uv 1.0.0 1.0.1", released=checked - timedelta(days=3)).age == 3


@mark.parametrize(
    ("ecosystem", "manager"),
    [
        param("actions", ActionLifts, id="actions"),
        param("npm", SiteLifts, id="site"),
        param("pip", PackageLifts, id="locked-packages"),
        param("pip", RequirementLifts, id="exact-pins")
    ]
)
def test_each_manager_clears_the_alerts_of_the_ecosystem_dependabot_names(
    ecosystem : str,
    manager   : type[Manager]
):
    """
    Pins the name Dependabot's alerts give each manager's packages, since an
    ecosystem no alert carries leaves the row's `Clears` cell empty.
    """
    lift = ActionLift(
        current = "84.0.0",
        home    = Path(".github"),
        name    = "setuptools",
        newest  = "84.2.1",
        pinned  = PINNED,
        target  = TARGET
    )

    cleared = manager(lifts=(lift,)).clearing(
        [Alert.model_validate(alert_of(ecosystem=ecosystem))]
    )

    assert cleared.lifts[0].clears == ("GHSA-xmj3-9gf7-h52w",)


@mark.parametrize(
    ("files", "released"),
    [
        param(
            {
                "sdist"  : {"upload-time": "2026-10-02T00:00:00Z"},
                "wheels" : [{"upload-time": "2026-10-01T00:00:00Z"}]
            },
            datetime(2026, 10, 1, tzinfo=UTC),
            id = "the-first-upload-across-its-files"
        ),
        param(
            {"sdist": {"upload-time": "2026-10-02T00:00:00Z"}},
            datetime(2026, 10, 2, tzinfo=UTC),
            id = "only-a-source-distribution"
        ),
        param({"wheels": [{"url": "a"}]}, None, id="the-index-names-no-time"),
        param({}, None, id="no-file")
    ]
)
def test_a_locked_package_is_dated_by_its_first_upload(
    files    : dict[str, object],
    released : datetime | None
):
    """
    Pins the date a release takes across the files the lockfile names.
    """
    package = PylockPackage.model_validate({"name": "a", "version": "1"} | files)

    assert package.released == released


def test_a_lock_with_nothing_to_update_compiles_nothing(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess
):
    """
    Pins that no `Update` line reads as no lift, with no `uv pip compile`,
    which `fp` refuses since no case registers it.
    """
    checkout({})
    fp.register(
        DRY_RUN,
        stderr = "Resolved 143 packages in 12ms\n"
    )

    assert PackageLifts.read().lifts == ()


def test_a_lock_write_upgrades_each_lifted_package_alone(
    fp       : FakeProcess,
    relocked : Callable[..., None],
    tmp_path : Path
):
    """
    Pins that the write names each lift through `--upgrade-package` and no
    other package.
    """
    relocked(lock_of("setuptools 84.2.1", "torch 2.15.0"), "setuptools", "torch")
    (tmp_path / "uv.lock").write_text(
        lock_of("setuptools 84.0.0", "torch 2.14.1"),
        encoding = "utf-8"
    )

    PackageLifts(
        lifts = (lift_of("setuptools 84.0.0 84.2.1"), lift_of("torch 2.14.1 2.15.0"))
    ).write(Checkout(root=tmp_path))

    assert fp.call_count(["uv", "lock", fp.any()]) == 1


@mark.parametrize(
    "requirement",
    [
        param("a==2.0.0", id="at-the-newest-release"),
        param("a==3.0.0", id="past-the-resolution"),
        param("a==2.*", id="a-wildcard"),
        param("a>=1", id="a-range"),
        param("a>=1,<3", id="two-specifiers"),
        param("a", id="no-specifier"),
        param("b==1.0.0", id="a-package-the-resolution-leaves-out")
    ]
)
def test_only_an_exact_pin_behind_the_resolution_reads_as_a_lift(
    checkout    : Callable[[Mapping[str, str]], None],
    fp          : FakeProcess,
    manifest    : str,
    requirement : str
):
    """
    Pins each pin the read names no lift for.
    """
    checkout(
        {
            "pyproject.toml": manifest.replace(
                '"packaging==26.3"',
                f'"{requirement}"'
            ).replace('"hatchling==1.32.4"', f'"{requirement}"')
        }
    )
    fp.register([*COMPILE, "-"], stdout=pylock_of(("a", "2.0.0")))

    assert RequirementLifts.read().lifts == ()


def test_a_lock_write_upgrades_each_lockfile_through_its_own_lock(
    relocked : Callable[..., None],
    tmp_path : Path
):
    """
    Pins that the write runs one `uv lock` per lockfile its lifts are homed
    in, a script's lockfile through `--script` naming the script, each
    naming only the lifts of its own lockfile.
    """
    script = ".mise/tasks/repo/tool.py"

    (tmp_path / script).parent.mkdir(parents=True)
    (tmp_path / "uv.lock").write_text(lock_of("a 1.0.0"), encoding="utf-8")
    (tmp_path / f"{script}.lock").write_text(lock_of("b 1.0.0"), encoding="utf-8")
    relocked(lock_of("a 2.0.0"), "a")
    relocked(lock_of("b 2.0.0"), "b", script=script)

    PackageLifts(
        lifts = (
            lift_of("a 1.0.0 2.0.0"),
            lift_of("b 1.0.0 2.0.0", home=Path(f"{script}.lock"))
        )
    ).write(Checkout(root=tmp_path))

    assert [
        (tmp_path / file).read_text(encoding="utf-8")
        for file in ("uv.lock", f"{script}.lock")
    ] == [lock_of("a 2.0.0"), lock_of("b 2.0.0")]


def test_a_lock_write_with_no_lift_runs_nothing(fp: FakeProcess, tmp_path: Path):
    """
    Pins that an empty manager starts no `uv lock`, which would upgrade
    nothing and could still rewrite the lockfile.
    """
    PackageLifts(lifts=()).write(Checkout(root=tmp_path))

    assert not list(fp.calls)


def test_a_manager_names_every_alert_each_lift_clears():
    """
    Pins that `clearing` marks a lift with the advisories it clears, in the
    manager's own ecosystem, and leaves any other lift naming none.
    """
    cleared = Reporting(
        lifts = (lift_of("setuptools 84.0.0 84.2.1"), lift_of("hatchling 1.0.0 1.1.0"))
    ).clearing([Alert.model_validate(alert_of())])

    assert [lift.clears for lift in cleared.lifts] == [("GHSA-xmj3-9gf7-h52w",), ()]


@mark.parametrize(
    ("tags", "followed"),
    [
        param(
            {"latest": "1.6.4", "next": "2.0.0-alpha.21"},
            "2.0.0-alpha.21",
            id = "the-next-tag-past-the-pin"
        ),
        param(
            {"latest": "2.0.0", "next": "2.0.0-rc.1"},
            "2.0.0",
            id = "the-stable-release-once-it-passes-the-next-tag"
        ),
        param({"latest": "1.6.4"}, "2.0.0-alpha.20", id="no-tag-past-the-pin"),
        param(
            {"latest": "1.6.4", "next": "2.0.0-alpha.20"},
            "2.0.0-alpha.20",
            id = "the-pin-itself"
        ),
        param(
            {"canary": "not-a-version", "latest": "1.6.4"},
            "2.0.0-alpha.20",
            id = "a-tag-naming-no-version"
        )
    ]
)
def test_a_prerelease_pin_follows_the_highest_dist_tag_at_or_above_it(
    followed : str,
    tags     : dict[str, str]
):
    """
    Pins the version a prerelease pin moves to, given every dist-tag the
    package carries.
    """
    checked = datetime(2026, 10, 4, tzinfo=UTC)

    assert SiteLifts.followed(
        checked,
        "vitepress",
        "2.0.0-alpha.20",
        dict.fromkeys(tags.values(), checked - timedelta(days=3)),
        tags.values()
    ) == (followed, ())


@mark.parametrize(
    ("age", "newest", "waiting"),
    [
        param(259200, "2.0.0-alpha.22", False, id="exactly-three-days"),
        param(259199, "2.0.0-alpha.21", True, id="fall-back-one-tag"),
        param(None, "2.0.0-alpha.21", False, id="missing-time-cannot-clear")
    ]
)
def test_a_prerelease_pin_follows_only_tags_past_the_window(
    age     : int | None,
    newest  : str,
    waiting : bool
):
    """
    Pins the first second at which the newest tag clears the window and the
    older eligible tag a younger or undated release leaves in place.
    """
    checked  = datetime(2026, 10, 4, tzinfo=UTC)
    released = {"2.0.0-alpha.21": checked - timedelta(days=4)}

    if age is not None:
        released["2.0.0-alpha.22"] = checked - timedelta(seconds=age)

    chosen, held = SiteLifts.followed(
        checked,
        "vitepress",
        "2.0.0-alpha.20",
        released,
        ("2.0.0-alpha.21", "2.0.0-alpha.22")
    )

    assert chosen == newest
    assert [row.version for row in held] == (["2.0.0-alpha.22"] if waiting else [])


def test_a_read_gathers_every_report_beside_the_alerts_and_the_holds(
    checkout    : Callable[[Mapping[str, str]], None],
    fp          : FakeProcess,
    monkeypatch : MonkeyPatch
):
    """
    Pins that the read marks each lift with the alerts it clears and takes
    the holds from the tracked file, each manager keeping its own order.
    """
    checkout({".mise/holds.toml": '[holds]\npython = "the reason"\n'})
    fp.register(ALERTS, stdout=dumps([[alert_of()]]))
    monkeypatch.setattr(Lifts, "managers", (Reporting,))

    lifts = Lifts.read()

    assert [lift.clears for lift in lifts.lifts] == [("GHSA-xmj3-9gf7-h52w",)]
    assert lifts.holds == {"python": "the reason"}


def test_a_repository_pinned_at_two_commits_reads_as_one_lift_per_commit(
    checkout : Callable[[Mapping[str, str]], None],
    pinact   : None
):
    """
    Pins that each commit a repository's actions are pinned to takes a row
    of its own, so a write moves both to the latest release's commit.
    """
    other = "c" * 40

    checkout(
        {
            ".github/workflows/ci.yml": dedent(
                f"""\
                name: CI
                on: push
                jobs:
                  check:
                    runs-on: ubuntu-latest
                    steps:
                      - uses: actions/checkout@{PINNED}
                      - uses: actions/checkout@{other}
                """
            )
        }
    )

    lifts = ActionLifts.read().lifts

    assert [lift.pinned for lift in lifts] == [PINNED, other]
    assert {lift.target for lift in lifts} == {TARGET}


def test_a_site_lift_with_no_listed_time_stays_undated(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess
):
    """
    Pins that a release `bun info` lists no time for reads an empty age.
    """
    checkout({"package.json": dumps({"devDependencies": {"@types/node": "26.6.5"}})})
    fp.register(
        ["bun", "--no-orphans", "outdated", "--config=.mise/bunfig.toml"],
        stdout = "| @types/node (dev) | 26.6.5 | 26.6.5 | 26.7.0 |"
    )
    fp.register(
        ["bun", "--no-orphans", "info", "@types/node", "time", "--json"],
        stdout = dumps({"created": "2020-01-01T00:00:00Z"})
    )

    assert [lift.released for lift in SiteLifts.read().lifts] == [None]


@mark.parametrize(
    ("comment", "current"),
    [
        param(" # v4.2.2", "v4.2.2", id="the-version-comment"),
        param("", PINNED, id="no-comment")
    ]
)
def test_an_action_lift_reads_its_current_version_from_the_comment_on_its_pin(
    capsys   : CaptureFixture[str],
    checkout : Callable[[Mapping[str, str]], None],
    comment  : str,
    current  : str,
    pinact   : None
):
    """
    Pins the version a commit pin reads as, the commit itself where no
    comment follows it, that the lift moves it to the commit and the version
    `pinact` writes, and that read-only runs capture `pinact` output off
    standard error.
    """
    checkout(
        {
            ".github/workflows/ci.yml": dedent(
                f"""\
                name: CI
                on: push
                jobs:
                  check:
                    runs-on: ubuntu-latest
                    steps:
                      - uses: actions/checkout@{PINNED}{comment}
                """
            )
        }
    )

    (lift,)  = ActionLifts.read().lifts
    captured = capsys.readouterr()

    assert (lift.current, lift.newest, lift.target) == (current, "v5.0.0", TARGET)
    assert lift.home == Path(".github")
    assert captured.out == ""
    assert captured.err == ""


@mark.parametrize(
    ("holds", "trying", "last"),
    [
        param({}, False, "2.0.0", id="the-table"),
        param(
            {"b": "the reason"},
            False,
            "Leaving b at 1.0.0, because the reason",
            id = "the-line-on-a-hold"
        ),
        param({}, True, "Every lift not held passes mise ci", id="the-verdict")
    ]
)
def test_a_lift_flushes_what_it_prints_before_the_write_starts(
    holds       : dict[str, str],
    last        : str,
    monkeypatch : MonkeyPatch,
    trying      : bool
):
    """
    Pins that what the task prints reaches a piped standard output before
    the commands of a write print into the same pipe.
    """
    piped   = BytesIO()
    reached = []

    monkeypatch.setattr("sys.stdout", TextIOWrapper(piped, encoding="utf-8"))
    monkeypatch.setattr(
        Lifts,
        "tried",
        lambda self, logs: Trial(
            attempts = (Attempt(held=(), log=logs / "whole.log", passed=True),)
        )
    )
    monkeypatch.setattr(
        Lifts,
        "write",
        lambda self, checkout: reached.extend(
            (
                piped.getvalue()
                     .decode()
                     .splitlines()
            )
        )
    )

    lifts_of(
        lift_of("a 1.0.0 2.0.0"),
        lift_of("b 1.0.0 2.0.0"),
        holds = holds
    ).lift(held=(), trying=trying, writing=True)

    assert last in reached[-1]


def test_a_site_override_lifts_in_place_without_a_bun_outdated_row(
    checkout : Callable,
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Keeps transitive pins out of direct dependencies and respects the age
    window.
    """
    manifest = {
        "devDependencies" : {"@types/node": "26.6.5"},
        "overrides"       : {"@xmldom/xmldom": "0.9.10", "glob": "14.0.8"}
    }
    checkout({"package.json": dumps(manifest)})
    fp.register(["bun", "--no-orphans", "outdated", "--config=.mise/bunfig.toml"])
    for name, version, latest in (
        ("@xmldom/xmldom", "0.9.12", "0.9.13"),
        ("glob", "14.0.9", "14.0.10")
    ):
        fp.register(
            ["bun", "--no-orphans", "info", name, "time", "--json"],
            stdout = dumps(
                {
                    "created" : "2020-01-01T00:00:00Z",
                    latest    : datetime.now(UTC).isoformat(),
                    version   : "2025-01-01T00:00:00Z"
                }
            )
        )
        fp.register(
            ["bun", "--no-orphans", "info", name, "dist-tags", "--json"],
            stdout = dumps({"latest": latest})
        )
    site = SiteLifts.read()
    assert [(lift.name, lift.newest) for lift in site.lifts] == [
        ("@xmldom/xmldom", "0.9.12"),
        ("glob", "14.0.9")
    ]
    assert [wait.version for wait in site.waiting] == ["0.9.13", "14.0.10"]
    site.holding({"glob"}).write(Checkout(root=tmp_path))
    manifest["overrides"]["@xmldom/xmldom"] = "0.9.12"
    assert loads(Path("package.json").read_text()) == manifest


def test_a_site_package_named_for_the_deployer_takes_the_manifests_route(
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Pins that the home of a lift rather than its name decides its route, so
    a `wrangler` in the site's manifest goes through `bun update` and reads
    no deploy step, which `tmp_path` leaves absent.
    """
    fp.register(
        [
            "bun", "--no-orphans", "update", "--latest",
            "--exact", "--lockfile-only", "--config=.mise/bunfig.toml", "wrangler"
        ]
    )

    SiteLifts(
        lifts = (lift_of("wrangler 4.151.3 4.200.0", home=Path("package.json")),)
    ).write(Checkout(root=tmp_path))

    assert fp.call_count(["bun", "--no-orphans", "update", fp.any()]) == 1


def test_a_site_write_of_wrangler_alone_runs_no_bun_add(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Pins that a lift touching no site package leaves `bun` unstarted, which
    `fp` enforces by refusing any unregistered command.
    """
    path = Path(".github/workflows/pages.yml")

    checkout({str(path): WORKFLOW})

    SiteLifts(
        lifts = (lift_of("wrangler 4.151.3 4.200.0", home=path),)
    ).write(
        Checkout(root=tmp_path)
    )

    assert not list(fp.calls)


def test_a_site_write_pins_each_package_and_the_deploy_step(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Pins that each stable package goes through `bun update --latest` and
    each prerelease through `bun add` to the release its tag follows, each
    writing the manifest and the lockfile, and that the Wrangler release
    lands in the deploy step.
    """
    path = Path(".github/workflows/pages.yml")

    checkout({str(path): WORKFLOW})
    fp.register(
        [
            "bun", "--no-orphans", "update", "--latest",
            "--exact", "--lockfile-only", "--config=.mise/bunfig.toml", "oxlint"
        ]
    )
    fp.register(
        [
            "bun", "--no-orphans", "add",
            "--dev", "--exact", "--lockfile-only",
            "--config=.mise/bunfig.toml", "vitepress@2.0.0-alpha.21"
        ]
    )

    SiteLifts(
        lifts = (
            lift_of("oxlint 1.0.0 1.2.0", home=Path("package.json")),
            lift_of(
                pin  = "vitepress 2.0.0-alpha.20 2.0.0-alpha.21",
                home = Path("package.json")
            ),
            lift_of("wrangler 4.151.3 4.200.0", home=path)
        )
    ).write(Checkout(root=tmp_path))

    assert "wranglerVersion : 4.200.0\n" in (tmp_path / path).read_text(
        encoding = "utf-8"
    )


def test_a_trial_flushes_each_sentence_before_the_next_attempt_starts(
    monkeypatch: MonkeyPatch
):
    """
    Pins that a sentence reaches a piped standard output as its attempt ends
    rather than when the buffer fills, since each attempt runs for minutes.
    """
    piped   = BytesIO()
    printed = []

    def attempt(_: Lifts, held: tuple[Lift, ...], logs: Path) -> Attempt:
        """
        Records how many sentences had reached the pipe as the attempt
        began.
        """
        printed.append(piped.getvalue().count(b"records"))

        return Attempt(held=held, log=logs / "log", passed=False)

    monkeypatch.setattr("sys.stdout", TextIOWrapper(piped, encoding="utf-8"))
    monkeypatch.setattr(Lifts, "attempt", attempt)

    lifts_of(lift_of("a 1.0.0 2.0.0")).tried(Path("logs"))

    assert printed == [0, 1]


@mark.parametrize(
    ("versions", "highest"),
    [
        param("v1.2.3", "1.2.3", id="one-version"),
        param("v2.14.1, v2.14.1+cpu", "2.14.1", id="a-local-build-across-platforms"),
        param("v1.9.0, v1.10.0", "1.10.0", id="compared-as-versions-rather-than-text")
    ]
)
def test_the_dry_run_reads_the_highest_public_version_it_lists(
    highest  : str,
    versions : str
):
    """
    Pins how a package whose resolution forks across platforms reads.
    """
    assert PackageLifts.highest(versions) == highest


def test_a_trial_holding_a_package_another_lift_moves_names_that_lift(
    capsys   : CaptureFixture[str],
    clone    : Path,
    fp       : FakeProcess,
    relocked : Callable[..., None]
):
    """
    Pins that the attempt whose lock moves a held package ends as failed
    with the sentence in its log and no `mise ci`, reading the lockfile the
    clone holds, and that the trial carries on to the attempt holding the
    lift that moved it.
    """
    fp.pass_command(["git", fp.any()], occurrences=8)
    relocked(lock_of("a 2.0.0 b", "b 2.0.0"), "a")
    relocked(lock_of("a 1.0.0 b", "b 1.0.0"))

    for command in (
        ["mise", "run", "lock:sync"],
        ["mise", "run", "--continue-on-error", "repo:ci"]
    ):
        fp.register(command)

    trial = Lifts(
        found = (
            PackageLifts(lifts=(lift_of("a 1.0.0 2.0.0"), lift_of("b 1.0.0 2.0.0"))),
        )
    ).holding({"b"}).tried(clone / "data/lift")

    whole, *held = trial.attempts

    assert (whole.passed, [attempt.passed for attempt in held]) == (False, [True])
    assert (trial.status, trial.verdict) == (1, "The lift breaking the tree is a 2.0.0")
    assert (
        "`uv lock` moved b in uv.lock from the 1.0.0 it is held at to 2.0.0, so "
        "hold each lift depending on it as well: a"
    ) in whole.log.read_text(encoding="utf-8")
    assert fp.call_count(["mise", "run", "--continue-on-error", "repo:ci"]) == 1
    assert (clone / "uv.lock").read_text(encoding="utf-8") == "version = 1\n"
    assert capsys.readouterr().out.splitlines() == [
        attempt.sentence for attempt in trial.attempts
    ]


def test_a_write_moving_a_held_package_exits_1_with_every_file_as_it_stood(
    capsys   : CaptureFixture[str],
    checkout : Callable[[Mapping[str, str]], None],
    relocked : Callable[..., None],
    tmp_path : Path
):
    """
    Pins that `--write` reports the failure on standard error and through
    its exit status rather than as an uncaught error, with the line saying
    the pin stays still true of the checkout.
    """
    before = lock_of("a 1.0.0", "b 1.0.0")

    checkout({"uv.lock": before})
    relocked(lock_of("a 2.0.0 b", "b 2.0.0"), "a")

    lifts = Lifts(
        found = (
            PackageLifts(lifts=(lift_of("a 1.0.0 2.0.0"), lift_of("b 1.0.0 2.0.0"))),
        )
    )

    assert lifts.lift(held=("b",), trying=False, writing=True) == 1

    printed = capsys.readouterr()

    assert "Leaving b at 1.0.0, because `--hold` names it for this run" in printed.out
    assert printed.err.splitlines() == [
        "`uv lock` moved b in uv.lock from the 1.0.0 it is held at to 2.0.0, so "
        "hold each lift depending on it as well: a",
        "The write stops with every file as it stood"
    ]
    assert (tmp_path / "uv.lock").read_text(encoding="utf-8") == before


def test_a_write_stops_at_the_first_command_failing(fp: FakeProcess, tmp_path: Path):
    """
    Pins that a failing `lock:sync` ends the write.
    """
    fp.register(["mise", "run", "lock:sync"], returncode=1)

    with raises(CalledProcessError):
        lifts_of(lift_of("uv 0.12.13 0.13.0")).write(Checkout(root=tmp_path))

    assert [list(call) for call in fp.calls] == [["mise", "run", "lock:sync"]]


def test_an_action_at_its_latest_release_reads_as_no_lift(
    checkout : Callable[[Mapping[str, str]], None],
    pinact   : None
):
    """
    Pins that a pin `pinact` leaves on its commit is no lift.
    """
    checkout(
        {
            ".github/workflows/ci.yml": dedent(
                f"""\
                name: CI
                on: push
                jobs:
                  check:
                    runs-on: ubuntu-latest
                    steps:
                      - uses: actions/checkout@{TARGET} # v5.0.0
                """
            )
        }
    )

    assert ActionLifts.read().lifts == ()


def test_an_action_write_moves_the_commit_in_every_file_naming_it(
    checkout : Callable[[Mapping[str, str]], None],
    pinact   : None,
    tmp_path : Path
):
    """
    Pins that the write reaches each workflow and the composite action, and
    leaves a repository it does not name as it stands.
    """
    other    = "c" * 40
    action   = Path(".github/actions/provision/action.yml")
    workflow = Path(".github/workflows/ci.yml")

    checkout(
        {
            str(action): dedent(
                f"""\
                name: Provision
                description: Provisions.
                runs:
                  using: composite
                  steps:
                    - uses: actions/checkout@{PINNED}
                """
            ),

            str(workflow): dedent(
                f"""\
                name: CI
                on: push
                jobs:
                  check:
                    runs-on: ubuntu-latest
                    steps:
                      - uses: actions/checkout@{PINNED}
                      - uses: actions/checkout/sub@{PINNED}
                      - uses: actions/checkout-extra@{other}
                      - uses: other/action@{other}
                """
            )
        }
    )

    ActionLifts(
        lifts = (
            ActionLift(
                current = "v4",
                home    = Path(".github"),
                name    = "actions/checkout",
                newest  = "v5",
                pinned  = PINNED,
                target  = TARGET
            ),
        )
    ).write(Checkout(root=tmp_path))

    written = (tmp_path / workflow).read_text(encoding="utf-8")

    assert f"actions/checkout@{TARGET} # v5.0.0" in (tmp_path / action).read_text(
        encoding = "utf-8"
    )
    assert f"actions/checkout@{TARGET} # v5.0.0" in written
    assert f"actions/checkout/sub@{TARGET} # v5.0.0" in written
    assert f"actions/checkout-extra@{other}" in written
    assert f"other/action@{other}" in written


def test_an_alert_list_reads_every_page_of_open_alerts(fp: FakeProcess):
    """
    Pins the request for open alerts and that the pages `--slurp` nests read
    as one list, each alert reading the fields Dependabot nests.
    """
    fp.register(ALERTS, stdout=dumps([[alert_of()], [alert_of(patched=None)]]))

    first, second = Alert.listed()

    assert (first.advisory, first.ecosystem, first.package, first.patched) == (
        "GHSA-xmj3-9gf7-h52w", "pip", "setuptools",
        Version("84.1.0")
    )
    assert second.patched is None


def test_an_empty_holds_table_reads_as_no_hold_and_leaves_every_lift_to_run(
    capsys      : CaptureFixture[str],
    checkout    : Callable[[Mapping[str, str]], None],
    fp          : FakeProcess,
    monkeypatch : MonkeyPatch
):
    """
    Pins that the `[holds]` table holding no entry reads as no pin held,
    so the table lists the lift, no line leaves it where it stands, and no
    name exits 2.
    """
    checkout({".mise/holds.toml": "[holds]\n"})
    fp.register(ALERTS, stdout=dumps([[]]))
    monkeypatch.setattr(Lifts, "managers", (Reporting,))

    lifts = Lifts.read()

    assert lifts.holds == {}
    assert lifts.lift(held=(), trying=False, writing=False) == 0

    printed = capsys.readouterr().out

    assert "setuptools" in printed and "Leaving" not in printed


@mark.parametrize(
    ("lift", "lines"),
    [
        param(
            lift_of("mise 2026.9.18 2026.10.25"),
            [(".mise/config.toml", 'min_version = "2026.10.25"')],
            id = "mise-as-the-floor"
        ),
        param(
            lift_of("uv 0.12.13 0.13.0"),
            [("pyproject.toml", 'required-version              = "==0.13.0"')],
            id = "uv-beside-its-required-version"
        ),
        param(
            lift_of("node 26.12.1 26.13.0"),
            [(".mise/config.toml", 'node   = "26.12.1"')],
            id = "a-tool-with-no-home-but-the-config"
        ),
        param(
            lift_of("python 3.14.6 3.14.10"),
            [
                (".mise/tasks/repo/tool.py", '# requires-python = ">=3.14"'),
                ("pyproject.toml", 'requires-python = ">=3.14"')
            ],
            id = "python-within-its-minor"
        ),
        param(
            lift_of("python 3.14.6 3.15.1"),
            [
                (".mise/tasks/repo/tool.py", '# requires-python = ">=3.15"'),
                ("pyproject.toml", 'requires-python = ">=3.15"'),
                ("pyproject.toml", 'target-version = "3.15"')
            ],
            id = "python-to-another-minor"
        )
    ]
)
def test_a_tool_write_reaches_every_home_audit_holds_the_pin_to(
    checkout    : Callable[[Mapping[str, str]], None],
    fp          : FakeProcess,
    lift        : Lift,
    lines       : list[tuple[str, str]],
    manifest    : str,
    mise_config : str,
    tmp_path    : Path
):
    """
    Pins each line a lifted tool leaves in each file repeating it, a script
    declaring no `requires-python` staying as it stands, and that `mise
    upgrade --bump` alone writes the pin in `.mise/config.toml`, which the
    stand-in for it leaves as it stands.
    """
    scripts = QUIET | {".mise/tasks/repo/tool.py": SCRIPT}

    if not lift.floor:
        fp.register(["mise", "upgrade", "--bump", lift.name])

    checkout(
        scripts | {".mise/config.toml": mise_config, "pyproject.toml": manifest}
    )

    for script in scripts:
        (tmp_path / script).chmod(0o755)

    ToolLifts(lifts=(lift,)).write(Checkout(root=tmp_path))

    for path, line in lines:
        assert line in (tmp_path / path).read_text(encoding="utf-8")

    for script, written in QUIET.items():
        assert (tmp_path / script).read_text(encoding="utf-8") == written


def test_an_exact_pin_lift_writes_only_the_pin_it_names(
    checkout : Callable[[Mapping[str, str]], None],
    tmp_path : Path
):
    """
    Pins that a lift writes over the exact pin in the file declaring it,
    leaving a pin of another package with the same version as it stands.
    """
    checkout({"file": '["a==1.0.0", "b==1.0.0"]\n'})

    RequirementLifts(
        lifts = (lift_of("a 1.0.0 2.0.0", home=Path("file")),)
    ).write(Checkout(root=tmp_path))

    assert (tmp_path / "file").read_text(
        encoding = "utf-8"
    ) == '["a==2.0.0", "b==1.0.0"]\n'


@mark.parametrize(
    ("attempt", "sentence"),
    [
        param(
            Attempt(held=(), log=Path("whole.log"), passed=True),
            "The whole lift passes mise ci, as whole.log records",
            id = "whole-passing"
        ),
        param(
            Attempt(
                held   = (lift_of("uv 0.12.13 0.13.0"),),
                log    = Path("without-uv.log"),
                passed = False
            ),
            "The lift holding uv at 0.12.13 fails mise ci, as without-uv.log records",
            id = "holding-one-back-failing"
        ),
        param(
            Attempt(
                held = (
                    lift_of("vitest 5.0.5 6.0.0"),
                    lift_of("@vitest/coverage-v8 5.0.5 6.0.0")
                ),
                log    = Path("group.log"),
                passed = True
            ),
            "The lift holding vitest at 5.0.5 and @vitest/coverage-v8 at 5.0.5 passes "
            "mise ci, as group.log records",
            id = "holding-a-paired-group-back-passing"
        )
    ]
)
def test_an_attempt_says_what_it_found_and_where_its_log_sits(
    attempt  : Attempt,
    sentence : str
):
    """
    Pins the sentence a trial prints as each attempt ends.
    """
    assert attempt.sentence == sentence


@mark.parametrize(
    ("passed", "status", "verdict"),
    [
        param([True], 0, "Every lift not held passes mise ci", id="whole-passes"),
        param(
            [False, False, True],
            1,
            "The lift breaking the tree is b 2.0.0",
            id = "one-major-lift-breaks-it"
        ),
        param(
            [False, True, True],
            1,
            "The lift breaking the tree is a 2.0.0, b 2.0.0",
            id = "either-major-lift-breaks-it"
        ),
        param(
            [False, False, False],
            1,
            "No one pin held back lets mise ci pass",
            id = "no-one-pin-breaks-it"
        )
    ]
)
def test_a_trial_names_the_lift_breaking_the_tree(
    passed  : list[bool],
    status  : int,
    verdict : str
):
    """
    Pins the verdict and the exit status for each result the attempts reach,
    a lift being named where holding it back alone lets `mise ci` pass.
    """
    held  = [(), (lift_of("a 1.0.0 2.0.0"),), (lift_of("b 1.0.0 2.0.0"),)]
    trial = Trial(
        attempts = tuple(
            Attempt(held=lift, log=Path("log"), passed=result)
            for lift, result in zip(held, passed, strict=False)
        )
    )

    assert (trial.status, trial.verdict) == (status, verdict)


@mark.parametrize(
    ("lift", "rebuilt"),
    [
        param(lift_of("uv 0.12.13 0.13.0"), [], id="no-rebuild"),
        param(
            lift_of("python 3.14.6 3.15.1"),
            [
                ["mise", "x", "--", "uv", "venv", "--clear"],
                ["mise", "x", "--", "uv", "sync"]
            ],
            id = "rebuild-on-the-interpreter-the-lift-pins"
        ),
        param(
            lift_of("python 3.14.6 3.14.10"),
            [
                ["mise", "x", "--", "uv", "venv", "--clear"],
                ["mise", "x", "--", "uv", "sync"]
            ],
            id = "rebuild-within-the-minor"
        )
    ]
)
def test_a_write_syncs_the_lockfiles_after_every_manager_writes(
    fp       : FakeProcess,
    lift     : Lift,
    rebuilt  : list[list[str]],
    tmp_path : Path
):
    """
    Pins the order of the commands once the managers write, and the two that
    build `.venv` again where `python` moves.
    """
    commands = [["mise", "run", "lock:sync"]]

    for command in [*commands, *rebuilt]:
        fp.register(command)

    lifts_of(lift).write(Checkout(root=tmp_path))

    assert (tmp_path / "lifted.txt").read_text(encoding="utf-8") == lift.name
    assert [list(call) for call in fp.calls] == [*commands, *rebuilt]


def test_concurrently_returns_each_result_in_the_order_of_its_items():
    """
    Pins that the pool's results follow the items rather than the order the
    threads finish in.
    """
    assert concurrently([3, 1, 2], str) == ["3", "1", "2"]


@mark.parametrize(
    ("held", "log", "returncode", "passed"),
    [
        param((), "whole.log", 0, True, id="whole-passing"),
        param((), "whole.log", 1, False, id="whole-failing"),
        param(
            (lift_of("actions/checkout v4 v5", home=Path(".github")),),
            "without-actions-checkout.log",
            0,
            True,
            id = "holding-back-a-repository"
        ),
        param(
            (lift_of("vitest 5.0.5 6.0.0"), lift_of("@vitest/coverage-v8 5.0.5 6.0.0")),
            "without-vitest-@vitest-coverage-v8.log",
            0,
            True,
            id = "holding-back-a-paired-group"
        )
    ]
)
def test_an_attempt_runs_ci_in_a_clone_it_removes_and_keeps_its_log(
    clone       : Path,
    fp          : FakeProcess,
    held        : tuple[Lift, ...],
    log         : str,
    monkeypatch : MonkeyPatch,
    passed      : bool,
    returncode  : int
):
    """
    Pins that the lift lands in the scratch clone rather than the checkout,
    that the clone is gone once the attempt ends, and that the log, named
    for what the attempt holds back, keeps what each command printed.
    """
    scratch = clone / "data/scratch"
    scratch.mkdir(parents=True)
    monkeypatch.setattr("tempfile.tempdir", str(scratch))
    fp.pass_command(["git", fp.any()], occurrences=4)

    fp.register(["mise", "run", "lock:sync"])
    fp.register(
        ["mise", "run", "--continue-on-error", "repo:ci"],
        returncode = returncode,
        stdout     = "the suite printed\n"
    )

    attempt = lifts_of(lift_of("uv 0.12.13 0.13.0")).attempt(held, clone / "data/lift")

    assert attempt.passed is passed
    assert attempt.held == held
    assert attempt.log == clone / "data/lift" / log
    assert "the suite printed" in attempt.log.read_text(encoding="utf-8")
    assert not (clone / "lifted.txt").exists()
    assert not list(scratch.iterdir())


@mark.parametrize(
    ("held", "written"),
    [
        param([], ["a", "b", "vitest", "@vitest/coverage-v8"], id="nothing"),
        param(["a"], ["b", "vitest", "@vitest/coverage-v8"], id="one-pin"),
        param(["vitest", "@vitest/coverage-v8"], ["a", "b"], id="a-paired-group")
    ]
)
def test_an_attempt_holding_a_lift_back_writes_every_other_lift(
    clone       : Path,
    fp          : FakeProcess,
    held        : list[str],
    monkeypatch : MonkeyPatch,
    written     : list[str]
):
    """
    Pins that the attempt naming a lift leaves that lift's pin out of what
    it writes into the clone, which is what lets a passing attempt name
    it, and that an attempt holding a paired group leaves out every pin of
    the group.
    """
    lifted = []

    monkeypatch.setattr(
        Lifts,
        "write",
        lambda self, checkout: lifted.extend(lift.name for lift in self.lifts)
    )
    fp.pass_command(["git", fp.any()], occurrences=4)
    fp.register(["mise", "run", "--continue-on-error", "repo:ci"])

    lifts = lifts_of(
        lift_of("a 1.0.0 2.0.0"),
        lift_of("b 1.0.0 2.0.0"),
        lift_of("vitest 5.0.5 6.0.0"),
        lift_of("@vitest/coverage-v8 5.0.5 6.0.0")
    )

    lifts.attempt(
        tuple(lift for lift in lifts.lifts if lift.name in held),
        clone / "data/lift"
    )

    assert lifted == written


@mark.parametrize(
    ("lift", "mise_lock", "printed"),
    [
        param(
            lift_of("uv 0.12.13 0.13.0"),
            1,
            str(CalledProcessError(1, ("mise", "run", "lock:sync"))),
            id = "a-command-failing"
        ),
        param(
            lift_of("broken 1.0.0 2.0.0"),
            0,
            "`uv.lock` matches nothing",
            id = "a-home-refusing-the-write"
        )
    ]
)
def test_an_attempt_whose_write_fails_records_the_error_as_failing(
    clone     : Path,
    fp        : FakeProcess,
    lift      : Lift,
    mise_lock : int,
    printed   : str
):
    """
    Pins that a write failing either way ends the attempt as failed, with
    the error in its log rather than ending the task.
    """
    fp.pass_command(["git", fp.any()], occurrences=4)
    fp.register(["mise", "run", "lock:sync"], returncode=mise_lock)

    attempt = lifts_of(lift).attempt((), clone / "data/lift")

    assert attempt.passed is False
    assert printed in attempt.log.read_text(encoding="utf-8")


@mark.parametrize(
    ("passes", "attempted"),
    [
        param({(): True}, [()], id="a-passing-lift-holds-nothing-back"),
        param(
            {("a",): True, (): False},
            [(), ("a",)],
            id = "a-failing-lift-holds-back-each-major-lift-in-turn"
        )
    ]
)
def test_a_trial_holds_back_each_major_lift_only_after_the_whole_lift_fails(
    attempted   : list[tuple[str, ...]],
    capsys      : CaptureFixture[str],
    monkeypatch : MonkeyPatch,
    passes      : dict[tuple[str, ...], bool]
):
    """
    Pins the attempts a trial runs, in order, holding back only a major lift
    and a pin two major rows name just once, and that each attempt prints
    its sentence as it ends.
    """
    ran = []

    def attempt(_: Lifts, held: tuple[Lift, ...], logs: Path) -> Attempt:
        """
        Records the lifts held back and reads the result from `passes`.
        """
        names = tuple(lift.name for lift in held)
        ran.append(names)

        return Attempt(held=held, log=logs / "log", passed=passes[names])

    monkeypatch.setattr(Lifts, "attempt", attempt)

    lifts = lifts_of(
        lift_of("a 1.0.0 2.0.0"),
        lift_of("a 1.0.0 2.0.0", home=Path("pyproject.toml")),
        lift_of("b 1.0.0 1.1.0")
    )
    trial = lifts.tried(Path("logs"))

    assert ran == attempted
    assert [attempt.held for attempt in trial.attempts] == [
        (lifts.lifts[1],) if names else () for names in attempted
    ]
    assert capsys.readouterr().out.splitlines() == [
        attempt.sentence for attempt in trial.attempts
    ]


@mark.parametrize(
    ("rows", "attempted", "verdict"),
    [
        param(
            (lift_of("b 1.0.0 1.1.0"), lift_of("a 1.0.0 2.0.0")),
            [((), False), (("a",), True)],
            "The lift breaking the tree is a 2.0.0",
            id = "a-passing-major-hold-ends-the-trial"
        ),
        param(
            (
                lift_of("a 1.0.0 2.0.0"),
                lift_of("b 1.0.0 1.1.0"),
                lift_of("c 1.0.0 2.0.0")
            ),
            [((), False), (("a",), True), (("c",), False)],
            "The lift breaking the tree is a 2.0.0",
            id = "a-major-hold-passing-before-the-last-still-ends-the-trial"
        ),
        param(
            (
                lift_of("a 1.0.0 2.0.0"),
                lift_of("b 1.0.0 1.1.0"),
                lift_of("c 1.0.0 1.1.0")
            ),
            [((), False), (("a",), False), (("b",), True), (("c",), False)],
            "The lift breaking the tree is b 1.1.0",
            id = "a-non-major-pin-named-once-no-major-hold-passes"
        ),
        param(
            (
                lift_of("a 1.0.0 2.0.0"),
                lift_of("b 1.0.0 1.1.0"),
                lift_of("c 1.0.0 1.1.0")
            ),
            [((), False), (("a",), False), (("b",), False), (("c",), False)],
            "No one pin held back lets mise ci pass",
            id = "no-one-pin-held-back-passing"
        ),
        param(
            (
                lift_of("b 1.0.0 1.1.0"),
                lift_of("vitest 5.0.5 6.0.0"),
                lift_of("@vitest/coverage-v8 5.0.5 6.0.0")
            ),
            [((), False), (("vitest", "@vitest/coverage-v8"), True)],
            "The lift breaking the tree is vitest 6.0.0 and @vitest/coverage-v8 6.0.0",
            id = "a-paired-major-group-held-and-named-together"
        ),
        param(
            (
                lift_of("b 1.0.0 1.1.0"),
                lift_of("@zag-js/vue 1.0.0 1.1.0"),
                lift_of("@zag-js/slider 1.0.0 2.0.0")
            ),
            [((), False), (("@zag-js/vue", "@zag-js/slider"), True)],
            "The lift breaking the tree is @zag-js/vue 1.1.0 and @zag-js/slider 2.0.0",
            id = "a-group-with-one-major-member-counts-as-major"
        ),
        param(
            (
                lift_of("a 1.0.0 2.0.0"),
                lift_of("vitest 5.0.5 5.0.6"),
                lift_of("@vitest/coverage-v8 5.0.5 5.0.6")
            ),
            [((), False), (("a",), False), (("vitest", "@vitest/coverage-v8"), True)],
            "The lift breaking the tree is vitest 5.0.6 and @vitest/coverage-v8 5.0.6",
            id = "a-paired-non-major-group-held-and-named-together"
        ),
        param(
            (
                lift_of("a 1.0.0 2.0.0"),
                lift_of("a 1.5.0 1.6.0", home=Path("pyproject.toml")),
                lift_of("b 1.0.0 1.1.0")
            ),
            [((), False), (("a",), True)],
            "The lift breaking the tree is a 2.0.0",
            id = "a-pin-with-one-major-row-counts-as-major"
        )
    ]
)
def test_a_trial_holds_back_each_other_pin_once_no_major_hold_passes(
    attempted   : list[tuple[tuple[str, ...], bool]],
    capsys      : CaptureFixture[str],
    monkeypatch : MonkeyPatch,
    rows        : tuple[Lift, ...],
    verdict     : str
):
    """
    Pins the attempts a failing trial runs, in order, meaning each major
    lift, then each other pin only where no major hold passes, every pin of
    a paired group held back and named as one, and the verdict each result
    reaches.
    """
    passes = dict(attempted)
    ran    = []

    def attempt(_: Lifts, held: tuple[Lift, ...], logs: Path) -> Attempt:
        """
        Records the lifts held back and reads the result from `passes`.
        """
        names = tuple(lift.name for lift in held)
        ran.append(names)

        return Attempt(held=held, log=logs / "log", passed=passes[names])

    monkeypatch.setattr(Lifts, "attempt", attempt)

    trial = lifts_of(*rows).tried(Path("logs"))

    assert ran == list(passes)
    assert (trial.status, trial.verdict) == (1, verdict)
    assert capsys.readouterr().out.splitlines() == [
        attempt.sentence for attempt in trial.attempts
    ]


@mark.parametrize(
    ("held", "locked", "sentences"),
    [
        param(
            {"b"},
            lock_of("a 2.0.0 b", "b 2.0.0", "c 1.0.0 b", "d 2.0.0"),
            [
                "`uv lock` moved b in uv.lock from the 1.0.0 it is held at to 2.0.0, "
                "so hold each lift depending on it as well: a"
            ],
            id = "naming-each-lift-depending-on-it-and-no-other-package"
        ),
        param(
            {"b"},
            lock_of("a 2.0.0", "b 2.0.0", "d 2.0.0"),
            ["`uv lock` moved b in uv.lock from the 1.0.0 it is held at to 2.0.0"],
            id = "with-no-lift-depending-on-it"
        ),
        param(
            {"b"},
            lock_of("a 2.0.0", "d 2.0.0"),
            [
                "`uv lock` moved b in uv.lock from the 1.0.0 it is held at to no "
                "release"
            ],
            id = "leaving-the-lock"
        ),
        param(
            {"a", "b"},
            lock_of("a 3.0.0", "b 2.0.0", "d 2.0.0 a b"),
            [
                "`uv lock` moved a in uv.lock from the 1.0.0 it is held at to 3.0.0, "
                "so hold each lift depending on it as well: d",
                "`uv lock` moved b in uv.lock from the 1.0.0 it is held at to 2.0.0, "
                "so hold each lift depending on it as well: d"
            ],
            id = "each-on-a-line-of-its-own"
        )
    ]
)
def test_a_lock_write_puts_the_lock_back_and_raises_where_a_held_package_moves(
    held      : set[str],
    locked    : str,
    relocked  : Callable[..., None],
    sentences : list[str],
    tmp_path  : Path
):
    """
    Pins that the write compares each held package against the `uv.lock` the
    checkout then holds, raises a sentence on each one that moved, and puts
    the lockfile back as it stood.
    """
    lifts  = {name: lift_of(f"{name} 1.0.0 2.0.0") for name in "abd"}
    before = lock_of("a 1.0.0 b", "b 1.0.0", "d 1.0.0")
    file   = tmp_path / "uv.lock"

    file.write_text(before, encoding="utf-8")
    relocked(locked, *(name for name in lifts if name not in held))

    with raises(HeldPackageMoved) as caught:
        PackageLifts(lifts=tuple(lifts.values())).holding(held).write(
            Checkout(root=tmp_path)
        )

    assert str(caught.value).splitlines() == sentences
    assert file.read_text(encoding="utf-8") == before


@mark.parametrize(
    ("lift", "locked"),
    [
        param(
            lift_of("b 1.0.0 2.0.0"),
            lock_of("a 2.0.0 b", "b 1.0.0"),
            id = "one-release"
        ),
        param(
            lift_of("torch 2.14.1 2.15.0"),
            lock_of("a 2.0.0", "torch 2.14.0", "torch 2.14.1", "torch 2.14.1+cpu"),
            id = "a-fork-whose-highest-release-carries-a-local-version"
        )
    ]
)
def test_a_lock_write_keeps_the_new_lock_where_every_held_package_stays(
    lift     : Lift,
    locked   : str,
    relocked : Callable[..., None],
    tmp_path : Path
):
    """
    Pins that a held package still at its current release raises nothing
    and leaves the `uv.lock` the upgrade wrote, the highest public version
    of a forked package standing for its release as `PackageLifts.highest`
    reads it.
    """
    file = tmp_path / "uv.lock"

    file.write_text(lock_of("a 1.0.0", "b 1.0.0"), encoding="utf-8")
    relocked(locked, "a")

    PackageLifts(lifts=(lift_of("a 1.0.0 2.0.0"), lift)).holding({lift.name}).write(
        Checkout(root=tmp_path)
    )

    assert file.read_text(encoding="utf-8") == locked


def test_each_action_repository_reads_once_across_every_workflow_and_manifest(
    checkout : Callable[[Mapping[str, str]], None],
    pinact   : None
):
    """
    Pins that a step in a workflow, a step in the composite action, and a
    sub-action under one repository read as one lift of that repository, in
    the order of its name, and that a local action names none.
    """
    checkout(
        {
            ".github/actions/provision/action.yml": dedent(
                f"""\
                name: Provision
                description: Provisions.
                runs:
                  using: composite
                  steps:
                    - uses: actions/checkout@{PINNED}
                    - uses: github/codeql-action/upload-sarif@{PINNED}
                """
            ),

            ".github/workflows/ci.yml": dedent(
                f"""\
                name: CI
                on: push
                jobs:
                  check:
                    runs-on: ubuntu-latest
                    steps:
                      - uses: actions/checkout@{PINNED}
                      - uses: ./.github/actions/provision
                """
            )
        }
    )

    assert [lift.name for lift in ActionLifts.read().lifts] == [
        "actions/checkout", "github/codeql-action"
    ]


def test_holding_every_action_skips_pinact_while_other_lifts_still_write(
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Pins that holding the last action leaves another manager free to write
    without running an unfiltered `pinact`, which would move the held pin.
    """
    action = ActionLift(
        current = "v4",
        home    = Path(".github"),
        name    = "actions/checkout",
        newest  = "v5",
        pinned  = PINNED,
        target  = TARGET
    )
    fp.register(["mise", "run", "lock:sync"])

    Lifts(
        found = (ActionLifts(lifts=(action,)), Reporting.read())
    ).holding({action.name}).write(Checkout(root=tmp_path))

    assert (tmp_path / "lifted.txt").read_text(encoding="utf-8") == "setuptools"
    assert [list(call) for call in fp.calls] == [["mise", "run", "lock:sync"]]


def test_holding_leaves_out_only_the_lifts_it_names():
    """
    Pins that a held pin's lift drops out, on a manager and on the whole.
    """
    lifts = lifts_of(lift_of("a 1.0.0 2.0.0"), lift_of("b 1.0.0 2.0.0"))

    assert [lift.name for lift in lifts.holding({"a"}).lifts] == ["b"]
    assert [lift.name for lift in lifts.lifts] == ["a", "b"]


def test_only_the_lift_of_mise_itself_reads_the_running_mise(fp: FakeProcess):
    """
    Pins that a lift of any other pin is refused nothing, however far its
    newest release sits past the running mise, and runs no `mise --version`,
    which `fp` would raise on.
    """
    assert lifts_of(lift_of("uv 0.12.13 9999.0.0")).refused() == {}


def test_the_exact_pins_and_then_the_packages_write_before_every_other_manager():
    """
    Pins that `RequirementLifts` writes first, so each script's lockfile
    resolves against its new pins, and `PackageLifts` next, so a held
    package it finds moved stops the write before any other manager writes.
    """
    assert Lifts.managers[:2] == (RequirementLifts, PackageLifts)


def test_the_exact_pins_lag_the_resolution_of_each_group(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess,
    manifest : str,
    tmp_path : Path
):
    """
    Pins the build requirement, the build constraint resolved beside it, and
    a script's dependency each reading as a lift in the file declaring it,
    each dated by the release's first upload, in the order of their groups.
    Each group's compile receives the name of every pin it declares, a
    build constraint included, and a script declaring no dependency resolves
    nothing.
    """
    scripts = QUIET | {".mise/tasks/repo/tool.py": SCRIPT}

    checkout(scripts | {"pyproject.toml": manifest})

    for script in scripts:
        (tmp_path / script).chmod(0o755)

    received = []

    fp.register(
        [*COMPILE, "-"],
        occurrences    = 2,
        stdin_callable = received.append,
        stdout         = pylock_of(
            ("hatchling", "1.33.0"),
            ("packaging", "26.4"),
            ("pyyaml", "6.0.3")
        )
    )

    lifts = RequirementLifts.read().lifts

    assert sorted(received) == ["hatchling\npackaging", "pyyaml"]
    assert [(lift.home, lift.name, lift.current, lift.newest) for lift in lifts] == [
        (Path("pyproject.toml"), "hatchling", "1.32.4", "1.33.0"),
        (Path("pyproject.toml"), "packaging", "26.3", "26.4"),
        (Path(".mise/tasks/repo/tool.py"), "pyyaml", "6.0.2", "6.0.3")
    ]
    assert lifts[0].released == datetime(2026, 10, 1, tzinfo=UTC)


def test_the_holds_read_each_pin_beside_its_reason(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the record reads the `[holds]` table of `.mise/holds.toml`.
    """
    checkout({".mise/holds.toml": '[holds]\nuv = "the reason"\n'})

    assert Holds.read().reasons == {"uv": "the reason"}


@mark.parametrize(
    ("lockfile", "options"),
    [
        param(Path("uv.lock"), (), id="the-project"),
        param(
            Path(".mise/tasks/gha/brief.py.lock"),
            ("--script", ".mise/tasks/gha/brief.py"),
            id = "a-script"
        )
    ]
)
def test_a_lock_names_the_script_beside_a_script_lockfile(
    lockfile : Path,
    options  : tuple[str, ...]
):
    """
    Pins the options pointing `uv lock` at each kind of lockfile.
    """
    assert PackageLifts.locking(lockfile) == options


def test_the_locked_packages_read_each_update_the_dry_run_names(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess
):
    """
    Pins that each `Update` line reads as a lift of `uv.lock`, dated through
    the lockfile compiled for the newest releases alone, whereas a line
    adding or removing a package names none.
    """
    checkout({})
    fp.register(
        DRY_RUN,
        stderr = dedent(
            """\
            Resolved 143 packages in 12ms
            Add onnx v1.0.0
            Remove old-package v0.1.0
            Update setuptools v84.0.0 -> v84.2.1
            Update torch v2.14.1, v2.14.1+cpu -> v2.15.0, v2.15.0+cpu
            """
        )
    )
    fp.register(
        [*COMPILE, "--no-deps", "-"],
        stdout = pylock_of(("setuptools", "84.2.1"), ("torch", "2.15.0"))
    )

    lifts = PackageLifts.read().lifts

    assert [(lift.name, lift.current, lift.newest) for lift in lifts] == [
        ("setuptools", "84.0.0", "84.2.1"),
        ("torch", "2.14.1", "2.15.0")
    ]
    assert lifts[0].released == datetime(2026, 10, 1, tzinfo=UTC)


@mark.parametrize(
    ("trying", "writing"),
    [param(True, False, id="a-trial"), param(False, True, id="a-write")]
)
@mark.parametrize(
    ("running", "taken", "leaving"),
    [
        param(
            "2026.11.0",
            ["uv"],
            [
                "Leaving mise at 2026.9.18, because the running mise 2026.11.0 refuses "
                "a `min_version` of 2026.11.1 until `mise self-update` moves it"
            ],
            id = "a-running-mise-older-than-the-newest-release"
        ),
        param(
            "2026.9.18",
            ["uv"],
            [
                "Leaving mise at 2026.9.18, because the running mise 2026.9.18 refuses "
                "a `min_version` of 2026.11.1 until `mise self-update` moves it"
            ],
            id = "a-running-mise-older-by-number-though-not-by-spelling"
        ),
        param(
            "2026.11.1",
            ["mise", "uv"],
            [],
            id = "a-running-mise-at-the-newest-release"
        )
    ]
)
def test_a_lift_leaves_its_floor_while_the_running_mise_lags_the_newest_release(
    capsys      : CaptureFixture[str],
    fp          : FakeProcess,
    leaving     : list[str],
    monkeypatch : MonkeyPatch,
    running     : str,
    taken       : list[str],
    tmp_path    : Path,
    trying      : bool,
    writing     : bool
):
    """
    Pins that a running mise older than the newest release leaves the lift
    of `min_version` out of a trial and of a write, each taking every other
    lift, beside a line naming `mise self-update`, whereas a running mise at
    the newest release takes it.
    """
    lifted = []

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        Lifts,
        "tried",
        lambda self, logs: lifted.extend(lift.name for lift in self.lifts) or Trial(
            attempts = (Attempt(held=(), log=logs / "whole.log", passed=True),)
        )
    )
    monkeypatch.setattr(
        Lifts,
        "write",
        lambda self, checkout: lifted.extend(lift.name for lift in self.lifts)
    )
    fp.register(["mise", "--version"], stdout=f"{running} macos-arm64 (2026-10-31)\n")

    lifts = lifts_of(lift_of("mise 2026.9.18 2026.11.1"), lift_of("uv 0.12.13 0.13.0"))

    assert lifts.lift(held=(), trying=trying, writing=writing) == 0
    assert lifted == taken
    assert [
        line for line in capsys.readouterr().out.splitlines()
        if line.startswith("Leaving")
    ] == leaving


@mark.usefixtures("refused")
def test_a_lift_with_only_a_floor_past_the_running_mise_neither_tries_nor_writes(
    capsys : CaptureFixture[str],
    fp     : FakeProcess
):
    """
    Pins that no scratch clone and no lockfile run starts where the floor
    the running mise refuses is the one lift, whose line still names `mise
    self-update`.
    """
    fp.register(["mise", "--version"], stdout="2026.10.25 macos-arm64 (2026-10-31)\n")

    lifts = lifts_of(lift_of("mise 2026.9.18 2026.11.1"))

    assert lifts.lift(held=(), trying=True, writing=True) == 0
    assert "`mise self-update`" in capsys.readouterr().out


def test_the_locked_packages_read_the_lockfile_beside_each_script_keeping_one(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Pins that the dry run reaches each script keeping a lockfile through
    `--script`, each `Update` line reading as a lift homed in that lockfile,
    whereas a script keeping none starts no dry run, which `fp` refuses.
    """
    scripts = QUIET | {".mise/tasks/repo/tool.py": SCRIPT}

    checkout(scripts | {".mise/tasks/repo/tool.py.lock": lock_of("pyyaml 6.0.2")})

    for script in scripts:
        (tmp_path / script).chmod(0o755)

    fp.register(DRY_RUN, stderr="Resolved 143 packages in 12ms\n")
    fp.register(
        [*DRY_RUN, "--script", ".mise/tasks/repo/tool.py"],
        stderr = "Resolved 1 package in 3ms\nUpdate pyyaml v6.0.2 -> v6.0.3\n"
    )
    fp.register([*COMPILE, "--no-deps", "-"], stdout=pylock_of(("pyyaml", "6.0.3")))

    lifts = PackageLifts.read().lifts

    assert [(lift.home, lift.name, lift.current, lift.newest) for lift in lifts] == [
        (Path(".mise/tasks/repo/tool.py.lock"), "pyyaml", "6.0.2", "6.0.3")
    ]


@mark.parametrize(
    ("trying", "writing", "passing", "status", "tried", "wrote"),
    [
        param(False, False, True, 0, False, False, id="report-alone"),
        param(True, False, True, 0, True, False, id="try-alone"),
        param(False, True, True, 0, False, True, id="write-alone"),
        param(True, True, True, 0, True, True, id="write-after-a-passing-trial"),
        param(True, True, False, 1, True, False, id="no-write-after-a-failing-trial"),
        param(True, False, False, 1, True, False, id="try-failing-alone")
    ]
)
def test_a_lift_tries_and_writes_as_its_flags_ask(
    monkeypatch : MonkeyPatch,
    passing     : bool,
    status      : int,
    tmp_path    : Path,
    tried       : bool,
    trying      : bool,
    wrote       : bool,
    writing     : bool
):
    """
    Pins the exit status and the two steps each flag runs, the write running
    only after a passing trial where both are given.
    """
    calls = []

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        Lifts,
        "tried",
        lambda self, logs: calls.append(("tried", logs)) or Trial(
            attempts = (Attempt(held=(), log=logs / "whole.log", passed=passing),)
        )
    )
    monkeypatch.setattr(
        Lifts,
        "write",
        lambda self, checkout: calls.append(("wrote", checkout.root))
    )

    lifts = lifts_of(lift_of("uv 0.12.13 0.13.0"))

    assert lifts.lift(held=(), trying=trying, writing=writing) == status
    assert calls == [
        *([("tried", Path(".cache/lift"))] if tried else []),
        *([("wrote", tmp_path)] if wrote else [])
    ]


def test_the_site_lags_the_latest_release_bun_draws_for_each_pin(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess
):
    """
    Pins that a pin reads the `Latest` cell of its row, a prerelease pin the
    dist-tag it follows, and the Wrangler pin its `latest` dist-tag, whereas
    a pin in no row or at its newest release names no lift, and that the
    report dates each lift.
    """
    checkout(
        {".github/workflows/pages.yml": WORKFLOW, "package.json": SITE}
    )
    fp.register(
        ["bun", "--no-orphans", "outdated", "--config=.mise/bunfig.toml"],
        stdout = dedent(
            """\
            |--------------------------------------------------------|
            | Package                    | Current | Update | Latest |
            |----------------------------|---------|--------|--------|
            | @types/node (dev)          | 26.6.5  | 26.6.5 | 26.7.0 |
            |----------------------------|---------|--------|--------|
            | oxlint (dev)               | 1.0.0   | 1.0.0  | 1.2.0 * |
            |----------------------------|---------|--------|--------|
            | vitepress (dev)            | 2.0.0-alpha.20 | 2.0.0-alpha.20 | 1.6.4 |
            |----------------------------|---------|--------|--------|
            """
        )
    )
    fp.register(
        ["bun", "--no-orphans", "info", "vitepress", "dist-tags", "--json"],
        stdout = dumps({"latest": "1.6.4", "next": "2.0.0-alpha.21"})
    )
    fp.register(
        ["bun", "--no-orphans", "info", "wrangler", "dist-tags", "--json"],
        stdout = dumps({"latest": "4.200.0"})
    )

    fresh = datetime.now(UTC) - timedelta(hours=2)

    fp.register(
        ["bun", "--no-orphans", "info", "oxlint", "time", "--json"],
        stdout = dumps(
            {
                "1.2.0"      : "2026-10-01T00:00:00Z",
                "created"    : "2020-01-01T00:00:00Z",
                "1.3.0"      : fresh.isoformat(),
                "1.4.0-rc.1" : fresh.isoformat()
            }
        )
    )

    for name, newest in (
        ("@types/node", "26.7.0"),
        ("vitepress", "2.0.0-alpha.21"),
        ("wrangler", "4.200.0")
    ):
        fp.register(
            ["bun", "--no-orphans", "info", name, "time", "--json"],
            stdout = dumps(
                {"created": "2020-01-01T00:00:00Z", newest: "2026-10-01T00:00:00Z"}
            )
        )

    site  = SiteLifts.read()
    lifts = site.lifts

    assert [(wait.name, wait.version) for wait in site.waiting] == [("oxlint", "1.3.0")]
    assert [(lift.home, lift.name, lift.current, lift.newest) for lift in lifts] == [
        (Path("package.json"), "@types/node", "26.6.5", "26.7.0"),
        (Path("package.json"), "oxlint", "1.0.0", "1.2.0"),
        (Path("package.json"), "vitepress", "2.0.0-alpha.20", "2.0.0-alpha.21"),
        (Path(".github/workflows/pages.yml"), "wrangler", "4.151.3", "4.200.0")
    ]
    assert {lift.released for lift in lifts} == {datetime(2026, 10, 1, tzinfo=UTC)}


def test_the_site_lists_young_tags_as_waiting_when_no_lift_qualifies(
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess
):
    """
    Pins that a prerelease tag and the deployer's latest tag both wait for
    the window even when neither appears in the report from `bun outdated`.
    """
    checkout({".github/workflows/pages.yml": WORKFLOW, "package.json": SITE})
    fp.register(
        ["bun", "--no-orphans", "outdated", "--config=.mise/bunfig.toml"],
        stdout = ""
    )
    fresh = datetime.now(UTC) - timedelta(hours=1)

    for name, tag, version in (
        ("vitepress", "next", "2.0.0-alpha.21"),
        ("wrangler", "latest", "4.200.0")
    ):
        fp.register(
            ["bun", "--no-orphans", "info", name, "dist-tags", "--json"],
            stdout = dumps({tag: version})
        )
        fp.register(
            ["bun", "--no-orphans", "info", name, "time", "--json"],
            stdout = dumps({version: fresh.isoformat()})
        )

    site = SiteLifts.read()

    assert site.lifts == ()
    assert [(row.name, row.version, row.released) for row in site.waiting] == [
        ("vitepress", "2.0.0-alpha.21", fresh),
        ("wrangler", "4.200.0", fresh)
    ]


@mark.parametrize(
    ("holds", "held", "named"),
    [
        param({}, ("nope",), "nope", id="a-run-hold-the-table-does-not-list"),
        param(
            {"nope": "the reason"},
            (),
            "nope",
            id = "a-file-hold-the-table-does-not-list"
        ),
        param(
            {"z": "the reason"},
            ("nope",),
            "nope, z",
            id = "every-unlisted-name-in-sorted-order"
        )
    ]
)
@mark.usefixtures("refused")
def test_a_hold_naming_no_listed_pin_exits_2_before_any_trial_or_write(
    capsys : CaptureFixture[str],
    held   : tuple[str, ...],
    holds  : dict[str, str],
    named  : str
):
    """
    Pins status 2 for a name the table does not list, along either route,
    with neither step running and the message on standard error.
    """
    lifts = lifts_of(lift_of("a 1.0.0 2.0.0"), holds=holds)

    assert lifts.lift(held=held, trying=True, writing=True) == 2
    assert f"no pin named {named} to hold" in capsys.readouterr().err


@mark.parametrize(
    ("lifts", "printed"),
    [
        param(
            lifts_of(),
            "Every pin stands at its newest release\n",
            id = "no-lift-at-all"
        ),
        param(
            lifts_of(lift_of("a 1.0.0 2.0.0"), holds={"a": "the reason"}),
            "Leaving a at 1.0.0, because the reason\n",
            id = "every-lift-held"
        )
    ]
)
@mark.usefixtures("refused")
def test_a_lift_with_nothing_left_to_lift_neither_tries_nor_writes(
    capsys  : CaptureFixture[str],
    lifts   : Lifts,
    printed : str
):
    """
    Pins that no scratch clone and no lockfile run starts where nothing
    remains to lift, which the status and the output report plainly.
    """
    assert lifts.lift(held=(), trying=True, writing=True) == 0
    assert capsys.readouterr().out.endswith(printed)


def test_the_table_prints_one_markdown_row_per_lift(snapshot: SnapshotAssertion):
    """
    Pins the columns a row gives, an empty cell for a release no manager
    dates, and the shape that pastes into a pull request as it prints.
    """
    checked = datetime(2026, 10, 4, tzinfo=UTC)

    table = lifts_of(
        lift_of(
            checked  = checked,
            clears   = ("GHSA-xmj3-9gf7-h52w", "GHSA-other"),
            pin      = "setuptools 84.0.0 84.2.1",
            released = checked - timedelta(days=12, hours=1)
        ),
        lift_of(
            checked = checked,
            pin     = "python 3.14.6 3.15.1",
            home    = Path(".mise/config.toml")
        ),
        lift_of(
            checked  = checked,
            pin      = f"actions/checkout {PINNED} v5.0.0",
            home     = Path(".github"),
            released = checked - timedelta(hours=1)
        )
    ).table

    assert table_text(table) == snapshot


def test_the_tools_read_each_entry_naming_a_newer_release_beside_the_floor(
    checkout    : Callable[[Mapping[str, str]], None],
    fp          : FakeProcess,
    mise_config : str
):
    """
    Pins the two reports `mise outdated` gives, the project's and the
    floor's under the `aqua:` name it takes, each in the order of the name
    mise gives it. An entry naming no bump is left out, and a release `mise
    ls-remote` lists no time for reads an empty age.
    """
    checkout({".mise/config.toml": mise_config})
    fp.register(
        ["mise", "outdated", "--bump", "--json", "--local"],
        stdout = dumps(
            {
                "node" : {"bump": None, "requested": "26.12.1"},
                "uv"   : {"bump": "0.13.0", "requested": "0.12.13"}
            }
        )
    )
    fp.register(
        ["mise", "outdated", "--bump", "--json", "aqua:jdx/mise@2026.9.18"],
        stdout = dumps(
            {"aqua:jdx/mise": {"bump": "2026.10.25", "requested": "2026.9.18"}}
        )
    )
    fp.register(
        ["mise", "ls", "--local", "--json"],
        stdout = dumps(
            {
                "node" : [{"requested_version": "26.12.1"}],
                "uv"   : [{"requested_version": "0.12.13"}]
            }
        )
    )
    when = datetime.now(UTC) - timedelta(hours=1)

    fp.register(
        ["mise", "ls-remote", "--json", "--minimum-release-age", "0", "aqua:jdx/mise"],
        stdout = dumps(
            [
                {"created_at": "2026-10-01T00:00:00Z", "version": "2026.10.25"},
                {"created_at": when.isoformat(), "version": "2026.10.26"}
            ]
        )
    )
    fp.register(
        ["mise", "ls-remote", "--json", "--minimum-release-age", "0", "node"],
        stdout = dumps([{"created_at": "2026-01-01T00:00:00Z", "version": "26.12.1"}])
    )
    fp.register(
        ["mise", "ls-remote", "--json", "--minimum-release-age", "0", "uv"],
        stdout = dumps(
            [
                {"created_at": "2026-10-01T00:00:00Z", "version": "0.13.0"},
                {"created_at": when.isoformat(), "version": "0.13.1"},
                {"created_at": when.isoformat(), "version": "0.14.0-rc.1"}
            ]
        )
    )
    fp.register(
        ["mise", "ls-remote", "--json", "aqua:jdx/mise", "2026.10.25"],
        stdout = dumps([{"version": "2026.10.25"}])
    )
    fp.register(
        ["mise", "ls-remote", "--json", "uv", "0.13.0"],
        stdout = dumps(
            [
                {"created_at": "2026-01-01T00:00:00Z", "version": "0.13.0-rc.1"},
                {"created_at": "2026-10-01T00:00:00Z", "version": "0.13.0"}
            ]
        )
    )

    tools     = ToolLifts.read()
    floor, uv = tools.lifts

    assert [(wait.name, wait.version) for wait in tools.waiting] == [
        ("mise", "2026.10.26"),
        ("uv", "0.13.1")
    ]
    assert tools.waiting[0].cells[2] == f"{when + timedelta(days=3):%Y-%m-%d %H:%M} UTC"

    assert (floor.name, floor.current, floor.newest, floor.released) == (
        "mise", "2026.9.18", "2026.10.25", None
    )
    assert (uv.name, uv.current, uv.newest, uv.released) == (
        "uv", "0.12.13", "0.13.0",
        datetime(2026, 10, 1, tzinfo=UTC)
    )
    assert uv.home == Path(".mise/config.toml")


@mark.parametrize("tool", ["hk", "cargo:hk"])
def test_an_hk_upgrade_moves_both_package_references_and_the_other_platform(
    checkout : Callable,
    fp       : FakeProcess,
    tmp_path : Path,
    tool     : str
):
    """
    Simulates mise updating the active installation and checks every other
    pin.
    """
    config = "\n".join(
        f'{key} = {{ version = "{version}" }}'
        for key, version in (
            ("hk", "1.58.2" if tool == "hk" else "1.58.1"),
            ('"cargo:hk"', "1.58.2" if tool == "cargo:hk" else "1.58.1")
        )
    )
    package = "package://github.com/jdx/hk/releases/download/v1.58.1/hk@1.58.1"
    hooks   = f'amends "{package}#/Config.pkl"\nimport "{package}#/Builtins.pkl"\n'
    checkout({".mise/config.toml": config, "hk.pkl": hooks})
    fp.register(["mise", "upgrade", "--bump", tool])
    ToolLifts(lifts=(lift_of(f"{tool} 1.58.1 1.58.2"),)).write(Checkout(root=tmp_path))
    assert Path("hk.pkl").read_text() == hooks.replace("1.58.1", "1.58.2")
    assert Path(".mise/config.toml").read_text() == config.replace("1.58.1", "1.58.2")


def test_the_tools_upgrade_through_one_mise_command(
    fp       : FakeProcess,
    tmp_path : Path
):
    """
    Pins that every lifted tool but the floor goes through one `mise upgrade
    --bump`, which writes each pin and its lock entry.
    """
    fp.register(["mise", "upgrade", "--bump", "node", "zizmor"])

    ToolLifts(
        lifts = (lift_of("node 26.12.1 26.13.0"), lift_of("zizmor 1.31.0 1.32.0"))
    ).write(Checkout(root=tmp_path))

    assert fp.call_count(["mise", "upgrade", fp.any()]) == 1


def test_the_tools_write_after_every_manager_that_runs_uv():
    """
    Pins that `ToolLifts` writes last, since it moves the `required-version`
    every `uv` command an earlier manager starts runs under.
    """
    assert Lifts.managers[-1] is ToolLifts
