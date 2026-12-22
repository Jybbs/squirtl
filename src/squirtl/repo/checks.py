"""
Defines the checks `repo:audit` runs, each a `Check` whose `scan` yields one
`Finding` for each divergence it reads across the files of the checkout, and
`Audit`, which runs every check and prints each finding as an annotation.
"""

from abc             import ABC, abstractmethod
from ast             import AsyncFunctionDef, ClassDef, FunctionDef, Import, ImportFrom, get_docstring, parse, walk
from collections     import Counter, defaultdict
from collections.abc import Callable, Iterator
from functools       import cache
from itertools       import chain, compress, product
from json            import dumps
from operator        import methodcaller
from packaging.specifiers import SpecifierSet
from packaging.version    import Version
from pathlib              import Path
from re     import fullmatch
from typing import ClassVar, Self

from squirtl.cli              import app
from squirtl.docs.outputs     import Inventory
from squirtl.docs.results     import Results, Trained
from squirtl.docs.schemas     import Bibliography, Manuscripts
from squirtl.emulator.schemas import Record
from squirtl.identity.schemas import Identity
from squirtl.repo.schemas import (
    Actions, Citation, Finding, Labels, License, Lockfile, Manifest, MiseConfig,
    Project, PullRequestTemplate, ReleaseNotes, Rulesets, Scripts, Severity,
    SiteLockfile, SiteManifest, SiteTsconfig, Tasks, Templates, Tree, Unreadable, Workflow,
    WorkflowJob, Workflows
)
from squirtl.runs.schemas import Run


class Audit(Record):
    """
    The findings of every check `Check` declares, each finding held once
    however many checks report it.
    """

    findings: tuple[Finding, ...]
    """
    Every finding, in the order the checks report them.
    """

    @classmethod
    def read(cls) -> Self:
        """
        Runs every check, reading each record once however many checks take
        it, and takes the findings reporting each file a check's record
        fails to parse from in place of that check's findings.
        """
        documents = cache(methodcaller("read"))
        findings  = {}

        for kind in Check.__subclasses__():
            try:
                for finding in kind.read(documents).scan():
                    findings[finding] = None
            except Unreadable as error:
                findings |= dict.fromkeys(error.args)

        return cls(findings=tuple(findings))

    def report(self) -> int:
        """
        Prints each finding as an annotation, or a line saying every check
        passed where none diverges.

        Returns:
            The exit status, which is 1 where any finding is an error and 0
            otherwise.
        """
        annotations = "\n".join(finding.annotation for finding in self.findings)

        print(annotations or "Every check passed")
        return int(any(finding.severity is Severity.ERROR for finding in self.findings))


class Check(Record, ABC):
    """
    The base of one check `repo:audit` runs, each field the record of the
    files the check reads, which `read` builds from the reader it is handed.
    """

    @classmethod
    def read(cls, documents: Callable[[type], Record]) -> Self:
        """
        Builds the check from the record `documents` reads for each field's
        type, a reader a caller running several checks shares so each record
        is read once, raising `Unreadable` once every field is read where
        any file fails to parse.
        """
        fields  = cls.model_fields
        records = Unreadable.gather(
            (field.annotation for field in fields.values()),
            documents
        )

        return cls(**dict(zip(fields, records)))

    @abstractmethod
    def scan(self) -> Iterator[Finding]:
        """
        Yields one finding for each divergence the check reads.
        """


class Anchors(Check):
    """
    Fails on each anchor or alias an action manifest carries, since GitHub's
    parser of action manifests refuses both, whereas a workflow file may
    carry them.
    """

    actions: Actions

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each line of a manifest carrying an anchor or
        an alias.
        """
        for action in self.actions.actions:
            for line in action.anchors:
                yield Finding(
                    file    = action.path,
                    line    = line,
                    message = (
                        f"`{action.path}` carries a YAML anchor or alias, which "
                        "GitHub's parser of action manifests refuses"
                    )
                )


class Attribution(Check):
    """
    Holds each license file and `CITATION.cff` to the license, the authors,
    the name, and the version `[project]` declares.
    """

    citation : Citation
    project  : Project

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for a license file titled for another license or
        whose copyright line leaves out an author, the findings `Unreadable`
        holds for each license file that fails to read, and a finding for
        each title, version, license, or author `CITATION.cff` names that
        the manifest does not, a value compared without regard to case so
        the title may style the name the package installs under.
        """
        project  = self.project
        citation = self.citation.path
        authors  = self.citation.authors
        expected = {
            "license" : project.license,
            "title"   : project.name,
            "version" : str(project.version)
        }

        for path in project.license_files:
            try:
                license = License.from_path(path)
            except Unreadable as error:
                yield from error.args
                continue

            if license.title != f"{project.license} License":
                yield Finding(
                    file    = path,
                    line    = 1,
                    message = (
                        f"`{path}` is titled {license.title!r}, whereas "
                        f"`[project].license` is `{project.license}`"
                    )
                )

            for name in project.credits:
                if name not in (license.holders or ""):
                    yield Finding.locate(
                        path,
                        "Copyright",
                        message = (
                            f"The copyright line of `{path}` leaves out {name}, "
                            "whom `[project].authors` names"
                        )
                    )

        for key, value in expected.items():
            field = self.citation.root.at(key)

            if field and str(field.value).casefold() != value.casefold():
                yield Finding(
                    file    = citation,
                    line    = field.line,
                    message = (
                        f"`{citation}` names the {key} {field.value!r}, whereas "
                        f"`[project]` declares {value!r}"
                    )
                )

        for name, line in authors.items():
            if name not in project.credits:
                yield Finding(
                    file    = citation,
                    line    = line,
                    message = (
                        f"`{citation}` credits {name}, whom `[project].authors` "
                        "leaves out"
                    )
                )

        for name in project.credits:
            if name not in authors:
                yield Finding.locate(
                    citation,
                    "authors",
                    message = (
                        f"`{citation}` leaves out {name}, whom `[project].authors` "
                        "names"
                    )
                )


