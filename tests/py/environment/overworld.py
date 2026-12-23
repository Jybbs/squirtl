"""
Pins how `Overworld` keeps Gymnasium's environment contract, covering:

- `check_env` on the unwrapped environment, which imports nothing from the
  agent, and the intro, the presses, the frames, and the close it makes
- The DIV each reset draws, its idle frame, and the progress it restarts
- The recording each episode keeps, the reset that starts from one, and the
  return playing it back reaches, to the last bit `RecordEpisodeStatistics`
  records
- The start of an episode taking over from a demonstration, played from
  the bedroom or restored from a snapshot, the DIV it writes, and the return of
  its own steps alone that playing it back reaches
- Each step's reward, termination, and shares, and the truncation and the
  statistics each episode records
- The gray frame each step observes, which Gymnasium's
  `GrayscaleObservation` makes of the RGB screen the step renders
- The wrappers, spaces, grid, flags, render, and render rate it is made
  with, and an agent learning from its observations
"""

from collections.abc  import Callable
from common.console   import StandIn, set_event, shade, stand
from compression.zstd import compress
from gymnasium        import Env, make
from gymnasium.spaces import Box, Discrete
from gymnasium.utils.env_checker import check_env
from gymnasium.wrappers          import AddRenderObservation, GrayscaleObservation, RecordEpisodeStatistics, TimeLimit
from hashlib        import sha256
from json           import loads
from numpy          import argwhere, float32, uint8, unique
from numpy.random   import default_rng
from numpy.testing  import assert_allclose, assert_array_equal
from pytest         import MonkeyPatch, approx, mark, param
from subprocess     import check_output
from sys            import executable
from torch          import equal
from torch.nn.utils import parameters_to_vector

from squirtl.agent.learner         import DQN, matching_networks
from squirtl.agent.networks        import acting_network, tensors
from squirtl.agent.schemas         import AgentSettings, Algorithm
from squirtl.emulator              import console
from squirtl.emulator.schemas      import Button, Cartridge, EmulatorSettings, Symbol
from squirtl.environment.overworld import Overworld
from squirtl.environment.schemas   import Entry, EnvironmentSettings, Recording, Snapshot, Takeover
from squirtl.reward.schemas        import Event, Position, ProgressTally, RewardSettings, Term


def test_a_build_plays_the_intro_before_any_reset(overworld: Overworld):
    """
    Asserts that building the environment plays the intro once at a
    `timer_div` of 0 and resets nothing, then saves the state that leaves
    for its `digest`, the SHA-256 of the stand-in's 64 KiB of zeros, and
    reads the screen that sizes its observation space.
    """
    assert (overworld.game_boy.emulator.calls, overworld.digest) == (
        [("start_game", 0), ("save_state",), ("screen",)],
        sha256(bytes(0x10000)).hexdigest()
    )


def test_a_close_stops_the_emulator_without_saving(overworld: Overworld):
    """
    Asserts that closing the environment stops the emulator with no save.
    """
    overworld.close()

    assert overworld.game_boy.emulator.calls[-1] == ("stop", False)


def test_a_reset_given_a_recording_matches_a_seeded_reset_at_its_timer_div(
    overworld: Overworld
):
    """
    Asserts that a reset given a recording in its options makes the calls
    a seeded reset drawing the recording's `timer_div` makes, reaching
    the same frame and starting the same recording, since a reset at one
    `timer_div` always leaves the console in one state.
    """
    resets = []

    for options, seed in (
        ({}, 0),
        (
            {
                "recording": Recording(
                    presses   = b"",
                    timer_div = default_rng(0).integers(256)
                )
            },
            None
        )
    ):
        overworld.game_boy.emulator.calls.clear()
        frame, _ = overworld.reset(options=options, seed=seed)
        resets.append(
            (
                overworld.game_boy.emulator.calls.copy(),
                frame.tolist(),
                overworld.recording
            )
        )

    assert resets[0] == resets[1]


