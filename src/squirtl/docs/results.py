"""
Defines `Results`, the measured runs the site's Results section draws, read
from the run directories committed under `docs/runs/`, which `squirtl write
docs` writes into the site as JSON and spells as the README's sentence on
them, beside `Stop`, the truncated episodes of an evaluation that ended in
one state, `Trained`, one of those runs, `Comparison`, the runs of one agent
set against their baselines, `WindowRun` and `WindowComparison`, the PPO
runs set side by side across bedroom, moving-window, and held-window starts,
and `ReleaseSettings`, which names the run among them a release plays.

It also defines `addresses`, which reads the addresses the package metadata
names, `default_curriculum` and `holds_windows`, which tell whether a run's
curriculum keeps its defaults or holds windows in place, and `validated`,
which reads and checks a committed training run.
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
from squirtl.runs.settings       import CurriculumSettings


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


class WindowRun(Record):
    """
    One PPO run compared across window rules, naming its directory under
    `docs/runs/`, its seed, and the step of the first evaluation in which
    at least 29 of 30 sampled episodes reached its goal, or `None` where
    none did.
    """

    first_reached: int | None
    """
    The step of the first evaluation in which at least 29 of 30 sampled
    episodes reached the run's goal, or `None` where none did.
    """

    name: str
    """
    The run's name, the folder under `docs/runs/` holding it.
    """

    seed: int
    """
    The seed the run's random draws derive from.
    """

    @classmethod
    def of(cls, evaluations: Iterable[Evaluation], run: Run) -> Self:
        """
        Reads the first evaluation of `evaluations` in which at least 29 of
        30 sampled episodes reached `run`'s goal.
        """
        first_reached = next(
            (
                evaluation.step
                for evaluation in evaluations
                if sum(outcome.terminated for outcome in evaluation.outcomes) * 30
                >= 29 * len(evaluation.outcomes)
            ),
            None
        )

        return cls(
            first_reached = first_reached,
            name          = run.name,
            seed          = run.settings.seed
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

    scores: tuple[Score, ...]
    """
    The agent's scores in step order, from the evaluations whose protocol, or
    lack of one, the run holds a baseline for. An evaluation naming a protocol
    replaces one recorded before protocols at the same step.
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

    @classmethod
    def read(cls, directory: Path) -> Self | None:
        """
        Reads what the run `directory` holds measured, or `None` where
        it searched rather than trained an agent or changed a curriculum
        setting outside `demonstration`, validating the run's files first
        through `validated`.

        Raises:
            FileNotFoundError: Where `directory` holds no record.
            ValidationError: Where the record holds no run.
            ValueError: Where `validated` refuses the run.
        """
        if (checked := validated(directory)) is None:
            return None

        run, evaluations, baseline = checked

        if not default_curriculum(run.settings.curriculum):
            return None

        return cls.of(
            run,
            baseline = Score.of(baseline),
            goal     = run.settings.environment.goal,
            scores   = tuple(map(Score.of, evaluations)),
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
    Every training run committed under `docs/runs/` at the default
    curriculum settings, leaving out each search, beside the comparison of
    each agent's runs against the random baseline.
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
        Reads every run directory `folder` holds that trained an agent at
        the default curriculum settings, none where it is missing, each
        through `Trained.read`.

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


class WindowComparison(Record):
    """
    The PPO runs committed under `docs/runs/` that compare holding each
    curriculum window in place against moving it forward and starting from
    the bedroom, each group ordered by seed and then name.
    """

    bedroom: tuple[WindowRun, ...]
    """
    The default PPO runs started in Blue's bedroom.
    """

    held: tuple[WindowRun, ...]
    """
    The PPO runs along the curriculum holding each window in place where it
    would move forward.
    """

    moving: tuple[WindowRun, ...]
    """
    The default PPO runs along the curriculum moving each window forward
    where fewer than 20% of its recent episodes succeed.
    """

    @classmethod
    def read(cls, folder: Path = Results.folder) -> Self:
        """
        Reads every PPO run under `folder` that trained from the bedroom
        at default curriculum settings, along the curriculum at default
        settings, or along the curriculum holding its windows in place,
        leaving out every search, other agent, and other curriculum setting.

        Raises:
            ValueError: Where the PPO runs end their episodes at more than
                        one goal, where two of one window rule share a seed,
                        or where `validated` refuses a run.
        """
        bedroom : list[WindowRun] = []
        goals   : list[Flag]      = []
        held    : list[WindowRun] = []
        moving  : list[WindowRun] = []

        for directory in Results.directories(folder):
            if (checked := validated(directory)) is None:
                continue

            run, evaluations, _ = checked

            if run.settings.agent.algorithm is not Algorithm.PPO:
                continue

            curriculum = run.settings.curriculum

            if default_curriculum(curriculum):
                target = moving if curriculum.demonstration is not None else bedroom
            elif holds_windows(curriculum):
                target = held
            else:
                continue

            goals.append(run.settings.environment.goal)
            target.append(WindowRun.of(evaluations, run))

        Event.check_shared(goals, f"the PPO runs under {folder}")
        for group in (bedroom, held, moving):
            if len({run.seed for run in group}) < len(group):
                raise ValueError(
                    f"two PPO runs under {folder} share a seed and a window rule"
                )

        order = attrgetter("seed", "name")

        return cls(
            bedroom = tuple(sorted(bedroom, key=order)),
            held    = tuple(sorted(held, key=order)),
            moving  = tuple(sorted(moving, key=order))
        )


def addresses() -> dict[str, str]:
    """
    Reads each address the package metadata's `Project-URL` entries name,
    under its label, such as `Homepage` and `Repository`.
    """
    return dict(
        entry.split(", ") for entry in metadata("squirtl").get_all("Project-URL")
    )


def default_curriculum(curriculum: CurriculumSettings) -> bool:
    """
    Tells whether `curriculum` keeps every setting of `CurriculumSettings`
    at its default outside `demonstration`.
    """
    return curriculum.model_copy(update={"demonstration": None}) == CurriculumSettings()


def holds_windows(curriculum: CurriculumSettings) -> bool:
    """
    Tells whether `curriculum` follows a demonstration at every default
    setting outside `forward` and holds each window in place where it would
    move forward, since even its largest draw rounds to no step.
    """
    return (
        curriculum.demonstration is not None
        and curriculum.model_copy(
            update = {
                "demonstration" : None,
                "forward"       : CurriculumSettings().forward
            }
        ) == CurriculumSettings()
        and round(curriculum.forward[1] * curriculum.window) == 0
    )


def spelled(comparisons: Sequence[Comparison]) -> str:
    """
    Spells the share of one agent's `comparisons` from each start, once
    before every start where each holds the same share.
    """
    if len(phrases := {each.reached.share for each in comparisons}) == 1:
        return f"{phrases.pop()} {' and '.join(each.start for each in comparisons)}"

    return " and ".join(f"{each.reached.share} {each.start}" for each in comparisons)


def validated(directory: Path) -> tuple[Run, tuple[Evaluation, ...], Evaluation] | None:
    """
    Reads the run `directory` holds beside its evaluations and its random
    baseline, or `None` where it searched rather than trained an agent. The
    evaluations come in step order from those whose protocol, or lack of
    one, the run holds a baseline for, one naming a protocol replacing one
    recorded before protocols at the same step, and the baseline is the one
    of the last evaluation's protocol.

    Raises:
        FileNotFoundError: Where `directory` holds no record.
        ValidationError: Where the record holds no run.
        ValueError: Where the run read a cartridge other than the default
                    path or followed a demonstration at an absolute path,
                    either of which would carry a local path into the
                    checkout, holds no evaluation of the agent or of the
                    random baseline, or holds an evaluation whose episodes
                    at the most likely action do not match its agent,
                    present for the deep Q-network or PQN or missing for
                    PPO.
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

    paired = [row for row in run.evaluated_by() if row.protocol in baselines]
    tagged = {row.step for row in paired if row.protocol}

    evaluations = tuple(
        sorted(
            (row for row in paired if row.protocol or row.step not in tagged),
            key = attrgetter("step")
        )
    )
    if not evaluations:
        raise ValueError(f"{run.directory} holds no evaluation")

    if any(
        (evaluation.argmax is None) is run.settings.agent.algorithm.sampled
        for evaluation in evaluations
    ):
        raise ValueError(
            f"{run.directory} holds an evaluation of "
            f"{run.settings.agent.algorithm.name} whose episodes at the most "
            "likely action do not match its agent"
        )

    return run, evaluations, baselines[evaluations[-1].protocol]
