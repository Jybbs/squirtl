"""
Defines the records the environment reads and writes:

- `Entry`, the entries of the observation the environment makes
- `EnvironmentSettings`, the settings it reads
- `Finale`, the game's state at an episode's last step, which `Outcome` holds
- `Outcome`, what one episode reached, which its last step reports
- `Pace`, the moving average of the lengths of the bedroom episodes that
  reached the goal, which sets the steps after which a bedroom episode
  truncates
- `Recording`, the `timer_div` and the presses of one episode, which the emulator
  plays to the same frames again, beside the `Takeover` of an episode starting
  along a demonstration
- `Snapshot`, the whole environment at one step, which a reset restores
- `Starts`, `Solved`, and `Window`, the steps of a demonstration each episode
  may start from, beside `Share`, the share of starts drawn from solved segments
"""

from compression.zstd import compress, decompress
from enum             import StrEnum, auto
from functools        import partial
from numpy            import frombuffer, ndarray, uint8
from pydantic         import AfterValidator, Field, NonNegativeInt, PlainSerializer, PositiveFloat, PositiveInt
from pydantic         import ValidationInfo, model_validator
from typing           import Annotated, Self

from squirtl.emulator.console import GameBoy
from squirtl.emulator.schemas import Record, Symbol, UnitInterval
from squirtl.reward.schemas   import Event, Flag, Map, Position, ProgressTally, Term

type Compressed = Annotated[
    bytes,
    AfterValidator(validate_compressed),
    PlainSerializer(partial(compress, level=19), return_type=bytes, when_used="json")
]

type Share = Annotated[float, Field(ge=0, lt=1)]

type TimerDiv = Annotated[int, Field(ge=0, le=255)]


def validate_compressed(value: bytes, info: ValidationInfo, /) -> bytes:
    """
    Decompresses `value` where the validation reads JSON, whose base64 the
    record's configuration has decoded, and returns it as it is otherwise,
    so a record built in Python holds the bytes it was given.
    """
    return decompress(value) if info.mode == "json" else value


class Entry(StrEnum):
    """
    The entries of the environment's `Dict` observation, each valued at
    its key.
    """

    FLAGS  = auto()
    FRAMES = auto()
    GRID   = auto()


class EnvironmentSettings(Record):
    """
    The settings the environment reads, each a field of
    `RunSettings.environment` and a key under `[tool.squirtl.environment]`
    in `pyproject.toml`.
    """

    bedroom_buffer: PositiveInt = 2_000
    """
    The steps a training episode from Blue's bedroom takes beyond
    `bedroom_multiplier` times the moving average of the lengths of the
    bedroom episodes that reached the goal before it truncates, which PQN
    and PPO apply once a bedroom episode has reached the goal and an
    evaluation never applies. Over
    five recorded runs, the default of 2,000 steps cuts short 13 to 30
    successes of each, where 500 steps cut short 91 to 136.
    """

    bedroom_multiplier: PositiveFloat = 2.0
    """
    The multiple of the moving average of the lengths of the bedroom
    episodes that reached the goal a training episode from Blue's bedroom
    takes before `bedroom_buffer` and then truncates, whose default is the
    early termination multiplier of Mhammedi and Cohan's Table 8.
    """

    bedroom_smoothing: UnitInterval = 0.9
    """
    The weight the moving average of the lengths of the bedroom episodes
    that reached the goal gives each new length, whose default is the
    smoothing factor of Mhammedi and Cohan's Table 8.
    """

    frame_shape: tuple[PositiveInt, PositiveInt] = (72, 80)
    """
    The height and width in pixels each frame shrinks to, each dividing the
    screen's own, whose default is the half-resolution grayscale screen
    Pleines et al. observe.
    """

    frame_stack: PositiveInt = 4
    """
    The frames each observation stacks, the newest last, whose default
    follows Mnih et al.
    """

    frames_per_step: PositiveInt = 17
    """
    The frames a step advances from its press, by default the fewest under
    which a direction pressed on open ground moves the player one square
    whichever frame the press lands on.
    """

    goal: Flag = Event.EVENT_GOT_STARTER
    """
    The flag whose first setting ends an episode, each flag `Event` declares
    before it paying the milestone, whose default is the starter and whose
    farthest is the Pokédex, since the old man lying across Viridian City's
    road north turns Blue back until `EVENT_GOT_POKEDEX` is set, as pret/pokered's
    `scripts/ViridianCity.asm` holds.
    """

    grid_size: PositiveInt = 48
    """
    The side in squares of the grid of reached positions centered on the
    player, by default one square per cell of the 48 by 48 crop Pleines et
    al. observe.
    """

    max_episode_steps: PositiveInt = 10_240
    """
    The steps after which `TimeLimit` truncates an episode, by default the
    budget Pleines et al. start each episode with.
    """

    @property
    def steps_per_second(self) -> float:
        """
        Divides the frames a Game Boy draws a second at its own speed by
        `frames_per_step`.
        """
        # Pan Docs gives a 4,194,304 Hz clock and a frame of 70,224 dots, one tick each.
        return 4_194_304 / 70_224 / self.frames_per_step

    @model_validator(mode="after")
    def verify(self) -> Self:
        """
        Refuses a `frame_shape` not dividing the screen's 144 by 160 pixels,
        since `ShrinkObservation` averages whole blocks.

        Raises:
            ValueError: Where either side does not, which Pydantic raises as
                        a `ValidationError`.
        """
        # Pan Docs gives the screen as 160 pixels wide and 144 high.
        if 144 % self.frame_shape[0] or 160 % self.frame_shape[1]:
            raise ValueError(
                f"a frame shape of {self.frame_shape} does not divide the "
                "144 by 160 screen evenly"
            )

        return self


