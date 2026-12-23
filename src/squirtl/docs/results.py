"""
Defines `Results`, the measured runs the site's Results section draws, read
from the run directories committed under `docs/runs/`, which `squirtl write
docs` writes into the site as JSON and spells as the README's sentence on
them, beside `Stop`, the truncated episodes of an evaluation that ended in
one state, `Trained`, one of those runs, `Comparison`, the runs of one agent
set against their baselines, and `ReleaseSettings`, which names the run
among them a release plays.

It also defines `addresses`, which reads the addresses the package metadata
names.
"""

from collections.abc    import Container, Iterable, Sequence
from importlib.metadata import metadata
from itertools          import groupby
from numpy              import array
from numpy.random       import default_rng
from operator           import attrgetter
from pathlib            import Path
from typing             import ClassVar, Self

from squirtl.agent.schemas       import Algorithm
from squirtl.emulator.schemas    import EmulatorSettings, Record
from squirtl.environment.schemas import Outcome
from squirtl.evaluation.report   import Estimate
from squirtl.evaluation.schemas  import Evaluation
from squirtl.reward.schemas      import Event, Flag
from squirtl.runs.schemas        import Run, RunListing


class ReleaseSettings(Record):
    """
    The settings `squirtl pack` writes a release's runs under, the runs
    committed under `Results.folder`.
    """

    recommended_run: str = "20261114T203814.788303Z"
    """
    The name of the run a release plays where no selection names one.
    """

    def check_recommends(self, names: Container[str]):
        """
        Refuses a `recommended_run` naming none of `names`, the names of the
        trained runs.

        Raises:
            ValueError: Where none bears that name.
        """
        if self.recommended_run not in names:
            raise ValueError(
                f"The recommended run {self.recommended_run} is no trained run"
            )


class Score(Record):
    """
    What one evaluation measured, the share of its episodes reaching the
    run's goal and their mean return, beside the share reaching it at PPO's
    most likely action, at the step of the run it read.
    """

    argmax: float | None
    """
    The share of the same episodes reaching the run's goal where PPO took
    its most likely action at every step, or `None` for the deep Q-network,
    PQN, and the random baseline.
    """

    reached: float
    """
    The share of the episodes reaching the run's goal.
    """

    reward: float
    """
    The episodes' mean return.
    """

    step: int | None
    """
    The steps the agent had taken, or `None` for the random baseline.
    """

    @classmethod
    def of(cls, evaluation: Evaluation) -> Self:
        """
        Reads the score of `evaluation`.
        """
        return cls(
            argmax  = None if (greedy := evaluation.greedy) is None else greedy.reached,
            reached = evaluation.reached,
            reward  = evaluation.reward,
            step    = evaluation.step
        )


class Stop(Record):
    """
    The truncated episodes of one evaluation that ended alike, in the same
    map and scene with the same flag last set, each field `None` where the
    episodes' outcomes recorded no ending or no flag.
    """

    count: int
    """
    The episodes that ended so.
    """

    flag: Flag | None
    """
    The flag whose first setting came last in each episode, or `None` where
    none set one.
    """

    ignoring: int
    """
    The episodes among them that ended while the game ignored the joypad.
    """

    map: int | None
    """
    The map the player stood on, as `wCurMap` holds it.
    """

    scene: int | None
    """
    The scene the map played, as `Finale.scene` reads it.
    """

    @classmethod
    def of(cls, outcomes: Iterable[Outcome]) -> tuple[Self, ...]:
        """
        Groups the truncated episodes among `outcomes` by their last flag,
        map, and scene, the largest group first.
        """
        tally: dict[tuple[Flag | None, int | None, int | None], list[int]] = {}

        for outcome in outcomes:
            if outcome.terminated:
                continue

            ending = outcome.ending
            counts = tally.setdefault(
                (
                    outcome.last_flag,
                    ending and ending.position.map,
                    ending and ending.scene
                ),
                [0, 0]
            )
            counts[0] += 1
            counts[1] += bool(ending and ending.ignoring)

        return tuple(
            cls(
                count    = count,
                flag     = flag,
                ignoring = ignoring,
                map      = map,
                scene    = scene
            )
            for (flag, map, scene), (count, ignoring) in sorted(
                tally.items(),
                key = lambda item: (
                    -item[1][0],
                    *(-1 if key is None else key for key in item[0])
                )
            )
        )


