"""Spec 166 build 2 (#3268): `domain.marks.codec` and `domain.grammar`. The marker registry and its codec
are one `domain` module (M-3), the patterns of `model.py` and `RepoName` are `domain.grammar`'s
(M-2, R-7), `config_marks`' kinds sit beside the codec (R-8), the claim message's grammar is
`domain.gate.claim`'s (C-8), and the codec's private parse signal is `_Broken` (O-13). The old modules
import each moved name back, as the same object"""

import ast
import dataclasses
import datetime as dt

import pytest

from shipmill import (
    claim_lease,
    config_marks,
    deprecations_report,
    marker_text,
    model,
)
from shipmill.domain import grammar
from shipmill.domain.gate import claim
from shipmill.domain.gate.item_identity import subjects
from shipmill.domain.gate.tick_journal import noted
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.marks import codec
from shipmill.domain.marks import config_marks as domain_config_marks
from shipmill.errors import ReleaseError

from .test_v2_imports import SRC, imports, under, v2_files

HOME = "acme/app"
AT = dt.datetime(2026, 12, 20, 12, 0, tzinfo=dt.UTC)
SHIPMILL = model.Author("shipmill[bot]", model.Association.NONE, bot=True)


def re_users() -> set[str]:
    """The `domain` modules that import `re`"""
    found = set()
    for path in v2_files(SRC):
        for imp in imports(SRC, path):
            if imp.module.startswith("shipmill.domain") and under(imp.target, ("re",)):
                found.add(imp.module)
    return found


def test_s166_9_only_the_grammar_the_codec_and_the_claim_read_text_in_domain() -> None:
    """S-166-9 (M-2, M-3): `re` is imported in `domain` only by `domain.grammar` (refs, ids,
    logins, SHAs, stamps, dates, owner/name), `domain.marks.codec` (the keys' value shapes and the
    visible lines' templates), `domain.gate.claim` (the claim message, C-8), since build 4
    `domain.release.version` (version strings, spec 166 section 3) and, since spec 169 (D-224),
    `domain.items.closing` (closing keywords) and `domain.items.plan_section` (a body's `## Plan`),
    and since spec 171 `domain.gate.decision_log` (the decisions log's lines, a repo file),
    `domain.items.pool_text` (an item's prose, compared and never read for a state),
    `domain.items.pool_record` (the pool review's own record), `domain.gate.patch` (a git patch's
    lines), `domain.gate.same_spec` (a spec file's) and `domain.gate.spec_text`
    (a spec's lines and the tests that prove it, repo files), since spec 174
    `domain.release.workflow_file`, `.changelog_guard`, `.ready`, `.changelog` and `.version_text`
    (a workflow's, a changelog's, a manifest's and a version file's lines, repo files too), `.milestone_goal`
    (a spec file's), `.plan` (a login typed at the command line) and `.workflow_run` (the runner's
    GITHUB_WORKFLOW_REF), and since spec 175 `domain.gate`'s
    `spec_format`, `spec_names`, `spec_proofs`, `spec_split` (specs, code and tests of the repo), `proof` (a plan's
    `Tests changed:` entries), `run_failures` (a run's log) and `command_rules` (a session's tool rules and a
    shell command's parts, never GitHub text), and `domain.release`'s `caller`, `command_kind`, `deploy_runner`,
    `land_job` and `workflow_pin` (a workflow's lines and its steps' commands) and `branch_rules` (a ref pattern)"""
    assert re_users() == {
        "shipmill.domain.grammar",
        "shipmill.domain.marks.codec",
        "shipmill.domain.gate.claim",
        "shipmill.domain.gate.command_rules",
        "shipmill.domain.gate.decision_log",
        "shipmill.domain.gate.spec_text",
        "shipmill.domain.gate.spec_format",
        "shipmill.domain.gate.spec_names",
        "shipmill.domain.gate.spec_proofs",
        "shipmill.domain.gate.spec_split",
        "shipmill.domain.gate.proof",
        "shipmill.domain.gate.run_failures",
        "shipmill.domain.gate.patch",
        "shipmill.domain.gate.same_spec",
        "shipmill.domain.release.version",
        "shipmill.domain.release.workflow_file",
        "shipmill.domain.release.changelog_guard",
        "shipmill.domain.release.ready",
        "shipmill.domain.release.branch_rules",
        "shipmill.domain.release.caller",
        "shipmill.domain.release.command_kind",
        "shipmill.domain.release.deploy_runner",
        "shipmill.domain.release.workflow_pin",
        "shipmill.domain.release.changelog",
        "shipmill.domain.release.version_text",
        "shipmill.domain.release.milestone_goal",
        "shipmill.domain.release.plan",
        "shipmill.domain.release.health",
        "shipmill.domain.release.answers",
        "shipmill.domain.release.workflow_run",
        "shipmill.domain.release.land_job",
        "shipmill.domain.items.closing",
        "shipmill.domain.items.plan_section",
        "shipmill.domain.items.pool_record",
        "shipmill.domain.items.pool_text",
    }


