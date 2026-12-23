"""
Pins the records an evaluation reads and writes, covering:

- The measures an evaluation derives from its episodes, the steps to the
  goal among them, which no episode reaching it leaves out
- The environments an evaluation runs by default, and an evaluation holding
  no episode, which is refused
- The episodes PPO played at its most likely action, which a line must
  name, which pair one with each sampled episode, and which read as an
  evaluation of their own
"""

from common.evaluation import outcome, played
from pydantic          import ValidationError
from pytest            import MonkeyPatch, approx, raises

from squirtl.evaluation.schemas import Evaluation, EvaluationProtocol, EvaluationSettings
from squirtl.reward.schemas     import Event, Term


def test_an_evaluation_averages_each_measure_over_its_episodes():
    """
    Asserts that two episodes, one reaching the goal in 40 steps and one
    truncated after 100, average to half reaching it, 40 steps to it, the
    mean of their positions and returns, and each term's mean pay.
    """
    evaluation = Evaluation(
        argmax   = None,
        goal     = Event.EVENT_GOT_STARTER,
        outcomes = [
            outcome(
                length     = 40,
                positions  = 30,
                reward     = 0.905,
                shares     = {Term.GOAL: 0.6, Term.MILESTONE: 0.3, Term.NOVELTY: 0.005},
                terminated = True
            ),
            outcome()
        ],
        step = 7
    )

    assert evaluation.measures == {
        "Goal pay"          : 0.3,
        "Milestone pay"     : 0.15,
        "Novelty pay"       : approx(0.00375),
        "Positions"         : 20.0,
        "Reached the goal"  : 0.5,
        "Return"            : approx(0.45375),
        "Steps to the goal" : 40.0
    }


def test_an_evaluation_line_written_without_sticky_reads_as_none():
    """
    Asserts that a line written before `sticky` existed loads cleanly with
    `sticky` as `None`, so runs recorded before the change stay readable.
    """
    line = played([0.5], 100).model_dump_json(exclude={"sticky"})
    read = Evaluation.model_validate_json(line)

    assert (read.sticky, read.sticky_play) == (None, None)


def test_an_evaluation_line_written_without_the_argmax_episodes_is_refused():
    """
    Asserts that a line holding no `argmax` field, as a line written before
    the field holds, is refused naming it rather than read as a sampled
    result.
    """
    line = played([0.5], 100).model_dump_json(exclude={"argmax"})

    with raises(ValidationError, match=r"argmax\n  Field required"):
        Evaluation.model_validate_json(line)


def test_an_evaluation_no_episode_of_which_reaches_the_goal_takes_no_steps_to_it():
    """
    Asserts that an evaluation none of whose episodes reaches the goal
    reports none reaching it and no steps to it, rather than a mean over
    no episodes.
    """
    measures = played([0.0, 0.0], 100).measures

    assert (measures["Reached the goal"], measures["Steps to the goal"]) == (0.0, None)


def test_an_evaluation_refuses_an_empty_list_of_episodes():
    """
    Asserts that an evaluation holding no episode is refused, since each of
    its measures averages over its episodes.
    """
    with raises(ValidationError, match="at least 1 item"):
        Evaluation(
            argmax   = None,
            goal     = Event.EVENT_GOT_STARTER,
            outcomes = [],
            step     = None
        )


def test_an_evaluation_refuses_argmax_episodes_other_than_its_own():
    """
    Asserts that an evaluation whose `argmax` holds another count of
    episodes than `outcomes` is refused, since it plays the same episodes
    again, an empty one among them.
    """
    for argmax in ([outcome()], []):
        with raises(ValidationError, match=r"number \d and 2"):
            Evaluation(
                argmax   = argmax,
                goal     = Event.EVENT_GOT_STARTER,
                outcomes = [outcome(), outcome()],
                step     = 100
            )


def test_an_evaluation_refuses_sticky_episodes_other_than_its_own():
    """
    Asserts that an evaluation whose `sticky` holds another count of
    episodes than `outcomes` is refused, since it plays the same episodes
    again, an empty one among them.
    """
    for sticky in ([outcome()], []):
        with raises(ValidationError, match=r"number \d and 2"):
            Evaluation(
                argmax   = None,
                goal     = Event.EVENT_GOT_STARTER,
                outcomes = [outcome(), outcome()],
                step     = 100,
                sticky   = sticky
            )


def test_an_evaluation_runs_one_environment_where_the_cpus_are_unknown(
    monkeypatch: MonkeyPatch
):
    """
    Asserts that an evaluation runs one environment by default where
    `process_cpu_count` cannot tell how many CPUs the process may use.
    """
    monkeypatch.setattr("squirtl.emulator.schemas.process_cpu_count", lambda: None)

    assert EvaluationSettings().environments == 1


def test_the_argmax_episodes_read_as_an_evaluation_of_their_own():
    """
    Asserts that `greedy` reads the episodes `argmax` holds at the same step
    and goal, measured apart from the sampled episodes, and reads `None`
    where the evaluation holds none.
    """
    sampled = played([0.0, 0.0], 100, goal=Event.EVENT_GOT_POKEDEX)
    argmax  = played([0.5, 0.5], 100, terminated=True).outcomes

    greedy = sampled.model_copy(update={"argmax": argmax}).greedy

    assert (greedy.goal, greedy.outcomes, greedy.step, greedy.argmax) == (
        Event.EVENT_GOT_POKEDEX, argmax, 100, None
    )
    assert (greedy.reached, sampled.reached, sampled.greedy) == (1.0, 0.0, None)


def test_the_sticky_episodes_read_as_an_evaluation_of_their_own():
    """
    Asserts that `sticky_play` reads the episodes `sticky` holds at the same
    step and goal under the same network digest and protocol, exposing its
    share reaching the goal and mean steps to it, and reads `None` where the
    evaluation holds none.
    """
    base     = played([0.0, 0.0], 100, goal=Event.EVENT_GOT_POKEDEX)
    protocol = EvaluationProtocol(console="console", settings="settings")
    sticky   = [
        outcome(0.5, length=40, terminated=True),
        outcome(0.0, length=100, terminated=False)
    ]

    played_sticky = base.model_copy(
        update = {"model_digest": "digest", "protocol": protocol, "sticky": sticky}
    ).sticky_play

    assert (
        played_sticky.goal, played_sticky.outcomes, played_sticky.step,
        played_sticky.argmax, played_sticky.sticky
    ) == (Event.EVENT_GOT_POKEDEX, sticky, 100, None, None)
    assert (played_sticky.model_digest, played_sticky.protocol) == (
        "digest", protocol
    )
    assert (
        played_sticky.reached, played_sticky.steps, base.steps, base.sticky_play
    ) == (0.5, 40.0, None, None)