class Commits(Check):
    """
    Holds every action the workflows and the action manifests run to one
    commit, wherever it is pinned.
    """

    actions   : Actions
    workflows : Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each step pinning an action that another step
        pins to a different commit.
        """
        pins = defaultdict(lambda: defaultdict(list))

        for path, step in chain(self.workflows.steps, self.actions.steps):
            if pinned := step.pinned:
                action, commit = pinned
                pins[action][commit].append((path, step.line))

        for action, commits in pins.items():
            for commit, homes in commits.items():
                others = ", ".join(f"`{other}`" for other in commits if other != commit)

                for path, line in homes if others else []:
                    yield Finding(
                        file    = path,
                        line    = line,
                        message = (
                            f"`{action}` is pinned to `{commit}` here and to "
                            f"{others} elsewhere"
                        )
                    )


class Docstrings(Check):
    """
    Fails on each module, class, and function in the Python of the checkout
    that carries no docstring.
    """

    tree: Tree

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each definition with no docstring in each `.py`
        file git lists, and the findings `Unreadable` holds for each file
        that fails to parse.
        """
        for file in self.tree.files:
            if file.suffix != ".py":
                continue

            try:
                with Finding.reading(file):
                    module = parse(file.read_text(encoding="utf-8"), filename=file)
            except Unreadable as error:
                yield from error.args
                continue

            if get_docstring(module) is None:
                yield Finding(
                    file    = file,
                    line    = 1,
                    message = f"The module `{file}` carries no docstring"
                )

            for node in walk(module):
                if (
                    isinstance(node, AsyncFunctionDef | ClassDef | FunctionDef)
                    and get_docstring(node) is None
                ):
                    yield Finding(
                        file    = file,
                        line    = node.lineno,
                        message = f"`{node.name}` in `{file}` carries no docstring"
                    )


class Drafts(Check):
    """
    Keeps draft runs to the lockfile audit and the required gate, and
    prevents a draft from cancelling a ready run in progress.
    """

    workflows: Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on the `if` of each job of a pull-request workflow
        that runs on a draft, or on the job where it sets no `if`, and on
        the `cancel-in-progress` of a pull-request workflow that a draft's
        run takes.
        """
        for workflow in self.workflows.workflows:
            if not workflow.pulls:
                continue

            if workflow.cancels_drafts:
                yield Finding(
                    file = workflow.path,
                    line = workflow.root.at("concurrency", "cancel-in-progress").line,
                    message = (
                        "A draft pull request's run cancels the run in "
                        "progress, since `cancel-in-progress` lacks "
                        f"`{WorkflowJob.draft}`"
                    )
                )

            for job in workflow.jobs:
                if job.drafts and not job.gate and job.tasks != ["lock:check"]:
                    yield Finding(
                        file    = workflow.path,
                        line    = (job.at("if") or job).line,
                        message = (
                            f"The job `{job.key}` runs on a draft pull request, "
                            f"since its `if` lacks `{WorkflowJob.draft}`"
                        )
                    )


class Footnotes(Check):
    """
    Holds each footnote labeled by a key in every Markdown file git tracks
    to what `src/squirtl/docs/references.bib` writes, so an unknown key, a
    hand-typed or stale definition, a misplaced one, and an uncited one each
    fail the audit.
    """

    bibliography: Bibliography

    manuscripts: Manuscripts

    @classmethod
    def read(cls, documents: Callable[[type], Record]) -> Self:
        """
        Builds the check as `Check.read` does, raising `Unreadable` on
        `src/squirtl/docs/references.bib` where it fails to read or git
        cannot list the Markdown files, and on a Markdown file that fails
        to decode.
        """
        with Finding.reading(Bibliography.path):
            return super().read(documents)

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at the line of each way a Markdown file diverges
        from what `squirtl write docs` writes into it.
        """
        for file in self.manuscripts.files:
            for fault in file.faults(self.bibliography):
                yield Finding(file=file.path, line=fault.line, message=fault.message)


