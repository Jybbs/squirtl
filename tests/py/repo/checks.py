"""
Pins what each check `repo:audit` runs reports, covering:

- The pins the Python, uv, and build homes hold, and the scripts under
  `.mise/` against the lockfile and the manifest
- The license file and `CITATION.cff` against the manifest
- The workflows and the action manifests, meaning their commits, anchors,
  inputs, runners, tool subsets, push filters, draft guards, gates, and the
  steps writing the summary
- The rows of a pull-request workflow against `repo:ci`, and each defect
  `mise tasks validate` reports
- The label registry against the files naming its labels
- The pull request template's headings, the workflows' names, and the
  labels against the project marks the identity declares
- The layout of the package and the docstrings of its Python
- The files `squirtl write docs` writes against their declarations, the
  footnotes of each Markdown file against `src/squirtl/docs/references.bib`, the
  docs site's pins to one exact version and the pins that move together, and
  the flags of each `bun install`
- The push filter of `🕹️ Pages` and the site's type check against the
  root manifest, the root lockfile, and both suites
- How `Audit` reads every check and reports what they find

Each case writes the files it reads under `tmp_path` through the `checkout`
fixture, and hands a check the records git and mise list as records built in
memory, or answers git and mise through the `fp` fixture pytest-subprocess
provides where the audit reads them itself, so no case starts either
program.
"""

from collections.abc   import Callable, Mapping
from json              import dumps
from pathlib           import Path
from pytest            import CaptureFixture, MonkeyPatch, fixture, mark, param, raises
from pytest_subprocess import FakeProcess
from textwrap          import dedent

from squirtl.cli              import app
from squirtl.docs.outputs     import Inventory
from squirtl.docs.results     import Trained
from squirtl.emulator.schemas import Record
from squirtl.repo.checks  import (
    Anchors, Attribution, Audit, Check, Commits, Docstrings, Drafts, Footnotes,
    Gates, Imports, Inputs, Installs, LabelCheck, Layout, Marks, Pins, Rendered,
    Rows, Runners, ScriptCheck, SiteCopies, SitePins, SitePushes, SiteTypes, Subsets, Summaries, TaskCheck, Warming
)
from squirtl.repo.schemas import (
    Finding, Severity, Task, TaskIssue, Tasks, Tree, Unreadable, WorkflowJob
)

type Scan = Callable[..., list[tuple[str, int | None, str]]]


@fixture
def scan(checkout: Callable[[Mapping[str, str]], None]) -> Scan:
    """
    Builds a runner of one check over the files a case writes, which reads
    each record the check declares from those files unless the case hands it
    a record built in memory.

    Returns:
        A function taking the check, the files, and any records, which
        returns each finding as its file, its line, and its message.
    """
    def run(
        check    : type[Check],
        files    : Mapping[str, str],
        *records : Record
    ) -> list[tuple[str, int | None, str]]:
        """
        Writes `files`, then reads and scans the check.
        """
        given = {type(record): record for record in records}

        checkout({path: dedent(text) for path, text in files.items()})

        return [
            (str(finding.file), finding.line, finding.message)
            for finding in (
                check.read(lambda field: given.get(field) or field.read())
                     .scan()
            )
        ]

    return run


@fixture
def workflow() -> str:
    """
    Builds the text of a workflow that a pull request runs, holding a matrix
    row per task beside the gate every check passes.
    """
    return """
        name        : 🕹️ CI
        cache-mode  : read
        permissions : { contents: read }

        on:
          pull_request:

        jobs:
          check:
            name    : ${{ matrix.name }}
            runs-on : ubuntu-26.04

            strategy:
              matrix:
                include:
                  - name  : 🪻 Prose
                    task  : py:lint
                    tools : python uv
                  - name  : 🗝️ Workflows
                    task  : gha:lint
                    tools : zizmor

            steps:
              - uses : actions/checkout@aaa
              - uses : ./.github/actions/provision
                with : { tools: "${{ matrix.tools }}" }
              - env  : { TASK: "${{ matrix.task }}" }
                run  : mise run "$TASK"

          brief:
            name    : 🎒 Brief
            if      : always()
            needs   : check
            runs-on : ubuntu-26.04

            steps:
              - uses : ./.github/actions/provision
                with : { tools: python uv }
              - run : mise run gha:brief
        """


@fixture
def provision() -> str:
    """
    Builds the text of a composite action manifest declaring the one input
    `tools`.
    """
    return """
        name: Provision

        inputs:
          tools:
            required: true

        runs:
          using: composite

          steps:
            - uses : jdx/mise-action@ccc
              with : { install_args: "${{ inputs.tools }}" }
        """


@mark.parametrize(
    ("rewrite", "found"),
    [
        param(("", ""), [], id="clean"),
        param(
            ('requires-python = ">=3.14"', 'requires-python = ">=3.13"'),
            [
                (
                    12,
                    "`requires-python` is `>=3.13`, whereas the Python 3.14.6 "
                    "`.mise/config.toml` pins makes it `>=3.14`"
                )
            ],
            id = "requires-python"
        ),
        param(
            ('target-version = "3.14"', 'target-version = "3.13"'),
            [
                (
                    22,
                    "`target-version` is `3.13` under `[tool.prose]`, whereas the "
                    "Python 3.14.6 `.mise/config.toml` pins makes it `3.14`"
                )
            ],
            id = "target-version"
        ),
        param(
            ('"==0.12.13"', '">=0.12"'),
            [
                (
                    31,
                    "`required-version` is `>=0.12` under `[tool.uv]`, whereas the "
                    "uv 0.12.13 `.mise/config.toml` pins makes it `==0.12.13`"
                )
            ],
            id = "required-version"
        ),
        param(
            ("hatchling==1.32.4", "hatchling>=1.32"),
            [(3, "`hatchling>=1.32` under `[build-system]` pins no exact version")],
            id = "build-requirement"
        ),
        param(
            ("packaging==26.3", "packaging==26.*"),
            [
                (
                    30,
                    "`packaging==26.*` under `build-constraint-dependencies` pins "
                    "no exact version"
                )
            ],
            id = "build-constraint"
        ),
        param(
            ('requires-python = ">=3.14"', 'requires-python = ">=3.14,<3.16"'),
            [],
            id = "an-upper-bound"
        )
    ]
)
def test_pins_report_each_home_that_departs_from_the_pin(
    found       : list[tuple[int, str]],
    manifest    : str,
    mise_config : str,
    rewrite     : tuple[str, str],
    scan        : Scan
):
    """
    Pins that the pins check passes a manifest repeating the Python minor
    and the uv release mise pins and pinning each build package exactly, and
    reports each key that departs, on the line declaring it.
    """
    findings = scan(
        Pins,
        {
            ".mise/config.toml" : mise_config,
            "pyproject.toml"    : manifest.replace(*rewrite)
        }
    )

    assert [(line, message) for _, line, message in findings] == found


@mark.parametrize(
    ("path", "text", "found"),
    [
        param(
            ".mise/tasks/gha/brief.py",
            """
            #!/usr/bin/env -S uv run --exact --locked --script
            # /// script
            # dependencies    = ["minijinja==2.24.0"]
            # requires-python = ">=3.14"
            # ///
            """,
            [],
            id = "clean-script"
        ),
        param(
            ".mise/tasks/gha/brief.py",
            """
            #!/usr/bin/env -S uv run --exact --locked --script
            # /// script
            # dependencies    = ["minijinja==2.23.0", "jinja2"]
            # requires-python = ">=3.13"
            # ///
            """,
            [
                (
                    4,
                    "`.mise/tasks/gha/brief.py` declares `requires-python` as "
                    "`>=3.13`, whereas `[project]` declares `>=3.14`"
                ),
                (
                    3,
                    "`.mise/tasks/gha/brief.py` declares `minijinja==2.23.0`, "
                    "whereas `uv.lock` resolves 2.24.0"
                ),
                (
                    3,
                    "`.mise/tasks/gha/brief.py` declares `jinja2`, whereas "
                    "`uv.lock` resolves no version of it"
                )
            ],
            id = "metadata"
        ),
        param(
            ".mise/tasks/gha/brief.py",
            """
            #!/usr/bin/env -S uv run --exact --locked
            # /// script
            # dependencies = ["minijinja==2.24.0"]
            # ///
            """,
            [
                (
                    1,
                    "`.mise/tasks/gha/brief.py` declares its own dependencies, "
                    "whereas its shebang takes no `--script` after "
                    "`--exact --locked`"
                )
            ],
            id = "no-script"
        ),
        param(
            ".mise/tasks/py/test",
            """
            #!/usr/bin/env -S bash -euo pipefail
            report=$(uv run --locked pytest) && \\
              uv run --exact --locked pytest
            """,
            [(2, "`uv run` in `.mise/tasks/py/test` opens on no `--exact --locked`")],
            id = "unlocked-run"
        ),
        param(
            ".mise/bin/prose",
            """
            #!/bin/sh
            exec uv run --exact --locked --project "$root" prose "$@"
            """,
            [],
            id = "clean-wrapper"
        )
    ]
)
def test_scripts_report_their_metadata_and_every_unlocked_run(
    checkout : Callable[[Mapping[str, str]], None],
    found    : list[tuple[int, str]],
    manifest : str,
    path     : str,
    scan     : Scan,
    text     : str
):
    """
    Pins that the script check reports a script's `requires-python` and
    each dependency its inline metadata declares that the manifest or the
    lockfile does not, every `uv run` opening on anything but `--exact
    --locked`, and a shebang running a script with metadata of its own
    without `--script`.
    """
    checkout(
        {
            path             : dedent(text).lstrip("\n"),
            "pyproject.toml" : manifest,
            "uv.lock"        : '[[package]]\nname = "minijinja"\nversion = "2.24.0"\n'
        }
    )
    Path(path).chmod(0o755)

    findings = scan(ScriptCheck, {}, Tasks(issues=[], tasks=[]))

    assert [(line, message) for _, line, message in findings] == found


def test_anchors_report_each_anchor_and_alias_a_manifest_carries(scan: Scan):
    """
    Pins that the anchor check reports the line of each anchor and each
    alias in an action manifest, and nothing in a workflow carrying them.
    """
    findings = scan(
        Anchors,
        {
            ".github/actions/provision/action.yml": """
                runs:
                  steps:
                    - &first { run: echo }
                    - *first
                """,

            ".github/workflows/ci.yml":
                "jobs:\n  one: &job { runs-on: x }\n  two: *job\n"
        }
    )

    assert [line for _, line, _ in findings] == [4, 5]


