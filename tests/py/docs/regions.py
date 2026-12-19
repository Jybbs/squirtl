"""
Pins how `Region` writes each table into a page, covering the pages it
finds, a table written between its pair of markers in place of what the pair
held, the tables of the addresses and the flags, the table of the states
runs' truncated episodes ended in, each table of the identity and a name it
does not table, and a marker left unpaired, how `Page` writes the parts of
a command's page around its own prose, covering a page not yet written and
markers naming other parts, and how `Summary` writes the README's sentence
on the results, covering a README holding no marker.
"""

from collections.abc    import Callable, Mapping
from importlib.metadata import metadata
from pathlib            import Path
from pytest             import mark, param, raises
from types              import SimpleNamespace

from squirtl.agent.schemas import Algorithm
from squirtl.cli           import app
from squirtl.docs.commands import Command
from squirtl.docs.regions     import (
    Page, Region, Summary, ending_rows, held_rows, identity_table, table
)
from squirtl.docs.results     import Results, Stop, WindowComparison, WindowRun
from squirtl.identity.schemas import Identity
from squirtl.reward.schemas   import Event

IDENTITY = Identity.read()
"""
The identity the package declares, which each identity table reads.
"""

STOP = Command.read(app, ("stop",))
"""
The parts of the page of `squirtl stop`, a command taking a setting.
"""

TRAIN = Command.read(app, ("train",))
"""
The page of `squirtl train`, whose settings each table lists.
"""


@mark.parametrize("field", ["palette", "marks"])
def test_a_name_the_identity_tables_no_part_of_fails(field: str):
    """
    Pins that a marker naming no part of the identity a table lays out, the
    project marks among them, fails the write by name, rather than writing
    another part's table in its place.
    """
    with raises(ValueError, match=f"no identity table is named {field}"):
        identity_table(field, IDENTITY)


@mark.parametrize(
    ("name", "rows"),
    [
        param(
            "symbols",
            [
                "| `0xC3A0` | `wTileMap` |", "| `0xCC2F` | `wPlayerMonNumber` |",
                "| `0xCD6B` | `wJoyIgnore` |", "| `0xD014` | `wBattleMon` |",
                "| `0xD057` | `wIsInBattle` |", "| `0xD163` | `wPartyCount` |",
                "| `0xD16B` | `wPartyMons` |", "| `0xD35E` | `wCurMap` |",
                "| `0xD361` | `wYCoord` |", "| `0xD362` | `wXCoord` |",
                "| `0xD5F0` | `wOaksLabCurScript` |",
                "| `0xD5F1` | `wPalletTownCurScript` |",
                "| `0xD747` | `wEventFlags` |"
            ],
            id = "symbols"
        ),
        param(
            "events",
            [
                "| `EVENT_OAK_APPEARED_IN_PALLET` | `0x27` |",
                "| `EVENT_FOLLOWED_OAK_INTO_LAB` | `0x00` |",
                "| `EVENT_OAK_ASKED_TO_CHOOSE_MON` | `0x21` |",
                "| `EVENT_GOT_STARTER` | `0x22` |",
                "| `EVENT_BATTLED_RIVAL_IN_OAKS_LAB` | `0x23` |",
                "| `EVENT_GOT_OAKS_PARCEL` | `0x39` |",
                "| `EVENT_GOT_POKEDEX` | `0x25` |"
            ],
            id = "events"
        )
    ]
)
def test_the_addresses_and_the_flags_are_tabled_in_their_order(
    name : str,
    rows : list[str]
):
    """
    Pins the rows of the table of the addresses `Symbol` declares, each
    beside its label in the order of the address, and of the flags `Event`
    declares, each beside its index in the order the opening sets them.
    """
    assert table(name, TRAIN).splitlines()[2:] == rows


