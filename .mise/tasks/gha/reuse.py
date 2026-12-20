#!/usr/bin/env python3
# MISE description = "Reuse a complete Python coverage report from CI for this tree"
"""
Finds the combined report for Pages by tree ID, which survives a squash
merge. Accepts only successful pull-request CI from this repository. Reads
one JSON member in memory so an archive cannot write checkout files. Pages
runs its own coverage on any miss.
"""

from io         import BytesIO
from json       import loads
from math       import isclose
from os         import environ
from pathlib    import Path
from subprocess import SubprocessError, check_output
from tomllib    import loads as toml
from zipfile    import BadZipFile, ZipFile
from zlib       import error as CompressionError


def api(endpoint: str) -> bytes:
    """
    Reads a response from the current repository with the runner's token.
    """
    return check_output(
        ["gh", "api", f"repos/{environ['GITHUB_REPOSITORY']}/{endpoint}"],
        timeout = 30
    )


def complete(report: dict) -> bool:
    """
    Requires branch coverage of every Python module and a passing total.
    """
    gate = toml(
        Path("pyproject.toml").read_text()
    )["tool"]["coverage"]["report"]["fail_under"]
    files = report["files"]
    if not isinstance(files, dict) or not files or set(files) != {
        str(path) for path in Path("src/squirtl").rglob("*.py")
    }:
        return False

    totals = report["totals"]
    for field in (
        "num_statements", "num_branches", "covered_lines", "covered_branches"
    ):
        values = [file["summary"][field] for file in files.values()]
        if (
            type(totals[field]) is not int
            or not all(type(value) is int and value >= 0 for value in values)
            or sum(values) != totals[field]
        ):
            return False

    for file in files.values():
        summary = file["summary"]
        if (
            summary["covered_lines"]       > summary["num_statements"]
            or summary["covered_branches"] > summary["num_branches"]
        ):
            return False

    measured = totals["num_statements"] + totals["num_branches"]
    covered  = totals["covered_lines"] + totals["covered_branches"]
    percent  = totals["percent_covered"]
    return (
        report["meta"]["branch_coverage"] is True
        and type(percent)                 in (float, int)
        and gate     <= percent <= 100
        and measured  > 0
        and isclose(percent, 100 * covered / measured)
    )


def download(tree: str) -> bytes | None:
    """
    Finds a non-expired combined artifact whose producing run and commit
    tree match the checkout. Returns its JSON only after validation.
    """
    name = f"python-coverage-{tree}"
    for artifact in loads(api(f"actions/artifacts?name={name}"))["artifacts"]:
        if artifact["name"] != name or artifact["expired"] is not False:
            continue
        run = loads(api(f"actions/runs/{artifact['workflow_run']['id']}"))
        if (
            run["path"]     != ".github/workflows/ci.yml"
            or run["event"] != "pull_request"
            or run["head_commit"]["tree_id"] != tree
            or run["status"]                 != "completed"
            or run["conclusion"]             != "success"
            or run["head_repository"]["full_name"] != environ["GITHUB_REPOSITORY"]
        ):
            continue
        with ZipFile(BytesIO(api(f"actions/artifacts/{artifact['id']}/zip"))) as bundle:
            if (
                bundle.namelist() != ["coverage.json"]
                or bundle.getinfo("coverage.json").file_size > 32 * 1024 * 1024
            ):
                continue
            data = bundle.read("coverage.json")
            if complete(loads(data)):
                return data
    return None


def reuse(target: Path) -> bool:
    """
    Writes the matching report where the site reads it, or reports a miss.
    """
    try:
        tree = check_output(["git", "rev-parse", "HEAD^{tree}"], text=True).strip()
        if data := download(tree):
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(data)
            print(f"Reusing CI coverage for tree {tree}")
            return True
    except (
        BadZipFile, CompressionError, KeyError, OSError, OverflowError,
        RuntimeError, SubprocessError, TypeError, ValueError
    ) as error:
        print(f"::warning::Coverage lookup failed ({type(error).__name__})")
    print("No complete CI report for this tree. Running Python coverage.")
    return False


if __name__ == "__main__":

    reused = reuse(Path(".cache/coverage/coverage.json"))
    with Path(environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"reused={str(reused).lower()}", file=output)
