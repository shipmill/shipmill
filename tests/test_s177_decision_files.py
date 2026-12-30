"""Spec 177, sections 4 and 5: each decision in a file of its own, `docs/decisions/D-<n>.md`, and an id that never
moves. A log that is one file and the same log as the folder give the same answers, save the file and line named"""

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from shipmill.domain.gate import decision_log, patch, renumbering
from shipmill.host.decision_file import DecisionFile, committed
from shipmill.host.same_change import same_change
from shipmill.ops.earned_landing import Kind, ceiling_kind
from shipmill.policy.decide import ZONES

from . import own_log
from .repo_scripts import cli
from .test_decisions import add
from .test_s177_reserved_numbers import DECISION, entry, refs, tree
from .test_specs import SPEC_PATH, git, spec
from .write_world import World, with_origin

ROOT = Path(__file__).resolve().parents[1]
LOG = "docs/decisions.md"
HEAD = "# Decisions\n\nWhat the log is.\n"
OLD = entry(1, "Superseded by: D-2")
NEW = entry(2, "Supersedes: D-1").replace("Applies to: x", "Applies to: `src/a.py`, docs/")
THIRD = entry(3).replace("Applies to: x", "Applies to: src/b/*")
ENTRIES = {1: OLD, 2: NEW, 3: THIRD}

type Files = dict[str, str]


def single(entries: Mapping[int, str]) -> Files:
    return {LOG: "\n".join([HEAD, *entries.values()])}


def folder(entries: Mapping[int, str]) -> Files:
    return {LOG: HEAD, **{f"docs/decisions/D-{n}.md": text for n, text in entries.items()}}


FORMS: Mapping[str, Callable[[Mapping[int, str]], Files]] = {"one file": single, "a file each": folder}


