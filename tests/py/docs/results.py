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
  of the random baseline, holding any evaluation without a step, or holding
  episodes at the most likely action that do not match its agent, which
  `Trained.read` refuses
- The goal each run ended its episodes at, and runs ending at more than one,
  which `Results.read` refuses
- The run `ReleaseSettings` recommends by default, one of the runs
  committed under `docs/runs/`
- The truncated episodes of a run's last evaluation grouped by the flag last
  set and the map and scene they ended in, those ending while the game ignored
  the joypad counted among them, and an outcome without an ending kept apart
- Each run's planned steps, the step of its last evaluation, whether it
  stopped short of the steps it planned, and the shortfall sentence naming
  each lane whose runs stopped short
- The README's sentence on the runs, each agent's share from each start
  with the agents sharing a phrase joined
"""

from collections.abc   import Callable, Iterable, Mapping
from common.evaluation import outcome
from datetime          import UTC, datetime
from pathlib           import Path
from pytest            import approx, mark, param, raises

from squirtl.agent.schemas       import AgentSettings, Algorithm
from squirtl.docs.results        import ReleaseSettings, Results, Stop, Trained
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
    settings : RunSettings     = RunSettings(),
    steps    : Iterable[int | None] | None = None
) -> Path:
    """
    Writes under `docs/runs/` a run started `second` seconds past midnight
    UTC on 4 October 2026 under the seed `seed`, or `second` where none is
    given, holding one evaluation per return in `rewards`, each a single
    episode reaching the run's goal where its return passes 0.5 at the step
    `steps` gives or counting from 1, beside a baseline of one episode per
    return in `baseline`, each reaching the goal where its return passes
    0.5, and for PPO the same episode again at its most likely action.
    """
    rewards = tuple(rewards)
    steps   = range(1, len(rewards) + 1) if steps is None else steps
    run     = Run(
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
                for step, reward in zip(steps, rewards, strict=True)
            ),
            f"{folder}/run.json"          : run.model_dump_json()
        }
    )

    return Path(folder)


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


@mark.parametrize(
    "steps",
    [
        param([None],    id="every-row"),
        param([1, None], id="one-row-beside-a-stepped-one")
    ]
)
def test_a_run_holding_an_evaluation_without_a_step_is_refused(
    checkout : Callable[[Mapping[str, str]], None],
    steps    : list[int | None]
):
    """
    Pins that a run holding any evaluation that records no step is refused,
    since each lane states the step of its runs' last evaluation.
    """
    folder = recorded(
        checkout = checkout,
        rewards  = [0.75] * len(steps),
        second   = 1,
        steps    = steps
    )

    with raises(ValueError, match="holds an evaluation without a step"):
        Trained.read(folder)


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


def test_each_run_carries_its_planned_steps_and_last_evaluation_step(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that each run records the steps its settings planned beside the
    step of its last evaluation, marking `short` only where that last
    evaluation falls short of the planned count.
    """
    short = Trained.read(
        recorded(
            checkout = checkout,
            rewards  = [0.25, 0.75],
            second   = 1,
            settings = RunSettings(steps=2_500_000),
            steps    = [250_000, 750_000]
        )
    )
    full = Trained.read(
        recorded(
            checkout = checkout,
            rewards  = [0.25, 0.75],
            second   = 2,
            settings = RunSettings(steps=2_500_000),
            steps    = [250_000, 2_502_656]
        )
    )

    assert short is not None
    assert full is not None
    assert (short.planned, short.step, short.short) == (2_500_000, 750_000, True)
    assert (full.planned, full.step, full.short) == (2_500_000, 2_502_656, False)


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


def test_the_shortfall_covers_partial_and_multiple_short_lanes(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the shortfall sentence counts partial short lanes, ranges
    differing planned counts, and joins two or three short lanes into two
    sentences with plural verdicts.
    """
    ppo = RunSettings(agent=AgentSettings(algorithm=Algorithm.PPO), steps=1_000_000)
    pqn = RunSettings(
        agent      = AgentSettings(algorithm=Algorithm.PQN),
        curriculum = CurriculumSettings(demonstration=Path("walk.json")),
        steps      = 2_000_000
    )

    recorded(
        checkout = checkout,
        rewards  = [0.25],
        second   = 1,
        settings = RunSettings(steps=2_500_000),
        steps    = [750_000]
    )
    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 2,
        settings = ppo,
        steps    = [500_000]
    )
    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 3,
        settings = ppo,
        steps    = [1_000_000]
    )

    assert Results.read().shortfall == (
        "The DQN lane from the bedroom last evaluates at 750,000 steps rather "
        "than the 2,500,000 planned and 1 of 2 runs in the PPO lane from the "
        "bedroom stop short, last evaluating at 500,000 steps rather than the "
        "1,000,000 planned. Their verdicts against random presses therefore "
        "do not compare with the other lanes' at an equal number of steps."
    )

    recorded(
        checkout = checkout,
        rewards  = [0.25],
        second   = 4,
        settings = pqn,
        steps    = [800_000]
    )
    recorded(
        checkout = checkout,
        rewards  = [0.25],
        second   = 5,
        settings = pqn.model_copy(update={"steps": 2_500_000}),
        steps    = [800_000]
    )

    assert Results.read().shortfall == (
        "The DQN lane from the bedroom last evaluates at 750,000 steps rather "
        "than the 2,500,000 planned, 1 of 2 runs in the PPO lane from the "
        "bedroom stop short, last evaluating at 500,000 steps rather than the "
        "1,000,000 planned, and the PQN lane along the curriculum last "
        "evaluates at 800,000 steps rather than the 2,000,000 to 2,500,000 "
        "planned. Their verdicts against random presses therefore do not "
        "compare with the other lanes' at an equal number of steps."
    )


def test_the_shortfall_names_a_single_lane_and_its_range_of_steps(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that a single lane whose runs stop short across a range of steps
    is named with its start, step range, and planned steps, stating that its
    verdict does not compare at an equal number of steps.
    """
    dqn = RunSettings(steps=2_500_000)
    ppo = RunSettings(agent=AgentSettings(algorithm=Algorithm.PPO), steps=2_500_000)

    recorded(
        checkout = checkout,
        rewards  = [0.25],
        second   = 1,
        settings = dqn,
        steps    = [752_566]
    )
    recorded(
        checkout = checkout,
        rewards  = [0.25],
        second   = 2,
        settings = dqn,
        steps    = [759_968]
    )
    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 3,
        settings = ppo,
        steps    = [2_506_752]
    )

    assert Results.read().shortfall == (
        "The DQN lane from the bedroom last evaluates between 752,566 and "
        "759,968 steps rather than the 2,500,000 planned, so its verdict "
        "against random presses does not compare with the other lanes' at "
        "an equal number of steps."
    )


def test_the_shortfall_states_when_no_run_or_every_lane_reaches_its_planned_steps(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Pins that the shortfall sentence reports no committed run when none
    is present and reports every lane reaching its planned steps once none
    falls short.
    """
    checkout({})

    assert Results.read().shortfall == "No training run is committed yet."

    recorded(
        checkout = checkout,
        rewards  = [0.75],
        second   = 1,
        settings = RunSettings(steps=1_000_000),
        steps    = [1_000_000]
    )

    assert Results.read().shortfall == (
        "Every lane's runs reached the steps they planned before their "
        "last evaluation."
    )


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