class Gates(Check):
    """
    Holds every workflow to the one gate it ends on, the job running
    `WorkflowJob.brief`, which waits on every other job whatever their
    results, and holds each check a ruleset requires to the name of a
    pull-request workflow's gate.
    """

    rulesets  : Rulesets
    workflows : Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for a workflow running `WorkflowJob.brief` in no
        job or in more than one, for a gate setting no name, running under
        another `if` than `always()`, alone or beside `WorkflowJob.draft`,
        or waiting on fewer than every other job, and for a required check
        no pull-request workflow's gate reports.
        """
        reported = set()

        for workflow in self.workflows.workflows:
            path  = workflow.path
            jobs  = workflow.jobs
            gates = [job for job in jobs if job.gate]

            if not gates:
                yield Finding(
                    file    = path,
                    line    = (workflow.root.at("jobs") or workflow.root).line,
                    message = (
                        f"`{path}` ends on no gate, since no job runs "
                        f"`{WorkflowJob.brief}`"
                    )
                )

            count = len(gates)

            for gate in gates:
                missing = sorted({job.key for job in jobs} - {gate.key, *gate.needs})
                name    = gate.get("name")
                faults  = {
                    "lacks `if: always()`, so a failed job skips it": not gate.always,
                    f"is one of {count} jobs running `{WorkflowJob.brief}`" : count > 1,
                    f"sets no name, so its check reports as `{gate.key}`"   : not name,
                    f"waits on no {', '.join(missing)}": bool(missing)
                }

                for fault in compress(faults, faults.values()):
                    yield Finding(
                        file    = path,
                        line    = gate.line,
                        message = f"The gate `{gate.key}` {fault}"
                    )

                if workflow.pulls:
                    reported.add(name or gate.key)

        for path, ruleset in self.rulesets.rulesets.items():
            for check in ruleset.checks:
                if check not in reported:
                    yield Finding.locate(
                        path,
                        dumps(check, ensure_ascii=False),
                        message = (
                            f"`{ruleset.name}` requires the check {check!r}, which "
                            "no gate of a pull-request workflow reports"
                        )
                    )


class Imports(Check):
    """
    Holds each import of one subject of the package from another to the
    subjects beneath it, so no subject reaches up into the code that drives
    it.
    """

    # `beneath` names the subjects each subject imports directly, and each
    # subject also reaches every subject those reach, whereas a subject
    # missing from it imports no other.
    beneath: ClassVar[dict[str, tuple[str, ...]]] = {
        "agent"       : ("emulator",),
        "cli"         : ("docs", "releases"),
        "docs"        : (
            "agent", "evaluation", "identity", "markdown", "reward", "runs"
        ),
        "environment" : ("reward",),
        "evaluation"  : ("agent", "environment", "markdown"),
        "releases"    : ("agent", "docs", "runs"),
        "repo"        : ("cli", "docs", "emulator", "releases"),
        "reward"      : ("emulator",),
        "runs"        : ("evaluation", "search"),
        "search"      : ("agent", "environment")
    }

    manifest : Manifest
    tree     : Tree

    @property
    def reach(self) -> dict[str, set[str]]:
        """
        Gathers every subject each subject in `beneath` reaches, through the
        subjects it imports directly and every subject those reach.
        """
        reach = {subject: set(subjects) for subject, subjects in self.beneath.items()}

        for middle in reach:
            for subjects in reach.values():
                if middle in subjects:
                    subjects |= reach[middle]

        return reach

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each import a module of the package makes
        from a subject its own subject does not reach, and the findings
        `Unreadable` holds for each module that fails to parse.
        """
        reach = self.reach

        for package in self.manifest.packages:
            for module in self.tree.under(package):
                if module.suffix != ".py":
                    continue

                subject = module.relative_to(package).parts[0]
                allowed = {subject, *reach.get(subject, ())}

                try:
                    with Finding.reading(module):
                        nodes = walk(
                            parse(module.read_text(encoding="utf-8"), filename=module)
                        )
                except Unreadable as error:
                    yield from error.args
                    continue

                for node in nodes:
                    match node:
                        case Import(names=aliases):
                            names = [alias.name for alias in aliases]
                        case ImportFrom(level=0, module=str() as name): names = [name]
                        case _: continue

                    for name in names:
                        match name.split("."):
                            case [package.name, other, *_] if other not in allowed:
                                yield Finding(
                                    file    = module,
                                    line    = node.lineno,
                                    message = (
                                        f"`{module}` imports `{name}`, which sits "
                                        f"outside the subjects beneath `{subject}`"
                                    )
                                )


class Inputs(Check):
    """
    Holds each input a step passes an action of this repository to the
    inputs the action's manifest declares, since GitHub only warns about an
    undeclared input before running the action on its defaults.
    """

    actions   : Actions
    workflows : Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each input a step passes that the manifest of
        the action it uses leaves out.
        """
        manifests = self.actions.manifests

        for path, step in chain(self.workflows.steps, self.actions.steps):
            action = manifests.get(step.local)

            for name, value in step.fields("with").items() if action else []:
                if name not in action.inputs:
                    yield Finding(
                        file    = path,
                        line    = value.line,
                        message = f"`{name}` is no input `{action.path}` declares"
                    )


class Installs(Check):
    """
    Holds every `bun install` a script or a task declared in TOML runs
    to the lockfile, so no install resolves a version `bun.lock` does not
    record, and refuses `bunx`, which can run a copy of a tool from outside
    `node_modules`.
    """

    # `bun --help` lists `bun i` as the short form of `bun install` and `bun x`
    # as the command `bunx` runs.
    installing: ClassVar[tuple[tuple[str, ...], ...]] = (
        ("bun", "i"),
        ("bun", "install"),
        ("bun", "--no-orphans", "i"),
        ("bun", "--no-orphans", "install")
    )
    running: ClassVar[tuple[tuple[str, ...], ...]] = (
        ("bun", "x"),
        ("bun", "--no-orphans", "x"),
        ("bunx",)
    )

    scripts : Scripts
    tasks   : Tasks

    def fault(self, command: tuple[str, ...], options: tuple[str, ...]) -> str | None:
        """
        Names what one run of `command` taking `options` breaks.

        Returns:
            The clause naming the fault, or `None` where the run breaks
            nothing.
        """
        if command in self.running:
            return "can run a copy of a tool from outside `node_modules`"

        if {"--frozen-lockfile", "--lockfile-only"}.isdisjoint(options):
            return "carries neither `--frozen-lockfile` nor `--lockfile-only`"

        return None

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each line of a script that runs `bunx` under
        either of its names or a `bun install` under either of its names
        carrying neither `--frozen-lockfile` nor `--lockfile-only`, and on
        the first line after the name of a task declared in TOML that holds
        such a command.
        """
        commands = (*self.installing, *self.running)

        for script in self.scripts.scripts:
            for command in commands:
                for line, options in script.runs(*command):
                    if fault := self.fault(command, options):
                        yield Finding(
                            file    = script.path,
                            line    = line,
                            message = (
                                f"`{' '.join(command)}` in `{script.path}` "
                                f"{fault}"
                            )
                        )

        for task in self.tasks.tasks:
            for command in commands:
                for options in task.runs(*command):
                    if fault := self.fault(command, options):
                        yield Finding.locate(
                            task.file,
                            task.name,
                            " ".join(command),
                            message = (
                                f"`{' '.join(command)}` in the task `{task.name}` "
                                f"{fault}"
                            )
                        )


