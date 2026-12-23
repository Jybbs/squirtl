"""
Pins what `Results` reads from the run directories under
`docs/runs/`, covering:

- Each run's scores beside its baseline's, PPO's share at its most likely
  action beside the sampled one, the comparison of each agent and
  curriculum across its runs, and random presses' share across every seed
- The curriculum's runs set against the same agent's runs from the bedroom
- A missing folder, which holds no run, and a search, which no lane holds
- A step recorded both before and under a protocol scored once
- Every estimate holding whatever order the runs' names list in
- A run reading another cartridge than the default path, following a
  demonstration at an absolute path, holding no evaluation of the agent or
  of the random baseline, or holding episodes at the most likely action
  that do not match its agent, which `Trained.read` refuses
- The goal each run ended its episodes at, and runs ending at more than one,
  which `Results.read` refuses
- The run `ReleaseSettings` recommends by default, one of the runs
  committed under `docs/runs/`
- The truncated episodes of a run's last evaluation grouped by the flag last
  set and the map and scene they ended in, those ending while the game ignored
  the joypad counted among them, and an outcome without an ending kept apart
- Non-default curriculum runs, such as held-window runs, kept out of `Results`
  while still validated, and `WindowComparison` scoring each PPO run by its
  first evaluation reaching at least 29 of 30 sampled episodes across bedroom,
  moving-window, and held-window starts
- The README's sentence on the runs, each agent's share from each start
  with the agents sharing a phrase joined
"""

from collections.abc   import Callable, Iterable, Mapping
from common.evaluation import outcome
from datetime          import UTC, datetime
from pathlib           import Path
from pytest            import approx, mark, param, raises

from squirtl.agent.schemas       import AgentSettings, Algorithm
from squirtl.docs.results        import (
    ReleaseSettings, Results, Stop, Trained, WindowComparison, WindowRun,
    default_curriculum, holds_windows
)
from squirtl.emulator.schemas    import EmulatorSettings
from squirtl.environment.schemas import EnvironmentSettings, Finale, Outcome
from squirtl.evaluation.schemas  import Evaluation
from squirtl.reward.schemas      import Event, Position
from squirtl.runs.schemas        import Revision, Run
from squirtl.runs.settings       import CurriculumSettings, RunSettings


def recorded(
    checkout : Callable[[Mapping[str, str]], None],
    rewards  : Iterable[float],
    second   : int,
    baseline : Iterable[float] = (0.125,),
    seed     : int | None      = None,
    settings : RunSettings     = RunSettings()
) -> Path:
    """
    Writes under `docs/runs/` a run started `second` seconds past midnight
    UTC on 4 October 2026 under the seed `seed`, or `second` where none is
    given, holding one evaluation per return in `rewards`, each a single
    episode reaching the run's goal where its return passes 0.5, beside a
    baseline of one episode per return in `baseline`, each reaching the goal
    where its return passes 0.5, and for PPO the same episode again at its
    most likely action.
    """
    run = Run(
        digest   = "0",
        revision = Revision(commit="0", dirty=False, lockfile="0"),
        settings = settings.model_copy(
            update = {"seed": second if seed is None else seed}
        ),
        started = datetime(2026, 10, 4, 0, 0, second, tzinfo=UTC)
    )
    folder = f"docs/runs/{run.name}"
    checkout(
        {
            f"{folder}/baseline.json"     : Evaluation(
                argmax   = None,
                goal     = settings.environment.goal,
                outcomes = [
                    outcome(reward, terminated=reward > 0.5) for reward in baseline
                ],
                step = None
            ).model_dump_json(),
            f"{folder}/evaluations.jsonl" : "".join(
                Evaluation(
                    argmax = [outcome(reward, terminated=reward > 0.5)]
                    if settings.agent.algorithm.sampled
                    else None,
                    goal     = settings.environment.goal,
                    outcomes = [outcome(reward, terminated=reward > 0.5)],
                    step     = step
                ).model_dump_json() + "\n"
                for step, reward in enumerate(rewards, start=1)
            ),
            f"{folder}/run.json"          : run.model_dump_json()
        }
    )

    return Path(folder)


