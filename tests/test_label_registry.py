"""Spec 128: the label registry"""

import ast
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill.label_registry import (
    DESCRIPTION_LIMIT,
    NOBODY,
    REGISTRY,
    Color,
    ConfigKey,
    Description,
    Label,
    Prefix,
    Registry,
    Wanted,
    Writer,
    WriterKind,
)
from shipmill.model import LabelName

from . import source_tree

# The spec's survey table ("What is on main today"): each row's names, prefixes and config keys
SURVEY_NAMES = (
    "postponed",
    "blocked",
    "shipmill-hold",
    "release-blocker",
    "needs-decision",
    "decided",
    "human",
    "upstream",
    "shipmill-upgrade",
    "shipmill-upgrade-later",
    "shipmill-direction",
    "shipmill-proposal",
    "shipmill-permission",
    "shipmill-ready",
    "expedite",
    "fixed-date",
    "opportunity",
    "planned",
    "goal-plan",
    "goal-proposal",
    "goal-review",
    "project",
    "focus",
    "held",
    "rule-proposal",
    "incident",
    "land-queued",
    "revert",
    "bug",
    "duplicate",
    "roadmap",
    "milestone-proposal",
)
SURVEY_PREFIXES = ("role:",)
# The survey's state label prefixes, dropped in #2395: spec 131 leaves no record of them
DROPPED_PREFIXES = ("holder:", "step:", "zone:")
SURVEY_KEYS = {
    ("gates", "blocker_label"): "release-blocker",
    ("operate", "incident_label"): "incident",
    ("land.window", "queued_label"): "land-queued",
    ("land.window", "labels"): None,
    ("land.window", "bypass_labels"): None,
}
EXAMPLES = ("rollout:high", "full-ci")
# Landed on main after the survey: spec 126's build created and writes text-wait and leaves it
# to spec 128's build to add to the registry (docs/specs/126-native-waits.md)
LATER_NAMES = ("text-wait", "shipmill-pool-review")  # and spec 145's record issue


def survey_records() -> list[Label]:
    return [
        *(REGISTRY.by_name(name) for name in SURVEY_NAMES + LATER_NAMES),
        *(REGISTRY.by_prefix(prefix) for prefix in SURVEY_PREFIXES),
        *(REGISTRY.by_key(section, key) for section, key in SURVEY_KEYS),
        *(REGISTRY.by_name(name) for name in EXAMPLES),
    ]


def test_s128_1_every_survey_row_and_example_has_a_full_record() -> None:
    for label in survey_records():
        assert label.meaning.strip(), label.identity
        assert isinstance(label.writer, Writer)
        assert label.readers and all(reader.strip() for reader in label.readers), label.identity
        assert isinstance(label.public, bool)
        assert isinstance(label.color, Color)
        assert 0 < len(label.description.value) <= DESCRIPTION_LIMIT, label.identity
        assert all(len(former.value) <= DESCRIPTION_LIMIT for former in label.former)
    # every record in the registry is a survey row or an example, and nothing more
    assert len(REGISTRY) == len({id(label) for label in survey_records()})


def test_s128_1_config_keys_keep_their_defaults() -> None:
    for (section, key), default in SURVEY_KEYS.items():
        identity = REGISTRY.by_key(section, key).identity
        assert isinstance(identity, ConfigKey)
        assert (identity.default.value if identity.default else None) == default


def test_s128_1_examples_are_marked_and_never_wanted() -> None:
    for name in EXAMPLES:
        label = REGISTRY.by_name(name)
        assert label.example and label.wanted is Wanted.NEVER
    assert not any(label.example for label in REGISTRY if str(label.identity) not in EXAMPLES)


def test_s128_1_where_writers_disagree_the_spec_picks_the_description() -> None:
    revert = REGISTRY.by_name("revert")
    assert revert.description.value == "Backs out merges that turned the default branch red (spec 079)"
    assert Description("Backs out the merge that turned the default branch red") in revert.former
    assert REGISTRY.by_name("shipmill-proposal").description.value == (
        "Opened by shipmill: a release or deploy waiting for a person"
    )
    assert REGISTRY.by_prefix("role:").description.value == "A step for the {name} role: its people do it"
    assert REGISTRY.by_name("human").writer == NOBODY
    assert REGISTRY.by_name("human").wanted is Wanted.AGENTS  # legacy, still created (S-017-21)
    assert all(label.deprecated is None for label in REGISTRY)  # spec 126 deprecates blocked later


