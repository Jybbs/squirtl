"""
Defines `GameBoy`, which runs a verified cartridge through PyBoy, beside
the protocols naming the PyBoy members it calls: `Emulator`, `GameWrapper`,
`Memory`, and `Screen`.
"""

from collections.abc import Sequence
from contextlib      import AbstractContextManager
from hashlib         import sha256
from io              import BytesIO
from numpy           import ndarray
from pyboy           import PyBoy
from typing          import BinaryIO, Protocol, Self

from squirtl.emulator.schemas import Button, Cartridge, EmulatorSettings, Pokemon, Symbol


class GameWrapper(Protocol):
    """
    The members of `PyBoy.game_wrapper` that `GameBoy` calls.
    """

    def _set_timer_div(self, timer_div: int | None):
        """
        Writes `timer_div` into DIV, keeping the low byte of the counter
        beneath it.
        """

    def reset_game(self, timer_div: int | None = None):
        """
        Loads the state `start_game` saved, then writes `timer_div` into
        DIV.
        """

    def start_game(self, timer_div: int | None = None):
        """
        Plays the intro to the first playable state and saves it, then
        writes `timer_div` into DIV.
        """


class Memory(Protocol):
    """
    The view of the game's memory that `PyBoy.memory` holds.
    """

    def __getitem__(self, address: int | slice, /) -> int | Sequence[int]:
        """
        Reads the byte at `address`, or each byte of a `slice` of addresses.
        """


class Screen(Protocol):
    """
    The members of `PyBoy.screen` that `GameBoy` reads.
    """

    ndarray: ndarray
    """
    The frame PyBoy last rendered, a `(144, 160, 4)` array of `uint8` RGBA
    values that each rendered frame overwrites.
    """


class Emulator(Protocol):
    """
    The members of `PyBoy` that `GameBoy` calls.
    """

    game_wrapper : GameWrapper
    memory       : Memory
    screen       : Screen

    def button(self, input: str, delay: int = 1):
        """
        Presses the button `input` names for the next `delay` frames.
        """

    def load_state(self, file_like_object: BinaryIO):
        """
        Reads the whole state of the emulator from `file_like_object`, the
        rendered screen included.
        """

    def save_state(self, file_like_object: BinaryIO):
        """
        Writes the whole state of the emulator into `file_like_object`.
        """

    def stop(self, save: bool):
        """
        Stops the emulator, writing the cartridge's battery RAM only where
        `save` is set.
        """

    def tick(self, count: int = 1, render: bool = True, sound: bool = True) -> bool:
        """
        Advances `count` frames, rendering the last only where `render` is
        set and sampling its sound only where `sound` is.
        """


