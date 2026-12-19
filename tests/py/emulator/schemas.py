"""
Pins the records the emulator reads, covering:

- The cartridge a read refuses, naming its path, a Pokémon Red ROM refused
  naming Pokémon Blue, the one it reads as an edition, and the repr that
  leaves out its bytes
- The digest each edition holds and the address each symbol holds, against
  what pret/pokered publishes
- The settings refusing a press held for no frames
- The wording of each field a validation refuses, at its location or at
  the record's root
"""

from hashlib  import sha1
from operator import attrgetter
from pathlib  import Path
from pydantic import ValidationError
from pytest   import MonkeyPatch, mark, param, raises
from re       import escape

from squirtl.emulator.schemas import Cartridge, Edition, EmulatorSettings, Symbol, failures


def test_a_missing_cartridge_raises_naming_its_path(tmp_path: Path):
    """
    Asserts that reading a cartridge where no file sits raises an error
    naming the path a run looked in.
    """
    path = tmp_path / EmulatorSettings().cartridge

    with raises(FileNotFoundError, match=escape(str(path))):
        Cartridge.read(path)


def test_a_pokemon_red_rom_is_refused_naming_pokemon_blue(
    monkeypatch : MonkeyPatch,
    rom         : Path
):
    """
    Asserts that a ROM with the SHA-1 pret/pokered lists for the English
    Pokémon Red is refused naming Pokémon Blue as the ROM a run plays, the
    digest patched in since no test may carry that ROM.
    """
    monkeypatch.setattr(Cartridge, "digest", "ea9bcae617fdf159b045185467ae58b2e4a48b9a")

    with raises(
        ValidationError,
        match = "is not the English Pokémon Blue ROM a run plays"
    ):
        Cartridge.read(rom)


def test_a_rom_pret_pokered_does_not_list_is_refused_naming_its_path(rom: Path):
    """
    Asserts that reading a ROM whose SHA-1 pret/pokered does not list raises
    an error naming the file, the digest it holds, and the digest of each
    release `Edition` lists.
    """
    with raises(
        ValidationError,
        match = escape(
            f"{rom} is not the English Pokémon Blue ROM a run plays, since its SHA-1 "
            f"is {sha1(rom.read_bytes()).hexdigest()} where pret/pokered lists "
            f"{Edition.BLUE}"
        )
    ):
        Cartridge.read(rom)


def test_each_edition_holds_the_digest_pret_pokered_lists():
    """
    Asserts that each edition holds the SHA-1 the pret/pokered README lists
    for that release's ROM, and that no other release reads as an edition.
    """
    assert {edition.name: edition.value for edition in Edition} == {
        "BLUE": "d7037c83e1ae5b39bde3c30787637ba1d4c48ce2"
    }


@mark.parametrize("edition", Edition, ids=attrgetter("name"))
def test_a_rom_pret_pokered_lists_reads_as_its_edition(
    edition     : Edition,
    monkeypatch : MonkeyPatch,
    rom         : Path
):
    """
    Asserts that a ROM whose digest pret/pokered lists reads as the edition
    that digest names, the digest standing in for the hash of a ROM no test
    may carry.
    """
    monkeypatch.setattr(Cartridge, "digest", edition.value)

    assert Cartridge.read(rom).edition is edition


def test_each_symbol_holds_the_address_pret_pokered_gives_its_label():
    """
    Asserts that each symbol holds the address that `pokered.sym` and
    `pokeblue.sym`, the symbol files pret/pokered publishes, both give its
    label.
    """
    assert {symbol.name: symbol.value for symbol in Symbol} == {
        "W_BATTLE_MON"             : 0xD014,
        "W_CUR_MAP"                : 0xD35E,
        "W_EVENT_FLAGS"            : 0xD747,
        "W_IS_IN_BATTLE"           : 0xD057,
        "W_JOY_IGNORE"             : 0xCD6B,
        "W_OAKS_LAB_CUR_SCRIPT"    : 0xD5F0,
        "W_PALLET_TOWN_CUR_SCRIPT" : 0xD5F1,
        "W_PARTY_COUNT"            : 0xD163,
        "W_PARTY_MONS"             : 0xD16B,
        "W_PLAYER_MON_NUMBER"      : 0xCC2F,
        "W_TILE_MAP"               : 0xC3A0,
        "W_X_COORD"                : 0xD362,
        "W_Y_COORD"                : 0xD361
    }


def test_each_symbol_spells_its_label():
    """
    Asserts that each symbol spells the `ram/wram.asm` label it is named
    for.
    """
    assert [symbol.label for symbol in Symbol] == [
        "wBattleMon", "wCurMap", "wEventFlags", "wIsInBattle", "wJoyIgnore",
        "wOaksLabCurScript", "wPalletTownCurScript", "wPartyCount", "wPartyMons",
        "wPlayerMonNumber", "wTileMap", "wXCoord", "wYCoord"
    ]


def test_the_repr_of_a_cartridge_names_its_path_and_leaves_out_its_bytes(
    cartridge: Cartridge
):
    """
    Asserts that the repr of a cartridge names the file it was read from and
    leaves out the ROM's bytes.
    """
    assert repr(cartridge) == f"Cartridge(path={cartridge.path!r})"


def test_the_settings_refuse_a_hold_of_no_frames():
    """
    Asserts that a press holding its button for no frames is refused, so
    every press holds its button for one frame at least.
    """
    with raises(ValidationError, match="greater than 0"):
        EmulatorSettings(hold=0)


@mark.parametrize(
    ("value", "worded"),
    [
        param(
            {"hold": 0, "open_window": "maybe"},
            [
                "at `hold` with 'Input should be greater than 0'",
                "at `open_window` with 'Input should be a valid boolean, unable to "
                "interpret input'"
            ],
            id = "two-fields"
        ),
        param(
            [],
            [
                "at its root with 'Input should be a valid dictionary or instance of "
                "EmulatorSettings'"
            ],
            id = "the-root"
        )
    ]
)
def test_a_validation_failure_words_each_field_at_its_location(
    value  : object,
    worded : list[str]
):
    """
    Asserts that each field a validation refuses reads as its location
    in backticks, or the record's root where Pydantic gives none, beside
    Pydantic's message, in the order Pydantic reports them.
    """
    with raises(ValidationError) as raised:
        EmulatorSettings.model_validate(value)

    assert list(failures(raised.value)) == worded
