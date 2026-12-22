"""
Pins replay memory, covering:

- Each transition drawn back as stored, every entry as deep as its space,
  and each released once overwritten
- A reset observation drawn back element by element, a `Box` bounded at 0
  and 1 held unpacked, and the observation its newest slots end on
- The generator its draws come from, and its 607 MB at the default capacity
- The arrays it gathers for a checkpoint and loads back uncopied, and the
  arrays of another capacity, dtype, or name it refuses
- The value a batch reads for each draw, and its target under the action
  one network chooses and another values
"""

from collections.abc  import Callable, Mapping
from gymnasium.spaces import Box, Dict, MultiBinary
from itertools        import pairwise
from numpy            import arange, array, flatnonzero, int8, ndarray, uint8, zeros
from numpy.random     import default_rng
from numpy.testing    import assert_array_equal
from pytest           import MonkeyPatch, Subtests, fixture, mark, param, raises
from torch            import Tensor, tensor
from torch.testing    import assert_close

from squirtl.agent.replay        import Batch, Replay
from squirtl.agent.schemas       import AgentSettings
from squirtl.environment.schemas import Entry

type Stacked = Callable[[Mapping[str, ndarray], Dict], list[dict[str, ndarray]]]


@fixture
def tiny() -> Dict:
    """
    Declares four stacked one-pixel frames beside two flags and a binary 3
    by 10 grid, those two one deep, every element small enough to name its
    step and the grid's 10-cell rows leaving a byte part full when packed.
    """
    return Dict(
        {
            Entry.FLAGS  : Box(0, 255, (1, 2), uint8),
            Entry.FRAMES : Box(0, 255, (4, 1, 1), uint8),
            Entry.GRID   : MultiBinary((1, 3, 10))
        }
    )


def elements(index: int, steps: int) -> dict[str, ndarray]:
    """
    Builds episode `index`'s elements for `steps` steps, each frame holding
    its step plus 100 times `index`, its flags that value and 50 more,
    and its grid that value's eight bits repeated across its cells, in the
    `int8` `MultiBinary` holds.
    """
    values = arange(steps + 1, dtype=uint8) + 100 * index

    return {
        Entry.FLAGS  : values[:, None] + array([0, 50], uint8),
        Entry.FRAMES : values[:, None, None],
        Entry.GRID   : (
            values[:, None, None] >> arange(30, dtype=uint8).reshape(3, 10) % 8 & 1
        ).astype(int8)
    }


@mark.parametrize(
    ("capacity", "episodes", "held"),
    [
        param(64, [(5, True), (3, False)], 8, id="two-episodes-within-capacity"),
        param(12, [(5, True), (6, False)], 6, id="an-episode-overwritten"),
        param(10, [(20, False)],           6, id="one-episode-past-capacity")
    ]
)
def test_replay_draws_back_each_transition_it_holds_and_nothing_else(
    capacity : int,
    episodes : list[tuple[int, bool]],
    held     : int,
    stacked  : Stacked,
    tiny     : Dict
):
    """
    Asserts that replay memory draws back exactly the last `held`
    transitions stored, each with both observations, its action, reward,
    and termination, and none reaching across episodes or into an element
    written since.
    """
    replay = Replay(capacity, default_rng(0), tiny)
    stored = []

    for index, (steps, terminated) in enumerate(episodes):
        observations = stacked(elements(index, steps), tiny)
        replay.begin(observations[0])

        for step, (observation, reached) in enumerate(pairwise(observations)):
            last = terminated and step == steps - 1
            replay.store(step % 7, reached, step, last)
            stored.append(
                (
                    *(observation[key].tobytes() for key in tiny),
                    step % 7,
                    step, last,
                    *(reached[key].tobytes() for key in tiny)
                )
            )

    batch = replay.sample("cpu", 500)

    assert replay.held.sum() == held
    assert {
        (
            *(batch.observations[key][draw].numpy().tobytes() for key in tiny),
            action, reward, terminated,
            *(batch.next_observations[key][draw].numpy().tobytes() for key in tiny)
        )
        for draw, (action, reward, terminated) in enumerate(
            zip(
                batch.actions.tolist(),
                batch.rewards.tolist(),
                batch.terminated.tolist(),
                strict = True
            )
        )
    } == set(stored[-held:])


