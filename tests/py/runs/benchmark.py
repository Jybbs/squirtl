"""
Pins `Benchmark`, covering the evaluations it plays where its run lacks
them and reads where the run holds them, under the run's evaluation stream
and settings.
"""

from common.evaluation  import EvaluatorStandIn, played
from concurrent.futures import ThreadPoolExecutor
from datetime           import UTC, datetime
from hashlib            import sha256
from json               import dumps
from pathlib            import Path
from pytest             import MonkeyPatch, mark
from threading          import Barrier
from torch              import tensor

from squirtl.agent.checkpoint      import Weights
from squirtl.agent.schemas         import AgentSettings
from squirtl.docs.results          import Trained
from squirtl.emulator.schemas      import Cartridge, EmulatorSettings
from squirtl.environment.overworld import Overworld
from squirtl.environment.schemas   import EnvironmentSettings
from squirtl.evaluation.schemas    import Evaluation, EvaluationSettings
from squirtl.reward.schemas        import RewardSettings
from squirtl.runs.benchmark        import Benchmark
from squirtl.runs.schemas          import Run
from squirtl.runs.settings         import RunSettings, Stream


@mark.usefixtures("clone")
def test_a_benchmark_plays_the_evaluations_its_run_lacks_and_reads_those_it_holds(
    cartridge  : Cartridge,
    evaluators : list[EvaluatorStandIn]
):
    """
    Asserts that a run's first benchmark, at step 10, plays the agent and
    the baseline under the run's evaluation stream and settings and writes
    both into the run, that a second at step 10 reads both back without
    starting an evaluator, and that one at step 20 plays the agent alone,
    reading the baseline the run holds. The run's settings differ from each
    default, so the evaluator's arguments can only be the ones it recorded.
    """
    run = Run.start(
        "0",
        RunSettings(
            agent       = AgentSettings(device="meta"),
            emulator    = EmulatorSettings(cartridge=Path("rom.gb")),
            environment = EnvironmentSettings(max_episode_steps=6),
            evaluation  = EvaluationSettings(episodes=2),
            reward      = RewardSettings(goal=0.7, milestone=0.05),
            seed        = 7
        ),
        datetime(2026, 10, 4, tzinfo=UTC)
    )
    first, second, later = (
        Benchmark.from_run(cartridge, run, Weights(online={}, step=step))
        for step in (10, 10, 20)
    )

    assert [stand_in.asked for stand_in in evaluators] == [[10, None], [20]]
    assert evaluators[0].arguments == (
        run.settings.agent.algorithm, run.settings.agent.device,
        run.settings.seeds[Stream.EVALUATION],
        run.settings.evaluation,
        Overworld.specification(
            cartridge,
            run.settings.emulator,
            run.settings.environment,
            run.settings.reward
        )
    )
    assert (second, later.baseline) == (first, first.baseline)
    assert [evaluation.step for evaluation in run.evaluated] == [10, 20]


@mark.usefixtures("clone")
def test_a_first_tagged_evaluation_preserves_the_earlier_pair(
    cartridge  : Cartridge,
    evaluators : list[EvaluatorStandIn]
):
    """
    Asserts that an older result keeps its original baseline when the first
    result with a protocol lands beside it.
    """
    run = Run.start("0", RunSettings(), datetime(2026, 10, 4, tzinfo=UTC))
    run.save_baseline(played([0.25], None))
    run.append(run.evaluations, played([0.5], 50))
    original = run.baseline.read_bytes()
    result   = Benchmark.from_run(cartridge, run, Weights(online={}, step=100))

    assert run.baseline.read_bytes() == original
    assert run.baselines[None] == Evaluation.model_validate_json(original)
    assert run.baselined == result.baseline
    assert [score.step for score in Trained.read(run.directory).scores] == [50, 100]
    assert [stand_in.asked for stand_in in evaluators] == [[100, None]]