class Finale(Record):
    """
    What the game's memory holds about the scene an episode ended in, read
    at its last step.
    """

    battle: int
    """
    The battle, as `wIsInBattle` holds it.
    """

    joy_ignore: int
    """
    Nonzero while the game ignores the joypad, as `wJoyIgnore` holds it, which
    a scene sets while it holds the player's buttons.
    """

    lab_script: int
    """
    The scene Oak's lab plays, as `wOaksLabCurScript` holds it.
    """

    pallet_script: int
    """
    The scene Pallet Town plays, as `wPalletTownCurScript` holds it.
    """

    party: int
    """
    The Pokémon in the party, as `wPartyCount` holds it.
    """

    position: Position
    """
    The map and the square the player stood on.
    """

    @property
    def ignoring(self) -> bool:
        """
        Reads whether the game was ignoring the joypad.
        """
        return self.joy_ignore != 0

    @property
    def scene(self) -> int | None:
        """
        Names the scene the player's map was playing, the script of Pallet
        Town or Oak's lab where the player stood in one, or `None` in a map
        with no scripted scene read.
        """
        return {
            Map.OAKS_LAB    : self.lab_script,
            Map.PALLET_TOWN : self.pallet_script
        }.get(self.position.map)

    @classmethod
    def read(cls, game_boy: GameBoy) -> Self:
        """
        Reads the state the game is in from its memory.
        """
        return cls(
            battle        = game_boy.read(Symbol.W_IS_IN_BATTLE),
            joy_ignore    = game_boy.read(Symbol.W_JOY_IGNORE),
            lab_script    = game_boy.read(Symbol.W_OAKS_LAB_CUR_SCRIPT),
            pallet_script = game_boy.read(Symbol.W_PALLET_TOWN_CUR_SCRIPT),
            party         = game_boy.read(Symbol.W_PARTY_COUNT),
            position      = Position.read(game_boy)
        )


class Snapshot(Record, ser_json_bytes="base64", val_json_bytes="base64"):
    """
    The whole environment once a step or a reset has run, meaning the
    emulator's state, the frames the observation stacked, and the episode's
    progress, which a reset given it under `snapshot` restores, as Mhammedi
    and Cohan's Appendix C restores a node. The state and the frames are
    held compressed through zstd.
    """

    frames: bytes
    """
    The frames the observation stacked, the newest last, as the `uint8`
    bytes of the stack compressed.
    """

    state: bytes
    """
    The whole state of the emulator as `GameBoy.state` saves it, the frame
    it last rendered among it, compressed.
    """

    tally: ProgressTally
    """
    The episode's progress.
    """

    timer_div: TimerDiv
    """
    The value the episode's reset wrote into DIV.
    """

    def stack(self, shape: tuple[int, int, int]) -> ndarray:
        """
        Decompresses the frames the observation stacked.

        Returns:
            An array of `uint8` of `shape`, a `(depth, height, width)` triple.
        """
        return frombuffer(decompress(self.frames), uint8).reshape(shape)