class LabelCheck(Check):
    """
    Holds the label registry to the release-notes categories and the issue
    templates naming its labels, and each label to a name and a color no
    other label shares.
    """

    labels    : Labels
    notes     : ReleaseNotes
    templates : Templates

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for a name or a color two labels share, for a label
        a category or a template names that the registry does not declare,
        and for a declared label sitting in no category or in more than one,
        leaving out the `*` category, which catches every pull request no
        earlier category files.
        """
        declared = self.labels.names
        filed    = Counter()

        for kind in ("name", "color"):
            shared = Counter(getattr(label, kind) for label in self.labels.labels)

            for value, count in shared.items():
                if count > 1:
                    yield Finding.locate(
                        Labels.file,
                        f'"{value}"',
                        message = f"{count} labels share the {kind} `{value}`"
                    )

        for category in self.notes.categories:
            filed.update(labels := category.get("labels", default=[]))

            for label in labels:
                if label != "*" and label not in declared:
                    yield Finding(
                        file    = self.notes.path,
                        line    = category.line,
                        message = (
                            f"The release-notes category {category.get('title')!r} "
                            f"names `{label}`, which `{Labels.file}` does not declare"
                        )
                    )

        for name in sorted(declared):
            if filed[name] != 1:
                yield Finding.locate(
                    Labels.file,
                    f'"{name}"',
                    message = (
                        f"`{name}` sits in {filed[name]} release-notes categories "
                        "rather than one"
                        if filed[name]
                        else f"`{name}` sits in no release-notes category"
                    )
                )

        for template in self.templates.templates:
            for label in template.labels:
                if label not in declared:
                    yield Finding(
                        file    = template.path,
                        line    = (template.root.at("labels") or template.root).line,
                        message = (
                            f"`{template.path}` sets `{label}`, which "
                            f"`{Labels.file}` does not declare"
                        )
                    )


class Layout(Check):
    """
    Holds the package to the layout its subjects follow, meaning every
    module inside a subpackage, no `__init__.py` beside the one an
    entry point names, each module and subpackage named for its role in
    `snake_case` and never `utils`, and each test module mirroring a module.
    """

    # `unmirrored` holds the test modules that mirror no module by design,
    # meaning the task tests, the command line's smoke test, and the
    # isolation tests.
    unmirrored: ClassVar[tuple[str, ...]] = (
        "tests/py/cli/app.py", "tests/py/isolation.py", "tests/py/tasks/**"
    )

    manifest : Manifest
    project  : Project
    tree     : Tree

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each module at the root of a package, each
        `__init__.py` no entry point names, each module or subpackage named
        outside `snake_case` or named `utils`, and each test module pytest
        collects that mirrors no module and that `unmirrored` leaves out.
        """
        files   = set(self.tree.files)
        entries = {
            package.parent.joinpath(*module.split("."), "__init__.py")
            for package in self.manifest.packages
            for module in self.project.entries
        }

        for package in self.manifest.packages:
            for module in self.tree.under(package):
                if module.suffix != ".py":
                    continue

                if module.parent == package:
                    yield Finding(
                        file    = module,
                        message = (
                            f"`{module}` sits at the root of `{package}`, outside "
                            "every subpackage"
                        )
                    )

                if module.name == "__init__.py" and module not in entries:
                    yield Finding(
                        file    = module,
                        message = (
                            f"`{module}` makes a package no entry point names, "
                            "whereas every other subpackage is a namespace package"
                        )
                    )

                for part in module.relative_to(package).with_suffix("").parts:
                    if part == "utils":
                        yield Finding(
                            file    = module,
                            message = (
                                f"`{part}` in `{module}` names no role a reader "
                                "can find"
                            )
                        )

                    elif part != "__init__" and not fullmatch(
                        r"[a-z][a-z0-9]*(_[a-z0-9]+)*",
                        part
                    ):
                        yield Finding(
                            file    = module,
                            message = f"`{part}` in `{module}` is not `snake_case`"
                        )

        for test in self.tree.files:
            if (
                self.manifest.collects(test)
                and not any(test.full_match(pattern) for pattern in self.unmirrored)
                and files.isdisjoint(self.manifest.mirrors(test))
            ):
                yield Finding(
                    file    = test,
                    message = f"`{test}` mirrors no module of the package"
                )


