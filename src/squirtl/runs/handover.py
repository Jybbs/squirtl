"""
Defines the records a resumed run continues from:

- `Handover`, what a training run takes over from the stopped run it
  continues, and `SearchHandover`, what a search takes over
- `Moments`, `Slot`, and `VectorCheckpoint`, everything a training run
  continues from where it trains PQN or PPO, its `Curriculum` included

It also defines `Tally`, the sums of the measures each environment's episode
averages, which `Trainer` keeps as it trains.
"""

from numpy    import int64, zeros
from pydantic import NonNegativeInt, ValidationError
from typing   import Self

from squirtl.agent.checkpoint    import Checkpoint, RolloutCheckpoint
from squirtl.agent.schemas       import Measures
from squirtl.emulator.schemas    import Record
from squirtl.environment.schemas import Pace, Recording
from squirtl.evaluation.schemas  import Evaluation, EvaluationProtocol
from squirtl.runs.curriculum     import Syllabus
from squirtl.runs.schemas        import Run
from squirtl.search.checkpoint   import SearchCheckpoint


class Handover(Record):
    """
    What a resumed training run takes over from the stopped run it
    continues, read whole before the new run writes anything, so a resume
    refused for any of it leaves no directory behind.
    """

    baselines: dict[EvaluationProtocol | None, Evaluation]
    """
    The random baseline for each protocol, including older untagged runs.
    """

    checkpoint: Checkpoint
    """
    The stopped run's last checkpoint, which the run restores.
    """

    episodes: list[str]
    """
    The line of each episode written before the checkpoint, as the stopped
    run's `episodes` holds it.
    """

    evaluations: list[Evaluation]
    """
    Each evaluation of the agent at the checkpoint's step or before it.
    """

    previous: Run
    """
    The stopped run, whose console digest each environment must match.
    """

    @property
    def evaluated(self) -> int:
        """
        Counts a checkpoint as evaluated only with the matching weights and
        baseline. Earlier steps still count toward their own intervals.
        """
        protocol = self.previous.protocol
        if protocol not in self.baselines:
            return 0

        digest = self.checkpoint.digest
        return max(
            (
                row.step for row in self.evaluations
                if row.protocol == protocol and (
                    row.step < self.checkpoint.step or row.model_digest == digest
                )
            ),
            default = 0
        )

    @property
    def name(self) -> str:
        """
        Reads the name the new run records under `resumes`.
        """
        return self.previous.name

    def write(self, run: Run):
        """
        Writes into `run` what the handover carries over, each episode's
        line as the stopped run wrote it, each evaluation, and the random
        baseline's where it played one.
        """
        run.carry(self.episodes, run.episodes)
        with run.locked():
            for baseline in self.baselines.values():
                run.save_baseline(baseline)

            run.append(run.evaluations, *self.evaluations)


class Moments(Record):
    """
    The statistics `NormalizeReward` keeps of the discounted returns, by the
    square root of whose variance it divides each reward.
    """

    count: float
    """
    The count of returns, which starts from a small positive value.
    """

    mean: float
    """
    The returns' running mean.
    """

    var: float
    """
    The returns' running variance.
    """