def test_a_reset_given_a_snapshot_alone_takes_up_its_progress_and_its_div(
    overworld: Overworld
):
    """
    Asserts that a reset given a snapshot and no recording loads its state
    with no press and no tick, takes up the progress it holds, and records
    the DIV it holds as the episode's own.
    """
    calls = overworld.game_boy.emulator.calls
    tally = ProgressTally.read(overworld.game_boy).model_copy(update={"steps": 3})
    calls.clear()
    overworld.reset(
        options = {
            "snapshot": Snapshot(
                frames    = compress(bytes(4)),
                state     = compress(bytes(0x10000)),
                tally     = tally,
                timer_div = 7
            )
        }
    )

    assert calls == [("load_state",), ("screen",)]
    assert (overworld.progress.tally, overworld.recording.timer_div) == (tally, 7)


@mark.parametrize(
    ("action", "pressed"),
    [
        param(0, [], id="no-press"),
        *(
            param(action, [("button", button, 3)], id=button)
            for action, button in enumerate(Button, start=1)
        )
    ]
)
def test_each_action_makes_its_press_then_advances_the_steps_frames(
    action    : int,
    overworld : Overworld,
    pressed   : list[tuple[str, Button, int]]
):
    """
    Asserts that action 0 presses nothing and action `n` the `n`th `Button`
    as declared, held for `hold`, before one tick of `frames_per_step`
    frames and the read of the screen it ends on.
    """
    overworld.reset(seed=0)
    overworld.game_boy.emulator.calls.clear()
    overworld.step(action)

    assert overworld.game_boy.emulator.calls == [*pressed, ("tick", 20), ("screen",)]


def test_a_reset_starts_the_progress_afresh(overworld: Overworld):
    """
    Asserts that a position an earlier episode reached earns novelty again
    in the episode after a reset, since each reset starts its own progress.
    """
    memory  = overworld.game_boy.emulator.memory
    rewards = []

    for _ in range(2):
        stand(memory, Position(map=0, x=0, y=0))
        overworld.reset(seed=0)
        stand(memory, Position(map=0, x=1, y=0))
        rewards.append(overworld.step(0)[1])

    assert rewards == [0.0625, 0.0625]


def test_a_takeover_given_a_snapshot_restores_it_in_place_of_the_presses(
    overworld: Overworld
):
    """
    Asserts that a reset given a snapshot beside a recording that took over
    loads the snapshot's state, reads its frame, and writes the takeover's
    DIV, with no press and no tick, starting a progress of its own steps
    alone and holding the presses before the takeover in its recording.
    """
    memory    = overworld.game_boy.emulator.memory
    calls     = overworld.game_boy.emulator.calls
    recording = Recording(
        presses  = bytes([3]),
        takeover = Takeover(
            limit     = 9,
            segment   = 1,
            step      = 1,
            timer_div = 4
        ),
        timer_div = 7
    )
    tally = ProgressTally.read(overworld.game_boy).model_copy(update={"steps": 3})
    calls.clear()
    overworld.reset(
        options = {
            "recording" : recording,
            "snapshot"  : Snapshot(
                frames    = compress(bytes(4)),
                state     = compress(bytes(9) + b"\x05" + bytes(0xFFF6)),
                tally     = tally,
                timer_div = 7
            )
        }
    )

    assert calls == [("load_state",), ("screen",), ("_set_timer_div", 4)]
    assert (memory[9], overworld.recording, overworld.progress.steps) == (
        5, recording, 0
    )


@mark.parametrize("seed", [param(0, id="seed-0"), param(1, id="seed-1")])
def test_a_reset_writes_a_div_its_seed_draws_then_draws_one_idle_frame(
    overworld : Overworld,
    seed      : int
):
    """
    Asserts that a seeded reset hands the game wrapper the first of DIV's
    256 values its seed draws, from the `PCG64` generator Gymnasium and
    `default_rng` both build, then advances one idle frame and reads its
    screen.
    """
    overworld.game_boy.emulator.calls.clear()
    overworld.reset(seed=seed)

    assert overworld.game_boy.emulator.calls == [
        ("reset_game", default_rng(seed).integers(256)),
        ("tick", 1),
        ("screen",)
    ]