def test_a_page_keeps_its_prose_and_rewrites_each_part(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Asserts that rewriting a command's page puts each part of its command in
    place of what its pair of markers held while the prose before, between,
    and after the pairs stays as it was.
    """
    checkout(
        {
            "docs/pages/commands/stop.md": (
                "Above\n<!-- help -->\nstale\n<!-- /help -->\n\nBetween\n\n"
                "<!-- settings -->\n<!-- /settings -->\nBelow\n"
            )
        }
    )

    assert Page.read(STOP).written(STOP) == (
        "Above\n<!-- help -->\n\n" + STOP.parts["help"]
        + "\n\n<!-- /help -->\n\nBetween\n\n<!-- settings -->\n\n"
        + STOP.parts["settings"] + "\n\n<!-- /settings -->\nBelow\n"
    )


def test_a_page_not_yet_written_holds_each_part_of_its_command(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the page of a command with no file yet holds the help part and
    then the settings part, each between its pair of markers, and no prose.
    """
    checkout({})

    assert Page.read(STOP).written(STOP) == (
        "<!-- help -->\n\n" + STOP.parts["help"] + "\n\n<!-- /help -->\n\n"
        "<!-- settings -->\n\n" + STOP.parts["settings"]
        + "\n\n<!-- /settings -->\n"
    )


def test_a_pair_of_endings_markers_takes_the_table_of_the_states_runs_ended_in():
    """
    Asserts that a page's pair of `endings` markers holds the table of the
    states the committed runs' truncated episodes ended in once written,
    under its seven headings.
    """
    region = Region(path=Path("page.md"), text="<!-- endings -->\n<!-- /endings -->\n")

    assert region.written(TRAIN) == (
        "<!-- endings -->\n\n" + table("endings", TRAIN) + "\n\n<!-- /endings -->\n"
    )
    assert table("endings", TRAIN).splitlines()[0] == (
        "| **Run** | **Agent** | **Last flag** | **Map** | **Scene** "
        "| **Episodes** | **Ignoring the joypad** |"
    )


def test_a_pair_of_held_markers_takes_the_table_of_window_runs():
    """
    Asserts that a page's pair of `held` markers holds the table of first
    evaluations reaching 29 of 30 across bedroom, moving-window, and
    held-window PPO runs once written, under its five headings.
    """
    region = Region(path=Path("page.md"), text="<!-- held -->\n<!-- /held -->\n")

    assert region.written(TRAIN) == (
        "<!-- held -->\n\n" + table("held", TRAIN) + "\n\n<!-- /held -->\n"
    )
    assert table("held", TRAIN).splitlines()[0] == (
        "| **Seed** | **Bedroom** | **Moving Windows** | **Held Windows** "
        "| **Held Run** |"
    )


def test_a_pair_of_identity_markers_takes_the_table_of_its_field():
    """
    Asserts that a page's pair of `identity:<field>` markers holds the table
    of that field of the identity once written.
    """
    region = Region(
        path = Path("page.md"),
        text = "<!-- identity:faces -->\n<!-- /identity:faces -->\n"
    )

    assert region.written(TRAIN) == (
        "<!-- identity:faces -->\n\n" + identity_table(
            "faces",
            IDENTITY
        ) + "\n\n<!-- /identity:faces -->\n"
    )


def test_a_pair_of_symbols_markers_takes_the_table_of_the_addresses():
    """
    Asserts that a page's pair of `symbols` markers holds the table of the
    addresses once written.
    """
    region = Region(path=Path("page.md"), text="<!-- symbols -->\n<!-- /symbols -->\n")

    assert region.written(TRAIN) == (
        "<!-- symbols -->\n\n" + table("symbols", TRAIN) + "\n\n<!-- /symbols -->\n"
    )


@mark.parametrize(
    ("text", "line"),
    [
        param(
            "<!-- settings:reward -->\n\n<!-- /settings:agent -->\n",
            3,
            id = "another-subject"
        ),
        param(
            "<!-- /settings:reward -->\n<!-- settings:reward -->\n",
            2,
            id = "closed-first"
        ),
        param(
            "<!-- /settings:reward -->\n<!-- /settings:reward -->\n",
            2,
            id = "closed-twice"
        ),
        param("<!-- symbols -->\n<!-- /events -->\n", 2, id="another-table"),
        param("x\n<!-- settings:reward -->\n", 2, id="never-closed"),
        param(
            "<!-- settings:reward -->\n<!-- settings:reward -->\n",
            2,
            id = "opened-twice"
        )
    ]
)
def test_an_unpaired_marker_names_its_page_and_line(text: str, line: int):
    """
    Pins that a marker which is not an opening followed by its own closing
    fails before any table is written, naming the page and the line.
    """
    with raises(SyntaxError, match=r"^`page\.md` holds an unpaired marker") as raised:
        Region(path=Path("page.md"), text=text).written(TRAIN)

    assert (raised.value.filename, raised.value.lineno) == ("page.md", line)


def test_each_pair_takes_its_subjects_table_in_place_of_what_it_held():
    """
    Asserts that each pair of markers holds its subject's table once
    written, whatever it held before, and that the text around each pair
    stays as it was.
    """
    region = Region(
        path = Path("page.md"),
        text = (
            "Before\n<!-- settings:reward -->\nstale\n<!-- /settings:reward -->\n"
            "Between\n<!-- settings:seed -->\n<!-- /settings:seed -->\nAfter\n"
        )
    )

    assert region.written(TRAIN) == (
        "Before\n<!-- settings:reward -->\n\n" + TRAIN.table("--reward.")
        + "\n\n<!-- /settings:reward -->\nBetween\n<!-- settings:seed -->\n\n"
        + TRAIN.table("--seed.") + "\n\n<!-- /settings:seed -->\nAfter\n"
    )


@mark.parametrize(
    ("field", "row"),
    [
        param(
            "colors",
            f"| `primary` | Denim | `#3d6fd0` | {IDENTITY.colors['primary'].purpose} |",
            id = "colors"
        ),
        param(
            "neutrals",
            f"| `ground` | Athens Gray | `#f3f4f7` "
            f"| {IDENTITY.neutrals['ground'].purpose} |",
            id = "neutrals"
        ),
        param(
            "ramp",
            "| `deep` | Denim Deep | `#294e95` | 22% black | 7.29:1 | 2.23:1 "
            f"| {IDENTITY.ramp['deep'].purpose} |",
            id = "ramp"
        ),
        param(
            "hues",
            "| Fern | Mirage | Shade 1 | `#1a282c` | 88% Mirage | 1.18:1 |",
            id = "hues"
        ),
        param("order", "| 1 | Denim | `#3d6fd0` | `agent` |", id="order"),
        param("sections", "| Methods | Indigo | `#5d05a4` |", id="sections"),
        param(
            "faces",
            f"| Code | {IDENTITY.faces.code.family} | Code, figures, labels, and chips "
            f"| `{IDENTITY.faces.code.axes}` "
            f"| {', '.join(IDENTITY.faces.code.fallback)} |",
            id = "faces"
        ),
        param(
            "logo",
            "| The dot still ahead | Denim Pale `#92b1e8` | Denim Night `#162d5b` |",
            id = "logo"
        ),
        param(
            "hues",
            "| Fern | Mirage | Text | `#5cb878` | None | 7.33:1 |",
            id = "hues-text"
        ),
        param(
            "hues",
            "| Heath | Athens Gray | Text | `#815e6e` | 33% Mirage | 5.08:1 |",
            id = "hues-text-mixed"
        ),
        param(
            "hues",
            "| Denim | Athens Gray | Text | `#294e95` | 22% black | 7.29:1 |",
            id = "hues-text-link"
        ),
        param(
            "logo",
            "| The first third, oldest | Denim Mid `#7097df` | Denim Deep `#294e95` |",
            id = "logo-oldest"
        ),
        param(
            "tagline",
            f"| Byline | {metadata('squirtl')['Summary']} |",
            id = "tagline"
        ),
        param("tagline", f"| Tagline | {IDENTITY.tagline} |", id="tagline-tagline")
    ]
)
def test_each_identity_table_rows_its_part_of_the_identity(field: str, row: str):
    """
    Pins a row of each table the identity lays out to the figures and the
    names its declaration holds, the contrast each step stands at on its
    ground among them.
    """
    assert row in identity_table(field, IDENTITY).splitlines()


def test_only_a_page_holding_a_marker_is_a_region(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the pages under `docs/pages/` holding a marker are read, in
    the order of their paths, and a page holding none is left out.
    """
    checkout(
        {
            "docs/pages/a/a.md"   : "<!-- settings:seed -->\n<!-- /settings:seed -->\n",
            "docs/pages/b.md"     : "<!-- events -->\n<!-- /events -->\n",
            "docs/pages/plain.md" : "# Plain\n"
        }
    )

    assert [region.path for region in Region.every()] == [
        Path("docs/pages/a/a.md"),
        Path("docs/pages/b.md")
    ]


def test_the_endings_table_rows_each_state_a_run_ended_in():
    """
    Asserts that the endings table gives each state a run's truncated
    episodes ended in a row naming the run and its agent, the last flag,
    the map and scene in hexadecimal, the episodes, and those ignoring the
    joypad, and reads each cell of an outcome recorded without an ending as
    not recorded and a map with no scene as none.
    """
    run = SimpleNamespace(
        agent      = Algorithm.PPO,
        curriculum = True,
        name       = "run",
        seed       = 4,
        stops      = (
            Stop(
                count    = 3,
                flag     = Event.EVENT_FOLLOWED_OAK_INTO_LAB,
                ignoring = 2,
                map      = 0x28,
                scene    = 4
            ),
            Stop(
                count    = 2,
                flag     = None,
                ignoring = 0,
                map      = 0x01,
                scene    = None
            ),
            Stop(
                count    = 1,
                flag     = None,
                ignoring = 0,
                map      = None,
                scene    = None
            )
        )
    )

    bedroom = SimpleNamespace(
        agent      = Algorithm.PPO,
        curriculum = False,
        name       = "other",
        seed       = 4,
        stops      = (
            Stop(
                count    = 1,
                flag     = None,
                ignoring = 0,
                map      = 0x01,
                scene    = None
            ),
        )
    )

    assert list(ending_rows([bedroom])) == [
        ("`other`", "PPO, bedroom, seed 4", "none", "`0x01`", "none", "1", "0")
    ]
    assert list(ending_rows([run])) == [
        (
            "`run`", "PPO, curriculum, seed 4", "`EVENT_FOLLOWED_OAK_INTO_LAB`",
            "`0x28`", "`0x04`",
            "3", "2"
        ),
        ("`run`", "PPO, curriculum, seed 4", "none", "`0x01`", "none", "2", "0"),
        (
            "`run`", "PPO, curriculum, seed 4", "none", "not recorded",
            "not recorded", "1", "not recorded"
        )
    ]


def test_the_held_table_rows_each_seed_across_window_rules():
    """
    Asserts that the held-windows table formats each seed's first evaluation
    reaching 29 of 30 with commas, reads a run reaching none as `not
    reached`, reads a missing run as `not recorded` and `none`, and quotes
    each held run's directory name.
    """
    comparison = WindowComparison(
        bedroom = (
            WindowRun(first_reached=507_904, name="b1", seed=1),
            WindowRun(first_reached=262_144, name="b2", seed=2)
        ),
        held = (
            WindowRun(first_reached=507_904, name="h1", seed=1),
            WindowRun(first_reached=None, name="h3", seed=3)
        ),
        moving = (
            WindowRun(first_reached=753_664, name="m1", seed=1),
            WindowRun(first_reached=1_015_808, name="m2", seed=2)
        )
    )

    assert list(held_rows(comparison)) == [
        ("1", "507,904", "753,664", "507,904", "`h1`"),
        ("2", "262,144", "1,015,808", "not recorded", "none"),
        ("3", "not recorded", "not recorded", "not reached", "`h3`")
    ]


@mark.parametrize(
    ("text", "names", "line"),
    [
        param("# `squirtl stop`\n", "nothing", None, id="no-markers"),
        param("x\n<!-- help -->\n<!-- /help -->\n", "help", 2, id="settings-missing"),
        param(
            "<!-- settings -->\n<!-- /settings -->\n<!-- help -->\n<!-- /help -->\n",
            "settings, help",
            1,
            id = "out-of-order"
        ),
        param(
            "<!-- help -->\n<!-- /help -->\n<!-- help -->\n<!-- /help -->\n"
            "<!-- settings -->\n<!-- /settings -->\n",
            "help, help, settings",
            1,
            id = "repeated"
        )
    ]
)
def test_a_page_whose_markers_name_other_parts_is_refused(
    line  : int | None,
    names : str,
    text  : str
):
    """
    Pins that a command's page whose pairs of markers do not name the parts
    of its command in order, each once, fails before any part is written,
    naming the page, the pairs it holds, and the line of its first marker.
    """
    with raises(
        SyntaxError,
        match = f"^`page.md` holds markers naming {names} rather than help, settings"
    ) as raised:
        Page(path=Path("page.md"), text=text).written(STOP)

    assert (raised.value.filename, raised.value.lineno) == ("page.md", line)


@mark.parametrize(
    "files",
    [
        param({}, id="missing"),
        param({".github/README.md": "# SquiRtL\n"}, id="no-markers")
    ]
)
def test_a_readme_holding_no_marker_holds_no_summary(
    checkout : Callable[[Mapping[str, str]], None],
    files    : Mapping[str, str]
):
    """
    Pins that a checkout whose README is missing or holds no marker yields
    no summary to write.
    """
    checkout(files)

    assert [*Summary.found(Results.read())] == []


def test_the_logo_table_closes_on_the_color_each_game_boy_shade_takes():
    """
    Pins the logo's table to close on the Game Boy's four shades, each
    beside the color of the identity a sprite takes for it.
    """
    assert identity_table("logo", IDENTITY).splitlines()[-4:] == [
        f"| {shade} | {IDENTITY.palette[token].name} `{IDENTITY.palette[token].hex}` |"
        for shade, token in enumerate(IDENTITY.logo.shades)
    ]


def test_the_summary_links_the_comparison_before_its_sentence(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the README's pair of markers holds the link to the site's page
    setting each agent against random presses at the package's `Homepage`
    before the sentence on the results, whatever it held before, the prose
    around it kept.
    """
    checkout(
        {
            ".github/README.md":
                "# SquiRtL\n\n<!-- results -->\nstale\n<!-- /results -->\n"
        }
    )
    results   = Results.read()
    [summary] = Summary.found(results)

    assert summary.written(TRAIN) == (
        "# SquiRtL\n\n<!-- results -->\n\n"
        "**[Against Random Presses](https://squirtl.fyi/results/comparison)** "
        f"{results.summary}\n\n<!-- /results -->\n"
    )