def fill(replay: Replay, stacked: Stacked, tiny: Dict):
    """
    Stores two episodes of `elements` in `replay`, the first terminating
    after five steps and the second running three.
    """
    for index, (steps, terminated) in enumerate([(5, True), (3, False)]):
        observations = stacked(elements(index, steps), tiny)
        replay.begin(observations[0])

        for step, reached in enumerate(observations[1:]):
            replay.store(step, reached, float(step), terminated and step == steps - 1)


def frames(observations: Mapping[str, Tensor]) -> Tensor:
    """
    Values each frame of a one-pixel stack as one action, at the value its
    pixel holds.
    """
    return observations[Entry.FRAMES][:, :, 0, 0].float()


def reversed_frames(observations: Mapping[str, Tensor]) -> Tensor:
    """
    Values each frame of a one-pixel stack as one action, at the negative of
    the value its pixel holds, so it values the first frame highest.
    """
    return -frames(observations)


def test_a_batch_runs_a_network_choosing_for_itself_once():
    """
    Asserts that a batch whose choosing and valuing network are one network
    runs it once on the observation reached, reading both the choice and its
    value from that pass.
    """
    passes = []

    def network(observations: Mapping[str, Tensor]) -> Tensor:
        """
        Values each frame as `frames` does, counting each pass.
        """
        passes.append(observations)

        return frames(observations)

    targets = Batch(
        actions    = tensor([0]),
        rewards    = tensor([1.0]),
        terminated = tensor([False]),
        windows    = {Entry.FRAMES: tensor(arange(5, dtype=uint8)).reshape(1, 5, 1, 1)}
    ).targets(network, 0.5, network)

    assert (targets.tolist(), len(passes)) == ([3.0], 1)


def test_a_batch_values_each_draw_at_the_action_it_took():
    """
    Asserts that a batch reads the value a network gives each draw's action
    on the stack that action was taken on, from a network valuing each of a
    stack's four frames as one action, so action 2 on frames 0 to 3 reads 2
    and action 0 on frames 5 to 8 reads 5.
    """
    batch = Batch(
        actions    = tensor([2, 0]),
        rewards    = tensor([0.0, 0.0]),
        terminated = tensor([False, False]),
        windows    = {Entry.FRAMES: tensor(arange(10, dtype=uint8)).reshape(2, 5, 1, 1)}
    )

    assert batch.values(frames).tolist() == [2.0, 5.0]


def test_replay_at_its_default_capacity_packs_each_binary_entry_into_607_mb(
    space: Dict
):
    """
    Asserts that replay memory takes 607.1 MB at the default capacity, a
    slot holding a 72 by 80 frame, the grid in 288 bytes, the flags in one,
    and 22 bytes for its action, reward, termination, `held` flag and queue
    slot.
    """
    replay = Replay(AgentSettings().capacity, default_rng(0), space)

    assert sum(
        allocated.nbytes
        for allocated in [
            *vars(replay).values(),
            *(column.elements for column in replay.columns.values())
        ]
        if isinstance(allocated, ndarray)
    ) == 607_100_000


def test_replay_draws_a_reset_observation_back_element_by_element(tiny: Dict):
    """
    Asserts that replay memory draws back a reset observation of differing
    frames as the first action's observation, each frame from the slot it
    went into.
    """
    replay = Replay(16, default_rng(0), tiny)
    frames = arange(1, 6, dtype=uint8).reshape(5, 1, 1)

    grid = zeros((1, 3, 10), int8)

    replay.begin(
        {
            Entry.FLAGS  : array([[1, 2]], uint8),
            Entry.FRAMES : frames[:4],
            Entry.GRID   : grid
        }
    )
    replay.store(
        0,
        {
            Entry.FLAGS  : array([[3, 4]], uint8),
            Entry.FRAMES : frames[1:],
            Entry.GRID   : grid
        },
        0.0,
        False
    )

    assert replay.sample("cpu", 1).observations[Entry.FRAMES].flatten().tolist() == [
        1, 2, 3, 4
    ]


def test_replay_draws_each_batch_from_the_generator_it_is_built_with(
    stacked : Stacked,
    tiny    : Dict
):
    """
    Asserts that two replay memories holding the same transitions and built
    with generators from the same seed draw the same batch.
    """
    observations = stacked(elements(0, 20), tiny)
    replays      = [Replay(64, default_rng(3), tiny) for _ in range(2)]

    for replay in replays:
        replay.begin(observations[0])

        for step, reached in enumerate(observations[1:]):
            replay.store(step % 7, reached, 0.0, False)

    first, second = (replay.sample("cpu", 32) for replay in replays)

    assert_close(first.model_dump(), second.model_dump(), atol=0, rtol=0)


