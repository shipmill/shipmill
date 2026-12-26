"""#3430: the shape of GitHub's answer is `forge`'s to know (`docs/v2-architecture.md` section 2):
`forge` turns a node into typed facts (`ItemFacts`), and a rule of `domain` reads those. So no
parameter or return annotation of a function of `domain` is a raw JSON mapping: a `dict`,
`Mapping` or `MutableMapping` keyed by `str` whose values are `Any` or `object`, alone or inside
another annotation (`list[dict[str, Any]]`, `dict[str, Any] | None`), nor a type alias of one that
the module declares or imports from `domain` (`type Node = dict[str, Any]`).

An AST walk reads each function at any depth, a method or a nested function included, by its
qualified name (`TriageRules.start`, `classify_open.node`).

`RAW_NODES` lists today's exceptions, by module and qualified name. It only shrinks: a function
found but not listed fails, and an entry no longer found fails. A pull request that turns a rule to
typed facts, or moves a raw-node rule out of `domain` with the old module that alone calls it, drops
its entry (#3430, plan step 1)"""

import ast
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

from tests.test_v2_imports import module_name, tree

SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"

MAPPINGS = frozenset({"dict", "Dict", "Mapping", "MutableMapping"})
"""The mapping types whose `[str, Any]` or `[str, object]` is a raw JSON mapping, by the last part
of their name (`typing.Dict`, `collections.abc.Mapping`)"""

LOOSE = frozenset({"Any", "object"})
"""The value types that leave a mapping's shape unread"""