class Trained(RunListing):
    """
    One run the Results section draws, the agent's score at each of its
    evaluations beside the random baseline's under the same seeds, its name
    the folder under `docs/runs/` holding it.
    """

    baseline: Score
    """
    The random baseline's score under the run's evaluation seeds.
    """

    goal: Flag
    """
    The flag whose first setting ended the run's episodes.
    """

    planned: int
    """
    The environment steps the run's settings planned to take.
    """

    scores: tuple[Score, ...]
    """
    The agent's scores in step order, from the evaluations whose protocol, or
    lack of one, the run holds a baseline for. An evaluation naming a protocol
    replaces one recorded before protocols at the same step.
    """

    step: int
    """
    The environment step of the run's last evaluation.
    """

    stops: tuple[Stop, ...] = ()
    """
    The truncated episodes of the agent's last evaluation, grouped by the
    state they ended in, none for a run whose last evaluation holds no
    truncated episode.
    """

    @property
    def last(self) -> Score:
        """
        Picks the agent's score at the run's last evaluation.
        """
        return self.scores[-1]

    @property
    def short(self) -> bool:
        """
        Tells whether the run's last evaluation fell short of the steps its
        settings planned.
        """
        return self.step < self.planned

    @classmethod
    def read(cls, directory: Path) -> Self | None:
        """
        Reads what the run `directory` holds measured, or `None` where it
        searched rather than trained an agent.

        Raises:
            FileNotFoundError: Where `directory` holds no record.
            ValidationError: Where the record holds no run.
            ValueError: Where the run read a cartridge other than the
                        default path or followed a demonstration at an
                        absolute path, either of which would carry a local
                        path into the checkout, holds no evaluation of the
                        agent or of the random baseline, holds an evaluation
                        without a step, or holds an evaluation whose
                        episodes at the most likely action do not match
                        its agent, present for the deep Q-network or PQN or
                        missing for PPO.
        """
        if (run := Run.read(directory)).searches:
            return None

        if run.settings.emulator.cartridge != EmulatorSettings().cartridge:
            raise ValueError(
                f"{run.directory} read the cartridge {run.settings.emulator.cartridge}"
            )

        if (
            (demonstration := run.settings.curriculum.demonstration)
            and demonstration.is_absolute()
        ):
            raise ValueError(
                f"{run.directory} followed the demonstration {demonstration}"
            )

        if not (baselines := run.baselines):
            raise ValueError(f"{run.directory} holds no baseline")

        if any(row.step is None for row in run.evaluated):
            raise ValueError(f"{run.directory} holds an evaluation without a step")

        paired = [row for row in run.evaluated_by() if row.protocol in baselines]
        tagged = {row.step for row in paired if row.protocol}

        evaluations = sorted(
            (row for row in paired if row.protocol or row.step not in tagged),
            key = attrgetter("step")
        )
        if not evaluations:
            raise ValueError(f"{run.directory} holds no evaluation")

        scores = tuple(map(Score.of, evaluations))

        if any(
            (score.argmax is None) is run.settings.agent.algorithm.sampled
            for score in scores
        ):
            raise ValueError(
                f"{run.directory} holds an evaluation of "
                f"{run.settings.agent.algorithm.name} whose episodes at the most "
                "likely action do not match its agent"
            )

        return cls.of(
            run,
            baseline = Score.of(baselines[evaluations[-1].protocol]),
            goal     = run.settings.environment.goal,
            planned  = run.settings.steps,
            scores   = scores,
            step     = scores[-1].step,
            stops    = Stop.of(evaluations[-1].outcomes)
        )

    @classmethod
    def seeded(cls, runs: Iterable[Self]) -> tuple[Self, ...]:
        """
        Orders `runs` by seed, so every estimate over them, and the
        generator drawing its resamples, holds whatever order the runs'
        names list in.
        """
        return tuple(sorted(runs, key=attrgetter("seed")))