def test_an_agent_learns_from_the_observations_the_environment_makes(
    made: Callable[..., Env]
):
    """
    Asserts that an agent built over the environment's own spaces stores
    each observation its steps reach and takes an update on a batch of them
    that changes its online network.
    """
    env   = made()
    agent = DQN(
        actions  = env.action_space.n,
        seed     = 0,
        settings = AgentSettings(
            batch_size   = 4,
            capacity     = 64,
            device       = "cpu",
            warmup_steps = 4
        ),
        space = env.observation_space,
        steps = 8
    )
    observation, _ = env.reset(seed=0)
    agent.begin(observation)

    for _ in range(8):
        action = agent.act(observation)
        observation, reward, terminated, _, _ = env.step(action)
        agent.remember(action, observation, reward, terminated)

    online = parameters_to_vector(agent.network.parameters())
    agent.update()

    assert not equal(parameters_to_vector(agent.network.parameters()), online)


def test_an_episode_ends_at_the_goal_its_settings_name(
    cartridge   : Cartridge,
    monkeypatch : MonkeyPatch,
    settings    : RewardSettings
):
    """
    Asserts that an environment whose settings name `EVENT_GOT_POKEDEX` as
    its goal pays the starter as a milestone without ending the episode, and
    the Pokédex as the goal, which ends it.
    """
    monkeypatch.setattr(console, "PyBoy", StandIn)
    overworld = Overworld(
        cartridge,
        EmulatorSettings(hold=3),
        EnvironmentSettings(frames_per_step=20, goal=Event.EVENT_GOT_POKEDEX),
        settings
    )
    overworld.reset(seed=0)
    steps = []

    for event in (Event.EVENT_GOT_STARTER, Event.EVENT_GOT_POKEDEX):
        set_event(event, overworld.game_boy.emulator.memory)
        steps.append(overworld.step(0)[1:3])

    assert steps == [(settings.milestone, False), (settings.goal, True)]


@mark.parametrize(
    ("event", "reward", "terminated"),
    [
        param(Event.EVENT_OAK_APPEARED_IN_PALLET, 0.125, False, id="a-milestone"),
        param(Event.EVENT_GOT_STARTER,            0.5,   True,  id="the-starter")
    ]
)
def test_a_step_returns_its_score_and_never_truncates(
    event      : Event,
    overworld  : Overworld,
    reward     : float,
    terminated : bool
):
    """
    Asserts that a step returns the gray frame it ends on, the reward
    its score totals, whether it reached the goal, no truncation, which
    `TimeLimit` reports, and each term's share as its info dict.
    """
    overworld.reset(seed=0)
    set_event(event, overworld.game_boy.emulator.memory)
    frame, earned, ended, truncated, info = overworld.step(0)

    assert_array_equal(frame, overworld.game_boy.grayscale, strict=True)
    assert (earned, ended, truncated) == (reward, terminated, False)
    assert info == {
        term: reward if term is Event.EVENT_GOT_STARTER.terms[event] else 0.0
        for term in Term
    }


def test_resets_with_no_seed_draw_on_from_the_seeded_generator(overworld: Overworld):
    """
    Asserts that resets after a seeded one draw each episode's `timer_div`
    on from the generator that seed started, rather than reseeding it.
    """
    for seed in (5, None, None):
        overworld.reset(seed=seed)

    assert [
        call[1] for call in overworld.game_boy.emulator.calls if call[0] == "reset_game"
    ] == default_rng(5).integers(256, size=3).tolist()


def test_the_action_space_offers_no_press_and_each_button(overworld: Overworld):
    """
    Asserts that the action space holds one action for no press and one for
    each `Button`, so no action presses START or SELECT.
    """
    assert overworld.action_space == Discrete(len(Button) + 1)


def test_the_environment_imports_nothing_from_the_agent():
    """
    Asserts that importing the environment's modules in a fresh interpreter
    imports no module of `squirtl.agent`.
    """
    assert "squirtl.agent" not in check_output(
        [
            executable, "-c",
            "import sys, squirtl.environment.overworld; print(*sys.modules)"
        ],
        text = True
    )