class Marks(Check):
    """
    Holds the headings of the pull request template, the name of every
    workflow and of the gate it ends on, and the label registry to the
    project marks the identity declares, so each section opens on the mark
    placed on it, every workflow on the workflows' mark, every gate on the
    gates' mark, and no label on a project mark.
    """

    identity  : Identity
    labels    : Labels
    template  : PullRequestTemplate
    workflows : Workflows

    @classmethod
    def read(cls, documents: Callable[[type], Record]) -> Self:
        """
        Builds the check as `Check.read` builds it, raising `Unreadable`
        on `Rendered.identity` where the identity fails to parse or to
        validate.
        """
        with Finding.reading(Rendered.identity):
            return super().read(documents)

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each of these, leaving a gate that sets no name
        to `Gates`, which reports it:

        - A heading of the template naming no section the identity places a
          mark on, or opening on other than the mark it places on the
          section the heading ends on
        - A workflow whose name opens on other than the workflows' mark
        - A gate whose name opens on other than the gates' mark
        - A label whose glyph is a project mark
        """
        headings  = self.identity.headings
        mark      = self.identity.workflow_mark
        gate_mark = self.identity.gate_mark

        # Strips the variation selector U+FE0F, so a label drawing a mark
        # without it still matches.
        bare   = methodcaller("removesuffix", "\ufe0f")
        glyphs = {bare(project.glyph) for project in self.identity.project_marks}

        for line, heading in self.template.headings:
            if (section := next(filter(heading.endswith, headings), None)) is None:
                yield Finding(
                    file    = PullRequestTemplate.file,
                    line    = line,
                    message = (
                        f"The heading {heading!r} names no section the identity "
                        "places a mark on"
                    )
                )
            elif heading != (expected := f"{headings[section]} {section}"):
                yield Finding(
                    file    = PullRequestTemplate.file,
                    line    = line,
                    message = (
                        f"The heading {heading!r} reads other than {expected!r}, "
                        f"the mark the identity places on {section!r} before its name"
                    )
                )

        for workflow in self.workflows.workflows:
            name = workflow.root.get("name", default="")

            if not str(name).startswith(f"{mark} "):
                yield Finding(
                    file    = workflow.path,
                    line    = (workflow.root.at("name") or workflow.root).line,
                    message = (
                        f"`{workflow.path}` is named {name!r}, which opens on "
                        f"other than `{mark}`, the mark of every workflow"
                    )
                )

            for job in workflow.jobs:
                if (
                    job.gate
                    and (named := job.get("name"))
                    and not str(named).startswith(f"{gate_mark} ")
                ):
                    yield Finding(
                        file    = workflow.path,
                        line    = job.line,
                        message = (
                            f"The gate `{job.key}` is named {named!r}, which opens "
                            f"on other than `{gate_mark}`, the mark of every gate"
                        )
                    )

        for label in self.labels.labels:
            if bare(label.glyph) in glyphs:
                yield Finding.locate(
                    Labels.file,
                    f'"{label.name}"',
                    message = (
                        f"The label `{label.name}` takes a project mark as its "
                        "glyph"
                    )
                )


class Pins(Check):
    """
    Holds the Python and the uv `.mise/config.toml` pins to each manifest
    key repeating them, and each build requirement and build constraint the
    manifest declares to an exact pin.
    """

    manifest : Manifest
    mise     : MiseConfig
    project  : Project

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for a `requires-python` opening on another minor
        than the Python mise pins, a `target-version` naming another minor,
        a `required-version` admitting another uv than the one mise pins,
        and each build requirement or constraint that pins no exact version
        through one `==` specifier.
        """
        file    = Manifest.file
        python  = self.mise.python
        minor   = f"{python.major}.{python.minor}"
        uv      = SpecifierSet(f"=={self.mise.uv}")
        pinning = f"the Python {python} `{MiseConfig.file}` pins makes it"
        floors  = {
            Version(specifier.version).release[:2]
            for specifier in self.project.requires_python
            if specifier.operator == ">="
        }

        if floors != {python.release[:2]}:
            yield Finding.locate(
                file,
                "requires-python",
                message = (
                    f"`requires-python` is `{self.project.requires_python}`, "
                    f"whereas {pinning} `>={minor}`"
                )
            )

        if self.manifest.target_version != minor:
            yield Finding.locate(
                file,
                "[tool.prose]",
                "target-version",
                message = (
                    f"`target-version` is `{self.manifest.target_version}` under "
                    f"`[tool.prose]`, whereas {pinning} `{minor}`"
                )
            )

        if self.manifest.uv_version != uv:
            yield Finding.locate(
                file,
                "[tool.uv]",
                "required-version",
                message = (
                    f"`required-version` is `{self.manifest.uv_version}` under "
                    f"`[tool.uv]`, whereas the uv {self.mise.uv} `{MiseConfig.file}` "
                    f"pins makes it `{uv}`"
                )
            )

        for key, requirements in (
            ("[build-system]", self.manifest.build_requirements),
            ("build-constraint-dependencies", self.manifest.build_constraints)
        ):
            for requirement in requirements:
                if Manifest.exact_pin(requirement) is None:
                    yield Finding.locate(
                        file,
                        key,
                        requirement.name,
                        message = f"`{requirement}` under `{key}` pins no exact version"
                    )


