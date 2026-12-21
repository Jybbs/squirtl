"""
Defines what the `repo:lift` task reads and writes, meaning `Lift`, one
pin beside the newest release of what it pins, and each `Manager` reading
one kind of pin through the commands of the tool that resolves it. `Lifts`
gathers every manager's lifts into the table the task prints, then tries all
but the pins `Holds` keeps in a scratch clone as a `Trial` and writes them
into a `Checkout`.
"""

from abc                import ABC, abstractmethod
from collections.abc    import Callable, Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime           import UTC, datetime, timedelta
from io                 import TextIOBase
from itertools          import chain
from json               import loads as loads_json
from operator           import attrgetter, methodcaller
from os                 import environ, pathsep
from packaging.requirements import Requirement
from packaging.utils        import canonicalize_name
from packaging.version      import InvalidVersion, Version
from pathlib                import Path
from pydantic               import AliasPath, Field, InstanceOf, TypeAdapter
from re           import Match, Pattern, compile, escape, finditer, subn
from rich.box     import MARKDOWN
from rich.console import Console
from rich.table   import Table
from shutil       import copy2
from subprocess   import CalledProcessError, check_output, run
from sysconfig    import get_path
from tempfile     import TemporaryDirectory
from tomllib      import loads
from typing       import ClassVar, Self, TypeForm

from squirtl.emulator.schemas import Record
from squirtl.repo.checks      import SitePins
from squirtl.repo.github      import Command
from squirtl.repo.schemas     import (
    Actions, LockedPackage, Lockfile, Manifest, MiseConfig, Scripts, SiteManifest, TomlFile,
    VersionNumber, Workflow, Workflows
)


def concurrently[T, R](items: Iterable[T], work: Callable[[T], R]) -> list[R]:
    """
    Runs `work` over each of `items` on a pool of threads, since each call
    waits on a registry or on a tool's report.

    Returns:
        The results, in the order of `items`.
    """
    with ThreadPoolExecutor() as pool:
        return list(pool.map(work, items))


WINDOW = timedelta(days=3)
"""
The age a release reaches before the project's resolvers take it: the
`minimum_release_age` of `.mise/config.toml`, the `minimumReleaseAge` of
`.mise/bunfig.toml`, and the `exclude-newer` of `pyproject.toml`.
"""


def parsed[T](shape: TypeForm[T], *command: str) -> T:
    """
    Runs `command` and validates what it prints to standard output as JSON
    against `shape`.
    """
    return TypeAdapter(shape).validate_json(check_output(command))


class Checkout(Record):
    """
    A checkout a lift is written into, beside the variables each command
    there runs under and the log it prints into. A command takes the task's
    own variables where `env` is `None` and prints to the terminal where
    `log` is `None`.
    """

    root: Path
    """
    The root of the checkout.
    """

    env: dict[str, str] | None = None
    """
    The variables each command runs under.
    """

    log: InstanceOf[TextIOBase] | None = None
    """
    The open file each command prints into.
    """

    uv_run: ClassVar[frozenset[str]] = frozenset(
        {"UV", "UV_RUN_RECURSION_DEPTH", "VIRTUAL_ENV"}
    )
    """
    The variables `uv run` sets for the task it starts in the checkout's
    `.venv`.
    """

    @staticmethod
    def assigned(current: str, key: str, prefix: str = "") -> str:
        """
        Builds the pattern `respell` uses to find the version `current` on
        the line assigning `key`. That line assigns through `=` in TOML or
        `:` in YAML, may open on the `# ` of a script's inline metadata, and
        holds the value quoted or bare, with `prefix` before the version.
        The pattern's first group holds the line up to the version.
        """
        return (
            rf'(?m)^([# ]*{escape(key)} *[=:] *"?{escape(prefix)})'
            rf'{escape(current)}(?="?$)'
        )

    def cloned(self, destination: Path, log: TextIOBase) -> Self:
        """
        Clones the checkout into `destination`, sharing its objects, and
        lays its uncommitted changes and its untracked files over the clone,
        each file `.gitignore` excludes left out, so the clone holds the
        tree as it stands.

        Returns:
            The clone, whose commands print into `log` and run under the
            task's variables with mise trusting the clone's config, less each
            one `uv run` sets and the folder of scripts it puts first on `PATH`.
        """
        scripts = get_path("scripts")

        run(
            ["git", "clone", "--quiet", "--shared", str(self.root), str(destination)],
            check = True
        )

        if changes := check_output(["git", "diff", "--binary", "HEAD"], cwd=self.root):
            run(["git", "apply"], check=True, cwd=destination, input=changes)

        for untracked in check_output(
            ["git", "ls-files", "--exclude-standard", "--others", "-z"],
            cwd  = self.root,
            text = True
        ).split("\0")[:-1]:
            (destination / untracked).parent.mkdir(exist_ok=True, parents=True)
            copy2(self.root / untracked, destination / untracked, follow_symlinks=False)

        return type(self)(
            env = {
                key: value for key, value in environ.items() if key not in self.uv_run
            } | {
                "MISE_TRUSTED_CONFIG_PATHS": str(destination),
                "PATH": pathsep.join(
                    folder
                    for folder in environ["PATH"].split(pathsep)
                    if folder != scripts
                )
            },
            log  = log,
            root = destination
        )

    def respell(self, path: Path, pattern: str, version: str):
        """
        Writes `version` over the one match of the regular expression
        `pattern` in the file at `path` under the root, keeping what the
        pattern's first group holds.

        Raises:
            ValueError: Where `pattern` matches the file other than once,
                        before the file is written.
        """
        file           = self.root / path
        written, times = subn(
            pattern,
            rf"\g<1>{version}",
            file.read_text(encoding="utf-8")
        )

        if times != 1:
            raise ValueError(
                f"`{path}` matches `{pattern}` {times} times rather than once"
            )

        file.write_text(written, encoding="utf-8")

    def run(self, *command: str):
        """
        Runs `command` at the root.

        Raises:
            CalledProcessError: Where it exits nonzero.
        """
        run(
            command,
            check  = True,
            cwd    = self.root,
            env    = self.env,
            stderr = self.log,
            stdout = self.log
        )


class HeldPackageMoved(ValueError):
    """
    Raised where `uv lock` leaves a held package off its current release,
    its argument a sentence on each such package, one to a line.
    """


