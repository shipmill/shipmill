"""What `prepare` and `land` ask of GitHub: a release workflow's runs, the GitHub release, and the workflows a
release starts, written by the workflow's own token (`forge.workflow_writer`)"""

import datetime as dt
import re
from collections.abc import Mapping
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.cut_text import fit
from shipmill.domain.release.deployment import StartedRun
from shipmill.domain.release.workflow_run import ACTIVE_STATUSES, RunState
from shipmill.forge.repo_gh import Read, by_status, read_json
from shipmill.forge.workflow_writer import WorkflowWriter

NOTES_LIMIT = 125_000
"""The characters GitHub takes in a release's notes"""
_RUN = re.compile(r"https://\S+/actions/runs/\d+")  # gh prints the run's URL when GitHub returns it


class RunReads:
    """The runs of the repo's workflows. A refusal for the token's permissions is `Forbidden`, and a run
    GitHub doesn't serve `Missing`"""

    def __init__(self, read: Read) -> None:
        self._read = by_status(read)

    def _api(self, *args: str) -> Any:
        return read_json(self._read, "api", "-X", "GET", *args)

    def active_runs(self, workflow: str) -> list[StartedRun]:
        """The workflow's runs on any branch that haven't finished, newest first (the newest 100 of each status)"""
        runs = {}
        # in_progress is asked again last: a run approved after the first in_progress query and
        # before the waiting one would otherwise be in neither list
        for status in (*ACTIVE_STATUSES, "in_progress"):
            route = f"repos/{{owner}}/{{repo}}/actions/workflows/{workflow}/runs"
            for run in self._api(route, "-f", f"status={status}", "-f", "per_page=100")["workflow_runs"]:
                created = dt.datetime.fromisoformat(run["created_at"])
                runs[int(run["id"])] = StartedRun(int(run["id"]), str(run["status"]), created)
        return sorted(runs.values(), key=lambda run: run.id, reverse=True)

    def run_state(self, run: int) -> RunState:
        found = self._api(f"repos/{{owner}}/{{repo}}/actions/runs/{run}")
        return RunState(str(found["status"]), str(found["conclusion"] or ""))


class LandGh(RunReads):
    """The hub of `ops.release_land`. changelog is the policy's path of it, which cut notes link"""

    def __init__(self, writer: WorkflowWriter, changelog: str) -> None:
        super().__init__(writer.read)
        self._writer = writer
        self._changelog = changelog

    def create_release(self, tag: str, title: str, notes: str, prerelease: bool) -> None:
        args = ["release", "create", tag, "--verify-tag", "--title", title, "--notes-file", "-"]
        if prerelease:
            args.append("--prerelease")
        if len(notes) > NOTES_LIMIT:
            url = self._writer.read("repo", "view", "--json", "url", "--jq", ".url").strip()
            if not url.startswith("https://"):
                raise ShipmillError(f"gh repo view printed no repository URL: {url!r}")
            notes = fit(notes, NOTES_LIMIT, f"{url}/blob/{tag}/{self._changelog}")
        self._writer.write(args, notes)

    def dispatch(self, workflow: str, ref: str, tag: str, inputs: Mapping[str, str] | None = None) -> str | None:
        fields = [f"tag={tag}", *(f"{name}={value}" for name, value in (inputs or {}).items())]
        args = ["workflow", "run", workflow, "--ref", ref, *(word for field in fields for word in ("-f", field))]
        found = _RUN.search(self._writer.write(args))
        return found[0] if found else None
