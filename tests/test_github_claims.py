"""Claims through gh (spec 102): the calls GhCli makes for a claim's writes and its read, run
against a gh that keeps a repository's refs and commits in a file"""

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from shipmill.claims import Claim, ClaimNumber, Holder, Until, Written, read_claims, release, renew, take, take_over
from shipmill.errors import ReleaseError
from shipmill.github import EMPTY_TREE, MESSAGES_PER_QUERY, GhCli, RefNotMoved, RefTip, parse_commit_messages

NOW = dt.datetime(2026, 12, 1, 10, 30, tzinfo=dt.UTC)
GATE = Holder("gate 5f1c0d2e")
OTHER = Holder("8d6e3a1b-2c4f-4e5d-9a7b-0c1d2e3f4a5b")
REF = "refs/shipmill/claims/12"
REFUSED = {"errors": [{"message": "Something went wrong while executing your query. Please include `A1B2`"}]}

# A gh that answers as GitHub's git database: state.json holds refs, commits, and, when set,
# race (a commit another writer moves the ref to just before an updateRefs), landed (updateRefs
# moves the ref and still answers an error), refuse (updateRefs fails, moving nothing), and
# fail (a part of the REST path whose calls fail with HTTP 500)
FAKE_GH = """
import hashlib, json, re, sys
from pathlib import Path

here = Path(__file__).parent
state = json.loads((here / "state.json").read_text())
args = sys.argv[1:]
stdin = sys.stdin.read() if "--input" in args else ""
with (here / "calls.jsonl").open("a") as log:
    log.write(json.dumps({"args": args, "stdin": stdin}) + "\\n")
path = next((a for a in args if a.startswith("repos/")), "")
REFUSED = json.loads((here / "refused.json").read_text())


def save():
    (here / "state.json").write_text(json.dumps(state))


def fail(err, out=""):
    save()
    sys.stdout.write(out)
    sys.stderr.write(err + "\\n")
    sys.exit(1)


if state.get("fail") and state["fail"] in path:
    fail("gh: Server Error (HTTP 500)")
if path.endswith("/git/commits"):
    body = json.loads(stdin)
    sha = hashlib.sha1(json.dumps([body, len(state["commits"])]).encode()).hexdigest()
    state["commits"][sha] = body
    save()
    print(json.dumps({"sha": sha}))
elif path.endswith("/git/refs"):
    body = json.loads(stdin)
    if body["ref"] in state["refs"]:
        fail("gh: Reference already exists (HTTP 422)")
    state["refs"][body["ref"]] = body["sha"]
    save()
    print(json.dumps({"ref": body["ref"], "object": {"sha": body["sha"], "type": "commit"}}))
elif "/git/ref/" in path:
    ref = "refs/" + path.split("/git/ref/", 1)[1]
    if ref not in state["refs"]:
        fail("gh: Not Found (HTTP 404)")
    print(json.dumps({"ref": ref, "object": {"sha": state["refs"][ref], "type": "commit"}}))
elif "/git/matching-refs/" in path:
    prefix = "refs/" + path.split("/git/matching-refs/", 1)[1].split("?")[0]
    for ref, sha in state["refs"].items():
        if ref.startswith(prefix):
            print(json.dumps({"ref": ref, "object": {"sha": sha, "type": "commit"}}))
elif args[:2] == ["api", "graphql"] and "--input" in args and '"afterOid": "' + "0" * 40 in stdin:
    deletes = json.loads(stdin)["variables"]["input"]["refUpdates"]  # S-102-18: all or none
    if state.get("refuse") or any(state["refs"].get(d["name"]) != d["beforeOid"] for d in deletes):
        fail("gh: Something went wrong", json.dumps(REFUSED))
    for d in deletes:
        del state["refs"][d["name"]]
    save()
    print(json.dumps({"data": {"updateRefs": {"clientMutationId": None}}}))
elif args[:2] == ["api", "graphql"] and "--input" in args:
    body = json.loads(stdin)
    (move,) = body["variables"]["input"]["refUpdates"]
    ref = move["name"]
    if state.get("race"):
        state["refs"][ref] = state.pop("race")
    if state.get("landed"):
        state["refs"][ref] = move["afterOid"]
        fail("gh: Something went wrong", json.dumps(REFUSED))
    if state.get("refuse") or state["refs"].get(ref) != move["beforeOid"]:
        fail("gh: Something went wrong", json.dumps(REFUSED))
    state["refs"][ref] = move["afterOid"]
    save()
    print(json.dumps({"data": {"updateRefs": {"clientMutationId": None}}}))
elif args[:2] == ["api", "graphql"]:
    query = next(a for a in args if a.startswith("query="))
    if "{ id }" in query:
        print(json.dumps({"data": {"repository": {"id": "R_kgDOclaims"}}}))
    else:
        found = {}
        for alias, sha in re.findall(r'(c\\d+): object\\(oid: "(\\w+)"\\)', query):
            commit = state["commits"].get(sha)
            found[alias] = None if commit is None else {"message": commit["message"]}
        print(json.dumps({"data": {"repository": found}}))
else:
    fail("unexpected gh call: " + " ".join(args))
"""