class GameBoy(AbstractContextManager):
    """
    The console running a verified cartridge through the emulator it
    composes, pressing at most one button a step and reading the game's
    memory.
    """

    def __exit__(self, *raised: object):
        """
        Closes the console on leaving a `with` block, whether or not the
        block raised.
        """
        self.close()

    def __init__(self, emulator: Emulator, settings: EmulatorSettings):
        """
        Composes `emulator`, `PyBoy` or a test's stand-in, pressing for the
        `hold` that `settings` names.
        """
        self.emulator = emulator
        self.settings = settings

    @property
    def digest(self) -> str:
        """
        Hashes the whole state of the console as `state` reads it, which is
        the same after every `reset` at one `timer_div`.

        Returns:
            The hex digest of the state's SHA-256.
        """
        return sha256(self.state).hexdigest()

    @property
    def fainted(self) -> bool:
        """
        Reads whether the player holds a party whose every Pokémon has no HP
        left, as pret/pokered's `AnyPartyAlive` finds before a blackout.
        """
        return bool(party := self.party) and not any(mon.hp for mon in party)

    @property
    def grayscale(self) -> ndarray:
        """
        Copies the red channel of the frame the emulator last rendered,
        which holds that frame in gray. PyBoy draws a cartridge made for
        the original Game Boy, as Pokémon Blue is, in the four grays of its
        default `color_palette`, each with equal red, green, and blue, until
        the `c` key in an open window cycles it to a colored palette.

        Returns:
            A `(144, 160)` array of `uint8`, which no later frame overwrites.
        """
        return self.emulator.screen.ndarray[..., 0].copy()

    @property
    def party(self) -> tuple[Pokemon, ...]:
        """
        Reads each Pokémon in the player's party, up to pret/pokered's
        `PARTY_LENGTH` of six, from its `party_struct` of
        `PARTYMON_STRUCT_LENGTH` ($2C) bytes in `wPartyMons`: its HP at
        `$01`, its level at `$21`, and its maximum HP at `$22`. In a battle
        once `LoadBattleMonFromParty` has written `wBattleMon`'s species,
        the Pokémon `wPlayerMonNumber` names reads its HP from `wBattleMon`,
        since the party's copy holds the HP of the turn before until
        `RemoveFaintedPlayerMon`, whereas `InitBattleVariables` zeroes
        the species at a battle's start while the HP still holds the last
        battle's.
        """
        fighting = self.read(Symbol.W_IS_IN_BATTLE) and self.read(Symbol.W_BATTLE_MON)
        sent_out = self.read(Symbol.W_PLAYER_MON_NUMBER) if fighting else None

        return tuple(
            Pokemon(
                hp = (
                    self.read_word(Symbol.W_BATTLE_MON, 0x01)
                    if mon == sent_out
                    else self.read_word(Symbol.W_PARTY_MONS, 0x2C * mon + 0x01)
                ),
                level  = self.read(Symbol.W_PARTY_MONS, 0x2C * mon + 0x21),
                max_hp = self.read_word(Symbol.W_PARTY_MONS, 0x2C * mon + 0x22)
            )
            for mon in range(min(self.read(Symbol.W_PARTY_COUNT), 6))
        )

    @property
    def screen(self) -> ndarray:
        """
        Copies the frame the emulator last rendered without its alpha
        channel, which PyBoy holds at 255 in every pixel.

        Returns:
            A `(144, 160, 3)` array of `uint8` RGB values, which no later frame
            overwrites.
        """
        return self.emulator.screen.ndarray[..., :3].copy()

    @property
    def state(self) -> bytes:
        """
        Saves the whole state of the console as PyBoy writes it, which
        `load` loads again.
        """
        with BytesIO() as saved:
            self.emulator.save_state(saved)

            return saved.getvalue()

    @property
    def tiles(self) -> bytes:
        """
        Copies the 20 by 18 tiles `wTileMap` holds, the background and the
        window the game last drew without the sprites above them.
        """
        return bytes(
            self.emulator.memory[Symbol.W_TILE_MAP : Symbol.W_TILE_MAP + 20 * 18]
        )

    @classmethod
    def boot(cls, cartridge: Cartridge, settings: EmulatorSettings) -> Self:
        """
        Starts PyBoy on the bytes of `cartridge`, which give it no path to a
        `.ram`, `.rtc`, or `.sym` file, with sound off and no window unless
        `settings` opens one. It logs errors alone, since its default level
        warns at every boot that Pillow is missing.
        """
        return cls(
            PyBoy(
                BytesIO(cartridge.data),
                log_level      = "ERROR",
                sound_emulated = False,
                window         = settings.window
            ),
            settings
        )

    def close(self):
        """
        Stops the emulator without saving, since PyBoy's default `stop()`
        writes battery RAM beside the cartridge's path, and for one handed
        over as bytes prints a `TypeError` and keeps running.
        """
        self.emulator.stop(save=False)

    def load(self, state: bytes):
        """
        Loads `state`, which the `state` property saved, the frame it last
        rendered included.
        """
        with BytesIO(state) as saved:
            self.emulator.load_state(saved)

    def press(self, button: Button | None, frames: int) -> ndarray:
        """
        Presses `button` for the first `hold` frames the settings name,
        or nothing where it is `None`, and advances `frames` frames in one
        tick, rendering only the last.

        Raises:
            ValueError: Where `button` is held for more frames than the
                        press advances, which would carry it into the next
                        tick.

        Returns:
            The last frame in gray, as `grayscale` copies it.
        """
        if button:
            if frames < self.settings.hold:
                raise ValueError(
                    f"a press holds its button for {self.settings.hold} frames, "
                    f"more than the {frames} it advances"
                )

            self.emulator.button(button, self.settings.hold)

        self.emulator.tick(frames)

        return self.grayscale

    def read(self, symbol: Symbol, offset: int = 0) -> int:
        """
        Reads the byte `offset` bytes past the address `symbol` names in
        the game's memory, so an offset into an array such as `wEventFlags`
        reads the byte at that index.
        """
        return self.emulator.memory[symbol + offset]

    def read_word(self, symbol: Symbol, offset: int = 0) -> int:
        """
        Reads the big-endian 16-bit unsigned integer starting `offset`
        bytes past the address `symbol` names in the game's memory, as
        pret/pokered stores a Pokémon's HP and maximum HP.
        """
        return self.read(symbol, offset) << 8 | self.read(symbol, offset + 1)

    def reset(self, timer_div: int):
        """
        Loads the state `start` saved and writes `timer_div` into DIV,
        the counter pret/pokered's `Random_` reads into the game's random
        numbers each frame.
        """
        self.emulator.game_wrapper.reset_game(timer_div)

    def set_div(self, timer_div: int):
        """
        Writes `timer_div` into DIV through the method `reset` calls inside
        PyBoy's game wrapper, the one way to set it, since a write to its
        address in memory clears it.
        """
        self.emulator.game_wrapper._set_timer_div(timer_div)

    def start(self):
        """
        Plays the intro to Blue's bedroom through PyBoy's game wrapper,
        which renders none of the intro's frames and saves the state the
        intro leaves for `reset`, writing 0 into DIV until `reset` writes
        each episode's `timer_div`.

        The wrapper takes the first preset on both naming screens, BLUE for
        the player and RED for the rival.
        """
        # `start_game` navigates the naming screens of Pokémon Blue alone.
        self.emulator.game_wrapper.start_game(0)
