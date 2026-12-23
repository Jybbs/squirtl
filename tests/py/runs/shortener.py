"""
Pins `Shortener` cutting the detours out of a demonstration, covering:

- The stretches cut from marks, from each step to the last sharing its mark,
  none where a battle is under way and none overlapping another
- A cut whose later presses play as before, leaving the shortened presses
  and the step each segment ends at
- A cut that changes the game's random numbers so that a later press plays
  another square, rejoined by a search over presses at a later step, and
  dropped where the search's bound passes first or the rejoin would
  lengthen the demonstration
- The shortened presses played from Blue's bedroom, reaching the goal with
  every flag in the order the demonstration sets them
- Marks reading a battle under way from the console, where the search
  distinguishes separate states at one mark
- An uncut replay refused where it disagrees with its marks, and shortened
  presses refused where they set different flags or end short of the goal
- A rejoin that reaches the goal before it finds its mark, leaving no
  presses after the goal in the recording
- The steps the curriculum would train, including its first and last
  batches, and the first setting of each flag the reward pays
"""

from collections.abc import Callable
from pytest          import MonkeyPatch, approx, mark, param, raises

from squirtl.emulator.schemas      import Cartridge
from squirtl.environment.overworld import Overworld
from squirtl.environment.schemas   import EnvironmentSettings, Recording
from squirtl.reward.schemas        import Event, Position
from squirtl.runs.schemas          import Episode
from squirtl.runs.settings         import CurriculumSettings, RunSettings
from squirtl.runs.shortener        import Mark, Shortener, Shortening

A, LEFT, RIGHT, UP = 1, 4, 5, 6
"""
The action of each press `Overworld.presses` lists that the walk of `maze`
moves the player by or leaves in place.
"""

LOOP = bytes([RIGHT, LEFT, A]) + bytes([RIGHT]) * 8
"""
The presses of a demonstration that leave the player where it began after
three presses and then walk eight squares to the goal.
"""


def at(x: int, *flags: Event, battling: bool = False) -> Mark:
    """
    Builds the mark of the square at column `x` of row 0 of map 0 with
    `flags` set.
    """
    return Mark(
        battling = battling,
        flags    = frozenset(flags),
        position = Position(map=0, x=x, y=0)
    )


def playing(cartridge: Cartridge, buttons_only: bool = False) -> Overworld:
    """
    Builds the overworld of `cartridge` that plays toward
    `EVENT_FOLLOWED_OAK_INTO_LAB`, choosing among the six buttons alone
    where `buttons_only` is set.
    """
    settings = RunSettings(
        environment = EnvironmentSettings(
            buttons_only = buttons_only,
            goal         = Event.EVENT_FOLLOWED_OAK_INTO_LAB
        )
    )

    return Overworld(
        cartridge,
        settings.emulator,
        settings.environment,
        settings.reward
    )


def shorten(
    bound         : int,
    cartridge     : Cartridge,
    demonstration : bytes,
    buttons_only  : bool = False
) -> tuple[Shortening, Episode]:
    """
    Shortens `demonstration`, played from the bedroom at a `timer_div` of 0
    toward `EVENT_FOLLOWED_OAK_INTO_LAB`, searching at most `bound` states
    for each rejoin among the presses `playing` chooses from.

    Returns:
        The shortening beside the episode its presses record.
    """
    with playing(cartridge, buttons_only) as overworld:
        shortener  = Shortener(bound, overworld)
        shortening = shortener.shorten(Recording(presses=demonstration, timer_div=0))

        return shortening, shortener.episode(shortening.recording)


def test_a_battle_under_way_is_read_into_the_mark_of_each_step(
    cartridge : Cartridge,
    maze      : Callable[..., None]
):
    """
    Asserts that the marks of a demonstration are battling at each count of
    presses the walk holds a battle at, and at no other.
    """
    maze(0, range(2, 4))

    with playing(cartridge) as overworld:
        marks = Shortener(1, overworld).trace(
            Recording(presses=bytes([RIGHT] * 4), timer_div=0)
        )

    assert [mark.battling for mark in marks] == [False, True, True, False, False]


def test_a_buttons_only_rejoin_searches_the_six_presses(
    cartridge : Cartridge,
    maze      : Callable[..., None]
):
    """
    Asserts that a `buttons_only` rejoin two presses away, which expands
    every action from the first state, finds its presses among the six.
    """
    maze(2)

    # Without the no press, each action sits one place earlier.
    shortening, episode = shorten(
        bound         = 16,
        buttons_only  = True,
        demonstration = bytes(action - 1 for action in LOOP),
        cartridge     = cartridge
    )

    assert (shortening.recording.presses, episode.terminated) == (
        bytes(action - 1 for action in [RIGHT] * 3 + [UP, UP] + [RIGHT] * 5),
        True
    )