@mark.parametrize(
    "capacity",
    [param(16, id="a-larger-one"), param(1, id="one-slot-broadcasting-to-all")]
)
def test_replay_refuses_the_arrays_of_another_capacity(
    capacity : int,
    stacked  : Stacked,
    tiny     : Dict
):
    """
    Asserts that replay memory refuses arrays gathered at another capacity
    rather than loading them into slots they do not fit, a single slot that
    would broadcast across all twelve among them.
    """
    saved = Replay(16, default_rng(0), tiny)
    fill(saved, stacked, tiny)
    arrays = saved.arrays
    for name, array in arrays.items():
        if array.ndim:
            arrays[name] = array[:capacity]

    with raises(ValueError, match="where the arrays loaded hold"):
        Replay(12, default_rng(0), tiny).load(arrays)


def test_replay_ends_on_the_observation_its_newest_slots_hold(
    stacked : Stacked,
    tiny    : Dict
):
    """
    Asserts that replay memory ends on no observation before one is stored,
    ends on a reset observation once it is stored, on no observation one
    entry of which differs, and on the observation a step reached once it
    is stored.
    """
    replay         = Replay(16, default_rng(0), tiny)
    reset, reached = stacked(elements(0, 1), tiny)
    other          = reset | {Entry.FLAGS: array([[9, 9]], uint8)}

    assert not replay.ends_on(reset)

    replay.begin(reset)

    assert (replay.ends_on(reset), replay.ends_on(other)) == (True, False)

    replay.store(0, reached, 0.0, False)

    assert (replay.ends_on(reset), replay.ends_on(reached)) == (False, True)


@mark.parametrize(
    ("change", "refusal"),
    [
        param(
            lambda arrays: arrays | {"rewards": arrays["rewards"].astype("float64")},
            "holds `rewards` as float32",
            id = "rewards-of-another-dtype"
        ),
        param(
            lambda arrays: arrays | {"extra": arrays["held"]},
            "where the arrays loaded are",
            id = "an-array-it-holds-none-of"
        )
    ]
)
def test_replay_refuses_arrays_of_another_dtype_or_name(
    change  : Callable[[dict[str, ndarray]], dict[str, ndarray]],
    refusal : str,
    stacked : Stacked,
    tiny    : Dict
):
    """
    Asserts that replay memory refuses arrays one of which holds another
    dtype than its own, which `copyto` would have cast without a word, or
    which name an array it holds none of, taking none of them.
    """
    saved = Replay(16, default_rng(4), tiny)
    fill(saved, stacked, tiny)
    loaded = Replay(16, default_rng(4), tiny)

    with raises(ValueError, match=refusal):
        loaded.load(change(saved.arrays))

    assert not loaded.held.any()


def test_replay_gathers_each_array_it_holds_uncopied_under_its_name(
    stacked  : Stacked,
    subtests : Subtests,
    tiny     : Dict
):
    """
    Asserts that the arrays replay memory gathers for a checkpoint are the
    arrays it holds rather than copies, each column's elements under its
    entry's key, beside the count of elements pushed.
    """
    replay = Replay(16, default_rng(0), tiny)
    fill(replay, stacked, tiny)
    arrays = replay.arrays

    for key, column in replay.columns.items():
        with subtests.test(str(key)):
            assert arrays[key] is column.elements

    assert arrays["actions"] is replay.actions
    assert arrays["pushed"].item() == 16


def test_replay_holds_a_box_bounded_at_0_and_1_unpacked_in_its_dtype():
    """
    Asserts that replay memory stores a `uint8` `Box` entry bounded at 0 and
    1 as it is, one byte per cell, packing a `MultiBinary` entry alone.
    """
    replay = Replay(8, default_rng(0), Dict({Entry.FLAGS: Box(0, 1, (1, 2), uint8)}))

    replay.begin({Entry.FLAGS: array([[0, 1]], uint8)})
    replay.store(0, {Entry.FLAGS: array([[1, 0]], uint8)}, 0.0, False)

    assert replay.columns[Entry.FLAGS].elements.shape == (8, 2)
    assert replay.sample("cpu", 1).windows[Entry.FLAGS].tolist() == [[[0, 1], [1, 0]]]


