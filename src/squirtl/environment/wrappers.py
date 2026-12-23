"""
Defines the wrappers `Overworld.specification` names beside Gymnasium's
own, `ProgressObservation` and `ShrinkObservation`, which shape the
observation, the first also capturing and restoring the whole environment
as a `Snapshot`, `LimitBedroom`, which truncates a training episode from
Blue's bedroom, `FollowDemonstration`, which starts each episode along one
of several demonstrations, `RecordOutcome`, which reports what each episode
reached, and `ReplayRecording`, which plays an unfinished episode back at
a reset.
"""

from collections      import Counter
from compression.zstd import compress
from functools        import cached_property
from gymnasium        import Env, ObservationWrapper, Wrapper
from gymnasium.spaces import Box, Dict, MultiBinary
from gymnasium.utils  import RecordConstructorArgs, seeding
from itertools        import groupby, pairwise
from numpy            import full, ndarray, ndindex, stack, uint32, uint8
from typing           import Any

from squirtl.environment.schemas import Entry, Finale, Outcome, Recording, Snapshot, Starts, Takeover
from squirtl.reward.schemas      import Event, Term


class FollowDemonstration(Wrapper, RecordConstructorArgs):
    """
    Starts each episode at a step of one of `demonstrations` drawn from the
    `starts` the trainer sets, or in Blue's bedroom where it sets none, as
    Mhammedi and Cohan's Appendix B starts each episode after Salimans and
    Chen. It plays every press of each demonstration once as it wraps the
    environment, whatever `max_episode_steps` holds, keeping the `Snapshot`
    of each step that `ProgressObservation.capture` takes, and splits
    each into segments, each ending at the step that first sets one of
    the flags `Event` names. The segments are numbered from 0 across the
    demonstrations in turn.

    An episode from a start succeeds once the reward for the flags it sets
    reaches what its demonstration earned for them from the same step to its
    segment's end, less `tolerance`, which truncates it, as do the `limit`
    steps its start allows.
    """

    def __init__(
        self,
        env            : Env,
        *,
        demonstrations : tuple[Recording, ...],
        tolerance      : float
    ):
        """
        Wraps `env`, which `ProgressObservation` wraps, and plays each of
        `demonstrations` through it.

        Raises:
            ValueError: Where no press of a demonstration sets the goal, or
                        a press before its last sets it.
        """
        RecordConstructorArgs.__init__(
            self,
            demonstrations = demonstrations,
            tolerance      = tolerance
        )
        Wrapper.__init__(self, env)

        self.demonstrations             = demonstrations
        self.starts   : Starts | None   = None
        self.takeover : Takeover | None = None
        self.tolerance = tolerance

        self.snapshots = [
            self.follow(each, number)
            for number, each in enumerate(demonstrations, start=1)
        ]

    @cached_property
    def ends(self) -> list[list[int]]:
        """
        Lists for each demonstration the step whose press first sets each
        flag, in the order the demonstration sets them, each the end of
        one segment.
        """
        return [
            [
                step for step, (before, after) in enumerate(
                    pairwise(Counter(snapshot.tally.earned) for snapshot in snapshots)
                )
                if (after - before).keys() - {Term.NOVELTY}
            ]
            for snapshots in self.snapshots
        ]

    @cached_property
    def segments(self) -> list[tuple[int, int]]:
        """
        Pairs each segment's demonstration with the step at which it ends,
        in the order `Window` and `Takeover` number the segments.
        """
        return [
            (demonstration, end)
            for demonstration, steps in enumerate(self.ends)
            for end in steps
        ]

    def draw(self, starts: Starts) -> Takeover:
        """
        Draws a takeover from `starts` through the environment's generator,
        a demonstration uniformly among those its windows belong to,
        a segment uniformly among that demonstration's windows, a step
        uniformly within that window, and a `timer_div` uniformly among
        DIV's 256 values.
        """
        choices = [
            list(windows) for _, windows in groupby(
                starts.windows,
                lambda window: self.segments[window.segment][0]
            )
        ]
        windows = choices[self.np_random.integers(len(choices))]
        window  = windows[self.np_random.integers(len(windows))]

        return Takeover(
            limit   = starts.limit,
            moves   = window.moves,
            segment = window.segment,
            step    = int(self.np_random.integers(window.earliest, window.latest + 1)),
            timer_div = int(self.np_random.integers(256))
        )

    def follow(self, demonstration: Recording, number: int) -> list[Snapshot]:
        """
        Plays each press of `demonstration` from Blue's bedroom, and stops
        at the press that terminates the episode. It reads no truncation,
        which only the `TimeLimit` beneath it reports, so a demonstration
        longer than `max_episode_steps` plays to its end.

        Returns:
            The `Snapshot` of the environment before each press and after
            the last.

        Raises:
            ValueError: Where no press sets the goal, naming the presses
                        and the goal, or a press before the last sets it,
                        naming the step of that press, each naming the
                        demonstration by `number`, its place among them
                        counted from 1.
        """
        capture   = self.get_wrapper_attr("capture")
        goal      = self.get_wrapper_attr("settings").goal.name
        presses   = demonstration.presses
        snapshots = []

        self.env.reset(
            options = {
                "recording": Recording(
                    presses   = b"",
                    timer_div = demonstration.timer_div
                )
            }
        )

        for step, action in enumerate(presses):
            snapshots.append(capture())

            if self.env.step(action)[2]:
                break
        else:
            raise ValueError(
                f"demonstration {number}'s {len(presses):,} presses never set {goal}"
            )

        snapshots.append(capture())

        if step < len(presses) - 1:
            raise ValueError(
                f"demonstration {number} sets {goal} at its press on step {step:,}, "
                f"before the last of its {len(presses):,} presses"
            )

        return snapshots

    def reset(
        self,
        *,
        options : dict[str, Any] | None = None,
        seed    : int | None            = None
    ) -> tuple[Any, dict[str, Any]]:
        """
        Starts the episode at the first of these that applies:

        - The takeover of the `Recording` that `options` holds under
          `recording`, as a resumed run plays one back
        - A takeover `draw` takes from `starts`, once `seed` reseeds the
          environment's generator where one is given
        - Blue's bedroom, the wrapped environment's own reset

        Returns:
            The observation at the start, the demonstration's own there where
            the episode starts along one, beside the info dict of the wrapped
            environment's reset.
        """
        match options:
            case {"recording": Recording(takeover=Takeover() as takeover) as recording}:
                pass
            case _ if self.starts:
                if seed is not None:
                    self.np_random, _ = seeding.np_random(seed)

                takeover  = self.draw(self.starts)
                followed  = self.demonstrations[self.segments[takeover.segment][0]]
                recording = Recording(
                    presses   = followed.presses[: takeover.step],
                    takeover  = takeover,
                    timer_div = followed.timer_div
                )
            case _:
                self.takeover = None

                return self.env.reset(options=options, seed=seed)

        demonstration, end = self.segments[takeover.segment]
        snapshots          = self.snapshots[demonstration]

        self.steps    = 0
        self.takeover = takeover
        self.target   = self.get_wrapper_attr("reward").total(
            Counter(snapshots[end + 1].tally.earned)
            - Counter(snapshots[takeover.step].tally.earned)
        ) - self.tolerance

        return self.env.reset(
            options = {
                "recording" : recording,
                "snapshot"  : snapshots[takeover.step]
            }
        )

    def step(self, action: int) -> tuple[Any, float, bool, bool, dict[str, Any]]:
        """
        Steps the wrapped environment, and for an episode started along a
        demonstration, truncates it once it succeeds or takes the `limit`
        steps its start allows, reporting at its last step whether it
        succeeded under `succeeded` in the info dict.
        """
        observation, reward, terminated, truncated, info = self.env.step(action)

        if takeover := self.takeover:
            self.steps += 1
            earned      = self.get_wrapper_attr("progress").earned
            succeeded   = self.get_wrapper_attr("reward").total(earned) >= self.target
            truncated  |= not terminated and (succeeded or self.steps >= takeover.limit)

            if terminated or truncated:
                info["succeeded"] = succeeded

        return observation, reward, terminated, truncated, info