class Repo:
    """A GhCli on the fake gh, with the repository's state and the calls made"""

    def __init__(self, tmp_path: Path) -> None:
        self.dir = tmp_path
        (tmp_path / "gh.py").write_text(FAKE_GH, encoding="utf-8")
        (tmp_path / "refused.json").write_text(json.dumps(REFUSED), encoding="utf-8")
        gh = tmp_path / "gh"
        gh.write_text(f'#!/bin/sh\nexec {sys.executable} {tmp_path / "gh.py"} "$@"\n', encoding="utf-8")
        gh.chmod(0o755)
        self.state({"refs": {}, "commits": {}})
        self.hub = GhCli(tmp_path, gh=str(gh), ledger=tmp_path / "host-ledger")

    def state(self, value: dict[str, Any] | None = None) -> dict[str, Any]:
        path = self.dir / "state.json"
        if value is not None:
            path.write_text(json.dumps(value), encoding="utf-8")
        found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return found

    def set(self, **values: Any) -> None:
        self.state({**self.state(), **values})

    def calls(self) -> list[dict[str, Any]]:
        log = self.dir / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def forget(self) -> None:
        (self.dir / "calls.jsonl").unlink(missing_ok=True)


def claim(holder: Holder = GATE, minutes: int = 60) -> Claim:
    return Claim(ClaimNumber(12), holder, Until.at(NOW + dt.timedelta(minutes=minutes)))


def endpoint(call: dict[str, Any]) -> str:
    """A call as the endpoint it asks: a REST path without owner and repo, or GraphQL's
    updateRefs or a query"""
    args: list[str] = call["args"]
    path = next((a for a in args if a.startswith("repos/")), None)
    if path is not None:
        return path.removeprefix("repos/{owner}/{repo}/").split("?")[0]
    if args[:2] == ["api", "graphql"] and "updateRefs" in call["stdin"]:
        return "graphql updateRefs"
    if args[:2] == ["api", "graphql"]:
        query = next(a for a in args if a.startswith("query="))
        return "graphql repository id" if query.endswith("{ id } }") else "graphql query"
    return " ".join(args)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


def test_s102_1_a_take_posts_a_parentless_commit_on_the_empty_tree_and_creates_the_ref(repo: Repo) -> None:
    assert take(repo.hub, claim()) is Written.WRITTEN

    commit, create = repo.calls()
    assert commit["args"][:4] == ["api", "-X", "POST", "repos/{owner}/{repo}/git/commits"]
    assert json.loads(commit["stdin"]) == {
        "message": "shipmill claim #12\nholder: gate 5f1c0d2e\nuntil: 2026-12-01T11:30Z",
        "tree": EMPTY_TREE,
        "parents": [],
    }
    assert create["args"][:4] == ["api", "-X", "POST", "repos/{owner}/{repo}/git/refs"]
    assert json.loads(create["stdin"])["ref"] == REF


def test_s102_1_a_renewal_moves_the_ref_with_update_refs_from_the_tip_read(repo: Repo) -> None:
    take(repo.hub, claim())
    (read,) = read_claims(repo.hub)
    repo.forget()

    assert renew(repo.hub, read, claim(minutes=90), NOW) is Written.WRITTEN

    commit, ask_id, move = repo.calls()
    assert json.loads(commit["stdin"])["parents"] == [str(read.tip)]
    assert endpoint(ask_id) == "graphql repository id"
    body = json.loads(move["stdin"])
    assert "updateRefs(input: $input)" in body["query"]
    after = repo.state()["refs"][REF]
    assert body["variables"]["input"] == {
        "repositoryId": "R_kgDOclaims",
        "refUpdates": [{"name": REF, "beforeOid": str(read.tip), "afterOid": after}],
    }