def test_s128_10_the_registry_holds_every_name_on_main_before_the_build() -> None:
    missing = [name for name in SURVEY_NAMES + LATER_NAMES if REGISTRY.covering(name) is None]
    missing += [prefix for prefix in SURVEY_PREFIXES if REGISTRY.covering(prefix + "x") is None]
    assert missing == []
    assert REGISTRY.covering("role:maintainer") is REGISTRY.by_prefix("role:")
    assert [prefix for prefix in DROPPED_PREFIXES if REGISTRY.covering(prefix + "x") is not None] == []
    assert REGISTRY.covering("Release-Blocker") is REGISTRY.by_key("gates", "blocker_label")
    assert REGISTRY.covering("Role:Maintainer") is REGISTRY.by_prefix("role:")  # GitHub ignores case


def test_lookups_refuse_what_no_record_holds() -> None:
    assert REGISTRY.covering("no-such-label") is None
    assert REGISTRY.covering("role:") is None  # a prefix alone names no label
    with pytest.raises(KeyError):
        REGISTRY.by_name("no-such-label")
    with pytest.raises(KeyError):
        REGISTRY.by_prefix("nope:")
    with pytest.raises(KeyError):
        REGISTRY.by_key("gates", "nope")


@pytest.mark.parametrize("value", ["", "B60205", "b6020", "#b60205", "zzzzzz"])
def test_a_color_is_six_lowercase_hex_digits(value: str) -> None:
    with pytest.raises(ValueError, match="no label color"):
        Color(value)


def test_a_description_fits_github_limit() -> None:
    assert Description("x" * DESCRIPTION_LIMIT)
    with pytest.raises(ValueError, match="no label description"):
        Description("x" * (DESCRIPTION_LIMIT + 1))
    with pytest.raises(ValueError, match="no label description"):
        Description(" padded")


def test_names_prefixes_and_keys_are_validated() -> None:
    with pytest.raises(ValueError, match="no label name"):
        label("x" * 51)  # S-151-3: the limit is the record's, not the model's name
    with pytest.raises(ValueError, match="no label prefix"):
        Prefix("role")
    with pytest.raises(ValueError, match="no config key"):
        ConfigKey("Gates", "blocker_label", None)
    with pytest.raises(ValueError, match="names no writer"):
        Writer(frozenset(), ("moves.py",))


def label(name: str, *, wanted: Wanted = Wanted.ALWAYS, example: bool = False) -> Label:
    return Label(
        LabelName(name),
        "A test label.",
        Writer(frozenset({WriterKind.PERSON}), ()),
        ("test",),
        public=False,
        color=Color("ededed"),
        description=Description("A test label"),
        wanted=wanted,
        example=example,
    )


def test_two_records_never_claim_one_name() -> None:
    with pytest.raises(ValueError, match="two records"):
        Registry((label("same"), label("Same")))
    default = Label(
        ConfigKey("gates", "blocker_label", LabelName("same")),
        "A test label.",
        Writer(frozenset({WriterKind.PERSON}), ()),
        ("test",),
        public=False,
        color=Color("ededed"),
        description=Description("A test label"),
        wanted=Wanted.ALWAYS,
    )
    with pytest.raises(ValueError, match="two records"):
        Registry((label("same"), default))
    group = Label(
        Prefix("Role:"),
        "A test label.",
        Writer(frozenset({WriterKind.PERSON}), ()),
        ("test",),
        public=False,
        color=Color("ededed"),
        description=Description("A test label"),
        wanted=Wanted.ALWAYS,
    )
    with pytest.raises(ValueError, match="two records"):
        Registry((group, REGISTRY.by_prefix("role:")))


def test_an_example_is_never_wanted() -> None:
    with pytest.raises(ValueError, match="never wanted"):
        label("full-ci", example=True)
    assert label("full-ci", wanted=Wanted.NEVER, example=True).example


