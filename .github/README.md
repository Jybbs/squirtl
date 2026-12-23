<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../docs/assets/logo-dark.svg">
    <img alt="squirtl" src="../docs/assets/logo-light.svg" width="640">
  </picture>
</p>

<p align="center">
  <a href="https://www.python.org/"><img alt="Python" src="../docs/assets/badges/python.svg"><img alt="Python 3.15 and later" src="https://img.shields.io/badge/3.15%2B-3d6fd0?style=for-the-badge&label="></a>
  <a href="https://github.com/Jybbs/squirtl/actions/workflows/pages.yml?query=branch%3Amain"><img alt="Coverage" src="../docs/assets/badges/coverage.svg"><img alt="Coverage percent" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fsquirtl.fyi%2Fcoverage.json&query=%24.percent&suffix=%25&style=for-the-badge&label=&color=3d6fd0"></a>
  <a href="https://squirtl.fyi/"><img alt="Docs" src="../docs/assets/badges/docs.svg"><img alt="squirtl.fyi" src="https://img.shields.io/badge/squirtl.fyi-3d6fd0?style=for-the-badge&label="></a>
</p>

*SquiRtL* trains an agent to play Pokémon Blue from the screen alone. A deep Q-network, PQN, or PPO reads the frames the PyBoy emulator draws, presses one of the Game Boy's buttons each step, and learns from a reward read out of the game's memory, until Blue walks from his bedroom to Oak's lab and chooses his starter, or reaches a later flag a run names as its goal, as far as the Pokédex. **[Methods](https://squirtl.fyi/methods/)** sets out the environment, the reward, the agents, and how each is evaluated, and **[Commands](https://squirtl.fyi/commands/)** lists every command beside each setting it takes.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../docs/assets/readme/learning-dark.gif">
    <img alt="Blue walks from his door in Pallet Town to its north edge with the table as it stood after 6, 30, 40, and 50 episodes of training, every walk on one clock, the walk after 50 episodes arriving in 18 presses and the walk after 6 in 204 presses, before a wild encounter’s flash starts the loop again." src="../docs/assets/readme/learning-light.gif" width="100%">
  </picture>
</p>

## 📕 Start Here

<div align="center">
  <a href="https://squirtl.fyi/methods/"><picture><source media="(prefers-color-scheme: dark)" srcset="../docs/assets/readme/understand-dark.svg"><img alt="Understand" src="../docs/assets/readme/understand-light.svg" width="260"></picture></a>
  <a href="https://squirtl.fyi/results/"><picture><source media="(prefers-color-scheme: dark)" srcset="../docs/assets/readme/check-dark.svg"><img alt="Check" src="../docs/assets/readme/check-light.svg" width="260"></picture></a>
  <a href="https://squirtl.fyi/commands/"><picture><source media="(prefers-color-scheme: dark)" srcset="../docs/assets/readme/run-dark.svg"><img alt="Run" src="../docs/assets/readme/run-light.svg" width="260"></picture></a>
</div>