class LimitBedroom(Wrapper, RecordConstructorArgs):
    """
    Truncates each episode starting in Blue's bedroom once it takes the
    steps `bedroom_limit` held when it started, the trainer setting it
    as the moving average of successful bedroom lengths moves, and leaves
    `max_episode_steps` alone to limit an episode while it is `None`, as
    it is for every evaluation, which never sets it. An episode along a
    demonstration takes no limit here, `FollowDemonstration` limiting it.
    """

    def __init__(self, env: Env):
        """
        Wraps `env`, which `ProgressObservation` wraps, holding no limit.
        """
        RecordConstructorArgs.__init__(self)
        Wrapper.__init__(self, env)

        self.bedroom_limit : int | None = None
        self.limit         : int | None = None
        self.steps = 0

    def reset(
        self,
        *,
        options : dict[str, Any] | None = None,
        seed    : int | None            = None
    ) -> tuple[Any, dict[str, Any]]:
        """
        Fixes the episode's limit from the first of these that applies,
        and has the unwrapped environment write it into the episode's
        `Recording`:

        - The `Recording` that `options` holds under `recording`, whose own
          `limit` stays, none where it took over from a demonstration
        - `bedroom_limit`, as the episode starts
        """
        match options:
            case {"recording": Recording() as recording}:
                self.limit = None if recording.takeover else recording.limit
            case _:
                self.limit = self.bedroom_limit
                options    = (options or {}) | {"limit": self.limit}

        self.steps = 0

        return self.env.reset(options=options, seed=seed)

    def step(self, action: int) -> tuple[Any, float, bool, bool, dict[str, Any]]:
        """
        Steps the wrapped environment and truncates the episode once it
        takes its `limit` steps without terminating.
        """
        observation, reward, terminated, truncated, info = self.env.step(action)

        self.steps += 1
        truncated  |= (
            not terminated and self.limit is not None and self.steps >= self.limit
        )

        return observation, reward, terminated, truncated, info