class Rendered(Check):
    """
    Holds each file the inventory lists to the declaration it is written
    from, so a hand edit and a declaration changed without `mise write` each
    fail the audit.
    """

    identity: ClassVar[Path] = Path("src/squirtl/identity/identity.toml")

    inventory: Inventory

    @classmethod
    def read(cls, documents: Callable[[type], Record]) -> Self:
        """
        Builds the check from the inventory of the `squirtl` command,
        the one `squirtl write docs` writes. It raises `Unreadable` on
        `identity` where the identity fails to parse or to validate, on the
        record of each run under `docs/runs/` that `trained` refuses, on a
        page whose markers fail to read, at the line naming the fault, and
        on the root of the checkout where any other part of the inventory
        fails to read.
        """
        with Finding.reading(cls.identity):
            Identity.read()

        Unreadable.gather(Results.directories(), cls.trained)

        with Finding.reading(Path(".")):
            return cls(inventory=Inventory.read(app))

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each file that is missing or holds anything
        other than what its declaration gives it.
        """
        for output in self.inventory.drifted:
            yield Finding(
                file    = output.path,
                message = (
                    f"`{output.path}` has drifted from the declaration it is "
                    "written from, which `mise write` writes it from again"
                )
            )

    @staticmethod
    def trained(directory: Path) -> Trained | None:
        """
        Reads the run `directory` holds as the Results section reads it,
        raising `Unreadable` on the run's `run.json` where the run fails to
        read or the section refuses it.
        """
        with Finding.reading(directory / Run.file):
            return Trained.read(directory)


class Rows(Check):
    """
    Holds the tasks the pull-request rows run to the tasks `sweep` depends
    on, so `mise ci` runs on a laptop what every pull request runs.
    """

    sweep: ClassVar[str] = "repo:ci"

    tasks     : Tasks
    workflows : Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each task a job of a pull-request workflow runs
        that `sweep` does not depend on, gates left aside, and for each task
        `sweep` depends on that no such job runs.
        """
        sweep = self.tasks.named.get(self.sweep)
        rows  = {
            task: (workflow.path, job.line)
            for workflow in self.workflows.workflows
            if workflow.pulls
            for job in workflow.jobs
            if not job.gate
            for task in job.tasks
        }

        if sweep is None:
            yield Finding(
                file    = MiseConfig.file,
                message = f"mise lists no `{self.sweep}` task"
            )
            return

        for task, (path, line) in rows.items():
            if task not in sweep.depends:
                yield Finding(
                    file    = path,
                    line    = line,
                    message = (
                        f"A pull-request row runs `{task}`, which `{self.sweep}` "
                        "does not depend on"
                    )
                )

        for task in sweep.depends:
            if task not in rows:
                yield Finding.locate(
                    sweep.file,
                    "depends",
                    message = (
                        f"`{self.sweep}` depends on `{task}`, which no pull-request "
                        "row runs"
                    )
                )


class Runners(Check):
    """
    Holds every job the workflows run to one runner image.
    """

    workflows: Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each job's `runs-on` where the workflows name
        more than one image.
        """
        images = defaultdict(list)

        for path, job in self.workflows.jobs:
            if runner := job.at("runs-on"):
                images[str(runner.value)].append((path, runner.line, job.key))

        for image, homes in images.items() if len(images) > 1 else []:
            others = ", ".join(f"`{other}`" for other in images if other != image)

            for path, line, key in homes:
                yield Finding(
                    file    = path,
                    line    = line,
                    message = (
                        f"`{key}` runs on `{image}`, whereas other jobs run on "
                        f"{others}"
                    )
                )


class ScriptCheck(Check):
    """
    Holds the inline metadata of each script under `.mise/` to the lockfile
    and the manifest it repeats, and every `uv run` a script or a task
    declared in TOML starts to the flags keeping it inside the lockfile.
    """

    lockfile : Lockfile
    project  : Project
    scripts  : Scripts
    tasks    : Tasks

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for a script's `requires-python` other than the
        manifest's, for each package its metadata declares that `uv.lock`
        resolves at no version or at one the declaration does not admit, for
        each `uv run` a script or a TOML task starts opening on anything but
        `--exact --locked`, and for a shebang running a script with metadata
        of its own without `--script` after them.
        """
        expected = self.project.requires_python

        for script in self.scripts.scripts:
            path     = script.path
            metadata = script.metadata

            if metadata and metadata.requires_python not in {None, expected}:
                yield Finding.locate(
                    path,
                    "requires-python",
                    message = (
                        f"`{path}` declares `requires-python` as "
                        f"`{metadata.requires_python}`, whereas `[project]` "
                        f"declares `{expected}`"
                    )
                )

            for requirement in metadata.dependencies if metadata else []:
                locked = self.lockfile.resolved(requirement.name)

                if not locked or not all(map(requirement.specifier.contains, locked)):
                    yield Finding.locate(
                        path,
                        "# /// script",
                        requirement.name,
                        message = (
                            f"`{path}` declares `{requirement}`, whereas "
                            f"`{Lockfile.file}` resolves "
                            f"{', '.join(map(str, locked)) or 'no version of it'}"
                        )
                    )

            for line, options in script.runs("uv", "run"):
                if options[:2] != ("--exact", "--locked"):
                    yield Finding(
                        file    = path,
                        line    = line,
                        message = (
                            f"`uv run` in `{path}` opens on no "
                            "`--exact --locked`"
                        )
                    )

                elif line == 1 and metadata and options[2:3] != ("--script",):
                    yield Finding(
                        file    = path,
                        line    = line,
                        message = (
                            f"`{path}` declares its own dependencies, whereas "
                            "its shebang takes no `--script` after "
                            "`--exact --locked`"
                        )
                    )

        for task in self.tasks.tasks:
            for options in task.runs("uv", "run"):
                if options[:2] != ("--exact", "--locked"):
                    yield Finding.locate(
                        task.file,
                        task.name,
                        "uv run",
                        message = (
                            f"`uv run` in the task `{task.name}` opens on no "
                            "`--exact --locked`"
                        )
                    )