RAW_NODES_BY_MODULE: dict[str, tuple[str, ...]] = {
    # GitHub's GraphQL nodes, read in `domain` by the triage read's rules and the state triage
    # command's rows: removed as `forge` turns each node into `ItemFacts` (#3430, plan step 1)
    "items.closed_rules": (
        "check_closable",
        "check_due",
        "checkable",
        "classify_closed",
        "close_confirmed",
        "closed_at",
        "closed_comments_due",
        "closed_decision",
        "closed_rows",
        "declined_rows",
        "merged_closers",
        "merged_mentions",
        "owed_text",
        "parent_checkable",
        "parent_closed",
        "reading_due",
        "verified",
        "verify_closed",
    ),
    "items.item_rules": (
        "RuleAnswers.decided",
        "RuleReads.decided",
        "TriageRules.start",
        "accepted_spec_marks",
        "agent_holds",
        "apps",
        "assignees",
        "check_seen",
        "checks_text",
        "classify_open",
        "classify_open.node",
        "comment_tuples",
        "decided_holds",
        "decisions_text",
        "direction_gone",
        "direction_record",
        "direction_revisit",
        "done_report",
        "found_hold",
        "goal_plan",
        "goal_proposal",
        "handed_to_intake",
        "has_check",
        "held_by",
        "hold_refs",
        "holds_text",
        "is_check",
        "item_roles",
        "linked_prs",
        "native_holds",
        "no_assignee_note",
        "off_milestone",
        "own_drafts",
        "parent_check",
        "parent_facts",
        "parent_read",
        "parked_due",
        "parked_returns",
        "part_text",
        "person_item",
        "person_text",
        "pool_record",
        "project_check",
        "project_facts",
        "proposal",
        "pulls_read",
        "read_state",
        "ref_state",
        "reverts",
        "settle",
        "spec_prs",
        "stacked",
        "stale_handoff",
        "start_hold",
        "start_record",
        "still_waits",
        "trusted_holds",
        "trusted_verdict",
        "unread_after_decided",
        "verdicts_seen",
        "veto_hold",
    ),
    "items.item_text": (
        "_by_bot",
        "accepted_logins",
        "app_texts",
        "author_of",
        "body_depends",
        "by_trusted",
        "comment_id",
        "covers_part",
        "edited_at",
        "holding_waits",
        "issue_labels",
        "issue_waits",
        "item_depends",
        "login",
        "own_body",
        "own_waits",
        "recorded_depends",
        "refused_id",
        "remark",
        "said",
        "timeline_pulls",
        "triage_comments",
        "whole_thread",
        "without_refused_ids",
    ),
    "items.readings": (
        "node_each",
        "node_reading",
        "node_texts",
        "node_unread",
        "own_body",
        "text_of",
    ),
    "items.triage_context": (
        "accepted_by_maintainer",
        "builds_facts",
        "cycles_facts",
        "each_open",
        "expedite_issues",
        "grouped_in_facts",
        "latest_stable",
        "project_text",
        "projects_of",
        "read_open",
        "self_found_candidates",
        "with_accepted",
    ),
    "items.triage_patch": (
        "Patch.__init__",
        "Patch.drifted",
        "Patch.rows",
        "Patch.save",
        "Stored.__init__",
        "changed_of",
        "context_of",
        "context_of.more",
        "direct_refs",
        "in_repo",
        "inputs_of",
        "issue_links",
        "parked_at",
        "printed_row",
        "relatives",
        "stored_of",
        "stored_row",
        "structural",
    ),
    "items.triage_rows": (
        "OpenRead.gate_of",
        "OpenRules.classified",
        "OpenRules.cycle_of",
        "OpenRules.kept_reading",
        "OpenRules.noted_fields",
        "OpenRules.person_fields",
        "OpenRules.pulls_of",
        "OpenRules.rows",
        "OpenRules.start_of",
        "OpenRules.state_of",
        "OpenRules.triaged_fields",
        "OpenRules.usual",
        "printed_json",
        "row_fields",
        "wip_room",
        "with_stacks",
    ),
    "items.triage_text": (
        "build_spec",
        "check_waiting",
        "closed_vetoed",
        "cycle_links",
        "decided_note",
        "decision_note",
        "decision_notes",
        "direction_issue",
        "drop_refused",
        "drop_refused_author",
        "gated",
        "grouped_opportunity",
        "grouped_text",
        "kept_open_until",
        "node_labels",
        "open_parent",
        "owned_upstream",
        "refused_author",
        "remark_notes",
        "triage_verdict",
        "unowned",
        "upstream_refs",
        "workflow_upgrade",
    ),
    # The nodes the intake, goals, plans, projects, shipped and upstream reads take, which moved
    # into `domain` as they were (spec 169), and the rows they print: removed the same way
    "items.closing": (
        "named_issues",
        "pull_closes",
    ),
    "items.goal_state_rows": (
        "goal_json",
        "goal_report_json",
        "goal_rows",
    ),
    "items.intake_answers": (
        "accept_goal",
        "accept_named",
        "decline_reason",
        "goal_asked",
        "served_goals",
        "stop_reason",
    ),
    "items.intake_rows": (
        "asked_by_name",
        "direction_asked",
        "handed_at",
        "held_comment",
        "is_feedback",
        "json_row",
        "opportunity_state",
        "plan_item",
        "triage_owns",
        "with_decided",
    ),
    "items.intake_text": (
        "answerer",
        "by_login",
        "filed_item",
        "is_question",
        "issue_repo",
        "labels",
        "maintainer_relay",
        "opener",
        "reading_of",
        "readings_of",
        "relay_of",
        "trusted_author",
        "trusted_triage",
        "trusted_verdict",
    ),
    "items.plan_answers": (
        "edited_after",
        "held_row",
        "is_plan",
        "newest_plans",
        "own_body",
        "person_answer",
        "plan_answer",
        "plan_goal",
        "plan_outcome",
        "plan_pair",
        "rechecked",
        "replaced",
        "reply_day",
        "revisions",
        "said_of",
        "unclear_asked",
    ),
    "items.plan_rows": (
        "dated",
        "dropped_items",
        "plan_json",
        "plan_rows",
        "plan_rows_read",
        "plan_state",
        "read_product_plans",
    ),
    # The nodes the pool review builds from its typed items for the item rules above, which still take
    # one (item_depends, trusted_holds, trusted_verdict, covers_part): removed with their entries
    "items.pool_item": (
        "PoolComment.node",
        "PoolItem.depends_node",
        "PoolItem.node",
    ),
    "items.project_rows": (
        "cleanup_of",
        "complete",
        "head_work",
        "is_head",
        "is_short",
        "project_action",
        "project_json",
        "project_row",
        "stopped",
        "tree_updated",
        "tree_updated.linked",
    ),
    "items.repo_reads": (
        "RepoReads.decided",
        "RepoReads.direction",
        "RepoReads.tags",
    ),
    "items.upstream_reports": (
        "children",
        "classify",
        "decision",
        "untrusted",
    ),
    # The watch's tiers: gh's JSON rows, the gate's stored hands, a launchd job's plist (spec 169)
    "gate.watch_facts": ("known_pr",),
    "gate.watch_host": (
        "checkout_missing_row",
        "gate_job",
        "loop_row",
        "relaunch_fix",
    ),
    "gate.watch_issues": ("start_of",),
    "gate.watch_landing": (
        "asked",
        "depends_holds",
        "head_sha",
        "own_draft",
        "placed",
        "pr_author",
        "pr_people",
    ),
    "gate.watch_questions": (
        "declined",
        "declined_while_open",
        "direction_rows",
        "is_direction",
    ),
    "gate.watch_release": ("milestone_item",),
    "gate.watch_waits": (
        "hand_name",
        "no_github_rows",
        "pause_times",
        "retry_rows",
    ),
    # The merge gate's input, a pull request's own thread, moved as it was with the gate's base (#3513)
    "gate.verdict_inputs": ("cut_off",),
    # Other raw answers read in `domain`: a pull request's reviews and decisions, CI runs, the
    # retro's measures, a repo read's answer. Removed with their readers
    "measures.deciders": (
        "accepter",
        "answers",
        "approvals",
        "relay",
        "relayed_accepter",
    ),
    "measures.drift": (
        "ci_pass_rate",
        "default_run",
        "flaky_reruns",
        "workflow_name",
    ),
    "measures.goal_work": (
        "latest_verdict",
        "off_direction",
        "served",
    ),
    "measures.measured": (
        "agent_made",
        "agent_wrote",
        "approved_by_person",
        "bot_author",
        "landed",
        "measured",
        "merged",
        "merged_in",
        "person",
        "stable_releases",
        "succeeded",
        "trusted_by",
    ),
    "measures.retro_weeks": ("classify",),
    "measures.review_tally": ("report",),
    "measures.thread_answers": (
        "_turn",
        "answer_at",
        "answered_before",
        "answers_at",
        "comment_id",
        "from_bot",
        "live",
        "login_names",
        "newest_answer_at",
        "own_question",
        "readings_of",
        "relay_of",
        "relay_refused",
        "trusted",
        "turns",
    ),
    "measures.weekly": (
        "fix_commit",
        "origin_of",
        "restored_at",
        "rework",
        "verdict",
    ),
    # Claude Code's own log lines, stream-json events whose shape is its to change, read as they were in
    # `gate.py` (spec 173 slice 7)
    "gate.session_command": ("github_call",),
    "gate.session_end": (
        "github_end",
        "limited",
        "network_failed",
        "outside_end",
        "refusals",
        "refused_by_claude",
        "stream_end",
        "touched",
    ),
    "gate.session_log": (
        "checked_event",
        "content_blocks",
        "denials_of",
        "event_text",
        "failed_results",
        "result_text",
        "stream_event",
    ),
    # A record `domain` gives as a JSON mapping for a store or a printed line to write, or reads
    # back from one
    "gate.gate_history": (
        "AtOnce.record",
        "Entry.record",
        "Keyed.record",
        "TimedWait.record",
        "WaitReport.summary",
    ),
    "gate.gate_records": (
        "After.record",
        "Backoff.record",
        "CatchUp.record",
        "Failing.record",
        "Hand.record",
        "HandedPull.record",
        "InFlight.record",
        "Landed.record",
        "LastResult.record",
        "LiveRunning.record",
        "NotTaken.journal",
        "NotTaken.record",
        "PrecheckRun.record",
        "PruneRun.record",
        "ReadsAs.record",
        "Running.record",
        "SandboxRefused.record",
        "SessionEnd.record",
        "SweepMark.record",
        "Switch.record",
        "TickRecord.record",
        "Unpushed.record",
        "Wait.record",
        "Waits.record",
        "live_keys",
    ),
    "gate.host_pauses": ("PauseLine.record",),
    "gate.session_waits": (
        "Asked.record",
        "Denied.record",
        "Waiting.record",
    ),
    "items.item": (
        "Item.placing",
        "Item.record",
        "Waiter.record",
    ),
    "gate.start_record": (
        "hold_json",
        "start_json",
    ),
    "items.walk": (
        "Frees.record",
        "Next.record",
        "Placement.record",
    ),
    # the triage read's printed lines and the listing's own records, moved with `walk.py` and `item_status.py`
    # (spec 173, slice 15)
    "gate.item_status": (
        "holder_of",
        "intake_of",
        "parent_of",
        "parked_of",
        "person_logins",
        "start_of",
    ),
    "gate.listing": ("GateVerdict.record", "Listed.record", "reading_record"),
    "gate.tick_items": ("TickItems.record", "tick_record_of"),
    "gate.watch_row": (
        "WatchRow.json",
        "WatchRow.of",
    ),
    "gate.watch_snapshot": (
        "Snapshot.ordered",
        "printed",
        "snapshot_row",
        "snapshot_rows",
    ),
    "gate.walk_records": ("Questions.record",),
    # a rate limit event of a session's log, moved with the old gate's `limit_status`
    "gate.credential_pause": ("limit_resets",),
    # `gate --json`, written from v2's report (spec 173, slice 18)
    "gate.decision": ("PluginRead.record",),
    "gate.launch_preflight": ("HookVerdict.record",),
    "gate.tick_answer": ("answer", "walked"),
    "items.triage_shown": ("TriageRow.of",),
}
"""Today's exceptions, by module under `shipmill.domain` and qualified function name (#3430)"""

