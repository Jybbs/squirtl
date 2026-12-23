"""
Pins the wrappers `Overworld.specification` names beside Gymnasium's
own, covering:

- The mean `ShrinkObservation` takes over each square or oblong block of a
  frame small enough to average by hand, and the cells it shrinks a frame
  of PyBoy to at each block shape, which a reshape into blocks summed
  over each block also gives
- The `Outcome` and the `Recording` `RecordOutcome` reports at an episode's
  last step alone, whether `TimeLimit` truncates the episode or the goal
  ends it
- The unfinished episode `ReplayRecording` plays back at the next reset alone,
  which leaves the wrappers beneath it where the recording's last step left
  them
- The segments `FollowDemonstration` splits a demonstration into at each
  flag and never at a new position alone, every press it plays past
  `max_episode_steps`, which still truncates each episode, the state it keeps
  at each step compressed through zstd, the demonstration it refuses and
  the cause it names, the start each
  reset draws from the windows it is given and the frames it observes
  there, the success and the limit that truncate an episode from a start,
  and the takeover a resumed run plays back
- The limit `LimitBedroom` truncates a bedroom episode at once the trainer
  sets one, none before it, none along a demonstration, and the limit it
  writes into the recording, which a played back episode keeps
- The `Snapshot` `ProgressObservation` captures and restores, holding the
  observation, the progress, and the emulator's state, which another
  environment restores and plays on from as the first would have
"""

from collections        import Counter
from collections.abc    import Callable
from common.console     import set_event, stand
from compression.zstd   import decompress
from gymnasium          import Env
from gymnasium.wrappers import RecordEpisodeStatistics, TimeLimit
from numpy              import array, ndarray, uint8, unique
from numpy.random       import default_rng
from numpy.testing      import assert_array_equal
from pytest             import approx, fixture, mark, param, raises
from re                 import escape
from types              import SimpleNamespace

from squirtl.emulator.schemas      import Symbol
from squirtl.environment.overworld import Overworld
from squirtl.environment.schemas   import Entry, EnvironmentSettings, Finale, Outcome, Recording, Snapshot, Solved
from squirtl.environment.schemas   import Starts, Takeover, Window
from squirtl.environment.wrappers  import FollowDemonstration, RecordOutcome, ShrinkObservation
from squirtl.reward.schemas        import Event, Position, Term


@fixture
def recorded(overworld: Overworld) -> Env:
    """
    Wraps `overworld` in `RecordOutcome` around `RecordEpisodeStatistics`
    around a `TimeLimit` of three steps, the order `Overworld.specification`
    names them in, and resets it.
    """
    env = RecordOutcome(RecordEpisodeStatistics(TimeLimit(overworld, 3)))
    env.reset(seed=0)

    return env


@mark.parametrize(
    ("frame", "shape", "shrunk"),
    [
        param(
            [[0, 1, 2, 3], [4, 5, 6, 8], [255, 255, 9, 9], [255, 254, 9, 10]],
            (2, 2),
            [[3, 5], [255, 9]],
            id = "blocks-of-2-by-2"
        ),
        param(
            [[0, 1, 2, 3, 4, 5], [6, 7, 8, 9, 10, 14]],
            (1, 2),
            [[4, 8]],
            id = "blocks-of-2-by-3"
        )
    ]
)
def test_a_frame_shrinks_to_the_mean_of_each_block_rounding_a_half_up(
    frame     : list[list[int]],
    overworld : Overworld,
    shape     : tuple[int, int],
    shrunk    : list[list[int]]
):
    """
    Asserts that a frame shrinks into `shape` cells of `uint8`, each its
    block's mean with a half rounded up, so 2.5 becomes 3, 7.5 becomes 8,
    and 9.25 becomes 9, with no sum overflowing near 255 and no block taking
    in its neighbors' pixels.
    """
    result = ShrinkObservation(overworld, shape).observation(array(frame, uint8))

    assert (result.tolist(), result.dtype) == (shrunk, uint8)