@mark.parametrize(
    ("fields", "shapes"),
    [
        param(
            {},
            {
                Entry.FLAGS  : (1, len(Event)),
                Entry.FRAMES : (4, 72, 80),
                Entry.GRID   : (1, 48, 48)
            },
            id = "the-defaults"
        ),
        param(
            {"frame_stack": 2, "grid_size": 9, "frame_shape": (36, 40)},
            {
                Entry.FLAGS  : (1, len(Event)),
                Entry.FRAMES : (2, 36, 40),
                Entry.GRID   : (1, 9, 9)
            },
            id = "other-shapes"
        ),
        param(
            {"party": True},
            {
                Entry.FLAGS  : (1, len(Event)),
                Entry.FRAMES : (4, 72, 80),
                Entry.GRID   : (1, 48, 48),
                Entry.PARTY  : (1, 12)
            },
            id = "with-the-party"
        )
    ]
)
def test_the_observation_lies_in_its_space_at_the_shapes_the_settings_name(
    made   : Callable[..., Env],
    fields : dict[str, object],
    shapes : dict[Entry, tuple[int, ...]]
):
    """
    Asserts that each entry takes the shape the settings name, the frames
    `frame_stack` deep at `frame_shape` in the `uint8` `Box` from 0 to 255,
    the grid `grid_size` a side, one flag per `Event`, and where `party`
    is set, the `(1, 12)` `float32` `Box` from 0 to 1, and that a reset's
    observation lies in the space declared in each entry's dtype, which
    `MultiBinary.contains` leaves unchecked.
    """
    env            = made(**fields)
    observation, _ = env.reset(seed=0)

    assert {key: value.shape for key, value in observation.items()} == shapes
    assert {key: value.dtype for key, value in observation.items()} == {
        key: entry.dtype for key, entry in env.observation_space.items()
    }
    assert env.observation_space.contains(observation)
    assert env.observation_space[Entry.FRAMES] == Box(
        0,
        255,
        shapes[Entry.FRAMES],
        uint8
    )

    if fields.get("party"):
        assert env.observation_space[Entry.PARTY] == Box(0, 1, (1, 12), float32)


def test_the_environment_is_made_through_its_spec_with_gymnasiums_wrappers(
    made: Callable[..., Env]
):
    """
    Asserts that the environment's spec names it, every wrapper shaping its
    observation, and the two recording each episode, in the order each wraps
    the last, and that `gymnasium.make` remakes from it an environment of an
    equal spec.
    """
    spec = made().spec

    assert (
        spec.id, spec.max_episode_steps,
        [wrapper.name for wrapper in spec.additional_wrappers]
    ) == (
        "squirtl/Overworld-v0", 10_240,
        [
            "ShrinkObservation", "FrameStackObservation", "ProgressObservation",
            "LimitBedroom", "RecordEpisodeStatistics",
            "RecordOutcome", "ReplayRecording"
        ]
    )

    with make(spec) as remade:
        assert remade.spec == spec


@mark.parametrize("algorithm", Algorithm)
def test_a_checkpoint_recorded_without_party_loads_from_legacy_settings(
    algorithm : Algorithm,
    made      : Callable[..., Env]
):
    """
    Asserts that weights saved for an environment without `Entry.PARTY` load
    cleanly into a network built from `EnvironmentSettings` decoded from
    JSON lacking the `party` key.
    """
    legacy = loads(EnvironmentSettings().model_dump_json())
    legacy.pop("party")
    env   = made(party=EnvironmentSettings.model_validate(legacy).party)
    saved = acting_network(
        env.action_space.n,
        algorithm,
        env.observation_space
    ).state_dict()
    reloaded = acting_network(env.action_space.n, algorithm, env.observation_space)

    assert Entry.PARTY not in env.observation_space.spaces

    with matching_networks():
        reloaded.load_state_dict(saved)


