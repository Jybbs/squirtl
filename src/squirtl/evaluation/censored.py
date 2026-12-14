"""
Defines the estimates over the presses or steps each seed of one setting
took to set a flag, a time censored at the run's end where the seed never
sets it:

- `Times`, one setting's seeds, beside its Kaplan-Meier curve and median
- `Curve`, the share of seeds holding the flag by each count
- `Sooner`, the probability that a seed of one setting sets the flag sooner
  than a seed of another, beside its exact one-sided p-value
"""

from numpy       import arange, array, inf, ix_
from pydantic    import Field, NonNegativeInt, PositiveInt, model_validator
from scipy.stats import CensoredData, ecdf, permutation_test
from typing      import Annotated, Self

from squirtl.emulator.schemas import Record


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
            (count for count, share in zip(self.counts, self.shares) if share >= 0.5),
            None
        )


class Sooner(Record):
    """
    How often a seed of one setting sets a flag sooner than a seed of
    another, as Gehan orders censored pairs.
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


class Times(Record):
    """
    The presses or steps each seed of one setting took to set a flag, read
    as a time censored at the run's end where the seed never sets it.
    """

    counts: Annotated[tuple[NonNegativeInt, ...], Field(min_length=1)]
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

        sets = {count for count, each in zip(self.counts, self.reached) if each}
        held = [(int(count), float(share)) for count, share in zip(
            cdf.quantiles,
            cdf.probabilities
        ) if count in sets]

        return Curve(
            counts = tuple(count for count, _ in held),
            shares = tuple(share for _, share in held)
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
        ranks ahead of another only where it set the flag at a lower count,
        so a pair of equal counts and a pair whose earlier seed never set
        the flag count as ties.
        """
        counts  = array(self.counts + other.counts)
        reached = array(self.reached + other.reached)
        ahead   = reached[:, None] & (counts[:, None] < counts)
        margin  = ahead.astype(int) - ahead.T
        first   = arange(len(self.counts))
        second  = arange(len(self.counts), len(counts))

        return Sooner(
            p_value = permutation_test(
                (first, second),
                lambda rows, columns: margin[ix_(rows, columns)].sum(),
                alternative      = "greater",
                n_resamples      = inf,
                permutation_type = "independent"
            ).pvalue,
            probability = 0.5 + margin[ix_(first, second)].sum() / (2 * len(
                first
            ) * len(second))
        )
