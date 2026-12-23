# Contributing

Every change to *SquiRtL* starts as an issue, lands on a branch linked to it, and reaches `main` as one squashed pull request, which the notes GitHub generates for the next release then list under its labels. This page sets out the conventions each of those steps keeps, whereas the README covers installing the pinned tools and lists the tasks the development loop runs.

---

## 🕹️ From Issue to Release

| **Stage** | **Where It Lives** | **What It Carries** |
|---|---|---|
| Issue | *GitHub Issues, opened from the `Issue spec` or the `Bug` template, in the open milestone* | The problem, what has to change, and a label for each area the work reaches |
| Branch | *`N/slug`, cut from `main` and linked to issue `N`, its slug at most three terms from the issue's title* | The commits |
| Pull request | *`[N]` and the issue's title, opened from the template* | The review, and the `🎒 Brief` check the `main` ruleset requires |
| Squash merge | *`main`* | One commit per pull request, titled with the pull request's title and carrying its body |
| Release | *GitHub Releases, as the draft `🕹️ Draft` refreshes on every merge to `main` until the version is published* | The notes GitHub generates from the merged pull requests, sorted by label |

---

## 🎒 Labels

`.github/labels.toml` declares every label by its name, its color, and a one-line description, and `.github/release.yml` files each one under exactly one release-notes category, with the `*` category last to catch each pull request no earlier category matches. A label is added, renamed, or recolored in those two files within one pull request rather than in the repository's settings.

`mise labels` then writes to GitHub each label the registry declares that the repository lacks or carries under another color or description. It also lists each label the repository carries that the registry leaves out, which stays on GitHub until someone adds it to the registry or deletes it by hand.

---

## 🪻 Code Style

The package under `src/squirtl/`, its tests, and the Python task scripts under `.mise/tasks/` follow the conventions below:

- `mise format` rewrites the Python source to the house style the `[tool.prose]` table in `pyproject.toml` sets, and `mise lint` reports every rewrite the formatter would make and every lint finding without changing a file, so a lint finding is fixed by hand in the source
- No line carries a `# prose:` directive except one waiting on a Prose issue, so a rewrite or a lint finding is cleared by reshaping the code, or through a rule's own setting in the `[tool.prose]` table (*a facet, an `allow-pattern`*). A `/` ending a run of parameters whose order a caller outside the module sets is the form `unsorted-positionals` documents for that case rather than a directive
- A directive stays only on a line whose finding no shape of the code clears and a Prose issue reports, beneath a comment holding that issue's URL, until its fix ships. It takes the narrowest form, so `# prose: ignore[<rule>]` silences the one rule its brackets name on the line it trails, and a rule name bracketed after `# prose: skip` holds out that rule's rewrites alone, leaving every other rewrite and finding standing
- Every module, function, and class carries a multi-line docstring whose first sentence starts on the verb of the operation in the third person (*"Names the release whose ROM the cartridge holds"*) or, on a record, names what the record holds. A `#` comment lands only where the code cannot say on its own what a reader needs, such as the shape and dtype of a tensor, which no annotation carries
- Every function carries type hints on its signature, and `mise lint` reports any parameter or returned value left without one. An annotation takes the built-in generics and `|` unions (*`list[str]`, `int | None`*) over the `typing` equivalents, which `mise format` rewrites into that form on its own
- A hand-rolled loop, schedule, buffer, wrapper, or statistic is checked against what the standard library, Pydantic, cyclopts, PyTorch, NumPy, and PyBoy already expose, in the versions `uv.lock` resolves, before it lands
- A setting is one field of the settings record its subject declares, such as `EmulatorSettings`, which `RunSettings` holds under the subject's name, unless it applies to the whole run, as `seed` does, and sits on `RunSettings` itself. Each carries a default and a docstring, which a command's `--help` prints beside its flag. A command reading the settings takes a subject's setting for one run from its `--<subject>.<field>` flag, with the field's underscores written as hyphens (*`--emulator.open-window`*), and for every run from the same key under `[tool.squirtl.<subject>]` in `pyproject.toml`, where a flag wins over the table
- No game file enters the repository, meaning no ROM, no save, and no file taken from the game, whether as a fixture or beside the code, since each contributor supplies their own ROM at the path the README gives. `.gitignore` keeps every `.gb`, `.gbc`, `.ram`, `.rtc`, `.sav`, and `.state` file out of `git status`, and a test needing a cartridge writes one holding no game into its temporary directory

---

## 👟 Committing

Run `mise run check` (also `mise skim`) after each edit and before each commit. It runs the lints, the type check, the lockfile check, and the tests reaching the files changed since the merge base with `main`, including uncommitted and untracked files. Run `mise ci` for every check below in full before a push.

Every commit on a branch takes the conventional shape, its body one hyphen bullet per thematic change:

```
type(scope): concise description

- First thematic change
- Second thematic change
```

| **Part** | **Rule** |
|---|---|
| Type | `feat`, `fix`, `refactor`, `chore`, `docs`, or `test` |
| Scope | The subpackage of `src/squirtl/` the change lands in, or `docs`, `build`, or `ci` for a change outside the package |
| Title | Lowercase after the prefix |
| Body | Each bullet opening on a verb and running near fifteen words, with a lone bullet folded into the title instead |

---

## 🧵 Opening a Pull Request

GitHub fills the body from `.github/PULL_REQUEST_TEMPLATE.md`, whose comments name what each section holds, and GitHub requests a review from the owner `.github/CODEOWNERS` names. The pull request takes the issue's labels and milestone, and its body closes the issue it was built for.