def test_s166_9_model_compiles_no_ref_id_login_sha_stamp_or_date_pattern() -> None:
    """S-166-9 (M-2): `model.py` compiles no pattern: its last, `GoalFacts`' end, became typed
    fields in build 4 (M-1); every other pattern it names is `domain.grammar`'s"""
    tree = ast.parse((SRC / "model.py").read_text(encoding="utf-8"))
    uses = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "re"
    ]
    assert uses == []
    assert not [imp for imp in imports(SRC, SRC / "model.py") if under(imp.target, ("re",))]


@pytest.mark.parametrize(
    "name",
    ["REF", "REPO", "GOAL_ID", "NON_GOAL_ID", "PERSON", "LOGIN", "MENTIONED", "SHA", "COMMIT_OID", "UPGRADE_ID"]
    + ["STAMP", "is_plain_repo", "plain_part"],
)
def test_s166_9_model_names_each_pattern_from_the_grammar(name: str) -> None:
    """S-166-9 (M-2): each of `model`'s patterns is `domain.grammar`'s object, imported back"""
    assert getattr(model, name) is getattr(grammar, name)


def test_s166_9_repo_name_is_the_grammars() -> None:
    """S-166-9 (R-7): `RepoName` is `domain.grammar`'s; `deprecations_report` imports it back and
    `commands.states` and `cli` import it from there, and it reads owner/name as before"""
    assert deprecations_report.RepoName is grammar.RepoName
    assert grammar.RepoName("Acme/App").key == "acme/app"
    for bad in ("acme", "acme/..", "-acme/app", "acme/app\n", "acme/app/x"):
        with pytest.raises(ReleaseError, match="a repo is owner/name"):
            grammar.RepoName(bad)
    for module in ("cli.py", "commands/states.py"):
        found = {imp.target for imp in imports(SRC, SRC / module) if "RepoName" in imp.names}
        assert found == {"shipmill.domain.grammar"}, module
    assert "deprecations_report.RepoName" not in (SRC / "cli.py").read_text(encoding="utf-8")


def test_s166_9_the_codec_holds_the_registry_its_shapes_and_templates() -> None:
    """S-166-9 (M-3): `MARKS`, the keys' value shapes and the templates' grammar are
    `domain.marks.codec`'s, with `parse` and `render`; `model` and `marker_text` import them back"""
    assert {"MARKS", "_TOKEN_SHAPES", "_TEMPLATE_PART", "_TEMPLATE_KEY", "parse", "render"} <= set(vars(codec))
    for name in ("MARKS", "Marker", "Malformed", "MarkSpot", "MarkKey", "MarkKind", "Token", "KeyType"):
        assert getattr(model, name) is getattr(codec, name), name
    for name in ("parse", "render", "opening", "written", "typed", "spelled", "signed", "own", "OPEN"):
        assert getattr(marker_text, name) is getattr(codec, name), name
    assert not {"_TOKEN_SHAPES", "_TEMPLATE_PART", "_TEMPLATE_KEY"} & set(vars(model))


