"""S-160-21 (#2960): an AST check over the deterministic readers. No regex spec 160 section 4
retires is defined in them, and every read of a comment's or a body's `body` flows only into the
marker codec (`marker_text.parse` and the per-kind readers built on it), or into a reader the
spec keeps by name, each with its reason (KEPT), so no new one comes in unseen"""

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"

# The deterministic readers S-160-21 names. pr_gate.py, intake.py and retro.py are read whole:
# their state functions, plan state and counts are most of each, and a read outside them that
# the check finds is listed in KEPT with why it stays
READERS = (
    "state/triage.py",
    # spec 169: the triage read's rules and facts, moved out of it into domain/ and forge/
    "domain/items/triage_text.py",
    "domain/items/closed_rules.py",
    "domain/items/triage_context.py",
    "domain/items/triage_patch.py",
    "domain/items/triage_rows.py",
    "forge/triage_facts.py",
    "forge/item_facts.py",  # #3113: the triage read's item codec, moved out of it (into forge/, spec 166)
    "domain/items/item_rules.py",  # #3114: the triage read's rules, moved out of it (into domain/, spec 169)
    "domain/items/item_text.py",  # spec 169: what those rules read of an item's text, moved out of forge/item_facts.py
    "model.py",
    "domain/items/item.py",  # spec 166: the model's facts, changes and rules lifted into domain/, read as model was
    "domain/items/change.py",
    "domain/items/state.py",
    "ops/item_answer.py",  # spec 169: `items show`'s answer, moved out of items_show.py
    "commands/items_show.py",
    "commands/item_read.py",  # spec 173: the item read commands share, moved out of it
    "domain/gate/listing.py",  # spec 173: the listing and a tick's items, moved out of walk.py
    "domain/gate/tick_items.py",
    "reconcile/walk.py",  # spec 173: the walk and its rules of a hand, moved out of it
    "domain/gate/hands.py",
    "commands/gate.py",  # spec 173: the tick, moved out of gate.py
    "domain/gate/session_launch.py",  # spec 173: a session's start, moved out of it
    "domain/gate/prompt.py",
    "domain/gate/launch_preflight.py",
    "host/claude_session.py",
    "store/live_sessions.py",
    "domain/gate/incident.py",
    "commands/script_pr__gate.py",
    "domain/items/allowed_files.py",  # spec 171 slice 5: the plan, allowed files and closing readers
    "domain/items/pull_plan.py",
    "domain/items/pull_text.py",
    "ops/gate_closing.py",
    "ops/gate_files.py",
    "ops/gate_plan.py",
    "ops/gate_specs.py",
    "ops/gate_thread.py",
    "domain/items/intake_text.py",  # spec 169: the intake read's rules, moved out of state/intake.py into domain
    "domain/items/intake_answers.py",
    "domain/items/intake_rows.py",
    "domain/items/plan_answers.py",
    "domain/items/plan_rows.py",
    "domain/items/project_rows.py",
    "domain/items/goal_state_rows.py",
    "forge/intake_runs.py",
    "forge/intake_reads.py",
    "forge/plan_filing.py",
    "forge/plan_reads.py",
    "forge/project_reads.py",
    "forge/product_counts.py",
    "forge/goal_reads.py",
    "domain/release/veto.py",
    "scripts/retro.py",
    "domain/measures/thread_answers.py",  # spec 169: the retro's counts and reads, moved out of it
    "domain/measures/goal_work.py",
    "domain/measures/decision_tally.py",
    "domain/measures/review_tally.py",
    "commands/_script_retro/review_findings.py",  # spec 169, slice 14: the retro's findings and rule
    "commands/_script_retro/proposals.py",  # proposals, moved out of it into its helper (D-226 (3))
    "domain/marks/rule_proposal.py",
)

