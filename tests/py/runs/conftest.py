"""
Defines the fixtures the tests of `squirtl.runs` request, meaning the
stand-in records a test reading no clone builds on, the record of one
episode, a writer of a run's episodes, a run holding a demonstration, alone
or paired with a second, the settings of a short run beside factories of
trainers starting one, their environments stepping in the process running
the test unless a case requests their workers forking from a forkserver that
preloads the environment's modules, a reader of each run that never stopped,
played once a session, a factory of searchers on the fake game of `game`
beside one on real worker processes, and the messages loguru logs during
a test.
"""

from collections.abc import Callable, Hashable, Iterator, Mapping
from common.records  import idled
from common.runs     import Played, Unbroken
from common.search   import PoolStandIn, finish, stop_at_thirty
from contextlib      import ExitStack
from datetime        import UTC, datetime, timedelta
from itertools       import count
from loguru          import logger
from multiprocessing import get_context
from pathlib         import Path
from pytest          import MonkeyPatch, TempPathFactory, fixture
from shutil          import copytree

from squirtl.agent.schemas       import AgentSettings, Algorithm
from squirtl.emulator.schemas    import Cartridge
from squirtl.environment.schemas import EnvironmentSettings, Recording
from squirtl.reward.schemas      import Term
from squirtl.runs.handover       import SearchHandover
from squirtl.runs.schemas        import Episode, Revision, Run
from squirtl.runs.searcher       import Searcher
from squirtl.runs.settings       import RunSettings
from squirtl.runs.trainer        import Trainer
from squirtl.search.schemas      import SearchSettings


@fixture
def revision() -> Revision:
    """
    Builds the revision of a clean tree at commit `0`, with `0` as the
    digest of its lockfile, for a test that reads no clone.
    """
    return Revision(commit="0", dirty=False, lockfile="0")


@fixture
def run(revision: Revision) -> Run:
    """
    Builds a run of the default settings at `revision`, started at midnight
    UTC on 4 October 2026 from a state of digest `0`, for a test that writes
    no directory.
    """
    return Run(
        digest   = "0",
        revision = revision,
        settings = RunSettings(),
        started  = datetime(2026, 10, 4, tzinfo=UTC)
    )


@fixture
def demonstrated(clone: Path) -> Path:
    """
    Starts a run in `clone` at midnight UTC on 3 October 2026, before every
    run `trainer` starts, whose one episode reaches the starter of the
    cartridge `timed` writes after 13 idle presses at a `timer_div` of 0,
    each advancing 64 frames.

    Returns:
        The run's directory.
    """
    run = Run.start("0", RunSettings(), datetime(2026, 10, 3, tzinfo=UTC))
    run.append(run.episodes, idled())

    return run.directory


@fixture
def paired(demonstrated: Path) -> tuple[Path, Path]:
    """
    Starts a second run at midnight UTC on 2 October 2026, whose one episode
    reaches the starter after the 13 presses of `idled`, each the button
    at index 1.

    Returns:
        The directory of `demonstrated` and then of the second run.
    """
    run = Run.start("0", RunSettings(), datetime(2026, 10, 2, tzinfo=UTC))
    run.append(
        run.episodes,
        idled().model_copy(
            update = {"recording": Recording(presses=bytes([1]) * 13, timer_div=0)}
        )
    )

    return demonstrated, run.directory


@fixture
def episode() -> Episode:
    """
    Builds the record of a truncated three-step episode that earned a
    novelty twice, with no update, from a reset at a `timer_div` of 9.
    """
    return Episode(
        epsilon    = 1.0,
        length     = 3,
        positions  = 3,
        recording  = Recording(presses=bytes([1, 4, 4]), timer_div=9),
        reward     = 0.125,
        seconds    = 0.5,
        shares     = {Term.GOAL: 0.0, Term.MILESTONE: 0.0, Term.NOVELTY: 0.125},
        terminated = False,
        update     = None
    )