class Holds(TomlFile):
    """
    The pins `file` keeps where they stand on every run of `repo:lift`, each
    beside the reason it stays.
    """

    file: ClassVar[Path] = Path(".mise/holds.toml")

    reasons: dict[str, str] = Field(alias="holds")
    """
    The reason each pin stays, under the pin's name as the table names it,
    written as the clause following `because`.
    """


class Lift(Record):
    """
    One pin beside the newest release of what it pins, as the report of the
    tool resolving the pin names the two.
    """

    current: str
    """
    The version the pin holds, or the commit it holds where no tag names
    that commit.
    """

    home: Path
    """
    The file the pin is written in, or the folder holding every file that
    writes it.
    """

    name: str
    """
    What the pin pins, as the table names it and `--hold` takes it.
    """

    newest: str
    """
    The version the lift moves the pin to.
    """

    checked: datetime = Field(default_factory=lambda: datetime.now(UTC))
    """
    The instant the age counts to, the clock's reading as the lift is built
    unless set.
    """

    clears: tuple[str, ...] = ()
    """
    The advisory ID of each open Dependabot alert the lift clears.
    """

    released: datetime | None = None
    """
    When the newest release was published, or `None` where the tool names
    no time.
    """

    @property
    def age(self) -> int | None:
        """
        Counts the whole days from the newest release's publication to
        the instant the lift was checked, or `None` where the tool names
        no time.
        """
        return (self.checked - self.released).days if self.released else None

    @property
    def cells(self) -> tuple[str, ...]:
        """
        Writes the row the lift takes in the table `Lifts.table` draws.
        """
        return (
            self.name,
            str(self.home),
            self.current, self.newest,
            "yes" if self.major else "",
            "" if self.age is None else str(self.age),
            ", ".join(self.clears)
        )

    @property
    def floor(self) -> bool:
        """
        Tells whether the pin names the release of mise that `min_version`
        sets.
        """
        return self.name == "mise"

    @property
    def interpreter(self) -> bool:
        """
        Tells whether the pin names the CPython interpreter mise provisions.
        """
        return self.name == "python"

    @property
    def major(self) -> bool:
        """
        Tells whether the lift changes the left-most non-zero part of the
        version, the part a caret range holds in npm's `semver`, or the
        minor of the `python` pin, since each CPython minor takes wheels
        built for an ABI tag of its own. A calendar version moving within
        its year crosses none, and neither does a lift from a commit no
        tag names.
        """
        if (span := self.span) is None:
            return False

        before, after = (version.release for version in span)
        lead          = 1 if self.interpreter else next(
            (place for place, part in enumerate(before) if part),
            len(before) - 1
        )

        return before[:lead + 1] != after[:lead + 1]

    @property
    def span(self) -> tuple[Version, Version] | None:
        """
        Parses the current and the newest version, or returns `None` where
        either names no version.
        """
        before, after = version_of(self.current), version_of(self.newest)
        return (before, after) if before and after else None


class MiseRelease(Record, extra="ignore"):
    """
    One release of a tool `mise ls-remote` lists, read for its version and
    when it was published.
    """

    version: str
    """
    The version, as mise writes it.
    """

    created: datetime | None = Field(None, alias="created_at")
    """
    When the release was published, or `None` where the backend names no
    time.
    """


class OutdatedTool(Record, extra="ignore"):
    """
    One tool `mise outdated --bump` reports, read for the version the config
    requests and the newest release past it.
    """

    requested: str
    """
    The version the config requests.
    """

    bump: str | None = None
    """
    The newest release, or `None` where the request already names it.
    """


class PylockFile(Record, extra="ignore"):
    """
    One file a lockfile in the format PEP 751 sets out names for a package,
    read for when it was uploaded.
    """

    uploaded: datetime | None = Field(None, alias="upload-time")
    """
    When the file was uploaded, or `None` where the index names no time.
    """


class Waiting(Record):
    """
    One release the window holds back from a pin, beside the instant it ages
    past the window.
    """

    name: str
    """
    What the release belongs to, as the table names it.
    """

    released: datetime
    """
    When the release was published.
    """

    version: str
    """
    The version of the release.
    """

    @property
    def cells(self) -> tuple[str, ...]:
        """
        Writes the row the release takes in the table `Lifts.waits` draws.
        """
        return self.name, self.version, f"{self.released + WINDOW:%Y-%m-%d %H:%M} UTC"

    @classmethod
    def within(
        cls,
        name     : str,
        newest   : str,
        released : dict[str, datetime | None],
        checked  : datetime | None = None
    ) -> tuple[Self, ...]:
        """
        Picks each stable release of `released` past `newest` that was
        published inside the window ending at `checked`, the clock's reading
        where unset, oldest first.
        """
        checked = checked or datetime.now(UTC)
        floor   = version_of(newest)

        return tuple(
            cls(name=name, released=when, version=version)
            for version, when in sorted(
                (
                    (version, when)
                    for version, when in released.items()
                    if when and checked - when < WINDOW
                ),
                key = lambda item: item[1]
            )
            if floor
            and (found := version_of(version))
            and not found.is_prerelease
            and found > floor
        )


class ActionLift(Lift):
    """
    The actions of one GitHub repository the workflows pin by commit, beside
    the commit the tag of the repository's latest release names.
    """

    pinned: str
    """
    The commit every step using the repository's actions pins.
    """

    target: str
    """
    The commit the latest release's tag names.
    """


class Alert(Record, extra="ignore"):
    """
    One open alert Dependabot raises on a vulnerable release of a package
    the repository pins, read for the advisory it names and the first
    release past the vulnerability.
    """

    advisory: str = Field(validation_alias=AliasPath("security_advisory", "ghsa_id"))
    """
    The GitHub Security Advisory ID the alert names.
    """

    ecosystem: str = Field(
        validation_alias = AliasPath("dependency", "package", "ecosystem")
    )
    """
    The name Dependabot gives the package's manager, such as `pip`, `npm`,
    or `actions`.
    """

    package: str = Field(validation_alias=AliasPath("dependency", "package", "name"))
    """
    The name of the vulnerable package.
    """

    patched: VersionNumber | None = Field(
        None,
        validation_alias = AliasPath(
            "security_vulnerability",
            "first_patched_version",
            "identifier"
        )
    )
    """
    The first release past the vulnerability, or `None` where none is
    published yet.
    """

    def clears(self, ecosystem: str | None, lift: Lift) -> bool:
        """
        Tells whether `lift`, of a pin in `ecosystem`, moves the package the
        alert names from below the first release past the vulnerability to
        that release or later.
        """
        return (
            (self.ecosystem, canonicalize_name(self.package))
                == (ecosystem, canonicalize_name(lift.name))
            and (span := lift.span) is not None
            and self.patched        is not None
            and span[0]                  < self.patched <= span[1]
        )

    @classmethod
    def listed(cls) -> list[Self]:
        """
        Reads every open alert through Dependabot's alerts endpoint, one
        page of a hundred at a time.
        """
        return list(
            chain.from_iterable(
                Command.api(
                    "dependabot/alerts",
                    "--paginate",
                    "--slurp",
                    "-f",
                    "per_page=100",
                    "-f",
                    "state=open"
                ).parsed(list[list[cls]])
            )
        )