@mark.parametrize(
    "curriculum",
    [
        param(
            CurriculumSettings(forward=(0.01, 0.01)),
            id = "following-no-demonstration"
        ),
        param(
            CurriculumSettings(
                demonstration = Path("data/runs/demo"),
                forward       = (0.01, 0.03)
            ),
            id = "its-largest-draw-moving-a-step"
        ),
        param(
            CurriculumSettings(
                demonstration = Path("data/runs/demo"),
                forward       = (0.04, 0.04)
            ),
            id = "moving-one-step"
        )
    ]
)
def test_a_curriculum_outside_the_held_window_rule_holds_no_windows(
    curriculum: CurriculumSettings
):
    """
    Asserts that `holds_windows` refuses a curriculum following no
    demonstration or one whose `forward` range can move a window forward.
    """
    assert not holds_windows(curriculum)


def test_a_held_window_run_stays_out_of_results_and_still_validates(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that a PPO run trained with held curriculum windows stays
    out of `Results.read()` so it changes no published comparison,
    while `Trained.read` still refuses a held run carrying an absolute
    demonstration path.
    """
    ppo  = AgentSettings(algorithm=Algorithm.PPO)
    held = CurriculumSettings(
        demonstration = Path("data/runs/demo"),
        forward       = (0.01, 0.01)
    )

    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 1,
        seed     = 1,
        settings = RunSettings(agent=ppo)
    )
    default = recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 2,
        seed     = 1,
        settings = RunSettings(
            agent      = ppo,
            curriculum = CurriculumSettings(demonstration=Path("data/runs/demo"))
        )
    )
    kept = recorded(
        checkout = checkout,
        rewards  = [0.25],
        second   = 3,
        seed     = 1,
        settings = RunSettings(agent=ppo, curriculum=held)
    )

    assert Trained.read(kept) is None
    assert [run.name for run in Results.read().runs] == [
        "20261004T000001.000000Z", default.name
    ]

    bad = recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 4,
        seed     = 2,
        settings = RunSettings(
            agent      = ppo,
            curriculum = CurriculumSettings(
                demonstration = Path("/home/demo"),
                forward       = (0.01, 0.01)
            )
        )
    )

    with raises(ValueError, match="/home/demo"):
        Trained.read(bad)


def test_a_missing_folder_holds_no_run(checkout: Callable[[Mapping[str, str]], None]):
    """
    Asserts that results read from a checkout holding no `docs/runs/` hold
    no run, no comparison, and no share for random presses.
    """
    checkout({})

    assert Results.read() == Results(comparisons=(), random=None, runs=())


def test_a_run_following_a_demonstration_at_an_absolute_path_is_refused(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that a run whose curriculum followed a demonstration at an absolute
    path is refused, naming the path, so no local path reaches the site.
    """
    folder = recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 1,
        settings = RunSettings(
            agent      = AgentSettings(algorithm=Algorithm.PPO),
            curriculum = CurriculumSettings(demonstration=Path("/home/demo"))
        )
    )

    with raises(ValueError, match="/home/demo"):
        Trained.read(folder)