def write(root: Path, files: Mapping[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def commit(root: Path, files: Mapping[str, str]) -> None:
    write(root, files)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "change")


SETTINGS = 'name = "acme"\nmode = "off"\n'


def log_repo(root: Path, files: Mapping[str, str]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    commit(root, {".github/shipmill.toml": SETTINGS, **files})
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    return root


def ran(root: Path, *words: str) -> dict[str, object]:
    done = cli(root, *words, "--json")
    return {"exit": done.returncode, **json.loads(done.stdout)}


# -- S-177-11: add -----------------------------------------------------------------------------------------


def test_s177_11_add_writes_the_new_decisions_file_and_marks_the_superseded_ones(tmp_path: Path) -> None:
    world = World.at(tmp_path, files=folder(ENTRIES))
    with_origin(world.root)
    before = tree(world.root)
    done = world.run(*DECISION, "--supersedes", "D-3")
    assert (done.code, done.json["decision"], refs(world)) == (0, "D-4", ["D-4"]), done.out
    after = tree(world.root)
    assert {name for name in after if after[name] != before.get(name)} == {
        "docs/decisions/D-3.md",
        "docs/decisions/D-4.md",
    }
    written = after["docs/decisions/D-4.md"].decode()
    assert written.startswith("## D-4: New\n\n- Decided: ") and written.count("## D-") == 1
    assert written.endswith("- Supersedes: D-3\n")
    assert after["docs/decisions/D-3.md"].decode() == THIRD + "- Superseded by: D-4\n"
    assert cli(world.root, "adr", "check").returncode == 0


def test_s177_11_add_in_a_repo_with_no_log_starts_the_folder_and_its_page(tmp_path: Path) -> None:
    assert add(tmp_path, "First", "x").stdout == "D-1\n"
    assert set(tree(tmp_path)) == {"docs/decisions/D-1.md", LOG}
    page = (tmp_path / LOG).read_text()
    assert "(decisions/)" in page and "`decisions/D-<n>.md`" in page
    assert decision_log.parse(page) == ([], [])
    assert add(tmp_path, "Second", "x").stdout == "D-2\n"
    assert (tmp_path / LOG).read_text() == page
    assert cli(tmp_path, "adr", "check").returncode == 0


def test_s177_11_the_page_given_as_the_file_leads_to_the_folder(tmp_path: Path) -> None:
    write(tmp_path, folder(ENTRIES))
    assert add(tmp_path, "Next", "x", "--file", LOG).stdout == "D-4\n"
    assert (tmp_path / LOG).read_text() == HEAD
    given = str(tmp_path / LOG)  # as the spec reader's brief names it
    assert cli(tmp_path, "adr", "find", "--file", given, "src/a.py").stdout.startswith("D-2")


def test_s177_11_a_log_file_given_without_a_suffix_stays_one_file(tmp_path: Path) -> None:
    write(tmp_path, {"LOG": entry(1)})
    assert cli(tmp_path, "adr", "check", "--file", "LOG").returncode == 0
    assert add(tmp_path, "Next", "x", "--file", "LOG").stdout == "D-2\n"
    assert set(tree(tmp_path)) == {"LOG"} and "## D-2: Next" in (tmp_path / "LOG").read_text()


def test_s177_11_the_folder_given_before_a_split_leads_to_the_single_file(tmp_path: Path) -> None:
    write(tmp_path, single(ENTRIES))
    assert add(tmp_path, "Next", "x", "--file", "docs/decisions").stdout == "D-4\n"
    assert set(tree(tmp_path)) == {LOG} and "## D-4: Next" in (tmp_path / LOG).read_text()
    assert cli(tmp_path, "adr", "check", "--file", "docs/decisions").returncode == 0


def test_s177_11_a_folder_of_other_files_is_no_log(tmp_path: Path) -> None:
    write(tmp_path, {"notes/a.md": "x\n"})
    refused = add(tmp_path, "Next", "x", "--file", "notes")
    assert refused.returncode == 2 and set(tree(tmp_path)) == {"notes/a.md"}


# -- S-177-13: split ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", decision_log.LOGS)
def test_s177_13_split_writes_each_entry_byte_for_byte(tmp_path: Path, name: str) -> None:
    text = f"{HEAD}\n{OLD}{NEW}\n\n{THIRD}".replace("Why: w", "Why: caf\u00e9 \u2192  two spaces  ")
    text = text.replace("- Rule: r\n", "- Rule: r\r\n", 1)
    (tmp_path / name).parent.mkdir(exist_ok=True)
    (tmp_path / name).write_bytes(text.encode())
    done = ran(tmp_path, "adr", "split")
    assert (done["exit"], done["folder"], done["page"]) == (0, "docs/decisions", name)
    assert done["decisions"] == ["D-1", "D-2", "D-3"]
    assert "update every shipmill that reads this repo" in str(done["update_first"])
    found = tree(tmp_path)
    assert found.pop(name) == HEAD.encode()
    assert set(found) == {f"docs/decisions/D-{n}.md" for n in ENTRIES}
    for n in ENTRIES:
        own = found[f"docs/decisions/D-{n}.md"]
        assert own in text.encode() and own.startswith(f"## D-{n}: ".encode())
    # nothing but the blank lines between two entries is in no file
    kept = b"".join([HEAD.encode(), *(found[f"docs/decisions/D-{n}.md"] for n in ENTRIES)])
    assert kept.split() == text.encode().split() and len(text.encode()) - len(kept) == 3
    assert cli(tmp_path, "adr", "check").returncode == 0


@pytest.mark.parametrize(
    "files",
    [
        pytest.param(single({**ENTRIES, 4: THIRD}), id="a log that fails its check"),
        pytest.param(folder(ENTRIES), id="a log split already"),
        pytest.param({**folder(ENTRIES), **single(ENTRIES)}, id="a log in both forms"),
        pytest.param({LOG: HEAD}, id="a log with no entry"),
        pytest.param({}, id="no log"),
        pytest.param({**single(ENTRIES), "docs/decisions": "a file"}, id="a file where the folder goes"),
    ],
)
def test_s177_13_split_refuses_and_writes_nothing(tmp_path: Path, files: Files) -> None:
    write(tmp_path, files)
    before = tree(tmp_path)
    assert cli(tmp_path, "adr", "split").returncode == 2
    assert tree(tmp_path) == before


# -- S-177-14: check ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("files", "said"),
    [
        (single({3: entry(3)}), "docs/decisions.md holds D-3, in a log of a file for each entry"),
        ({"DECISIONS.md": entry(9)}, "DECISIONS.md holds D-9, in a log of a file for each entry"),
        ({"docs/decisions/D-4.md": entry(5)}, "D-4.md holds D-5, whose file is D-5.md"),
        ({"docs/decisions/rule.md": entry(5)}, "docs/decisions/rule.md holds D-5"),
        ({"docs/decisions/D-004.md": entry(4)}, "docs/decisions/D-004.md holds D-4"),
        ({"docs/decisions/D-4.md": f"{entry(4)}\n{entry(5)}"}, "D-4.md holds 2 entries, D-4, D-5"),
        ({"docs/decisions/D-4.md": "nothing\n"}, "D-4.md holds no entry"),
    ],
)
def test_s177_14_check_refuses_an_entry_in_the_wrong_place(tmp_path: Path, files: Files, said: str) -> None:
    write(tmp_path, folder(ENTRIES))
    assert cli(tmp_path, "adr", "check").returncode == 0
    write(tmp_path, files)
    done = cli(tmp_path, "adr", "check")
    assert done.returncode == 1 and said in done.stdout
    assert add(tmp_path, "Next", "x").returncode == 2


# -- S-177-15: the same answer in either form ----------------------------------------------------------------


def placed(answer: object) -> str:
    """An answer with every place of the log named alike"""
    text = re.sub(r"docs/decisions/D-\d+\.md|docs/decisions(\.md)?", "<log>", json.dumps(answer, sort_keys=True))
    return re.sub(r"D-\d+\.md line \d+|line \d+|<log>:\d+", "<line>", text)


SPEC_CITING = spec("001", behaviour="As D-1 and D-2 and D-9 say.", decisions="- D-1: old\n- D-2: new\n- D-9: none")
ASKED: Mapping[str, tuple[str, ...]] = {
    "decisions find": ("adr", "find", "src/a.py", "docs/x.md"),
    "decisions find --all": ("adr", "find", "--all", "rule"),
    "decisions find, none": ("adr", "find", "src/z.py"),
    "decisions check": ("adr", "check"),
    "spec check": ("spec", "check"),
    "spec contradictions": ("spec", "contradictions", "--base", "main", SPEC_PATH),
}


@pytest.mark.parametrize("asked", ASKED)
@pytest.mark.parametrize("broken", [False, True])
def test_s177_15_the_commands_answer_alike_in_both_forms(tmp_path: Path, asked: str, broken: bool) -> None:
    entries = {**ENTRIES, 3: THIRD.replace("- Why: w\n", "- Oops\n")} if broken else ENTRIES
    answers = [
        ran(log_repo(tmp_path / form, {**files(entries), SPEC_PATH: SPEC_CITING}), *ASKED[asked])
        for form, files in FORMS.items()
    ]
    assert placed(answers[0]) == placed(answers[1])


def test_s177_15_the_line_named_is_in_the_entrys_own_file(tmp_path: Path) -> None:
    root = log_repo(tmp_path / "r", {**folder(ENTRIES), SPEC_PATH: SPEC_CITING})
    found = cli(root, "spec", "contradictions", "--base", "main", SPEC_PATH).stdout
    line = OLD.splitlines().index("- Superseded by: D-2") + 1
    assert f"D-1: docs/decisions/D-1.md:{line}: Superseded by: D-2" in found
    assert "missing decision: D-9: not in docs/decisions\n" in found


def program(root: Path, *words: str, env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "shipmill", *words],
        cwd=root,
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_s177_15_decide_classify_names_the_same_candidates(tmp_path: Path) -> None:
    answers = [
        program(log_repo(tmp_path / form, files(ENTRIES)), "zone", "classify", "--files", "src/a.py", "--json")
        for form, files in FORMS.items()
    ]
    assert [done.returncode for done in answers] == [0, 0], answers[1].stderr + answers[1].stdout
    assert json.loads(answers[0].stdout) == json.loads(answers[1].stdout)
    assert json.loads(answers[1].stdout)["candidates"] == [{"decision": "D-2", "title": "Rule 2"}]


CITING = {"src/a.py": "# by D-4\n"}
MAINS = {"src/z.py": "z\n"}


def heads(root: Path, base: Files, answered: Files, main: Files, head: Files) -> tuple[str, str]:
    """A pull request answered on base, then rebuilt on what main holds by then: the two heads"""
    log_repo(root, base)
    git(root, "switch", "-q", "-c", "answered")
    commit(root, answered)
    git(root, "switch", "-q", "main")
    git(root, "rm", "-rq", "docs")
    commit(root, main)
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    git(root, "switch", "-q", "-c", "judged")
    commit(root, head)
    return git(root, "rev-parse", "answered").strip(), git(root, "rev-parse", "judged").strip()


OURS = entry(4)
RENAMED = OURS.replace("D-4: Rule 4", "D-5: Rule 4")
JUDGED: Mapping[str, tuple[dict[int, str], dict[int, str], Files, bool]] = {
    "rebased": (ENTRIES, {**ENTRIES, 4: OURS}, CITING, True),
    "another rule": (ENTRIES, {**ENTRIES, 4: OURS.replace("Rule: r", "Rule: other")}, CITING, False),
    "an old entry edited": (ENTRIES, {**ENTRIES, 3: THIRD.replace("Why: w", "Why: v"), 4: OURS}, CITING, False),
    "a second entry": (ENTRIES, {**ENTRIES, 4: OURS, 5: entry(5)}, CITING, False),
    "renumbered": (
        {**ENTRIES, 4: entry(4).replace("Rule 4", "Theirs")},
        {**ENTRIES, 4: entry(4).replace("Rule 4", "Theirs"), 5: RENAMED},
        {"src/a.py": "# by D-5\n"},
        False,
    ),
}


@pytest.mark.parametrize("case", JUDGED)
@pytest.mark.parametrize(
    "forms", [("one file", "one file"), ("a file each", "a file each"), ("one file", "a file each")]
)
def test_s177_15_the_merge_gate_reads_an_answer_alike(tmp_path: Path, case: str, forms: tuple[str, str]) -> None:
    """The third pair of forms is a pull request rebased over main's own split"""
    then, now = (FORMS[form] for form in forms)
    main, head, code, covered = JUDGED[case]
    answered, judged = heads(
        tmp_path / "r",
        then(ENTRIES),
        {**then({**ENTRIES, 4: OURS}), **CITING},
        {**now(main), **MAINS},
        {**now(head), **code},
    )
    assert same_change(str(tmp_path / "r"), "origin/main", answered, judged, ()) is covered


def test_s177_15_a_split_the_pull_request_makes_itself_is_a_change(tmp_path: Path) -> None:
    answered, judged = heads(
        tmp_path / "r", single(ENTRIES), {**single(ENTRIES), **CITING}, single(ENTRIES), {**folder(ENTRIES), **CITING}
    )
    assert not same_change(str(tmp_path / "r"), "origin/main", answered, judged, ())


@pytest.mark.parametrize("misplaced", ["docs/decisions/D-9.md", "docs/decisions/notes.md", LOG])
def test_s177_15_an_entry_moved_to_another_file_is_a_change(tmp_path: Path, misplaced: str) -> None:
    answered, judged = heads(
        tmp_path / "r", folder(ENTRIES), folder({**ENTRIES, 4: OURS}), folder(ENTRIES), {misplaced: OURS}
    )
    assert not same_change(str(tmp_path / "r"), "origin/main", answered, judged, ())


# -- S-177-16: git calls -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "words",
    [
        ("zone", "classify", "--files", "src/a.py"),
        ("script", "ids", "check"),
        ("spec", "same-approval", "--base", "origin/main", SPEC_PATH, "main", "main"),
    ],
)
def test_s177_16_the_git_calls_do_not_grow_with_the_log(tmp_path: Path, words: tuple[str, ...]) -> None:
    calls = []
    for count in (3, 60):
        files = folder({n: entry(n) for n in range(1, count + 1)})
        root = log_repo(tmp_path / str(count), {**files, SPEC_PATH: spec("001")})
        git(root, "remote", "add", "origin", str(root))
        trace = tmp_path / f"trace-{count}"
        done = program(root, *words, env={"GIT_TRACE": str(trace)})
        assert done.returncode == 0, done.stdout + done.stderr
        calls.append(len(re.findall(r"built-in: git (?!rev-list|maintenance)", trace.read_text())))
    assert calls[0] == calls[1] > 0