class Attempt(Record):
    """
    One lift tried in a scratch clone, beside the lifts it held back,
    whether `mise ci` passed there, and the log holding what every step
    printed.
    """

    held: tuple[Lift, ...]
    """
    The lifts held back as one, none for the whole lift.
    """

    log: Path
    """
    The log holding what every step printed.
    """

    passed: bool
    """
    Whether every step and `mise ci` passed.
    """

    @property
    def sentence(self) -> str:
        """
        Writes what the attempt found, in a sentence naming its log.
        """
        held = " and ".join(f"{lift.name} at {lift.current}" for lift in self.held)
        lift = f"The lift holding {held}" if held else "The whole lift"

        return (
            f"{lift} {'passes' if self.passed else 'fails'} mise ci, "
            f"as {self.log} records"
        )


class PylockPackage(LockedPackage):
    """
    One package a lockfile in the format PEP 751 sets out pins, read beside
    the files it names.
    """

    sdist: PylockFile | None = None
    """
    The source distribution, or `None` where the release ships none.
    """

    wheels: list[PylockFile] = []
    """
    Each wheel the release ships.
    """

    @property
    def released(self) -> datetime | None:
        """
        Reads when the release's first file was uploaded, or `None` where
        the index names no time for any file.
        """
        return min(
            (
                file.uploaded
                for file in (self.sdist, *self.wheels)
                if file and file.uploaded
            ),
            default = None
        )


class Manager(Record, ABC):
    """
    The base of the pins one tool resolves that lag their newest release, as
    the tool's own report names them, which a subclass reads and writes into
    a checkout.
    """

    ecosystem: ClassVar[str | None] = None
    """
    The name Dependabot gives the tool's packages, or `None` for a tool
    whose pins no alert names.
    """

    lifts: tuple[Lift, ...]
    """
    Each pin lagging its newest release, in the order the report names it.
    """

    waiting: tuple[Waiting, ...] = ()
    """
    Each release the window holds back from a pin, which no lift names.
    """

    def clearing(self, alerts: Collection[Alert]) -> Self:
        """
        Copies the manager with each lift naming every alert of `alerts`
        it clears.
        """
        return self.model_copy(
            update = {
                "lifts": tuple(
                    lift.model_copy(
                        update = {
                            "clears": tuple(
                                alert.advisory
                                for alert in alerts
                                if alert.clears(self.ecosystem, lift)
                            )
                        }
                    )
                    for lift in self.lifts
                )
            }
        )

    def holding(self, names: Collection[str]) -> Self:
        """
        Copies the manager with the lift of each pin `names` lists left out,
        so the pin stays where it stands.
        """
        return self.model_copy(
            update = {
                "lifts": tuple(lift for lift in self.lifts if lift.name not in names)
            }
        )

    @classmethod
    @abstractmethod
    def read(cls) -> Self:
        """
        Reads every pin the tool's report names behind its newest release.
        """

    @abstractmethod
    def write(self, checkout: Checkout):
        """
        Writes each lift into every home of its pin in `checkout`.
        """


class Pylock(Record, extra="ignore"):
    """
    The packages a lockfile in the format PEP 751 sets out pins, as `uv pip
    compile` writes it for the requirements it resolves.
    """

    packages: list[PylockPackage]
    """
    Every package the lockfile pins.
    """

    @property
    def named(self) -> dict[str, PylockPackage]:
        """
        Keys each package by its name, as PEP 503 normalizes it.
        """
        return {canonicalize_name(package.name): package for package in self.packages}

    @classmethod
    def compiled(cls, requirements: Iterable[str], *flags: str) -> Self:
        """
        Resolves `requirements` through `uv pip compile` under `flags`,
        reading the lockfile it writes to standard output.
        """
        return cls.model_validate(
            loads(
                check_output(
                    [
                        "uv", "pip", "compile", "--format",
                        "pylock.toml", "--no-header", "--quiet", "--universal",
                        *flags,
                        "-"
                    ],
                    input = "\n".join(requirements),
                    text  = True
                )
            )
        )


class Trial(Record):
    """
    Every attempt one `--try` runs, the whole lift first and then, where it
    fails, the lift holding back each major lift in turn and, where none of
    those passes, each remaining pin in turn.
    """

    attempts: tuple[Attempt, ...]
    """
    Each attempt, in the order it ran.
    """

    @property
    def status(self) -> int:
        """
        Reads the exit status the trial ends on, which is 1 where the whole
        lift fails and 0 otherwise.
        """
        return int(not self.attempts[0].passed)

    @property
    def verdict(self) -> str:
        """
        Names each lift that breaks the tree, meaning `mise ci` fails on the
        whole lift and passes once that lift alone is held back, a paired
        group counting as one lift, or says that no one pin does.
        """
        whole, *held = self.attempts

        if whole.passed:
            return "Every lift not held passes mise ci"

        breaking = [
            " and ".join(f"{lift.name} {lift.newest}" for lift in attempt.held)
            for attempt in held
            if attempt.passed
        ]

        if not breaking:
            return "No one pin held back lets mise ci pass"

        return f"The lift breaking the tree is {', '.join(breaking)}"