# Spec 160 section 4's "Retired from them" lists: the regexes (and the string patterns beside
# them) no reader defines. TITLE_CLOSER stays, pr_gate.py's read of the title as the squash
# commit it becomes (D-79, D-96), so it is not here
RETIRED = frozenset(
    {
        "HOLD",
        "SENTENCE",
        "UPSTREAM",
        "SAME_REPO",
        "DEPENDS",
        "DEPENDENCY",
        "STRICT_DEPENDS",
        "PLACEHOLDER",
        "REVISIT_LINE",
        "REVISIT_PATHS",
        "CHECK",
        "CHECK_SECTION",
        "CHECK_HEADING",
        "HANDOFF_CHECK",
        "VERDICT_WORD",
        "VERDICT_SERVES",
        "PLAN_VERDICT",
        "WONT_FIX_HITS",
        "GROUPED_INTO",
        "KEPT_LINE",
        "VETO",
        "MENTION",
        "DECISION_BY",
        "NOTE_BY",
        "NOTE_CHOICE",
        "NOTE_UNTIL",
        "ZONE_WITH_ANSWER",
        "CHECK_AFTER_LINE",
        "LINE_CLOSER",
        "LINE_PART_OF",
        "TITLE_PART_OF",
        "PART_OF",
        "SPEC_FOR",
        "_SPEC_FOR",
        "_REPAIRS",
        "BUILDS",
        "SPEC_FILE",
        "ACCEPT_WORD",
        "DECLINE",
        "RELAYED_DECLINE",
        "HOLD_DATE",
        "ANSWER_BY",
        "PROPOSE",
        "GOAL_CHECK",
        "APPROVAL_ASK",
        "_VERDICT_GOALS",
    }
)

# Retired names a reader still defines, each with why (none may be added without a reason)
STILL_DEFINED = {
    ("domain/grammar.py", "SPEC_FILE"): "spec 160 section 4 keeps spec_files (#2983)",
}

# The codec: the modules that read a text as its marker pairs alone, each through marker_text
# (spec 160 section 1), so a body handed to one is read as markers. question_family also holds
# the legacy relay header a write guard refuses, so only its marker readers count
CODEC_MODULES = frozenset(
    {
        "marker_text",
        "codec",  # spec 166 (M-3): domain.marks.codec, the codec marker_text re-exports
        "agent_marker",
        "verdicts",
        "item_marks",
        "thread_marks",
        "plan_marks",
        "command_marks",
        "review_marks",
        "config_marks",
        "release_marks",
        "intake_marks",  # spec 169: its two intake kinds, read in domain
        "pool_marks",
        "readings",
    }
)
QUESTION_FAMILY_CODEC = frozenset(
    {"question", "is_question", "is_decided", "decided", "relay", "is_relay", "recheck", "zone", "head", "note"}
    | {"withdrawn", "stated_answer"}
)
# Builtins that read no word of a text: its type, its length, its truth (a class, a record built
# from it, carries it whole, as below)
NO_WORD = frozenset({"isinstance", "len", "bool", "id", "any", "all"})
# The agent marker on a line of its own (spec 050, D-62), the check the codec makes of a signed text
AGENT_LINE = frozenset(
    {("triage", "by_agent"), ("item_facts", "by_agent"), ("item_text", "by_agent"), ("retro", "by_agent")}
    | {("thread_answers", "by_agent")}
)
# A value carried whole into a record, a container or a function's result is read where it's taken
# out, by the `.body` and the names the check follows there
CARRIED = (
    ast.Tuple,
    ast.List,
    ast.Set,
    ast.Dict,
    ast.Starred,
    ast.Yield,
    ast.FormattedValue,
    ast.JoinedStr,
)
# Builtins whose result is the text, or the texts, they are handed
SAME = frozenset({"str", "list", "tuple", "next", "reversed", "sorted", "iter"})
# A method that stores a value whole in a container
STORES = frozenset({"append", "add", "extend", "update", "setdefault", "fromkeys", "insert"})
# The packages of domain's areas (spec 170), whose names a reader imports as modules
AREA_PACKAGES = tuple(f"shipmill.domain.{area}" for area in ("marks", "items", "gate", "measures", "release"))
# How the readers name one another: pr_gate.py loads the triage and retro scripts as modules
LOADERS = {"triage_state": "triage", "retro": "retro"}
ALIASES = {"ts": "triage", "rt": "retro", "triage": "triage", "intake": "intake", "PG": "pr_gate"}

