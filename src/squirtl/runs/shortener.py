"""
Defines `Shortener`, which cuts each stretch of a demonstration that leaves
the player where it began, beside the records `Mark`, the square and flags
that make two steps one, and `Shortening`, what a shortened demonstration
reports.
"""

from collections        import deque
from gymnasium.wrappers import RecordEpisodeStatistics
from hashlib            import blake2b
from itertools          import groupby
from typing             import Self

from squirtl.emulator.console      import GameBoy
from squirtl.emulator.schemas      import Record, Symbol
from squirtl.environment.overworld import Overworld
from squirtl.environment.schemas   import Recording
from squirtl.environment.wrappers  import RecordOutcome
from squirtl.reward.schemas        import Event, Position
from squirtl.runs.schemas          import Episode


class Mark(Record):
    """
    What a step of a demonstration stands on, where two steps with the same
    mark and no battle under way bound a stretch that returns the player to
    where it began.
    """

    battling: bool
    """
    Whether a battle is under way, which `wIsInBattle` holds as nonzero.
    """

    flags: frozenset[Event]
    """
    Each `Event` flag set.
    """

    position: Position
    """
    The square the player stands on.
    """

    @classmethod
    def read(cls, game_boy: GameBoy) -> Self:
        """
        Reads the mark of the console's present state.
        """
        return cls(
            battling = bool(game_boy.read(Symbol.W_IS_IN_BATTLE)),
            flags    = frozenset(Event.read(game_boy)),
            position = Position.read(game_boy)
        )


class Shortening(Record):
    """
    A shortened demonstration beside the step at which each segment of it
    and of the demonstration it shortens ends.
    """

    after: list[int]
    """
    The step of `recording` whose press first sets each flag the reward
    pays, in the order it sets them.
    """

    before: list[int]
    """
    The same steps of the demonstration `recording` shortens.
    """

    recording: Recording
    """
    The shortened demonstration, played from Blue's bedroom at the
    demonstration's `timer_div`.
    """


