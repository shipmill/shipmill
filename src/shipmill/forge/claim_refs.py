"""The claims' refs on GitHub (`domain.gate.claim_hub`). GitHub's GraphQL lists no ref outside heads and
tags and its REST moves none by its tip, so refs are read and created by REST, and moved by GraphQL"""

import functools
import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol, Self

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim_hub import RefNotMoved, RefTip
from shipmill.domain.grammar import SHA
from shipmill.domain.items.hub import Unsettled
from shipmill.forge.writer import Writer

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
"""git's empty tree, named directly: GitHub refuses to make one"""
NOWHERE = "0" * 40
"""The `afterOid` that deletes a ref"""
MESSAGES_PER_QUERY = 100
ITEMS_PER_QUERY = 100
MOVE = "mutation($input: UpdateRefsInput!) { updateRefs(input: $input) { clientMutationId } }"


class Reads(Protocol):
    def read(self, *args: str) -> str:
        """gh's output for a read"""
        ...


class ClaimRefs:
    """The claims of a repo, read through reads, and written, or read back after a write, through the writer,
    which is made at the first of those: a tick that writes no claim asks for no write token. beside: what a
    write reads for itself, the repo's id and a ref it reads back, goes through this in place of the writer,
    whose reads stop at a session's reserve (#3789)"""

    def __init__(self, repo: str, reads: Reads, writer: Callable[[], Writer], beside: Reads | None = None) -> None:
        self._repo = repo
        self._reads = reads
        self._writer = functools.cache(writer)
        self._beside: Callable[[], Reads] = self._writer if beside is None else lambda: beside
        self._id = functools.cache(self._repository_id)

    @classmethod
    def of(cls, writer: Writer) -> Self:
        return cls(writer.repo, writer, lambda: writer)

    def matching_refs(self, prefix: str) -> list[RefTip]:
        route = f"repos/{self._repo}/git/matching-refs/{prefix.removeprefix('refs/')}?per_page=100"
        listed = self._reads.read("api", "--paginate", route, "--jq", ".[]")
        return [_tip(_json(line, route), prefix) for line in listed.splitlines() if line.strip()]

    def commit_messages(self, shas: Sequence[str]) -> dict[str, str]:
        wanted = list(dict.fromkeys(shas))
        messages: dict[str, str] = {}
        for at in range(0, len(wanted), MESSAGES_PER_QUERY):
            chunk = wanted[at : at + MESSAGES_PER_QUERY]
            asked = " ".join(
                f"c{i}: object(oid: {json.dumps(_sha(sha, 'a commit asked'))}) {{ ... on Commit {{ message }} }}"
                for i, sha in enumerate(chunk)
            )
            found = self._repository(self._reads, asked)
            messages |= {sha: said for i, sha in enumerate(chunk) if (said := _message(found.get(f"c{i}"), sha))}
        return messages

    def closed(self, numbers: Sequence[int]) -> frozenset[int]:
        """Which of the issues and pull requests are closed"""
        states: dict[str, Any] = {}
        for at in range(0, len(numbers), ITEMS_PER_QUERY):
            asked = " ".join(
                f"i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ state }} ... on PullRequest {{ state }} }}"
                for n in numbers[at : at + ITEMS_PER_QUERY]
            )
            states |= self._repository(self._reads, asked)
        return frozenset(n for n in numbers if _state(states.get(f"i{n}"), n) != "OPEN")

    def create_commit(self, message: str, parents: Sequence[str]) -> str:
        route = f"repos/{self._repo}/git/commits"
        found = _json(self._post(route, {"message": message, "tree": EMPTY_TREE, "parents": list(parents)}), route)
        return _sha(found.get("sha"), f"gh api {route}")

    def create_ref(self, ref: str, sha: str) -> bool:
        try:
            self._post(f"repos/{self._repo}/git/refs", {"ref": ref, "sha": sha})
        except Unsettled as error:
            raise RefNotMoved(f"creating {ref} failed: {error}") from error
        except ShipmillError as error:
            if "HTTP 422" in str(error):
                return False
            raise
        return True

    def update_ref(self, ref: str, before: str, after: str) -> None:
        self._move([(ref, before, after)], f"moving {ref} from {before} to {after}")

    def delete_refs(self, tips: Sequence[RefTip]) -> None:
        named = ", ".join(tip.ref for tip in tips)
        self._move([(tip.ref, _sha(tip.sha, f"{tip.ref}'s tip"), NOWHERE) for tip in tips], f"deleting {named}")

    def ref_tip(self, ref: str) -> str | None:
        route = f"repos/{self._repo}/git/ref/{ref.removeprefix('refs/')}"
        try:
            found = _json(self._beside().read("api", route), route)
        except ShipmillError as error:
            if "HTTP 404" in str(error):
                return None
            raise
        return _sha((found.get("object") or {}).get("sha"), f"gh api {route}")

    def _move(self, moves: Sequence[tuple[str, str, str]], what: str) -> None:
        updates = [{"name": ref, "beforeOid": before, "afterOid": after} for ref, before, after in moves]
        variables = {"input": {"repositoryId": self._id(), "refUpdates": updates}}
        args = ["api", "graphql", "--input", "-"]
        try:
            out = self._writer().write(None, args, json.dumps({"query": MOVE, "variables": variables}))
            answer = _json(out, "graphql")
        except ShipmillError as error:
            raise RefNotMoved(f"updateRefs {what} failed: {error}") from error
        if answer.get("errors"):
            raise RefNotMoved(f"updateRefs {what} failed: {out[:300]}")

    def _post(self, route: str, fields: Mapping[str, object]) -> str:
        return self._writer().write(None, ["api", "-X", "POST", route, "--input", "-"], json.dumps(fields))

    def _repository_id(self) -> str:
        found = self._repository(self._beside(), "id").get("id")
        if not isinstance(found, str) or not found:
            raise ShipmillError(f"gh api graphql gave no id of {self._repo}")
        return found

    def _repository(self, reads: Reads, fields: str) -> dict[str, Any]:
        owner, _, name = self._repo.partition("/")
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {fields} }} }}"
        out = reads.read("api", "graphql", "-f", f"owner={owner}", "-f", f"name={name}", "-f", f"query={query}")
        answer = _json(out, "graphql")
        found = (answer.get("data") or {}).get("repository")
        if answer.get("errors") or not isinstance(found, dict):
            raise ShipmillError(f"gh api graphql answered no repository {self._repo}: {out[:300]}")
        return found


