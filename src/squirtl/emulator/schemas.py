"""
Defines the records the emulator reads:

- `Record`, the frozen base every subject's records build on,
  `UnitInterval`, the 0-to-1 float bounding a probability or a reward, and
  `Range`, the least and the most of a count or a move a setting bounds
- `processors`, the count a setting of worker processes defaults to, and
  `failures`, the wording of each field a validation refuses
- `Button`, `Edition`, and `Symbol`, the buttons a step presses, the
  release a run plays, and the addresses it reads in the game's memory
- `Cartridge`, the ROM a run boots, `EmulatorSettings`, and `Pokemon`, one
  Pokémon in the player's party
"""

from collections.abc import Iterator
from enum            import IntEnum, StrEnum, auto
from functools       import cached_property
from hashlib         import sha1
from os              import process_cpu_count
from pathlib         import Path
from pydantic        import AfterValidator, BaseModel, Field, PositiveInt, ValidationError, model_validator
from typing          import Annotated, NamedTuple, Self

type Range[T]     = Annotated[tuple[T, T], AfterValidator(ascending)]
type UnitInterval = Annotated[float, Field(ge=0, le=1)]


class Button(StrEnum):
    """
    The buttons a step presses, meaning A, B, and the four directions, each
    member's value the name `PyBoy.button` takes for it.
    """

    A     = auto()
    B     = auto()
    DOWN  = auto()
    LEFT  = auto()
    RIGHT = auto()
    UP    = auto()


class Edition(StrEnum):
    """
    The English release of the game a run plays, Pokémon Blue, valued at the
    SHA-1 digest pret/pokered's README lists for its ROM.
    """

    BLUE = "d7037c83e1ae5b39bde3c30787637ba1d4c48ce2"


class Pokemon(NamedTuple):
    """
    One Pokémon in the player's party, read from its `party_struct`
    in `wPartyMons` and, for the one sent out in a battle, its HP from
    `wBattleMon`.
    """

    hp: int
    """
    The current HP, a big-endian 16-bit integer at offset `$01` of
    `party_struct` or of `wBattleMon`.
    """

    level: int
    """
    The level, the byte at offset `$21` of `party_struct`.
    """

    max_hp: int
    """
    The maximum HP, a big-endian 16-bit integer at offset `$22` of
    `party_struct`.
    """