class ActionLifts(Manager):
    """
    The third-party actions each workflow and the composite action pin by
    commit, one lift per repository and pinned commit, read as the commits
    `pinact run --update --min-age` moves in a scratch copy of the files,
    and written by the same command, which keeps the release-age window and
    adds the version comment each pin carries.
    """

    ecosystem: ClassVar[str | None] = "actions"

    lifts: tuple[ActionLift, ...]
    """
    Each repository commit whose pin the update moves, in the order of its
    name.
    """

    pin: ClassVar[Pattern[str]] = compile(
        r"(?m)^[ \-]*uses *: *(?P<repository>[\w.-]+/[\w.-]+)(?:/\S*)?"
        r"@(?P<commit>[0-9a-f]{40})(?: *# *(?P<tag>\S+))?$"
    )
    """
    Matches one step pinning an action by commit, with the version comment
    `pinact` writes after it.
    """

    pinact: ClassVar[tuple[str, ...]] = ("pinact", "run", "--update", "--min-age", "3")
    """
    The command that lifts every pin, which `-i` narrows to the repositories
    a write moves.
    """

    @classmethod
    def files(cls) -> list[Path]:
        """
        Lists every workflow and action manifest that can pin an action.
        """
        return [
            manifest.path
            for manifest in chain(Workflows.read().workflows, Actions.read().actions)
        ]

    @classmethod
    def pins(cls, root: Path) -> list[Match[str]]:
        """
        Reads each pinned step of every file under `root`, in file order.
        """
        return [
            found
            for file in cls.files()
            for found in cls.pin.finditer((root / file).read_text(encoding="utf-8"))
        ]

    @classmethod
    def read(cls) -> Self:
        """
        Copies every file that can pin an action into a scratch folder, runs
        `pinact` there, and names a lift for each repository commit whose
        pin it moved, the current version being the comment the pin carried
        or the commit itself where it carried none.
        """
        with TemporaryDirectory(prefix="squirtl-actions.") as scratch:
            root = Path(scratch)

            for file in cls.files():
                (root / file).parent.mkdir(exist_ok=True, parents=True)
                copy2(file, root / file)

            before = cls.pins(Path.cwd())
            run(cls.pinact, capture_output=True, check=True, cwd=root)
            after = cls.pins(root)

        lifts = {
            (old["repository"], old["commit"]): ActionLift(
                current = old["tag"] or old["commit"],
                home    = Workflow.directory.parent,
                name    = old["repository"],
                newest  = new["tag"] or new["commit"],
                pinned  = old["commit"],
                target  = new["commit"]
            )
            for old, new in zip(before, after, strict=True)
            if old["commit"] != new["commit"]
        }

        return cls(lifts=tuple(lifts[key] for key in sorted(lifts)))

    def write(self, checkout: Checkout):
        """
        Runs `pinact` over the files of each repository the lifts name,
        moving every pin of theirs to the newest release the window allows.
        With every action held, it skips `pinact`, since a command without
        an `-i` filter would move every pin.
        """
        if not self.lifts:
            return

        checkout.run(
            *self.pinact,
            *chain.from_iterable(
                ("-i", f"^{escape(lift.name)}(/|$)") for lift in self.lifts
            )
        )


class PackageLifts(Manager):
    """
    The packages `uv.lock` and each task script's lockfile resolve, read
    through `uv lock --upgrade --dry-run`, which names each package an
    upgrade would move, and each newest release dated through the lockfile
    `uv pip compile` writes for it. Each lift is homed in the lockfile
    resolving it, and each `uv lock` runs under `--no-locked`, which
    overrides the `UV_LOCKED` the `[env]` block of `.mise/config.toml` sets.
    """

    ecosystem: ClassVar[str | None] = "pip"

    held: tuple[Lift, ...] = ()
    """
    Each lift `holding` left out, whose package `write` checks its lockfile
    still resolves at its current release.
    """

    def check(self, root: Path):
        """
        Compares each package of `held` with the lockfile under `root` it is
        homed in, reading its highest public version as `highest` does.

        Raises:
            HeldPackageMoved: Where a lockfile leaves any of them off its
                              current release, with a sentence on each that
                              names each lift of that lockfile depending
                              on the package, since only a lift can be held
                              beside it.
        """
        lifted    = {(lift.home, lift.name) for lift in self.lifts}
        lockfiles = {
            lift.home: Lockfile.from_path(root / lift.home) for lift in self.held
        }
        moved = []

        for lift in self.held:
            lockfile = lockfiles[lift.home]
            resolved = lockfile.resolved(lift.name)
            release  = resolved[-1].public if resolved else "no release"

            if release != lift.current:
                beside = ", ".join(
                    sorted(
                        name
                        for name in lockfile.dependents(lift.name)
                        if (lift.home, name) in lifted
                    )
                )

                moved.append(
                    f"`uv lock` moved {lift.name} in {lift.home} from the "
                    f"{lift.current} it is held at to {release}"
                    + (
                        f", so hold each lift depending on it as well: {beside}"
                        if beside
                        else ""
                    )
                )

        if moved:
            raise HeldPackageMoved("\n".join(moved))

    @staticmethod
    def highest(versions: str) -> str:
        """
        Picks the highest public version among `versions`, which the dry run
        lists joined by `, ` where the resolution forks across platforms,
        each opening on `v`.
        """
        return max(map(Version, versions.split(", "))).public

    def holding(self, names: Collection[str]) -> Self:
        """
        Copies the manager with the lift of each package `names` lists moved
        from `lifts` to `held`.
        """
        return super().holding(names).model_copy(
            update = {
                "held": (
                    *self.held,
                    *(lift for lift in self.lifts if lift.name in names)
                )
            }
        )

    @staticmethod
    def locking(lockfile: Path) -> tuple[str, ...]:
        """
        Names the options pointing `uv lock` at `lockfile`, none for
        `uv.lock` and `--script` beside the script for a script's lockfile.
        """
        return (
            ()
            if lockfile == Lockfile.file
            else ("--script", str(lockfile.with_suffix("")))
        )

    @classmethod
    def read(cls) -> Self:
        """
        Reads `uv.lock` and the lockfile beside each task script keeping
        one, all at once, since each dry run waits on the index.
        """
        return cls(
            lifts = tuple(
                chain.from_iterable(
                    concurrently(
                        items = [
                            Lockfile.file,
                            *(
                                script.lockfile
                                for script in Scripts.read().scripts
                                if script.lockfile.exists()
                            )
                        ],
                        work = cls.updated
                    )
                )
            )
        )

    @classmethod
    def updated(cls, lockfile: Path) -> list[Lift]:
        """
        Reads each `Update` line of the dry run upgrading `lockfile`,
        leaving out each package an upgrade only adds or drops, then dates
        each newest release.
        """
        moved = [
            (line["name"], cls.highest(line["current"]), cls.highest(line["newest"]))
            for line in finditer(
                r"(?m)^Update (?P<name>\S+) (?P<current>v\S+(?:, v\S+)*)"
                r" -> (?P<newest>v\S+(?:, v\S+)*)$",
                run(
                    [
                        "uv", "lock", "--color", "never",
                        "--dry-run", "--no-locked", "--upgrade",
                        *cls.locking(lockfile)
                    ],
                    capture_output = True,
                    check          = True,
                    text           = True
                ).stderr
            )
        ]
        released = Pylock.compiled(
            (f"{name}=={newest}" for name, _, newest in moved),
            "--no-deps"
        ).named if moved else {}

        return [
            Lift(
                current  = current,
                home     = lockfile,
                name     = name,
                newest   = newest,
                released = released[canonicalize_name(name)].released
            )
            for name, current, newest in moved
        ]

    def write(self, checkout: Checkout):
        """
        Moves each package of `lifts` to its newest release in the lockfile
        it is homed in, and locks each lockfile a package of `held` is homed
        in again, so it resolves against the script pins `RequirementLifts`
        rewrote. The resolver treats every other locked version as a
        preference, so a new release requiring a newer held package moves
        that package too, and the write then puts each lockfile back as
        it stood.

        Raises:
            HeldPackageMoved: Where a lockfile leaves a package of `held`
                              off its current release.
        """
        locked = {
            lift.home: (checkout.root / lift.home).read_bytes()
            for lift in (*self.lifts, *self.held)
        }

        for lockfile in locked:
            checkout.run(
                "uv",
                "lock",
                "--no-locked",
                *self.locking(lockfile),
                *chain.from_iterable(
                    ("--upgrade-package", lift.name)
                    for lift in self.lifts
                    if lift.home == lockfile
                )
            )

        try:
            self.check(checkout.root)
        except HeldPackageMoved:
            for lockfile, text in locked.items():
                (checkout.root / lockfile).write_bytes(text)

            raise


