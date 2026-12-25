"""What the fork-first step reads of GitHub (D-218): a base's open pull requests from another repo, one of
them, its approval, and the items it waits on. A read that can't be taken as it is stops the gate"""

import json
from dataclasses import dataclass
from typing import Any

from shipmill.domain.gate.check_entries import newest_checks
from shipmill.domain.gate.fork_first import Fork
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.items.item_rules import HOLD_CLOSED
from shipmill.domain.items.label import Labels
from shipmill.forge.check_reads import rollup_entries
from shipmill.forge.gate_gh import api, gh, gh_json, gh_run
from shipmill.forge.item_facts import pull_depends
from shipmill.forge.triage_queries import states_query
from shipmill.forge.triage_reads import read_states

OPEN_PRS_CAP = 1000
"""`gh pr list`'s limit: a list this long may be cut, which stops the gate"""
HEAD_RUNS = "repos/{{owner}}/{{repo}}/actions/runs?head_sha={head}&event=pull_request&per_page=100"


@dataclass(frozen=True, slots=True)
class GateForks:
    """The reads of one base branch, for the pull request number whose judgment asks. fields are the ones a
    judgment reads, so a fork's own is made on the same read"""

    branch: str
    number: int
    repo: str | None
    bot_login: str | None
    fields: str

    def _of_repo(self, cmd: list[str]) -> list[str]:
        return [*cmd, "-R", self.repo] if self.repo else cmd

    def open(self) -> list[int]:
        """The open pull requests into the branch whose head is in another repo, no drafts, by number"""
        cmd = ["gh", "pr", "list", "--state", "open", "--base", self.branch]
        cmd += ["--json", "number,isCrossRepository,isDraft", "--limit", str(OPEN_PRS_CAP)]
        what = f"gh pr list --base {self.branch}"
        data = gh_json(self._of_repo(cmd), self.number, what)
        shaped = isinstance(data, list) and all(
            isinstance(e, dict)
            and isinstance(e.get("number"), int)
            and isinstance(e.get("isCrossRepository"), bool)
            and isinstance(e.get("isDraft"), bool)
            for e in data
        )
        if not shaped:
            raise GateError(f"{what} printed no list of pull requests: {str(data)[:200]}")
        if len(data) >= OPEN_PRS_CAP:
            raise GateError(f"{what} listed {len(data)} open pull requests, which may be cut")
        return sorted(e["number"] for e in data if e["isCrossRepository"] and not e["isDraft"])

    def fork(self, number: int) -> tuple[Fork, dict[str, Any]]:
        """A fork's pull request, and the raw read its own judgment is made on"""
        cmd = ["gh", "pr", "view", str(number), "--json", f"{self.fields},labels,closingIssuesReferences"]
        data = gh_json(self._of_repo(cmd), number, f"gh pr view {number}")
        head = data.get("headRefOid") if isinstance(data, dict) else None
        labels = names_of(data)
        closing = data.get("closingIssuesReferences") if isinstance(data, dict) else None
        if (
            not isinstance(head, str)
            or not head
            or labels is None
            or not isinstance(closing, list)
            or not all(isinstance(e, dict) and isinstance(e.get("url"), str) and e["url"] for e in closing)
        ):
            raise GateError(f"gh pr view {number} printed no head, labels and closing issues: {str(data)[:200]}")
        data["files"] = tuple(str(f["path"]) for f in data.get("files") or ())
        found = Fork(
            head,
            str(data.get("state")),
            data.get("isDraft") is not False,
            str(data.get("mergeable")),
            labels,
            tuple(e["url"] for e in closing),
            newest_checks(rollup_entries(data.get("statusCheckRollup"))),
        )
        return found, data

    def approved(self, number: int, head: str) -> bool:
        """Whether a maintainer approved the fork's run at head: it has at least one run of a pull_request
        workflow and none waits on approval (conclusion action_required), read on every page. A check
        another app or a pull_request_target workflow writes on the head runs without approval, so green
        checks alone prove nothing"""
        what = f"the workflow runs of #{number}'s head {head[:7]}"
        args = ["--paginate", HEAD_RUNS.format(head=head), "--jq", ".workflow_runs[] | {conclusion}"]
        cmd, env = api(args, self.repo)
        found: list[object] = []
        for line in gh(cmd, number, env).splitlines():
            if not line.strip():
                continue
            try:
                run = json.loads(line)
            except json.JSONDecodeError:
                raise GateError(f"{what} printed no JSON: {line[:200]!r}") from None
            if not isinstance(run, dict) or "conclusion" not in run:
                raise GateError(f"{what} are no list of conclusions: {line[:200]}")
            found.append(run["conclusion"])
        if not all(c is None or isinstance(c, str) for c in found):
            raise GateError(f"{what} are no list of conclusions: {found!r:.200}")
        return bool(found) and "action_required" not in found

    def labels(self, number: int, url: str) -> Labels:
        """The labels of an issue the fork's pull request closes, by its URL"""
        data = gh_json(["gh", "issue", "view", url, "--json", "labels"], number, f"gh issue view {url}")
        found = names_of(data)
        if found is None:
            raise GateError(f"gh issue view {url} --json labels printed no labels list: {str(data)[:200]}")
        return found

    def waits(self, number: int, thread: dict[str, Any], repo: str) -> bool:
        """Whether the fork's pull request depends on an item still open, by its waits-on record or its
        body's reading, as the watch parks it WAITS_ON (S-160-23, #3385): nobody lands it until that item
        closes, so it can't hold its base meanwhile. One read of the states, only when it names an item; an
        item GitHub gives no state for counts as open, as the watch reads it"""
        owner, _, name = repo.partition("/")
        refs = sorted(set(pull_depends({**thread, "number": number}, (owner, name), self.bot_login)))
        if not refs:
            return False
        cmd, env = api(["graphql", "-f", f"query={states_query(refs)}"], self.repo)
        proc = gh_run(cmd, env)  # an item it can't read is an error beside the others' states, exit 1
        try:
            answer = json.loads(proc.stdout) if proc.stdout.strip() else None
        except json.JSONDecodeError:
            answer = None
        data = answer.get("data") if isinstance(answer, dict) else None
        if not isinstance(data, dict):
            why = proc.stderr.strip() or proc.stdout.strip()[:200]
            raise GateError(f"the states of what fork #{number} waits on can't be read: {why}")
        states, _ = read_states(data, refs)
        return any(states[ref] not in HOLD_CLOSED for ref in refs)


def names_of(data: object) -> Labels | None:
    """The labels gh prints, None when it printed no list of them"""
    found = data.get("labels") if isinstance(data, dict) else None
    if not isinstance(found, list) or not all(isinstance(e, dict) and isinstance(e.get("name"), str) for e in found):
        return None
    return Labels.of(e["name"] for e in found if e["name"])