class Record(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The base of a frozen record, which refuses a key no field declares and
    an assignment once built, and takes the docstring beneath each field as
    that field's description.
    """


class Symbol(IntEnum):
    """
    The addresses in the game's memory the package reads, each named for
    its `ram/wram.asm` label in pret/pokered and valued at the address its
    Pokémon Blue symbol file gives:

    - `W_BATTLE_MON`, the first byte of the struct of the player's
      Pokémon in battle, its species first and its HP after
    - `W_CUR_MAP`, the map the player stands on
    - `W_EVENT_FLAGS`, the first byte of the event flag array
    - `W_IS_IN_BATTLE`, 1 in a wild battle, 2 in a trainer's, and $FF,
      pret/pokered's `LOST_BATTLE`, once a battle is lost until the
      blackout clears it
    - `W_JOY_IGNORE`, the buttons the game ignores, nonzero while a scene
      holds the player's, as Oak's walk to the player in Pallet Town does
    - `W_OAKS_LAB_CUR_SCRIPT` and `W_PALLET_TOWN_CUR_SCRIPT`, the scene
      each of the two maps plays
    - `W_PARTY_COUNT`, the Pokémon in the player's party
    - `W_PARTY_MONS`, the first byte of the party's structs, one of
      `PARTYMON_STRUCT_LENGTH` bytes for each Pokémon, its species first,
      its HP after, and its level and maximum HP at `$21` and `$22`
    - `W_PLAYER_MON_NUMBER`, the index in the party of the player's
      Pokémon in battle
    - `W_TILE_MAP`, the first of the 20 by 18 tiles the game last drew
      beneath the sprites, a row at a time
    - `W_X_COORD` and `W_Y_COORD`, the player's square of 2x2 tiles on the
      current map
    """

    W_BATTLE_MON             = 0xD014
    W_CUR_MAP                = 0xD35E
    W_EVENT_FLAGS            = 0xD747
    W_IS_IN_BATTLE           = 0xD057
    W_JOY_IGNORE             = 0xCD6B
    W_OAKS_LAB_CUR_SCRIPT    = 0xD5F0
    W_PALLET_TOWN_CUR_SCRIPT = 0xD5F1
    W_PARTY_COUNT            = 0xD163
    W_PARTY_MONS             = 0xD16B
    W_PLAYER_MON_NUMBER      = 0xCC2F
    W_TILE_MAP               = 0xC3A0
    W_X_COORD                = 0xD362
    W_Y_COORD                = 0xD361

    @property
    def label(self) -> str:
        """
        Spells the member's name as its `ram/wram.asm` label, `wCurMap`
        for `W_CUR_MAP`.
        """
        return "w" + "".join(map(str.capitalize, self.name.split("_")[1:]))


class Cartridge(Record):
    """
    The ROM a run boots, read from the file the user supplies and refused
    unless its SHA-1 digest is one `Edition` lists.
    """

    data: Annotated[bytes, Field(repr=False)]
    """
    The bytes of the ROM, which `GameBoy.boot` hands PyBoy in place of the
    path they were read from.
    """

    path: Path
    """
    The file the ROM was read from.
    """

    @cached_property
    def digest(self) -> str:
        """
        Hashes `data` through SHA-1.

        Returns:
            The digest as 40 lowercase hexadecimal digits, the form pret/pokered
            lists.
        """
        return sha1(self.data).hexdigest()

    @property
    def edition(self) -> Edition:
        """
        Names the release whose ROM the cartridge holds.
        """
        return Edition(self.digest)

    @classmethod
    def read(cls, path: Path) -> Self:
        """
        Reads the ROM in the file at `path`.

        Raises:
            FileNotFoundError: Where no file sits at `path`.
            ValidationError: Where the file's digest names no release
                             `Edition` lists.
        """
        return cls(data=path.read_bytes(), path=path)

    @model_validator(mode="after")
    def verify(self) -> Self:
        """
        Refuses a ROM whose digest `Edition` does not list, naming the file
        it was read from.

        Raises:
            ValueError: Where the digest names no release `Edition` lists,
                        which Pydantic raises as a `ValidationError`.
        """
        if self.digest not in Edition:
            raise ValueError(
                f"{self.path} is not the English Pokémon Blue ROM a run plays, "
                f"since its SHA-1 is {self.digest} where pret/pokered lists "
                f"{' or '.join(Edition)}"
            )

        return self


class EmulatorSettings(Record):
    """
    The settings the emulator reads, each a field of `RunSettings.emulator`
    and a key under `[tool.squirtl.emulator]` in `pyproject.toml`.
    """

    cartridge: Path = Path("data/rom.gb")
    """
    The file holding the user's own ROM of the English Pokémon Blue, refused
    unless its SHA-1 is the one pret/pokered lists.
    """

    hold: PositiveInt = 2
    """
    The frames a press holds its button down, since pret/pokered's
    `OverworldLoop` calls `DelayFrame` twice before each `JoypadOverworld`,
    so the overworld reads the joypad every second frame and misses a press
    held for one frame that falls between two reads.
    """

    open_window: bool = False
    """
    Whether PyBoy draws the last frame of each step in an SDL2 window,
    pacing the steps at sixty a second, where otherwise a run draws nothing
    and advances as fast as the machine allows.
    """

    @property
    def window(self) -> str:
        """
        Names the window PyBoy draws the game in, meaning `SDL2` where
        `open_window` is set and otherwise `null`, which draws nothing.
        """
        return "SDL2" if self.open_window else "null"


def ascending[T: float](bounds: tuple[T, T]) -> tuple[T, T]:
    """
    Refuses a range whose least passes its most, returning `bounds` as they
    are otherwise.

    Raises:
        ValueError: Where it does, which Pydantic raises as a
                    `ValidationError` naming the field.
    """
    if bounds[0] > bounds[1]:
        raise ValueError(f"the least of {bounds[0]} passes the most of {bounds[1]}")

    return bounds


def failures(error: ValidationError) -> Iterator[str]:
    """
    Words each field `error` refuses as the location Pydantic gives it, or
    the record's root where it gives none, beside Pydantic's message.
    """
    for problem in error.errors(include_url=False):
        location = ".".join(map(str, problem["loc"]))

        yield (
            "at "
            + (f"`{location}`" if location else "its root")
            + f" with {problem['msg']!r}"
        )


def processors() -> int:
    """
    Reads the CPUs the process may use, or 1 where Python cannot tell.
    """
    return process_cpu_count() or 1