def table_text(table: Table) -> str:
    """
    Renders `table` as plain text at whatever width its widest row takes.
    """
    console = Console(
        emoji     = False,
        highlight = False,
        markup    = False,
        width     = 1_000_000
    )

    with console.capture() as captured:
        console.print(table)

    return "\n".join(line.rstrip() for line in captured.get().splitlines())


def version_of(text: str) -> Version | None:
    """
    Parses `text` as a version, a leading `v` and an npm prerelease suffix
    PEP 440 can read, such as `-alpha.21`, included, or returns `None` where
    it names no version, as a commit, a tag such as `latest`, or a suffix
    such as `-next.3` does.
    """
    try:
        return Version(text)
    except InvalidVersion:
        return None


class RequirementLifts(Manager):
    """
    The exact requirements no lockfile upgrade moves, meaning the build
    requirement and the build constraints `pyproject.toml` declares and each
    dependency a task script's inline metadata pins. Each reads through the
    lockfile `uv pip compile` writes, which resolves the newest release of
    each beside its dependencies and dates each release it pins.
    """

    ecosystem: ClassVar[str | None] = "pip"

    @classmethod
    def read(cls) -> Self:
        """
        Resolves the build requirements beside the build constraints, and
        each script's dependencies, naming a lift for each exact pin the
        resolution moves past.
        """
        manifest = Manifest.read()
        groups   = [
            (Manifest.file, manifest.build_requirements, manifest.build_constraints),
            *(
                (script.path, script.metadata.dependencies)
                for script in Scripts.read().scripts
                if script.metadata and script.metadata.dependencies
            )
        ]

        return cls(
            lifts = tuple(
                chain.from_iterable(
                    concurrently(groups, lambda group: cls.resolved(*group))
                )
            )
        )

    @staticmethod
    def resolved(
        home        : Path,
        requested   : Collection[Requirement],
        constraints : Collection[Requirement] = ()
    ) -> list[Lift]:
        """
        Resolves the newest release of each package `requested` or
        `constraints` names, and names a lift for each pin of either holding
        one exact version that the resolution moves past, dated by that
        release's first upload.
        """
        locked = Pylock.compiled(
            requirement.name for requirement in chain(requested, constraints)
        ).named

        return [
            Lift(
                current  = exact,
                home     = home,
                name     = pin.name,
                newest   = str(newest.version),
                released = newest.released
            )
            for pin in chain(requested, constraints)
            if (exact := Manifest.exact_pin(pin))
            and (newest := locked.get(canonicalize_name(pin.name)))
            and newest.version > Version(exact)
        ]

    def write(self, checkout: Checkout):
        """
        Writes each newest release over the exact pin in the file declaring
        it.
        """
        for lift in self.lifts:
            checkout.respell(
                lift.home,
                rf'("{escape(lift.name)}==){escape(lift.current)}(?=")',
                lift.newest
            )


class OverrideLift(Lift):
    """
    A transitive dependency pinned in the site's `overrides` table.
    """