RAW_NODES: frozenset[tuple[str, str]] = frozenset(
    (f"shipmill.domain.{module}", name) for module, names in RAW_NODES_BY_MODULE.items() for name in names
)
"""`(module, qualified function name)`: the functions of `domain` that still read or give a raw
JSON mapping. Only shrinks"""


def last_name(node: ast.expr) -> str | None:
    """`Mapping` for `Mapping`, `abc.Mapping` or `typing.Mapping`; None for anything else"""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def annotation(node: ast.expr) -> ast.expr:
    """The expression a string annotation spells, else the node itself (a string that spells no
    expression, such as a `Literal`'s value, included)"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            return ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return node
    return node


def is_raw(node: ast.expr, aliases: Mapping[str, ast.expr], seen: frozenset[str] = frozenset()) -> bool:
    """Whether the annotation `node` is or holds a raw JSON mapping, an alias of `aliases`
    followed (once each, so an alias naming itself ends)"""
    for part in ast.walk(annotation(node)):
        quoted = isinstance(part, ast.Constant) and isinstance(part.value, str) and part is not node
        if quoted and isinstance(part, ast.expr) and is_raw(part, aliases, seen):
            return True
        name = last_name(part) if isinstance(part, ast.Name | ast.Attribute) else None
        if name is not None and name in aliases and name not in seen and is_raw(aliases[name], aliases, seen | {name}):
            return True
        if not isinstance(part, ast.Subscript) or last_name(part.value) not in MAPPINGS:
            continue
        pair = part.slice
        if isinstance(pair, ast.Tuple) and len(pair.elts) == 2:
            key, value = (annotation(e) for e in pair.elts)
            if last_name(key) == "str" and last_name(value) in LOOSE:
                return True
    return False


def local_aliases(module: ast.Module) -> dict[str, ast.expr]:
    """The type aliases a module declares at its top: `type X = ...`, `X: TypeAlias = ...`, and a
    plain `X = <subscript or union>`"""
    found: dict[str, ast.expr] = {}
    for node in module.body:
        if isinstance(node, ast.TypeAlias) and isinstance(node.name, ast.Name):
            found[node.name.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            if last_name(node.annotation) == "TypeAlias":
                found[node.target.id] = node.value
        elif (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Subscript | ast.BinOp)
        ):
            found[node.targets[0].id] = node.value
    return found


def functions(body: list[ast.stmt], prefix: str = "") -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Each function under `body` at any depth, by its qualified name"""
    for node in body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            name = f"{prefix}{node.name}"
            yield name, node
            yield from functions(node.body, f"{name}.")
        elif isinstance(node, ast.ClassDef):
            yield from functions(node.body, f"{prefix}{node.name}.")
        elif isinstance(node, ast.If | ast.Try | ast.With):
            yield from functions(node.body, prefix)


