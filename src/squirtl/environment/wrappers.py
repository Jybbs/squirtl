"""
Defines the wrappers `Overworld.specification` names beside Gymnasium's
own, `ProgressObservation` and `ShrinkObservation`, which shape the
observation, the first also capturing and restoring the whole environment
as a `Snapshot`, `LimitBedroom`, which truncates a training episode from
Blue's bedroom, `FollowDemonstration`, which starts each episode along a
demonstration, `RecordOutcome`, which reports what each episode reached, and
`ReplayRecording`, which plays an unfinished episode back at a reset.
"""

from collections      import Counter
from collections.abc  import Sequence
from compression.zstd import compress
from functools        import cached_property
from gymnasium        import Env, ObservationWrapper, Wrapper
from gymnasium.spaces import Box, Dict, MultiBinary
from gymnasium.utils  import RecordConstructorArgs, seeding
from itertools        import pairwise
from numpy            import float32, full, ndarray, ndindex, stack, uint32, uint8, zeros
from typing           import Any

from squirtl.emulator.schemas    import Pokemon
from squirtl.environment.schemas import Entry, Finale, Outcome, Recording, Snapshot, Starts, Takeover
from squirtl.reward.schemas      import Event, Term


class FollowDemonstration(Wrapper, RecordConstructorArgs):
    """
    Starts each episode at a step of `demonstration` drawn from the `starts`
    the trainer sets, or in Blue's bedroom where it sets none, as Mhammedi
    and Cohan's Appendix B starts each episode after Salimans and Chen. It
    plays every press of the demonstration once as it wraps the environment,
    whatever `max_episode_steps` holds, keeping the `Snapshot` of each step
    that `ProgressObservation.capture` takes, and splits it into segments,
    each ending at the step that first sets one of the flags `Event` names.

    An episode from a start succeeds once the reward for the flags it sets
    reaches what the demonstration earned for them from the same step to its
    segment's end, less `tolerance`, which truncates it, as do the `limit`
    steps its start allows.
    """

    def __init__(self, env: Env, *, demonstration: Recording, tolerance: float):
        """
        Wraps `env`, which `ProgressObservation` wraps, and plays
        `demonstration` through it.

        Raises:
            ValueError: Where no press of `demonstration` sets the goal, or
                        a press before its last sets it.
        """
        RecordConstructorArgs.__init__(
            self,
            demonstration = demonstration,
            tolerance     = tolerance
        )
        Wrapper.__init__(self, env)

        self.demonstration               = demonstration
        self.snapshots : list[Snapshot]  = []
        self.starts    : Starts | None   = None
        self.takeover  : Takeover | None = None
        self.tolerance = tolerance

        self.follow()

    @cached_property
    def ends(self) -> list[int]:
        """
        Lists the step of the demonstration whose press first sets each
        flag, in the order the demonstration sets them, each the end of
        one segment.
        """
        return [
            step for step, (before, after) in enumerate(
                pairwise(Counter(snapshot.tally.earned) for snapshot in self.snapshots)
            )
            if (after - before).keys() - {Term.NOVELTY}
        ]

    def draw(self, starts: Starts) -> Takeover:
        """
        Draws a takeover from `starts` through the environment's generator,
        a segment uniformly among its windows, a step uniformly within that
        window, and a `timer_div` uniformly among DIV's 256 values.
        """
        window = starts.windows[self.np_random.integers(len(starts.windows))]

        return Takeover(
            limit   = starts.limit,
            moves   = window.moves,
            segment = window.segment,
            step    = int(self.np_random.integers(window.earliest, window.latest + 1)),
            timer_div = int(self.np_random.integers(256))
        )

    def follow(self):
        """
        Plays each press of the demonstration from Blue's bedroom, keeping
        the `Snapshot` of the environment before each press and after the
        last, and stops at the press that terminates the episode. It reads
        no truncation, which only the `TimeLimit` beneath it reports, so a
        demonstration longer than `max_episode_steps` plays to its end.

        Raises:
            ValueError: Where no press sets the goal, naming the presses and
                        the goal, or a press before the last sets it, naming
                        the step of that press.
        """
        capture = self.get_wrapper_attr("capture")
        goal    = self.get_wrapper_attr("settings").goal.name
        presses = self.demonstration.presses

        self.env.reset(
            options = {
                "recording": Recording(
                    presses   = b"",
                    timer_div = self.demonstration.timer_div
                )
            }
        )

        for step, action in enumerate(presses):
            self.snapshots.append(capture())

            if self.env.step(action)[2]:
                break
        else:
            raise ValueError(
                f"the demonstration's {len(presses):,} presses never set {goal}"
            )

        self.snapshots.append(capture())

        if step < len(presses) - 1:
            raise ValueError(
                f"the demonstration sets {goal} at its press on step {step:,}, "
                f"before the last of its {len(presses):,} presses"
            )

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
            the episode starts along it, beside the info dict of the wrapped
            environment's reset.
        """
        match options:
            case {"recording": Recording(takeover=Takeover() as takeover) as recording}:
                pass
            case _ if self.starts:
                if seed is not None:
                    self.np_random, _ = seeding.np_random(seed)

                takeover  = self.draw(self.starts)
                recording = Recording(
                    presses   = self.demonstration.presses[: takeover.step],
                    takeover  = takeover,
                    timer_div = self.demonstration.timer_div
                )
            case _:
                self.takeover = None

                return self.env.reset(options=options, seed=seed)

        self.steps    = 0
        self.takeover = takeover
        self.target   = self.get_wrapper_attr("reward").total(
            Counter(self.snapshots[self.ends[takeover.segment] + 1].tally.earned)
            - Counter(self.snapshots[takeover.step].tally.earned)
        ) - self.tolerance

        return self.env.reset(
            options = {
                "recording" : recording,
                "snapshot"  : self.snapshots[takeover.step]
            }
        )

    def step(self, action: int) -> tuple[Any, float, bool, bool, dict[str, Any]]:
        """
        Steps the wrapped environment, and for an episode started along the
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
    - `PARTY`, one deep, where `party` is set, holding each of the six party
      slots' HP as a share of its maximum beside its level as a share of 100
    """

    def __init__(self, env: Env, size: int, party: bool = False):
        """
        Wraps `env`, whose observation is the frame stack, with a grid
        `size` squares a side, observing the party's HP and levels where
        `party` is set.
        """
        RecordConstructorArgs.__init__(self, party=party, size=size)
        ObservationWrapper.__init__(self, env)

        spaces = {
            Entry.FLAGS  : MultiBinary((1, len(Event))),
            Entry.FRAMES : env.observation_space,
            Entry.GRID   : MultiBinary((1, size, size))
        }

        if party:
            spaces[Entry.PARTY] = Box(0, 1, (1, 12), float32)

        self.observation_space = Dict(spaces)
        self.party             = party
        self.size              = size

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
        environment's `Progress`, and where `party` is set, each party
        slot's HP and level shares from its console, read once the step or
        the reset has run.
        """
        progress = self.get_wrapper_attr("progress")
        observed = {
            Entry.FLAGS  : progress.flags[None],
            Entry.FRAMES : observation,
            Entry.GRID   : progress.grid(self.size)[None]
        }

        if self.party:
            observed[Entry.PARTY] = self.party_shares(
                self.get_wrapper_attr("game_boy").party
            )

        return observed

    @staticmethod
    def party_shares(party: Sequence[Pokemon]) -> ndarray:
        """
        Encodes up to six party slots into a `(1, 12)` `float32` array, each
        slot's HP as a share of its maximum followed by its level as a share
        of 100, and every slot past `party` reading as zero.
        """
        shares = zeros((1, 12), float32)

        for slot, mon in enumerate(party[:6]):
            shares[0, 2 * slot] = min(mon.hp / mon.max_hp, 1.0) if mon.max_hp else 0.0
            shares[0, 2 * slot + 1] = min(mon.level / 100, 1.0)

        return shares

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
