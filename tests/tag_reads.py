"""The triage read's `Revisit on:` reader over a test's GitHub: `item_rules.RepoRevisits` on the
reads of one run (`forge.triage_reads.RunReads`), the first query's tags in hand."""

import datetime as dt
import subprocess
from collections.abc import Callable
from typing import Any

from shipmill import item_rules
from shipmill.forge.triage_reads import RunReads
from shipmill.state import triage

Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]
Runner = Callable[[str, dict[str, Any]], dict[str, Any]]


def stable_tag(name: str) -> bool:
    return triage.STABLE.match(name) is not None


def revisits(connection: dict[str, Any], run: Runner, execute: Execute, steered: bool = False) -> Any:
    """The reader of o/r's tags, ``connection`` the page the first query gave, each other answer
    asked through ``run`` and ``execute``; ``steered``, in a checkout holding the direction"""
    reads = RunReads(run, triage.loud(execute))
    reads.first = connection
    return item_rules.RepoRevisits("o/r", reads, stable_tag, steered, dt.timedelta(0))