# The readers spec 160 section 4 keeps over a text, by (module, function), with why. A read
# passes when it flows into one of them, or stands in one
KEPT = {
    ("domain/items/allowed_files.py", "files_lines"): "a verdict's `Files:` line (D-177), kept as text (#2983)",
    (
        "domain/items/allowed_files.py",
        "allowing_line",
    ): "the `Files:` comment's first line (D-177), kept as text (#2983)",
    ("domain/items/pull_plan.py", "plan_problems"): "a pull request's `## Plan` (spec 024), kept as text (#2983)",
    (
        "domain/items/pull_plan.py",
        "plan_serves",
    ): "a pull request's `Serves:` line (spec 024), kept as text (#2983)",
    (
        "domain/measures/goal_work.py",
        "plan_serves",
    ): "a pull request's `Serves:` line (spec 024), kept as text (#2983)",
    (
        "domain/items/plan_rows.py",
        "plan_serves",
    ): "a pull request's `Serves:` line (spec 024), kept as text (#2983)",
    ("domain/gate/incident.py", "is_revert"): "a revert's `Reverts #N` line, kept as text (#2983)",
    ("domain/measures/decision_tally.py", "reverted"): "a revert's `Reverts #N` line, kept as text (#2983)",
    ("domain/items/triage_text.py", "spec_files"): "the spec paths a body names (spec_files), kept as text (#2983)",
    ("domain/items/plan_rows.py", "dropped_items"): "a dropped Work item's words, read as their writer reads them",
    # plan_rule.Answer.body is the line plan_rule renders from a relay's or reading's keys, no text
    # on GitHub
    ("domain/items/plan_answers.py", "read_hold"): "an answer's rendered line, made from its keys",
    ("domain/items/plan_answers.py", "held_row"): "an answer's rendered line, made from its keys",
    (
        "domain/items/item_rules.py",
        "comment_turn",
    ): "its own question's `Asked for:` lines (D-182), of a trusted author",
    ("domain/items/item_text.py", "text_asks"): "its own question's `Asked for:` lines (S-160-18), as above",
    # shipmill's own words, read only where D-62 says shipmill wrote them: the pair on a signed text
    # (the codec's check) and the App as author where a --bot-login names it (spec 160 section 4)
    (
        "domain/items/intake_answers.py",
        "option_texts",
    ): "its own question's options, a question is_question finds by the App",
    (
        "domain/items/project_rows.py",
        "cleanup_note",
    ): "its own check issue's `## Cleanup`, through cleanup_of's App check",
    (
        "domain/items/plan_answers.py",
        "still_missing",
    ): "its own outcome's `Still missing:`, found by the App",
    # the retro's review report shows a review's words under its author's login and decides no state
    (
        "commands/_script_retro/review_findings.py",
        "cleaned",
    ): "a review's words shown in the retro's report, deciding no state",
    # spec 158 section 11: a write's text goes to the codec the cache hands in (Cache.extract,
    # item_facts.text_marks), as model may not import item_facts
    # (spec 166: lifted from model.py into domain/items/change.py)
    ("domain/items/change.py", "apply_change"): "a written comment's body, read by the codec handed in as extract",
    ("domain/items/change.py", "created_facts"): "a filed issue's body, read by the codec handed in as extract",
}


@dataclass(frozen=True)
class Read:
    """A read of a text's `body` the check can't follow into the codec"""

    module: str
    line: int
    function: str
    into: str

    def __str__(self) -> str:
        return f"{self.module}:{self.line} in {self.function}: body flows into {self.into}"