- **[Methods](https://squirtl.fyi/methods/)** sets out how a run joins its parts, with **[Environment](https://squirtl.fyi/methods/environment)** pressing one button a step and advancing the game 17 frames, **[Reward](https://squirtl.fyi/methods/reward)** paying for a square not reached before and for each milestone on the way to the run's goal, **[Agents](https://squirtl.fyi/methods/agents)** choosing each press under the deep Q-network, PQN, or PPO, **[Curriculum](https://squirtl.fyi/methods/curriculum)** starting a training episode partway along a demonstration, **[Search](https://squirtl.fyi/methods/search)** finding a demonstration without training by playing copies of the game forward from saved states, and **[Evaluation](https://squirtl.fyi/methods/evaluation)** playing each trained agent beside random presses under the same seeds
- **[Results](https://squirtl.fyi/results/)** compares each agent against random presses under the same seeds, reporting the share of evaluation episodes reaching the run's goal as an interquartile mean across runs with its 95% percentile bootstrap interval
- **[Commands](https://squirtl.fyi/commands/)** opens each command on the help it prints, from **[`squirtl train`](https://squirtl.fyi/commands/train)**, which trains a run into a directory under `data/runs/`, to **[`squirtl watch`](https://squirtl.fyi/commands/watch)**, which plays a recorded episode back in the emulator's window

[`CONTRIBUTING.md`](CONTRIBUTING.md) follows a change from its issue through its branch, its commits, and its pull request to the release that lists it.

## ⌨️ Quickstart

[mise](https://mise.jdx.dev) installs every tool `.mise/config.toml` pins, after [activating it in your shell](https://mise.jdx.dev/installing-mise.html):

```bash
git clone https://github.com/Jybbs/squirtl.git
mise trust squirtl
mise -C squirtl install
cd squirtl
```

*SquiRtL* ships no part of the game, so it runs on your own copy of the English Pokémon Blue ROM at `data/rom.gb`, which `.gitignore` keeps out of `git status` and a run refuses unless its SHA-1 is the one [pret/pokered](https://github.com/pret/pokered) lists. Copy your ROM there, then check the setup, train an agent, and evaluate it against random presses:

```bash
mkdir -p data
cp <rom> data/rom.gb
mise doctor project
squirtl train
squirtl evaluate data/runs/<run>
```

`squirtl train` prints the run's directory under `data/runs/` once it ends, and `squirtl evaluate` prints its measures as Markdown beside the random baseline's under the same seeds.

A release may attach the runs the **[Results](https://squirtl.fyi/results/)** section measures, each recording the cartridge at `data/rom.gb`. On a release that attaches them, `squirtl fetch` unpacks its runs under `data/runs/`, and `--release` plays or measures them in place of a run directory, fetching any run that is missing:

```bash
squirtl watch --release 0.2.0
squirtl evaluate --release 0.2.0 --agent ppo --start curriculum
```

## 🧵 Development

Worktrees share downloads through Bun’s and uv’s default caches. Each checkout keeps its own `.venv`, `node_modules`, and Vitest cache. The first site install moves a legacy `docs/node_modules` into a unique folder under `.cache/` and prints the path.

`mise tasks` lists the development commands.

| **Command** | **What It Does** |
|---|---|
| `mise test` | *Runs the test suite across every core, one worker each* |
| `mise affected` | *Runs the tests the files changed since the merge base with `main` reach, selecting by the lines each test ran in a `pytest-testmon` database recorded at that merge base, uncommitted and untracked files among them* |
| `mise coverage` | *Runs the suite under coverage, fails when the total falls below **95%**, and writes the HTML report under `.cache/coverage/html/` beside the JSON report the site serves the figure from* |
| `mise lint` | *Reports every rewrite the formatter would make and every lint finding* |
| `mise format` | *Rewrites the Python source to the house style* |
| `mise run repo:toml` | *Checks TOML syntax and formatting without rewriting files, and checks the syntax of `.mise/mise.lock`* |
| `mise serve` | *Serves the docs site under `docs/` and reloads a page as it is edited* |
| `mise write` | *Writes each file the package declares into `docs/`, the identity's JSON and the theme's sheet among them, and each cited source's footnote definition from `src/squirtl/docs/references.bib` into every Markdown file git tracks, all of which `mise vet` holds to what it writes* |
| `mise draw` | *Redraws the logo, the favicon, the navigation bar's mark, and the README's cards from the drawings that set them in the identity, then the README's preview of the front page's walks* |
| `mise lockfile` | *Verifies that every manifest holds resolution to releases at least 3 days old, that `uv.lock`, each task script's lockfile, `.mise/mise.lock`, and `bun.lock` match their manifests, that `uv audit --locked` and `bun audit` pass for the locked packages, that every pinned tool installs from `.mise/mise.lock`, that no advisory names a pinned tool beyond one `AUDIT_IGNORE` lists while `mise audit` names no fix for it and still finds it in the newest release of the pin's line, and that `mise audit` lists no pinned tool as unchecked* |
| `mise relock` | *Re-resolves every lockfile after a change to `pyproject.toml`, `.mise/config.toml`, `package.json`, or a task script's inline metadata* |
| `mise run gha:lint` | *Audits the workflows and the composite action under `.github/` through zizmor* |
| `mise vet` | *Fails on each pin, label, workflow, heading of the pull request template, and layout rule a file departs from, printing each finding as an annotation on the file and line it concerns* |
| `mise labels` | *Writes each label `.github/labels.toml` declares that GitHub lacks or carries under another color or description once you confirm it, and lists each live label the registry leaves out* |
| `mise rulesets` | *Applies the rulesets under `.github/rulesets/`, then the repository settings `.github/settings.toml` declares, once you confirm them* |
| `mise lift` | *Reports every pin lagging its newest release beside the open Dependabot alerts a lift clears, tries the lift in a scratch clone under `--try`, and writes it into every home of each pin under `--write`, leaving each pin `.mise/holds.toml` or `--hold` names where it stands, beside each pin paired with one, stopping the write with every file as it stood where another lift would move a held package, and leaving `min_version` where it stands while the running mise is older than its newest release* |
| `mise attach` | *Packs every committed run through `squirtl pack` and uploads each tar and the manifest to the draft release once you confirm it, replacing any asset already attached* |
| `mise bump` | *Moves the version to the next minor release, or to the next patch release under `mise bump patch`, in `pyproject.toml`, `uv.lock`, and `CITATION.cff`* |
| `mise skim` | *Runs the lints, the lockfile check, the type check, and the tests of the package and the site reaching the files changed since the merge base with `main`, the check run after each edit and before each commit* |
| `mise ci` | *Runs the lockfile check, the workflow audit, the repository audit, the formatter's check, the suite under coverage and its combined report, the check for unused snapshots, and every check of the docs site in one sweep* |

## 🎒 Results

<!-- results -->

**[Against Random Presses](https://squirtl.fyi/results/comparison)** measures each agent under the same 5 seeds, where PPO reaches `EVENT_GOT_STARTER` in every evaluation episode from the bedroom and in 100% [98, 100] along the curriculum, DQN in no evaluation episode from the bedroom, PQN in no evaluation episode from the bedroom and along the curriculum, and random presses in 21% [14, 31].

<!-- /results -->

## ©️ Attribution

*SquiRtL* began as a project for Northeastern University's CS5800 Algorithms course.