@mark.parametrize(
    ("files", "found"),
    [
        param({}, [], id="clean"),
        param(
            {
                "CITATION.cff": (
                    "authors: [{ family-names: Ketchum, given-names: Ash }]\n"
                    "title: SquiRtL\n"
                ),
                "LICENSE.md": "MIT License\n\nCopyright (c) 2024-2026 Ash Ketchum\n"
            },
            [],
            id = "a-year-range-and-a-field-left-out"
        ),
        param(
            {"CITATION.cff": "authors: [{ name: Ash Ketchum }]\ntitle: SquiRtL\n"},
            [],
            id = "an-entity-author"
        ),
        param(
            {"LICENSE.md": "MIT License\n\nPermission is hereby granted.\n"},
            [
                (
                    "LICENSE.md",
                    None,
                    "The copyright line of `LICENSE.md` leaves out Ash Ketchum, "
                    "whom `[project].authors` names"
                )
            ],
            id = "no-copyright-line"
        ),
        param(
            {"LICENSE.md": "Apache License\n\nCopyright (c) 2024 Gary Oak\n"},
            [
                (
                    "LICENSE.md",
                    1,
                    "`LICENSE.md` is titled 'Apache License', whereas "
                    "`[project].license` is `MIT`"
                ),
                (
                    "LICENSE.md",
                    3,
                    "The copyright line of `LICENSE.md` leaves out Ash Ketchum, "
                    "whom `[project].authors` names"
                )
            ],
            id = "license-file"
        ),
        param(
            {
                "CITATION.cff": """
                    authors:
                      - family-names : Oak
                        given-names  : Gary
                    license : Apache-2.0
                    title   : Squirtle
                    version : 0.2.0
                    """
            },
            [
                (
                    "CITATION.cff",
                    5,
                    "`CITATION.cff` names the license 'Apache-2.0', whereas "
                    "`[project]` declares 'MIT'"
                ),
                (
                    "CITATION.cff",
                    6,
                    "`CITATION.cff` names the title 'Squirtle', whereas "
                    "`[project]` declares 'squirtl'"
                ),
                (
                    "CITATION.cff",
                    7,
                    "`CITATION.cff` names the version '0.2.0', whereas "
                    "`[project]` declares '0.1.0'"
                ),
                (
                    "CITATION.cff",
                    3,
                    "`CITATION.cff` credits Gary Oak, whom `[project].authors` "
                    "leaves out"
                ),
                (
                    "CITATION.cff",
                    2,
                    "`CITATION.cff` leaves out Ash Ketchum, whom "
                    "`[project].authors` names"
                )
            ],
            id = "citation"
        )
    ]
)
def test_attribution_reports_each_credit_the_manifest_does_not_declare(
    files    : dict[str, str],
    found    : list[tuple[str, int, str]],
    manifest : str,
    scan     : Scan
):
    """
    Pins that the attribution check passes a license file titled for the
    manifest's license and crediting its author, and a citation naming the
    package's title in any case, its version, its license, and its author,
    and reports each of them that departs, on the line it sits on.
    """
    shipped = {
        "CITATION.cff"   : """
            authors:
              - family-names : Ketchum
                given-names  : Ash
            license : MIT
            title   : SquiRtL
            version : 0.1.0
            """,
        "LICENSE.md"     : "MIT License\n\nCopyright (c) 2024 Ash Ketchum\n",
        "pyproject.toml" : manifest
    }

    assert scan(Attribution, shipped | files) == found


def test_attribution_reports_a_missing_license_file_beside_the_citation(
    manifest : str,
    scan     : Scan
):
    """
    Pins that a license file `[project].license-files` names and the
    checkout lacks becomes a finding naming it, and that the check still
    holds `CITATION.cff` to the manifest beside it.
    """
    findings = scan(
        Attribution,
        {"CITATION.cff": "title: SquiRtL\nversion: 9.9.9\n", "pyproject.toml": manifest}
    )

    assert [(file, line) for file, line, _ in findings] == [
        ("LICENSE.md", None),
        ("CITATION.cff", 2),
        ("CITATION.cff", None)
    ]
    assert findings[0][2].startswith("Reading `LICENSE.md` fails")
    assert findings[1][2] == (
        "`CITATION.cff` names the version '9.9.9', whereas `[project]` declares "
        "'0.1.0'"
    )


def test_commits_report_an_action_pinned_to_two_commits(provision: str, scan: Scan):
    """
    Pins that the commit check reports each step pinning an action that
    another step pins elsewhere, naming the other commit, and leaves alone
    an action pinned to one commit wherever it appears.
    """
    findings = scan(
        Commits,
        {
            ".github/actions/provision/action.yml": provision,

            ".github/workflows/a.yml": """
                jobs:
                  one:
                    steps:
                      - uses: actions/checkout@aaa
                      - uses: jdx/mise-action@ccc
                      - uses: ./.github/actions/provision
                      - uses: docker://alpine
                      - run: echo
                """,

            ".github/workflows/b.yml": """
                jobs:
                  two:
                    steps:
                      - uses: actions/checkout@bbb
                """
        }
    )

    assert findings == [
        (
            ".github/workflows/a.yml", 5,
            "`actions/checkout` is pinned to `aaa` here and to `bbb` elsewhere"
        ),
        (
            ".github/workflows/b.yml", 5,
            "`actions/checkout` is pinned to `bbb` here and to `aaa` elsewhere"
        )
    ]


def test_docstrings_report_each_definition_carrying_none(
    checkout : Callable[[Mapping[str, str]], None],
    scan     : Scan
):
    """
    Pins that the docstring check reports a module, a class, and a nested
    function carrying no docstring, on the line each opens on, and reports
    each file failing to parse on the line the parser names while still
    reporting the files beside it.
    """
    source = dedent(
        '''
        class Box:
            """
            A box.
            """

            def open(self):
                def lid():
                    """
                    A lid.
                    """

        async def shut():
            """
            Shuts the box.
            """

            async def latch():
                pass
        '''
    ).lstrip()

    findings = scan(
        Docstrings,
        {
            "src/squirtl/repo/box.py" : source,
            "src/squirtl/repo/lid.py" : '"""\nA lid.\n"""\n'
        },
        Tree(
            files = [
                Path("src/squirtl/repo/box.py"),
                Path("src/squirtl/repo/lid.py"),
                Path("README.md")
            ]
        )
    )

    assert findings == [
        (
            "src/squirtl/repo/box.py", 1,
            "The module `src/squirtl/repo/box.py` carries no docstring"
        ),
        (
            "src/squirtl/repo/box.py", 6,
            "`open` in `src/squirtl/repo/box.py` carries no docstring"
        ),
        (
            "src/squirtl/repo/box.py", 17,
            "`latch` in `src/squirtl/repo/box.py` carries no docstring"
        )
    ]

    broken = scan(
        Docstrings,
        {
            "src/squirtl/repo/box.py" : '"""\nA box.\n"""\n\ndef (\n',
            "src/squirtl/repo/lid.py" : "x = 1\n",
            "src/squirtl/repo/pin.py" : "def (\n"
        },
        Tree(
            files = [
                Path("src/squirtl/repo/box.py"),
                Path("src/squirtl/repo/lid.py"),
                Path("src/squirtl/repo/pin.py")
            ]
        )
    )

    assert [(file, line) for file, line, _ in broken] == [
        ("src/squirtl/repo/box.py", 5),
        ("src/squirtl/repo/lid.py", 1),
        ("src/squirtl/repo/pin.py", 1)
    ]
    assert broken[0][2].startswith("Reading `src/squirtl/repo/box.py` fails with")


def test_footnotes_reports_a_bibliography_that_fails_to_read_at_its_line(scan: Scan):
    """
    Pins that the footnotes check raises `Unreadable` on
    `src/squirtl/docs/references.bib` at the line of an entry that fails
    validation, so the audit reports it as a finding rather than ending.
    """
    with raises(Unreadable) as raised:
        scan(
            Footnotes,
            {
                "src/squirtl/docs/references.bib":
                    "\n@misc{smith2020, author = {Smith, A.}, year = {2020}}"
            }
        )

    finding, = raised.value.args

    assert (str(finding.file), finding.line) == ("src/squirtl/docs/references.bib", 2)


def test_footnotes_reports_a_file_that_fails_to_decode_on_that_file(
    fp       : FakeProcess,
    scan     : Scan,
    tmp_path : Path
):
    """
    Pins that the footnotes check raises `Unreadable` on a
    Markdown file that fails to decode as UTF-8 rather than on
    `src/squirtl/docs/references.bib`.
    """
    (tmp_path / "bad.md").write_bytes(b"\xff")
    fp.register(["git", "ls-files", fp.any()], occurrences=1, stdout="bad.md\0")

    with raises(Unreadable) as raised:
        scan(
            Footnotes,
            {
                "src/squirtl/docs/references.bib": "@misc{smith2020, author = {Smith, A.}, title = {T}, "
                                                   "year = {2020}, eprint = {1}}"
            }
        )

    finding, = raised.value.args

    assert finding.file == Path("bad.md")


def test_footnotes_reports_each_fault_at_its_file_and_line(
    fp   : FakeProcess,
    scan : Scan
):
    """
    Pins that the footnotes check passes a file closing on its source's
    definition, and reports a file whose definition differs at that
    definition's line, leaving out a file git does not list.
    """
    definition = '[^smith2020]: Smith 2020. "T." arXiv:1. <https://arxiv.org/abs/1>'
    bib        = (
        "@misc{smith2020, author = {Smith, A.}, title = {T}, year = {2020}, "
        "eprint = {1}}"
    )

    fp.register(["git", "ls-files", fp.any()], occurrences=1, stdout="a.md\0b.md\0")

    found = scan(
        Footnotes,
        {
            "a.md" : f"One.[^smith2020]\n\n{definition}\n",
            "b.md" : "One.[^smith2020]\n\n[^smith2020]: By hand.\n",
            "c.md" : "One.[^jones2020]\n",
            "src/squirtl/docs/references.bib": bib
        }
    )

    assert found == [
        (
            "b.md",
            3,
            "`[^smith2020]` differs from what `src/squirtl/docs/references.bib` "
            "writes, which `mise write` writes in its place"
        )
    ]


@mark.parametrize(
    ("module", "text", "found"),
    [
        param(
            "docs/outputs.py",
            "from squirtl.cli import app\n",
            [(
                1,
                "`src/squirtl/docs/outputs.py` imports `squirtl.cli`, which sits "
                "outside the subjects beneath `docs`"
            )],
            id = "a-subject-above"
        ),
        param(
            "runs/loop.py",
            "import json\nimport squirtl.repo.checks\n",
            [(
                2,
                "`src/squirtl/runs/loop.py` imports `squirtl.repo.checks`, which "
                "sits outside the subjects beneath `runs`"
            )],
            id = "an-import-statement"
        ),
        param(
            "identity/schemas.py",
            "from squirtl.emulator.schemas import Record\n",
            [(
                1,
                "`src/squirtl/identity/schemas.py` imports `squirtl.emulator.schemas`, "
                "which sits outside the subjects beneath `identity`"
            )],
            id = "a-subject-importing-none"
        ),
        param(
            "cli/write.py",
            "from squirtl.emulator.schemas import Record\n",
            [],
            id = "a-subject-reached-through-another"
        ),
        param(
            "releases/schemas.py",
            "from squirtl.docs.results import Results\n",
            [],
            id = "a-subject-imported-directly"
        ),
        param(
            "docs/outputs.py",
            "from squirtl.releases.schemas import ReleaseManifest\n",
            [(
                1,
                "`src/squirtl/docs/outputs.py` imports `squirtl.releases.schemas`, "
                "which sits outside the subjects beneath `docs`"
            )],
            id = "a-subject-importing-one-that-imports-it"
        ),
        param(
            "cli/write.py",
            "from squirtl.cli import app\nfrom . import logs\n",
            [],
            id = "its-own-subject-and-a-relative-import"
        ),
        param(
            "docs/outputs.py",
            "from squirtl.cli import (\n",
            [
                (
                    1,
                    "Reading `src/squirtl/docs/outputs.py` fails with \"'(' was never "
                    'closed (outputs.py, line 1)"'
                )
            ],
            id = "a-module-failing-to-parse"
        )
    ]
)
def test_imports_hold_each_subject_to_the_subjects_beneath_it(
    found    : list[tuple[int, str]],
    manifest : str,
    module   : str,
    scan     : Scan,
    text     : str
):
    """
    Pins that the import check reports an import from a subject the
    importing module's subject does not reach, whether written with `from`
    or `import`, at its line, and passes one from a subject reached directly
    or through another, from its own subject, and a relative one, reading no
    file of the package other than its Python.
    """
    path     = f"src/squirtl/{module}"
    findings = scan(
        Imports,
        {"pyproject.toml": manifest, path: text},
        Tree(files=[Path(path), Path("src/squirtl/identity/identity.toml")])
    )

    assert [(line, message) for _, line, message in findings] == found