@fixture
def short(clone: Path, rom: Path) -> RunSettings:
    """
    Builds the settings of a 20-step run in `clone` on the CPU, reading
    the cartridge `rom` writes, its episodes truncated after 6 steps, a
    checkpoint at the first episode end reaching each multiple of 10 steps,
    and an update every fourth step from step 8 on, drawing 8 transitions
    from 64 slots.
    """
    return RunSettings(
        agent = AgentSettings(
            batch_size   = 8,
            capacity     = 64,
            device       = "cpu",
            warmup_steps = 8
        ),
        checkpoint_steps = 10,
        environment      = EnvironmentSettings(max_episode_steps=6),
        steps            = 20
    )


def pytest_configure():
    """
    Names the modules the forkserver imports once as it starts, the
    environment's own beside the packages it builds on, before forking each
    worker of a rollout trainer from itself.
    """
    get_context("forkserver").set_forkserver_preload(
        [
            "gymnasium", "numpy", "pyboy",
            "squirtl.environment.overworld", "squirtl.environment.workers"
        ],
        on_error = "fail"
    )


@fixture
def trainer(
    cartridge  : Cartridge,
    in_process : None,
    short      : RunSettings
) -> Callable[..., Trainer]:
    """
    Builds a factory starting a run of `short`, any keyword a field of
    `RunSettings` to set in its place, and returning a trainer of that run
    on `cartridge`, each run started a second after the one before unless
    `started` names its instant. The environments of a rollout trainer and
    of each evaluation step one after the other in the process running the
    test, as `in_process` makes them.
    """
    seconds = count()

    def build(
        resumes   : Run | None      = None,
        *,
        cartridge : Cartridge       = cartridge,
        started   : datetime | None = None,
        **fields  : object
    ) -> Trainer:
        """
        Builds the trainer of the run `fields` describe on `cartridge`,
        which continues the run `resumes` from its checkpoint where it is
        one.
        """
        return Trainer.start(
            cartridge,
            short.model_copy(update=fields),
            started or datetime(2026, 10, 4, tzinfo=UTC) + timedelta(
                seconds = next(seconds)
            ),
            resumes and Trainer.handover(resumes)
        )

    return build


def searches(cartridge: Cartridge, settings: RunSettings) -> Callable[..., Searcher]:
    """
    Builds a factory starting a search of `settings` on `cartridge`, any
    keyword a field of `RunSettings` to set in its place, each search
    started a second after the one before.
    """
    seconds = count()

    def build(resumes: Run | None = None, **fields: object) -> Searcher:
        """
        Builds the searcher of the search `fields` describe, which continues
        the search `resumes` from its checkpoint where it is one.
        """
        return Searcher(
            cartridge,
            settings.model_copy(update=fields),
            datetime(2026, 10, 4, tzinfo=UTC) + timedelta(seconds=next(seconds)),
            resumes and SearchHandover.from_run(resumes)
        )

    return build


@fixture
def searching(clone: Path, rom: Path) -> RunSettings:
    """
    Builds the settings of a 60-press search in `clone` on the CPU, reading
    the cartridge `rom` writes, of two groups of two particles, each rollout
    2 to 4 presses, each group 1 to 2 outer steps an iteration, a checkpoint
    at the first iteration end reaching each multiple of 20 presses, an
    update every 8 presses drawing 4 stacks from 64 slots, and one worker.
    """
    return RunSettings(
        agent            = AgentSettings(device="cpu"),
        checkpoint_steps = 20,
        search           = SearchSettings(
            batch_size   = 4,
            capacity     = 64,
            groups       = 2,
            inner_steps  = (2, 4),
            outer_steps  = (1, 2),
            particles    = 2,
            update_steps = 8,
            workers      = 1
        ),
        steps = 60
    )


@fixture
def searcher(
    cartridge : Cartridge,
    game      : None,
    pools     : list[PoolStandIn],
    searching : RunSettings
) -> Callable[..., Searcher]:
    """
    Builds a factory of searches of `searching` playing the fake game of
    `game` in the process running the test.
    """
    return searches(cartridge, searching)


@fixture
def halted(played: Played, searcher: Callable[..., Searcher]) -> Run:
    """
    Takes a search of `searching` to the end of the first iteration reaching
    30 presses, as `squirtl stop` would stop it, once a session through
    `played`.

    Returns:
        The run it recorded, read from the copy each case changes alone.
    """
    return Run.read(
        played("searcher halted", lambda: finish(searcher(), stop_at_thirty).directory)
    )


