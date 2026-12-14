"""
Pins the Markdown `Report` lays out, covering:

- Each run's measures, a row of PPO's most likely action beneath its
  agent's, each measure's interquartile mean across the runs beside the
  baseline's and the `--against` runs', and each probability of
  improvement, under a seeded generator
- A report naming no `--against` run, which leaves out its column and its
  sentence
- A measure no run reaches, which spells `none`
- The interquartile mean and the probability of improvement, each beside
  its percentile interval, which one run leaves out and runs scoring the
  same close onto their score, and how each spells itself, its value as a
  share of episodes included
"""

from common.evaluation import outcome, played
from numpy             import array
from numpy.random      import default_rng
from pytest            import approx, mark, param
from syrupy.assertion  import SnapshotAssertion

from squirtl.evaluation.report import Estimate, Report
from squirtl.reward.schemas    import Event, Term


def test_a_report_lays_out_each_run_each_measure_and_each_comparison(
    snapshot: SnapshotAssertion
):
    """
    Asserts that a report of three runs against two prints the table of each
    run's measures, the table of each measure's interquartile mean with its
    interval and runs, and both probabilities of improvement its fixture
    file holds, one run reaching its goal in 40 steps, and one run of each
    group holding the episodes of PPO's most likely action, whose row sits
    beneath its run's and reaches no figure across the runs.
    """
    reached = outcome(
        length     = 40,
        reward     = 0.6025,
        shares     = dict.fromkeys(Term, 0.0) | {Term.GOAL: 0.6, Term.NOVELTY: 0.0025},
        terminated = True
    )
    report = Report(
        against = {
            "20261006T000000.000000Z": (
                played([0.0, 0.25], 100),
                played([0.0, 0.0], None)
            ),

            "20261007T000000.000000Z": (
                played([0.5, 0.25], 100).model_copy(
                    update = {"argmax": [outcome(0.0), outcome(0.0)]}
                ),
                played([0.0, 0.25], None)
            )
        },
        runs = {
            "20261003T000000.000000Z": (
                played([0.0], 100).model_copy(
                    update = {"outcomes": [reached, outcome()]}
                ),
                played([0.0, 0.0], None)
            ),

            "20261004T000000.000000Z": (
                played([0.5, 0.5], 1_000_000).model_copy(
                    update = {"argmax": [reached, outcome(0.0)]}
                ),
                played([0.0, 0.25], None)
            ),

            "20261005T000000.000000Z": (
                played([0.75, 0.5], 100),
                played([0.0, 0.0], None)
            )
        }
    )

    assert report.markdown(default_rng(0)) == snapshot


def test_a_report_names_the_goal_each_evaluation_ended_its_episodes_at():
    """
    Asserts that each row of a report's table names the goal its evaluation
    ended its episodes at, here the Pokédex rather than the default.
    """
    markdown = Report(
        against = {},
        runs    = {
            "20261003T000000.000000Z": (
                played([0.5], 100, goal=Event.EVENT_GOT_POKEDEX),
                played([0.0], None, goal=Event.EVENT_GOT_POKEDEX)
            )
        }
    ).markdown(default_rng(0))

    assert [
        line.split(" | ")[2] for line in markdown.splitlines()
        if line.startswith("| `20261003")
    ] == ["`EVENT_GOT_POKEDEX`"] * 2


def test_a_report_naming_no_rival_runs_leaves_out_their_column_and_comparison():
    """
    Asserts that a report naming no `--against` run carries no `Against`
    column and no sentence comparing the agent with such runs, and that a
    measure no run reaches, the steps to the goal here, spells `none`.
    """
    markdown = Report(
        against = {},
        runs    = {"20261003T000000.000000Z": (played([0.5], 100), played([0.0], None))}
    ).markdown(default_rng(0))

    assert ("Against" in markdown, "against it" in markdown) == (False, False)
    assert "| Steps to the goal | none | none |" in markdown


@mark.parametrize(
    ("values", "interval"),
    [
        param([0.25],       None,         id="one-run"),
        param([0.25, 0.25], (0.25, 0.25), id="runs-scoring-the-same")
    ]
)
def test_an_interval_leaves_out_one_run_and_closes_onto_runs_scoring_the_same(
    interval : tuple[float, float] | None,
    values   : list[float]
):
    """
    Asserts that one run carries no interval, since SciPy's `bootstrap`
    resamples two runs or more, whereas runs scoring the same carry the
    interval closing onto their score, where `BCa` would yield none.
    """
    assert Estimate.interquartile(array(values), generator=default_rng(0)).interval == (
        interval
    )


@mark.parametrize(
    ("shares", "interval"),
    [
        param([1.0, 1.0, 1.0], (0.025 ** (1 / 90), 1.0), id="every-episode"),
        param([0.0, 0.0, 0.0], (0.0, 1 - 0.025 ** (1 / 90)), id="no-episode"),
        param([1.0, 0.0, 1.0], None, id="runs-differing"),
        param([1.0], None, id="a-single-run"),
        param([0.5, 0.5, 0.5], None, id="alike-between-the-bounds")
    ]
)
def test_runs_holding_a_share_alike_take_the_binomial_interval_over_their_episodes(
    interval : tuple[float, float] | None,
    shares   : list[float]
):
    """
    Asserts that runs reaching a goal in every episode or in none carry the
    exact binomial interval over their pooled 90 episodes, which closes at
    one bound, whereas runs differing keep the bootstrap's interval.
    """
    estimate = Estimate.reaching(array(shares), episodes=90, generator=default_rng(0))

    if interval is None:
        assert estimate == Estimate.interquartile(
            array(shares),
            generator = default_rng(0)
        )
    else:
        assert estimate.interval == approx(interval)