class Shortener:
    """
    Cuts each stretch between two steps of a demonstration that stand on
    the same square with the same flags set and no battle under way, keeping
    a cut only where the presses after it still play the demonstration's
    squares, which a cut can change through the game's random numbers, since
    pret/pokered's `Random_` reads the counters a stretch advances.

    Where a press after a cut reaches another square than the demonstration
    did, a breadth-first search over presses looks for a later step on the
    same square with the same flags, up to `bound` states, and the cut is
    dropped where the bound passes first.
    """

    def __init__(self, bound: int, overworld: Overworld):
        """
        Plays every press on `overworld`'s console, searching at most
        `bound` states for each rejoin.
        """
        self.bound     = bound
        self.overworld = overworld

    @property
    def console(self) -> GameBoy:
        """
        Reads the console `overworld` boots.
        """
        return self.overworld.game_boy

    def apply(
        self,
        cuts          : list[tuple[int, int]],
        demonstration : Recording,
        marks         : list[Mark]
    ) -> bytes:
        """
        Plays the demonstration from Blue's bedroom, jumping each
        cut's start to its end and comparing each press's mark with the
        demonstration's. Where a mark differs after a cut, it rejoins the
        demonstration only if the presses played through the rejoin fit
        within the original count at that step. Otherwise it drops the
        latest cut it kept and plays on from that cut's start.

        Returns:
            The presses played, which reach every mark the demonstration
            reaches after its cuts.

        Raises:
            ValueError: Where the demonstration's own presses play other
                        squares than its marks, with no cut left to drop.
        """
        jumps   = dict(cuts)
        kept    = []
        out     = bytearray()
        presses = demonstration.presses
        step    = 0

        self.start(demonstration.timer_div)

        while step < len(presses):
            if (end := jumps.get(step)) is not None:
                kept.append((step, self.console.state, len(out)))
                step = end

                continue

            out.append(presses[step])
            mark  = self.step(presses[step])
            step += 1

            if mark == marks[step]:
                continue

            if not kept:
                raise ValueError(
                    f"the demonstration's presses play another square at step {step:,} "
                    f"than the one its marks name"
                )

            if (
                (found := self.rejoin(mark, marks, step))
                and len(out) + len(found[0]) <= found[1]
            ):
                out += found[0]
                step = found[1]
            else:
                start, state, length = kept.pop()
                del jumps[start], out[length:]
                self.console.load(state)
                step = start

        return bytes(out)

    @staticmethod
    def cuts(marks: list[Mark]) -> list[tuple[int, int]]:
        """
        Lists from the demonstration's start the stretch from each step
        to the last step sharing its mark, where that step is later and no
        battle is under way at either, none overlapping another.
        """
        latest = {mark: step for step, mark in enumerate(marks) if not mark.battling}
        cuts   = []
        step   = 0

        while step < len(marks):
            end = latest.get(marks[step], step)

            if end > step:
                cuts.append((step, end))

            step = end + 1

        return cuts

    def ends(self, marks: list[Mark]) -> list[int]:
        """
        Lists the step whose press first sets each flag the reward pays, as
        `FollowDemonstration.ends` does, each the end of a segment.
        """
        unpaid = set(self.overworld.settings.goal.terms)
        ends   = []

        for step, mark in enumerate(marks):
            if step and not unpaid.isdisjoint(mark.flags):
                ends.append(step - 1)

            unpaid.difference_update(mark.flags)

            if not unpaid:
                break

        return ends

    def episode(self, recording: Recording) -> Episode:
        """
        Plays `recording` from Blue's bedroom through the wrappers that
        record each search's demonstration.

        Raises:
            ValueError: Where the recording ends short of the goal.
        """
        env = RecordOutcome(RecordEpisodeStatistics(self.overworld))
        env.reset(options={"recording": recording})

        for action in recording.presses:
            *_, info = env.step(action)

            if "outcome" in info:
                return Episode(
                    **dict(info["outcome"]),
                    epsilon   = None,
                    recording = info["recording"],
                    update    = None
                )

        raise ValueError("the shortened presses end short of the goal")

    @staticmethod
    def key(mark: Mark, state: bytes) -> tuple[Mark, bytes]:
        """
        Groups states by mark outside a battle, even where their counters
        differ, and within one adds a digest of the console state, since the
        mark omits the menus, the moves, and the opponent's hit points.
        """
        return mark, blake2b(state, digest_size=16).digest() if mark.battling else b""

    @staticmethod
    def order(marks: list[Mark]) -> list[frozenset[Event]]:
        """
        Lists the flags set each time they change, in the order the marks
        reach them.
        """
        return [flags for flags, _ in groupby(mark.flags for mark in marks)]

    def rejoin(
        self,
        mark  : Mark,
        marks : list[Mark],
        step  : int
    ) -> tuple[bytes, int] | None:
        """
        Searches breadth first from the console's present state, which
        `mark` describes and which differs from `marks[step]`, for presses
        reaching a mark of a step from `step` on that no battle is under
        way at, the latest such step where several share it, and expanding
        no state already reached, so the search plays through a battle that
        starts on the way.

        Returns:
            The presses and the step they rejoin, with the console on the
            state they reach, or `None` once `bound` states are expanded.
        """
        targets = {
            marks[later]: later
            for later in range(step, len(marks)) if not marks[later].battling
        }
        state    = self.console.state
        frontier = deque([(state, b"")])
        reached  = {self.key(mark, state)}

        if mark in targets:
            return b"", targets[mark]

        for _ in range(self.bound):
            if not frontier:
                break

            state, path = frontier.popleft()

            for action in range(len(self.overworld.presses)):
                self.console.load(state)
                after = self.step(action)

                if after in targets:
                    return path + bytes([action]), targets[after]

                saved = self.console.state

                if (key := self.key(after, saved)) in reached:
                    continue

                reached.add(key)
                frontier.append((saved, path + bytes([action])))

        return None

    def shorten(self, demonstration: Recording) -> Shortening:
        """
        Cuts every stretch of `demonstration` the marks allow, keeping
        the cuts the presses after them still play, and ends the recording
        on the first press that reaches the goal from Blue's bedroom, as
        `FollowDemonstration` requires.

        Raises:
            ValueError: Where the shortened presses, played again, set the
                        flags in another order than the demonstration does
                        or end short of the goal.
        """
        marks     = self.trace(demonstration)
        presses   = self.apply(self.cuts(marks), demonstration, marks)
        timer_div = demonstration.timer_div
        played    = self.trace(Recording(presses=presses, timer_div=timer_div))

        for end, mark in enumerate(played):
            if self.overworld.settings.goal in mark.flags:
                del played[end + 1:]
                break

        if (order := self.order(played)) != self.order(marks):
            raise ValueError(
                f"the shortened presses set the flags {order} where the "
                f"demonstration sets {self.order(marks)}"
            )

        if not end or self.overworld.settings.goal not in played[-1].flags:
            raise ValueError("the shortened presses end short of the goal")

        return Shortening(
            after     = self.ends(played),
            before    = self.ends(marks),
            recording = Recording(presses=presses[:end], timer_div=timer_div)
        )

    def start(self, timer_div: int):
        """
        Resets to Blue's bedroom at `timer_div`, as an episode starts.
        """
        self.overworld.reset(
            options = {"recording": Recording(presses=b"", timer_div=timer_div)}
        )

    def step(self, action: int) -> Mark:
        """
        Presses the button `action` names for the frames of a step, and
        reads the mark it leaves.
        """
        self.console.press(
            self.overworld.presses[action],
            self.overworld.settings.frames_per_step
        )

        return Mark.read(self.console)

    def trace(self, recording: Recording) -> list[Mark]:
        """
        Plays `recording` from Blue's bedroom and reads the mark before its
        first press and after each press.
        """
        self.start(recording.timer_div)

        return [
            Mark.read(self.console),
            *(self.step(action) for action in recording.presses)
        ]
