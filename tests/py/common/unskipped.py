"""
Defines the pytest plugin `pyproject.toml` loads on every run, which fails
each test and each module that skips. A task skips its next run once a pass
leaves its sources unchanged, so a skip printed in a passing run's summary
would never print again, whereas a failure keeps the run from recording. The
plugin that `py:snapshots` loads skips every collected test on purpose.
Even then, a module that skips during collection fails the run.
"""

from collections.abc import Generator
from pytest          import CollectReport, Collector, Config, Item, TestReport, hookimpl


def unskip[Report: (CollectReport, TestReport)](
    config : Config,
    report : Report
) -> Report:
    """
    Fails a skip unless it records an expected failure or a test the
    snapshots task skips after collection.
    """
    if (
        report.skipped
        and not hasattr(report, "wasxfail")
        and (
            isinstance(report, CollectReport)
            or not config.pluginmanager.has_plugin("common.skipped")
        )
    ):
        report.outcome  = "failed"
        report.longrepr = (
            "A passing run prints no skip, which a later run would skip past unseen"
        )

    return report


@hookimpl(wrapper=True)
def pytest_make_collect_report(
    collector: Collector
) -> Generator[None, CollectReport, CollectReport]:
    """
    Fails the report of a module whose collection skips.
    """
    return unskip(collector.config, (yield))


@hookimpl(wrapper=True)
def pytest_runtest_makereport(item: Item) -> Generator[None, TestReport, TestReport]:
    """
    Fails the report of a test that skips in any phase.
    """
    return unskip(item.config, (yield))
