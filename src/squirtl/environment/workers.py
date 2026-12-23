"""
Defines `ignore_interrupts`, the worker each environment of an evaluation or
of a run of PQN or PPO runs in a process of its own, which imports nothing
beyond what that worker needs, since a spawned process imports the module
its worker sits in.
"""

from gymnasium.vector.async_vector_env import _async_worker
from signal import SIGINT, SIG_IGN, signal


def ignore_interrupts(*arguments: object):
    """
    Ignores the interrupt signal, which a terminal sends every process
    in its foreground group, then runs Gymnasium's own worker, so a first
    interrupt reaches only the main process, whose handler under `squirtl
    train` ends the run where the training loop next pauses.
    """
    signal(SIGINT, SIG_IGN)
    _async_worker(*arguments)


def shared_digest(digests: tuple[str, ...]) -> str:
    """
    Reads the console digest only where every environment agrees on it.
    """
    if len(set(digests)) != 1:
        raise ValueError(f"the workers disagree on the console digest: {digests}")

    return digests[0]