class ProgressObservation(ObservationWrapper, RecordConstructorArgs):
    """
    Observes beside the stacked frames the progress the reward reads, as
    Pleines et al. observe, each entry stacked along its first axis:

    - `FLAGS`, one deep, from `Progress.flags`
    - `FRAMES`, the stack the wrapped environment observes
    - `GRID`, one deep, from `Progress.grid`, marking each position reached
    """

    def __init__(self, env: Env, size: int):
        """
        Wraps `env`, whose observation is the frame stack, with a grid
        `size` squares a side.
        """
        RecordConstructorArgs.__init__(self, size=size)
        ObservationWrapper.__init__(self, env)

        self.observation_space = Dict(
            {
                Entry.FLAGS  : MultiBinary((1, len(Event))),
                Entry.FRAMES : env.observation_space,
                Entry.GRID   : MultiBinary((1, size, size))
            }
        )
        self.size = size

    def capture(self) -> Snapshot:
        """
        Captures the whole environment as the last step or reset left it,
        meaning the unwrapped environment's emulator, its progress, and its
        `timer_div`, beside the frames the observation stacked.
        """
        overworld = self.unwrapped

        return Snapshot(
            frames    = compress(stack(self.env.obs_queue).tobytes()),
            state     = compress(overworld.game_boy.state),
            tally     = overworld.progress.tally,
            timer_div = overworld.timer_div
        )

    def observation(self, observation: ndarray) -> dict[Entry, ndarray]:
        """
        Sets the frame stack beside the flags and the grid of the unwrapped
        environment's `Progress`, read once the step or the reset has run.
        """
        progress = self.get_wrapper_attr("progress")

        return {
            Entry.FLAGS  : progress.flags[None],
            Entry.FRAMES : observation,
            Entry.GRID   : progress.grid(self.size)[None]
        }

    def reset(
        self,
        *,
        options : dict[str, Any] | None = None,
        seed    : int | None            = None
    ) -> tuple[dict[Entry, ndarray], dict[str, Any]]:
        """
        Resets the wrapped environment, then puts back the frames the
        `Snapshot` that `options` holds under `snapshot` stacked, where it
        holds one, in place of the stack the reset padded out of one frame.
        """
        frames, info = self.env.reset(options=options, seed=seed)

        match options:
            case {"snapshot": Snapshot() as snapshot}:
                self.env.obs_queue.extend(snapshot.stack(frames.shape))
                frames = stack(self.env.obs_queue)

        return self.observation(frames), info