def test_the_read_lists_the_refs_over_rest_and_reads_their_messages_in_one_query(repo: Repo) -> None:
    take(repo.hub, claim())
    repo.forget()

    reads = read_claims(repo.hub)

    assert [(r.number.value, r.claim) for r in reads] == [(12, claim())]
    listing, messages = repo.calls()
    listed = "repos/{owner}/{repo}/git/matching-refs/shipmill/claims/?per_page=100"
    assert listing["args"][:3] == ["api", "--paginate", listed]
    assert "c0: object(oid:" in next(a for a in messages["args"] if a.startswith("query="))


def test_messages_are_read_a_query_per_100_commits(repo: Repo) -> None:
    shas = [f"{i:040x}" for i in range(MESSAGES_PER_QUERY + 1)]
    repo.set(commits={sha: {"message": f"m{sha}"} for sha in shas})

    assert repo.hub.commit_messages(shas) == {sha: f"m{sha}" for sha in shas}
    queries = [next(a for a in c["args"] if a.startswith("query=")) for c in repo.calls()]
    assert [q.count("object(oid:") for q in queries] == [MESSAGES_PER_QUERY, 1]


def test_s102_2_a_create_refused_with_422_reads_as_taken_and_writes_nothing_more(repo: Repo) -> None:
    take(repo.hub, claim(OTHER))
    before = repo.state()["refs"]
    repo.forget()

    assert take(repo.hub, claim()) is Written.TAKEN

    assert [endpoint(c) for c in repo.calls()] == ["git/commits", "git/refs"]
    assert repo.state()["refs"] == before


def test_s102_2_a_refused_update_refs_with_the_tip_moved_elsewhere_reads_as_taken(repo: Repo) -> None:
    take(repo.hub, claim())
    (read,) = read_claims(repo.hub)
    elsewhere = repo.hub.create_commit(claim(OTHER).message, [str(read.tip)])
    repo.set(race=elsewhere)
    repo.forget()

    assert renew(repo.hub, read, claim(minutes=90), NOW) is Written.TAKEN

    assert [endpoint(c) for c in repo.calls()] == [
        "git/commits",
        "graphql repository id",
        "graphql updateRefs",
        "git/ref/shipmill/claims/12",
    ]
    assert repo.state()["refs"][REF] == elsewhere


def test_s102_2_a_failed_update_refs_whose_tip_is_the_new_commit_landed(repo: Repo) -> None:
    take(repo.hub, claim())
    (read,) = read_claims(repo.hub)
    repo.set(landed=True)

    assert release(repo.hub, read, GATE, NOW) is Written.WRITTEN

    tip = repo.state()["refs"][REF]
    assert repo.state()["commits"][tip]["parents"] == [str(read.tip)]


def test_s102_2_a_failed_update_refs_with_the_tip_still_read_raises_naming_the_ref(repo: Repo) -> None:
    take(repo.hub, claim())
    (read,) = read_claims(repo.hub)
    repo.set(refuse=True)

    with pytest.raises(ReleaseError, match=f"{REF} is still at {read.tip}: updateRefs moving {REF}"):
        renew(repo.hub, read, claim(minutes=90), NOW)

    assert repo.state()["refs"][REF] == str(read.tip)


def test_a_failed_update_refs_raises_ref_not_moved_with_what_github_said(repo: Repo) -> None:
    take(repo.hub, claim())
    (read,) = read_claims(repo.hub)
    repo.set(refuse=True)

    with pytest.raises(RefNotMoved, match="Something went wrong"):
        repo.hub.update_ref(REF, str(read.tip), "a" * 40)


@pytest.mark.parametrize("failing", ["git/commits", "git/refs"])
def test_s102_2_another_failed_write_raises_naming_the_ref(repo: Repo, failing: str) -> None:
    repo.set(fail=failing)

    with pytest.raises(ReleaseError, match=f"claim {REF}: .*HTTP 500"):
        take(repo.hub, claim())

    assert repo.state()["refs"] == {}


def test_s102_2_a_failed_read_back_raises_naming_the_ref(repo: Repo) -> None:
    take(repo.hub, claim())
    (read,) = read_claims(repo.hub)
    repo.set(race="f" * 40, fail="/git/ref/")  # moved on, so updateRefs is refused; the read-back fails

    with pytest.raises(ReleaseError, match=f"claim {REF}: .*HTTP 500"):
        renew(repo.hub, read, claim(minutes=90), NOW)