# -- S-128-5: every label name in the code and the prose has a record ----------------------------
# The spec's "Every name in the code and the prose is in it": in Python, the `*_LABEL` and
# `*_LABELS` constants, a name after `--label`, `--add-label` or `--remove-label`, a `label:`
# search qualifier and a name in a GraphQL `labels: [...]` filter; in prose, a code span next to
# the word label, labels, labelled or labeled, or a list of spans right before it. The reading
# stays strict, so a command, a flag, a config key or a placeholder in a span is never taken for a
# name. Its limits: a list of spans after the word reads only the first ("labels `a` and `b`"),
# and in a string spanning several lines an escaped `\n` moves the reported line down, up to the
# string's last line.

ROOT = Path(__file__).resolve().parents[1]
CONSTANT = re.compile(r"(?:[A-Z0-9_]*_)?LABELS?")
COLLECTIONS = ("frozenset", "set", "tuple", "list")
# constants named like a label's that hold no label name, each with what it holds
NOT_LABELS = {
    ("src/shipmill/policy/sandbox.py", "_LABEL"): "a pattern of a DNS name's label",
    ("src/shipmill/forge/change_check.py", "LABELS"): "the GraphQL selection of an item's labels",
}
FLAGS = ("--label", "--add-label", "--remove-label")
# a gh command in a string, `gh issue edit 5 --add-label needs-decision`; a flag a help or error
# text mentions passes no name. `"--label", "x"` in an argument list is read item by item
COMMAND = re.compile(r"\bgh\s")
# a quoted value, `--add-label 'stale'`, is read inside its quotes
FLAG = re.compile(
    r"""--(?:add-|remove-)?label(?:=|[ ]+)"""
    r"""(?:(?P<quote>\\?["'])(?P<quoted>[^"'\\\n]+)(?P=quote)|(?P<names>[^\s"'`\\)\]]+))"""
)
# `label:needs-decision`, `-label:postponed`, `label:"needs decision"`, `label:a,b`
QUALIFIER = re.compile(r"""(?<![\w-])-?label:(?P<names>\\?"[^"\\]+\\?"|[^\s"'`\\)\]]+)""")
# a GraphQL filter, `labels: ["needs-decision"]`, its names quoted (escaped inside a Python string)
GRAPHQL = re.compile(r"""labels:\s*\[(?P<names>[^\]]*)\]""")
GRAPHQL_NAME = re.compile(r"""\\?"([^"\\]+)\\?\"""")
WORD = r"(?i:label|labels|labelled|labeled)"
# before the word, a list of spans, "the `stale`, `frozen` and `later` labels", is read whole
SPAN = r"`[^`\n]+`"
SPAN_BEFORE = re.compile(rf"(?P<spans>(?:{SPAN}(?:,\s+(?:and\s+|or\s+)?|\s+(?:and|or)\s+))*{SPAN})\s+{WORD}\b")
SPAN_IN = re.compile(r"`(?P<span>[^`\n]+)`")
SPAN_AFTER = re.compile(rf"(?<![\w-]){WORD}\s+`(?P<span>[^`\n]+)`")
FENCE = re.compile(r"^\s*(```|~~~)")
# `<name>`, `{label}`, `$LABEL`, `%s`: a placeholder stands for a name, it is none
PLACEHOLDER = re.compile(r"<[^>]*>|\{[^}]*\}|\$\{?\w+\}?|%s")
# a config key or an identifier (`queued_label`, `bypass_labels`) names no label
IDENTIFIER = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+")


@dataclass(frozen=True)
class Named:
    """A label name a file holds, with its line"""

    path: str
    line: int
    name: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.name!r}"


def label_name(raw: str) -> str | None:
    """The name a raw value stands for, its placeholders filled; None for one that is only a
    placeholder (`{label}`), so no name"""
    raw = raw.strip().strip("\"'").rstrip(".,;")
    if not PLACEHOLDER.search(raw):
        return raw or None
    fixed = PLACEHOLDER.sub("", raw)
    return PLACEHOLDER.sub("x", raw) if re.search(r"[A-Za-z0-9]", fixed) else None