class SiteLifts(Manager):
    """
    The packages `package.json` pins for the site and the Wrangler release
    `🕹️ Pages` deploys through, read through `bun outdated`, which draws a
    table naming the latest release past each pin, and `bun info`, which
    dates each release and names the dist-tags a prerelease pin follows.
    """

    deployer: ClassVar[str] = "wrangler"
    """
    The package the deploy job pins through `deployer_input`.
    """

    deployer_input: ClassVar[str] = "wranglerVersion"
    """
    The input of the deploy step that pins the deployer's release.
    """

    ecosystem: ClassVar[str | None] = "npm"

    @staticmethod
    def followed(
        checked  : datetime,
        name     : str,
        pin      : str,
        released : dict[str, datetime],
        tags     : Iterable[str]
    ) -> tuple[str, tuple[Waiting, ...]]:
        """
        Picks the highest tagged release past `pin` old enough to take,
        keeping `pin` where no tag qualifies. A release without a published
        time cannot clear the window. Each newer tag still inside it takes a
        row in the waiting table, including a prerelease.
        """
        floor = Version(pin)
        dated = {
            tag: released[tag]
            for tag in tags
            if tag in released and (found := version_of(tag)) and found > floor
        }

        newest = max(
            (tag for tag, when in dated.items() if checked - when >= WINDOW),
            default = pin,
            key     = Version
        )

        return newest, tuple(
            Waiting(name=name, released=when, version=tag)
            for tag, when in sorted(dated.items(), key=lambda item: item[1])
            if checked - when < WINDOW and Version(tag) > Version(newest)
        )

    @classmethod
    def info[T](cls, field: str, name: str, shape: TypeForm[T]) -> T:
        """
        Reads `field` of the package `name` through `bun info`, as `shape`.
        """
        return parsed(shape, "bun", "--no-orphans", "info", name, field, "--json")

    @classmethod
    def read(cls) -> Self:
        """
        Reads each pin of the site's manifest against the `Latest` cell of
        the row `bun outdated` draws for it, a prerelease pin against the
        version `followed` picks instead, and the Wrangler release each
        deploy step pins against the `latest` dist-tag. Checks overrides
        separately since Bun omits transitive pins from its table.
        """
        # Matches a row from the package and its `(dev)` mark to the `Latest` cell,
        # and the `*` Bun prints where the release-age window holds back a newer one.
        rows = {
            row["name"]: row
            for row in finditer(
                r"(?m)^\| (?P<name>[@\w]\S*)(?: \(\w+\))? +\| \S+ +\| \S+ +\| "
                r"(?P<latest>\d\S*)(?P<star> \*)? +\|$",
                check_output(
                    ["bun", "--no-orphans", "outdated", "--config=.mise/bunfig.toml"],
                    text = True
                )
            )
        }
        site = SiteManifest.read()
        pins = [
            (SiteManifest.file, name, pin, Lift)
            for name, pin in site.pins.items()
            if name in rows or Version(pin).is_prerelease
        ]
        pins.extend(
            (SiteManifest.file, name, pin, OverrideLift)
            for name, pin in site.overrides.items()
        )
        pins.extend(
            (path, cls.deployer, block.node.value, Lift)
            for path, step in Workflows.read().steps
            if (block := step.at("with", cls.deployer_input))
        )

        checked = datetime.now(UTC)
        times   = dict(
            concurrently(
                items = sorted({name for _, name, _, _ in pins}),
                work  = lambda name: (name, cls.info("time", name, dict[str, datetime]))
            )
        )
        lifts   = []
        waiting = []

        for home, name, pin, kind in pins:
            released = times[name]

            if (
                kind    is OverrideLift
                or home != SiteManifest.file
                or Version(pin).is_prerelease
            ):
                tags       = cls.info("dist-tags", name, dict[str, str])
                candidates = (
                    tags.values() if Version(pin).is_prerelease else (tags["latest"],)
                )
                if kind is OverrideLift and not Version(pin).is_prerelease:
                    candidates = (
                        tag for tag in released
                        if (version := version_of(tag))
                        and not version.is_prerelease
                        and version <= Version(tags["latest"])
                    )
                newest, held = cls.followed(
                    checked, name, pin, released, candidates
                )
                waiting.extend(held)
            else:
                newest = rows[name]["latest"]

                if rows[name]["star"]:
                    waiting.extend(Waiting.within(name, newest, released, checked))

            if newest != pin:
                lifts.append(
                    kind(
                        checked  = checked,
                        current  = pin,
                        home     = home,
                        name     = name,
                        newest   = newest,
                        released = released.get(newest)
                    )
                )

        return cls(lifts=tuple(lifts), waiting=tuple(dict.fromkeys(waiting)))

    def write(self, checkout: Checkout):
        """
        Lifts each stable site package through `bun update --latest`,
        which reads the release-age window from `.mise/bunfig.toml`, and
        each prerelease pin through `bun add` to the release its dist-tag
        follows, since `--latest` names the `latest` tag alone. Neither
        installs anything under `--lockfile-only`. Writes each newest
        Wrangler release into the deploy step pinning it. Updates overrides
        in place before the lock sync so they remain transitive.
        """
        site = []
        for lift in self.lifts:
            if isinstance(lift, OverrideLift):
                checkout.respell(
                    lift.home,
                    rf'("overrides"\s*:\s*\{{[^}}]*"{escape(lift.name)}"\s*:\s*")'
                    rf'{escape(lift.current)}(?=")',
                    lift.newest
                )
            elif lift.home == SiteManifest.file:
                site.append(lift)
            else:
                checkout.respell(
                    lift.home,
                    checkout.assigned(lift.current, self.deployer_input),
                    lift.newest
                )

        for command, lifts in (
            (
                ("update", "--latest"),
                [lift for lift in site if not Version(lift.current).is_prerelease]
            ),
            (
                ("add", "--dev"),
                [lift for lift in site if Version(lift.current).is_prerelease]
            )
        ):
            if lifts:
                checkout.run(
                    "bun",
                    "--no-orphans",
                    *command,
                    "--exact",
                    "--lockfile-only",
                    "--config=.mise/bunfig.toml",
                    *(
                        f"{lift.name}@{lift.newest}"
                        if command[0] == "add"
                        else lift.name
                        for lift in lifts
                    )
                )