class SiteCopies(Check):
    """
    Holds each package `shared` lists to the one copy of it `bun.lock`
    resolves, since the manifest of `vitepress` declares each as a range,
    which a lift moving `vitepress` can move past the version the site pins.
    """

    shared: ClassVar[tuple[str, ...]] = ("@vueuse/core", "vue")

    lockfile: SiteLockfile

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on the line of `package.json` pinning each package
        `shared` lists that the lockfile resolves more than once, naming
        each path a further copy is installed at.
        """
        for name in self.shared:
            if paths := self.lockfile.nested(name):
                yield Finding.locate(
                    SiteManifest.file,
                    f'"{name}"',
                    message = (
                        f"`{SiteLockfile.file}` resolves `{name}` more than once, "
                        f"nesting a copy at {', '.join(f'`{path}`' for path in paths)}"
                    )
                )


class SitePins(Check):
    """
    Holds each of the docs site's pins to one exact version, and the pins
    that move together, each package `paired` lists beside the package it
    is paired with and the Node.js types beside the Node.js release mise
    installs.
    """

    # Each partner's own manifest pins the package it is paired with, or a
    # package both depend on, to an exact version a pair pinned apart cannot
    # both meet.
    paired: ClassVar[dict[str, tuple[str, ...]]] = {
        "@zag-js/vue" : ("@zag-js/slider",),
        "tailwindcss" : (
            "@tailwindcss/node", "@tailwindcss/oxide", "@tailwindcss/vite"
        ),
        "vitest"      : ("@vitest/coverage-v8",)
    }

    mise : MiseConfig
    site : SiteManifest

    @classmethod
    def moving_with(cls, name: str) -> frozenset[str]:
        """
        Reads the pins that move together with the pin `name`, itself among
        them, meaning the group `paired` holds it in, or `name` alone.
        """
        groups = (frozenset({lead, *partners}) for lead, partners in cls.paired.items())

        return next((group for group in groups if name in group), frozenset({name}))

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on the line of `package.json` pinning each package
        to a range rather than an exact version, on the line pinning each
        package `paired` lists where its version differs from the version
        of the package it is paired with, a pair the manifest leaves out
        passing, and on the line pinning `@types/node` where its major
        differs from the major of the `node` mise pins.
        """
        node = self.mise.node
        pins = self.site.pins

        for name, pin in self.site.ranges.items():
            yield Finding.locate(
                SiteManifest.file,
                f'"{name}"',
                message = (
                    f"`{name}` pins the range `{pin}` rather than an exact "
                    "version"
                )
            )

        for lead, partners in self.paired.items():
            for name in partners:
                if {lead, name} <= pins.keys() and pins[name] != pins[lead]:
                    yield Finding.locate(
                        SiteManifest.file,
                        f'"{name}"',
                        message = (
                            f"`{name}` pins {pins[name]}, whereas `{lead}` pins "
                            f"{pins[lead]}"
                        )
                    )

        if self.site.node_types.major != node.major:
            yield Finding.locate(
                SiteManifest.file,
                '"@types/node"',
                message = (
                    f"`@types/node` pins {self.site.node_types}, whereas "
                    f"`{MiseConfig.file}` pins Node.js {node}"
                )
            )


class SitePushes(Check):
    """
    Holds the push filter of the workflow publishing the site to the root
    manifest, lockfile, and `.mise/bunfig.toml` of the site's packages and
    to every file under `tests/`, so a change to either suite or to the
    packages they run on rebuilds the site.
    """

    pages: ClassVar[Path] = Workflow.directory / "pages.yml"

    watched: ClassVar[tuple[str, ...]] = (
        "package.json", "bun.lock", ".mise/bunfig.toml", "tests/**"
    )

    tree      : Tree
    workflows : Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on the line of the push filter of `pages` for each
        pattern of `watched` matching a file of the checkout that a push can
        touch without running the workflow, naming the first such file and
        counting the rest.
        """
        publishing = [
            workflow
            for workflow in self.workflows.workflows
            if workflow.path == self.pages
        ]

        for workflow, glob in product(publishing, self.watched):
            if left := [
                file
                for file in self.tree.files
                if file.full_match(glob) and not workflow.pushes(file)
            ]:
                yield Finding(
                    file    = workflow.path,
                    line    = workflow.filter_line,
                    message = (
                        f"The push filter of `{workflow.path}` leaves out "
                        f"{naming(left)}, so it needs an entry matching `{glob}`"
                    )
                )


class SiteTypes(Check):
    """
    Holds the site's type check to every TypeScript file of the site's
    suite, so the suite is checked beside the code it covers.
    """

    suite: ClassVar[Path] = Path("tests/site")

    tree     : Tree
    tsconfig : SiteTsconfig

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on the line of `include` in the site's
        `tsconfig.json` where it leaves out a `.ts`, `.tsx`, `.mts`, or
        `.cts` file under `suite`, the extensions the type check reads by
        default, naming the first such file and counting the rest.
        """
        if left := [
            file
            for file in self.tree.under(self.suite)
            if file.suffix in {
                ".cts", ".mts", ".ts", ".tsx"
            } and not self.tsconfig.reads(
                file
            )
        ]:
            yield Finding.locate(
                SiteTsconfig.file,
                '"include"',
                message = (
                    f"`{SiteTsconfig.file}` leaves out {naming(left)}, so it needs "
                    f"an `include` entry matching the files under `{self.suite}/` and "
                    "no `exclude` entry skipping them"
                )
            )