@fixture
def actual(cartridge: Cartridge, searching: RunSettings) -> Callable[..., Searcher]:
    """
    Builds a factory of searches of `searching` over two real worker
    processes.
    """
    return searches(
        cartridge = cartridge,
        settings  = searching.model_copy(
            update = {"search": searching.search.model_copy(update={"workers": 2})}
        )
    )


@fixture
def rolling(trainer: Callable[..., Trainer]) -> Callable[..., Trainer]:
    """
    Builds a factory starting a 32-step run of `short` under PQN or PPO,
    each of its rollouts four steps across two environments, whose eight
    samples each update splits into two minibatches.
    """

    def build(
        algorithm : Algorithm,
        *,
        agent     : Mapping[str, object] = {},
        resumes   : Run | None           = None,
        **fields  : object
    ) -> Trainer:
        """
        Builds the trainer of the run of `algorithm` that `fields` describe,
        beside the `started` instant `trainer` takes, any key of `agent` a
        field of `AgentSettings` to set in its place, which continues the
        run `resumes` from its checkpoint where it is one.
        """
        return trainer(
            resumes,
            **{
                "agent" : AgentSettings.model_validate(
                    {
                        "algorithm"    : algorithm,
                        "device"       : "cpu",
                        "environments" : 2,
                        "ppo"          : {"minibatches": 2, "rollout_steps": 4},
                        "pqn"          : {"minibatches": 2, "rollout_steps": 4}
                    } | agent
                ),
                "steps" : 32
            } | fields
        )

    return build


@fixture
def forked(
    monkeypatch : MonkeyPatch,
    pooled      : None,
    rolling     : Callable[..., Trainer]
) -> Callable[..., Trainer]:
    """
    Builds the factory `rolling` builds, its environments each stepping in
    a worker forked from the forkserver, whose context stands in for the
    `multiprocessing` module `AsyncVectorEnv` reads its context from.
    """
    monkeypatch.setattr(
        "gymnasium.vector.async_vector_env.multiprocessing",
        get_context("forkserver")
    )

    return rolling


@fixture
def holding(
    checkout : Callable[[Mapping[str, str]], None],
    run      : Run
) -> Callable[[str], Run]:
    """
    Builds a writer giving the `episodes` of `run` the text it is handed, in
    the working directory `checkout` makes of `tmp_path`.
    """

    def write(text: str) -> Run:
        """
        Writes `text` as the run's `episodes`.

        Returns:
            The run, whose `episodes` now holds `text`.
        """
        checkout({str(run.episodes): text})

        return run

    return write


@fixture
def logged() -> Iterator[list[str]]:
    """
    Adds a place loguru writes each message it logs during the test, and
    removes it once the test ends.

    Yields:
        The message of each line logged, in the order logged.
    """
    messages = []

    with ExitStack() as stack:
        stack.callback(
            logger.remove,
            logger.add(lambda line: messages.append(line.record["message"]))
        )

        yield messages


@fixture(scope="session")
def kept() -> dict[Hashable, Path]:
    """
    Builds the session's store of each run that never stopped, its copied
    directory by the key `unbroken` reads it under.
    """
    return {}


@fixture
def unbroken(
    kept             : dict[Hashable, Path],
    tmp_path         : Path,
    tmp_path_factory : TempPathFactory
) -> Unbroken:
    """
    Builds a reader of the run each key names, playing it through `play` the
    first time a case reads it and keeping a copy under the session's own
    temporary folder, then copying that copy under `tmp_path`, so each run
    that never stopped plays once a session and each case reads it from its
    own directory.
    """

    def read(key: Hashable, play: Callable[[], Run]) -> Run:
        """
        Reads the run `key` names, played through `play` where no case has
        read it yet.
        """
        if key not in kept:
            directory = play().directory
            kept[key] = copytree(
                directory,
                tmp_path_factory.mktemp("unbroken") / directory.name
            )

        return Run.read(copytree(kept[key], tmp_path / "unbroken" / kept[key].name))

    return read