def test_seeds_counted_to_clear_even_odds_grow_as_the_probability_nears_them():
    """
    Asserts that two runs of each agent suffice where every run of one beats
    every run of the other, that no count clears probability one half, and
    that a probability nearer to one half takes more.
    """
    middle = array([2.0, 4.0, 6.0])

    assert Estimate.seeds(array([4.0, 5.0, 6.0]), array([1.0, 2.0, 3.0])) == 2
    assert Estimate.seeds(middle, middle) is None
    assert Estimate.seeds(array([1.0, 2.0, 3.0, 4.5, 6.5]), middle) == 194
    assert Estimate.seeds(array([4.0]), middle) is None


def test_the_binomial_interval_of_150_episodes_reaches_down_to_97_6_percent():
    """
    Asserts that every episode of five runs of 30 bounds the share below at
    97.6%, the figure Clopper and Pearson's interval gives for 150 of 150.
    """
    estimate = Estimate.reaching(
        array([1.0] * 5),
        episodes  = 150,
        generator = default_rng(0)
    )

    assert estimate.interval == approx((0.9757, 1.0), abs=1e-4)


def test_the_interquartile_mean_of_four_runs_averages_the_middle_two():
    """
    Asserts that the interquartile mean of four runs averages the middle two
    once `trim_mean` cuts a quarter of them from each end, leaving out the
    run at 100, and that its interval spans that mean.
    """
    estimate = Estimate.interquartile(
        array([0.0, 1.0, 2.0, 100.0]),
        generator = default_rng(0)
    )
    low, high = estimate.interval

    assert (estimate.value, estimate.runs, low <= 1.5 <= high) == (1.5, (4,), True)


@mark.parametrize(
    ("estimate", "spelled"),
    [
        param(
            Estimate(interval=(0.125, 0.375), runs=(5,), value=0.25),
            "0.25 [0.125, 0.375] over 5 runs",
            id = "an-interval"
        ),
        param(
            Estimate(interval=None, runs=(1,), value=4812.0),
            "4,812 over 1 run",
            id = "one-run"
        ),
        param(
            Estimate(interval=(0.5, 1.0), runs=(5, 4), value=0.75),
            "0.75 [0.5, 1] over 5 and 4 runs",
            id = "two-samples"
        )
    ]
)
def test_an_estimate_spells_its_value_its_interval_and_its_runs(
    estimate : Estimate,
    spelled  : str
):
    """
    Asserts that an estimate spells its value to five significant digits,
    its interval in brackets where it has one, and the count of runs behind
    each sample it reads.
    """
    assert str(estimate) == spelled


@mark.parametrize(
    ("estimate", "spelled"),
    [
        param(
            Estimate(interval=(1.0, 1.0), runs=(2,), value=1.0),
            "in every evaluation episode",
            id = "every"
        ),
        param(
            Estimate(interval=(0.0, 0.0), runs=(2,), value=0.0),
            "in no evaluation episode",
            id = "none"
        ),
        param(
            Estimate(interval=None, runs=(1,), value=1.0),
            "in every evaluation episode",
            id = "every-in-a-single-run"
        ),
        param(
            Estimate(interval=(0.978, 1.0), runs=(5,), value=1.0),
            "in 100% [98, 100]",
            id = "every-but-an-interval-below"
        ),
        param(
            Estimate(interval=(0.0, 0.022), runs=(5,), value=0.0),
            "in 0% [0, 2]",
            id = "none-but-an-interval-above"
        ),
        param(
            Estimate(interval=(0.1444, 0.3122), runs=(5,), value=0.2111),
            "in 21% [14, 31]",
            id = "a-share"
        ),
        param(
            Estimate(interval=None, runs=(1,), value=0.5),
            "in 50%",
            id = "a-single-run"
        )
    ]
)
def test_an_estimate_spells_a_share_of_episodes_in_whole_points(
    estimate : Estimate,
    spelled  : str
):
    """
    Pins that a share of every episode or of none is spelled as such where
    its interval holds at that bound or it has none, and any other in whole
    points beside its interval where it carries one.
    """
    assert estimate.share == spelled


def test_the_probability_of_improvement_counts_a_tie_half():
    """
    Asserts that runs scoring 1, 2, and 3 beat runs scoring 0, 2, and 0 in
    seven of the nine pairs and tie in one, for a probability of 7.5 over 9.
    """
    estimate = Estimate.improvement(
        array([1.0, 2.0, 3.0]),
        array([0.0, 2.0, 0.0]),
        generator = default_rng(0)
    )

    assert (estimate.value, estimate.runs) == (approx(7.5 / 9), (3, 3))