def test_replay_keeps_the_arrays_it_loads_uncopied(
    stacked  : Stacked,
    subtests : Subtests,
    tiny     : Dict
):
    """
    Asserts that replay memory loading arrays holds those arrays themselves
    rather than copies of them.
    """
    saved = Replay(16, default_rng(4), tiny)
    fill(saved, stacked, tiny)
    given  = {name: array.copy() for name, array in saved.arrays.items()}
    loaded = Replay(16, default_rng(4), tiny)
    loaded.load(given)

    for name in loaded.arrays.keys() - {"pushed"}:
        with subtests.test(str(name)):
            assert loaded.arrays[name] is given[name]


def test_replay_loaded_from_another_replays_arrays_draws_and_stores_as_it_would(
    stacked : Stacked,
    tiny    : Dict
):
    """
    Asserts that replay memory loading the arrays another one gathers holds
    the same transitions, draws the batch the other draws from a generator
    at the same state, and writes its next element into the slot the other
    writes into, since it reads `pushed` back.
    """
    saved, loaded = (Replay(16, default_rng(4), tiny) for _ in range(2))
    fill(saved, stacked, tiny)
    loaded.load({name: array.copy() for name, array in saved.arrays.items()})

    for replay in (saved, loaded):
        replay.store(0, stacked(elements(2, 1), tiny)[-1], 9.0, False)

    assert_array_equal(loaded.held, saved.held)
    assert_close(
        loaded.sample("cpu", 32).model_dump(),
        saved.sample("cpu", 32).model_dump(),
        atol = 0,
        rtol = 0
    )


@mark.parametrize(
    ("chooser", "terminated", "target"),
    [
        param(frames,          False, 3.0, id="the-valuing-networks-own-choice"),
        param(reversed_frames, False, 1.5, id="another-networks-choice"),
        param(frames,          True,  1.0, id="a-terminated-step")
    ]
)
def test_a_batch_targets_its_reward_plus_the_discounted_value_of_the_chosen_action(
    chooser    : Callable[[Mapping[str, Tensor]], Tensor],
    target     : float,
    terminated : bool
):
    """
    Asserts that a batch targets a draw at its reward of one plus 0.5 times
    the value a network gives the stack its action reached under the action
    `chooser` values highest there, recording no autograd graph. The network
    values each of the stack's frames 1 to 4 as one action, so the 4 of its
    own choice targets 3, the 1 of the first action, which a chooser valuing
    the frames in reverse picks, targets 1.5, and a terminated step targets
    its reward alone.
    """
    targets = Batch(
        actions    = tensor([0]),
        rewards    = tensor([1.0]),
        terminated = tensor([terminated]),
        windows    = {Entry.FRAMES: tensor(arange(5, dtype=uint8)).reshape(1, 5, 1, 1)}
    ).targets(chooser, 0.5, lambda observations: frames(observations).requires_grad_())

    assert (targets.tolist(), targets.requires_grad) == ([target], False)


@mark.parametrize("capacity", [1, 4])
def test_replay_needs_room_for_the_stack_and_one_more_frame(capacity: int, tiny: Dict):
    """
    Asserts that replay memory refuses a capacity no larger than the stack
    depth, naming that depth.
    """
    with raises(ValueError, match="must exceed stack depth 4"):
        Replay(capacity, default_rng(0), tiny)


@mark.parametrize("capacity", [5, 9, 17, 64])
def test_seeded_draws_match_the_sorted_held_slots_across_wraps_and_restore(
    capacity    : int,
    monkeypatch : MonkeyPatch,
    stacked     : Stacked,
    tiny        : Dict
):
    """
    Pins each seeded batch to the draw a scan of the held flags makes across
    resets, wraparound, and restores, where only a restore scans those
    flags.
    """
    reference = default_rng(17)
    replay    = Replay(capacity, default_rng(17), tiny)

    for steps in (3, 27, 1, 9, 18):
        observations = stacked(elements(0, steps), tiny)
        replay.begin(observations[0])

        if not replay.held.any():
            with raises(ValueError, match="empty replay"):
                replay.sample("cpu", 1)

        for reached in observations[1:]:
            replay.store(replay.pushed, reached, 0, False)

            if replay.pushed % 3 == 0:
                replay.load(replay.arrays)

            expected = reference.choice(flatnonzero(replay.held), 32)

            with monkeypatch.context() as patch:
                patch.setattr("squirtl.agent.replay.flatnonzero", None)
                assert_array_equal(
                    replay.sample("cpu", 32).actions.numpy(),
                    replay.actions[expected]
                )