class ToolLifts(Manager):
    """
    The tools `.mise/config.toml` pins under `[tools]` and the mise
    release it sets as `min_version`, read through `mise outdated --bump`,
    which names the newest release past each pin, and dated through `mise
    ls-remote`. A lift of `uv` moves the `required-version` repeating it,
    and a lift of `python` to another minor moves each `requires-python` and
    the formatter's `target-version`, the homes `repo:audit` holds to them.
    """

    floor: ClassVar[str] = "aqua:jdx/mise"
    """
    The name mise's report gives mise itself, the package the aqua registry
    publishes it under, which the table names `mise`.
    """

    @classmethod
    def lifted(cls, reported: OutdatedTool, tool: str) -> Lift:
        """
        Builds the lift `reported`, mise's entry for `tool`, names, dated by
        the time mise lists the newest release under.
        """
        return Lift(
            current  = reported.requested,
            home     = MiseConfig.file,
            name     = "mise" if tool == cls.floor else tool,
            newest   = reported.bump,
            released = {
                release.version: release.created
                for release in parsed(
                    list[MiseRelease],
                    "mise",
                    "ls-remote",
                    "--json",
                    tool,
                    reported.bump
                )
            }.get(reported.bump)
        )

    @classmethod
    def read(cls) -> Self:
        """
        Reads mise's report of the tools the project config pins, which
        `--local` keeps to the project, then of the floor named at the
        release the config sets, keeping each entry naming a newer release,
        and dates each. Queries each pinned tool and the floor with
        `--minimum-release-age 0` so releases still inside the window appear
        as waiting.
        """
        floor    = MiseConfig.read().min_version
        reported = {
            tool: entry
            for arguments in (["--local"], [f"{cls.floor}@{floor}"])
            for tool, entry in parsed(
                dict[str, OutdatedTool],
                "mise",
                "outdated",
                "--bump",
                "--json",
                *arguments
            ).items()
            if entry.bump
        }

        pinned = {
            cls.floor: floor,
            **{
                tool: entries[0]["requested_version"]
                for tool, entries in loads_json(
                    check_output(["mise", "ls", "--local", "--json"], text=True)
                ).items()
            }
        }

        def held(tool: str) -> tuple[Waiting, ...]:
            """
            Lists each release of `tool` still inside the release-age window
            past its newest lifted or pinned release.
            """
            return Waiting.within(
                "mise" if tool == cls.floor else tool,
                reported[tool].bump if tool in reported else pinned[tool],
                {
                    release.version: release.created
                    for release in parsed(
                        list[MiseRelease],
                        "mise",
                        "ls-remote",
                        "--json",
                        "--minimum-release-age",
                        "0",
                        tool
                    )
                }
            )

        return cls(
            lifts = tuple(
                concurrently(
                    items = sorted(reported),
                    work  = lambda tool: cls.lifted(reported[tool], tool)
                )
            ),
            waiting = tuple(
                chain.from_iterable(concurrently(sorted(pinned), held))
            )
        )

    @staticmethod
    def running() -> Version:
        """
        Reads the version of the mise on the path, the first word `mise
        --version` prints.
        """
        return Version(check_output(["mise", "--version"], text=True).split()[0])

    def write(self, checkout: Checkout):
        """
        Upgrades each tool through `mise upgrade --bump`, which writes
        the newest release into `.mise/config.toml`, locks it in
        `.mise/mise.lock`, and installs it, then writes the newest mise
        as `min_version`, the newest `uv` into `required-version` as
        well, and the minor of the newest `python`, where it moves, into
        `requires-python`, `target-version`, and each script's inline
        `requires-python`. Keeps both hk installations and the hook
        configuration on the same release.
        """
        if tools := [lift.name for lift in self.lifts if not lift.floor]:
            checkout.run("mise", "upgrade", "--bump", *tools)

        for lift in self.lifts:
            if lift.floor:
                checkout.respell(
                    MiseConfig.file,
                    checkout.assigned(lift.current, "min_version"),
                    lift.newest
                )

            if lift.name in ("hk", "cargo:hk"):
                other = '"cargo:hk"' if lift.name == "hk" else "hk"
                checkout.respell(
                    MiseConfig.file,
                    rf'(?m)^({other}\s*=\s*\{{\s*version\s*=\s*")'
                    rf'{escape(lift.current)}(?=")',
                    lift.newest
                )
                for directive in ("amends", "import"):
                    checkout.respell(
                        Path("hk.pkl"),
                        rf'(?m)^({directive} "package://github\.com/jdx/hk/'
                        r"releases/download/v)"
                        rf"{escape(lift.current)}/hk@{escape(lift.current)}(?=#/)",
                        f"{lift.newest}/hk@{lift.newest}"
                    )

            if lift.name == "uv":
                checkout.respell(
                    Manifest.file,
                    checkout.assigned(lift.current, "required-version", "=="),
                    lift.newest
                )

            if lift.interpreter and lift.major:
                before, after = (f"{part.major}.{part.minor}" for part in lift.span)

                for path, key, prefix in (
                    (Manifest.file, "requires-python", ">="),
                    (Manifest.file, "target-version", ""),
                    *(
                        (script.path, "requires-python", ">=")
                        for script in Scripts.read().scripts
                        if script.metadata and script.metadata.requires_python
                    )
                ):
                    checkout.respell(
                        path,
                        checkout.assigned(before, key, prefix),
                        after
                    )