@pytest.mark.parametrize(
    ("type", "text", "value"),
    [
        (codec.KeyType.INT, "0", 0),
        (codec.KeyType.INT, "120", 120),
        (codec.KeyType.TIME, "2026-12-20T12:00:00Z", AT),
        (codec.KeyType.DATE, "2026-12-20", dt.date(2026, 12, 20)),
        (codec.KeyType.REF, "#12", model.ItemRef(HOME, 12)),
        (codec.KeyType.SHA, "a" * 40, codec.Token(codec.KeyType.SHA, "a" * 40)),
    ],
)
def test_s166_9_a_key_reads_its_value_through_the_grammar(type: codec.KeyType, text: str, value: object) -> None:
    """S-166-9: a key's value reads as it did before the patterns moved"""
    assert codec.MarkKey("k", type).read(text, HOME) == value


@pytest.mark.parametrize(
    ("type", "text"),
    [
        (codec.KeyType.INT, "01"),
        (codec.KeyType.INT, "-1"),
        (codec.KeyType.TIME, "2026-12-20T12:00Z"),
        (codec.KeyType.DATE, "2026-12-2"),
        (codec.KeyType.REF, "acme#1"),
        (codec.KeyType.SHA, "a" * 39),
    ],
)
def test_s166_9_a_key_refuses_a_value_off_the_grammar(type: codec.KeyType, text: str) -> None:
    """S-166-9: a key's value off its grammar is refused as before"""
    with pytest.raises(ReleaseError):
        codec.MarkKey("k", type).read(text, HOME)


def test_s166_11_config_marks_kinds_are_domains() -> None:
    """S-166-11 (R-8): the `upgrade`, `direction` and `permission` kinds' readers and writers are
    `domain.marks.config_marks`', beside the codec, and `config_marks` imports each back"""
    for name in ("KINDS", "UpgradeMark", "PermissionMark", "upgrade", "upgrade_pair", "direction", "permission"):
        assert getattr(config_marks, name) is getattr(domain_config_marks, name), name
    assert set(domain_config_marks.KINDS) <= set(codec.MARKS)
    pair = domain_config_marks.upgrade_pair(domain_config_marks.UpgradeMark("agent-autonomy", "0.367.0"))
    body = f"{pair}\n\nWritten by shipmill.\n<!-- shipmill:agent -->"
    assert domain_config_marks.upgrade(body) == domain_config_marks.UpgradeMark("agent-autonomy", "0.367.0")


def test_s166_11_the_claim_messages_grammar_is_domains() -> None:
    """S-166-11 (C-8): the claim message's grammar and the claim's types are `domain.gate.claim`'s;
    `claim_lease` imports them back, and a message reads as before"""
    for name in ("Claim", "ClaimNumber", "Holder", "Until", "PREFIX", "CLAIM_MINUTES", "MINUTES_MIN", "MINUTES_MAX"):
        assert getattr(claim_lease, name) is getattr(claim, name), name
    assert "_MESSAGE" in vars(claim) and "_MESSAGE" not in vars(claim_lease)
    message = "shipmill claim #3268\nholder: gate 8d92\nuntil: 2026-12-21T02:27Z"
    found = claim.Claim.parse(message)
    assert found is not None and found.message == message
    assert claim.Claim.parse("shipmill claim #3268\nholder: gate\nuntil: soon") is None


def test_s166_11_the_codecs_parse_signal_is_not_named_refused() -> None:
    """S-166-11 (O-13): the codec's private parse signal is `_Broken`, and a broken line still
    reads as a `Malformed` naming why"""
    assert "_Refused" not in vars(codec) and "_Broken" in vars(codec)
    for path in (SRC / "domain" / "marks" / "codec.py", SRC / "marker_text.py"):
        classes = {n.name for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.ClassDef)}
        assert "_Refused" not in classes, path
    text = "Waits on #12.\n<!-- shipmill:waits-on  item=#12 -->\n\nWritten by shipmill.\n<!-- shipmill:agent -->"
    found = codec.parse(text, SHIPMILL, AT, HOME)
    assert found[0] == codec.Malformed(2, "more than one space between parts")