def split(names: str) -> list[str]:
    """A flag's or a qualifier's value: one name, or several separated by commas"""
    if names.startswith(('"', '\\"')):
        return [names.replace('\\"', "").strip('"')]
    return [part for part in names.split(",") if part]


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def literals(node: ast.expr, values: dict[str, ast.expr], seen: frozenset[str] = frozenset()) -> list[ast.Constant]:
    """The string literals a constant's value holds as names: a string, the items of a tuple,
    list, set or frozenset, a dict's keys, another module-level name's value. A registry lookup
    or another module's constant holds no literal here"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node]
    if isinstance(node, ast.Tuple | ast.List | ast.Set):
        return [s for item in node.elts for s in literals(item, values, seen)]
    if isinstance(node, ast.Dict):
        return [s for key in node.keys if key is not None for s in literals(key, values, seen)]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in COLLECTIONS:
        return [s for arg in node.args for s in literals(arg, values, seen)]
    if isinstance(node, ast.Name) and node.id in values and node.id not in seen:
        return literals(values[node.id], values, seen | {node.id})
    return []


def names_in_code(path: str, text: str | ast.Module) -> list[Named]:
    """Every label name a Python file holds: its module-level label constants, and the names
    after a label flag, in a `label:` qualifier or in a GraphQL `labels: [...]` filter. text is
    the file's text, or its tree as `source_tree` parsed it"""
    tree = text if isinstance(text, ast.Module) else ast.parse(text)
    values: dict[str, ast.expr] = {}
    targets: list[tuple[str, ast.expr]] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            names, value = [node.target.id], node.value
        else:
            continue
        values.update(dict.fromkeys(names, value))
        targets += [(n, value) for n in names if CONSTANT.fullmatch(n) and (path, n) not in NOT_LABELS]
    found = [Named(path, s.lineno, str(s.value)) for _, value in targets for s in literals(value, values)]
    skipped: set[int] = set()  # docstrings, and an f-string's parts, read with the f-string
    for each in ast.walk(tree):  # breadth first: a node comes before the nodes inside it
        body = each.body if isinstance(each, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) else []
        if body and isinstance(body[0], ast.Expr):
            skipped.add(id(body[0].value))
        if isinstance(each, ast.List | ast.Tuple | ast.Call):
            items = each.args if isinstance(each, ast.Call) else each.elts
            found += [
                Named(path, value.lineno, name)
                for flag, value in zip(items, items[1:], strict=False)
                if isinstance(flag, ast.Constant)
                and flag.value in FLAGS
                and isinstance(value, ast.Constant)
                and isinstance(value.value, str)
                for name in split(value.value)
            ]
            found += [  # `"--add-label=stale"`, the flag and its value in one item
                Named(path, item.lineno, name)
                for item in items
                if isinstance(item, ast.Constant)
                and isinstance(item.value, str)
                and item.value.partition("=")[0] in FLAGS
                for name in split(item.value.partition("=")[2])
            ]
        if isinstance(each, ast.JoinedStr):
            skipped.update(id(part) for part in each.values)
            string = "".join(str(part.value) if isinstance(part, ast.Constant) else "{}" for part in each.values)
        elif isinstance(each, ast.Constant) and isinstance(each.value, str) and id(each) not in skipped:
            string = each.value
        else:
            continue
        if "label" not in string:
            continue
        # a line past the string's last is an escaped `\n`'s, so a one-line string keeps its own
        last = each.end_lineno or each.lineno
        found += [
            Named(path, min(each.lineno + line_of(string, at) - 1, last), name) for at, name in names_in_string(string)
        ]
    return found


def names_in_string(string: str) -> list[tuple[int, str]]:
    """The names a Python string holds after a label flag of a gh command, in a `label:`
    qualifier or in a GraphQL `labels: [...]` filter, each with its offset"""
    flags = FLAG.finditer(string) if COMMAND.search(string) else iter(())
    found = [(m.start(), name) for m in flags for name in split(m["quoted"] or m["names"])]
    found += [(m.start(), name) for m in QUALIFIER.finditer(string) for name in split(m["names"])]
    return found + [(m.start(), name) for m in GRAPHQL.finditer(string) for name in GRAPHQL_NAME.findall(m["names"])]