def test_inputs_report_an_input_the_manifest_does_not_declare(
    provision : str,
    scan      : Scan
):
    """
    Pins that the input check reports each input a step passes an action
    of this repository that the action's manifest leaves out, on the line
    passing it, whichever prefix names the action.
    """
    findings = scan(
        Inputs,
        {
            ".github/actions/provision/action.yml" : provision,
            ".github/workflows/ci.yml"             : """
                jobs:
                  one:
                    steps:
                      - uses: $/.github/actions/provision
                        with:
                          tools  : python uv
                          caches : uv
                      - uses: ./.github/actions/provision
                        with: { tool: zizmor }
                """
        }
    )

    assert findings == [
        (
            ".github/workflows/ci.yml", 8,
            "`caches` is no input `.github/actions/provision/action.yml` declares"
        ),
        (
            ".github/workflows/ci.yml", 10,
            "`tool` is no input `.github/actions/provision/action.yml` declares"
        )
    ]


def test_installs_hold_each_toml_task_to_the_lockfile(scan: Scan):
    """
    Pins that the installs check reads each script a task declared in TOML
    runs, passing a frozen install and reporting an unlocked `bun i` and a
    `bunx`, each on the first line after the task's name holding it, so the
    `bun i` lands on its own line rather than on the `bun install` above it.
    """
    task = Task(
        depends = [],
        name    = "site:x",
        run     = ["bun install --frozen-lockfile", "bun i", "bunx knip"],
        source  = Path(".mise/config.toml").absolute()
    )

    findings = scan(
        Installs,
        {
            ".mise/config.toml": (
                '[tasks."site:x"]\nrun = [\n'
                '  "bun install --frozen-lockfile",\n  "bun i",\n  "bunx knip"\n]\n'
            )
        },
        Tasks(issues=[], tasks=[task])
    )

    assert findings == [
        (
            ".mise/config.toml",
            4,
            "`bun i` in the task `site:x` carries neither `--frozen-lockfile` nor "
            "`--lockfile-only`"
        ),
        (
            ".mise/config.toml",
            5,
            "`bunx` in the task `site:x` can run a copy of a tool from outside "
            "`node_modules`"
        )
    ]


def test_labels_report_a_label_in_no_category_and_a_malformed_row(scan: Scan):
    """
    Pins that the label check reports a label no category files, and
    that a row whose color is no six lowercase hexadecimal digits raises
    `Unreadable` naming the row's field.
    """
    release = "changelog:\n  categories:\n    - { title: Other, labels: ['*'] }\n"
    row     = '[[labels]]\ncolor = "{}"\ndescription = "The agent"\nname = "🧢 agent"\n'
    findings = scan(
        LabelCheck,
        {".github/labels.toml": row.format("3aa6f0"), ".github/release.yml": release}
    )

    assert findings == [(
        ".github/labels.toml", 4, "`🧢 agent` sits in no release-notes category"
    )]

    with raises(Unreadable, match="at `labels.0.color`"):
        scan(LabelCheck, {".github/labels.toml": row.format("3AA6F0")})


@mark.parametrize(
    ("rewrite", "found"),
    [
        param(("", ""), [], id="every-mark-in-place"),
        param(
            ("### 🎒 Key Changes", "### 🧵 Key Changes"),
            [(
                ".github/PULL_REQUEST_TEMPLATE.md",
                5,
                "The heading '🧵 Key Changes' reads other than '🎒 Key Changes', "
                "the mark the identity places on 'Key Changes' before its name"
            )],
            id = "a-section-on-another-mark"
        ),
        param(
            ("### 🎒 Key Changes", "### Key Changes"),
            [(
                ".github/PULL_REQUEST_TEMPLATE.md",
                5,
                "The heading 'Key Changes' reads other than '🎒 Key Changes', "
                "the mark the identity places on 'Key Changes' before its name"
            )],
            id = "a-section-on-no-mark"
        ),
        param(
            ("### 🎒 Key Changes", "### 🎒 The Key Changes"),
            [(
                ".github/PULL_REQUEST_TEMPLATE.md",
                5,
                "The heading '🎒 The Key Changes' reads other than '🎒 Key Changes', "
                "the mark the identity places on 'Key Changes' before its name"
            )],
            id = "a-section-on-its-mark-beside-other-words"
        ),
        param(
            ("### 🧵 Related Issues", "### 🧵 Linked Issues"),
            [(
                ".github/PULL_REQUEST_TEMPLATE.md",
                9,
                "The heading '🧵 Linked Issues' names no section the identity "
                "places a mark on"
            )],
            id = "a-section-the-identity-places-no-mark-on"
        ),
        param(
            ("name: 🕹️ CI", "name: 🎒 CI"),
            [(
                ".github/workflows/ci.yml",
                2,
                "`.github/workflows/ci.yml` is named '🎒 CI', which opens on other "
                "than `🕹️`, the mark of every workflow"
            )],
            id = "a-workflow-on-another-mark"
        ),
        param(
            ("name: 🕹️ CI\n", ""),
            [(
                ".github/workflows/ci.yml",
                1,
                "`.github/workflows/ci.yml` is named '', which opens on other than "
                "`🕹️`, the mark of every workflow"
            )],
            id = "a-workflow-with-no-name"
        ),
        param(
            ("name: 🎒 Brief", "name: 🕹️ Brief"),
            [(
                ".github/workflows/ci.yml",
                5,
                "The gate `brief` is named '🕹️ Brief', which opens on other than "
                "`🎒`, the mark of every gate"
            )],
            id = "a-gate-on-another-mark"
        ),
        param(("    name: 🎒 Brief\n", ""), [], id="a-gate-with-no-name"),
        param(
            ('name        = "🧢 agent"', 'name        = "🎒 agent"'),
            [(
                ".github/labels.toml", 4,
                "The label `🎒 agent` takes a project mark as its glyph"
            )],
            id = "a-label-on-a-mark"
        ),
        param(
            ('name        = "🧢 agent"', 'name        = "\U0001f579 agent"'),
            [(
                ".github/labels.toml", 4,
                "The label `\U0001f579 agent` takes a project mark as its glyph"
            )],
            id = "a-label-on-a-mark-without-its-variation-selector"
        )
    ]
)
def test_marks_hold_the_template_workflows_and_labels_to_the_identity(
    found   : list[tuple[str, int, str]],
    rewrite : tuple[str, str],
    scan    : Scan
):
    """
    Pins that the mark check passes a template whose headings each open on
    the mark the identity places on their section, workflows named on the
    workflows' mark, and labels on no project mark, and reports a heading on
    another mark, on none, or on its mark beside other words, a heading on a
    section the identity places no mark on, a workflow named on another mark
    or not named, a gate named on another mark, and a label on a project
    mark with or without its variation selector, leaving out a heading
    inside an HTML comment, a gate setting no name, which `Gates` reports,
    and a job other than the gate named on no mark.
    """
    shipped = {
        ".github/PULL_REQUEST_TEMPLATE.md": """
            ### 🕹️ Quick Summary

            ---

            ### 🎒 Key Changes

            ---

            ### 🧵 Related Issues

            <!-- ### 🪧 Implementation Notes -->
            """,

        ".github/labels.toml": """
            [[labels]]
            color       = "3aa6f0"
            description = "The agent"
            name        = "🧢 agent"
            """,

        ".github/workflows/ci.yml": """
            on: push
            name: 🕹️ CI
            jobs:
              brief:
                name: 🎒 Brief
                steps:
                  - run: mise run gha:brief
              check:
                name: Check
                steps:
                  - run: mise run py:test
            """
    }
    shipped = {
        path: dedent(text).lstrip("\n").replace(*rewrite)
        for path, text in shipped.items()
    }

    assert scan(Marks, shipped) == found


def test_marks_report_an_identity_that_fails_validation(
    monkeypatch : MonkeyPatch,
    scan        : Scan
):
    """
    Pins that the mark check raises `Unreadable` on the identity's
    declaration where the identity fails to validate, so the audit reports
    it as a finding rather than ending.
    """
    monkeypatch.setattr(
        "squirtl.identity.schemas.Identity.read",
        classmethod(lambda cls: cls.model_validate({}))
    )

    with raises(
        Unreadable,
        match = "`src/squirtl/identity/identity.toml` fails validation"
    ):
        scan(Marks, {})


def test_rendered_reports_a_run_the_results_refuse_on_its_record(
    monkeypatch : MonkeyPatch,
    scan        : Scan
):
    """
    Pins that the rendered check raises `Unreadable` on the `run.json` of
    each run under `docs/runs/` the Results section refuses, one finding to
    a run.
    """
    def refuse(directory: Path):
        """
        Refuses every run, naming its directory.
        """
        raise ValueError(f"{directory} holds no evaluation")

    monkeypatch.setattr(Trained, "read", refuse)

    with raises(Unreadable) as raised:
        scan(Rendered, {"docs/runs/a/run.json": "", "docs/runs/b/run.json": ""})

    assert [finding.file for finding in raised.value.args] == [
        Path("docs/runs/a/run.json"),
        Path("docs/runs/b/run.json")
    ]


@mark.parametrize(
    ("path", "text", "line", "message"),
    [
        param(
            "docs/pages/page.md",
            "x\n<!-- settings:reward -->\n",
            2,
            "holds an unpaired marker",
            id = "an-unpaired-marker"
        ),
        param(
            "docs/pages/commands/stop.md",
            "x\n<!-- settings -->\n<!-- /settings -->\n<!-- help -->\n<!-- /help -->\n",
            2,
            "holds markers naming settings, help",
            id = "a-command-page-out-of-order"
        )
    ]
)
def test_rendered_reports_a_page_failing_to_read_on_the_page(
    line    : int,
    message : str,
    path    : str,
    scan    : Scan,
    text    : str
):
    """
    Pins that the rendered check raises `Unreadable` on a page whose
    markers fail to read, at the line naming the fault, rather than on the
    identity's declaration.
    """
    with raises(Unreadable) as raised:
        scan(Rendered, {path: text})

    finding, = raised.value.args

    assert (finding.file, finding.line) == (Path(path), line)
    assert f"`{path}` {message}" in finding.message


@mark.parametrize(
    ("text", "message"),
    [
        param("{", "fails validation at its root with 'Invalid JSON", id="no-json"),
        param("{}", "fails validation at `digest` with 'Field required'", id="no-run")
    ]
)
def test_rendered_reports_a_run_failing_to_read_on_its_record(
    message : str,
    scan    : Scan,
    text    : str
):
    """
    Pins that the rendered check raises `Unreadable` on the `run.json` of
    a run under `docs/runs/` whose record fails to validate, rather than on
    the identity's declaration.
    """
    with raises(Unreadable) as raised:
        scan(Rendered, {"docs/runs/x/run.json": text})

    assert {finding.file for finding in raised.value.args} == {
        Path("docs/runs/x/run.json")
    }
    assert f"`docs/runs/x/run.json` {message}" in str(raised.value)