@mark.parametrize("algorithm", Algorithm)
def test_each_agents_network_runs_on_observations_with_party_enabled(
    algorithm : Algorithm,
    made      : Callable[..., Env]
):
    """
    Asserts that every agent's network builds an encoder for `Entry.PARTY`
    and scores observations when `party` is enabled, and that DQN updates on
    batches holding the party entry.
    """
    env            = made(party=True)
    observation, _ = env.reset(seed=0)
    network        = acting_network(
        env.action_space.n,
        algorithm,
        env.observation_space
    )
    batched = {key: value[None] for key, value in observation.items()}

    assert Entry.PARTY in network.encoder.encoders
    assert network(tensors("cpu", batched)).shape == (1, env.action_space.n)

    if algorithm is Algorithm.DQN:
        agent = DQN(
            actions  = env.action_space.n,
            seed     = 0,
            settings = AgentSettings(
                batch_size   = 4,
                capacity     = 64,
                device       = "cpu",
                warmup_steps = 4
            ),
            space = env.observation_space,
            steps = 8
        )
        agent.begin(observation)

        for _ in range(8):
            action = agent.act(observation)
            observation, reward, terminated, _, _ = env.step(action)
            agent.remember(action, observation, reward, terminated)

        online = parameters_to_vector(agent.network.parameters())
        agent.update()

        assert not equal(parameters_to_vector(agent.network.parameters()), online)


def test_the_frame_a_step_observes_is_gymnasiums_grayscale_of_its_render(
    made: Callable[..., Env]
):
    """
    Asserts that the gray frame a step on PyBoy observes is, pixel for
    pixel, the one Gymnasium's `GrayscaleObservation` makes of the RGB
    screen the step renders, on a frame `shade` draws all four of PyBoy's
    grays into.
    """
    with make(made().spec, render_mode="rgb_array") as env:
        overworld = env.unwrapped
        # `AddRenderObservation` resets and renders `overworld` as it is built.
        grayscale = GrayscaleObservation(AddRenderObservation(overworld))
        shade(overworld.game_boy)
        frame = overworld.step(0)[0]

        assert unique(frame).tolist() == [0, 85, 153, 255]
        assert_array_equal(
            frame,
            grayscale.observation(overworld.render()),
            strict = True
        )


def test_the_observation_carries_party_hp_and_level_shares_when_enabled(
    made: Callable[..., Env]
):
    """
    Asserts that with `party` enabled, each party slot up to `wPartyCount`
    reports its HP as a share of its maximum and its level as a share of
    100, slots past `wPartyCount` read as zero, the sent-out Pokémon reads
    its HP from `wBattleMon` in a battle, a zero maximum HP reads as zero,
    out-of-range memory values clamp into `[0, 1]`, and the sixth slot of a
    full party fills the last two shares.
    """
    env        = made(party=True)
    started, _ = env.reset(seed=0)
    memory     = env.unwrapped.game_boy.emulator.memory

    assert started[Entry.PARTY].tolist() == [[0.0] * 12]

    for slot, (hp, level, max_hp) in enumerate(
        [(15, 5, 20), (260, 50, 400), (10, 9, 20)]
    ):
        base = Symbol.W_PARTY_MONS + 0x2C * slot

        memory[base + 0x01 : base + 0x03] = hp.to_bytes(2)
        memory[base + 0x21]               = level
        memory[base + 0x22 : base + 0x24] = max_hp.to_bytes(2)

    memory[Symbol.W_PARTY_COUNT] = 2
    stepped, *_ = env.step(0)

    assert_allclose(
        stepped[Entry.PARTY],
        [[0.75, 0.05, 0.65, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]],
        atol = 1e-6,
        rtol = 0
    )

    memory[Symbol.W_IS_IN_BATTLE]      = 1
    memory[Symbol.W_BATTLE_MON]        = 0xB0
    memory[Symbol.W_PLAYER_MON_NUMBER] = 1
    memory[Symbol.W_BATTLE_MON + 1 : Symbol.W_BATTLE_MON + 3] = (100).to_bytes(2)
    battling, *_ = env.step(0)

    assert_allclose(
        battling[Entry.PARTY],
        [[0.75, 0.05, 0.25, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]],
        atol = 1e-6,
        rtol = 0
    )

    memory[Symbol.W_IS_IN_BATTLE] = 0
    memory[Symbol.W_PARTY_MONS + 0x22 : Symbol.W_PARTY_MONS + 0x24] = (0).to_bytes(2)
    memory[Symbol.W_PARTY_MONS + 0x2C + 0x01 : Symbol.W_PARTY_MONS + 0x2C + 0x03] = (
        500
    ).to_bytes(2)
    memory[Symbol.W_PARTY_MONS + 0x2C + 0x21] = 120
    clamped, *_ = env.step(0)

    assert env.observation_space.contains(clamped)
    assert_allclose(
        clamped[Entry.PARTY],
        [[0.0, 0.05, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]],
        atol = 1e-6,
        rtol = 0
    )

    base = Symbol.W_PARTY_MONS + 0x2C * 5

    memory[Symbol.W_PARTY_COUNT]      = 6
    memory[base + 0x01 : base + 0x03] = (30).to_bytes(2)
    memory[base + 0x21]               = 100
    memory[base + 0x22 : base + 0x24] = (40).to_bytes(2)
    filled, *_ = env.step(0)

    assert_allclose(filled[Entry.PARTY][0, 10:], [0.75, 1.0], atol=1e-6, rtol=0)