class Comparison(Record):
    """
    The runs of one agent, trained with or without the curriculum, set
    against the random baseline under the same seeds at each run's last
    evaluation.
    """

    agent: Algorithm
    """
    The agent the runs trained.
    """

    baseline: Estimate
    """
    The interquartile mean across the runs of the baseline's share reaching
    their goal.
    """

    beats: Estimate
    """
    The probability that a run of the agent beats a run of the baseline on
    mean return.
    """

    bedroom: Estimate | None
    """
    The probability that a run trained along the curriculum beats a run of
    the same agent trained from the bedroom on mean return, or `None` for
    runs trained from the bedroom or an agent with none.
    """

    curriculum: bool
    """
    Whether the runs started their training episodes along a demonstration.
    """

    reached: Estimate
    """
    The interquartile mean across the runs of the agent's share reaching
    their goal.
    """

    @property
    def start(self) -> str:
        """
        Names where the runs started their training episodes.
        """
        return "along the curriculum" if self.curriculum else "from the bedroom"

    @classmethod
    def across(cls, runs: Iterable[Trained], bedroom: Iterable[Trained] = ()) -> Self:
        """
        Compares `runs`, all of one agent and one curriculum, against their
        baselines and, where they trained along the curriculum, against the
        same agent's runs from the `bedroom`, each interval over resamples
        drawn from the runs' seeds, each sample ordered by seed.
        """
        runs      = Trained.seeded(runs)
        bedroom   = Trained.seeded(bedroom)
        generator = default_rng([run.seed for run in runs])
        rewards   = array([run.last.reward for run in runs])

        return cls(
            agent    = runs[0].agent,
            baseline = Estimate.interquartile(
                array([run.baseline.reached for run in runs]),
                generator = generator
            ),
            bedroom = Estimate.improvement(
                rewards,
                array([run.last.reward for run in bedroom]),
                generator = generator
            ) if runs[0].curriculum and bedroom else None,
            beats = Estimate.improvement(
                rewards,
                array([run.baseline.reward for run in runs]),
                generator = generator
            ),
            curriculum = runs[0].curriculum,
            reached    = Estimate.interquartile(
                array([run.last.reached for run in runs]),
                generator = generator
            )
        )