def test_rendered_reports_an_identity_that_fails_validation(
    monkeypatch : MonkeyPatch,
    scan        : Scan
):
    """
    Pins that the rendered check raises `Unreadable` on the identity's
    declaration where the identity the inventory writes out fails to
    validate, so the audit reports it as a finding rather than ending.
    """
    monkeypatch.setattr(
        "squirtl.identity.schemas.Identity.read",
        classmethod(lambda cls: cls.model_validate({}))
    )

    with raises(
        Unreadable,
        match = "`src/squirtl/identity/identity.toml` fails validation"
    ):
        scan(Rendered, {})


def test_rendered_reports_any_other_inventory_failure_on_the_root(
    monkeypatch : MonkeyPatch,
    scan        : Scan
):
    """
    Pins that the rendered check raises `Unreadable` on the root of the
    checkout where a part of the inventory other than the identity, a run,
    or a page's markers fails to read.
    """
    def fail(*_: object):
        """
        Fails as a read of the inventory naming no file.
        """
        raise ValueError("the runs end at more than one goal")

    monkeypatch.setattr(Inventory, "read", fail)

    with raises(Unreadable) as raised:
        scan(Rendered, {})

    finding, = raised.value.args

    assert finding.file == Path(".")


@mark.parametrize(
    ("on", "found"),
    [
        param(
            "on:\n  push:\n    paths: [.github/**, .mise/**]",
            [],
            id = "every-file"
        ),
        param("on:\n  push:\n    branches: [main]", [], id="no-filter"),
        param(
            "on:\n  push:\n    paths: [.github/workflows/warm.yml, .mise/*.toml]",
            [(4, ".github/actions/provision/action.yml"), (4, ".mise/conf.d/ci.toml")],
            id = "two-left-out"
        ),
        param(
            "on: workflow_dispatch",
            [
                (2, ".github/actions/provision/action.yml"),
                (2, ".github/workflows/warm.yml"),
                (2, ".mise/conf.d/ci.toml"),
                (2, ".mise/config.toml")
            ],
            id = "no-push"
        ),
        param(
            "on:\n  push:\n    paths-ignore: [.mise/**]",
            [(4, ".mise/conf.d/ci.toml"), (4, ".mise/config.toml")],
            id = "ignored"
        )
    ]
)
def test_warming_reports_each_file_a_key_is_built_from_that_no_push_reaches(
    found     : list[tuple[int, str]],
    on        : str,
    provision : str,
    scan      : Scan
):
    """
    Pins that the warming check reports each file a cache key is built from
    that a push to the saving workflow's branches can touch without running
    it, meaning the workflow, the manifest of the action its saving job
    runs, and each file the globs `jdx/mise-action` hashes match from the
    root of the checkout, on the line of the push filter or of `on`, and
    nothing where a push runs the workflow whatever it touches, whereas
    `.mise/mise.lock` and a mise config below the root match no glob.
    """
    findings = scan(
        Warming,
        {
            ".github/actions/provision/action.yml" : provision,
            ".github/workflows/warm.yml"           : (
                f"\n{on}\n\njobs:\n  kit:\n    cache-mode: write\n    steps:\n"
                "      - uses: ./.github/actions/provision\n"
                "        with: { tools: python uv }\n"
            ),
            ".mise/conf.d/ci.toml"   : "",
            ".mise/config.toml"      : "",
            ".mise/mise.lock"        : "",
            "docs/.mise/config.toml" : ""
        },
        Tree(
            files = [
                Path(".mise/conf.d/ci.toml"),
                Path(".mise/config.toml"),
                Path(".mise/mise.lock"),
                Path("README.md"),
                Path("docs/.mise/config.toml")
            ]
        )
    )

    assert findings == [
        (
            ".github/workflows/warm.yml", line,
            f"`.github/workflows/warm.yml` saves a cache keyed on `{file}`, which "
            "its push filter leaves out"
        )
        for line, file in found
    ]


@mark.parametrize(
    ("rewrite", "found"),
    [
        param(("", ""), [], id="clean"),
        param(
            ("      - run : mise run gha:brief\n", ""),
            [
                (
                    ".github/workflows/ci.yml",
                    10,
                    (
                        "`.github/workflows/ci.yml` ends on no gate, since no job runs "
                        "`gha:brief`"
                    )
                ),
                (
                    ".github/rulesets/main.json",
                    13,
                    (
                        "`main` requires the check '🎒 Brief', which no gate of a "
                        "pull-request workflow reports"
                    )
                )
            ],
            id = "no-gate"
        ),
        param(
            (
                "    name    : 🎒 Brief\n    if      : always()\n    needs   : check\n",
                ""
            ),
            [
                (
                    ".github/workflows/ci.yml", 32,
                    "The gate `brief` lacks `if: always()`, so a failed job skips it"
                ),
                (
                    ".github/workflows/ci.yml", 32,
                    "The gate `brief` sets no name, so its check reports as `brief`"
                ),
                (".github/workflows/ci.yml", 32, "The gate `brief` waits on no check"),
                (
                    ".github/rulesets/main.json",
                    13,
                    (
                        "`main` requires the check '🎒 Brief', which no gate of a "
                        "pull-request workflow reports"
                    )
                )
            ],
            id = "bare-gate"
        ),
        param(
            (
                'run  : mise run "$TASK"',
                'run  : echo done >> "$GITHUB_STEP_SUMMARY" && mise run gha:brief'
            ),
            [
                (
                    ".github/workflows/ci.yml", 11,
                    "The gate `check` lacks `if: always()`, so a failed job skips it"
                ),
                (
                    ".github/workflows/ci.yml", 11,
                    "The gate `check` is one of 2 jobs running `gha:brief`"
                ),
                (".github/workflows/ci.yml", 11, "The gate `check` waits on no brief"),
                (
                    ".github/workflows/ci.yml", 32,
                    "The gate `brief` is one of 2 jobs running `gha:brief`"
                )
            ],
            id = "two-gates"
        ),
        param(
            ("if      : always()", "if      : ${{ always() }}"),
            [],
            id = "an-expression-gate"
        ),
        param(
            (
                "if      : always()",
                "if      : always() && !github.event.pull_request.draft"
            ),
            [],
            id = "a-gate-skipping-a-draft"
        ),
        param(
            ("if      : always()", "if      : always() && success()"),
            [
                (
                    ".github/workflows/ci.yml", 32,
                    "The gate `brief` lacks `if: always()`, so a failed job skips it"
                )
            ],
            id = "a-gate-under-another-term"
        ),
        param(
            (
                "if      : always()",
                "if      : always() || !github.event.pull_request.draft"
            ),
            [
                (
                    ".github/workflows/ci.yml", 32,
                    "The gate `brief` lacks `if: always()`, so a failed job skips it"
                )
            ],
            id = "a-gate-under-either-term"
        )
    ]
)
def test_gates_hold_every_workflow_to_one_gate_its_ruleset_requires(
    found     : list[tuple[str, int, str]],
    provision : str,
    rewrite   : tuple[str, str],
    scan      : Scan,
    workflow  : str
):
    """
    Pins that the gate check passes a workflow ending on one named gate
    that runs `gha:brief` under `if: always()`, alone or joined by `&&` to
    the draft guard, after every other job, beside a ruleset requiring that
    gate's name, and reports each departure on the job it concerns, or on
    the ruleset for a check no gate reports.
    """
    ruleset = {
        "enforcement"   : "active",
        "name"          : "main",
        "target"        : "branch",
        "bypass_actors" : [],
        "conditions"    : {},
        "rules"         : [
            {
                "type"       : "required_status_checks",
                "parameters" : {"required_status_checks": [{"context": "🎒 Brief"}]}
            },
            {"type": "deletion"}
        ]
    }

    findings = scan(
        Gates,
        {
            ".github/actions/provision/action.yml" : provision,
            ".github/rulesets/main.json"           : dumps(
                ruleset,
                ensure_ascii = False,
                indent       = 4
            ),
            ".github/workflows/ci.yml"             : dedent(workflow).replace(*rewrite)
        }
    )

    assert findings == found


@mark.parametrize(
    ("event", "check", "brief", "found"),
    [
        param(
            "pull_request",
            "${{ !github.event.pull_request.draft }}",
            "always() && !github.event.pull_request.draft",
            [],
            id = "every-job-skips-a-draft"
        ),
        param(
            "pull_request",
            None,
            "always()",
            [(11, "check"), (33, "brief")],
            id = "no-job-skips-a-draft"
        ),
        param(
            "pull_request",
            "${{ !github.event.pull_request.draft || github.actor == 'a' }}",
            "always() && !github.event.pull_request.draft",
            [(12, "check")],
            id = "a-guard-beside-either-term"
        ),
        param(
            "pull_request",
            "${{ !github.event.pull_request.draft && github.actor != 'a' }}",
            "always() && !github.event.pull_request.draft",
            [],
            id = "a-guard-beside-another-term"
        ),
        param(
            "pull_request",
            "${{ github.event.pull_request.draft == false }}",
            "always() && !github.event.pull_request.draft",
            [(12, "check")],
            id = "the-equality-form-of-the-guard"
        ),
        param(
            "pull_request",
            "${{ !github.event.pull_request.draft && github.actor || always() }}",
            "always() && !github.event.pull_request.draft",
            [(12, "check")],
            id = "a-guarded-term-beside-either-term"
        ),
        param(
            "pull_request",
            "${{ !(github.actor && !github.event.pull_request.draft && github.ref) }}",
            "always() && !github.event.pull_request.draft",
            [(12, "check")],
            id = "a-guard-inside-a-negated-group"
        ),
        param("push", None, "always()", [], id="a-workflow-no-pull-request-runs")
    ]
)
def test_drafts_report_each_job_of_a_pull_request_workflow_a_draft_runs(
    brief    : str,
    check    : str | None,
    event    : str,
    found    : list[tuple[int, str]],
    scan     : Scan,
    workflow : str
):
    """
    Pins that the draft check passes a pull-request workflow whose every
    job takes the draft guard as a term its `&&` joins, and reports a job
    setting no `if` on the job and, on its `if`, one whose guard sits beside
    `||` or inside a negated group or is written as `draft == false`, while
    reading no workflow a pull request does not run.
    """
    runner = "    runs-on : ubuntu-26.04\n\n    strategy"
    text   = (
        dedent(workflow).replace("  pull_request:", f"  {event}:")
                        .replace(
                            runner,
                            f"    if      : {check}\n{runner}" if check else runner
                        )
                        .replace("if      : always()", f"if      : {brief}")
    )

    findings = scan(Drafts, {".github/workflows/ci.yml": text})

    assert [(line, message) for _, line, message in findings] == [
        (
            line,
            f"The job `{key}` runs on a draft pull request, since its `if` lacks "
            f"`{WorkflowJob.draft}`"
        )
        for line, key in found
    ]