def test_s177_16_an_executable_entry_file_is_read_at_a_commit(tmp_path: Path) -> None:
    root = tmp_path / "r"
    write(root, folder(ENTRIES))
    (root / "docs/decisions/D-2.md").chmod(0o755)
    log_repo(root, {})
    assert list(committed(root, "HEAD")) == [LOG, *(f"docs/decisions/D-{n}.md" for n in ENTRIES)]


# -- S-177-18 and S-177-19: this repo ---------------------------------------------------------------------------


def test_s177_17_this_repos_log_is_the_folder() -> None:
    found = DecisionFile.found(ROOT)
    assert found is not None and found.folder
    log = found.log()
    assert log.path == "docs/decisions" and log.problems(tuple(ZONES)) == []
    held = set(range(1, 261)) - {253}  # the 259 entries the single file held, D-1 to D-260; D-253 was never used
    assert {entry.number for entry in log.read()[0]} >= held
    assert decision_log.parse((ROOT / LOG).read_text(encoding="utf-8")) == ([], [])


@pytest.mark.parametrize("path", ["docs/decisions/D-7.md", "docs/decisions/new/x.md", LOG, "DECISIONS.md"])
def test_s177_18_a_change_to_the_log_is_controls(path: str) -> None:
    assert ceiling_kind(path) is Kind.CONTROLS


