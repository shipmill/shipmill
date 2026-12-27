"""Whether a repo runs CI on its pull requests, from the workflows of its checkout at a ref (#2712)"""

import subprocess

from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.grammar import PULL_REQUEST_EVENT
from shipmill.domain.release.workflow_file import events
from shipmill.host.merge_base import git, quiet

PULL_REQUEST_EVENTS = frozenset({"pull_request", "pull_request_target", "merge_group"})
WORKFLOWS_DIR = ".github/workflows"


def runs_pr_ci(checkout: str, ref: str) -> bool:
    """Whether a workflow at ref (the base the gate reads, not the pull request) runs on a pull-request event,
    as doctor's ci row tests the checkout. One that isn't UTF-8 reads as running, and so
    does one that names such an event in a shape `events` misses (a flow mapping, a quoted key), so nothing is
    parked on a guess"""
    folder = f"{ref}:{WORKFLOWS_DIR}"
    if quiet(checkout, "cat-file", "-t", folder) != "tree":
        return False
    for entry in git(checkout, "ls-tree", "-z", folder).split("\0"):
        meta, _, name = entry.partition("\t")
        if meta.split(" ")[1:2] != ["blob"] or not name.endswith((".yml", ".yaml")):
            continue  # a folder named like a workflow: GitHub runs none
        raw = subprocess.run(["git", "-C", checkout, "show", f"{folder}/{name}"], capture_output=True, check=False)
        if raw.returncode != 0:
            raise GateError(f"git show {folder}/{name} failed: {raw.stderr.decode(errors='replace').strip()}")
        try:
            text = raw.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return True
        if events(text) & PULL_REQUEST_EVENTS or PULL_REQUEST_EVENT.search(text):
            return True
    return False