@mark.parametrize(
    ("concurrency", "event", "found"),
    [
        param(
            "cancel-in-progress : ${{ github.event_name == 'pull_request' }}",
            "pull_request",
            True,
            id = "a-draft-run-cancels"
        ),
        param(
            "cancel-in-progress : true",
            "pull_request",
            True,
            id = "every-run-cancels"
        ),
        param(
            "cancel-in-progress : ${{ !github.event.pull_request.draft }}",
            "pull_request",
            False,
            id = "a-draft-run-cancels-none"
        ),
        param(
            "cancel-in-progress : ${{ github.event_name == 'pull_request' && "
            "!github.event.pull_request.draft }}",
            "pull_request",
            False,
            id = "a-draft-guard-beside-another-term"
        ),
        param(
            "cancel-in-progress : ${{ !github.event.pull_request.draft || "
            "github.actor == 'a' }}",
            "pull_request",
            True,
            id = "a-draft-guard-beside-either-term"
        ),
        param(
            "cancel-in-progress : ${{ (!github.event.pull_request.draft) }}",
            "pull_request",
            True,
            id = "a-draft-guard-inside-a-group"
        ),
        param("cancel-in-progress : false", "pull_request", False, id="no-run-cancels"),
        param("queue : max", "pull_request", False, id="no-cancel-setting"),
        param("cancel-in-progress : true", "push", False, id="no-pull-request-runs")
    ]
)
def test_drafts_report_a_pull_request_workflow_whose_draft_run_cancels_another(
    concurrency : str,
    event       : str,
    found       : bool,
    scan        : Scan,
    workflow    : str
):
    """
    Pins that the draft check reports a pull-request workflow whose
    `cancel-in-progress` is `true` or an expression lacking the draft guard
    as a term its `&&` joins, and reports none that sets it `false` or sets
    no such key, nor any workflow a pull request does not run.
    """
    text = (
        dedent(workflow).replace("  pull_request:", f"  {event}:")
                        .replace(
                            "jobs:",
                            f"concurrency:\n  group : ${{{{ github.workflow }}}}\n"
                            f"  {concurrency}\n\njobs:",
                            1
                        )
    )

    assert [
        (line, message)
        for _, line, message in scan(Drafts, {".github/workflows/ci.yml": text})
        if "cancel-in-progress" in message
    ] == (
        [
            (
                11,
                "A draft pull request's run cancels the run in progress, since "
                f"`cancel-in-progress` lacks `{WorkflowJob.draft}`"
            )
        ]
        if found else []
    )


@mark.parametrize(
    ("second", "found"),
    [
        param("ubuntu-26.04", [], id="one-image"),
        param(
            "ubuntu-latest",
            [
                "`one` runs on `ubuntu-26.04`, whereas other jobs run on "
                "`ubuntu-latest`",
                "`two` runs on `ubuntu-latest`, whereas other jobs run on "
                "`ubuntu-26.04`"
            ],
            id = "two-images"
        )
    ]
)
def test_runners_report_every_job_where_two_images_run(
    found  : list[str],
    scan   : Scan,
    second : str
):
    """
    Pins that the runner check reports each job's `runs-on` once the
    workflows name two images, and nothing where every job names one,
    leaving aside a job that calls a reusable workflow and names no image.
    """
    findings = scan(
        Runners,
        {
            ".github/workflows/ci.yml": f"""
                jobs:
                  one: {{ runs-on: ubuntu-26.04 }}
                  two: {{ runs-on: {second} }}
                  three: {{ uses: ./.github/workflows/other.yml }}
                """
        }
    )

    assert [message for *_, message in findings] == found


@mark.parametrize(
    ("depends", "found"),
    [
        param(["gha:lint", "py:lint"], [], id="clean"),
        param(
            ["gha:lint"],
            [(
                ".github/workflows/ci.yml", 11,
                "A pull-request row runs `py:lint`, which `repo:ci` does not depend on"
            )],
            id = "row-outside-the-sweep"
        ),
        param(
            ["gha:lint", "py:lint", "py:coverage"],
            [(
                ".mise/tasks/repo/ci", 2,
                "`repo:ci` depends on `py:coverage`, which no pull-request row runs"
            )],
            id = "sweep-outside-the-rows"
        )
    ]
)
def test_rows_hold_the_pull_request_rows_to_the_sweep(
    depends  : list[str],
    found    : list[tuple[str, int, str]],
    scan     : Scan,
    workflow : str
):
    """
    Pins that the row check reads each task a matrix row runs through the
    variable its step sets, leaves the gate's task out, and reports each
    task the rows and `repo:ci` do not share, on the row or on the line of
    `repo:ci` declaring its dependencies.
    """
    sweep = Task(
        depends = depends,
        name    = "repo:ci",
        source  = Path(".mise/tasks/repo/ci").absolute()
    )

    findings = scan(
        Rows,
        {
            ".github/workflows/ci.yml" : workflow,
            ".mise/tasks/repo/ci"      :
                '#!/usr/bin/env -S bash -euo pipefail\n#MISE depends = ["gha:lint"]\n'
        },
        Tasks(issues=[], tasks=[sweep])
    )

    assert findings == found


def test_rendered_reports_each_file_drifted_from_its_declaration(scan: Scan):
    """
    Pins that the rendered check passes a checkout holding every file the
    inventory lists as written, and reports a file edited by hand and a file
    missing, each on its own path.
    """
    outputs = {str(output.path): output.text for output in Inventory.read(app).outputs}
    edited, *kept, missing = outputs

    drifted = scan(
        Rendered,
        {**{path: outputs[path] for path in kept}, edited: "by hand\n"}
    )

    assert scan(Rendered, outputs) == []
    assert drifted == [
        (
            path, None,
            f"`{path}` has drifted from the declaration it is written from, which "
            "`mise write` writes it from again"
        )
        for path in (edited, missing)
    ]


def test_rows_leave_out_the_rows_of_a_workflow_no_pull_request_runs(
    scan     : Scan,
    workflow : str
):
    """
    Pins that the row check reads only the workflows a pull request runs,
    so a task a push-only workflow runs that `repo:ci` does not depend on is
    no finding.
    """
    pushed = dedent(workflow).replace("pull_request", "push")
    sweep  = Task(
        depends = ["gha:lint", "py:lint"],
        name    = "repo:ci",
        source  = Path(".mise/tasks/repo/ci").absolute()
    )

    findings = scan(
        Rows,
        {
            ".github/workflows/ci.yml"   : workflow,
            ".github/workflows/warm.yml" : pushed.replace("py:lint", "gha:prune"),
            ".mise/tasks/repo/ci"        : (
                "#!/usr/bin/env -S bash -euo pipefail\n"
                '#MISE depends = ["gha:lint", "py:lint"]\n'
            )
        },
        Tasks(issues=[], tasks=[sweep])
    )

    assert findings == []


@mark.parametrize(
    ("files", "found"),
    [
        param({}, [], id="clean"),
        param(
            {
                ".github/labels.toml": (
                    'color       = "b8d93a"', 'color       = "3aa6f0"'
                )
            },
            [(".github/labels.toml", 3, "2 labels share the color `3aa6f0`")],
            id = "shared-color"
        ),
        param(
            {
                ".github/labels.toml": (
                    'name        = "🐛 bug"', 'name        = "🧢 agent"'
                )
            },
            [
                (".github/labels.toml", 5, "2 labels share the name `🧢 agent`"),
                (
                    ".github/release.yml",
                    4,
                    (
                        "The release-notes category '🐛 Fixes' names `🐛 bug`, which "
                        "`.github/labels.toml` does not declare"
                    )
                ),
                (
                    ".github/ISSUE_TEMPLATE/bug.md",
                    2,
                    (
                        "`.github/ISSUE_TEMPLATE/bug.md` sets `🐛 bug`, which "
                        "`.github/labels.toml` does not declare"
                    )
                )
            ],
            id = "shared-name"
        ),
        param(
            {".github/release.yml": ("labels: [🧢 agent]", "labels: [🐛 bug]")},
            [
                (
                    ".github/labels.toml", 10,
                    "`🐛 bug` sits in 2 release-notes categories rather than one"
                ),
                (
                    ".github/labels.toml", 5,
                    "`🧢 agent` sits in no release-notes category"
                )
            ],
            id = "category-counts"
        )
    ]
)
def test_labels_hold_the_registry_to_the_files_naming_its_labels(
    files : dict[str, tuple[str, str]],
    found : list[tuple[str, int, str]],
    scan  : Scan
):
    """
    Pins that the label check passes a registry whose labels each take a
    name and a color of their own and sit in one release-notes category,
    the `*` category aside, and reports a shared name or color, a label a
    category or a template names that the registry lacks, and a label in no
    category or in two.
    """
    shipped = {
        ".github/ISSUE_TEMPLATE/bug.md":
            "---\nlabels: 🐛 bug\nname: Bug\n---\n\nText.\n",

        ".github/labels.toml": """
            [[labels]]
            color       = "3aa6f0"
            description = "The agent"
            name        = "🧢 agent"

            [[labels]]
            color       = "b8d93a"
            description = "A defect"
            name        = "🐛 bug"
            """,

        ".github/release.yml": """
            changelog:
              categories:
                - { title: 🐛 Fixes, labels: [🐛 bug] }
                - { title: 🧢 Learning, labels: [🧢 agent] }
                - { title: Other, labels: ["*"] }
            """
    }

    for path, rewrite in files.items():
        shipped[path] = shipped[path].replace(*rewrite)

    assert scan(LabelCheck, shipped) == found


def test_rows_report_a_checkout_with_no_sweep(scan: Scan, workflow: str):
    """
    Pins that the row check reports a checkout whose tasks hold no
    `repo:ci`, on `.mise/config.toml`.
    """
    findings = scan(
        Rows,
        {".github/workflows/ci.yml": workflow},
        Tasks(issues=[], tasks=[])
    )

    assert findings == [(".mise/config.toml", None, "mise lists no `repo:ci` task")]


@mark.parametrize(
    ("files", "found"),
    [
        param(
            [
                "src/squirtl/cli/__init__.py", "src/squirtl/repo/checks.py",
                "src/squirtl/repo/notes.md", "tests/py/repo/checks.py"
            ],
            [],
            id = "clean"
        ),
        param(
            ["src/squirtl/main.py"],
            [
                "`src/squirtl/main.py` sits at the root of `src/squirtl`, outside "
                "every subpackage"
            ],
            id = "root-module"
        ),
        param(
            ["src/squirtl/repo/__init__.py"],
            [
                "`src/squirtl/repo/__init__.py` makes a package no entry point "
                "names, whereas every other subpackage is a namespace package"
            ],
            id = "init"
        ),
        param(
            [
                "src/squirtl/Repo/Checks.py", "src/squirtl/repo/check_.py",
                "src/squirtl/repo/utils.py"
            ],
            [
                "`Repo` in `src/squirtl/Repo/Checks.py` is not `snake_case`",
                "`Checks` in `src/squirtl/Repo/Checks.py` is not `snake_case`",
                "`check_` in `src/squirtl/repo/check_.py` is not `snake_case`",
                "`utils` in `src/squirtl/repo/utils.py` names no role a reader can find"
            ],
            id = "names"
        ),
        param(
            [
                "tests/py/cli/app.py", "tests/py/common/console.py",
                "tests/py/conftest.py", "tests/py/isolation.py",
                "tests/py/repo/fixtures/x.py", "tests/py/repo/pins.py",
                "tests/py/repo/notes.txt", "tests/py/tasks/repo.py"
            ],
            ["`tests/py/repo/pins.py` mirrors no module of the package"],
            id = "tests"
        )
    ]
)
def test_layout_reports_each_file_that_leaves_the_package_layout(
    files    : list[str],
    found    : list[str],
    manifest : str,
    scan     : Scan
):
    """
    Pins that the layout check reports a module at the root of the package,
    an `__init__.py` beside the one the command line's entry point names, a
    module or subpackage named outside `snake_case` or named `utils`, and a
    test module pytest collects that mirrors no module, leaving out the task
    tests, the command line's tests, the isolation tests, a `conftest.py`,
    and anything under a directory `norecursedirs` names.
    """
    findings = scan(
        Layout,
        {"pyproject.toml": manifest},
        Tree(files=list(map(Path, files)))
    )

    assert [message for *_, message in findings] == found


