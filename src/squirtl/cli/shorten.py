"""
Defines `shorten`, the command that cuts the detours out of a search's
demonstration and records the result as a run of its own under `data/runs/`.
"""

from cyclopts       import Parameter
from cyclopts.types import PositiveInt
from datetime       import UTC, datetime
from loguru         import logger
from subprocess     import CalledProcessError
from typing         import Annotated

from squirtl.cli.logs              import listen, refusing
from squirtl.cli.runs              import RunDirectory
from squirtl.emulator.schemas      import Cartridge
from squirtl.environment.overworld import Overworld
from squirtl.runs.schemas          import Run
from squirtl.runs.shortener        import Shortener


def shorten(
    directory : RunDirectory,
    *,
    bound     : Annotated[
        PositiveInt,
        Parameter(
            help = (
                "The states the search for a rejoin expands before the cut "
                "that needed it is dropped."
            )
        )
    ] = 1024
) -> str:
    """
    Cuts from a search's demonstration each stretch between two of its steps
    that stand on the same square of the same map with the same flags set
    and no battle under way, keeping a cut only where the shortened presses,
    played from Blue's bedroom at the demonstration's `timer_div`, set
    every flag in the same order and reach the goal. Where a cut changes the
    game's random numbers so that a later press plays otherwise, it searches
    over presses for a later step on the same square with the same flags,
    and drops the cut where `--bound` states are expanded first.

    The shortened demonstration is written into a run of its own under
    `data/runs/`, whose settings are the search's and whose record names
    the search it shortens, which `--curriculum.demonstration` reads and
    `squirtl watch` plays. The command prints the run's directory and logs
    each segment's end before and after shortening, beside the steps the
    curriculum would train it at the demonstration's pace.

    Each of these exits 1 before any directory is made:

    - A directory holding no run, or no episode reaching the goal from
      Blue's bedroom
    - A cartridge the emulator refuses, or one leaving a state of another
      digest than the run recorded
    - A demonstration whose own presses play other squares than it did
    - Shortened presses that set the flags in another order than the
      demonstration does or end short of the goal
    - A working directory no git clone holds
    """
    listen()

    with refusing(CalledProcessError, OSError, ValueError):
        source    = Run.read(directory)
        settings  = source.settings
        recording = source.demonstration

        with Overworld(
            Cartridge.read(settings.emulator.cartridge),
            settings.emulator,
            settings.environment,
            settings.reward
        ) as overworld:
            source.check(overworld.digest)

            shortener  = Shortener(bound, overworld)
            shortening = shortener.shorten(recording)
            episode    = shortener.episode(shortening.recording)

        run = Run.start(
            overworld.digest,
            settings,
            datetime.now(UTC),
            searches = True,
            shortens = source.name
        )
        run.append(run.episodes, episode)

    for segment, (before, after) in enumerate(
        zip(shortening.before, shortening.after, strict=True)
    ):
        logger.info(
            "Segment {} ends at step {:,} from {:,}, "
            "training {:,.0f} steps from {:,.0f}",
            segment,
            after,
            before,
            settings.curriculum.steps(after),
            settings.curriculum.steps(before)
        )

    logger.info(
        "The demonstration takes {:,} presses from {:,}",
        len(shortening.recording.presses),
        len(recording.presses)
    )

    return str(run.directory)