class SearchHandover(Record):
    """
    What a resumed search takes over from the stopped search it continues,
    read whole before the new run writes anything, so a resume refused for
    any of it leaves no directory behind.
    """

    checkpoint: SearchCheckpoint | None
    """
    The last checkpoint, absent only where the search won before writing one.
    """

    iterations: list[str]
    """
    The line of each iteration the checkpoint holds, as the stopped search's
    `iterations` holds it.
    """

    previous: Run
    """
    The stopped search, whose console digest each environment must match.
    """

    recovering: bool
    """
    Whether the episode, the saved winner, or the checkpoint already records
    a win.
    """

    @property
    def name(self) -> str:
        """
        Reads the name the new run records under `resumes`.
        """
        return self.previous.name

    @classmethod
    def from_run(cls, previous: Run) -> Self:
        """
        Reads what `previous` recorded up to its last checkpoint.

        Raises:
            FileNotFoundError: Where neither a checkpoint, a saved winner,
                               nor a demonstration reached disk.
            ValueError: Where `previous` is a training run, its checkpoint
                        is damaged or holds no `since` in a tally, its saved
                        winner is damaged and no episode reached disk, the
                        run finished with its demonstration or exhausted
                        its steps, or its iterations end short of it, as
                        `Run.first` raises.
        """
        if not previous.searches:
            raise ValueError(
                f"{previous.directory} holds a training run, which `squirtl train "
                f"--resume` continues"
            )

        if previous.shortens:
            raise ValueError(f"{previous.episodes} holds no search winner")

        episode = previous.search_winner
        # `winning` parses `winner`, so it is read only where no episode reached disk.
        saved = episode is not None or previous.winning is not None
        if saved and not previous.checkpoint.exists():
            return cls(
                checkpoint = None,
                iterations = [],
                previous   = previous,
                recovering = True
            )

        try:
            checkpoint = SearchCheckpoint.from_path(previous.checkpoint)
        except ValidationError as error:
            if not any(
                detail["type"] == "missing" and detail["loc"][-1] == "since"
                for detail in error.errors()
            ):
                raise

            raise ValueError(
                f"{previous.checkpoint} was written before searches counted squares "
                f"since the newest flag, so an unfinished search resumes at revision "
                f"{previous.revision.commit}"
            ) from None

        frontier = checkpoint.frontier
        events   = frontier.winner.snapshot.tally.events
        won      = previous.settings.environment.goal in events

        if (
            (won and episode)
            or (not (won or saved) and frontier.presses >= previous.settings.steps)
        ):
            raise ValueError(
                f"{previous.checkpoint} already holds the search's end, at press "
                f"{frontier.presses:,}"
            )

        return cls(
            checkpoint = checkpoint,
            iterations = previous.first(frontier.iterations, previous.iterations),
            previous   = previous,
            recovering = won or saved
        )


class Slot(Record):
    """
    One environment of a run of PQN or PPO as a checkpoint leaves it, in the
    middle of an episode.
    """

    count: int
    """
    The updates taken while the episode played.
    """

    generator: dict[str, object]
    """
    The state of the generator the environment's next reset draws its
    `timer_div` from.
    """

    recording: Recording
    """
    The episode the environment is playing, unfinished, which a resumed run
    plays back through the environment's wrappers.
    """

    returned: float
    """
    The discounted return `NormalizeReward` keeps for the episode.
    """

    totals: list[float]
    """
    The sum of each measure of the updates taken while the episode played.
    """


class Tally:
    """
    The sums of the measures of the updates taken while each environment's
    episode played, beside the count of those updates, which an episode's
    record averages once it ends.
    """

    def __init__(self, environments: int, measures: type[Measures]):
        """
        Starts every environment's sums at 0 for the fields of `measures`.
        """
        self.counts   = zeros(environments, int64)
        self.measures = measures
        self.totals   = zeros((environments, len(measures.model_fields)))

    def add(self, update: Measures):
        """
        Adds the measures of `update` to every environment's sums.
        """
        self.counts += 1
        self.totals += update.totals

    def take(self, slot: int) -> Measures | None:
        """
        Averages the sums of the environment at `slot` and starts them again
        at 0, as its episode ends.

        Returns:
            Each measure averaged over the updates taken while the episode
            played, or `None` where none was.
        """
        count, totals     = self.counts[slot].item(), self.totals[slot].tolist()
        self.counts[slot] = 0
        self.totals[slot] = 0

        return self.measures.averaged(count, totals) if count else None


class VectorCheckpoint(RolloutCheckpoint):
    """
    Everything a resumed run of PQN or PPO continues training from, the
    environments' side beside the agent's.
    """

    episodes: NonNegativeInt
    """
    The count of episodes the run had written to its `episodes`.
    """

    moments: Moments
    """
    The statistics `NormalizeReward` scales each reward by.
    """

    slots: list[Slot]
    """
    Each environment, in the order the run steps them.
    """

    pace: Pace = Pace()
    """
    The moving average of the lengths of the bedroom episodes that reached
    the goal, which limits each later bedroom episode.
    """

    syllabus: Syllabus | None = None
    """
    The curriculum moving each start along the demonstration, or `None`
    where the run follows none.
    """

    @property
    def contents(self) -> dict[str, object]:
        """
        Gathers every field as `Checkpoint.contents` does, the moments,
        the pace, each slot, and the syllabus as plain values, which
        `torch.load` reads under `weights_only=True`.
        """
        return super().contents | self.model_dump(
            include = {"moments", "pace", "slots", "syllabus"}
        )