def test_the_observation_carries_the_grid_and_the_flags_of_the_episodes_progress(
    made: Callable[..., Env]
):
    """
    Asserts that a reset's grid marks the player's square alone, and that a
    step onto a new square setting a milestone's flag observes both squares
    and that flag, paying the novelty and the milestone.
    """
    env        = made()
    started, _ = env.reset(seed=0)
    memory     = env.unwrapped.game_boy.emulator.memory

    stand(memory, Position(map=0, x=1, y=0))
    set_event(Event.EVENT_OAK_APPEARED_IN_PALLET, memory)
    stepped, reward, *_ = env.step(0)

    assert argwhere(started[Entry.GRID][0]).tolist() == [[24, 24]]
    assert argwhere(stepped[Entry.GRID][0]).tolist() == [[24, 23], [24, 24]]
    assert stepped[Entry.FLAGS][0].tolist() == [
        int(event is Event.EVENT_OAK_APPEARED_IN_PALLET) for event in Event
    ]
    assert reward == approx(RewardSettings().milestone + RewardSettings().novelty)


def test_the_render_is_the_rgb_screen(made: Callable[..., Env]):
    """
    Asserts that the environment made in the `rgb_array` mode its metadata
    declares renders the screen the console shows, a `(144, 160, 3)` array
    of `uint8` holding its RGB channels.
    """
    with make(made().spec, render_mode="rgb_array") as env:
        env.reset(seed=0)
        render = env.render()

        assert (render.shape, render.dtype) == ((144, 160, 3), uint8)
        assert_array_equal(render, env.unwrapped.game_boy.screen)


def test_the_render_rate_is_one_frame_per_step_at_the_consoles_speed(
    made: Callable[..., Env]
):
    """
    Asserts that the environment renders at the steps a Game Boy takes
    a second at its own speed, the 59.7275 frames a second that Pan
    Docs's 4.194304 MHz clock and 70224 dots a frame give, divided by
    `frames_per_step`.
    """
    assert made(frames_per_step=20).metadata["render_fps"] == approx(59.7275 / 20)


@mark.usefixtures("walking")
def test_an_episode_keeps_its_timer_div_and_each_action_as_its_recording(
    overworld: Overworld
):
    """
    Asserts that an episode's recording holds the `timer_div` its reset drew
    and each step's action in the order the steps took them.
    """
    overworld.reset(seed=0)

    for action in (2, 0, 6):
        overworld.step(action)

    assert overworld.recording == Recording(
        presses   = bytes([2, 0, 6]),
        timer_div = default_rng(0).integers(256)
    )