@mark.parametrize(
    ("bound", "rows", "presses"),
    [
        param(
            16,
            1,
            bytes([RIGHT] * 3 + [UP] + [RIGHT] * 5),
            id = "a-rejoin-one-press-away"
        ),
        param(
            16,
            2,
            bytes([RIGHT] * 3 + [UP, UP] + [RIGHT] * 5),
            id = "a-rejoin-two-presses-away"
        ),
        param(
            5,
            2,
            bytes([RIGHT] * 3 + [UP, UP] + [RIGHT] * 5),
            id = "a-rejoin-at-the-smallest-bound"
        ),
        param(4, 2, LOOP, id="a-cut-dropped-at-a-bound-one-state-too-small"),
        param(1, 2, LOOP, id="a-cut-dropped-at-the-bound")
    ]
)
def test_a_cut_changing_the_games_random_numbers_rejoins_or_is_dropped(
    bound     : int,
    cartridge : Cartridge,
    maze      : Callable[..., None],
    presses   : bytes,
    rows      : int
):
    """
    Asserts that the cut of three presses, which moves the count of presses
    from odd to even where the player steps onto the column that slips it,
    leaves the presses that walk back to the square it should have reached,
    and leaves the cut out where the search expands no more than the bound
    before finding that square, reaching the goal with each flag in the
    order the demonstration sets them either way.
    """
    maze(rows)

    shortening, episode = shorten(bound, cartridge, LOOP)

    assert (
        shortening.recording.presses,
        list(episode.flags),
        episode.terminated
    ) == (
        presses,
        [Event.EVENT_OAK_APPEARED_IN_PALLET, Event.EVENT_FOLLOWED_OAK_INTO_LAB],
        True
    )


def test_a_cut_leaving_the_later_presses_as_they_played_shortens_each_segment(
    cartridge : Cartridge,
    maze      : Callable[..., None]
):
    """
    Asserts that the stretch of three presses leaving the player where it
    began is cut where no square slips, the eight presses after it playing
    the squares they played before, and that each segment ends three steps
    earlier.
    """
    maze(0)

    shortening, episode = shorten(16, cartridge, LOOP)

    assert (
        shortening.recording.presses, shortening.before,
        shortening.after, episode.terminated
    ) == (bytes([RIGHT]) * 8, [6, 10], [3, 7], True)


@mark.parametrize(
    ("demonstration", "first", "length", "rows"),
    [
        param(LOOP, RIGHT, 10, 2, id="a-rejoin-saving-one-press"),
        param(LOOP[2:], RIGHT, 9, 1, id="a-rejoin-spending-the-press-cut"),
        param(LOOP[2:], A, 9, 2, id="a-rejoin-one-press-too-long")
    ]
)
def test_a_cut_starting_a_battle_is_kept_only_if_the_rejoin_fits(
    cartridge     : Cartridge,
    demonstration : bytes,
    first         : int,
    length        : int,
    maze          : Callable[..., None],
    rows          : int
):
    """
    Asserts that a rejoin through a battle may spend all the presses the cut
    saved. One press more and the original first press stays, with the goal
    reached and the flags set in order either way.
    """
    maze(rows, range(5, 6))

    shortening, episode = shorten(64, cartridge, demonstration)

    assert (
        shortening.recording.presses[0],
        len(shortening.recording.presses),
        list(episode.flags),
        episode.terminated
    ) == (
        first, length,
        [Event.EVENT_OAK_APPEARED_IN_PALLET, Event.EVENT_FOLLOWED_OAK_INTO_LAB],
        True
    )


@mark.parametrize(
    ("initial", "expected"),
    [
        param(False, [0, 4], id="earned-on-the-first-press"),
        param(True, [4], id="set-at-reset")
    ]
)
def test_a_flag_that_clears_and_returns_ends_no_extra_segment(
    cartridge : Cartridge,
    expected  : list[int],
    initial   : bool
):
    """
    Asserts that each paid flag ends a segment only on its first setting and
    that a flag set at reset or past the goal ends none.
    """
    oak = Event.EVENT_OAK_APPEARED_IN_PALLET

    with playing(cartridge) as overworld:
        assert Shortener(1, overworld).ends(
            [
                at(0, oak) if initial else at(0),
                at(1, oak),
                at(2),
                at(3, oak),
                at(4, oak, Event.EVENT_GOT_STARTER),
                at(5, oak, Event.EVENT_FOLLOWED_OAK_INTO_LAB)
            ]
        ) == expected