class Lifts(Record):
    """
    Every pin the repository carries behind its newest release, gathered
    from each manager's own report, beside the pins `Holds` keeps where
    they stand.
    """

    managers: ClassVar[tuple[type[Manager], ...]] = (
        RequirementLifts, PackageLifts, SiteLifts, ActionLifts, ToolLifts
    )
    """
    Every manager whose pins the task reads, in the order `write` writes
    them. `RequirementLifts` writes first, so each script's lockfile
    `PackageLifts` locks resolves against the script's new pins, and
    `PackageLifts` writes next, so a held package it finds moved stops the
    write before any other manager writes. `ToolLifts` writes last, since
    every `uv` command before it runs under the `required-version` it moves.
    """

    found: tuple[Manager, ...]
    """
    Each manager holding its lifts, in the order `managers` names them.
    """

    holds: dict[str, str] = {}
    """
    The reason each held pin stays where it stands, under the pin's name.
    """

    @property
    def groups(self) -> list[tuple[Lift, ...]]:
        """
        Splits the lifts into what a trial holds back as one, which is each
        pin alone but for the pins `SitePins.moving_with` groups. A pin
        named on several rows takes one of them, a major one where it has
        any.
        """
        rows = {lift.name: lift for lift in sorted(self.lifts, key=attrgetter("major"))}

        return [
            tuple(lift for lift in rows.values() if lift.name in group)
            for group in dict.fromkeys(map(SitePins.moving_with, rows))
        ]

    @property
    def lifts(self) -> list[Lift]:
        """
        Lists every lift each manager found, in the managers' order.
        """
        return [lift for manager in self.found for lift in manager.lifts]

    @property
    def table(self) -> Table:
        """
        Draws every lift as one row of a table shaped as Markdown, so the
        table pastes into a pull request as it prints.
        """
        table = Table(
            "Pin",
            "In",
            "Current",
            "Newest",
            "Major",
            "Days",
            "Clears",
            box          = MARKDOWN,
            header_style = None,
            show_edge    = False
        )

        for lift in self.lifts:
            table.add_row(*lift.cells)

        return table

    @property
    def waiting(self) -> list[Waiting]:
        """
        Lists every release each manager found the window holding back, in
        the managers' order.
        """
        return [wait for manager in self.found for wait in manager.waiting]

    @property
    def waits(self) -> Table:
        """
        Draws every release the window holds back as one row beside the
        instant it clears, shaped as `table` is.
        """
        table = Table(
            "Pin",
            "Release",
            "Clears",
            box          = MARKDOWN,
            header_style = None,
            show_edge    = False
        )

        for wait in self.waiting:
            table.add_row(*wait.cells)

        return table

    def attempt(self, held: tuple[Lift, ...], logs: Path) -> Attempt:
        """
        Tries the lift in a scratch clone of the checkout, holding back each
        lift of `held`, then removes the clone.

        Inside the clone, the lift is written and `mise ci` runs, each
        printing into a log under `logs` named for what the attempt
        holds back, which outlives the clone. `mise ci` runs under
        `--continue-on-error`, because `mise run` otherwise exits at the
        first failing row while another row's processes still write into
        the clone as it is removed. A step that fails ends the attempt as
        failed, its error written into the log.
        """
        lifts = self.holding({lift.name for lift in held})
        names = "-".join(lift.name for lift in held).replace("/", "-")
        log   = logs / (f"without-{names}.log" if held else "whole.log")

        logs.mkdir(exist_ok=True, parents=True)

        with TemporaryDirectory(prefix="squirtl-lift.") as scratch, log.open(
            "w",
            encoding = "utf-8"
        ) as output:
            clone = Checkout(root=Path.cwd()).cloned(Path(scratch) / "clone", output)

            try:
                lifts.write(clone)
                clone.run("mise", "run", "--continue-on-error", "repo:ci")
            except (CalledProcessError, ValueError) as error:
                print(error, file=output)
                passed = False
            else:
                passed = True

        return Attempt(held=held, log=log, passed=passed)

    def holding(self, names: Collection[str]) -> Self:
        """
        Copies the lifts with the lift of each pin `names` lists left out,
        so the pin stays where it stands.
        """
        return self.model_copy(
            update = {"found": tuple(manager.holding(names) for manager in self.found)}
        )

    def lift(self, *, held: Iterable[str], trying: bool, writing: bool) -> int:
        """
        Prints the table of every lift and each held pin beside its reason,
        then tries the lift, writes it, or both where a lift remains. Each
        held pin stays where it stands, the write stopping with every file
        as it stood where `uv lock` would move a held package, and the write
        runs only after a passing trial where both are asked for.

        A pin is held where `held` or `Holds` names it, where `refused`
        names it, or where it moves with a held pin, since a partner left
        moving fails `repo:audit`.

        Returns:
            The exit status, which is 2 where a hold names a pin the table
            does not list, before any trial or write, 1 where the trial
            fails or the write stops on a held package, and 0 otherwise.
        """
        named = (
            self.refused()
            | dict.fromkeys(held, "`--hold` names it for this run")
            | self.holds
        )
        holds = {
            lift.name: f"it moves with {name}"
            for name in named
            for lift in self.lifts
            if lift.name in SitePins.moving_with(name)
        } | named

        waiting = self.waiting

        if self.lifts:
            print(table_text(self.table), flush=True)
        elif not waiting:
            print("Every pin stands at its newest release")

        if waiting:
            print(f"\n{table_text(self.waits)}", flush=True)

        for lift in self.lifts:
            if lift.name in holds:
                print(
                    f"Leaving {lift.name} at {lift.current}, "
                    f"because {holds[lift.name]}",
                    flush = True
                )

        if unknown := sorted(holds.keys() - {lift.name for lift in self.lifts}):
            Console(stderr=True).out(
                f"The table lists no pin named {', '.join(unknown)} to hold, so the "
                "lift stops before any trial or write",
                highlight = False
            )
            return 2

        lifts = self.holding(holds.keys())

        if not lifts.lifts:
            return 0

        if trying:
            trial = lifts.tried(Path(".cache/lift"))
            print(trial.verdict, flush=True)

            if trial.status:
                return trial.status

        if writing:
            try:
                lifts.write(Checkout(root=Path.cwd()))
            except HeldPackageMoved as error:
                Console(stderr=True).out(
                    f"{error}\nThe write stops with every file as it stood",
                    highlight = False
                )
                return 1

        return 0

    @classmethod
    def read(cls) -> Self:
        """
        Reads every manager's report at once, since each waits on a
        registry, marks the open Dependabot alerts each lift clears, and
        reads the holds `Holds` declares.
        """
        alerts = Alert.listed()

        return cls(
            found = tuple(
                manager.clearing(alerts)
                for manager in concurrently(cls.managers, methodcaller("read"))
            ),
            holds = Holds.read().reasons
        )

    def refused(self) -> dict[str, str]:
        """
        Reads the reason the lift of mise itself stays out of this run,
        where the mise on the path is older than the newest release, since
        mise exits on a `min_version` above its own version, which would
        fail every command of a trial and a write.
        """
        return {
            lift.name: (
                f"the running mise {running} refuses a `min_version` of "
                f"{lift.newest} until `mise self-update` moves it"
            )
            for lift in self.lifts
            if lift.floor and (running := ToolLifts.running()) < Version(lift.newest)
        }

    def tried(self, logs: Path) -> Trial:
        """
        Tries the whole lift in a scratch clone and, where `mise ci` fails
        there, tries it again holding back each major lift in turn and,
        where none of those passes, each remaining pin in turn, printing
        each attempt's sentence as it ends, since each runs for minutes.
        Each of `groups` is held back as one, and it counts as major where
        any of its lifts is.
        """
        attempts = []
        groups   = self.groups
        majors   = [group for group in groups if any(lift.major for lift in group)]

        for stage in ([()], majors, [group for group in groups if group not in majors]):
            for held in stage:
                attempts.append(self.attempt(held, logs))
                print(attempts[-1].sentence, flush=True)

            if any(attempt.passed for attempt in attempts):
                break

        return Trial(attempts=tuple(attempts))

    def write(self, checkout: Checkout):
        """
        Writes every lift into `checkout` in the managers' order, then
        re-resolves every lockfile through `lock:sync`, building `.venv`
        again on the interpreter the lift pins where `python` moves, since
        `uv sync` alone keeps `.venv` on the interpreter it was built
        on while that interpreter satisfies `requires-python`, as a move
        within the minor leaves it. Where a held package moves, it puts
        back each file of the exact pins as it stood beside the lockfiles
        `PackageLifts` puts back.

        Raises:
            HeldPackageMoved: Where a lockfile leaves a held package off its
                              current release.
        """
        pinned = {
            lift.home: (checkout.root / lift.home).read_bytes()
            for manager in self.found
            if isinstance(manager, RequirementLifts)
            for lift in manager.lifts
        }

        try:
            for manager in self.found:
                manager.write(checkout)
        except HeldPackageMoved:
            for home, text in pinned.items():
                (checkout.root / home).write_bytes(text)

            raise

        for command in (
            ("mise", "run", "lock:sync"),
            *(
                (
                    ("mise", "x", "--", "uv", "venv", "--clear"),
                    ("mise", "x", "--", "uv", "sync")
                )
                if any(lift.interpreter for lift in self.lifts)
                else ()
            )
        ):
            checkout.run(*command)