@mark.usefixtures("clone")
def test_a_run_holding_its_evaluation_but_no_baseline_plays_the_baseline_alone(
    cartridge  : Cartridge,
    evaluators : list[EvaluatorStandIn]
):
    """
    Asserts that a benchmark of a run holding the agent's evaluation at step
    10 but no baseline, as a resume from a run that wrote none leaves it,
    plays the baseline alone and writes it into the run.
    """
    run = Run.start("0", RunSettings(), datetime(2026, 10, 4, tzinfo=UTC))
    Benchmark.from_run(cartridge, run, Weights(online={}, step=10))
    run.baseline.unlink()
    evaluators.clear()
    Benchmark.from_run(cartridge, run, Weights(online={}, step=10))

    assert ([stand_in.asked for stand_in in evaluators], run.baseline.exists()) == (
        [[None]],
        True
    )


@mark.usefixtures("clone")
def test_overlapping_evaluations_publish_one_pair(
    cartridge   : Cartridge,
    evaluators  : list[EvaluatorStandIn],
    monkeypatch : MonkeyPatch
):
    """
    Asserts that two writers that both finish playing before either
    publishes return one pair, even where the wall times they measured
    differ.
    """
    run     = Run.start("0", RunSettings(), datetime(2026, 10, 4, tzinfo=UTC))
    barrier = Barrier(2, timeout=30)

    def together(evaluator: EvaluatorStandIn) -> Evaluation:
        """
        Plays the baseline once both writers have reached it, its return set
        by the order they arrived in.
        """
        evaluator.asked.append(None)
        return played([barrier.wait() / 2], None)

    monkeypatch.setattr(EvaluatorStandIn, "baseline", together)
    weights = Weights(online={"a": tensor([1.])}, step=100)
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(
            lambda _: Benchmark.from_run(cartridge, Run.read(run.directory), weights),
            range(2)
        )

    assert len(evaluators) == 2
    assert first == second
    assert list(run.evaluated) == [first.agent]
    assert run.baselined == first.baseline


@mark.usefixtures("clone")
def test_only_a_run_observing_the_party_takes_a_protocol_of_its_own():
    """
    Asserts that a default run's protocol digests its settings without
    `party`, so the evaluations and the baseline of a record naming none
    still match, whereas a run observing the party takes another digest.
    """
    run      = Run.start("0", RunSettings(), datetime(2026, 10, 4, tzinfo=UTC))
    settings = run.settings.model_dump(
        include = {
            "environment" : True,
            "evaluation"  : True,
            "reward"      : True,
            "agent"       : {"algorithm", "device"},
            "emulator"    : {"hold"}
        },
        mode = "json"
    )
    del settings["environment"]["party"]
    settings["seed"] = run.settings.seeds[Stream.EVALUATION]
    digest           = sha256(dumps(settings, sort_keys=True).encode()).hexdigest()
    observing        = run.model_copy(
        update = {
            "settings": run.settings.model_copy(
                update = {"environment": EnvironmentSettings(party=True)}
            )
        }
    )

    assert run.protocol.settings == digest
    assert observing.protocol.settings != digest


@mark.usefixtures("clone")
def test_model_console_and_protocol_each_identify_a_result(
    cartridge  : Cartridge,
    evaluators : list[EvaluatorStandIn]
):
    """
    Asserts that another model, console, seed, or evaluation setting each
    identifies a new result, and that only another model reads the baseline
    already held.
    """
    run     = Run.start("0", RunSettings(), datetime(2026, 10, 4, tzinfo=UTC))
    weights = Weights(online={"a": tensor([1.])}, step=100)
    first   = Benchmark.from_run(cartridge, run, weights)
    changed = Weights(online={"a": tensor([2.])}, step=100)
    second  = Benchmark.from_run(cartridge, run, changed)
    assert first.agent.model_digest != second.agent.model_digest
    assert first.baseline == second.baseline
    for fields in (
        {"digest": "1"},
        {"settings": RunSettings(seed=2)},
        {"settings": RunSettings(evaluation=EvaluationSettings(epsilon=0.1))}
    ):
        other  = run.model_copy(update=fields)
        result = Benchmark.from_run(cartridge, other, weights)
        assert result.agent.protocol == result.baseline.protocol == other.protocol
        assert result.baseline != first.baseline
        assert Benchmark.from_run(cartridge, other, weights) == result

    assert Benchmark.from_run(cartridge, run, weights) == first
    assert list(run.evaluated_by(100)) == [first.agent, second.agent]
    assert [e.asked for e in evaluators] == [[100, None], [100], *[[100, None]] * 3]