Every pull request runs the lockfile audits and reports `🎒 Brief`, including drafts. Ready pull requests also run the repository, workflow, and TOML checks. The paths changed against the base select the Python and site suites. Shared inputs such as `docs/pages/`, an unreadable diff, and manual runs select both.

On Intel Macs, install [Rust and Cargo](https://www.rust-lang.org/tools/install) before `mise install` to build hk from source. The other platforms use prebuilt binaries.

Run `mise x -- hk install` to check staged files for merge conflicts, large additions, TOML syntax and formatting, and Python style before each commit. Changes to the site’s TypeScript, its dependencies, or its lint settings also run Oxlint and Oxfmt. Run `mise x -- hk check --all` to check the whole checkout.

To format a TOML file, run `mise x -- taplo fmt --config .mise/taplo.toml <file.toml>`. The checks validate the syntax of `.mise/mise.lock` and skip its formatting. To apply the TypeScript style locally, run `node_modules/.bin/oxfmt --config docs/.vitepress/config/.oxfmtrc.json 'docs/**/*.{ts,tsx,mts,cts}' 'tests/site/**/*.{ts,tsx,mts,cts}'`.

| **Check** | **Local Command** | **Fails When** |
|---|---|---|
| `🪧 Audit` | `mise vet` | A pin, a label, a workflow, a heading of the pull request template, or the package's layout departs from a rule `squirtl.repo.checks` holds it to, a task's alias names a command `mise usage` lists, including hidden commands, a file `mise write` writes into `docs/` drifts from the declaration it is written from, a footnote's definition drifts from `src/squirtl/docs/references.bib`, or a file the audit reads fails to parse, each one an annotation on the file and line it concerns |
| `📦 Lockfile` | `mise lockfile` | `uv.lock`, a task script's lockfile, `.mise/mise.lock`, or `bun.lock` drifts from its manifest, a tool the project pins has no entry in `.mise/mise.lock` to install from, `uv audit --locked` fails for the project or a script, `bun audit` fails at the root, or `mise audit` reports an advisory against a pinned tool that `AUDIT_IGNORE` in `.mise/config.toml` does not list, or one it lists that `mise audit` names a fix for or no longer finds in the newest release of the pin's line, or `mise audit` lists a pinned tool as unchecked |
| `TOML` | `mise run repo:toml` | `taplo` finds invalid TOML or a `.toml` file needs formatting |
| `🪻 Prose` | `mise lint` | The formatter reports a rewrite it would make or a lint finding, each one an annotation on the pull request |
| `🏟️ Suite · <n>` | `mise run py:split --group <n> --randomly-seed <seed> --splits <machines>` | A test in the machine's share fails, where `--randomly-seed`, printed in every machine's log, sets one order of the suite, `--splits` cuts that order into one share per machine, and `--group` picks the share |
| `🏟️ Suite` | `mise run py:combine` | The coverage of `src/squirtl/`, combined from every machine's data, falls below the **95%** that `fail_under` sets in `pyproject.toml` |
| `🏟️ Suite · Snapshots` | `mise run py:snapshots` | A snapshot under a `fixtures/` folder bears the name of no test the suite collects |
| `🗝️ Workflows` | `mise run gha:lint` | zizmor reports a finding in a workflow or the composite action under `.github/`, each one an annotation on the line it concerns, or cannot parse a file there |
| `☂️ Coverage` | `mise run site:coverage` | A site test fails, or the site's coverage falls below the **95%** that `fail_under` sets on statements, branches, functions, or lines |
| `🍂 Cruft` | `mise cruft` | knip reports an unused file, export, or dependency in the docs site, or an import cycle |
| `⛓️ Links` | `mise links` | `site:press` fails to build the site, or a link, an asset, or a heading fragment in the built site, the README, or this guide names nothing the checkout holds, checked with no network |
| `🧶 Lint` | `mise run site:lint` | Oxlint reports a finding in the site's TypeScript, each one an annotation on the line it concerns, or Oxfmt would reformat it under the **110**-column style |
| `🎨 Proof` | `mise proof` | The site's CSS sets a length, a color, or an easing curve no theme variable supplies |
| `🚩 Types` | `mise typecheck` | `tsc` reports a type error in the site's TypeScript, or a `.vue` file appears beside the `.tsx` modules every component is written as |
| `🎒 Brief` | `mise ci` | Any row above fails |

The `main` ruleset requires `🎒 Brief` alone, on a branch up to date with `main`. `mise ci` runs every row above it in one sweep before a push.

---

## 🔧 Repository Settings

The protection on `main` and on every tag lives in `.github/rulesets/`, and the repository's features, merge methods, security features, and Actions permissions live in `.github/settings.toml`, one table per REST endpoint beside a `[switches]` table keyed by each endpoint it turns on or off (*Dependabot's alerts, its security updates, and immutable releases*). `mise rulesets` sends each ruleset, updating the one GitHub carries under the same name in place, and then every setting, reading the description, the homepage, and the topics from `[project]` in `pyproject.toml`. Both `mise labels` and `mise rulesets` print every command they would send and ask before sending any.

---

## 📕 Citing

`CITATION.cff` at the repository's root holds the citation GitHub offers under *"Cite this repository"*.

A source a page or the README cites is declared once in `src/squirtl/docs/references.bib`, and each file carries the marker alone until `mise write` closes it on the definition. A spec or a pull request takes its definitions from `squirtl cite <key>`.