def test_scripts_hold_a_pin_to_every_version_the_lockfile_resolves(
    checkout : Callable[[Mapping[str, str]], None],
    manifest : str,
    scan     : Scan
):
    """
    Pins that the script check matches a declared package to the lockfile's
    entries as PEP 503 normalizes their names, and reports a pin admitting
    only one of the versions a marker splits the package into.
    """
    checkout(
        {
            ".mise/tasks/gha/brief.py": (
                "#!/usr/bin/env -S uv run --exact --locked --script\n"
                "# /// script\n"
                '# dependencies = ["minijinja==2.24.0"]\n'
                "# ///\n"
            ),

            "pyproject.toml": manifest,

            "uv.lock": (
                '[[package]]\nname = "MiniJinja"\nversion = "2.23.0"\n\n'
                '[[package]]\nname = "minijinja"\nversion = "2.24.0"\n'
            )
        }
    )
    Path(".mise/tasks/gha/brief.py").chmod(0o755)

    findings = scan(ScriptCheck, {}, Tasks(issues=[], tasks=[]))

    assert [(line, message) for _, line, message in findings] == [
        (
            3,
            "`.mise/tasks/gha/brief.py` declares `minijinja==2.24.0`, whereas "
            "`uv.lock` resolves 2.23.0, 2.24.0"
        )
    ]


def test_scripts_hold_each_uv_run_a_toml_task_starts(
    checkout : Callable[[Mapping[str, str]], None],
    manifest : str,
    scan     : Scan
):
    """
    Pins that the script check reports each `uv run` a task declared in TOML
    starts that opens on anything but `--exact --locked`, on the first line
    holding one after the task's name, and reads nothing from a step naming
    another task.
    """
    checkout(
        {
            ".mise/config.toml": (
                '[tasks."py:w"]\nrun = "uv run --exact --locked w"\n\n'
                '[tasks."py:x"]\n'
                'run = ["uv run --exact --locked a", "uv run --exact b", '
                '{ task = "py:y" }]\n'
            ),
            "pyproject.toml" : manifest,
            "uv.lock"        : '[[package]]\nname = "minijinja"\nversion = "2.24.0"\n'
        }
    )
    task = Task(
        depends = [],
        name    = "py:x",
        run     = ["uv run --exact --locked a", "uv run --exact b", {"task": "py:y"}],
        source  = Path(".mise/config.toml").absolute()
    )

    assert scan(ScriptCheck, {}, Tasks(issues=[], tasks=[task])) == [
        (
            ".mise/config.toml", 5,
            "`uv run` in the task `py:x` opens on no `--exact --locked`"
        )
    ]


@mark.parametrize(
    ("findings", "printed", "status"),
    [
        param((), "Every check passed\n", 0, id="none"),
        param(
            (Finding(
                file     = Path("a.toml"),
                line     = 3,
                message  = "Shared, 50%\nof it",
                severity = Severity.WARNING
            ),),
            "::warning file=a.toml,line=3::Shared, 50%25%0Aof it\n",
            0,
            id = "a-warning"
        ),
        param(
            (Finding(file=Path("a:b,c.toml"), message="Broken"),),
            "::error file=a%3Ab%2Cc.toml::Broken\n",
            1,
            id = "an-error"
        )
    ]
)
def test_the_audit_report_prints_each_annotation_and_fails_on_an_error(
    capsys   : CaptureFixture[str],
    findings : tuple[Finding, ...],
    printed  : str,
    status   : int
):
    """
    Pins that the report prints each finding as the workflow command GitHub
    turns into an annotation, escaping the message as data and the file as a
    property, says every check passed where nothing diverges, and exits 1 on
    an error alone.
    """
    assert Audit(findings=findings).report() == status
    assert capsys.readouterr().out == printed


@mark.parametrize(
    ("rewrites", "required", "found"),
    [
        param(
            {
                ".github/workflows/ci.yml"   : ("🎒 Brief", "🎒 Gate"),
                ".github/workflows/warm.yml" : ("pull_request", "push")
            },
            "🎒 Brief",
            [
                "`main` requires the check '🎒 Brief', which no gate of a "
                "pull-request workflow reports"
            ],
            id = "a-push-workflow-gate"
        ),
        param(
            {".github/workflows/ci.yml": ("    name    : 🎒 Brief\n", "")},
            "brief",
            ["The gate `brief` sets no name, so its check reports as `brief`"],
            id = "an-unnamed-gate"
        )
    ]
)
def test_gates_take_each_check_a_pull_request_gate_reports(
    found     : list[str],
    provision : str,
    required  : str,
    rewrites  : dict[str, tuple[str, str]],
    scan      : Scan,
    workflow  : str
):
    """
    Pins that a ruleset's required check counts as reported only by the gate
    of a workflow a pull request runs, under its name or, for a gate setting
    none, under its id, so the gate of a workflow only a push runs reports
    nothing even under the required name.
    """
    ruleset = {
        "enforcement"   : "active",
        "name"          : "main",
        "target"        : "branch",
        "bypass_actors" : [],
        "conditions"    : {},
        "rules"         : [
            {
                "type"       : "required_status_checks",
                "parameters" : {"required_status_checks": [{"context": required}]}
            }
        ]
    }

    findings = scan(
        Gates,
        {
            ".github/actions/provision/action.yml" : provision,
            ".github/rulesets/main.json"           : dumps(ruleset, ensure_ascii=False)
        }
        | {
            path: dedent(workflow).replace(*rewrites.get(path, ("", "")))
            for path in (".github/workflows/ci.yml", ".github/workflows/warm.yml")
        }
    )

    assert [message for *_, message in findings] == found


def test_scripts_skip_a_task_file_mise_would_not_run(
    checkout : Callable[[Mapping[str, str]], None],
    manifest : str,
    scan     : Scan
):
    """
    Pins that the script check reads no file under `.mise/tasks/` that
    lacks the executable bit, since mise runs no such file as a task, as the
    lockfile written beside a script with metadata of its own does.
    """
    checkout(
        {
            "pyproject.toml" : manifest,
            "uv.lock"        : '[[package]]\nname = "minijinja"\nversion = "2.24.0"\n'
        }
    )

    findings = scan(
        ScriptCheck,
        {".mise/tasks/gha/brief.py.lock": "uv run --locked pytest\n"},
        Tasks(issues=[], tasks=[])
    )

    assert findings == []


def test_site_copies_are_unreadable_where_the_lockfile_lists_no_packages(scan: Scan):
    """
    Pins that a `bun.lock` leaving out its `packages` fails the read on that
    file, naming the missing key.
    """
    with raises(Unreadable, match="at `packages`"):
        scan(SiteCopies, {"bun.lock": '{"lockfileVersion": 1,}'})


def test_site_copies_report_a_shared_package_the_manifest_leaves_out_on_no_line(
    scan: Scan
):
    """
    Pins that the site's copies check still reports a shared package the
    lockfile installs at more than one path where `package.json` pins no
    version of it, on that file with no line.
    """
    findings = scan(
        SiteCopies,
        {
            "bun.lock"     : '{"packages": {"vue": [], "vitepress/vue": [],},}',
            "package.json" : '{"devDependencies": {}}'
        }
    )

    assert findings == [
        (
            "package.json",
            None,
            "`bun.lock` resolves `vue` more than once, nesting a copy at "
            "`vitepress/vue`"
        )
    ]


def test_site_pins_are_unreadable_where_a_pin_is_missing(mise_config: str, scan: Scan):
    """
    Pins that a `package.json` leaving out a pin the site's pins check
    compares fails the read on that file, naming the missing key.
    """
    with raises(Unreadable, match="at `devDependencies.@types/node`"):
        scan(
            SitePins,
            {
                ".mise/config.toml" : mise_config,
                "package.json"      : '{"devDependencies": {"vitest": "5.0.5"}}'
            }
        )


def test_site_pins_are_unreadable_where_the_node_types_pin_a_range(
    mise_config : str,
    scan        : Scan
):
    """
    Pins that a `package.json` pinning the Node.js types to a range fails
    the read on that file at their key, ahead of the finding the site's pins
    check yields on a range.
    """
    with raises(Unreadable, match="at `devDependencies.@types/node`"):
        scan(
            SitePins,
            {
                ".mise/config.toml" : mise_config,
                "package.json"      : '{"devDependencies": {"@types/node": "^26.6.5"}}'
            }
        )


def test_site_pins_report_a_run_time_dependency_pinned_to_a_range(
    mise_config : str,
    scan        : Scan
):
    """
    Pins that the site's pins check reads the `dependencies` of
    `package.json` beside its `devDependencies`, reporting a package pinned
    there to a range on the line declaring it.
    """
    package = dumps(
        {
            "dependencies"    : {"vue": "^3.5.45"},
            "devDependencies" : {"@types/node": "26.6.5"}
        },
        indent = 2
    )
    findings = scan(
        SitePins,
        {".mise/config.toml": mise_config, "package.json": package}
    )

    assert findings == [
        (
            "package.json", 3,
            "`vue` pins the range `^3.5.45` rather than an exact version"
        )
    ]


@mark.parametrize(
    ("on", "found"),
    [
        param(
            "on:\n  push:\n    paths-ignore: [tests/**]\n",
            [(3, "tests/**", "`tests/py/a.py` and 1 more")],
            id = "ignored"
        ),
        param(
            "on: workflow_dispatch\n",
            [
                (1, "package.json", "`package.json`"),
                (1, "bun.lock", "`bun.lock`"),
                (1, "tests/**", "`tests/py/a.py` and 1 more")
            ],
            id = "no-push"
        )
    ]
)
def test_site_pushes_read_a_pages_workflow_with_no_paths_filter(
    found : list[tuple[int, str, str]],
    on    : str,
    scan  : Scan
):
    """
    Pins that the site's pushes check reports each pattern a `paths-ignore`
    filter of `🕹️ Pages` skips on the line of that filter, and every pattern
    on the line of `on` where no push runs the workflow.
    """
    findings = scan(
        SitePushes,
        {".github/workflows/pages.yml": on},
        Tree(
            files = [
                Path("bun.lock"),
                Path("package.json"),
                Path("tests/py/a.py"),
                Path("tests/site/a.test.ts")
            ]
        )
    )

    assert findings == [
        (
            ".github/workflows/pages.yml", line,
            f"The push filter of `.github/workflows/pages.yml` leaves out {files}, "
            f"so it needs an entry matching `{glob}`"
        )
        for line, glob, files in found
    ]