def span_names(span: str) -> list[str]:
    """The label names a code span next to the word label holds: itself, or a `label:`
    qualifier's names; none for a command, a flag, a path, a call or a config key"""
    if qualifier := QUALIFIER.fullmatch(span):
        return split(qualifier["names"])
    if re.search(r"\s|[/=()]", span) or span.startswith("-") or IDENTIFIER.fullmatch(span):
        return []
    return [span]


def names_in_prose(path: str, text: str) -> list[Named]:
    """Every label name a skill's prose holds: a code span next to the word label, labels,
    labelled or labeled. Fenced code blocks are commands, not prose"""
    kept: list[str] = []
    fenced = False
    for text_line in text.splitlines():
        if FENCE.match(text_line):
            fenced = not fenced
            kept.append("")
        else:
            kept.append("" if fenced else text_line)
    prose = "\n".join(kept)
    spans = [span for match in SPAN_BEFORE.finditer(prose) for span in SPAN_IN.finditer(prose, *match.span("spans"))]
    spans += SPAN_AFTER.finditer(prose)
    return [
        Named(path, line_of(prose, match.start("span")), name) for match in spans for name in span_names(match["span"])
    ]


def label_names(root: Path) -> list[Named]:
    """Every label name in `src/`, `skills/*/scripts/` and the skills' prose under a root"""
    code = sorted([*source_tree.python_files(root / "src"), *root.glob("skills/*/scripts/*.py")])
    prose = sorted(
        [
            *root.glob("skills/*/SKILL.md"),
            *(p for p in root.glob("skills/*/references/**/*") if p.is_file()),
            *(p for p in root.glob("skills/*/agents/**/*") if p.is_file()),
        ]
    )
    found = [n for path in code for n in names_in_code(str(path.relative_to(root)), source_tree.tree(path))]
    return found + [n for path in prose for n in names_in_prose(str(path.relative_to(root)), path.read_text("utf-8"))]


def unrecorded(found: list[Named]) -> list[str]:
    """Each name no registry record covers by name, prefix or example, as `<file>:<line>: <name>`.
    A prefix alone (`role:`) is covered by its group's record"""
    prefixes = {str(label.identity).lower() for label in REGISTRY if isinstance(label.identity, Prefix)}
    problems = []
    for named in found:
        name = label_name(named.name)
        if name is None or name.lower() in prefixes:
            continue
        if REGISTRY.covering(name) is None:
            problems.append(str(named))
    return problems


@pytest.fixture(scope="module")
def found() -> list[Named]:
    return label_names(ROOT)


def test_s128_5_every_label_name_in_the_code_and_the_prose_has_a_record(found: list[Named]) -> None:
    problems = unrecorded(found)
    assert problems == [], "label names the registry has no record for:\n" + "\n".join(problems)


def test_s128_5_the_scan_reads_each_kind_of_name(found: list[Named]) -> None:
    by_file = {(named.path.split("/")[0], named.name) for named in found}
    assert {("src", "blocked"), ("skills", "goal-review"), ("skills", "role:<name>")} <= by_file
    assert any(named.path.endswith("SKILL.md") for named in found)
    assert any("/references/" in named.path for named in found)