LONGEST = "9" * 18  # a number of the grammar has 18 digits at most


@pytest.mark.parametrize(
    ("type", "text"),
    [
        (codec.KeyType.INT, "{}"),
        (codec.KeyType.REF, "#{}"),
        (codec.KeyType.REF, "acme/app#{}"),
        (codec.KeyType.COMMENT, "{}"),
        (codec.KeyType.GOAL, "G-{}"),
        (codec.KeyType.NONGOAL, "N-{}"),
        (codec.KeyType.WORK, "W-{}"),
    ],
)
def test_a_key_refuses_a_number_past_the_grammars_length(type: codec.KeyType, text: str) -> None:
    """A number reads up to 18 digits, and a longer one is off the grammar, as any other value is"""
    key = codec.MarkKey("k", type)
    key.read(text.format(LONGEST), HOME)
    for digits in ("9" * 19, "9" * 5000):
        with pytest.raises(ReleaseError):
            key.read(text.format(digits), HOME)


def test_a_marker_with_a_number_past_the_grammars_length_is_malformed() -> None:
    """The marker reads Malformed, so the text's other markers and the item's reader go on"""
    text = f"Waits on it.\n<!-- shipmill:waits-on item=#{'9' * 5000} -->\n<!-- shipmill:agent -->"
    found = codec.parse(text, SHIPMILL, AT, HOME, app="shipmill[bot]")
    assert isinstance(found[0], codec.Malformed)
    assert isinstance(codec.opening(text, HOME)[0], codec.Malformed)


@pytest.mark.parametrize(
    ("url", "repo"),
    [
        ("git@github.com:acme/app.git", "acme/app"),
        ("https://github.com/acme/app", "acme/app"),
        ("https://user@github.com/acme/app.git", "acme/app"),
        ("ssh://git@github.com/acme/app.git", "acme/app"),
        ("github.com:acme/app", "acme/app"),
        ("https://notgithub.com/acme/app", None),
        ("git@my-github.com:acme/app.git", None),
    ],
)
def test_3492_an_origin_on_another_host_is_no_github_one(url: str, repo: str | None) -> None:
    found = grammar.GITHUB_ORIGIN.search(url)
    assert (None if found is None else found[1]) == repo


def test_3354_a_number_the_grammar_wont_read_back_is_refused_when_it_is_written() -> None:
    """#3354: 18 digits is the most a reader takes, so a writer refuses the 19th"""
    key = codec.MarkKey("runs", codec.KeyType.INT)
    key.check(grammar.LARGEST)
    assert model.ItemRef.parse(f"{HOME}#{grammar.LARGEST}") == model.ItemRef(HOME, grammar.LARGEST)
    assert codec.CommentRef.parse(str(codec.CommentRef(grammar.LARGEST))).id == grammar.LARGEST
    for write in (key.check, codec.CommentRef, lambda number: model.ItemRef(HOME, number)):
        with pytest.raises(ReleaseError):
            write(grammar.LARGEST + 1)


def test_3354_the_gates_own_rows_name_no_number_over_the_bound() -> None:
    """#3354: the journal's numbers and a walk's subjects, neither of which takes an overlong one's head"""
    long = grammar.LARGEST + 1
    row = Finding("PRS_OPEN", "pulls", f"#7 #{grammar.LARGEST}", True, ())
    over = dataclasses.replace(row, detail=f"#7 #{long}")
    assert noted([row])[0].numbers == (7, grammar.LARGEST) == subjects(row)
    assert noted([over])[0].numbers == () and subjects(over) is None
    assert noted([dataclasses.replace(row, state="ISSUES", detail=f"NEW #{long} #8")])[0].numbers == (8,)