class Subsets(Check):
    """
    Holds the tool subsets the jobs restoring a cache install to the
    subsets the warming jobs save, in both directions, each subset read as
    `jdx/mise-action` keys it, its tools sorted.
    """

    workflows: Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each subset a job under `cache-mode: read`
        passes the provisioning action that no job under `cache-mode: write`
        passes, and for the reverse.
        """
        modes = {"read": defaultdict(list), "write": defaultdict(list)}

        for path, job in self.workflows.jobs:
            for step, subset in job.inputs("tools") if job.cache_mode in modes else []:
                names = " ".join(sorted(subset.split()))
                modes[job.cache_mode][names].append((path, step.line, job.key))

        for mode, other, did, verb in (
            ("read", "write", "installs", "saves"),
            ("write", "read", "saves", "restores")
        ):
            for names, homes in modes[mode].items():
                for path, line, key in homes if names not in modes[other] else []:
                    yield Finding(
                        file    = path,
                        line    = line,
                        message = (
                            f"`{key}` {did} the tool subset `{names}`, which no job "
                            f"{verb}"
                        )
                    )


class Summaries(Check):
    """
    Holds the workflow run's summary to the one writer it has, the gate,
    which runs `WorkflowJob.brief`, so no other job and no composite step
    writes it.
    """

    actions   : Actions
    workflows : Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on each step that writes the summary in a job that
        runs no `WorkflowJob.brief`, and on each step of a composite action
        that writes it.
        """
        for path, job in self.workflows.jobs:
            for step in [] if job.gate else job.steps:
                if step.writes_summary:
                    yield Finding(
                        file    = path,
                        line    = step.line,
                        message = (
                            f"`{job.key}` writes the workflow run's summary, "
                            "which only the gate writes"
                        )
                    )

        for path, step in self.actions.steps:
            if step.writes_summary:
                yield Finding(
                    file    = path,
                    line    = step.line,
                    message = (
                        f"A step of `{path}` writes the workflow run's summary, "
                        "which only a workflow's gate writes"
                    )
                )


class TaskCheck(Check):
    """
    Reports each defect `mise tasks validate` finds in a task's definition,
    a warning as a warning, and each task alias one of mise's own commands
    takes, which `mise tasks validate` leaves unreported.
    """

    tasks: Tasks

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding on the file declaring the task each defect sits in,
        or on `.mise/config.toml` where mise lists no such task, and one on
        the line of a task's file declaring each alias that names a command
        or a command alias `mise usage` lists.
        """
        for task in self.tasks.tasks:
            for alias in sorted(self.tasks.commands.intersection(task.aliases)):
                yield Finding.locate(
                    task.file,
                    "alias",
                    alias,
                    message = (
                        f"`{task.file}` gives `{task.name}` the alias "
                        f"`{alias}`, whereas `mise {alias}` runs mise's own "
                        "command"
                    )
                )

        for issue in self.tasks.issues:
            yield Finding(
                file    = self.tasks.declaring(issue.task),
                message = (
                    f"`{issue.task}` fails `mise tasks validate` with "
                    f"{issue.text}"
                ),
                severity = issue.severity
            )


class Warming(Check):
    """
    Holds the push filter of each workflow saving a cache to the files the
    cache's key is built from, so a push moving a key runs the workflow that
    saves the cache under the new key.
    """

    # `hashed` holds the globs `jdx/mise-action` hashes into its cache key
    # from the root of the checkout, its `MISE_CONFIG_FILE_PATTERNS`.
    hashed: ClassVar[tuple[str, ...]] = (
        ".config/mise/conf.d/*.toml", ".config/mise/conf.d/*/mise*.toml",
        ".config/mise/config.toml", ".config/mise/config.lock",
        ".config/mise/config.*.toml", ".config/mise/config.*.lock",
        ".config/mise/mise.toml", ".config/mise/mise.*.toml",
        ".config/mise/mise.lock", ".config/mise/mise.*.lock",
        ".config/mise.toml", ".config/mise.lock",
        ".config/mise.*.toml", ".config/mise.*.lock",
        ".mise/conf.d/*.toml", ".mise/conf.d/*/mise*.toml",
        ".mise/config.toml", ".mise/config.lock",
        ".mise/config.*.toml", ".mise/config.*.lock",
        "mise/conf.d/*.toml", "mise/conf.d/*/mise*.toml",
        "mise/config.toml", "mise/config.lock",
        "mise/config.*.toml", "mise/config.*.lock",
        ".mise.toml", ".mise.lock",
        ".mise.*.toml", ".mise.*.lock",
        "mise.toml", "mise.lock",
        "mise.*.toml", "mise.*.lock",
        ".tool-versions"
    )

    actions   : Actions
    tree      : Tree
    workflows : Workflows

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each file a cache key is built from that the
        push filter of a workflow saving the cache leaves out, meaning the
        workflow file, the manifest of each action of this repository a
        saving job runs, and each file of the checkout that `hashed` or a
        `hashFiles` call in such a manifest matches.
        """
        manifests = self.actions.manifests

        for workflow in self.workflows.workflows:
            saving = [job for job in workflow.jobs if job.cache_mode == "write"]
            run    = [
                manifests[step.local]
                for job in saving
                for step in job.steps
                if step.local in manifests
            ]
            globs = [
                *self.hashed,
                *chain.from_iterable(manifest.hashed for manifest in run)
            ]
            built = {
                workflow.path,
                *(manifest.path for manifest in run),
                *(
                    file
                    for file in self.tree.files
                    if any(file.full_match(glob) for glob in globs)
                )
            }

            for file in sorted(built) if saving else []:
                if not workflow.pushes(file):
                    yield Finding(
                        file    = workflow.path,
                        line    = workflow.filter_line,
                        message = (
                            f"`{workflow.path}` saves a cache keyed on `{file}`, "
                            "which its push filter leaves out"
                        )
                    )


def naming(files: list[Path]) -> str:
    """
    Names the first of `files` in backticks and counts the rest, so one
    finding stands for every file a check leaves out.
    """
    return f"`{files[0]}`" + (f" and {len(files) - 1} more" if len(files) > 1 else "")