class Snapshot(Record, ser_json_bytes="base64", val_json_bytes="base64"):
    """
    The whole environment once a step or a reset has run, meaning the
    emulator's state, the frames the observation stacked, and the episode's
    progress, which a reset given it under `snapshot` restores, as Mhammedi
    and Cohan's Appendix C restores a node. The state and the frames are
    held compressed through zstd.
    """

    frames: bytes
    """
    The frames the observation stacked, the newest last, as the `uint8`
    bytes of the stack compressed.
    """

    state: bytes
    """
    The whole state of the emulator as `GameBoy.state` saves it, the frame
    it last rendered among it, compressed.
    """

    tally: ProgressTally
    """
    The episode's progress.
    """

    timer_div: TimerDiv
    """
    The value the episode's reset wrote into DIV.
    """

    def stack(self, shape: tuple[int, int, int]) -> ndarray:
        """
        Decompresses the frames the observation stacked.

        Returns:
            An array of `uint8` of `shape`, a `(depth, height, width)` triple.
        """
        return frombuffer(decompress(self.frames), uint8).reshape(shape)


class Takeover(Record):
    """
    Where an episode starting along a demonstration took over from it, which
    its `Recording` holds beside the demonstration's presses up to that
    point.
    """

    limit: PositiveInt
    """
    The steps after which the episode truncates, set when it started.
    """

    segment: NonNegativeInt
    """
    The segment of the demonstration whose window the start was drawn from.
    """

    step: NonNegativeInt
    """
    The step of the demonstration at which the episode's own steps start.
    """

    timer_div: TimerDiv
    """
    The value the start wrote into DIV.
    """

    moves: NonNegativeInt = 0
    """
    The moves the segment's window had taken when the start was drawn from
    it.
    """


class Window(Record):
    """
    The steps of a demonstration an episode may start from to reach the end
    of one segment.
    """

    earliest: NonNegativeInt
    """
    The first step a start may be drawn at.
    """

    latest: NonNegativeInt
    """
    The last step a start may be drawn at.
    """

    segment: NonNegativeInt
    """
    The segment whose end an episode from the window aims for.
    """

    moves: NonNegativeInt = 0
    """
    The moves the segment's window has taken, which each start drawn from it
    carries in its takeover.
    """


class Recording(Record, ser_json_bytes="base64", val_json_bytes="base64"):
    """
    One episode as the `timer_div` its reset wrote into DIV and the action
    each step took, which the emulator plays to the same frames again, since
    a reset at one `timer_div` always leaves the console in one state. An
    episode starting along a demonstration holds the demonstration's presses
    up to its `takeover` ahead of its own. JSON holds the presses as the
    URL-safe base64 of their zstd compression at level 19.
    """

    presses: Compressed
    """
    The action each step took, one byte a step.
    """

    timer_div: TimerDiv
    """
    The value the episode's reset wrote into DIV.
    """

    limit: PositiveInt | None = None
    """
    The steps after which a training episode starting in the bedroom
    truncates, set when it started, or `None` where `max_episode_steps`
    alone limits it.
    """

    takeover: Takeover | None = None
    """
    Where the episode took over from the demonstration it started along, or
    `None` for an episode starting in the bedroom.
    """

    @property
    def demonstrated(self) -> bytes:
        """
        Slices the presses the demonstration made before the episode took
        over, none for an episode starting in the bedroom.
        """
        return self.presses[: self.takeover.step] if self.takeover else b""

    @property
    def played(self) -> bytes:
        """
        Slices the presses the episode's own steps made.
        """
        return self.presses[len(self.demonstrated) :]


