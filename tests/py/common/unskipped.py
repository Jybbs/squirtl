"""
Defines the pytest plugin `pyproject.toml` loads on every run, which fails
each test and each module that skips. A task skips its next run once a pass
leaves its sources unchanged, so a skip printed in a passing run's summary
would never print again, whereas a failure keeps the run from recording.
The plugin that `py:snapshots` loads skips every test on purpose, and under
it this plugin fails none.
"""

from pytest import CollectReport, Collector, Config, Item, TestReport, hookimpl


def unskip[Report: (CollectReport, TestReport)](report: Report, config: Config) -> Report:
    """
    Marks `report` failed where it records a skip that no expected failure
    explains and the plugin skipping every test is not loaded, and returns
    it.
    """
    if (
        report.skipped
        and not hasattr(report, "wasxfail")
        and not config.pluginmanager.has_plugin("common.skipped")
    ):
        report.outcome  = "failed"
        report.longrepr = "A passing run prints no skip, which a later run would skip past unseen"

    return report


@hookimpl(wrapper=True)
def pytest_make_collect_report(collector: Collector):
    """
    Fails the report of a module whose collection skips.
    """
    report: CollectReport = yield
    return unskip(report, collector.config)


@hookimpl(wrapper=True)
def pytest_runtest_makereport(item: Item):
    """
    Fails the report of a test that skips in any phase.
    """
    report: TestReport = yield
    return unskip(report, item.config)
