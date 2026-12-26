"""#2939, S-158-11, D-196, spec 166 section 7 (S-2): GitHub's answers to the triage rules' repo
reads, kept in the item cache's `answers` table, lifted from the old `item_cache.StoredReads`.

The store keeps an answer under the key its caller gives and reads it through the runner its
caller passes, so it makes no query and no read of its own.

Spec 169 slice 5 (S-169-15): `KeptRepoReads` is `domain.RepoReads` over another one, which reads
live: each of GitHub's answers kept whole, once per question, for the `max_age` it is asked with.
"""

import datetime as dt
import json
from collections.abc import Callable, Sequence
from typing import Any

from shipmill.domain.items.repo_reads import Answer, RepoReads
from shipmill.domain.items.source import AS_IS
from shipmill.store.cache import Cache
from shipmill.store.codec import moment

type Query = Callable[[str, dict[str, str | int]], dict[str, Any]]
"""Runs one GraphQL query with its variables"""

ANSWER_AGE = dt.timedelta(hours=1)  # D-196: the longest an answer to a repo read is served


class StoredReads:
    """D-196: each answer served from the cache while read no longer than max_age ago, at most
    ANSWER_AGE (a release, a veto or a direction change is seen within the hour), or at any age
    under `model.AS_IS` (D-211), else read through the caller's runner and kept, when the caller
    calls it whole"""

    def __init__(self, cache: Cache, max_age: dt.timedelta = ANSWER_AGE) -> None:
        # D-211: `model.AS_IS` serves a kept answer at any age, as items show reads by default
        if max_age != AS_IS and not dt.timedelta(0) <= max_age <= ANSWER_AGE:
            raise ValueError(f"an answer is served for at most {ANSWER_AGE} (D-196) or as it is (D-211), got {max_age}")
        self._cache = cache
        self._max_age = max_age

    def answer[Found](
        self,
        asked: str,
        read: Callable[[], Found],
        kept: Callable[[Found], str | None],
        found: Callable[[str], Found],
    ) -> Found:
        """The answer kept under the key asked, as found reads its text back; else read's, kept
        under asked as kept writes it, read at the time asked before the read. kept gives None for
        an answer that isn't whole, which is returned as it came and kept not. A read that raises
        keeps nothing and raises as it came"""
        text = self._cache.answer(asked, self._max_age)
        if text is not None:
            return found(text)
        read_at = self._cache.clock()
        said = read()
        whole = kept(said)
        if whole is not None:
            self._cache.keep_answer(asked, whole, read_at)
        return said

    def kept(self, name: str, read: Callable[[], str]) -> str:
        """#2913, S-158-11: a GitHub read made outside a query, named name (the host's login, `gh api
        user`; the App's bot login, GET /app); a read that raises keeps nothing and raises as it came"""
        if not name:
            raise ValueError("a kept read is named")

        def back(text: str) -> str:
            said: object = json.loads(text)
            if not isinstance(said, str):
                raise ValueError(f"the kept read {name!r} is no text: {text[:80]!r}")
            return said

        return self.answer(json.dumps({"read": name}), read, lambda said: json.dumps(said), back)

    def through(self, run: Query) -> Query:
        """#2939, S-158-11: run, each of its answers kept under its query and variables, and served from the
        cache after. An answer with errors isn't whole, so it is returned as it came and read again"""

        def asked(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
            key = json.dumps({"graphql": query, "variables": variables}, sort_keys=True)

            def whole(answer: dict[str, Any]) -> str | None:
                return None if answer.get("errors") else json.dumps(answer, sort_keys=True)

            def back(text: str) -> dict[str, Any]:
                found: dict[str, Any] = json.loads(text)
                return found

            return self.answer(key, lambda: run(query, variables), whole, back)

        return asked


def _refused(asked: str, text: str) -> ValueError:
    return ValueError(f"the answer kept for {asked} has another shape: {text[:80]!r}")


class KeptRepoReads:
    """S-169-15, D-196: `domain.RepoReads` through the cache's answers: one kept no longer than
    max_age ago is served, else ``live`` reads it and it is kept whole. A read that raises keeps
    nothing. The direction is a read of the checkout, so it goes to ``live`` each time and is never
    kept, and each worktree reads its own. ``app_id`` names the App whose login `app` gives: with
    none, that login is not kept"""

    def __init__(self, cache: Cache, live: RepoReads, app_id: int | None = None) -> None:
        self._cache, self._live, self._app_id = cache, live, app_id

    def _kept[Found](
        self,
        asked: dict[str, str | None],
        max_age: dt.timedelta,
        read: Callable[[], Found],
        back: Callable[[str, object], Found],
        said: Callable[[Found], object] = lambda found: found,
    ) -> Found:
        key = json.dumps(asked, sort_keys=True)
        return StoredReads(self._cache, max_age).answer(
            key, read, lambda found: json.dumps(said(found), sort_keys=True), lambda text: back(key, json.loads(text))
        )

    def tags(self, repo: str, before: str | None = None, *, max_age: dt.timedelta) -> Answer:
        def back(asked: str, found: object) -> Answer:
            if not isinstance(found, dict):
                raise _refused(asked, str(found))
            return found

        asked = {"read": "tags", "repo": repo.casefold(), "before": before}
        return self._kept(asked, max_age, lambda: self._live.tags(repo, before, max_age=max_age), back)

    def compare(self, repo: str, base: str, head: str, *, max_age: dt.timedelta) -> tuple[str, ...] | None:
        def back(asked: str, found: object) -> tuple[str, ...] | None:
            if found is None:
                return None
            if not isinstance(found, list) or not all(isinstance(f, str) for f in found):
                raise _refused(asked, str(found))
            return tuple(found)

        asked: dict[str, str | None] = {"read": "compare", "repo": repo.casefold(), "base": base, "head": head}
        return self._kept(asked, max_age, lambda: self._live.compare(repo, base, head, max_age=max_age), back)

    def direction_history(self, repo: str, *, max_age: dt.timedelta) -> tuple[dt.datetime, str] | None:
        def said(found: tuple[dt.datetime, str] | None) -> object:
            return None if found is None else [found[0].astimezone(dt.UTC).isoformat(), found[1]]

        def back(asked: str, found: object) -> tuple[dt.datetime, str] | None:
            match found:
                case None:
                    return None
                case [str(at), str(oid)]:
                    return moment(at, "the direction commit's time"), oid
                case _:
                    raise _refused(asked, str(found))

        asked: dict[str, str | None] = {"read": "direction-history", "repo": repo.casefold()}
        return self._kept(asked, max_age, lambda: self._live.direction_history(repo, max_age=max_age), back, said)

    def decided(self, repo: str, now: dt.datetime, *, max_age: dt.timedelta) -> Sequence[Answer]:
        def back(asked: str, found: object) -> Sequence[Answer]:
            if not isinstance(found, list) or not all(isinstance(p, dict) for p in found):
                raise _refused(asked, str(found))
            return found

        asked: dict[str, str | None] = {"read": "decided", "repo": repo.casefold()}
        return self._kept(asked, max_age, lambda: self._live.decided(repo, now, max_age=max_age), back)

    def direction(self, repo: str, *, max_age: dt.timedelta) -> Answer | None:
        return self._live.direction(repo, max_age=max_age)

    def viewer(self, *, max_age: dt.timedelta) -> str:
        def back(asked: str, found: object) -> str:
            if not isinstance(found, str):
                raise _refused(asked, str(found))
            return found

        return self._kept({"read": "host-login"}, max_age, lambda: self._live.viewer(max_age=max_age), back)

    def app(self, *, max_age: dt.timedelta) -> str | None:
        def back(asked: str, found: object) -> str | None:
            if found is not None and not isinstance(found, str):
                raise _refused(asked, str(found))
            return found

        if self._app_id is None:
            return self._live.app(max_age=max_age)
        return self._kept({"read": f"app-login {self._app_id}"}, max_age, lambda: self._live.app(max_age=max_age), back)
