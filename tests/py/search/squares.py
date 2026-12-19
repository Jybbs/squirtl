"""
Pins `Squares`, the archive of squares reached under each set of
flags, covering:

- Starting on the root particle with an outer-step count of zero
- Keeping the highest-ranked particle reached on each square under each set
  of flags, keeping the first on a tie, and separating one square across
  different sets of flags
- Counting outer steps once per square visited in a step however many
  particles land on it
- Drawing from the squares holding a given set of flags alone, weighted by
  `1 / sqrt(seen + 1)`
- Producing the same entries and the same draws for one seed whichever order
  the squares were reached in, and reloading from a checkpoint's entries
"""

from collections   import Counter
from common.search import particle
from math          import sqrt
from numpy.random  import default_rng
from pytest        import approx

from squirtl.reward.schemas import Event
from squirtl.search.schemas import Square
from squirtl.search.squares import Squares


def test_a_new_archive_holds_the_start_square_seen_zero_times():
    """
    Asserts that a new archive starts with the start particle on its square
    under its flags with an outer-step count of zero.
    """
    start = particle(0)

    assert Squares(start).entries == [Square(particle=start, seen=0)]


def test_an_outer_step_counts_a_square_once_and_keeps_the_highest_ranked_particle():
    """
    Asserts that multiple particles landing on one square in one outer step
    increment its count by one and keep the highest-ranked among them, and
    that a later outer step replaces the particle only on a higher rank.
    """
    squares = Squares(particle(0, x=0))
    first   = particle(1, reward=0.1, score=0.4, x=2)
    better  = particle(2, reward=0.1, score=0.8, x=2)
    tied    = particle(3, reward=0.1, score=0.8, x=2)
    higher  = particle(5, reward=0.2, score=0.1, x=2)

    squares.record([first, better, tied])

    held = squares.cells[frozenset()][first.snapshot.tally.position]

    assert held == Square(particle=better, seen=1)

    squares.record([particle(4, reward=0.0, score=9.0, x=2), tied])

    held = squares.cells[frozenset()][first.snapshot.tally.position]

    assert held == Square(particle=better, seen=2)

    squares.record([higher])

    held = squares.cells[frozenset()][first.snapshot.tally.position]

    assert held == Square(particle=higher, seen=3)


def test_drawing_selects_only_from_squares_holding_the_requested_flags():
    """
    Asserts that drawing for a set of flags returns only a particle from
    squares holding those exact flags, and `None` where no square holds
    them.
    """
    flag    = (Event.EVENT_OAK_APPEARED_IN_PALLET,)
    target  = particle(2, events=flag, reward=0.1, x=3)
    squares = Squares(particle(0, x=0))

    squares.record([particle(1, reward=0.05, x=1), target])

    generator = default_rng(7)

    assert squares.draw(frozenset(flag), generator) == target
    assert squares.draw(frozenset({Event.EVENT_GOT_STARTER}), generator) is None


def test_drawing_weights_each_square_by_the_inverse_square_root_of_seen_plus_one():
    """
    Asserts that repeated draws over squares with distinct outer-step counts
    follow probabilities proportional to `1 / sqrt(seen + 1)`.
    """
    squares = Squares(particle(0, x=0))
    counts  = {
        1 : 0,
        2 : 3,
        3 : 15,
        4 : 99
    }

    squares.load(
        [Square(
            particle = particle(node, x=node),
            seen     = seen
        ) for node, seen in counts.items()]
    )

    generator = default_rng(42)
    draws     = 40_000
    tallied   = Counter(
        squares.draw(frozenset(), generator).node for _ in range(draws)
    )
    weights = {node: 1.0 / sqrt(seen + 1) for node, seen in counts.items()}
    total   = sum(weights.values())

    for node, weight in weights.items():
        assert tallied[node] / draws == approx(weight / total, abs=0.015)


def test_one_seed_draws_the_same_squares_whichever_order_they_were_reached_in():
    """
    Asserts that two archives recording the same squares in opposite orders
    produce identical checkpoint entries and draw the exact same sequence
    under one seed, and that reloading those entries reproduces it too.
    """
    items = [
        Square(particle=particle(1, x=1), seen=1),
        Square(particle=particle(2, x=5), seen=4),
        Square(particle=particle(3, x=9), seen=9)
    ]

    first = Squares(particle(0, x=0))
    first.load(items)

    second = Squares(particle(0, x=0))
    second.load(reversed(items))

    reloaded = Squares(particle(0, x=0))
    reloaded.load(first.entries)

    assert first.entries == second.entries == reloaded.entries

    draws = [
        [archive.draw(frozenset(), default_rng(7)).node for _ in range(1)]
        for archive in (first, second, reloaded)
    ]

    assert draws[0] == draws[1] == draws[2]

    first_rng, second_rng, reloaded_rng = (default_rng(11) for _ in range(3))

    assert [first.draw(frozenset(), first_rng).node for _ in range(50)] == [
        second.draw(frozenset(), second_rng).node for _ in range(50)
    ] == [reloaded.draw(frozenset(), reloaded_rng).node for _ in range(50)]


def test_one_square_under_different_flags_keeps_separate_particles_and_counts():
    """
    Asserts that the same map position reached under two flag sets keeps its
    own highest-ranked particle and outer-step count under each.
    """
    flag    = (Event.EVENT_OAK_APPEARED_IN_PALLET,)
    plain   = particle(1, reward=0.05, x=4)
    flagged = particle(2, events=flag, reward=0.15, x=4)
    squares = Squares(particle(0, x=0))

    squares.record([plain])
    squares.record([plain])
    squares.record([flagged])

    position = plain.snapshot.tally.position

    assert squares.cells[frozenset()][position] == Square(particle=plain, seen=2)
    assert squares.cells[frozenset(flag)][position] == Square(particle=flagged, seen=1)