class RecordOutcome(Wrapper, RecordConstructorArgs):
    """
    Reports what each episode reached as an `Outcome` in the info dict of
    its last step under `outcome`, reading the return, the length, and the
    time from the statistics `RecordEpisodeStatistics` adds beneath it, the
    positions and the shares from the unwrapped environment's `Progress`,
    and the game's state from its console, beside the episode's `Recording`
    under `recording`, which the step's info holds before an automatic reset
    clears it.
    """

    def __init__(self, env: Env):
        """
        Wraps `env`, which `RecordEpisodeStatistics` wraps.
        """
        RecordConstructorArgs.__init__(self)
        Wrapper.__init__(self, env)

    def step(self, action: int) -> tuple[Any, float, bool, bool, dict[str, Any]]:
        """
        Steps the wrapped environment and adds the episode's `Outcome` and
        `Recording` to the info dict once the step terminates or truncates
        it.
        """
        observation, reward, terminated, truncated, info = self.env.step(action)

        if terminated or truncated:
            progress        = self.get_wrapper_attr("progress")
            statistics      = info["episode"]
            info["outcome"] = Outcome(
                ending     = Finale.read(self.get_wrapper_attr("game_boy")),
                flags      = progress.firsts,
                length     = statistics["l"],
                positions  = len(progress.positions),
                reward     = statistics["r"],
                seconds    = statistics["t"],
                shares     = progress.shares,
                terminated = terminated
            )
            info["recording"] = self.get_wrapper_attr("recording")

        return observation, reward, terminated, truncated, info


class ReplayRecording(Wrapper, RecordConstructorArgs):
    """
    Plays the `Recording` that `resumed` holds back through every wrapper
    beneath it at the next reset, so the frames, the step count, and the
    statistics each wrapper keeps hold what they held at the recording's
    last step, as a resumed run sets each environment back to the episode
    its checkpoint left unfinished.
    """

    def __init__(self, env: Env):
        """
        Wraps `env`, which `RecordOutcome` wraps, holding no recording.
        """
        RecordConstructorArgs.__init__(self)
        Wrapper.__init__(self, env)

        self.resumed: Recording | None = None

    def reset(
        self,
        *,
        options : dict[str, Any] | None = None,
        seed    : int | None            = None
    ) -> tuple[Any, dict[str, Any]]:
        """
        Resets the wrapped environment, or where `resumed` holds a
        recording, resets it to that recording's start and steps through
        each action the recording holds, then clears `resumed`.

        Returns:
            The observation the reset or the recording's last step ended
            on, beside an empty info dict where it played a recording back.
        """
        if (recording := self.resumed) is None:
            return self.env.reset(options=options, seed=seed)

        self.resumed   = None
        observation, _ = self.env.reset(options={"recording": recording})

        for action in recording.played:
            observation, *_ = self.env.step(action)

        return observation, {}


class ShrinkObservation(ObservationWrapper, RecordConstructorArgs):
    """
    Shrinks each grayscale frame to `shape` by averaging the block of pixels
    each cell covers, in integers rounding a half up.
    """

    def __init__(self, env: Env, shape: tuple[int, int]):
        """
        Wraps `env`, whose grayscale frame each side of `shape` divides.
        """
        RecordConstructorArgs.__init__(self, shape=shape)
        ObservationWrapper.__init__(self, env)

        self.observation_space = Box(0, 255, shape, uint8)
        self.shape             = shape

    def observation(self, frame: ndarray) -> ndarray:
        """
        Averages each block of `frame` into its cell of `shape` by adding
        one strided slice of `frame` for each offset into a block, the slice
        holding the pixel at that offset in every block. The sum runs in
        `uint32`, which no frame the size of the screen overflows.

        Returns:
            A `shape` array of `uint8`.
        """
        rows, columns = (
            pixels // cells for pixels, cells in zip(frame.shape, self.shape)
        )
        block   = rows * columns
        offsets = ndindex(rows, columns)

        return (
            sum(
                (frame[row::rows, column::columns] for row, column in offsets),
                full(self.shape, block // 2, uint32)
            )
            // block
        ).astype(uint8)