def test_s102_16_a_claims_writes_call_only_git_commits_git_refs_and_update_refs(repo: Repo) -> None:
    calls: list[dict[str, Any]] = []

    def written(write: Any) -> Any:
        repo.forget()
        done = write()
        calls.extend(repo.calls())
        repo.forget()
        return done

    assert written(lambda: take(repo.hub, claim())) is Written.WRITTEN
    (read,) = read_claims(repo.hub)
    assert written(lambda: take(repo.hub, claim(OTHER))) is Written.TAKEN  # 422
    assert written(lambda: renew(repo.hub, read, claim(minutes=90), NOW)) is Written.WRITTEN
    (renewed,) = read_claims(repo.hub)
    assert written(lambda: release(repo.hub, renewed, GATE, NOW)) is Written.WRITTEN
    (released,) = read_claims(repo.hub)
    assert written(lambda: take_over(repo.hub, released, claim(OTHER), NOW)) is Written.WRITTEN
    repo.set(race="e" * 40)
    assert written(lambda: take_over(repo.hub, released, claim(OTHER), NOW)) is Written.TAKEN  # read back

    used = {endpoint(c) for c in calls}
    assert used == {
        "git/commits",
        "git/refs",
        "graphql repository id",  # once, for updateRefs' repositoryId
        "graphql updateRefs",
        "git/ref/shipmill/claims/12",
    }
    for call in calls:
        said = " ".join(call["args"]) + call["stdin"]
        for word in ("issue", "comment", "label", "pull"):
            assert word not in said.lower()


def test_the_repository_id_is_asked_once(repo: Repo) -> None:
    repo.hub.repository_id()
    repo.hub.repository_id()

    assert [endpoint(c) for c in repo.calls()] == ["graphql repository id"]


@pytest.mark.parametrize(
    "answer",
    [
        {"data": {"repository": {"c0": None}}},
        {"data": {"repository": {"c0": {"message": 3}}}},
        {"data": None, "errors": [{"message": "boom"}]},
    ],
)
def test_a_malformed_messages_answer_is_refused(answer: Any) -> None:
    with pytest.raises(ReleaseError):
        parse_commit_messages(answer, ["a" * 40])


def test_an_object_that_isnt_a_commit_has_no_message() -> None:
    assert parse_commit_messages({"data": {"repository": {"c0": {}}}}, ["a" * 40]) == {}


# -- S-102-18: a lapsed claim's ref is deleted at its tip, with updateRefs


def two_lapsed(repo: Repo) -> list[RefTip]:
    """Claims #12 and #13, lapsed, as the read gives their tips, the calls forgotten"""
    take(repo.hub, claim(OTHER, -5))
    lapsed = Claim(ClaimNumber(13), OTHER, Until.at(NOW - dt.timedelta(minutes=5)))
    repo.hub.create_ref(lapsed.number.ref, repo.hub.create_commit(lapsed.message, []))
    tips = [RefTip(r.number.ref, str(r.tip)) for r in read_claims(repo.hub)]
    repo.forget()
    return tips


def test_s102_18_delete_refs_deletes_each_ref_at_its_tip_in_one_update_refs(repo: Repo) -> None:
    tips = two_lapsed(repo)

    repo.hub.delete_refs(tips)

    calls = repo.calls()
    assert [endpoint(c) for c in calls] == ["graphql repository id", "graphql updateRefs"]
    body = json.loads(calls[1]["stdin"])
    assert "updateRefs(input: $input)" in body["query"]
    assert body["variables"]["input"] == {
        "repositoryId": "R_kgDOclaims",
        "refUpdates": [{"name": t.ref, "beforeOid": t.sha, "afterOid": "0" * 40} for t in tips],
    }
    assert repo.state()["refs"] == {}
    for call in calls:  # S-102-16: no issue, comment, label, or pull request endpoint
        said = " ".join(call["args"]) + call["stdin"]
        for word in ("issue", "comment", "label", "pull"):
            assert word not in said.lower()


def test_s102_18_a_delete_with_a_tip_that_moved_is_refused_and_deletes_nothing(repo: Repo) -> None:
    tips = two_lapsed(repo)
    before = repo.state()["refs"]
    moved = [tips[0], RefTip(tips[1].ref, "f" * 40)]

    with pytest.raises(RefNotMoved, match="Something went wrong"):
        repo.hub.delete_refs(moved)

    assert repo.state()["refs"] == before
