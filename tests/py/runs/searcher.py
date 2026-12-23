"""
Pins the loop of one search, covering:

- The line each iteration writes and the path it leaves, written at each
  iteration's end, and a directory recording itself as a search
- Each iteration's reward and the found path's return logged to the fifth
  decimal place, which keeps the 0.00025 a new square pays
- The checkpoint at the first iteration end reaching each interval and at
  the search's end, each written after the iterations are flushed to disk
- A search paying its particles at the run's `reward` settings, ending at
  its goal, writing the path as an episode, or at its steps, and a `stop` file, an
  interrupt, or a termination signal ending it at an iteration's end, the
  last also where it reaches the run's whole process group, with a second
  interrupt ending it at once
- A search stopped halfway and resumed ending as one that never stopped, and
  a checkpoint differing from the search refused with no directory left behind
- A win stopped before its iteration line, its episode, or its checkpoint
  landed, finished by a resume into one episode with no further iteration,
  and a resume beside the winning search leaving one episode
- The pool of worker processes, spawned at the count the settings name, shut
  down whether or not the block raised, and a real one running a search
"""

from collections.abc  import Callable
from common.processes import starts_processes
from common.search    import PoolStandIn, assert_same_checkpoint, finish, iterations, lines, stop_at_thirty
from common.search    import terminate_at_twenty
from fcntl            import LOCK_EX, LOCK_NB, flock
from itertools        import pairwise
from math             import fsum
from multiprocessing  import get_context
from os               import O_RDONLY, close, open as os_open
from pathlib          import Path
from pytest           import MonkeyPatch, approx, mark, raises
from re               import findall
from signal           import SIGINT, SIGTERM, Signals, getsignal, raise_signal
from unittest.mock    import Mock

from squirtl.emulator.schemas  import Cartridge, Record
from squirtl.reward.schemas    import RewardSettings
from squirtl.runs.schemas      import Episode, Run
from squirtl.runs.searcher     import Searcher
from squirtl.runs.settings     import RunSettings, Stream
from squirtl.search.checkpoint import SearchCheckpoint
from squirtl.search.particles  import Search
from squirtl.search.schemas    import SearchSettings
from squirtl.search.workers    import boot


def landing(built: Searcher, monkeypatch: MonkeyPatch) -> list[int]:
    """
    Records the press each checkpoint of `built` lands at.

    Returns:
        The list each checkpoint appends to.
    """
    landed  = []
    written = built.checkpoint

    monkeypatch.setattr(
        built,
        "checkpoint",
        lambda: landed.append(built.step) or written()
    )

    return landed


def signaling(number: Signals) -> Callable[[int, Searcher], None]:
    """
    Builds the `stop` raising the signal `number` once 20 presses have
    played, unless a signal has already interrupted the searcher.
    """

    def stop(presses: int, searcher: Searcher):
        """
        Raises the signal.
        """
        if presses >= 20 and not searcher.interrupted:
            raise_signal(number)

    return stop


