"""
Pins the estimates over the times seeds took to set a flag, covering:

- The Kaplan-Meier curve and its median, from seeds all setting the flag,
  from a seed censored at the run's end, and from seeds that never set it
- The probability that one setting's seed sets the flag sooner and its exact
  one-sided p-value, where one setting wins 21 of the 25 pairs of five seeds
  and where it wins 20, and where censoring leaves each pair unordered
- A record whose seeds' counts and flags differ in number
"""

from pydantic import ValidationError
from pytest   import approx, mark, param, raises

from squirtl.evaluation.censored import Curve, Sooner, Times


def times(*counts: int, unreached: int = 0) -> Times:
    """
    Builds the times of seeds setting the flag at `counts`, then of
    `unreached` seeds censored at the run's end, 100 presses.
    """
    return Times(
        counts  = (*counts, *[100] * unreached),
        reached = (*[True] * len(counts), *[False] * unreached)
    )


@mark.parametrize(
    ("seeds", "counts", "shares", "median"),
    [
        param(
            times(1, 2, 3, 4, 5),
            (1, 2, 3, 4, 5),
            (0.2, 0.4, 0.6, 0.8, 1.0),
            3,
            id = "every-seed-sets-it"
        ),
        param(
            times(2, 4, 6, unreached=1),
            (2, 4, 6),
            (0.25, 0.5, 0.75),
            4,
            id = "a-seed-censored-after-the-others"
        ),
        param(
            Times(counts=(2, 3, 5, 6), reached=(True, False, True, True)),
            (2, 5, 6),
            (0.25, 0.625, 1.0),
            5,
            id = "a-seed-censored-before-the-others"
        ),
        param(
            times(2, unreached=3),
            (2,),
            (0.25,),
            None,
            id = "fewer-than-half-set-it"
        ),
        param(
            times(2, 2, 5),
            (2, 5),
            (2 / 3, 1.0),
            2,
            id = "seeds-setting-it-at-one-count"
        ),
        param(times(unreached=2), (), (), None, id="no-seed-sets-it")
    ]
)
def test_the_curve_is_the_kaplan_meier_share_of_seeds_holding_the_flag(
    counts : tuple[int, ...],
    median : int | None,
    seeds  : Times,
    shares : tuple[float, ...]
):
    """
    Asserts that the curve of a setting's seeds lists each count at which
    a seed sets the flag with the share holding it by then, which a seed
    censored at the run's end leaves out of the denominator past its own
    count, and that its median is the first count by which half hold it, or
    `None` where censoring leaves fewer than half.
    """
    curve = seeds.curve

    assert (curve.counts, curve.median) == (counts, median)
    assert curve.shares == approx(shares)


@mark.parametrize(
    ("first", "second", "probability", "p_value"),
    [
        param(
            times(1, 2, 3, 4, 5),
            times(6, 7, 8, 9, 10),
            1.0,
            1 / 252,
            id = "every-pair-won"
        ),
        param(
            times(1, 2, 3, 4, 9),
            times(5, 6, 7, 8, 10),
            21 / 25,
            12 / 252,
            id = "21-of-25-pairs-won"
        ),
        param(
            times(1, 2, 3, 4, 10),
            times(5, 6, 7, 8, 9),
            20 / 25,
            19 / 252,
            id = "20-of-25-pairs-won"
        ),
        param(
            times(6, 7, 8, 9, 10),
            times(1, 2, 3, 4, 5),
            0.0,
            1.0,
            id = "every-pair-lost"
        ),
        param(
            times(unreached=5),
            times(unreached=5),
            0.5,
            1.0,
            id = "no-pair-ordered"
        ),
        param(
            times(1, 2, 3, 4, 5),
            times(unreached=5),
            1.0,
            1 / 252,
            id = "seeds-setting-it-before-a-censored-end"
        ),
        param(
            times(unreached=5),
            times(1, 2, 3, 4, 5),
            0.0,
            1.0,
            id = "a-censored-seed-never-ahead"
        ),
        param(
            times(100, 100, 100, 100, 100),
            times(unreached=5),
            1.0,
            1 / 252,
            id = "setting-it-at-a-censored-end-is-sooner"
        ),
        param(
            Times(counts=(1, 1, 1, 1, 1), reached=(False,) * 5),
            times(2, 3, 4, 5, 6),
            0.5,
            152 / 252,
            id = "a-seed-censored-sooner-never-ahead"
        ),
        param(
            times(1, 2, 3),
            times(4, 5),
            1.0,
            1 / 10,
            id = "settings-of-unequal-seeds"
        ),
        param(
            times(1, 1, 1),
            times(1, 1, 1),
            0.5,
            1.0,
            id = "equal-counts-tie"
        )
    ]
)
def test_the_probability_counts_a_pair_censoring_leaves_unordered_as_a_tie(
    first       : Times,
    p_value     : float,
    probability : float,
    second      : Times
):
    """
    Asserts that a setting's probability of setting the flag sooner counts
    each pair of seeds one way where the earlier seed set the flag at a
    lower count or at the count the other's run ended at, and a pair of
    seeds setting it at one count or one whose earlier seed never set it as
    a tie worth half, and that the exact one-sided p-value is the share of
    divisions of the pooled seeds, the observed one included, at least as
    favorable, reaching 0.05 at 21 of 25 pairs and missing it at
    20.
    """
    result = first.sooner(second)

    assert result.probability == approx(probability)
    assert result.p_value == approx(p_value)


@mark.parametrize(
    ("p_value", "kept"),
    [param(0.05, True, id="at-0.05"), param(0.0501, False, id="past-0.05")]
)
def test_a_setting_is_kept_at_a_p_value_of_0_05_or_less(kept: bool, p_value: float):
    """
    Asserts that the first setting is kept at a p-value of 0.05 and not
    past it.
    """
    assert Sooner(p_value=p_value, probability=1.0).keeps is kept


def test_a_curve_with_no_count_has_no_median():
    """
    Asserts that a curve holding no count has no median, as the curve of
    seeds none of which set the flag does.
    """
    assert Curve(counts=(), shares=()).median is None


def test_times_refuse_flags_differing_in_number_from_counts():
    """
    Asserts that times naming two counts and one flag raise a
    `ValidationError`, since each seed says whether it set the flag.
    """
    with raises(ValidationError, match="1 seeds say whether"):
        Times(counts=(1, 2), reached=(True,))