class Outcome(Record):
    """
    What one episode reached, which `RecordOutcome` reports in the info dict
    of the episode's last step under `outcome`.
    """

    length: int
    """
    The steps the episode took.
    """

    positions: int
    """
    The number of positions the episode reached, the one it started on
    included.
    """

    reward: float
    """
    The reward the episode's steps total, its return.
    """

    seconds: float
    """
    The wall time from the episode's reset to its last step, in seconds.
    """

    shares: dict[Term, float]
    """
    Each term's part of `reward`.
    """

    terminated: bool
    """
    Whether the episode ended at the run's goal, where otherwise `TimeLimit`
    or, along a demonstration, `FollowDemonstration` truncated it.
    """

    ending: Finale | None = None
    """
    The game's state at the episode's last step, `None` for an outcome
    recorded without it.
    """

    flags: dict[Flag, PositiveInt] = {}
    """
    The step of the episode first setting each flag its own steps set, by
    the flag's name, empty for an outcome recorded without them.
    """

    @property
    def last_flag(self) -> Flag | None:
        """
        Picks the flag whose first setting came last, or `None` where the
        episode's steps set none.
        """
        return max(self.flags, default=None, key=self.flags.__getitem__)


class Window(Record):
    """
    The steps of a demonstration an episode may start from to reach the end
    of one segment.
    """

    earliest: NonNegativeInt
    """
    The first step a start may be drawn at.
    """

    latest: NonNegativeInt
    """
    The last step a start may be drawn at.
    """

    segment: NonNegativeInt
    """
    The segment whose end an episode from the window aims for.
    """

    moves: NonNegativeInt = 0
    """
    The moves the segment's window has taken, which each start drawn from it
    carries in its takeover.
    """


class Pace(Record):
    """
    The moving average of the lengths of the training episodes from Blue's
    bedroom that reached the goal, kept apart from the curriculum's, which
    averages the far shorter successes from its starts.
    """

    average: float | None = None
    """
    The moving average, or `None` before the first success.
    """

    def limit(self, settings: EnvironmentSettings) -> int | None:
        """
        Reads the steps after which a bedroom episode truncates, the
        `bedroom_multiplier` times the average plus the `bedroom_buffer`,
        capped by `max_episode_steps` through `TimeLimit` beneath it.

        Returns:
            The limit, or `None` before the first success, where
            `max_episode_steps` alone limits an episode.
        """
        if self.average is None:
            return None

        return round(
            settings.bedroom_multiplier * self.average + settings.bedroom_buffer
        )

    def took(self, length: int, settings: EnvironmentSettings) -> Self:
        """
        Takes in the `length` of an episode that reached the goal, the
        first starting the average and each later one weighing in at
        `bedroom_smoothing`.
        """
        weight = settings.bedroom_smoothing
        last   = length if self.average is None else self.average

        return Pace(average=weight * length + (1 - weight) * last)


class Solved(Record):
    """
    The steps of a demonstration covered by the windows of one solved
    segment, from which a replayed episode may start to reach that segment's
    flag.
    """

    segment: NonNegativeInt
    """
    The solved segment whose flag an episode drawn from `steps` aims for.
    """

    steps: Annotated[list[NonNegativeInt], Field(min_length=1)]
    """
    Each step of the demonstration that the segment's windows covered, in
    ascending order, from which a start draws one uniformly.
    """

    moves: NonNegativeInt = 0
    """
    The moves the segment's window had taken when it was solved, which each
    start drawn from it carries in its takeover.
    """


class Starts(Record):
    """
    The windows the next episodes of an environment draw their starts from,
    beside the solved segments a replayed share draws from and the steps
    after which each truncates.
    """

    limit: PositiveInt
    """
    The steps after which an episode from any window or solved segment
    truncates.
    """

    windows: list[Window]
    """
    The window of each segment not yet solved, from which a start draws one
    segment uniformly.
    """

    replay: Share = 0.0
    """
    The share of starts drawn from `solved` instead of `windows`, where
    `solved` holds at least one segment.
    """

    solved: list[Solved] = []
    """
    Each solved segment's covered steps, from which a replayed start draws
    one segment and then one of its steps uniformly.
    """
