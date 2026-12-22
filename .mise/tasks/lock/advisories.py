#!/usr/bin/env python3
# MISE description = "Fail on an advisory or unchecked tool `.mise/config.toml` pins"
"""
Looks up each tool `[tools]` in `.mise/config.toml` pins through `mise
audit`, as the last step of `lock:check`, so a tool a reader's global mise
config adds stays out of the result. `Audit` reads each advisory the audit
reports as an `Advisory` and passes one `AUDIT_IGNORE` lists, by its id or
an alias, only while it names no fixed version and the newest release of the
pin's line, its first two parts, still carries it, since `mise audit` lists
no fixed version for a fix recorded as a commit, and fails each tool the
audit reports as unchecked, since no advisory was looked up for it. The task
prints a line per failure to standard error and exits 1 where any advisory
or tool fails or where `mise` itself fails, as it does without the network
or on a pin that resolves to no version.
"""

from dataclasses import dataclass, fields
from json        import loads
from os          import environ
from pathlib     import Path
from re          import fullmatch
from subprocess  import CompletedProcess, run
from sys         import stderr
from tomllib     import loads as read_toml
from typing      import Self


def mise(*args: str) -> CompletedProcess[str]:
    """
    Runs `mise` with `args`, under `MISE_QUIET` and `MISE_VERBOSE` so a
    reader's debug logging leaves only errors on standard error, which tells
    an error apart from the exit 1 `mise audit` takes on an advisory.

    Returns:
        The process result, stopping on diagnostics or an empty report.
    """
    result = run(
        ["mise", *args],
        capture_output = True,
        env            = {**environ, "MISE_QUIET": "1", "MISE_VERBOSE": "0"},
        text           = True
    )

    if result.stderr or not result.stdout:
        raise SystemExit(result.stderr.strip() or f"mise {args[0]} printed nothing")

    return result


def text(value: object) -> bool:
    """
    Checks that a report field contains nonempty text.
    """
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True, kw_only=True)
class Advisory:
    """
    One advisory against a tool version, holding the fields `mise audit
    --json` lists it under, `aliases` being the other ids it is published
    under and `fixed` every version that fixes it.
    """

    aliases : list[str]
    fixed   : list[str]
    id      : str
    summary : str
    tool    : str
    version : str

    def failure(self, ignored: set[str]) -> str | None:
        """
        Describes why the advisory fails the task.

        Returns:
            A line naming the advisory, the tool, and its version, beside the
            versions to lift to once a release fixes it, or `None` where
            `ignored` lists the advisory or one of its aliases, it names no
            fixed version, and the newest release of the pin's line still
            carries it.
        """
        fixes  = ", ".join(self.fixed)
        listed = " ".join(sorted(ignored.intersection([self.id, *self.aliases])))

        if not listed:
            lift = f", fixed in {fixes}" if fixes else ""
            return f"{self.id} affects {self.tool} {self.version}{lift}: {self.summary}"

        if fixes:
            return (
                f"{self.id} is fixed in {fixes}, so delete {listed} from "
                f"AUDIT_IGNORE in .mise/config.toml and lift {self.tool} "
                f"{self.version} to a fixed version"
            )

        line   = ".".join(self.version.split(".")[:2])
        latest = mise("latest", f"{self.tool}@{line}")
        newest = latest.stdout.strip()
        if (
            latest.returncode
            or not fullmatch(r"\d+\.\d+\.\d+", newest)
            or not newest.startswith(f"{line}.")
        ):
            raise SystemExit("mise latest failed to resolve a release")

        if (
            newest     == self.version
            # From `/`, as `[tool_config] locked` resolves only a locked version
            or Audit.from_mise("--cd", "/", f"{self.tool}@{newest}").affects(
                self.id,
                self.tool,
                newest
            )
        ):
            return None

        return (
            f"{self.id} no longer affects {self.tool} {newest}, so delete "
            f"{listed} from AUDIT_IGNORE in .mise/config.toml and lift "
            f"{self.tool} {self.version} to {newest}"
        )


@dataclass(frozen=True)
class Audit:
    """
    The advisories `mise audit` reports against the tools it checks, and the
    `tool version` of each tool it reports as unchecked.
    """

    advisories : list[Advisory]
    unchecked  : list[str]

    def affects(self, key: str, tool: str, version: str) -> bool:
        """
        Requires the same advisory against the exact release requested.
        """
        return not self.unchecked and any(
            (advisory.id, advisory.tool, advisory.version) == (key, tool, version)
            for advisory in self.advisories
        )

    @classmethod
    def from_mise(cls, *tools: str) -> Self:
        """
        Runs `mise audit` over `tools`, the tools to check and any flag
        before them, or over each tool `[tools]` in `.mise/config.toml`
        names where `tools` is empty.
        """
        config = Path(environ["MISE_PROJECT_ROOT"], ".mise/config.toml")
        tools  = tools or tuple(read_toml(config.read_text(encoding="utf-8"))["tools"])

        result = mise("audit", "--json", *tools)
        try:
            report    = loads(result.stdout)
            findings  = report["vulnerabilities"]
            unchecked = report["unchecked"]
            if not isinstance(findings, list) or not isinstance(unchecked, list):
                raise ValueError
            for item in [*findings, *unchecked]:
                if not text(item["tool"]) or not text(item["version"]):
                    raise ValueError
            for item in findings:
                if not text(item["id"]) or not text(item["summary"]):
                    raise ValueError
                for key in ("aliases", "fixed"):
                    if not isinstance(item[key], list) or not all(map(text, item[key])):
                        raise ValueError
        except (KeyError, TypeError, ValueError) as error:
            raise SystemExit("Malformed mise audit report") from error

        if result.returncode != int(bool(findings)):
            raise SystemExit(f"mise audit failed with status {result.returncode}")

        return cls(
            [
                Advisory(
                    **{field.name: finding[field.name] for field in fields(Advisory)}
                )
                for finding in findings
            ],
            [f"{tool['tool']} {tool['version']}" for tool in unchecked]
        )

    def report(self) -> int:
        """
        Prints a line to standard error per advisory that fails the
        task, reading the advisories `AUDIT_IGNORE` lists, separated by
        whitespace, and per unchecked tool.

        Returns:
            The task's exit status, 1 where any advisory or tool fails.
        """
        ignored  = set(environ.get("AUDIT_IGNORE", "").split())
        failures = [
            line
            for advisory in self.advisories
            if (line := advisory.failure(ignored))
        ] + [
            f"{tool} is unchecked: no advisory was looked up"
            for tool in self.unchecked
        ]

        for line in failures:
            print(line, file=stderr)

        return int(bool(failures))


if __name__ == "__main__":

    raise SystemExit(Audit.from_mise().report())