def annotations(function: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[ast.expr]:
    """Each parameter annotation of `function`, then its return annotation"""
    arguments = function.args
    for argument in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs):
        if argument.annotation is not None:
            yield argument.annotation
    for rest in (arguments.vararg, arguments.kwarg):
        if rest is not None and rest.annotation is not None:
            yield rest.annotation
    if function.returns is not None:
        yield function.returns


def raw_nodes(root: Path) -> set[tuple[str, str]]:
    """Every function of `domain` under `root` with a raw JSON mapping among its annotations, by
    module and qualified name"""
    trees = {
        module_name(root, path): ast.parse(path.read_text(encoding="utf-8"), str(path))
        for path in sorted((root / "domain").rglob("*.py"))
    }
    declared = {module: local_aliases(parsed) for module, parsed in trees.items()}
    found: set[tuple[str, str]] = set()
    for module, parsed in trees.items():
        aliases = dict(declared[module])
        package = module if module.endswith(".domain") else module.rpartition(".")[0]
        for node in ast.walk(parsed):
            if not isinstance(node, ast.ImportFrom):
                continue
            base = node.module or ""
            if node.level:
                anchor = package.split(".")[: len(package.split(".")) - (node.level - 1)]
                base = ".".join([*anchor, base]) if base else ".".join(anchor)
            for alias in node.names:
                if alias.name in declared.get(base, {}):
                    aliases[alias.asname or alias.name] = declared[base][alias.name]
        for name, function in functions(parsed.body):
            if any(is_raw(each, aliases) for each in annotations(function)):
                found.add((module, name))
    return found