@mark.parametrize(
    "shape",
    [
        param((72, 80),   id="blocks-of-2-by-2"),
        param((48, 32),   id="blocks-of-3-by-5"),
        param((144, 160), id="blocks-of-one-pixel"),
        param((1, 1),     id="one-block-of-the-whole-frame")
    ]
)
def test_a_frame_of_pyboy_shrinks_as_a_reshape_into_blocks_summed_shrinks_it(
    shaded : Overworld,
    shape  : tuple[int, int]
):
    """
    Asserts that a gray frame of PyBoy holding all four of its grays shrinks
    into the cells a reshape into `(height, rows, width, columns)` blocks
    gives once each block is summed, a half added, and the sum divided by
    the pixels each block holds, down to one block summing every pixel of
    the frame.
    """
    frame         = shaded.game_boy.grayscale
    height, width = shape
    blocks        = frame.reshape(height, 144 // height, width, 160 // width)
    pixels        = blocks.shape[1] * blocks.shape[3]

    assert unique(frame).tolist() == [0, 85, 153, 255]
    assert_array_equal(
        ShrinkObservation(shaded, shape).observation(frame),
        ((blocks.sum(axis=(1, 3)) + pixels // 2) // pixels).astype(uint8),
        strict = True
    )


@mark.usefixtures("walking")
def test_a_truncated_episode_reports_its_outcome_at_its_last_step_alone(recorded: Env):
    """
    Asserts that an episode `TimeLimit` truncates after three steps, each
    reaching a new square at 0.0625, reports no outcome before its last step
    and there the three steps, the four positions its start included, the
    return of 0.1875 the novelty pays, the time `RecordEpisodeStatistics`
    records, no termination, and the state the game's memory holds at
    that step: the square, the two scenes, the party, the battle, and the
    joypad it ignores.
    """
    memory = recorded.get_wrapper_attr("game_boy").emulator.memory
    memory[Symbol.W_IS_IN_BATTLE]           = 1
    memory[Symbol.W_JOY_IGNORE]             = 0xFF
    memory[Symbol.W_OAKS_LAB_CUR_SCRIPT]    = 4
    memory[Symbol.W_PALLET_TOWN_CUR_SCRIPT] = 7
    memory[Symbol.W_PARTY_COUNT]            = 2
    stand(memory, Position(map=0x00, x=5, y=6))
    infos = [recorded.step(0)[4] for _ in range(3)]

    assert ["outcome" in info for info in infos] == [False, False, True]
    assert ["recording" in info for info in infos] == [False, False, True]
    assert (infos[-1]["recording"].presses, infos[-1]["recording"].timer_div) == (
        bytes([0, 0, 0]),
        recorded.get_wrapper_attr("recording").timer_div
    )
    assert infos[-1]["outcome"] == Outcome(
        ending = Finale(
            battle        = 1,
            joy_ignore    = 0xFF,
            lab_script    = 4,
            pallet_script = 7,
            party         = 2,
            position      = Position(map=0x00, x=8, y=6)
        ),
        length     = 3,
        positions  = 4,
        reward     = 0.1875,
        seconds    = infos[-1]["episode"]["t"],
        shares     = {Term.GOAL: 0.0, Term.MILESTONE: 0.0, Term.NOVELTY: 0.1875},
        terminated = False
    )


def played_on(env: Env) -> tuple[dict[Entry, ndarray], Snapshot]:
    """
    Steps `env` twice.

    Returns:
        The observation its second step returns beside its capture there.
    """
    env.step(1)

    return env.step(2)[0], env.get_wrapper_attr("capture")()


def start(
    *,
    earliest : int,
    env      : Env,
    latest   : int,
    segment  : int,
    limit    : int = 50
) -> dict:
    """
    Sets on `env` the one window of `segment` from `earliest` to `latest`
    under `limit`, then resets it at a seed of 0.

    Returns:
        The observation the reset ends on.
    """
    window = Window(earliest=earliest, latest=latest, segment=segment)
    env.set_wrapper_attr("starts", Starts(limit=limit, windows=[window]))

    return env.reset(seed=0)[0]


def stepped(env: Env, presses: int) -> Env:
    """
    Resets `env` at seed 0 and steps it `presses` times with no press,
    leaving the stack holding those frames.

    Returns:
        The environment.
    """
    env.reset(seed=0)

    for _ in range(presses):
        env.step(0)

    return env


def test_a_bedroom_episode_truncates_at_the_limit_in_force_when_it_started(
    following: Callable[..., Env]
):
    """
    Asserts that an episode from Blue's bedroom takes no limit before the
    trainer sets one, and truncates at the third step under a limit of 3 set
    before its reset, a later limit leaving it alone, the limit standing in
    its recording.
    """
    env = following()
    env.reset(seed=0)

    assert [env.step(0)[3] for _ in range(4)] == [False] * 4
    assert env.get_wrapper_attr("recording").limit is None

    env.set_wrapper_attr("bedroom_limit", 3)
    env.reset(seed=0)
    env.set_wrapper_attr("bedroom_limit", 1)
    endings = [env.step(0) for _ in range(3)]

    assert [truncated for *_, truncated, _ in endings] == [False, False, True]
    assert endings[-1][4]["recording"].limit == 3


@mark.parametrize("cap", [1, 12, 13, EnvironmentSettings().max_episode_steps])
def test_a_demonstration_splits_into_a_segment_at_each_flag_it_sets(
    cap       : int,
    following : Callable[..., Env]
):
    """
    Asserts that the demonstration of 13 presses splits at the presses at
    steps 4, 8, and 12, each setting one more flag of the cartridge's, after
    keeping a snapshot before each press and one after the last, however far
    short of its length `max_episode_steps` falls.
    """
    env = following(max_episode_steps=cap)

    assert env.get_wrapper_attr("ends") == [4, 8, 12]
    assert len(env.get_wrapper_attr("snapshots")) == 14


def test_a_demonstration_keeps_each_state_compressed_through_zstd(
    following: Callable[..., Env]
):
    """
    Asserts that the state each snapshot of the demonstration keeps
    decompresses to one the size of the console's own, at under a tenth of
    that size.
    """
    env    = following()
    states = [snapshot.state for snapshot in env.get_wrapper_attr("snapshots")]
    sizes  = {len(decompress(state)) for state in states}

    assert sizes == {len(env.get_wrapper_attr("game_boy").state)}
    assert max(map(len, states)) < min(sizes) // 10


@mark.parametrize(
    ("goal", "presses", "message"),
    [
        param(
            Event.EVENT_GOT_STARTER,
            bytes(12),
            "the demonstration's 12 presses never set EVENT_GOT_STARTER",
            id = "short-of-the-goal"
        ),
        param(
            Event.EVENT_GOT_STARTER,
            bytes(14),
            "the demonstration sets EVENT_GOT_STARTER at its press on step 12, "
            "before the last of its 14 presses",
            id = "past-it"
        ),
        param(
            Event.EVENT_GOT_POKEDEX,
            bytes(13),
            "the demonstration's 13 presses never set EVENT_GOT_POKEDEX",
            id = "short-of-a-later-goal"
        ),
        param(
            Event.EVENT_GOT_STARTER,
            b"",
            "the demonstration's 0 presses never set EVENT_GOT_STARTER",
            id = "no-press"
        )
    ]
)
def test_a_demonstration_not_reaching_the_goal_at_its_last_press_is_refused(
    following : Callable[..., Env],
    goal      : Event,
    message   : str,
    presses   : bytes
):
    """
    Asserts that a demonstration never setting the run's goal is refused as
    the wrapper plays it, naming its presses and the goal, the Pokédex as
    much as the starter, and that one setting the goal before its last press
    is refused naming the step of the press that set it.
    """
    with raises(ValueError, match=f"^{escape(message)}$"):
        following(presses, goal=goal)


def test_a_played_back_bedroom_episode_keeps_the_limit_it_started_with(
    following: Callable[..., Env]
):
    """
    Asserts that a bedroom episode played back through a reset keeps the
    limit its recording holds, whatever the trainer now sets, truncating at
    the step the limit names.
    """
    env = following()
    env.set_wrapper_attr("bedroom_limit", 3)
    env.reset(seed=0)
    env.step(0)

    env.set_wrapper_attr("bedroom_limit", 9)
    env.set_wrapper_attr("resumed", env.get_wrapper_attr("recording"))
    env.reset()

    assert [env.step(0)[3] for _ in range(2)] == [False, True]


def test_a_replayed_start_ends_at_its_solved_segments_flag_with_the_same_reward(
    following: Callable[..., Env]
):
    """
    Asserts that an episode drawn from a solved segment starts at one of its
    covered steps, ends once it sets that segment's flag, and earns the same
    milestone reward as an episode from that segment's window.
    """
    env = following()
    env.set_wrapper_attr(
        "starts",
        Starts(
            limit   = 50,
            replay  = 0.999999,
            solved  = [Solved(moves=2, segment=0, steps=[2])],
            windows = [Window(
                earliest = 6,
                latest   = 8,
                moves    = 0,
                segment  = 1
            )]
        )
    )
    env.reset(seed=0)
    steps = [env.step(0) for _ in range(3)]
    *_, terminated, truncated, info = steps[-1]

    assert [any(taken[2:4]) for taken in steps] == [False, False, True]
    assert (terminated, truncated, info["succeeded"]) == (False, True, True)
    assert info["outcome"].length == 3
    assert info["outcome"].shares[Term.MILESTONE] == 0.1
    assert info["recording"].takeover.segment == 0
    assert info["recording"].takeover.step == 2


def test_a_reset_plays_a_recording_back_through_every_wrapper_beneath_it(
    made: Callable[..., Env]
):
    """
    Asserts that an environment on PyBoy given the recording of three
    steps of an unfinished episode observes at its next reset what a copy
    that played those steps observes, then truncates when that copy does,
    its time limit counting the replayed steps, with its outcome and its
    recording reporting the whole episode, and that the reset after it plays
    nothing back.
    """
    played, replaying = made(max_episode_steps=5), made(max_episode_steps=5)
    played.reset(seed=0)
    actions = default_rng(0).integers(played.action_space.n, size=5).tolist()

    for action in actions[:3]:
        observed, *_ = played.step(action)

    replaying.reset(seed=1)
    replaying.set_wrapper_attr("resumed", played.get_wrapper_attr("recording"))
    replayed, info = replaying.reset()

    assert info == {}
    assert replaying.get_wrapper_attr("resumed") is None
    assert_array_equal(replayed["frames"], observed["frames"])
    assert_array_equal(replayed["flags"], observed["flags"])

    endings = [
        (
            env.step(actions[3])[3:],
            env.step(actions[4])[3:]
        ) for env in (played, replaying)
    ]

    assert endings[0][0][0] is endings[1][0][0] is False
    assert endings[0][1][0] is endings[1][1][0] is True
    assert endings[0][1][1]["recording"] == endings[1][1][1]["recording"]
    assert endings[1][1][1]["outcome"].length == 5

    replaying.reset(seed=1)

    assert replaying.get_wrapper_attr("recording").presses == b""


@mark.parametrize(
    ("segment", "step", "limit", "length", "ended"),
    [
        param(0, 2, 50, 3, (False, True, True),  id="succeeding-at-a-flag"),
        param(2, 10, 50, 3, (True, False, True), id="reaching-the-starter"),
        param(0, 0, 2, 2, (False, True, False),  id="at-its-limit")
    ]
)
def test_a_start_ends_once_it_succeeds_or_reaches_its_limit(
    ended     : tuple[bool, bool, bool],
    following : Callable[..., Env],
    length    : int,
    limit     : int,
    segment   : int,
    step      : int
):
    """
    Asserts that an episode from a start ends at the step setting its
    segment's flag, truncated short of the starter and terminated at it,
    or at its limit, reporting whether it succeeded and recording the
    demonstration's presses before its own.
    """
    env = following()
    start(
        earliest = step,
        env      = env,
        latest   = step,
        limit    = limit,
        segment  = segment
    )
    steps = [env.step(0) for _ in range(length)]
    *_, terminated, truncated, info = steps[-1]

    assert [any(taken[2:4]) for taken in steps] == [False] * (length - 1) + [True]
    assert (terminated, truncated, info["succeeded"]) == ended
    assert info["outcome"].length == length
    assert info["recording"].takeover.step == step
    assert info["recording"].presses == bytes(step + length)


def test_a_reset_with_no_starts_begins_in_the_bedroom(following: Callable[..., Env]):
    """
    Asserts that with no starts set, a reset starts in the bedroom at the
    `timer_div` its seed draws, and the episode reports no success at its
    end.
    """
    env = following()
    env.reset(seed=0)

    assert env.get_wrapper_attr("recording") == Recording(
        presses   = b"",
        timer_div = default_rng(0).integers(256)
    )

    terminated = truncated = False

    while not (terminated or truncated):
        *_, terminated, truncated, info = env.step(0)

    assert (terminated, "succeeded" in info) == (True, False)


def test_a_restored_environment_plays_on_as_it_would_have(made: Callable[..., Env]):
    """
    Asserts that playing on from a restored snapshot reaches, byte for byte,
    the observation and the snapshot that playing straight on reaches, the
    emulator's state and every stacked frame among them.
    """
    env      = stepped(made(), 1)
    snapshot = env.get_wrapper_attr("capture")()
    straight = played_on(env)

    env.reset(options={"snapshot": snapshot})

    assert env.get_wrapper_attr("capture")() == snapshot

    replayed = played_on(env)

    assert replayed[1] == straight[1]

    for entry, values in straight[0].items():
        assert_array_equal(replayed[0][entry], values, err_msg=entry)


def test_a_segment_ends_at_a_flag_and_never_at_a_new_position_alone():
    """
    Asserts that a press earning the novelty alone ends no segment, whereas
    a press setting a flag beside a novelty ends one.
    """
    following           = FollowDemonstration.__new__(FollowDemonstration)
    following.snapshots = [
        SimpleNamespace(tally=SimpleNamespace(earned=earned)) for earned in (
            {},
            {Term.NOVELTY: 1},
            {Term.MILESTONE: 1, Term.NOVELTY: 2}
        )
    ]

    assert following.ends == [1]


def test_a_snapshot_restores_into_a_fresh_environment(made: Callable[..., Env]):
    """
    Asserts that another environment on the same cartridge restores a
    snapshot and plays on to what the one capturing it reaches, as a worker
    process restoring what another played does.
    """
    first  = stepped(made(), 1)
    second = made()

    second.reset(options={"snapshot": first.get_wrapper_attr("capture")()})
    first.step(3)
    second.step(3)

    assert second.get_wrapper_attr("capture")() == first.get_wrapper_attr("capture")()


def test_a_snapshot_restores_the_episodes_progress(made: Callable[..., Env]):
    """
    Asserts that a restored environment holds the flags, the positions,
    and the shares of the step it was captured at, so its next step earns
    only what the episode has not, and that no press carries over into its
    record.
    """
    env       = stepped(made(), 2)
    overworld = env.unwrapped
    memory    = overworld.game_boy.emulator.memory

    stand(memory, Position(map=1, x=2, y=3))
    set_event(Event.EVENT_OAK_APPEARED_IN_PALLET, memory)
    env.step(0)

    snapshot = env.get_wrapper_attr("capture")()

    stand(memory, Position(map=9, x=9, y=9))
    set_event(Event.EVENT_GOT_STARTER, memory)
    env.step(0)

    observed, _ = env.reset(options={"snapshot": snapshot})

    assert overworld.progress.position == Position(map=1, x=2, y=3)
    assert overworld.progress.tally == snapshot.tally
    assert overworld.progress.events == {Event.EVENT_OAK_APPEARED_IN_PALLET}
    assert observed[Entry.FLAGS].sum() == 1
    assert overworld.timer_div == snapshot.timer_div
    assert bytes(overworld.actions) == b""


def test_a_snapshot_restores_the_observation_the_environment_held(
    made: Callable[..., Env]
):
    """
    Asserts that a reset given the snapshot of a step returns the stack, the
    flags, and the grid that step observed rather than a stack padded out
    of its newest frame, beside an empty info dict, and that the environment
    then captures that snapshot again.
    """
    env = made()

    env.reset(seed=0)
    observed, *_ = env.step(0)

    capture  = env.get_wrapper_attr("capture")
    snapshot = capture()

    for _ in range(5):
        env.step(0)

    restored, info = env.reset(options={"snapshot": snapshot})

    assert (capture(), info) == (snapshot, {})

    for entry, values in observed.items():
        assert_array_equal(restored[entry], values, err_msg=entry)


def test_a_start_along_a_demonstration_takes_no_bedroom_limit(
    following: Callable[..., Env]
):
    """
    Asserts that an episode from a start along the demonstration ignores the
    bedroom limit, ending at its own limit of 5 steps.
    """
    env = following()
    env.set_wrapper_attr("bedroom_limit", 2)
    start(
        earliest = 0,
        env      = env,
        latest   = 0,
        limit    = 5,
        segment  = 2
    )
    steps = [env.step(0) for _ in range(5)]

    assert [truncated for *_, truncated, _ in steps] == [False] * 4 + [True]
    assert steps[-1][4]["recording"].limit is None


def test_a_start_falling_short_by_less_than_the_tolerance_succeeds(
    following: Callable[..., Env]
):
    """
    Asserts that under a tolerance of a milestone, an episode from a start
    whose segment pays one succeeds at its first step.
    """
    env = following(tolerance=0.1)
    start(
        earliest = 0,
        env      = env,
        latest   = 0,
        segment  = 0
    )
    *_, truncated, info = env.step(0)

    assert (truncated, info["succeeded"]) == (True, True)


def test_a_start_observes_the_frames_the_demonstration_stacked_there(
    following: Callable[..., Env]
):
    """
    Asserts that a start at step 6 observes the frames and the flags the
    demonstration observed there, leaving those frames in the stack the next
    step pushes onto.
    """
    env      = following()
    observed = start(
        earliest = 6,
        env      = env,
        latest   = 6,
        segment  = 1
    )
    stack = env.get_wrapper_attr("snapshots")[6].stack(observed[Entry.FRAMES].shape)

    assert_array_equal(observed[Entry.FRAMES], stack, strict=True)
    assert observed[Entry.FLAGS].tolist() == [
        [int(event is Event.EVENT_OAK_APPEARED_IN_PALLET) for event in Event]
    ]

    stepped, *_ = env.step(0)

    assert_array_equal(stepped[Entry.FRAMES][:-1], stack[1:], strict=True)


@mark.parametrize("latest", [None, 0])
def test_max_episode_steps_truncates_an_episode_along_a_long_demonstration(
    following : Callable[..., Env],
    latest    : int | None
):
    """
    Asserts that along the demonstration of 13 presses, `max_episode_steps`
    of 3 still truncates an episode from Blue's bedroom, or from a start
    at step 0 of the first segment's window, at its own third step and not
    before, the start alone reporting whether it succeeded, here that it
    did not.
    """
    env = following(max_episode_steps=3)

    if latest is None:
        env.reset(seed=0)
    else:
        start(
            earliest = latest,
            env      = env,
            latest   = latest,
            segment  = 0
        )

    endings = [env.step(0)[2:] for _ in range(3)]

    assert [(terminated, truncated) for terminated, truncated, _ in endings] == [
        (False, False),
        (False, False),
        (False, True)
    ]
    assert endings[-1][2].get("succeeded") is (None if latest is None else False)


def test_a_takeover_plays_back_as_the_episode_it_left_unfinished(
    following: Callable[..., Env]
):
    """
    Asserts that an environment given the recording of an unfinished episode
    from a start resumes it at its next reset, observing what the episode
    observed and ending where it ends, whatever starts it holds.
    """
    played, replaying = following(), following()
    start(
        earliest = 5,
        env      = played,
        latest   = 5,
        segment  = 1
    )

    for _ in range(2):
        observed, *_ = played.step(0)

    replaying.set_wrapper_attr("resumed", played.get_wrapper_attr("recording"))
    replayed, _ = replaying.reset()

    assert_array_equal(replayed[Entry.FLAGS], observed[Entry.FLAGS])
    assert replaying.get_wrapper_attr("takeover") == Takeover(
        limit     = 50,
        segment   = 1,
        step      = 5,
        timer_div = played.get_wrapper_attr("takeover").timer_div
    )
    assert [env.step(0)[2:4] for env in (played, replaying)] == [(False, False)] * 2
    assert [env.step(0)[2:4] for env in (played, replaying)] == [(False, True)] * 2


def test_a_zero_replay_share_draws_no_extra_value_from_the_generator(
    following: Callable[..., Env]
):
    """
    Asserts that with `replay` at zero, carrying a solved segment draws the
    same sequence of takeovers from the environment's generator as carrying
    none.
    """
    first, second = following(), following()
    windows       = [Window(
        earliest = 6,
        latest   = 8,
        moves    = 1,
        segment  = 1
    )]
    first.set_wrapper_attr("starts", Starts(limit=50, windows=windows))
    second.set_wrapper_attr(
        "starts",
        Starts(
            limit   = 50,
            replay  = 0.0,
            solved  = [Solved(moves=2, segment=0, steps=[0, 3])],
            windows = windows
        )
    )

    for seed in (5, None, None, None):
        first.reset(seed=seed)
        second.reset(seed=seed)

        assert first.get_wrapper_attr("takeover") == second.get_wrapper_attr("takeover")


def test_an_episode_reaching_the_goal_reports_its_termination(
    overworld : Overworld,
    recorded  : Env
):
    """
    Asserts that an episode whose first step sets its goal's flag reports
    there an outcome of one step that terminated, paying the goal alone and
    recording the step first setting the flag.
    """
    set_event(Event.EVENT_GOT_STARTER, overworld.game_boy.emulator.memory)
    *_, terminated, truncated, info = recorded.step(0)
    outcome = info["outcome"]

    assert (terminated, truncated, outcome.length, outcome.shares, outcome.flags) == (
        True, False, 1,
        {Term.GOAL: 0.5, Term.MILESTONE: 0.0, Term.NOVELTY: 0.0},
        {Event.EVENT_GOT_STARTER: 1}
    )


def test_each_start_draws_a_share_from_the_solved_segments_covered_steps(
    following: Callable[..., Env]
):
    """
    Asserts that with `replay` set beside `solved`, resets draw both from
    the solved segments' covered steps and from the unsolved windows, never
    drawing an uncovered step, and that a seed repeats the draws.
    """
    env    = following()
    starts = Starts(
        limit   = 50,
        replay  = 0.5,
        solved  = [Solved(moves=2, segment=0, steps=[0, 3])],
        windows = [Window(
            earliest = 6,
            latest   = 8,
            moves    = 1,
            segment  = 1
        )]
    )
    env.set_wrapper_attr("starts", starts)
    drawn = []

    for seed in (3, *[None] * 40, 3):
        env.reset(seed=seed)
        drawn.append(env.get_wrapper_attr("takeover"))

    assert drawn[0] == drawn[-1]
    assert {
        (takeover.segment, takeover.moves, takeover.step) for takeover in drawn
    } == {(0, 2, 0), (0, 2, 3), (1, 1, 6), (1, 1, 7), (1, 1, 8)}


def test_each_start_draws_its_segment_step_and_div_from_the_windows(
    following: Callable[..., Env]
):
    """
    Asserts that resets with no seed after a seeded one draw each start's
    segment among the windows set, its step within that segment's window,
    and its `timer_div` from the environment's generator, the seed repeating
    the draws, and that each start carries its window's moves.
    """
    env     = following()
    windows = [
        Window(
            earliest = 0,
            latest   = 3,
            moves    = 1,
            segment  = 0
        ),
        Window(
            earliest = 9,
            latest   = 11,
            moves    = 4,
            segment  = 2
        )
    ]
    env.set_wrapper_attr("starts", Starts(limit=50, windows=windows))
    drawn = []

    for seed in (3, *[None] * 30, 3):
        env.reset(seed=seed)
        drawn.append(env.get_wrapper_attr("takeover"))

    assert drawn[0] == drawn[-1]
    assert {(
        takeover.segment, takeover.moves,
        takeover.step in range(
            windows[takeover.segment // 2].earliest,
            windows[takeover.segment // 2].latest + 1
        )
    ) for takeover in drawn} == {(0, 1, True), (2, 4, True)}
    assert len({takeover.timer_div for takeover in drawn}) > 1


def test_replayed_starts_take_their_share_split_evenly_among_the_solved_segments(
    following: Callable[..., Env]
):
    """
    Asserts that at a `replay` of a quarter, a quarter of the starts come
    from the solved segments, half of them from each of the two.
    """
    env = following()
    env.reset(seed=0)
    starts = Starts(
        limit   = 50,
        replay  = 0.25,
        solved  = [Solved(segment=0, steps=[0]), Solved(segment=2, steps=[9])],
        windows = [Window(earliest=6, latest=8, segment=1)]
    )
    drawn = Counter(
        env.get_wrapper_attr("draw")(starts).segment for _ in range(4000)
    )

    assert [drawn[segment] / 4000 for segment in range(3)] == approx(
        [0.125, 0.75, 0.125],
        abs = 0.03
    )


def test_the_wrapper_sits_where_the_specification_names_it(
    following: Callable[..., Env]
):
    """
    Asserts that `FollowDemonstration` wraps `ProgressObservation` beneath
    `RecordEpisodeStatistics`, so the statistics count an episode's own
    steps alone.
    """
    assert isinstance(following().env.env.env, FollowDemonstration)
