#!/usr/bin/env -S uv run --exact --locked --script
# MISE description = "Write the workflow step summary and exit with the gate's verdict"
# /// script
# dependencies    = ["minijinja==3.1.0"]
# requires-python = ">=3.15"
#
# [tool.uv]
# exclude-newer = "3 days"
# ///
"""
Writes the step summary of a workflow run and exits with the verdict of
the jobs its `🎒 Brief` gate waited on, as the `gha:brief` task every gate
job runs. `Brief` reads each job it waited on as a `Job` and fills in the
template `.github/scripts/summaries/` holds under the name of the running
workflow's file, or `base.md.j2` where it holds none, beside a table of the
tasks the jobs' `.cache/reports` files hold. The task accepts only those
skips the draft state, path selection, or Warm branch restriction calls for.
"""

from contextlib  import nullcontext
from dataclasses import dataclass
from json        import loads
from minijinja   import Environment, load_from_path
from operator    import itemgetter
from os          import environ
from pathlib     import Path
from typing      import Self


@dataclass(frozen=True, kw_only=True)
class Brief:
    """
    The gate a workflow ends on, holding the `needs` context of the jobs it
    waited on beside what the runner's variables say about the workflow run.
    """

    commit     : str
    draft      : bool
    file       : Path
    needs      : dict[str, Job]
    ref        : str
    repository : str
    server     : str
    skip_warm  : bool
    workflow   : str

    @property
    def passed(self) -> bool:
        """
        Checks that every selected job succeeded and only excluded jobs
        were skipped.
        """
        optional = set()
        if self.file.name == "ci.yml":
            if self.draft:
                optional.update(
                    ("check", "paths", "python", "suite", "combine", "site")
                )
            elif paths := self.needs.get("paths"):
                if paths.outputs.get("python") == "false":
                    optional.update(("python", "suite", "combine"))
                if paths.outputs.get("site") == "false":
                    optional.add("site")
        elif self.skip_warm:
            optional.update(("kit", "prune"))

        return all(
            job.succeeded or name in optional and job.result == "skipped"
            for name, job in self.needs.items()
        )

    @property
    def reports(self) -> dict[str, str]:
        """
        Collects the address of each coverage report the workflow run
        attached, read from every job output whose name ends in `coverage`.

        Returns:
            Each report's output name beside the address of its artifact.
        """
        return {
            name: url
            for job in self.needs.values()
            for name, url in job.outputs.items()
            if url and name.endswith("coverage")
        }

    @property
    def summary(self) -> str:
        """
        Fills in the workflow's template from the gate's fields, its
        verdict, the reports the workflow run attached, and the tasks the
        jobs' reports hold.
        """
        summaries = Path(".github/scripts/summaries")
        named     = self.file.with_suffix(".md.j2").name

        return Environment(
            keep_trailing_newline = True,
            loader                = load_from_path(summaries),
            lstrip_blocks         = True,
            trim_blocks           = True,
            undefined_behavior    = "strict"
        ).render_template(
            named if (summaries / named).is_file() else "base.md.j2",
            **vars(self),
            passed  = self.passed,
            reports = self.reports,
            tasks   = self.tasks
        )

    @property
    def tasks(self) -> list[dict]:
        """
        Collects every task the jobs' `mise run --report-file` reports hold,
        read from each JSON file under `.cache/reports`.

        Returns:
            Each task's record as mise wrote it, in name order.
        """
        return sorted(
            (
                task
                for file in Path(".cache/reports").rglob("*.json")
                for task in loads(file.read_text(encoding="utf-8"))["tasks"]
            ),
            key = itemgetter("name")
        )

    @classmethod
    def from_environment(cls) -> Self:
        """
        Reads the gate of the running workflow from `NEEDS`, the `needs`
        context as JSON, and from the variables the runner sets. The
        commit comes from `COMMIT`, which `🕹️ CI` sets to the head of a pull
        request's branch, and from `GITHUB_SHA` where `COMMIT` is unset
        or empty.
        """
        file = Path(environ["GITHUB_WORKFLOW_REF"].partition("@")[0])
        return cls(
            commit = environ.get("COMMIT") or environ["GITHUB_SHA"],
            draft  = environ.get("DRAFT") == "true",
            file   = file,
            needs  = {
                name: Job(**job) for name, job in loads(environ["NEEDS"]).items()
            },
            ref        = environ.get("GITHUB_HEAD_REF") or environ["GITHUB_REF_NAME"],
            repository = environ["GITHUB_REPOSITORY"],
            server     = environ["GITHUB_SERVER_URL"],
            skip_warm  =
                file.name == "warm.yml"
                and environ.get("GITHUB_EVENT_NAME")             == "workflow_dispatch"
                and environ.get("GITHUB_REF", "refs/heads/main") != "refs/heads/main",
            workflow = environ["GITHUB_WORKFLOW"]
        )

    def write(self) -> int:
        """
        Appends the summary to the file `GITHUB_STEP_SUMMARY` names, or
        prints it where that variable is unset.

        Returns:
            The gate's verdict as an exit status.
        """
        path = environ.get("GITHUB_STEP_SUMMARY")

        with open(path, "a", encoding="utf-8") if path else nullcontext() as page:
            print(self.summary, end="", file=page)

        return 0 if self.passed else 1


@dataclass(frozen=True, kw_only=True)
class Job:
    """
    One job a gate waited on, holding the fields the `needs` context gives
    it under the names GitHub gives them.
    """

    outputs : dict[str, str]
    result  : str

    @property
    def succeeded(self) -> bool:
        """
        Tells whether the job ended in success, a skipped or cancelled job
        counting as one that did not.
        """
        return self.result == "success"


if __name__ == "__main__":

    raise SystemExit(Brief.from_environment().write())