@mark.parametrize(
    ("paths", "found"),
    [
        param("[bun.lock, .mise/bunfig.toml, package.json, tests/**]", [], id="clean"),
        param(
            "[bun.lock, .mise/bunfig.toml, tests/**]",
            [("package.json", "`package.json`")],
            id = "manifest"
        ),
        param(
            "[.mise/bunfig.toml, package.json, tests/**]",
            [("bun.lock", "`bun.lock`")],
            id = "lockfile"
        ),
        param(
            "[bun.lock, package.json, tests/**]",
            [(".mise/bunfig.toml", "`.mise/bunfig.toml`")],
            id = "bunfig"
        ),
        param(
            "[bun.lock, .mise/bunfig.toml, package.json]",
            [("tests/**", "`tests/py/a.py` and 1 more")],
            id = "suites"
        ),
        param(
            "[bun.lock, .mise/bunfig.toml, package.json, tests/**, '!tests/site/**']",
            [("tests/**", "`tests/site/a.test.ts`")],
            id = "negated"
        ),
        param(
            "[bun.lock, .mise/bunfig.toml, package.json, tests/py/**, tests/site/**]",
            [],
            id = "each-suite"
        )
    ]
)
def test_site_pushes_report_each_pattern_the_pages_filter_leaves_out(
    found : list[tuple[str, str]],
    paths : str,
    scan  : Scan
):
    """
    Pins that the site's pushes check reports, on the line of the push
    filter of `🕹️ Pages`, each of the root manifest, the root lockfile,
    `.mise/bunfig.toml`, and the files under `tests/` that a push can touch
    without running it, naming the first file left out and counting the
    rest, whereas `docs/package.json` and another workflow's filter are not
    held to it.
    """
    findings = scan(
        SitePushes,
        {
            ".github/workflows/ci.yml"    : "on:\n  push:\n    paths: [src/**]\n",
            ".github/workflows/pages.yml" : f"\non:\n  push:\n    paths: {paths}\n"
        },
        Tree(
            files = [
                Path("bun.lock"),
                Path(".mise/bunfig.toml"),
                Path("docs/package.json"),
                Path("package.json"),
                Path("tests/py/a.py"),
                Path("tests/site/a.test.ts")
            ]
        )
    )

    assert findings == [
        (
            ".github/workflows/pages.yml", 4,
            f"The push filter of `.github/workflows/pages.yml` leaves out {files}, "
            f"so it needs an entry matching `{glob}`"
        )
        for glob, files in found
    ]


def test_site_pushes_hold_the_filter_to_no_root_file_the_checkout_lacks(scan: Scan):
    """
    Pins that the site's pushes check reports nothing where the checkout
    holds neither a root manifest nor a root lockfile, so a filter naming
    neither passes, and nothing where no workflow publishes the site.
    """
    pages = {".github/workflows/pages.yml": "on:\n  push:\n    paths: [tests/**]\n"}
    tree  = Tree(files=[Path("docs/bun.lock"), Path("tests/py/a.py")])

    assert scan(SitePushes, pages, tree) == []
    assert scan(SitePushes, {".github/workflows/ci.yml": "on: push\n"}, tree) == []


@mark.parametrize(
    ("tsconfig", "found"),
    [
        param(
            {
                "include": [
                    "**/*.ts", "../../tests/site/**/*.ts", "../../tests/site/**/*.tsx",
                    "../../tests/site/**/*.mts", "../../tests/site/**/*.cts"
                ]
            },
            [],
            id = "clean"
        ),
        param(
            {"include": ["**/*.ts", "**/*.tsx", "../../tests/site/**/*.ts"]},
            [(2, "`tests/site/b.test.tsx` and 2 more")],
            id = "extension"
        ),
        param({"include": ["**/*.ts", "../../tests/site"]}, [], id="folder"),
        param({"include": ["../../tests/**/*"]}, [], id="wider"),
        param(
            {"include": ["**/*.ts", "**/*.tsx"]},
            [(2, "`tests/site/a.test.ts` and 4 more")],
            id = "left-out"
        ),
        param(
            {
                "exclude" : ["../../tests/site/common"],
                "include" : ["../../tests/site/**/*"]
            },
            [(5, "`tests/site/common/clock.ts`")],
            id = "excluded"
        ),
        param(
            {
                "include": [
                    "../../tests/site/a.test.ts", "../../tests/site/b.test.tsx",
                    "../../tests/site/c.test.mts", "../../tests/site/common/clock.ts",
                    "../../tests/site/d.test.cts"
                ]
            },
            [],
            id = "named"
        ),
        param({}, [(None, "`tests/site/a.test.ts` and 4 more")], id="default")
    ]
)
def test_site_types_report_a_tsconfig_leaving_out_the_site_suite(
    found    : list[tuple[int | None, str]],
    scan     : Scan,
    tsconfig : dict[str, list[str]]
):
    """
    Pins that the site's types check reports a `tsconfig.json` whose
    `include`, resolved against its own folder, matches no file of the
    site suite's TypeScript or whose `exclude` skips one, on the line of
    `include`, naming the first file left out and counting the rest, and
    reads a pattern naming a folder as every file under it and one naming a
    file as that file alone, whereas a file of an extension the type check
    skips under the suite is not held to it.
    """
    findings = scan(
        SiteTypes,
        {"docs/.vitepress/tsconfig.json": dumps(tsconfig, indent=2)},
        Tree(
            files = [
                Path("docs/.vitepress/config/index.ts"),
                Path("tests/site/a.test.ts"),
                Path("tests/site/b.test.tsx"),
                Path("tests/site/c.test.mts"),
                Path("tests/site/common/clock.ts"),
                Path("tests/site/d.test.cts"),
                Path("tests/site/package.json")
            ]
        )
    )

    assert findings == [
        (
            "docs/.vitepress/tsconfig.json", line,
            f"`docs/.vitepress/tsconfig.json` leaves out {files}, so it needs an "
            "`include` entry matching the files under `tests/site/` and no `exclude` "
            "entry skipping them"
        )
        for line, files in found
    ]


def test_subsets_report_each_subset_one_side_lacks(
    provision : str,
    scan      : Scan,
    workflow  : str
):
    """
    Pins that the subset check reports a subset a restoring job installs
    that no warming job saves and one a warming job saves that no job
    installs, comparing the tools of a subset in any order and leaving out a
    job under `cache-mode: none`.
    """
    findings = scan(
        Subsets,
        {
            ".github/actions/provision/action.yml" : provision,
            ".github/workflows/ci.yml"             : workflow,
            ".github/workflows/warm.yml"           : """
                cache-mode: write

                jobs:
                  kit:
                    strategy:
                      matrix:
                        tools: [uv python, node]

                    steps:
                      - uses : ./.github/actions/provision
                        with : { tools: "${{ matrix.tools }}" }

                  prune:
                    cache-mode: none

                    steps:
                      - uses : ./.github/actions/provision
                        with : { tools: bun }
                """
        }
    )

    assert findings == [
        (
            ".github/workflows/ci.yml", 26,
            "`check` installs the tool subset `zizmor`, which no job saves"
        ),
        (
            ".github/workflows/warm.yml", 11,
            "`kit` saves the tool subset `node`, which no job restores"
        )
    ]


@mark.parametrize(
    ("command", "found"),
    [
        param("bun install --frozen-lockfile", [], id="frozen"),
        param("bun install --lockfile-only", [], id="lockfile-only"),
        param(
            "bun install",
            [
                "`bun install` in `.mise/tasks/site/install` carries neither "
                "`--frozen-lockfile` nor `--lockfile-only`"
            ],
            id = "unlocked"
        ),
        param(
            "bun i",
            [
                "`bun i` in `.mise/tasks/site/install` carries neither "
                "`--frozen-lockfile` nor `--lockfile-only`"
            ],
            id = "unlocked-short"
        ),
        param(
            "bunx vitest run",
            [
                "`bunx` in `.mise/tasks/site/install` can run a copy of a tool from "
                "outside `node_modules`"
            ],
            id = "bunx"
        ),
        param(
            "bun x vitest run",
            [
                "`bun x` in `.mise/tasks/site/install` can run a copy of a tool from "
                "outside `node_modules`"
            ],
            id = "bun-x"
        )
    ]
)
def test_installs_hold_each_bun_install_to_the_lockfile(
    checkout : Callable[[Mapping[str, str]], None],
    command  : str,
    found    : list[str],
    scan     : Scan
):
    """
    Pins that the installs check passes a `bun install` carrying either
    lockfile flag, and reports one carrying neither and every `bunx`, each
    under either name Bun gives it, on the line of the task running it.
    """
    checkout(
        {
            ".mise/tasks/site/install": (
                "#!/usr/bin/env -S bash -euo pipefail\n"
                f'#MISE description = "Install"\n\n{command}\n'
            )
        }
    )
    Path(".mise/tasks/site/install").chmod(0o755)

    findings = scan(Installs, {}, Tasks(issues=[], tasks=[]))

    assert findings == [(".mise/tasks/site/install", 4, message) for message in found]


def test_summaries_report_each_writer_besides_the_gate(scan: Scan, workflow: str):
    """
    Pins that the summary check reports a step writing the summary in a
    job that runs no `gha:brief` and a step of a composite action writing
    it, and leaves alone a gate writing it beside running `gha:brief` and a
    composite step writing no summary.
    """
    text = (
        dedent(workflow).replace(
            'run  : mise run "$TASK"',
            'run  : echo done >> "$GITHUB_STEP_SUMMARY"'
        )
                        .replace(
                            "mise run gha:brief",
                            'echo x >> "$GITHUB_STEP_SUMMARY" && mise run gha:brief'
                        )
    )

    findings = scan(
        Summaries,
        {
            ".github/actions/provision/action.yml" : """
                runs:
                  steps:
                    - run: echo done >> "$GITHUB_STEP_SUMMARY"
                    - run: echo done
                """,
            ".github/workflows/ci.yml"             : text
        }
    )

    assert findings == [
        (
            ".github/workflows/ci.yml", 28,
            "`check` writes the workflow run's summary, which only the gate writes"
        ),
        (
            ".github/actions/provision/action.yml",
            4,
            "A step of `.github/actions/provision/action.yml` writes the workflow "
            "run's summary, which only a workflow's gate writes"
        )
    ]


@mark.parametrize(
    ("nested", "found"),
    [
        param([], [], id="clean"),
        param(["vitepress/@vue/shared"], [], id="an-unshared-copy"),
        param(["@sentry/vue"], [], id="a-scoped-name-ending-alike"),
        param(
            ["vitepress/vue"],
            [(
                4,
                (
                    "`bun.lock` resolves `vue` more than once, nesting a copy at "
                    "`vitepress/vue`"
                )
            )],
            id = "vue"
        ),
        param(
            ["vitepress/@vueuse/integrations/@vueuse/core", "vitepress/@vueuse/core"],
            [
                (
                    3,
                    "`bun.lock` resolves `@vueuse/core` more than once, nesting a "
                    "copy at `vitepress/@vueuse/core`, "
                    "`vitepress/@vueuse/integrations/@vueuse/core`"
                )
            ],
            id = "two-copies-of-a-scoped-package"
        )
    ]
)
def test_site_copies_report_each_shared_package_the_lockfile_resolves_twice(
    found  : list[tuple[int, str]],
    nested : list[str],
    scan   : Scan
):
    """
    Pins that the site's copies check passes a lockfile installing each
    shared package at one path and a nested copy of any other package, and
    reports each shared package installed at more than one path on the line
    of `package.json` pinning it, naming every path but the top-level one in
    sorted order, with the trailing commas Bun writes accepted.
    """
    entries = "".join(
        f'    "{path}": ["name@1.0.0", "", {{}}, "sha512-a"],\n'
        for path in ["@vueuse/core", "vitepress", "vue", *nested]
    )
    findings = scan(
        SiteCopies,
        {
            "bun.lock"     : f'{{\n  "packages": {{\n{entries}  }},\n}}\n',
            "package.json" : dumps(
                {
                    "devDependencies": {
                        "@vueuse/core" : "15.0.0",
                        "vue"          : "3.5.45"
                    }
                },
                indent = 2
            )
        }
    )

    assert findings == [("package.json", line, message) for line, message in found]


