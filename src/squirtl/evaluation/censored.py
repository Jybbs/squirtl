"""
Defines the estimates over the presses or steps each seed of one setting
took to set a flag, a time censored at the run's end where the seed never
sets it:

- `Times`, one setting's seeds, read from its searches, beside its
  Kaplan-Meier curve and median
- `Curve`, the share of seeds holding the flag by each count
- `Sooner`, the probability that a seed of one setting sets the flag sooner
  than a seed of another, beside its exact one-sided p-value, the pairs one
  seed of which was sooner, and the seeds that set the flag
"""

from collections.abc import Iterable
from math            import isclose
from numpy           import arange, array, count_nonzero, inf, ix_
from pydantic        import Field, NonNegativeInt, PositiveInt, model_validator
from scipy.stats     import CensoredData, ecdf, permutation_test
from typing          import Annotated, Self

from squirtl.emulator.schemas import Record
from squirtl.reward.schemas   import Event
from squirtl.runs.schemas     import Run


class Curve(Record):
    """
    The Kaplan-Meier estimate, as Kaplan and Meier define it, of the share
    of seeds holding the flag by each count at which a seed sets it, held
    between counts.
    """

    counts: tuple[PositiveInt, ...]
    """
    Each count at which a seed sets the flag, in order, none where no seed
    does.
    """

    shares: tuple[float, ...]
    """
    The share of seeds holding the flag by the count of the same position.
    """

    @property
    def median(self) -> int | None:
        """
        Reads the first count by which half the seeds hold the flag, or
        `None` where censoring leaves fewer than half to set it.
        """
        return next(
            (
                count
                for count, share in zip(self.counts, self.shares)
                if share >= 0.5 or isclose(share, 0.5)
            ),
            None
        )


class Sooner(Record):
    """
    How often a seed of one setting sets a flag sooner than a seed of
    another, as Gehan orders censored pairs.
    """

    holders: NonNegativeInt
    """
    The seeds of both settings that set the flag, 0 where none did.
    """

    ordered: NonNegativeInt
    """
    The pairs of seeds, one of each setting, one of which set the flag
    sooner, 0 where censoring and ties leave no pair ordered.
    """

    p_value: float
    """
    The share of the ways to divide the seeds between the two settings,
    the observed division included, whose probability is at least the
    observed one.
    """

    probability: float
    """
    The probability that a seed of the first setting sets the flag sooner
    than a seed of the second, a tie and a pair censoring leaves unordered
    counting half.
    """

    @property
    def keeps(self) -> bool:
        """
        Reads whether the first setting is kept over the second, which a
        p-value of 0.05 or less does.
        """
        return self.p_value <= 0.05


class Times(Record):
    """
    The presses or steps each seed of one setting took to set a flag, read
    as a time censored at the run's end where the seed never sets it.
    """

    counts: Annotated[tuple[PositiveInt, ...], Field(min_length=1)]
    """
    Each seed's count at which it set the flag, or where it never set it,
    the count its run ended at.
    """

    reached: tuple[bool, ...]
    """
    Whether each seed set the flag, in the order of `counts`.
    """

    @property
    def curve(self) -> Curve:
        """
        Estimates the share of seeds holding the flag by each count,
        from `ecdf` over the seeds' times with each unreached seed right
        censored, which is the Kaplan-Meier estimate.
        """
        if not any(self.reached):
            return Curve(counts=(), shares=())

        cdf = ecdf(
            CensoredData.right_censored(
                self.counts,
                [not each for each in self.reached]
            )
        ).cdf

        share  = dict(zip(cdf.quantiles, cdf.probabilities))
        counts = sorted(
            {count for count, each in zip(self.counts, self.reached) if each}
        )

        return Curve(
            counts = tuple(counts),
            shares = tuple(float(share[count]) for count in counts)
        )

    @classmethod
    def of(cls, flag: Event, runs: Iterable[Run]) -> Self:
        """
        Reads the count each of `runs`, one a seed, took to set `flag`, the
        presses of a search as `Run.presses_to` reads them and otherwise the
        steps of a training run as `Run.steps_to` does.
        """
        read = [
            run.presses_to(flag) if run.iterations.exists() else run.steps_to(flag)
            for run in runs
        ]

        return cls(
            counts  = tuple(count for count, _ in read),
            reached = tuple(each for _, each in read)
        )

    @model_validator(mode="after")
    def pairs_its_seeds(self) -> Self:
        """
        Refuses a `reached` holding another count of seeds than `counts`.

        Raises:
            ValueError: Where the counts differ, which Pydantic raises as a
                        `ValidationError`.
        """
        if len(self.reached) != len(self.counts):
            raise ValueError(
                f"{len(self.reached):,} seeds say whether they set the flag "
                f"where {len(self.counts):,} give a count"
            )

        return self

    def sooner(self, other: Self) -> Sooner:
        """
        Estimates the probability that a seed of these times sets the flag
        sooner than a seed of `other`, and its exact one-sided p-value over
        every division of the pooled seeds between the two settings. A seed
        ranks ahead of another where it set the flag at a lower count, or at
        the count at which the other's run ended without setting it, so two
        seeds setting the flag at one count and a pair whose earlier seed
        never set it count as ties.

        Raises:
            ValueError: Where either setting holds one seed, which scipy's
                        permutation test cannot divide.
        """
        if min(len(self.counts), len(other.counts)) < 2:
            raise ValueError(
                f"A comparison takes two seeds or more of each setting, not "
                f"{len(self.counts):,} and {len(other.counts):,}"
            )

        counts  = array(self.counts + other.counts)
        reached = array(self.reached + other.reached)
        ahead   = reached[:, None] & (counts[:, None] <= counts)
        margin  = ahead.astype(int) - ahead.T
        first   = arange(len(self.counts))
        second  = arange(len(self.counts), len(counts))
        pairs   = len(first) * len(second)

        return Sooner(
            holders = count_nonzero(reached),
            ordered = count_nonzero(margin[ix_(first, second)]),
            p_value = permutation_test(
                (first, second),
                lambda rows, columns: margin[ix_(rows, columns)].sum(),
                alternative      = "greater",
                n_resamples      = inf,
                permutation_type = "independent"
            ).pvalue,
            probability = 0.5 + margin[ix_(first, second)].sum() / (2 * pairs)
        )
