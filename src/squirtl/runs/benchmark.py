"""
Defines `Benchmark`, the agent's evaluation at one step of a run beside the
random baseline's, which `Trainer` reads at each evaluation interval and
`squirtl evaluate` at each run's last checkpoint.
"""

from typing import Self

from squirtl.agent.checkpoint      import Weights
from squirtl.emulator.schemas      import Cartridge, Record
from squirtl.environment.overworld import Overworld
from squirtl.evaluation.evaluator  import Evaluator
from squirtl.evaluation.schemas    import Evaluation
from squirtl.runs.schemas          import Run
from squirtl.runs.settings         import Stream


class Benchmark(Record):
    """
    The agent's evaluation at one step of a run beside the random baseline's
    under the same seeds, each of which the run holds once it is played.
    """

    agent: Evaluation
    """
    The agent's evaluation, played from the network whose weights `from_run`
    takes.
    """

    baseline: Evaluation
    """
    The random baseline's evaluation, under the seeds the agent's evaluation
    starts from.
    """

    @classmethod
    def from_run(cls, cartridge: Cartridge, run: Run, weights: Weights) -> Self:
        """
        Reads the agent's evaluation at the step of `weights` and the random
        baseline's from `run`, playing whichever of the two it lacks on
        `cartridge` under the evaluation settings and the evaluation stream
        the run recorded and writing it there.

        Raises:
            ValueError: Where it plays either and the intro on `cartridge`
                        leaves the console in a state of another digest than
                        the one `run` recorded, before any episode.
        """
        protocol = run.protocol
        digest   = weights.digest
        key      = weights.step, digest, protocol

        def recorded() -> tuple[Evaluation | None, Evaluation | None]:
            """
            Looks up only results carrying the exact identities requested.
            """
            agent = next(
                (
                    row for row in run.evaluated
                    if (row.step, row.model_digest, row.protocol) == key
                ),
                None
            )
            baseline = run.baselined
            return agent, (
                baseline if baseline and baseline.protocol == protocol else None
            )

        with run.locked():
            agent, baseline = recorded()

        if agent is not None and baseline is not None:
            return cls(agent=agent, baseline=baseline)

        settings = run.settings
        with Evaluator(
            settings.agent.algorithm,
            settings.agent.device,
            settings.seeds[Stream.EVALUATION],
            settings.evaluation,
            Overworld.specification(
                cartridge,
                settings.emulator,
                settings.environment,
                settings.reward
            )
        ) as evaluator:
            run.check(evaluator.digest)

            if agent is None:
                agent = evaluator.evaluate(weights).model_copy(
                    update = {"model_digest": digest, "protocol": protocol}
                )

            if baseline is None:
                baseline = evaluator.baseline().model_copy(
                    update = {"protocol": protocol}
                )

        # Run episodes outside the lock. A faster writer may have published
        # the same result or baseline while this evaluator played.
        with run.locked():
            published, paired = recorded()
            if paired is None:
                run.save_baseline(baseline)

            if published is None:
                run.append(run.evaluations, agent)
                run.sync(run.evaluations)

            return cls(agent=published or agent, baseline=paired or baseline)