def test_s177_19_the_skills_and_docs_name_both_forms() -> None:
    gate = (ROOT / "skills/github-issue-triage/references/design-gate.md").read_text(encoding="utf-8")
    brief = (ROOT / "skills/github-issue-triage/references/spec-reader-brief.md").read_text(encoding="utf-8")
    flow = (ROOT / "docs/flow.md").read_text(encoding="utf-8")
    for text in (gate, brief, flow):
        assert "docs/decisions/" in text and "docs/decisions.md" in text and "DECISIONS.md" in text
    skills = " ".join(path.read_text(encoding="utf-8") for path in (ROOT / "skills").rglob("*.md"))
    for gone in ("One decisions PR per pass", "Ids are sequential", "each claim the next", "already edits the log"):
        assert gone not in skills


# -- S-177-21 and S-177-22: what goes of the carry-over ----------------------------------------------------------


def test_s177_21_the_carry_over_of_a_renumbered_id_is_gone() -> None:
    gone = {"moved_ids", "renumbering", "claimed", "renumbered", "only_renumbered"}
    assert gone.isdisjoint(dir(renumbering)) and gone.isdisjoint(dir(patch))
    taken = re.compile(r"from shipmill\.domain\.gate\.(?:renumbering|patch) import (\([^)]*\)|.*)")
    for path in sorted((ROOT / "src/shipmill").rglob("*.py")):
        for names in taken.findall(path.read_text(encoding="utf-8")):
            assert gone.isdisjoint(re.findall(r"\w+", names)), path


def test_s177_22_the_log_holds_both_decisions_of_the_spec() -> None:
    log = own_log.text()
    assert "## D-252: A number is reserved as a ref on GitHub" in log
    assert "## D-257: A renumbered D-n is a change like any other" in log
    assert "Refines D-49, D-81 and D-233" in log