class Module:
    """One module's tree: its parents, its functions, and what its imported names are"""

    def __init__(self, name: str, source: str) -> None:
        self.name = name
        self.tree = ast.parse(source)
        self.parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(self.tree):
            for child in ast.iter_child_nodes(node):
                self.parents[child] = node
        self.functions = {n.name: n for n in self.tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}
        for n in ast.walk(self.tree):  # a function nested in another, by its name unless a top one has it
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef):
                self.functions.setdefault(n.name, n)
        self.modules: dict[str, str] = {}  # a local name for a shipmill module
        self.names: dict[str, tuple[str, str]] = {}  # a local name for a function of a shipmill module
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                for alias in node.names:
                    local = alias.asname or alias.name
                    if node.module in ("shipmill", "shipmill.domain", "shipmill.ops", *AREA_PACKAGES):
                        self.modules[local] = alias.name
                    elif node.module.startswith("shipmill."):
                        self.names[local] = (node.module.rsplit(".", 1)[1], alias.name)

    def enclosing(self, node: ast.AST) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
        """The function a node stands in, the innermost; None at module level"""
        at: ast.AST | None = node
        while at is not None:
            at = self.parents.get(at)
            if isinstance(at, ast.FunctionDef | ast.AsyncFunctionDef):
                return at
        return None

    def top(self, node: ast.AST) -> str:
        """The name of the module-level function a node stands in, or <module>"""
        found = None
        at: ast.AST | None = node
        while at is not None:
            if isinstance(at, ast.FunctionDef | ast.AsyncFunctionDef):
                found = at
            at = self.parents.get(at)
        return "<module>" if found is None else found.name


def body_reads(tree: ast.AST) -> Iterator[ast.expr]:
    """Each `.get("body")`, `["body"]`, `.body` and `getattr(x, "body")` read in a tree"""
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and node.slice.value == "body":
            if isinstance(node.ctx, ast.Load):
                yield node
        elif (
            (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == "body"
            )
            or isinstance(node, ast.Attribute)
            and node.attr == "body"
            and isinstance(node.ctx, ast.Load)
            or (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "getattr"
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value == "body"
            )
        ):
            yield node


def callee(module: Module, func: ast.expr) -> tuple[str, str] | None:
    """A call's (module, function): the module's short name, "" for the module itself, builtins
    for a bare name it doesn't define; None for a call the check can't name"""
    if isinstance(func, ast.Name):
        if func.id in module.functions:
            return "", func.id
        if func.id in module.names:
            return module.names[func.id]
        return "builtins", func.id
    if not isinstance(func, ast.Attribute):
        return None
    owner = func.value
    if isinstance(owner, ast.Call) and isinstance(owner.func, ast.Name) and owner.func.id in LOADERS:
        return LOADERS[owner.func.id], func.attr  # pr_gate.py's triage_state().by_agent
    if isinstance(owner, ast.Name):
        if owner.id in module.modules:
            return module.modules[owner.id], func.attr
        if owner.id in ALIASES:
            return ALIASES[owner.id], func.attr
    return None


def harmless(target: tuple[str, str]) -> bool:
    """Whether a call reads its text as markers alone, or reads no word of it"""
    owner, name = target
    if owner in CODEC_MODULES:
        return True
    if owner == "question_family":
        return name in QUESTION_FAMILY_CODEC
    if owner == "builtins":
        return name in NO_WORD or name[:1].isupper()
    return (owner, name) in AGENT_LINE


def words(node: ast.Compare) -> bool:
    """Whether a comparison tests a text against words: a non-empty string constant beside it"""
    return any(
        isinstance(side, ast.Constant) and isinstance(side.value, str) and side.value
        for side in (node.left, *node.comparators)
    )