def test_a_mismatch_with_no_cut_left_is_refused_even_at_a_later_mark(
    cartridge : Cartridge,
    maze      : Callable[..., None]
):
    """
    Asserts that a press reaching the second mark one step early raises
    where no cut could have changed the presses.
    """
    maze(0)

    with playing(cartridge) as overworld, raises(ValueError, match="square at step 1"):
        Shortener(1, overworld).apply(
            [],
            Recording(presses=bytes([RIGHT, A]), timer_div=0),
            [at(0), at(0), at(1)]
        )


def test_a_rejoin_ends_at_the_goal_even_where_the_battle_ends_later(
    cartridge : Cartridge,
    maze      : Callable[..., None]
):
    """
    Asserts that the press ending a battle after the goal stays out of the
    demonstration, which the curriculum plays only to the goal.
    """
    maze(0, range(9, 10))

    shortening, episode = shorten(16, cartridge, LOOP)

    assert (shortening.recording.presses, shortening.after, episode.length) == (
        bytes([RIGHT]) * 8,
        [3, 7],
        8
    )
    assert episode.recording == shortening.recording


def test_an_episode_ending_before_the_goal_is_refused(
    cartridge : Cartridge,
    maze      : Callable[..., None]
):
    """
    Asserts that a playback one press short of the goal produces no episode
    for the curriculum.
    """
    maze(0)

    with playing(cartridge) as overworld, raises(ValueError, match="short of the goal"):
        Shortener(1, overworld).episode(
            Recording(presses=bytes([RIGHT]) * 7, timer_div=0)
        )


def test_each_cut_runs_to_the_last_step_sharing_its_mark_outside_a_battle():
    """
    Asserts that each cut runs from a step to the last that shares its mark
    with none overlapping another, and that two steps sharing a mark under a
    battle make no cut.
    """
    marks = [at(0), at(1), at(0), at(1), at(2), at(2)]
    held  = [at(0, battling=True), at(0, battling=True)]

    assert (Shortener.cuts(marks), Shortener.cuts(held)) == ([(0, 2), (4, 5)], [])


@mark.parametrize(
    "battling",
    [param(False, id="outside-a-battle"), param(True, id="within-a-battle")]
)
def test_only_a_battle_distinguishes_states_at_the_same_mark(battling: bool):
    """
    Asserts that two console states sharing a mark take distinct keys only
    while a battle is under way.
    """
    square = at(0, battling=battling)

    assert (Shortener.key(square, b"a") != Shortener.key(square, b"b")) is battling


@mark.parametrize(
    "demonstration",
    [
        param(bytes([RIGHT]) * 5, id="a-demonstration-short-of-the-goal"),
        param(LOOP, id="presses-setting-fewer-flags-than-the-demonstration")
    ]
)
def test_shortened_presses_in_another_flag_order_or_short_of_the_goal_raise(
    cartridge     : Cartridge,
    demonstration : bytes,
    maze          : Callable[..., None],
    monkeypatch   : MonkeyPatch
):
    """
    Asserts that presses which set fewer of the flags than the demonstration
    does, or end where the goal is unset, raise a `ValueError` in place of
    a recording.
    """
    maze(0)
    monkeypatch.setattr(
        Shortener,
        "apply",
        lambda self, cuts, demonstration, marks: bytes([RIGHT]) * 5
    )

    with raises(ValueError, match="shortened presses"):
        shorten(16, cartridge, demonstration)


@mark.parametrize(
    ("end", "recent", "steps"),
    [
        param(0, 32, 32, id="one-press"),
        param(0, 4, 4, id="one-press-in-a-smaller-batch"),
        param(1, 32, 112, id="two-presses"),
        param(26, 32, 1296, id="the-first-and-last-batches-cost-more"),
        param(27, 32, 1365.12, id="the-quadratic-estimate-costs-more"),
        param(500, 32, 328_000, id="a-long-segment"),
        param(1000, 32, 1_296_000, id="twice-as-long")
    ]
)
def test_the_steps_a_curriculum_trains_cover_the_first_and_last_batches(
    end    : int,
    recent : int,
    steps  : float
):
    """
    Asserts that the first and last batches bound the estimate from below
    until the quadratic cost of moving the window exceeds them.
    """
    assert CurriculumSettings(recent=recent).steps(end) == approx(steps)