def drift(root: Path, listed: frozenset[tuple[str, str]]) -> list[str]:
    """Each function found but not listed, then each listed entry no longer found, one line each"""
    found = raw_nodes(root)
    return [
        *(
            f"{module}.{name} reads or gives a raw JSON mapping, and RAW_NODES doesn't list it"
            for module, name in sorted(found - listed)
        ),
        *(f"RAW_NODES entry ({module}, {name}) reads no raw JSON mapping" for module, name in sorted(listed - found)),
    ]


def test_3430_no_domain_function_reads_a_raw_json_mapping_beyond_the_list() -> None:
    """#3430: the real tree's raw-node functions are exactly `RAW_NODES`"""
    assert drift(SRC, RAW_NODES) == []


@pytest.mark.parametrize(
    "text",
    [
        "from typing import Any\ndef f(issue: dict[str, Any]) -> None: ...\n",
        "def f(issue: dict[str, object]) -> None: ...\n",
        "from collections.abc import Mapping\ndef f() -> Mapping[str, object]: ...\n",
        "import typing\ndef f(x: typing.Mapping[str, typing.Any]) -> None: ...\n",
        "from typing import Any\ndef f(comments: list[dict[str, Any]]) -> None: ...\n",
        "from typing import Any\ndef f(x: int) -> dict[str, Any] | None: ...\n",
        "from typing import Any\ndef f(x: 'dict[str, Any]') -> None: ...\n",
        "from typing import Any\ndef f(*rows: dict[str, Any]) -> None: ...\n",
        "from typing import Any\ndef f(**rows: dict[str, Any]) -> None: ...\n",
        "from typing import Any\ndef f(*, x: tuple[dict[str, Any], int]) -> None: ...\n",
        "from typing import Any\nclass C:\n    def f(self, x: dict[str, Any]) -> None: ...\n",
        "from typing import Any\ndef g() -> None:\n    def f(x: dict[str, Any]) -> None: ...\n",
        "from typing import Any\ntype Node = dict[str, Any]\ndef f(x: list[Node]) -> None: ...\n",
        "from typing import Any\nNode = dict[str, Any]\ndef f(x: Node) -> None: ...\n",
        "from shipmill.domain.shapes import Node\ndef f(x: Node) -> None: ...\n",
        "from .shapes import Node\ndef f(x: Node) -> None: ...\n",
    ],
)
def test_3430_a_raw_json_mapping_annotation_is_found(tmp_path: Path, text: str) -> None:
    """#3430: a raw JSON mapping as a parameter or return annotation, at any depth of the
    annotation or of the module, through a string or an alias, is found"""
    root = tree(
        tmp_path, {"domain/item.py": text, "domain/shapes.py": "from typing import Any\ntype Node = dict[str, Any]\n"}
    )
    assert {name for module, name in raw_nodes(root) if module == "shipmill.domain.item"} in ({"f"}, {"g.f"}, {"C.f"})


@pytest.mark.parametrize(
    "text",
    [
        "def f(x: dict[str, int]) -> list[str]: ...\n",
        "from typing import Any\ndef f(x: dict[int, Any]) -> None: ...\n",
        "def f(x: dict[str, str | None]) -> None: ...\n",
        "from typing import Any\ndef f(x: Any) -> None: ...\n",
        "from typing import Any\nclass C:\n    x: dict[str, Any]\n",
        "from typing import Any\ndef f(x: int) -> int:\n    y: dict[str, Any] = {}\n    return x\n",
    ],
)
def test_3430_a_typed_annotation_is_none(tmp_path: Path, text: str) -> None:
    """#3430: a mapping with typed values, a key other than `str`, a bare `Any`, a field or a local
    variable's annotation is no raw node: the rule reads a function's parameters and return"""
    root = tree(tmp_path, {"domain/item.py": text})
    assert raw_nodes(root) == set()


def test_3430_the_list_only_shrinks(tmp_path: Path) -> None:
    """#3430: a function found but not listed fails, an entry no longer found fails, and a list
    that matches passes"""
    root = tree(tmp_path, {"domain/item.py": "from typing import Any\ndef f(x: dict[str, Any]) -> None: ...\n"})
    assert drift(root, frozenset()) == [
        "shipmill.domain.item.f reads or gives a raw JSON mapping, and RAW_NODES doesn't list it"
    ]
    assert drift(root, frozenset({("shipmill.domain.item", "f")})) == []
    assert drift(root, frozenset({("shipmill.domain.item", "f"), ("shipmill.domain.item", "gone")})) == [
        "RAW_NODES entry (shipmill.domain.item, gone) reads no raw JSON mapping"
    ]
