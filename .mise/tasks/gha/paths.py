#!/usr/bin/env python3
# MISE description = "Select the Python and site checks for a pull request"
"""
Classifies both sides of every rename in the checked-out merge by comparing
its tree with the pull request's base. A manual run, an unavailable base or
any unrecognized input selects both suites.
"""

from os         import environ
from pathlib    import Path
from subprocess import CalledProcessError, check_output


def changed(base: str) -> list[bytes]:
    """
    Reads NUL-delimited names without the API's changed-file limit.
    """
    if base:
        try:
            names = check_output(
                ["git", "diff", "--name-only", "-z", "--no-renames", base, "HEAD", "--"]
            )
            return names.split(b"\0")[:-1]
        except (CalledProcessError, OSError):
            print("::warning::Cannot read the pull request diff. Running both suites.")
    return []


def suites(paths: list[bytes]) -> tuple[bool, bool]:
    """
    Returns the Python and site selections. Rendered site inputs, run
    records, manifests read by both suites and shared tooling require both.
    """
    python = site = False
    for path in paths:
        if path.startswith(
            (
                b"src/squirtl/docs/", b"src/squirtl/identity/", b"docs/pages/",
                b"docs/runs/", b"docs/.vitepress/lib/rendered/"
            )
        ):
            return True, True
        if path.startswith((b"src/", b"tests/py/")) or path == b"uv.lock":
            python = True
        elif (
            path.startswith((b"docs/", b"tests/site/"))
            or path in (b"bun.lock", b"package.json", b".mise/bunfig.toml")
        ):
            site = True
        else:
            return True, True
    return (python, site) if paths else (True, True)


if __name__ == "__main__":

    python, site = suites(changed(environ.get("BASE", "")))
    with Path(environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"python={str(python).lower()}", file=output)
        print(f"site={str(site).lower()}", file=output)