class Check:
    """S-160-21 (b) over the readers: each body read followed to where it goes"""

    def __init__(self, modules: dict[str, Module]) -> None:
        self.modules = modules  # by short name, as callee names them
        # a function's parameter (its index; -1 for what it returns): where the text goes, None for
        # only the codec
        self.into: dict[tuple[str, str, int], str | None] = {}
        self.calls: dict[tuple[str, str], list[tuple[Module, ast.Call]]] = {}
        for found in modules.values():  # each call of a reader's function, by (module, function)
            for call in ast.walk(found.tree):
                if isinstance(call, ast.Call) and (target := callee(found, call.func)) is not None:
                    owner = Path(found.name).stem if target[0] == "" else target[0]
                    self.calls.setdefault((owner, target[1]), []).append((found, call))

    def flows(self, module: Module, node: ast.AST, seen: frozenset[tuple[str, str, int]]) -> str | None:
        """Where a text value goes that isn't the codec, or None when it goes only there"""
        at, parent = node, module.parents[node]
        # a fallback (`x or ""`), a choice, str(), a list of texts and one taken from it keep the
        # value the same text
        while (
            isinstance(parent, ast.BoolOp)
            or (isinstance(parent, ast.IfExp) and at is not parent.test)
            or (isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name) and parent.func.id in SAME)
            or (isinstance(parent, ast.ListComp | ast.GeneratorExp) and at is parent.elt)
            or (isinstance(parent, ast.Subscript) and at is parent.value)
        ):
            at, parent = parent, module.parents[parent]
        if isinstance(parent, ast.keyword):
            at, parent = parent, module.parents[parent]
        tested = isinstance(parent, ast.If | ast.While | ast.IfExp | ast.Assert | ast.UnaryOp | ast.comprehension)
        if tested and (not isinstance(parent, ast.comprehension) or at is not parent.iter):
            return None  # whether there is a text, never what it says
        if isinstance(parent, ast.Compare):
            return "a comparison with words" if words(parent) else None
        if isinstance(parent, ast.Return):
            return self.returned(module, parent, seen)
        if isinstance(parent, CARRIED) or (isinstance(parent, ast.Subscript) and at is parent.slice):
            return None  # carried whole: read where it's taken out, as `.body` or a name
        if isinstance(parent, ast.Call) and at is not parent.func:
            if isinstance(parent.func, ast.Attribute) and parent.func.attr in STORES:
                return None
            target = callee(module, parent.func)
            if target is None:
                return ast.unparse(parent.func)
            if harmless((Path(module.name).stem, target[1]) if target[0] == "" else target):
                return None
            owner = module if target[0] == "" else self.modules.get(target[0])
            if owner is None or target[1] not in owner.functions:
                return ".".join(t for t in target if t)
            return self.into_call(owner, target[1], parent, at, seen)
        if isinstance(parent, ast.Assign | ast.AnnAssign | ast.NamedExpr):
            targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
            if len(targets) == 1 and isinstance(targets[0], ast.Name):
                return self.into_name(module, targets[0].id, module.enclosing(parent) or module.tree, seen)
        if isinstance(parent, ast.Attribute):
            # a text's own method reads its words; another attribute is a record's, read by name
            return f".{parent.attr}" if hasattr(str, parent.attr) else None
        return type(parent).__name__

    def into_name(self, module: Module, name: str, scope: ast.AST, seen: frozenset[tuple[str, str, int]]) -> str | None:
        """Where a name holding a text goes, every load of it in its scope"""
        for node in ast.walk(scope):
            if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load):
                found = self.flows(module, node, seen)
                if found is not None:
                    return found
        return None

    def into_call(
        self, module: Module, name: str, call: ast.Call, arg: ast.AST, seen: frozenset[tuple[str, str, int]]
    ) -> str | None:
        """Where a text handed to a reader's function goes, followed into its parameter"""
        function = module.functions[name]
        params = [*function.args.posonlyargs, *function.args.args]
        if isinstance(arg, ast.keyword):
            index = next((i for i, p in enumerate(params) if p.arg == arg.arg), None)
        else:
            index = call.args.index(arg) if arg in call.args else None
        if index is None or index >= len(params):
            return name
        typed = params[index].annotation
        if typed is not None and "str" not in ast.unparse(typed):
            return None  # a parameter typed as no text: what it is handed is a record, read by name
        key = (module.name, name, index)
        if key in seen:
            return None
        if key not in self.into:
            found = self.into_name(module, params[index].arg, function, seen | {key})
            self.into[key] = None if found is None else f"{module.name}:{name} -> {found}"
        return self.into[key]

    def returned(self, module: Module, at: ast.Return, seen: frozenset[tuple[str, str, int]]) -> str | None:
        """Where a text a function returns goes: followed out of each call of it in the readers"""
        function = module.enclosing(at)
        if function is None:
            return None
        key = (module.name, function.name, -1)
        if key in seen:
            return None
        if key not in self.into:
            self.into[key] = None
            for caller, call in self.calls.get((Path(module.name).stem, function.name), []):
                found = self.flows(caller, call, seen | {key})
                if found is not None:
                    self.into[key] = f"{module.name}:{function.name} returns -> {found}"
                    break
        return self.into[key]

    def reads(self, module: Module) -> Iterator[Read]:
        for node in body_reads(module.tree):
            into = self.flows(module, node, frozenset())
            if into is not None:
                yield Read(module.name, node.lineno, module.top(node), into)