def test_a_checkpoint_follows_the_iterations_it_holds_onto_the_disk(
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that each checkpoint flushes the iterations and the episodes to
    disk before the archive lands, so none runs ahead of the lines recorded
    before it.
    """
    calls = []
    sync  = Run.sync
    save  = SearchCheckpoint.save

    monkeypatch.setattr(
        Run,
        "sync",
        lambda run, path: calls.append(path.name) or sync(run, path)
    )
    monkeypatch.setattr(
        SearchCheckpoint,
        "save",
        lambda checkpoint, path: calls.append(path.name) or save(checkpoint, path)
    )
    finish(searcher(checkpoint_steps=20, steps=30))

    assert calls[:3] == ["iterations.jsonl", "episodes.jsonl", "checkpoint.npz"]


def test_a_checkpoint_lands_at_the_first_iteration_end_past_each_interval(
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a search writes a checkpoint at the first iteration end
    reaching each interval of presses and at its end, and that its last
    checkpoint holds the last press.
    """
    built  = searcher(checkpoint_steps=20)
    landed = landing(built, monkeypatch)
    run    = finish(built)

    assert len(landed) >= 2
    assert [
        (last, step)
        for last, step in zip([0, *landed], landed, strict=False)
        if last // 20 >= step // 20 and step != built.step
    ] == []
    assert landed[-1] == built.step
    assert SearchCheckpoint.from_path(run.checkpoint).frontier.presses == built.step


def test_a_failed_run_start_closes_both_search_pools(
    monkeypatch : MonkeyPatch,
    pools       : list[PoolStandIn],
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a search whose run record cannot be written shuts down both
    its worker processes and its novelty threads.
    """
    executors  = []
    initialize = Search.__init__

    def capture(search: Search, **kwargs):
        """
        Builds the search and keeps its novelty executor.
        """
        initialize(search, **kwargs)
        executors.append(search.novelty.executor)

    def failed(*args, **kwargs):
        """
        Fails as a run whose record cannot be written does.
        """
        raise OSError("run record")

    monkeypatch.setattr(Search, "__init__", capture)
    monkeypatch.setattr(Run, "start", failed)
    with raises(OSError, match="run record"):
        searcher()

    assert pools[-1].shutdowns == [True]
    with raises(RuntimeError, match="shutdown"):
        executors[0].submit(int)


def test_a_failed_tree_allocation_leaves_no_search_pool(
    monkeypatch : MonkeyPatch,
    pools       : list[PoolStandIn],
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a failed tree allocation shuts the worker pool down and
    allocates no novelty thread pool.
    """
    executor = Mock()
    monkeypatch.setattr("squirtl.search.novelty.ThreadPoolExecutor", executor)
    monkeypatch.setattr(
        "squirtl.search.particles.LineageTree",
        Mock(side_effect=MemoryError)
    )
    with raises(MemoryError):
        searcher()

    assert pools[-1].shutdowns == [True]
    executor.assert_not_called()


def test_a_resume_before_a_winning_search_replays_leaves_one_episode(
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a resume which finishes a saved win before the search that
    won it replays leaves that search nothing to append.
    """
    built  = searcher(steps=100_000)
    record = built.record

    def resuming(loss: float | None):
        """
        Resumes the run to its end once the winning iteration is recorded.
        """
        record(loss)

        if built.search.reached:
            finish(searcher(resumes=built.run, steps=100_000))

    monkeypatch.setattr(built, "record", resuming)
    run = finish(built)

    assert [row.recording for row in run.recorded] == [built.search.demonstration]


@mark.parametrize("interval", [1, 100_000], ids=["checkpointed", "unchecked"])
def test_a_resume_beside_a_complete_episode_reads_no_saved_winner(
    interval    : int,
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a search stopped before its winning checkpoint resumes on
    its episode where the saved winner cannot be read.
    """
    built = searcher(checkpoint_steps=interval, steps=100_000)
    save  = SearchCheckpoint.save

    def interrupt(checkpoint: SearchCheckpoint, path: Path):
        """
        Stops the search as it saves the winning checkpoint.
        """
        if built.search.reached:
            raise KeyboardInterrupt
        save(checkpoint, path)

    with monkeypatch.context() as patch:
        patch.setattr(SearchCheckpoint, "save", interrupt)
        with raises(KeyboardInterrupt):
            finish(built)

    previous = built.run
    previous.winner.write_bytes(b"{")
    recorded = previous.episodes.read_bytes()
    assert previous.checkpoint.exists() is (interval == 1)
    monkeypatch.setattr(Search, "iterate", None)
    resumed = finish(searcher(resumes=previous, steps=100_000))

    assert resumed.directory == previous.directory
    assert recorded and resumed.episodes.read_bytes() == recorded


def test_a_resume_refuses_another_search_and_leaves_no_directory(
    pools    : list[PoolStandIn],
    searcher : Callable[..., Searcher]
):
    """
    Asserts that a checkpoint whose networks differ from those the settings
    build raises before the new run makes a directory.
    """
    stopped = finish(searcher(), stop_at_thirty)
    frames  = stopped.settings.environment.model_copy(
        update = {"frame_shape": (36, 40)}
    )

    with raises(ValueError):
        searcher(environment=frames, resumes=stopped)

    assert [*stopped.directory.parent.iterdir()] == [stopped.directory]
    assert pools[-1].shutdowns == [True]


@mark.parametrize("saved", [True, False], ids=["winner", "checkpoint-alone"])
def test_a_saved_win_recovers_one_episode_even_if_two_resumes_start(
    monkeypatch : MonkeyPatch,
    saved       : bool,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that two resumes of a winning checkpoint beside a partial
    episode line, with or without a saved winner, write one episode and
    leave the checkpoint as it was.
    """
    built    = searcher(steps=100_000)
    previous = finish(built)
    previous.episodes.write_bytes(b'{"cut":"\xc3')
    if not saved:
        previous.winner.unlink()

    original = previous.checkpoint.read_bytes()
    monkeypatch.setattr(Search, "iterate", None)
    first, second = [searcher(resumes=previous, steps=100_000) for _ in range(2)]
    for pending in (first, second):
        assert finish(pending).directory == previous.directory

    assert [row.recording for row in previous.recorded] == [built.search.demonstration]
    assert original and previous.checkpoint.read_bytes() == original


def test_a_search_builds_a_pool_of_spawned_workers_booting_its_environment(
    pools    : list[PoolStandIn],
    searcher : Callable[..., Searcher]
):
    """
    Asserts that the search builds its pool with the workers its settings
    name, spawned rather than forked, each booted on the run's environment.
    """
    built = searcher()

    arguments = pools[-1].arguments

    assert arguments["max_workers"] == built.run.settings.search.workers
    assert arguments["initializer"] is boot
    assert arguments["mp_context"].get_start_method() == "spawn"
    assert arguments["initargs"] == (built.specification, built.run.digest)


@mark.parametrize("fault", ["truncated", "empty", "length", "duplicate"])
def test_a_search_checks_an_episode_written_during_recovery(
    episode  : Episode,
    fault    : str,
    halted   : Run,
    searcher : Callable[..., Searcher]
):
    """
    Asserts that a pending recovery rechecks the winner under the lock and
    that a later resume refuses the same invalid episode.
    """
    winner = episode.model_copy(update={"terminated": True})
    halted.append(halted.episodes, winner)
    pending = searcher(resumes=halted)
    halted.episodes.write_bytes(b"")
    if fault == "duplicate":
        halted.append(halted.episodes, winner, winner)
    elif fault == "empty":
        empty = winner.recording.model_copy(update={"presses": b""})
        halted.append(halted.episodes, winner.model_copy(update={"recording": empty}))
    elif fault == "length":
        halted.append(halted.episodes, winner.model_copy(update={"length": 20}))
    else:
        halted.append(halted.episodes, episode)

    with raises(ValueError, match="search winner"):
        finish(pending)

    with raises(ValueError, match="search winner"):
        searcher(resumes=halted)


def test_a_search_checks_the_console_before_resuming(
    halted   : Run,
    searcher : Callable[..., Searcher]
):
    """
    Asserts that a resume on a console of another digest than the search
    recorded is refused.
    """
    with raises(ValueError, match="digest"):
        searcher(resumes=halted.model_copy(update={"digest": "0"}))


def test_a_search_draws_its_root_from_the_seed_of_its_stream(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that the root's `timer_div` is the one the environment's
    generator draws from the seed of the search's own stream, so another run
    seed reaches another.
    """
    built = [searcher(seed=seed) for seed in (1, 2)]

    assert len({each.search.demonstration.timer_div for each in built}) == 2
    assert len({each.run.settings.seeds[Stream.SEARCH] for each in built}) == 2


def test_a_search_ending_at_its_last_checkpoint_writes_no_second_one(
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a search whose last iteration writes a checkpoint on its
    interval writes no second one holding the same press.
    """
    built  = searcher(checkpoint_steps=1)
    landed = landing(built, monkeypatch)

    finish(built)

    assert len(landed) == len(set(landed))


def test_a_search_logs_each_reward_to_the_place_a_new_square_pays(
    logged   : list[str],
    searcher : Callable[..., Searcher]
):
    """
    Asserts that the reward the search logs for each iteration and the
    return it logs for the path it finds read back within half of the fifth
    decimal place of the value recorded, so a reward holding the 0.00025 a
    new square pays keeps it.
    """
    run     = finish(searcher(steps=100_000))
    figures = [*map(
        float,
        findall(r"(?:reward|return) of ([\d.]+)", "\n".join(logged))
    )]

    assert figures == approx(
        [
            *(iteration.reward for iteration in iterations(run)),
            *(episode.reward for episode in run.recorded)
        ],
        abs = 5e-6
    )


def test_a_search_pays_its_winner_at_the_runs_reward_settings(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that a search run at a novelty of its own pays its winner what
    those settings pay the terms its path earned, so the `reward` settings
    reach the search as they reach training.
    """
    reward = RewardSettings(novelty=0.0005)
    built  = searcher(reward=reward)

    finish(built)

    earned = built.search.winner.snapshot.tally.earned

    assert earned
    assert built.search.winner.reward == approx(fsum(reward.shares(earned).values()))


def test_a_search_reaching_its_goal_ends_writing_the_path_as_an_episode(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that a search whose presses reach the run's goal ends well short
    of its steps, and writes the path its winner took as the one episode of
    its `episodes`, which reaches the goal from Blue's bedroom and earns the
    winner's reward, the novelty of each position it passes included.
    """
    built = searcher(steps=100_000)
    run   = finish(built)

    [episode] = run.recorded

    assert built.search.reached
    assert built.step < 100_000
    assert episode.recording == built.search.demonstration
    assert episode.length == len(built.search.demonstration.presses)
    assert run.settings.environment.goal in episode.flags
    assert episode.reward == approx(built.search.winner.reward)


def test_a_search_records_itself_as_one_with_its_settings(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that a search's directory holds a record marking it as a search,
    beside the settings it read and no run it resumes.
    """
    run  = finish(searcher())
    read = Run.read(run.directory)

    assert read.searches
    assert read.resumes is None
    assert read.settings == run.settings


def test_a_search_shuts_its_pool_down_whether_or_not_it_raised(
    pools    : list[PoolStandIn],
    searcher : Callable[..., Searcher]
):
    """
    Asserts that leaving the block shuts the pool down dropping each rollout
    not yet started, on the way out of a raising block too.
    """
    with raises(KeyboardInterrupt), searcher():
        raise KeyboardInterrupt

    assert pools[-1].shutdowns == [True]


@starts_processes
@mark.usefixtures("clone", "rom")
def test_a_search_over_a_real_pool_reaches_the_lines_of_one_in_the_process(
    actual   : Callable[..., Searcher],
    searcher : Callable[..., Searcher]
):
    """
    Asserts that a real pool of two spawned workers records the same lines
    as a search on one worker in this process, which the workers' order
    cannot change, on a cartridge whose presses each process plays alike.
    """
    settings = {"checkpoint_steps": 40, "steps": 40}
    real     = finish(actual(**settings))
    twin     = finish(
        searcher = actual(
            **settings,
            search = real.settings.search.model_copy(update={"workers": 1})
        )
    )

    assert lines(real) == lines(twin)


@starts_processes
@mark.slow
@mark.usefixtures("clone")
def test_a_termination_signal_to_the_runs_group_ends_it_at_its_iterations_end(
    cartridge : Cartridge,
    searching : RunSettings
):
    """
    Asserts that the termination signal reaching the whole process group
    of a search over two real workers partway through an iteration,
    as `timeout` sends it, ends the search at its iteration's end on a
    checkpoint holding that iteration's presses, exiting cleanly rather than
    on a worker the signal ended.
    """
    process = get_context("spawn").Process(
        args = (
            cartridge,
            searching.model_copy(
                update = {
                    "search": searching.search.model_copy(
                        update = {"workers": 2, "outer_steps": (2, 2)}
                    )
                }
            )
        ),
        target = terminate_at_twenty
    )
    process.start()
    process.join(120)

    run, = map(Run.read, Path("data/runs").iterdir())
    line = iterations(run)[-1]

    assert process.exitcode == 0
    assert SearchCheckpoint.from_path(run.checkpoint).frontier.presses == line.presses
    assert line.presses < run.settings.steps


@mark.slow
def test_a_search_stopped_halfway_and_resumed_ends_as_one_that_never_stopped(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that a search stopped at an iteration's end and resumed reaches
    the winner, tree, networks, and lines of one taken through in one go,
    apart from the wall time each line took, and that it records the search
    it resumes.
    """
    unbroken = finish(searcher())
    stopped  = finish(searcher(), stop_at_thirty)
    resumed  = finish(searcher(resumes=stopped))

    assert lines(unbroken) == lines(resumed)
    assert resumed.resumes == stopped.name
    assert_same_checkpoint(
        SearchCheckpoint.from_path(unbroken.checkpoint),
        SearchCheckpoint.from_path(resumed.checkpoint)
    )


def test_a_second_interrupt_ends_the_search_at_once_on_its_last_checkpoint(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that a second interrupt raises `KeyboardInterrupt` straight
    away, and that the handlers each signal had come back.
    """
    built   = searcher()
    handler = getsignal(SIGINT)

    def twice(presses: int, *_: Searcher):
        """
        Raises the signal twice over once 20 presses have played, under a
        handler other than the one the test began with.
        """
        if presses >= 20:
            assert getsignal(SIGINT) != handler

            raise_signal(SIGINT)
            raise_signal(SIGINT)

    with raises(KeyboardInterrupt):
        finish(built, twice)

    assert getsignal(SIGINT) == handler


def test_a_stop_file_ends_the_search_at_its_iterations_end(
    logged   : list[str],
    searcher : Callable[..., Searcher]
):
    """
    Asserts that a `stop` file found mid-iteration lets that iteration end,
    writes a checkpoint holding its presses, and logs the stop.
    """
    built = searcher()
    run   = finish(built, stop_at_thirty)
    line  = iterations(run)[-1]

    assert built.step < built.run.settings.steps
    assert SearchCheckpoint.from_path(run.checkpoint).frontier.presses == line.presses
    assert f"after {built.search.iterations:,} iterations on finding {run.stop}" in (
        "\n".join(logged)
    )


def test_a_termination_signal_stops_the_search_as_an_interrupt_does(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that a termination signal stops the search at its iteration's
    end.
    """
    built = searcher()

    finish(built, signaling(SIGTERM))

    assert built.interrupted
    assert built.step < built.run.settings.steps


def test_a_win_is_appended_under_the_runs_lock_live_and_resumed(
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that the lock on the run's directory is held as the winning
    search appends its episode and as a resume appends one the run lacks, so
    a resume beside either waits.
    """
    built  = searcher(steps=100_000)
    append = Run.append

    def probing(run: Run, path: Path, /, *records: Record):
        """
        Tries the run's lock without waiting before each episode lands.
        """
        if path == run.episodes:
            directory = os_open(run.directory, O_RDONLY)
            try:
                with raises(BlockingIOError):
                    flock(directory, LOCK_EX | LOCK_NB)
            finally:
                close(directory)

        append(run, path, *records)

    monkeypatch.setattr(Run, "append", probing)
    run = finish(built)

    assert [row.recording for row in run.recorded] == [built.search.demonstration]

    run.episodes.unlink()
    finish(searcher(resumes=run, steps=100_000))

    assert [row.recording for row in run.recorded] == [built.search.demonstration]


def test_a_win_syncs_the_episode_before_any_checkpoint_even_on_its_boundary(
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a winning episode is on disk before the winning checkpoint,
    so a search stopped between the two resumes without another iteration.
    """
    built  = searcher(checkpoint_steps=1, steps=100_000)
    synced = []
    sync   = Run.sync
    save   = SearchCheckpoint.save

    def syncing(current: Run, path: Path):
        """
        Syncs the file and keeps the episodes each sync of them holds.
        """
        sync(current, path)
        if path == current.episodes:
            synced.append(list(current.recorded))

    def interrupt(checkpoint: SearchCheckpoint, path: Path):
        """
        Stops the search as it saves the winning checkpoint.
        """
        if built.search.reached:
            assert synced[-1] == [built.run.episode()]
            raise KeyboardInterrupt
        save(checkpoint, path)

    monkeypatch.setattr(Run, "sync", syncing)
    monkeypatch.setattr(SearchCheckpoint, "save", interrupt)
    with raises(KeyboardInterrupt):
        finish(built)

    previous = built.run
    recorded = previous.episodes.read_bytes()
    monkeypatch.setattr(Search, "iterate", None)
    resumed = finish(searcher(resumes=previous, steps=100_000))
    assert resumed.directory == previous.directory
    assert recorded and resumed.episodes.read_bytes() == recorded
    assert [row.recording for row in resumed.recorded] == [built.search.demonstration]


@mark.parametrize("interval", [1, 100_000], ids=["checkpointed", "unchecked"])
def test_a_win_stopped_before_its_iteration_line_is_finished_from_its_winner(
    interval    : int,
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a search stopped between saving its winner and writing
    the winning iteration's line resumes into one episode without another
    iteration, with or without an earlier checkpoint.
    """
    built  = searcher(checkpoint_steps=interval, steps=100_000)
    append = Run.append

    def interrupt(run: Run, path: Path, /, *records: Record):
        """
        Stops the search as it writes the winning iteration's line.
        """
        if built.search.reached and path == run.iterations:
            raise KeyboardInterrupt
        append(run, path, *records)

    with monkeypatch.context() as patch:
        patch.setattr(Run, "append", interrupt)
        with raises(KeyboardInterrupt):
            finish(built)

    previous = built.run
    assert len(iterations(previous)) == built.search.iterations - 1
    assert previous.checkpoint.exists() is (interval == 1)
    monkeypatch.setattr(Search, "iterate", None)
    resumed = finish(searcher(resumes=previous, steps=100_000))

    assert resumed.directory == previous.directory
    assert [row.recording for row in resumed.recorded] == [built.search.demonstration]


@mark.parametrize("interval", [1, 100_000], ids=["checkpointed", "unchecked"])
def test_a_win_stopped_while_it_replays_is_finished_from_its_saved_recording(
    interval    : int,
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that a search stopped while it replays its winning path leaves
    that path on disk, which a resume finishes into one episode without
    another iteration, with or without an earlier checkpoint.
    """
    built = searcher(checkpoint_steps=interval, steps=100_000)

    with monkeypatch.context() as patch:
        patch.setattr(
            "squirtl.runs.searcher.make",
            Mock(side_effect=KeyboardInterrupt)
        )
        with raises(KeyboardInterrupt):
            finish(built)

    previous = built.run
    assert previous.checkpoint.exists() is (interval == 1)
    monkeypatch.setattr(Search, "iterate", None)
    resumed = finish(searcher(resumes=previous, steps=100_000))

    assert resumed.directory == previous.directory
    assert [row.recording for row in resumed.recorded] == [built.search.demonstration]


def test_an_interrupt_ends_the_search_at_its_iterations_end(
    logged   : list[str],
    searcher : Callable[..., Searcher]
):
    """
    Asserts that a first interrupt lets the iteration end, naming that unit
    in what it logs, and that the search's checkpoint holds that iteration.
    """
    built = searcher()
    run   = finish(built, signaling(SIGINT))

    assert "end of the iteration" in "\n".join(logged)
    assert built.step < built.run.settings.steps
    assert SearchCheckpoint.from_path(run.checkpoint).frontier.presses == built.step


def test_an_iteration_line_persists_rollbacks_run_during_the_iteration(
    monkeypatch : MonkeyPatch,
    searcher    : Callable[..., Searcher]
):
    """
    Asserts that rollbacks run during an iteration are written onto that
    iteration's line of `iterations.jsonl` with their group, presses, and
    the generations each particle moved, one stopped by the root.
    """
    from common.search import ending, particle

    built = searcher(
        search = SearchSettings(
            batch_size   = 4,
            capacity     = 64,
            groups       = 1,
            inner_steps  = (1, 1),
            outer_steps  = (1, 1),
            particles    = 2,
            rollback     = (2, 2),
            update_steps = 100,
            workers      = 1
        ),
        steps = 2
    )
    replies = iter(
        [ending(dead=True), ending(dead=True), *[ending(presses=b"")] * 2]
    )
    node = 0

    for _ in range(3):
        node = built.search.tree.add(node, b"\x01")

    built.search.groups[0].particles = [particle(node), particle(1)]

    monkeypatch.setattr(
        built.search,
        "roll",
        lambda rollouts: [next(replies) for _ in rollouts]
    )

    recorded = iterations(finish(built))

    assert len(recorded) == 1
    assert [(r.group, r.depths, r.presses) for r in recorded[0].rollbacks] == [
        (0, [2, 1], 2)
    ]


def test_an_iteration_with_no_update_owed_records_no_loss(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that a line holds no loss where its iteration ran no update
    of the predictor, the presses before it crossing no multiple of
    `update_steps` past those before the iteration ahead of it, since the
    updates an iteration owes run while the next one plays, whereas one
    running an update holds a loss.
    """
    settings = SearchSettings(
        batch_size   = 4,
        capacity     = 64,
        groups       = 2,
        inner_steps  = (2, 2),
        outer_steps  = (1, 1),
        particles    = 2,
        update_steps = 12,
        workers      = 1
    )
    lines  = iterations(finish(searcher(search=settings, steps=24)))
    starts = [0, 0, *(line.presses for line in lines[:-1])]
    owed   = [later // 12 > earlier // 12 for earlier, later in pairwise(starts)]

    assert [line.loss is not None for line in lines] == owed
    assert {*owed} == {False, True}


def test_each_iteration_writes_a_line_and_the_path_it_leaves(
    searcher: Callable[..., Searcher]
):
    """
    Asserts that every iteration writes one line counting its presses, tree,
    path, wall time, and memory, the last line's length that of the winner's
    path and its reward the winner's.
    """
    built = searcher()
    lines = iterations(finish(built))

    assert len(lines) == built.search.iterations > 1
    assert [line.presses for line in lines] == sorted(line.presses for line in lines)
    assert [
        (index, line.seconds, line.memory, line.nodes)
        for index, line in enumerate(lines)
        if min(line.seconds, line.memory, line.nodes) <= 0
    ] == []
    assert lines[-1].presses == built.step
    assert lines[-1].reward == built.search.winner.reward
    assert lines[-1].length == len(built.search.demonstration.presses)