def _json(text: str, what: str) -> dict[str, Any]:
    try:
        found = json.loads(text)
    except json.JSONDecodeError:
        found = None
    if not isinstance(found, dict):
        raise ShipmillError(f"gh api {what} answered no JSON object: {text[:200]!r}")
    return found


def _sha(value: object, where: str) -> str:
    if not isinstance(value, str) or SHA.fullmatch(value) is None:
        raise ShipmillError(f"{where} gave {value!r}, not a commit's sha")
    return value


def _tip(entry: Mapping[str, Any], prefix: str) -> RefTip:
    ref = entry.get("ref")
    if not isinstance(ref, str) or not ref.startswith(prefix):
        raise ShipmillError(f"gh api git/matching-refs listed {str(entry)[:300]}, not a ref under {prefix}")
    return RefTip(ref, _sha((entry.get("object") or {}).get("sha"), f"gh api git/matching-refs for {ref}"))


def _state(found: object, number: int) -> str:
    state = found.get("state") if isinstance(found, dict) else None
    if state not in ("OPEN", "CLOSED", "MERGED"):
        raise ShipmillError(f"gh api graphql gave {str(found)[:300]} for #{number}, not whether it is open")
    return str(state)


def _message(found: object, sha: str) -> str | None:
    """A commit's message, None for an object that is no commit"""
    if not isinstance(found, dict):
        raise ShipmillError(f"GitHub has no object {sha}")
    message = found.get("message")
    if message is not None and not isinstance(message, str):
        raise ShipmillError(f"gh api graphql gave {str(found)[:300]} for {sha}, not a commit's message")
    return message
