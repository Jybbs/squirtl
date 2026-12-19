"""
Defines `Squares`, the archive of squares reached under each set of flags,
holding each square's highest-ranked particle and the count of outer steps
that found a particle on it, from which lagging groups draw their restart
particle weighted by `1 / sqrt(seen + 1)`, as Ecoffet et al.'s Go-Explore
returns to a cell.
"""

from collections.abc import Iterable
from numpy           import array, float64, sqrt
from numpy.random    import Generator
from operator        import attrgetter

from squirtl.reward.schemas import Event, Position
from squirtl.search.schemas import Particle, Square


class Squares:
    """
    Each square reached under each set of flags, holding its highest-ranked
    particle and the count of outer steps that found a particle on it.
    """

    def __init__(self, start: Particle):
        """
        Starts with `start` on its square under its flags, seen by no outer
        step yet.
        """
        self.cells: dict[frozenset[Event], dict[Position, Square]] = {}

        self.place(Square(particle=start, seen=0))

    @property
    def entries(self) -> list[Square]:
        """
        Lists every square in a fixed order by its flags and coordinates,
        so a checkpoint writes the same JSON whichever order squares were
        reached in.
        """
        return [
            by_position[position]
            for _, by_position in sorted(
                self.cells.items(),
                key = lambda item: tuple(sorted(item[0]))
            )
            for position in sorted(by_position, key=attrgetter("map", "x", "y"))
        ]

    def draw(
        self,
        flags     : frozenset[Event],
        generator : Generator
    ) -> Particle | None:
        """
        Draws one particle from the squares holding `flags`, each weighted
        by `1 / sqrt(seen + 1)`, ordered by map and coordinates so one seed
        draws the same square whichever order squares were reached in, or
        `None` where no square holds `flags`.
        """
        if not (by_position := self.cells.get(flags)):
            return None

        ordered = [
            by_position[position]
            for position in sorted(by_position, key=attrgetter("map", "x", "y"))
        ]

        if len(ordered) == 1:
            return ordered[0].particle

        weights = 1.0 / sqrt(
            array([square.seen + 1 for square in ordered], dtype=float64)
        )

        return ordered[
            generator.choice(len(ordered), p=weights / weights.sum())
        ].particle

    def load(self, entries: Iterable[Square]):
        """
        Replaces the squares with `entries`, as a checkpoint holds them.
        """
        self.cells = {}

        for entry in entries:
            self.place(entry)

    def place(self, entry: Square):
        """
        Stores `entry` under its flags and position.
        """
        self.cells.setdefault(entry.flags, {})[entry.position] = entry

    def record(self, particles: Iterable[Particle]):
        """
        Records one outer step's surviving `particles`, adding one to the
        outer-step count of each distinct `(flags, position)` square they
        reached and keeping the highest-ranked particle reached there.
        """
        best: dict[tuple[frozenset[Event], Position], Particle] = {}

        for particle in particles:
            tally = particle.snapshot.tally
            key   = tally.events, tally.position

            if (held := best.get(key)) is None or particle.rank > held.rank:
                best[key] = particle

        for (flags, position), particle in best.items():
            by_position = self.cells.setdefault(flags, {})
            existing    = by_position.get(position)
            kept        = (
                particle
                if existing is None or particle.rank > existing.particle.rank
                else existing.particle
            )

            by_position[position] = Square(
                particle = kept,
                seen     = (existing.seen if existing else 0) + 1
            )