def test_the_time_limit_truncates_the_episode_and_records_it(made: Callable[..., Env]):
    """
    Asserts that the environment truncates an episode on its
    `max_episode_steps`-th step and not before, never terminating it, and
    reports its length in the statistics `RecordEpisodeStatistics` adds.
    """
    env = made(max_episode_steps=3)
    env.reset(seed=0)
    steps = [env.step(0) for _ in range(3)]

    assert [(terminated, truncated) for _, _, terminated, truncated, _ in steps] == [
        (False, False),
        (False, False),
        (False, True)
    ]
    assert steps[-1][-1]["episode"]["l"] == 3


@mark.usefixtures("walking")
def test_playing_a_recording_reaches_the_return_its_episode_earned(
    overworld: Overworld
):
    """
    Asserts that playing an episode's recording back presses each of its
    buttons again from its start and reaches the return the episode's steps
    summed, three new squares at 0.0625 each.
    """
    calls = overworld.game_boy.emulator.calls
    overworld.reset(seed=0)

    assert [
        sum(overworld.step(action)[1] for action in (1, 4, 4)),
        overworld.play(overworld.recording)
    ] == [0.1875, 0.1875]
    assert [call for call in calls if call[0] == "button"] == [
        ("button", Button.A, 3),
        ("button", Button.LEFT, 3),
        ("button", Button.LEFT, 3)
    ] * 2


@mark.parametrize(
    "settings",
    [param(
        RewardSettings(goal=0.5, milestone=0.125, novelty=0.1),
        id = "a-tenth-a-square"
    )]
)
@mark.usefixtures("walking")
def test_playing_a_recording_reaches_the_return_gymnasium_records_to_the_last_bit(
    overworld: Overworld
):
    """
    Asserts that playing back eight steps that each reach a new square
    at 0.1 reaches the return `RecordEpisodeStatistics` records for them,
    adding each reward in turn to 0.7999999999999999, where `sum` reaches
    0.8.
    """
    recorded = RecordEpisodeStatistics(TimeLimit(overworld, 8))
    recorded.reset(seed=0)
    *_, info = [recorded.step(0)[4] for _ in range(8)]

    assert [overworld.play(overworld.recording), info["episode"]["r"]] == [
        0.7999999999999999
    ] * 2


@mark.usefixtures("walking")
def test_a_takeover_plays_the_demonstrations_presses_then_writes_its_div(
    overworld: Overworld
):
    """
    Asserts that a reset given a recording that took over from a
    demonstration at its second step plays the demonstration's first two
    presses from the bedroom, then writes the takeover's DIV, and starts
    the progress there, so playing the recording back steps through the
    episode's own presses alone and reaches the return of its two new
    squares.
    """
    calls     = overworld.game_boy.emulator.calls
    recording = Recording(
        presses  = bytes([1, 4, 2, 2]),
        takeover = Takeover(
            limit     = 9,
            segment   = 0,
            step      = 2,
            timer_div = 200
        ),
        timer_div = 7
    )
    calls.clear()
    overworld.reset(options={"recording": recording})

    assert calls == [
        ("reset_game", 7),
        ("tick", 1),
        ("screen",),
        ("button", Button.A, 3),
        ("tick", 20),
        ("screen",),
        ("button", Button.LEFT, 3),
        ("tick", 20),
        ("screen",),
        ("_set_timer_div", 200)
    ]
    assert overworld.progress.positions == {overworld.progress.position}
    assert overworld.recording == recording.model_copy(
        update = {"presses": bytes([1, 4])}
    )
    assert overworld.play(recording) == 0.125


def test_the_unwrapped_environment_passes_gymnasiums_checks(made: Callable[..., Env]):
    """
    Asserts that Gymnasium's `check_env` passes on the unwrapped
    environment with every warning it issues raised as an error under the
    `filterwarnings` that `[tool.pytest]` sets, covering its spaces, a
    seeded reset's determinism, a step's returns, the RGB render, and a
    second close.
    """
    check_env(made().unwrapped)