@pytest.mark.parametrize(
    ("path", "text", "problem"),
    [
        ("x.py", 'WAITING_LABEL = "waiting"\n', "x.py:1: 'waiting'"),
        ("x.py", 'A = "stale"\nSKIP_LABELS = frozenset({A, "bug"})\n', "x.py:1: 'stale'"),
        ("x.py", 'run(["gh", "issue", "edit", "5",\n     "--add-label", "stale"])\n', "x.py:2: 'stale'"),
        ("x.py", 'run(["gh", "pr", "edit", "5", "--add-label=stale"])\n', "x.py:1: 'stale'"),
        ("x.py", 'CMD = f"gh issue edit {n} --remove-label frozen"\n', "x.py:1: 'frozen'"),
        ("x.py", 'CMD = "gh pr edit 5 --label=later,needs-decision"\n', "x.py:1: 'later'"),
        ("x.py", "CMD = \"gh pr edit 5 --add-label 'stale'\"\n", "x.py:1: 'stale'"),  # a quoted value
        ("x.py", 'CMD = "x\\ngh pr edit 5 --add-label stale"\n', "x.py:1: 'stale'"),  # an escaped newline
        ("x.py", 'Q = "is:open -label:wontfix"\n', "x.py:1: 'wontfix'"),
        ("x.py", 'Q = "is:open label:\\"on hold\\""\n', "x.py:1: 'on hold'"),
        ("x.py", 'Q = """\nquery { search(labels: ["needs-decision", "later"]) }\n"""\n', "x.py:2: 'later'"),
        ("x.md", "Add the `waiting` label.\n", "x.md:1: 'waiting'"),
        ("x.md", "Then\nlabel `frozen` and go on.\n", "x.md:2: 'frozen'"),
        ("x.md", "An item labelled `later` waits.\n", "x.md:1: 'later'"),
        ("x.md", "Two `stale`\nlabels.\n", "x.md:1: 'stale'"),
        ("x.md", "Read `label:wontfix` labels.\n", "x.md:1: 'wontfix'"),
        ("x.md", "The `stale` and `blocked` labels.\n", "x.md:1: 'stale'"),  # a list of spans
        ("x.md", "The `team:` labels.\n", "x.md:1: 'team:'"),
    ],
)
def test_s128_5_a_name_without_a_record_fails_naming_the_file_and_line(path: str, text: str, problem: str) -> None:
    found = names_in_code(path, text) if path.endswith(".py") else names_in_prose(path, text)
    assert unrecorded(found) == [problem]


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("x.py", 'parser.error("--label must not be empty")\n'),  # a flag a message names
        ("x.py", '"""gh issue edit 5 --add-label anything"""\n'),  # a docstring
        ("x.py", 'def f():\n    LOCAL_LABEL = "anything"\n'),  # not module-level
        ("x.py", 'Q = f"label:{name}"\nCMD = f"gh pr edit 5 --add-label {label}"\n'),  # placeholders
        ("x.py", 'run(["gh", "pr", "edit", "5", "--label", "blocked,needs-decision"])\n'),  # two names
        ("x.py", 'CMD = "gh pr edit 5 --add-label role:infra"\n'),  # a prefix covers it
        ("x.py", 'Q = "is:open -label:rollout:high"\n'),  # an example name
        ("x.py", 'QUEUED_LABEL = "land-queued"\n'),  # a config key's default
        ("x.py", "BLOCKER_LABEL = config.blocker_label\nDECIDED_LABEL = TRIAGE.DECIDED_LABEL\n"),  # no literal
        ("x.py", "query = 'labels: [$names]'\n"),  # a GraphQL variable
        ("x.md", "Set the `queued_label` label name, or `[land.window] bypass_labels` labels.\n"),  # config keys
        ("x.md", "Its `--park` labels it.\n"),  # a flag
        ("x.md", "The `role:<name>` label and the `{label}` label.\n"),  # a prefix, a placeholder
        ("x.md", "The `role:` labels.\n"),  # a prefix alone
        ("x.md", "Run `gh issue edit 5 --add-label later` labels.\n"),  # a command
        ("x.md", "The `full-ci` label.\n"),  # an example name
        ("x.md", "```bash\n# the `waiting` label\n```\n"),  # a fenced block is no prose
        ("x.md", "The `later`, then the label.\n"),  # not next to the word
    ],
)
def test_s128_5_what_names_no_unrecorded_label_passes(path: str, text: str) -> None:
    found = names_in_code(path, text) if path.endswith(".py") else names_in_prose(path, text)
    assert unrecorded(found) == []


@pytest.mark.parametrize(("path", "constant"), NOT_LABELS)
def test_s128_5_each_constant_read_as_no_label_still_exists(path: str, constant: str) -> None:
    tree = ast.parse((ROOT / path).read_text("utf-8"))
    assigned = {
        t.id for node in tree.body if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)
    }
    assert constant in assigned, f"{path} no longer assigns {constant}: drop it from NOT_LABELS"