def test_task_check_reports_each_alias_a_command_of_mise_takes(scan: Scan):
    """
    Pins that the task check reports each alias of a task that names a
    command or a command alias `mise --help` lists, in alphabetical order,
    on the line of the task's file declaring its aliases even where an
    earlier line holds the alias word, while an alias no command takes and a
    command no alias names pass.
    """
    task = Task(
        aliases = ["vet", "r", "audit"],
        depends = [],
        name    = "repo:audit",
        source  = Path(".mise/tasks/repo/audit.py").absolute()
    )
    header = (
        "#!/bin/sh\n"
        '# MISE description = "Run the audit"\n'
        '# MISE alias       = ["vet", "r", "audit"]\n'
    )

    assert scan(
        TaskCheck,
        {".mise/tasks/repo/audit.py": header},
        Tasks(
            commands = frozenset({"audit", "r", "run", "tasks"}),
            issues   = [],
            tasks    = [task]
        )
    ) == [
        (
            ".mise/tasks/repo/audit.py", 3,
            (
                "`.mise/tasks/repo/audit.py` gives `repo:audit` the alias "
                f"`{alias}`, whereas `mise {alias}` runs mise's own command"
            )
        )
        for alias in ("audit", "r")
    ]


def test_task_check_reports_each_defect_mise_finds_at_its_weight(scan: Scan):
    """
    Pins that the task check reports each defect `mise tasks validate`
    finds on the file declaring the task, an error as an error and a
    warning as a warning, and a defect in a task mise did not list on
    `.mise/config.toml`.
    """
    tasks = Tasks(
        issues = [
            TaskIssue(
                details  = "Referenced in 'depends'",
                message  = "Dependency 'x' not found",
                severity = Severity.ERROR,
                task     = "py:test"
            ),
            TaskIssue(message="Empty script", severity=Severity.WARNING, task="py:gone")
        ],
        tasks = [Task(
            depends = ["x"],
            name    = "py:test",
            source  = Path(".mise/tasks/py/test").absolute()
        )]
    )

    assert [
        (str(finding.file), finding.severity, finding.message)
        for finding in TaskCheck.read(lambda field: tasks).scan()
    ] == [
        (
            ".mise/tasks/py/test",
            Severity.ERROR,
            (
                "`py:test` fails `mise tasks validate` with \"Dependency 'x' not "
                "found\" (Referenced in 'depends')"
            )
        ),
        (
            ".mise/config.toml", Severity.WARNING,
            "`py:gone` fails `mise tasks validate` with 'Empty script'"
        )
    ]


@mark.parametrize(
    ("name", "group"),
    [
        param("vitest", {"@vitest/coverage-v8", "vitest"}, id="a-lead"),
        param(
            "@tailwindcss/vite",
            {
                "@tailwindcss/node", "@tailwindcss/oxide",
                "@tailwindcss/vite", "tailwindcss"
            },
            id = "a-partner"
        ),
        param("knip", {"knip"}, id="an-unpaired-pin")
    ]
)
def test_a_pin_moves_with_the_group_holding_it_or_alone(group: set[str], name: str):
    """
    Pins that a pin the site's pins check pairs reads as its whole group
    from either side of the pair, and any other pin as itself alone.
    """
    assert SitePins.moving_with(name) == group


@mark.parametrize(
    ("rewrite", "found"),
    [
        param(("", ""), [], id="clean"),
        param(
            ('"@vitest/coverage-v8": "5.0.5"', '"@vitest/coverage-v8": "5.0.3"'),
            [(7, "`@vitest/coverage-v8` pins 5.0.3, whereas `vitest` pins 5.0.5")],
            id = "provider"
        ),
        param(
            ('"@tailwindcss/vite": "4.3.3"', '"@tailwindcss/vite": "4.3.2"'),
            [(5, "`@tailwindcss/vite` pins 4.3.2, whereas `tailwindcss` pins 4.3.3")],
            id = "plugin"
        ),
        param(
            ('"@zag-js/slider": "1.46.0"', '"@zag-js/slider": "1.45.0"'),
            [(8, "`@zag-js/slider` pins 1.45.0, whereas `@zag-js/vue` pins 1.46.0")],
            id = "machine"
        ),
        param(('    "@zag-js/slider": "1.46.0",\n', ""), [], id="a-pair-left-out"),
        param(
            ('"@types/node": "26.6.5"', '"@types/node": "24.10.0"'),
            [
                (
                    6,
                    "`@types/node` pins 24.10.0, whereas `.mise/config.toml` pins "
                    "Node.js 26.12.1"
                )
            ],
            id = "types"
        )
    ]
)
def test_site_pins_hold_the_pins_that_move_together(
    found       : list[tuple[int, str]],
    mise_config : str,
    rewrite     : tuple[str, str],
    scan        : Scan
):
    """
    Pins that the site's pins check passes a manifest pinning each package
    alike with the one it is paired with and the Node.js types at the major
    mise pins, passes a pair the manifest leaves out, and reports each pin
    that departs, on the line of `package.json` declaring it.
    """
    package = dumps(
        {
            "devDependencies": {
                "@tailwindcss/node"   : "4.3.3",
                "@tailwindcss/oxide"  : "4.3.3",
                "@tailwindcss/vite"   : "4.3.3",
                "@types/node"         : "26.6.5",
                "@vitest/coverage-v8" : "5.0.5",
                "@zag-js/slider"      : "1.46.0",
                "@zag-js/vue"         : "1.46.0",
                "tailwindcss"         : "4.3.3",
                "vitest"              : "5.0.5"
            }
        },
        indent = 2
    )
    findings = scan(
        SitePins,
        {
            ".mise/config.toml" : mise_config,
            "package.json"      : package.replace(*rewrite)
        }
    )

    assert findings == [("package.json", line, message) for line, message in found]


@mark.parametrize(
    ("pin", "exact"),
    [
        param("6.45.1", True, id="a-release"),
        param("2.0.0-alpha.21", True, id="a-prerelease"),
        param("1.0.3+build.7", True, id="a-build"),
        param("^6.45.1", False, id="a-caret"),
        param("~6.45.1", False, id="a-tilde"),
        param(">=6.45.1", False, id="a-floor"),
        param("6.45", False, id="a-minor"),
        param("6.x", False, id="a-wildcard"),
        param("6.45.x", False, id="a-patch-wildcard"),
        param("6.45.1 - 7.0.0", False, id="a-hyphen-range"),
        param("6.45.1-rc.1 || 7.0.0", False, id="a-union"),
        param("06.45.1", False, id="a-leading-zero"),
        param("latest", False, id="a-tag")
    ]
)
def test_site_pins_report_each_pin_to_a_range(
    exact       : bool,
    mise_config : str,
    pin         : str,
    scan        : Scan
):
    """
    Pins that the site's pins check passes a package pinned to one exact
    version, a prerelease or build included, and reports a package pinned to
    any range, naming the package and its pin on the line declaring it.
    """
    package = dumps(
        {"devDependencies": {"@types/node": "26.6.5", "knip": pin}},
        indent = 2
    )
    findings = scan(
        SitePins,
        {".mise/config.toml": mise_config, "package.json": package}
    )
    found = [
        (
            "package.json", 4,
            f"`knip` pins the range `{pin}` rather than an exact version"
        )
    ]

    assert findings == ([] if exact else found)


def test_the_audit_reports_each_unreadable_file_once(
    capsys   : CaptureFixture[str],
    checkout : Callable[[Mapping[str, str]], None],
    fp       : FakeProcess
):
    """
    Pins that the audit runs every check over a checkout holding two modules
    alone, reports each file a check cannot read once however many checks
    read it, the files a check reads after one it cannot read among them,
    keeps the docstring finding beside the module that fails to parse,
    prints each as an annotation, and exits 1.
    """
    checkout({"a.py": "x = 1\n", "b.py": "def (\n"})
    fp.register(["git", "ls-files", fp.any()], stdout="a.py\0b.py\0")
    fp.register(["mise", "tasks", "ls", fp.any()], stdout="[]")
    fp.register(["mise", "tasks", "validate", fp.any()], stdout='{"issues": []}')
    fp.register(["mise", "--help"], stdout="Usage: mise\n\nCommands:\n  run  Run\n\n")

    audit = Audit.read()

    assert {str(finding.file) for finding in audit.findings} == {
        ".github/PULL_REQUEST_TEMPLATE.md",
        ".github/labels.toml",
        ".github/release.yml",
        ".mise/config.toml",
        "CITATION.cff",
        "a.py",
        "b.py",
        "bun.lock",
        "docs/.vitepress/tsconfig.json",
        "package.json",
        "pyproject.toml",
        "src/squirtl/docs/references.bib",
        "uv.lock",
        *(str(output.path) for output in Inventory.read(app).outputs)
    }
    assert len(audit.findings) == len(set(audit.findings))
    assert audit.report() == 1
    assert capsys.readouterr().out.splitlines()[0].startswith(
        "::error file=CITATION.cff::"
    )


@mark.parametrize(
    ("globs", "paths", "found"),
    [
        param("'uv.lock'", "[.github/**, uv.lock]", [], id="the-push-reaches-the-file"),
        param("'uv.lock'", "[.github/**]", ["uv.lock"], id="the-push-leaves-it-out"),
        param(
            "'other.lock', 'uv.lock'",
            "[.github/**]",
            ["other.lock", "uv.lock"],
            id = "every-glob-of-one-call"
        )
    ]
)
def test_warming_reports_a_file_a_hash_files_call_names_that_no_push_reaches(
    found : list[str],
    globs : str,
    paths : str,
    scan  : Scan
):
    """
    Pins that the warming check holds the push filter to each file a
    `hashFiles` call names in the manifest a saving job runs, whereas the
    same file outside every glob of that call is not one the key is built
    from.
    """
    findings = scan(
        Warming,
        {
            ".github/actions/provision/action.yml": (
                "runs:\n  using: composite\n  steps:\n"
                "    - uses: actions/cache@0\n"
                f'      with: {{ key: "uv-${{{{ hashFiles({globs}) }}}}" }}\n'
            ),

            ".github/workflows/warm.yml": (
                f"\non:\n  push:\n    paths: {paths}\n\n"
                "jobs:\n  kit:\n    cache-mode: write\n    steps:\n"
                "      - uses: ./.github/actions/provision\n"
            ),

            "other.lock" : "",
            "uv.lock"    : ""
        },
        Tree(files=[Path("other.lock"), Path("uv.lock")])
    )

    assert findings == [
        (
            ".github/workflows/warm.yml", 4,
            f"`.github/workflows/warm.yml` saves a cache keyed on `{file}`, which "
            "its push filter leaves out"
        )
        for file in found
    ]


def test_warming_reads_no_workflow_that_saves_no_cache(
    provision : str,
    scan      : Scan,
    workflow  : str
):
    """
    Pins that the warming check holds no push filter to a cache's key where
    the workflow's jobs only restore caches, even a workflow no push runs.
    """
    findings = scan(
        Warming,
        {
            ".github/actions/provision/action.yml" : provision,
            ".github/workflows/ci.yml"             : workflow,
            ".mise/config.toml": ""
        },
        Tree(files=[Path(".mise/config.toml")])
    )

    assert findings == []