def retired_defined(module: Module) -> list[str]:
    """S-160-21 (a): each module-level name section 4 retires that the module defines"""
    found = []
    for node in module.tree.body:
        targets = (
            node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        )
        found += [t.id for t in targets if isinstance(t, ast.Name) and t.id in RETIRED]
    return found


def loaded(name: str) -> Module:
    return Module(name, (SRC / name).read_text(encoding="utf-8"))


def links(read: Read) -> set[tuple[str, str]]:
    """The functions a read stands in and flows through, by (module, function)"""
    found = {(read.module, read.function)}
    for link in read.into.split(" -> ")[:-1]:
        module, _, function = link.split(" ", 1)[0].partition(":")
        found.add((module, function))
    return found


def excused(read: Read) -> bool:
    """Whether a read stands in, or flows through, a function KEPT names"""
    return bool(links(read) & KEPT.keys())


def findings() -> list[Read]:
    """Every read of the readers the check can't follow into the codec, but those it excuses"""
    modules = {Path(name).stem: loaded(name) for name in READERS}
    check = Check(modules)
    return [r for m in modules.values() for r in check.reads(m) if not excused(r)]


def test_s160_21_no_reader_defines_a_retired_regex() -> None:
    found = [
        f"{name}: {retired}"
        for name in READERS
        for retired in retired_defined(loaded(name))
        if (name, retired) not in STILL_DEFINED
    ]
    assert found == []


def test_s160_21_every_body_read_flows_only_into_the_codec() -> None:
    assert [str(r) for r in findings()] == []


def test_s160_21_what_stays_is_still_there() -> None:
    """The kept readers and names exist, so the lists can't outlive what they excuse"""
    for module, name in KEPT:
        assert name in loaded(module).functions, (module, name)
    for module, name in STILL_DEFINED:
        assert name in {
            t.id
            for n in loaded(module).tree.body
            if isinstance(n, ast.Assign)
            for t in n.targets
            if isinstance(t, ast.Name)
        }, (module, name)


PLANTED = """
import re
from shipmill import marker_text, verdicts as verdict_marks

DEPENDS = re.compile(r"^depends on (.*)$")


def holds(issue):
    return [m for c in issue["comments"]["nodes"] for m in DEPENDS.findall(c["body"])]


def verdict(comment):
    return verdict_marks.read(comment["body"], "o/r")


def quoted(comment):
    text = comment.get("body") or ""
    return marker_text.parse(text, "o/r") if text.startswith("<!--") else None


def helper(text):
    return marker_text.parse(text, "o/r")


def through(comment):
    return helper(str(comment.get("body") or ""))


def lines(text):
    return text.splitlines()


def approved(comment):
    return comment["body"] == "approve" or bool(lines(comment["body"]))


def carried(comment):
    return {"body": comment["body"]} if comment.get("body") else None


def first(comment):
    return getattr(comment, "body").partition("\\n")[0]


def text_of(comment):
    return comment["body"]


def words_of(comment):
    return text_of(comment).split()
"""


def test_s160_21_a_planted_violation_is_caught() -> None:
    planted = Module("planted.py", PLANTED)
    assert retired_defined(planted) == ["DEPENDS"]
    found = [(r.function, r.into) for r in Check({"planted": planted}).reads(planted)]
    assert ("holds", "DEPENDS.findall") in found  # a regex over a comment's prose
    assert any(function == "quoted" and "startswith" in into for function, into in found)  # a word test on it
    assert ("approved", "a comparison with words") in found  # a test of its words
    assert ("approved", "planted.py:lines -> .splitlines") in found  # a read in a function it is handed to
    assert ("first", ".partition") in found  # a getattr read
    assert ("text_of", "planted.py:text_of returns -> .split") in found  # read where it is returned to
    # the codec and carrying pass
    assert {function for function, _ in found} == {"holds", "quoted", "approved", "first", "text_of"}
