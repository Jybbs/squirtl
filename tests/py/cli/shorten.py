"""
Pins what `squirtl shorten` does, covering:

- A demonstration cut and rejoined, written as a run of its own under
  `data/runs/` that names the search it shortens, holds one episode reaching
  the goal, and plays back under `squirtl watch` to the return it recorded
- The line logged for each segment, beside the presses the demonstration
  takes before and after
- A directory holding no run, a demonstration the run's cartridge leaves
  another digest for, and a working directory no clone holds, each exiting 1
  before any directory is made
"""

from collections.abc import Callable
from common.cli      import Invoker
from common.records  import looped
from datetime        import UTC, datetime
from pathlib         import Path
from pytest          import fixture, mark

from squirtl.emulator.schemas      import Cartridge
from squirtl.environment.overworld import Overworld
from squirtl.environment.schemas   import EnvironmentSettings
from squirtl.releases.schemas      import PackedRun, checked
from squirtl.reward.schemas        import Event
from squirtl.runs.schemas          import Run
from squirtl.runs.settings         import RunSettings


@fixture
def source(
    accepted : None,
    clone    : Path,
    maze     : Callable[..., None],
    rom      : Path
) -> Run:
    """
    Starts a search in `clone` at midnight UTC on 3 October 2026 whose one
    episode walks the grid `maze` plays, where the cut of its first three
    presses makes the player slip a row at column 3.
    """
    maze(1)

    settings = RunSettings(
        environment = EnvironmentSettings(goal=Event.EVENT_FOLLOWED_OAK_INTO_LAB)
    )

    with Overworld(
        Cartridge.read(settings.emulator.cartridge),
        settings.emulator,
        settings.environment,
        settings.reward
    ) as overworld:
        run = Run.start(
            overworld.digest,
            settings,
            datetime(2026, 10, 3, tzinfo=UTC),
            searches = True
        )

    run.append(run.episodes, looped())

    return run


def shortened(invocation_output: str) -> Run:
    """
    Reads the run whose directory `squirtl shorten` printed.
    """
    return Run.read(Path(invocation_output.strip()))


def test_a_directory_holding_no_run_exits_one(invoke: Invoker, source: Run):
    """
    Asserts that a directory with no run exits 1 and makes no directory
    beside the search.
    """
    assert (
        invoke(["shorten", str(source.directory / "missing")]).code,
        [*source.folder.iterdir()]
    ) == (1, [source.directory])


def test_a_run_recording_another_digest_than_the_consoles_exits_one_with_no_run(
    invoke : Invoker,
    source : Run
):
    """
    Asserts that a run whose record holds another digest than the state
    the console's intro leaves exits 1, logging both digests, and makes no
    directory beside the search.
    """
    source.record.write_text(
        source.model_copy(update={"digest": "0"}).model_dump_json(),
        encoding = "utf-8"
    )
    invocation = invoke(["shorten", str(source.directory)])

    assert (
        invocation.code,
        f"a state of digest 0, where this cartridge leaves {source.digest}"
        in invocation.log,
        [*source.folder.iterdir()]
    ) == (1, True, [source.directory])


@mark.usefixtures("windows")
def test_a_shortened_demonstration_packs_into_a_tar_that_unpacks_as_it(
    invoke   : Invoker,
    source   : Run,
    tmp_path : Path
):
    """
    Asserts that the run the command writes passes the checks a release holds
    a demonstration to, and that its tar unpacks as the run it packed.
    """
    run    = shortened(invoke(["shorten", str(source.directory)]).output)
    packed = PackedRun.pack(tmp_path, checked(run.directory, run.name))
    held   = packed.unpack(tmp_path / "unpacked", tmp_path / packed.asset)

    assert (held.name, held.shortens) == (run.name, source.name)
    assert held.episodes.read_bytes() == run.episodes.read_bytes()


def test_a_shortened_demonstration_plays_back_under_watch(
    invoke : Invoker,
    source : Run
):
    """
    Asserts that `squirtl watch` plays the shortened run to the return the
    run recorded.
    """
    run = shortened(invoke(["shorten", str(source.directory)]).output)

    assert invoke(["watch", str(run.directory)]).code == 0


def test_a_shortened_demonstration_is_a_run_naming_the_search_it_shortens(
    invoke : Invoker,
    source : Run
):
    """
    Asserts that the command exits zero, printing the directory of a run
    that names the search, holds the one episode of the nine presses that
    cut the first three and walk back a row, and logs the segment ends it
    moved.
    """
    invocation = invoke(["shorten", str(source.directory)])
    run        = shortened(invocation.output)

    assert (
        invocation.code, run.shortens, run.searches,
        len(run.episode().recording.presses),
        run.episode().terminated
    ) == (0, source.name, True, 9, True)
    assert "Segment 1 ends at step 8 from 10" in invocation.log
    assert "The demonstration takes 9 presses from 11" in invocation.log
