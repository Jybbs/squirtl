"""
Defines `Searcher`, the loop of one search over save states, which `squirtl
search` drives through each outer step of the run.
"""

from collections.abc    import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib         import ExitStack
from datetime           import datetime
from functools          import partial
from gymnasium          import make
from loguru             import logger
from multiprocessing    import get_context
from pathlib            import Path
from time               import perf_counter

from squirtl.emulator.schemas      import Cartridge
from squirtl.environment.overworld import Overworld
from squirtl.environment.schemas   import Entry, Recording
from squirtl.reward.schemas        import Event, RewardSettings
from squirtl.runs.driver           import Driver
from squirtl.runs.handover         import SearchHandover
from squirtl.runs.schemas          import Episode, Run
from squirtl.runs.settings         import RunSettings, Stream
from squirtl.search.checkpoint     import SearchCheckpoint
from squirtl.search.particles      import Search
from squirtl.search.schemas        import Iteration
from squirtl.search.workers        import boot, roll


class Searcher(Driver):
    """
    The loop of one search, which runs `Search` over worker processes and
    writes each iteration to the run's `iterations`, and the path to the
    goal, once a particle sets it, first to its `winner` and then to its
    `episodes` as an episode reaching it. It writes a checkpoint at the
    first iteration end reaching each multiple of `checkpoint_steps` and at
    the search's end, and runs until a particle sets the goal, the presses
    reach the run's `steps`, or it is stopped at an iteration's end.
    """

    pause = "iteration"

    def __exit__(self, *raised: object):
        """
        Puts back the signal handlers and shuts the worker processes and
        the predictor's thread down, dropping each rollout and update not
        yet started, whether or not the `with` block raised, so a second
        interrupt waits only on the rollouts the workers already took up and
        the update already running.
        """
        with self.resources:
            super().__exit__(*raised)

    def __init__(
        self,
        cartridge : Cartridge,
        settings  : RunSettings,
        started   : datetime,
        handover  : SearchHandover | None = None
    ):
        """
        Makes the environment from `cartridge` once, for the snapshot of the
        reset every particle starts from, and builds the search over worker
        processes, each making the environment of its own as it starts.
        The search is restored from the checkpoint `handover` carries where
        there is one, and only then does the run start at `started`, so a
        checkpoint that differs from the search leaves no directory behind.

        Raises:
            ValueError: Where the checkpoint `handover` carries differs from
                        the search, as `Search.restore` raises, beside each
                        error `Run.start` raises.
        """
        self.specification = Overworld.specification(
            cartridge,
            settings.emulator,
            settings.environment,
            settings.reward
        )
        seed = settings.seeds[Stream.SEARCH]

        with ExitStack() as resources:
            with self.specification.make() as env:
                digest = env.unwrapped.digest

                if handover:
                    handover.previous.check(digest)

                env.reset(seed=seed)
                self.pool = ProcessPoolExecutor(
                    initargs    = (self.specification, digest),
                    initializer = boot,
                    max_workers = settings.search.workers,
                    mp_context  = get_context("spawn")
                )
                resources.callback(self.pool.shutdown, cancel_futures=True)
                self.search = Search(
                    actions  = env.action_space.n,
                    agent    = settings.agent,
                    goal     = settings.environment.goal,
                    roll     = partial(self.pool.map, roll),
                    root     = env.get_wrapper_attr("capture")(),
                    seed     = seed,
                    settings = settings.search,
                    space    = env.observation_space[Entry.FRAMES],
                    steps    = settings.steps
                )
                resources.callback(
                    self.search.novelty.executor.shutdown,
                    cancel_futures = True
                )

            if handover and handover.checkpoint:
                self.search.restore(handover.checkpoint)

            self.recovering = handover is not None and handover.recovering
            if self.recovering:
                super().__init__(handover.previous)
            else:
                super().__init__(
                    Run.start(
                        digest,
                        settings,
                        started,
                        handover and handover.name,
                        searches = True
                    )
                )

                if handover:
                    self.inherit(handover)

            self.resources = resources.pop_all()

    def __iter__(self) -> Iterator[int]:
        """
        Runs iterations until the search finishes or is stopped at an
        iteration's end, yielding the presses taken after each outer step,
        and records the path to the goal once a particle sets it. It writes
        a checkpoint at the first iteration end reaching each multiple of
        `checkpoint_steps` and once the loop ends, unless the run's own
        checkpoint already holds the last press. A search resumed after
        its win runs no iteration and writes only the episode it lacks, and
        the winning search, like a resume, looks for that episode under the
        run's lock before it writes one.

        Raises:
            ValueError: Where a resumed win has lost its path, beside each
                        error `demonstrate` raises.
        """
        if self.recovering:
            # Recheck under the lock in case another resume just repaired it.
            with self.run.locked():
                if self.run.search_winner is None:
                    recording = self.run.winning
                    if recording is None:
                        if not self.search.reached:
                            raise ValueError(
                                f"{self.run.episodes} lost its demonstration"
                            )

                        recording = self.search.demonstration

                    self.demonstrate(recording)

                self.run.sync(self.run.episodes)
            return

        while not self.search.finished and not self.stopping:
            self.clock = perf_counter()
            self.record((yield from self.search.iterate()))

            if self.search.reached:
                # `record` saved the winner, so a resume may have appended its episode.
                with self.run.locked():
                    if self.run.search_winner is None:
                        self.demonstrate(self.search.demonstration)
                break

            if self.due(self.run.settings.checkpoint_steps, self.saved):
                self.checkpoint()

        self.conclude(f"{self.search.iterations:,} iterations")

    @property
    def checkpointed(self) -> SearchCheckpoint:
        """
        Gathers the search's checkpoint.
        """
        return self.search.checkpoint

    @property
    def logs(self) -> tuple[Path, ...]:
        """
        Lists the run's `iterations` and `episodes`, which a checkpoint
        follows.
        """
        return self.run.iterations, self.run.episodes

    @property
    def step(self) -> int:
        """
        Reads the presses the search's rollouts have taken.
        """
        return self.search.presses

    def demonstrate(self, recording: Recording):
        """
        Plays the winner's path `recording` holds from Blue's bedroom
        through an environment whose `TimeLimit` lets it run to its end,
        and appends the episode it plays to the run's `episodes`, so a
        curriculum takes it as its demonstration and `squirtl watch` plays
        it.

        Raises:
            ValueError: Where `recording` holds no presses, ends no episode,
                        or does not reach the goal at its last press.
        """
        if not recording.presses:
            raise ValueError("the winning recording holds no presses")

        with make(
            self.specification,
            max_episode_steps = max(
                len(recording.presses),
                self.run.settings.environment.max_episode_steps
            )
        ) as env:
            self.run.check(env.unwrapped.digest)
            env.reset(options={"recording": recording})

            for action in recording.presses:
                *_, info = env.step(action)

        if "outcome" not in info:
            raise ValueError("the winning recording did not finish an episode")

        episode = Episode(
            **dict(info["outcome"]),
            epsilon   = None,
            recording = recording,
            update    = None
        )

        if not episode.terminated or episode.length != len(recording.presses):
            raise ValueError("the winning recording did not reach the goal")

        self.run.append(self.run.episodes, episode)

        logger.info(
            "Found a path of {:,} presses to {} for a return of {}",
            episode.length,
            self.run.settings.environment.goal.name,
            RewardSettings.written(episode.reward)
        )

    def inherit(self, handover: SearchHandover):
        """
        Writes into the run each iteration `handover` carries over, and
        counts the next checkpoint on from the press the last one landed at,
        so the search goes on as though the search it continues had never
        stopped.
        """
        self.run.carry(handover.iterations, self.run.iterations)
        self.saved = self.step

        logger.info(
            "Resumed {} at press {:,} after {:,} iterations",
            handover.name,
            self.saved,
            self.search.iterations
        )

    def record(self, loss: float | None):
        """
        Appends the iteration just run to the run's `iterations` as one line
        of JSON, the time since `clock` its wall time, and logs its summary.
        Where the iteration reached the goal, the winner's path is saved
        first, so a stop partway through its replay leaves it on disk.

        Args:
            loss: The mean loss over the predictor's updates, if any.
        """
        if self.search.reached:
            self.run.save_winner(self.search.demonstration)

        winner    = self.search.winner
        tree      = self.search.tree
        iteration = Iteration(
            demotions = self.search.demotions,
            flags     = [
                event for event in Event if event in winner.snapshot.tally.events
            ],
            length    = len(self.search.demonstration.presses),
            loss      = loss,
            memory    = tree.nbytes,
            nodes     = len(tree),
            positions = len(winner.snapshot.tally.reached),
            presses   = self.search.presses,
            reward    = winner.reward,
            seconds   = perf_counter() - self.clock
        )

        self.run.append(self.run.iterations, iteration)

        logger.info(
            "Iteration {:,} reached a reward of {} and {:,} positions at press "
            "{:,} in {:.1f} s: path {:,} presses, tree {:,} nodes and {:,} bytes, "
            "loss {}",
            self.search.iterations,
            RewardSettings.written(iteration.reward),
            iteration.positions,
            iteration.presses,
            iteration.seconds,
            iteration.length,
            iteration.nodes,
            iteration.memory,
            "none" if loss is None else f"{loss:.4g}"
        )