class Results(Record):
    """
    Every training run committed under `docs/runs/`, leaving out each
    search, beside the comparison of each agent's runs against the random
    baseline.
    """

    folder: ClassVar[Path] = Path("docs/runs")

    comparisons: tuple[Comparison, ...]
    """
    One comparison for each agent and curriculum the runs train, in the
    order of the agent's name and then without the curriculum before with
    it.
    """

    random: Estimate | None
    """
    The interquartile mean across the runs' seeds of the baseline's share
    reaching their goal, each seed once, or `None` where no run is committed.
    """

    runs: tuple[Trained, ...]
    """
    Each run, in the order of its name.
    """

    @property
    def shortfall(self) -> str:
        """
        Spells the sentence the Against Random Presses page sets on the
        committed runs' steps, naming each lane whose runs last evaluated
        short of the steps their settings planned and at how many steps, and
        stating that its verdict against random presses therefore does not
        compare with the other lanes' at an equal number of steps.
        """
        if not self.runs:
            return "No training run is committed yet."

        clauses = []

        for comparison in self.comparisons:
            members = [
                run for run in self.runs
                if (run.agent, run.curriculum) == (
                    comparison.agent, comparison.curriculum
                )
            ]

            if not (short := [run for run in members if run.short]):
                continue

            evaluated = step_span([run.step for run in short])
            planned   = planned_steps([run.planned for run in short])
            lane      = f"the {comparison.agent.name} lane {comparison.start}"

            if len(short) == len(members):
                clauses.append(
                    f"{lane} last evaluates {evaluated} rather than the {planned} "
                    "planned"
                )
            else:
                clauses.append(
                    f"{len(short)} of {len(members)} runs in {lane} stop short, "
                    f"last evaluating {evaluated} rather than the {planned} planned"
                )

        if not clauses:
            return (
                "Every lane's runs reached the steps they planned before their "
                "last evaluation."
            )

        if len(clauses) == 1:
            clause = clauses[0]

            return (
                f"{clause[0].upper()}{clause[1:]}, so its verdict against random "
                "presses does not compare with the other lanes' at an equal number "
                "of steps."
            )

        joined = (
            f"{', '.join(clauses[:-1])}, and {clauses[-1]}"
            if len(clauses) > 2
            else f"{clauses[0]} and {clauses[1]}"
        )

        return (
            f"{joined[0].upper()}{joined[1:]}. Their verdicts against random "
            "presses therefore do not compare with the other lanes' at an equal "
            "number of steps."
        )

    @property
    def summary(self) -> str:
        """
        Spells the sentence the README opens its results on, each agent's
        share reaching the runs' goal from each start, the agents reaching
        more first and those sharing a phrase joined, beside random presses'
        share, or a sentence naming no share where no run is committed.
        """
        if self.random is None:
            return "measures each agent under the same seeds."

        agents = sorted(
            (
                tuple(members)
                for _, members in groupby(self.comparisons, key=attrgetter("agent"))
            ),
            key     = lambda members: max(member.reached.value for member in members),
            reverse = True
        )
        clauses: dict[str, list[str]] = {}

        for members in agents:
            clauses.setdefault(spelled(members), []).append(members[0].agent.name)

        (first, names), *rest = clauses.items()
        seeds                 = len({run.seed for run in self.runs})
        verb = "reach" if len(names) > 1 else "reaches"
        head = f"{' and '.join(names)} {verb} `{self.runs[0].goal.name}` {first}"

        return (
            f"measures each agent under the same {seeds} "
                f"{'seed' if seeds == 1 else 'seeds'}, where {head}, "
            + "".join(f"{' and '.join(names)} {text}, " for text, names in rest)
            + f"and random presses {self.random.share}."
        )

    @staticmethod
    def directories(folder: Path = folder) -> list[Path]:
        """
        Lists each directory `folder` holds in the order of its name, none
        where it is missing.
        """
        return sorted(folder.iterdir()) if folder.is_dir() else []

    @classmethod
    def read(cls, folder: Path = folder) -> Self:
        """
        Reads every run directory `folder` holds that trained an agent, none
        where it is missing, each through `Trained.read`.

        Raises:
            ValueError: Where the runs end their episodes at more than one
                        goal, whose shares no comparison sets side by side.
        """
        runs = tuple(filter(None, map(Trained.read, cls.directories(folder))))
        Event.check_shared((run.goal for run in runs), f"the runs under {folder}")

        baselines = {run.seed: run.baseline.reached for run in Trained.seeded(runs)}
        group     = attrgetter("agent", "curriculum")
        groups    = {
            key: tuple(members)
            for key, members in groupby(sorted(runs, key=group), key=group)
        }

        return cls(
            comparisons = tuple(
                Comparison.across(members, groups.get((agent, False), ()))
                for (agent, _), members in groups.items()
            ),
            random = Estimate.interquartile(
                array(list(baselines.values())),
                generator = default_rng(list(baselines))
            ) if runs else None,
            runs = runs
        )


def addresses() -> dict[str, str]:
    """
    Reads each address the package metadata's `Project-URL` entries name,
    under its label, such as `Homepage` and `Repository`.
    """
    return dict(
        entry.split(", ") for entry in metadata("squirtl").get_all("Project-URL")
    )


def planned_steps(steps: Sequence[int]) -> str:
    """
    Formats the planned step counts of a lane's short runs, once where every
    run planned the same count and as a range otherwise.
    """
    low, high = min(steps), max(steps)

    return f"{low:,}" if low == high else f"{low:,} to {high:,}"


def step_span(steps: Sequence[int]) -> str:
    """
    Formats the steps at which a lane's runs last evaluated, as one count
    where they agree and as a range otherwise.
    """
    low, high = min(steps), max(steps)

    return (
        f"at {low:,} steps"
        if low == high
        else f"between {low:,} and {high:,} steps"
    )


def spelled(comparisons: Sequence[Comparison]) -> str:
    """
    Spells the share of one agent's `comparisons` from each start, once
    before every start where each holds the same share.
    """
    if len(phrases := {each.reached.share for each in comparisons}) == 1:
        return f"{phrases.pop()} {' and '.join(each.start for each in comparisons)}"

    return " and ".join(f"{each.reached.share} {each.start}" for each in comparisons)