def test_a_run_groups_scores_by_protocol_and_orders_them_by_step(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Asserts that scores follow step order and exclude both a duplicate and
    an evaluation from a different console.
    """
    folder = recorded(checkout, [0.75], 1)
    run    = Run.read(folder)
    other  = run.model_copy(update={"digest": "1"})
    first = next(run.evaluated).model_copy(update={"protocol": run.protocol, "step": 2})
    later = first.model_copy(update={"step": 3})
    stray = first.model_copy(update={"protocol": other.protocol, "step": 4})
    run.save_baseline(run.baselined.model_copy(update={"protocol": run.protocol}))
    run.append(run.evaluations, later, first, first, stray)

    trained = Trained.read(folder)
    assert [score.step for score in trained.scores] == [1, 2, 3]
    assert trained.last.step == 3


def test_a_run_groups_the_truncated_episodes_of_its_last_evaluation_alone(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that a run's stops come from its last evaluation, holding one for a
    last evaluation of truncated episodes and none where its last evaluation
    reaches the goal, whatever the evaluations before it held.
    """
    truncated = Trained.read(recorded(checkout, [0.75, 0.25], 1))
    reached   = Trained.read(recorded(checkout, [0.25, 0.75], 2))

    assert truncated is not None
    assert reached is not None
    assert (
        [(stop.count, stop.map) for stop in truncated.stops],
        reached.stops
    ) == ([(1, None)], ())


def test_a_run_holding_no_baseline_is_refused(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that a run whose directory holds no baseline is refused, since each
    run is drawn beside its baseline.
    """
    folder = recorded(checkout, [0.75], 1)
    (folder / "baseline.json").rename(folder / "moved.json")

    with raises(ValueError, match="holds no baseline"):
        Trained.read(folder)


def test_a_run_holding_no_evaluation_is_refused(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that a run whose evaluations hold no line is refused, since the
    results draw each run from its evaluations.
    """
    folder = recorded(checkout, [], 1)

    with raises(ValueError, match="holds no evaluation"):
        Trained.read(folder)


def test_a_run_reading_another_cartridge_is_refused(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that a run trained against a cartridge other than the default path
    is refused, naming the path, so no local path reaches the site.
    """
    folder = recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 1,
        settings = RunSettings(
            emulator = EmulatorSettings(cartridge=Path("/home/rom.gb"))
        )
    )

    with raises(ValueError, match="/home/rom.gb"):
        Trained.read(folder)


def test_a_search_is_left_out_of_the_results(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Asserts that a search committed beside a training run, holding no
    evaluation and ending at another goal, is left out of every lane, so the
    results hold the training run alone.
    """
    recorded(checkout, [0.75], 1)
    search = Run(
        digest   = "0",
        revision = Revision(commit="0", dirty=False, lockfile="0"),
        searches = True,
        settings = RunSettings(
            environment = EnvironmentSettings(goal=Event.EVENT_GOT_POKEDEX)
        ),
        started = datetime(2026, 10, 4, 0, 0, 2, tzinfo=UTC)
    )
    checkout({f"docs/runs/{search.name}/run.json": search.model_dump_json()})

    assert [run.seed for run in Results.read().runs] == [1]


def test_a_step_recorded_before_and_under_a_protocol_is_scored_once(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Asserts that a step a run recorded before protocols and again under its
    own protocol is scored once, from the row naming the protocol, while a
    step only the older rows hold keeps its score.
    """
    folder = recorded(checkout, [0.75, 0.75], 1)
    run    = Run.read(folder)
    tagged = next(run.evaluated).model_copy(
        update = {
            "model_digest" : "1",
            "outcomes"     : [outcome(0.25, terminated=False)],
            "protocol"     : run.protocol
        }
    )
    run.save_baseline(run.baselined.model_copy(update={"protocol": run.protocol}))
    run.append(run.evaluations, tagged)

    assert [
        (score.step, score.reward) for score in Trained.read(folder).scores
    ] == [(1, 0.25), (2, 0.75)]


@mark.parametrize(
    ("algorithm", "argmax"),
    [
        param(Algorithm.DQN, [outcome()], id="the-deep-q-network-with-argmax-episodes"),
        param(Algorithm.PPO, None,        id="ppo-without-them")
    ]
)
def test_an_evaluation_whose_argmax_episodes_do_not_match_its_agent_is_refused(
    checkout  : Callable[[Mapping[str, str]], None],
    algorithm : Algorithm,
    argmax    : list[Outcome] | None
):
    """
    Pins that a run is refused, naming its agent, where an evaluation holds
    episodes at the most likely action of an agent choosing epsilon-greedily
    or holds none for PPO, so no sampled share reaches the site read as the
    most likely action's or the other way around.
    """
    folder = recorded(
        checkout = checkout,
        rewards  = [0.25],
        second   = 1,
        settings = RunSettings(agent=AgentSettings(algorithm=algorithm))
    )
    evaluation = Evaluation.model_validate_json(
        (folder / "evaluations.jsonl").read_text()
    ).model_copy(update={"argmax": argmax})
    (folder / "evaluations.jsonl").write_text(evaluation.model_dump_json() + "\n")

    with raises(ValueError, match=rf"of {algorithm.name} whose episodes"):
        Trained.read(folder)


def test_comparisons_follow_the_agents_name_and_then_the_curriculum(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the runs compare in one group for each agent and curriculum,
    in the order of the agent's name and then without the curriculum before
    with it, whatever order the runs' names take.
    """
    pqn = AgentSettings(algorithm=Algorithm.PQN)

    for second, settings in enumerate(
        (
            RunSettings(
                agent      = pqn,
                curriculum = CurriculumSettings(demonstration=Path("walk.json"))
            ),
            RunSettings(agent=AgentSettings(algorithm=Algorithm.PPO)),
            RunSettings(agent=pqn)
        ),
        start = 1
    ):
        recorded(
            checkout = checkout,
            rewards  = [0.75],
            second   = second,
            settings = settings
        )

    assert [
        (comparison.agent, comparison.curriculum)
        for comparison in Results.read().comparisons
    ] == [(Algorithm.PPO, False), (Algorithm.PQN, False), (Algorithm.PQN, True)]


def test_default_curriculum_and_holds_windows_classify_curriculum_settings():
    """
    Pins that `default_curriculum` accepts default settings with or without
    a demonstration and rejects any changed curriculum parameter, while
    `holds_windows` accepts only a demonstration whose `forward` draw rounds
    to no step with every other curriculum setting at its default.
    """
    bedroom = CurriculumSettings()
    moving  = CurriculumSettings(demonstration=Path("data/runs/demo"))
    held    = CurriculumSettings(
        demonstration = Path("data/runs/demo"),
        forward       = (0.01, 0.01)
    )
    shifted = CurriculumSettings(
        back          = (0.1, 0.5),
        demonstration = Path("data/runs/demo"),
        forward       = (0.01, 0.01)
    )

    assert (
        default_curriculum(bedroom),
        default_curriculum(moving),
        default_curriculum(held),
        default_curriculum(shifted)
    ) == (True, True, False, False)
    assert (
        holds_windows(bedroom),
        holds_windows(moving),
        holds_windows(held),
        holds_windows(shifted)
    ) == (False, False, True, False)


def test_each_score_carries_ppos_share_at_its_most_likely_action(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that a score reads the share of PPO's episodes at its most likely
    action reaching the goal beside the sampled share each comparison reads,
    and `None` for an evaluation holding no such episodes, the baseline's
    among them.
    """
    folder = recorded(
        checkout = checkout,
        rewards  = [0.25],
        second   = 1,
        settings = RunSettings(agent=AgentSettings(algorithm=Algorithm.PPO))
    )
    evaluation = Evaluation.model_validate_json(
        (folder / "evaluations.jsonl").read_text()
    ).model_copy(update={"argmax": [outcome(0.75, terminated=True)]})
    (folder / "evaluations.jsonl").write_text(evaluation.model_dump_json() + "\n")

    run = Trained.read(folder)

    assert run is not None
    assert [(score.argmax, score.reached) for score in (*run.scores, run.baseline)] == [
        (1.0, 0.0),
        (None, 0.0)
    ]


def test_estimates_hold_whatever_order_the_runs_names_list_in(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the same runs, written once under names listing in the order
    of their seeds and once in the reverse, read to the same comparisons and
    the same share for random presses, since each estimate orders its sample
    by seed before resampling it.
    """
    read = []

    for layout, order in (("first", 1), ("second", -1)):
        for seed in range(1, 7):
            recorded(
                baseline = [0.75] * seed + [0.25] * seed ** 2,
                checkout = checkout,
                rewards  = [seed / 7],
                second   = 30 + order * seed,
                seed     = seed
            )

        read.append(Results.read())
        Path("docs/runs").rename(f"docs/{layout}")

    first, second = read

    assert [run.seed for run in first.runs] == [1, 2, 3, 4, 5, 6]
    assert [run.seed for run in second.runs] == [6, 5, 4, 3, 2, 1]
    assert (first.comparisons, first.random) == (second.comparisons, second.random)


def test_random_presses_count_each_seed_once(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that random presses' share across the runs counts each seed's
    baseline once, however many agents trained under that seed.
    """
    ppo = RunSettings(agent=AgentSettings(algorithm=Algorithm.PPO))

    for seed in (1, 2, 3):
        recorded(checkout, [0.75], seed)
        recorded(
            checkout = checkout,
            rewards  = [0.75],
            second   = seed + 10,
            seed     = seed,
            settings = ppo
        )

    assert Results.read().random.runs == (3,)


def test_results_compare_each_agent_and_curriculum_across_its_runs(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that each run reaches the results as its scores beside its
    baseline's, in the order of its name, and that the runs of one agent
    compare against their baselines at each run's last evaluation, the
    agent's runs here reaching their goal every time and beating every
    baseline run.
    """
    for second in (1, 2, 3):
        recorded(checkout, [0.25, 0.75], second)

    results = Results.read()

    assert [
        (
            run.agent, run.curriculum, run.goal, run.seed,
            [score.step for score in run.scores]
        )
        for run in results.runs
    ] == [
        (Algorithm.DQN, False, Event.EVENT_GOT_STARTER, second, [1, 2])
        for second in (1, 2, 3)
    ]
    assert [
        (
            comparison.agent, comparison.beats.value, comparison.baseline.value,
            comparison.reached.value, comparison.reached.runs
        )
        for comparison in results.comparisons
    ] == [(Algorithm.DQN, approx(1.0), approx(0.0), approx(1.0), (3,))]
    assert (results.random.value, results.random.runs) == (approx(0.0), (3,))


def test_runs_ending_at_more_than_one_goal_are_refused(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that runs ending their episodes at more than one goal are refused,
    naming each goal, since no comparison sets their shares side by side.
    """
    recorded(checkout, [0.75], 1)
    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 2,
        settings = RunSettings(
            environment = EnvironmentSettings(goal=Event.EVENT_GOT_POKEDEX)
        )
    )

    with raises(ValueError, match="end at EVENT_GOT_POKEDEX, EVENT_GOT_STARTER"):
        Results.read()


def test_the_curriculum_compares_against_the_same_agents_runs_from_the_bedroom(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that runs trained along the curriculum carry the probability that
    one beats a run of the same agent from the bedroom on mean return, here
    every curriculum run returning more, while runs from the bedroom and an
    agent trained along the curriculum alone carry none.
    """
    along = CurriculumSettings(demonstration=Path("walk.json"))
    pqn   = AgentSettings(algorithm=Algorithm.PQN)

    for second, reward, settings in (
        (1, 0.75, RunSettings(agent=pqn, curriculum=along)),
        (2, 0.75, RunSettings(agent=pqn, curriculum=along)),
        (3, 0.25, RunSettings(agent=pqn)),
        (4, 0.25, RunSettings(agent=pqn)),
        (
            5, 0.75,
            RunSettings(agent=AgentSettings(algorithm=Algorithm.PPO), curriculum=along)
        )
    ):
        recorded(
            checkout = checkout,
            rewards  = [reward],
            second   = second,
            settings = settings
        )

    assert [
        (
            comparison.agent, comparison.curriculum,
            None if comparison.bedroom is None else comparison.bedroom.value
        )
        for comparison in Results.read().comparisons
    ] == [
        (Algorithm.PPO, True, None),
        (Algorithm.PQN, False, None),
        (Algorithm.PQN, True, approx(1.0))
    ]


def test_the_recommended_run_is_one_of_the_committed_runs():
    """
    Asserts that the run `ReleaseSettings` recommends by default is one of
    the trained runs committed under `docs/runs/`, its record on disk there,
    so a release packs it rather than `squirtl pack` refusing a stale name.
    """
    settings = ReleaseSettings()

    settings.check_recommends({run.name for run in Results.read().runs})

    assert (Results.folder / settings.recommended_run / "run.json").is_file()


def test_the_summary_joins_the_agents_sharing_a_phrase(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that agents whose runs reach the goal alike from the same starts
    share one clause, the verb agreeing with them.
    """
    for second, algorithm in enumerate((Algorithm.DQN, Algorithm.PPO), start=1):
        recorded(
            checkout = checkout,
            rewards  = [0.75],
            second   = second,
            seed     = 1,
            settings = RunSettings(agent=AgentSettings(algorithm=algorithm))
        )

    assert Results.read().summary == (
        "measures each agent under the same 1 seed, "
        "where DQN and PPO reach `EVENT_GOT_STARTER` in every evaluation episode "
        "from the bedroom, and random presses in no evaluation episode."
    )


def test_the_summary_of_no_run_names_no_share(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that results holding no run spell a sentence naming no share.
    """
    checkout({})

    assert Results.read().summary == "measures each agent under the same seeds."


def test_the_summary_spells_each_agents_share_from_each_start(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the sentence names the seeds and the goal, then each agent's
    share from the bedroom before along the curriculum, the agents reaching
    more first, and random presses' share last.
    """
    for second, (algorithm, curriculum, reward) in enumerate(
        (
            (Algorithm.DQN, CurriculumSettings(), 0.25),
            (Algorithm.PPO, CurriculumSettings(), 0.75),
            (Algorithm.PQN, CurriculumSettings(), 0.25),
            (Algorithm.PQN, CurriculumSettings(demonstration=Path("walk.json")), 0.75)
        )
    ):
        for seed in (1, 2):
            recorded(
                baseline = (0.75, 0.25),
                checkout = checkout,
                rewards  = [reward],
                second   = 2 * second + seed,
                seed     = seed,
                settings = RunSettings(
                    agent      = AgentSettings(algorithm=algorithm),
                    curriculum = curriculum
                )
            )

    assert Results.read().summary == (
        "measures each agent under the same 2 seeds, "
        "where PPO reaches `EVENT_GOT_STARTER` in every evaluation episode from "
        "the bedroom, PQN in no evaluation episode from the bedroom and in every "
        "evaluation episode along the curriculum, DQN in no evaluation episode "
        "from the bedroom, and random presses in 50% [50, 50]."
    )


def test_truncated_episodes_group_by_their_last_flag_map_and_scene():
    """
    Asserts that the truncated episodes among those given group by the
    flag set last, the map, and the scene, the largest group first with the
    episodes ending while the game ignored the joypad counted in it, that an
    outcome without an ending groups apart with no map or scene, and that an
    episode reaching the goal counts in none.
    """
    def ended(joy_ignore: int, map: int) -> Finale:
        """
        Builds the ending of an episode standing on `map`, its Pallet Town
        script 5 and its lab's 3.
        """
        return Finale(
            battle        = 0,
            joy_ignore    = joy_ignore,
            lab_script    = 3,
            pallet_script = 5,
            party         = 0,
            position      = Position(map=map, x=1, y=1)
        )

    starter = {Event.EVENT_GOT_STARTER: 9, Event.EVENT_OAK_ASKED_TO_CHOOSE_MON: 4}
    chosen  = {Event.EVENT_OAK_ASKED_TO_CHOOSE_MON: 4}

    assert Stop.of(
        [
            outcome(ending=ended(0xFC, 0x00), flags=chosen),
            outcome(ending=ended(0, 0x00), flags=chosen),
            outcome(ending=ended(0, 0x28), flags=chosen),
            outcome(flags=chosen),
            outcome(),
            outcome(ending=ended(0xFF, 0x28), flags=starter, terminated=True)
        ]
    ) == (
        Stop(
            count    = 2,
            flag     = Event.EVENT_OAK_ASKED_TO_CHOOSE_MON,
            ignoring = 1,
            map      = 0x00,
            scene    = 5
        ),
        Stop(
            count    = 1,
            flag     = None,
            ignoring = 0,
            map      = None,
            scene    = None
        ),
        Stop(
            count    = 1,
            flag     = Event.EVENT_OAK_ASKED_TO_CHOOSE_MON,
            ignoring = 0,
            map      = None,
            scene    = None
        ),
        Stop(
            count    = 1,
            flag     = Event.EVENT_OAK_ASKED_TO_CHOOSE_MON,
            ignoring = 0,
            map      = 0x28,
            scene    = 3
        )
    )


def test_window_comparison_refuses_ppo_runs_ending_at_more_than_one_goal(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that `WindowComparison.read` refuses PPO runs ending at more than
    one goal, including a held-window run targeting another goal.
    """
    ppo = AgentSettings(algorithm=Algorithm.PPO)
    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 1,
        seed     = 1,
        settings = RunSettings(agent=ppo)
    )
    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 2,
        seed     = 1,
        settings = RunSettings(
            agent      = ppo,
            curriculum = CurriculumSettings(
                demonstration = Path("data/runs/demo"),
                forward       = (0.01, 0.01)
            ),
            environment = EnvironmentSettings(goal=Event.EVENT_GOT_POKEDEX)
        )
    )

    with raises(ValueError, match="end at EVENT_GOT_POKEDEX, EVENT_GOT_STARTER"):
        WindowComparison.read()


@mark.parametrize(
    "curriculum",
    [
        param(CurriculumSettings(), id="from-the-bedroom"),
        param(
            CurriculumSettings(demonstration=Path("data/runs/demo")),
            id = "moving-windows"
        ),
        param(
            CurriculumSettings(
                demonstration = Path("data/runs/demo"),
                forward       = (0.01, 0.01)
            ),
            id = "held-windows"
        )
    ]
)
def test_window_comparison_refuses_two_ppo_runs_of_one_seed_and_window_rule(
    checkout   : Callable[[Mapping[str, str]], None],
    curriculum : CurriculumSettings
):
    """
    Asserts that `WindowComparison.read` refuses two PPO runs sharing a seed
    and a window rule, naming the folder holding them.
    """
    settings = RunSettings(
        agent      = AgentSettings(algorithm=Algorithm.PPO),
        curriculum = curriculum
    )
    for second in (1, 2):
        recorded(
            checkout = checkout,
            rewards  = [0.75],
            second   = second,
            seed     = 1,
            settings = settings
        )

    with raises(ValueError, match="under docs/runs share a seed and a window rule"):
        WindowComparison.read()


def test_window_comparison_scores_first_evaluation_reaching_29_of_30_across_groups(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that `WindowComparison.read` scores each PPO run by the step of the
    first evaluation in which at least 29 of 30 sampled episodes reach the
    goal (treating 28 of 30 as short and a run never reaching 29 as `None`),
    orders each group by seed, and leaves out other agents, searches, and
    other curriculum changes.
    """
    ppo  = AgentSettings(algorithm=Algorithm.PPO)
    held = CurriculumSettings(
        demonstration = Path("data/runs/demo"),
        forward       = (0.01, 0.01)
    )

    def write_ppo(
        counts     : Iterable[tuple[int, int]],
        second     : int,
        seed       : int,
        curriculum : CurriculumSettings = CurriculumSettings()
    ) -> str:
        """
        Writes a PPO run under `docs/runs/` whose evaluations at `(step,
        reached)` each hold 30 sampled episodes with `reached` reaching
        the goal.
        """
        settings = RunSettings(agent=ppo, curriculum=curriculum, seed=seed)
        run      = Run(
            digest   = "0",
            revision = Revision(commit="0", dirty=False, lockfile="0"),
            settings = settings,
            started  = datetime(2026, 10, 4, 0, 0, second, tzinfo=UTC)
        )
        folder = f"docs/runs/{run.name}"
        checkout(
            {
                f"{folder}/baseline.json"     : Evaluation(
                    argmax   = None,
                    goal     = settings.environment.goal,
                    outcomes = [outcome(0.125, terminated=False)],
                    step     = None
                ).model_dump_json(),
                f"{folder}/evaluations.jsonl" : "".join(
                    Evaluation(
                        argmax   = [outcome(0.125, terminated=False)] * 30,
                        goal     = settings.environment.goal,
                        outcomes = [
                            outcome(0.75, terminated=index < reached)
                            for index in range(30)
                        ],
                        step = step
                    ).model_dump_json() + "\n"
                    for step, reached in counts
                ),
                f"{folder}/run.json"          : run.model_dump_json()
            }
        )

        return run.name

    bedroom_two = write_ppo([(262_144, 30)], 1, 2)
    bedroom_one = write_ppo([(262_144, 28), (507_904, 29)], 2, 1)
    moving_one  = write_ppo(
        [(262_144, 0), (753_664, 29), (1_015_808, 30)],
        3,
        1,
        CurriculumSettings(demonstration=Path("data/runs/demo"))
    )
    held_two = write_ppo([(262_144, 28), (507_904, 28)], 4, 2, held)
    held_one = write_ppo([(262_144, 28), (507_904, 30)], 5, 1, held)

    write_ppo(
        [(262_144, 30)],
        6,
        1,
        CurriculumSettings(back=(0.1, 0.5), demonstration=Path("data/runs/demo"))
    )
    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 7,
        seed     = 1
    )

    assert WindowComparison.read() == WindowComparison(
        bedroom = (
            WindowRun(first_reached=507_904, name=bedroom_one, seed=1),
            WindowRun(first_reached=262_144, name=bedroom_two, seed=2)
        ),
        held = (
            WindowRun(first_reached=507_904, name=held_one, seed=1),
            WindowRun(first_reached=None, name=held_two, seed=2)
        ),
        moving = (WindowRun(first_reached=753_664, name=moving_one, seed=1),)
    )
