"""Spec 158: the item cache, `model.ItemSource` over SQLite (an Adapter, `docs/domain-inventory.md`).

Spec 166 section 7 lifted the cache into `store/`: its tables and codec (`store.codec`), the cache
itself (`store.cache`), its file and mounts (`store.files`) and its kept answers
(`store.answers`), and the eighth pull request lifted GitHub's reads the cache reads through
(`GitHubReads`, `GitHubDirection`) into `forge.reads`. This module imports each name back, so its
importers read the same objects, and keeps what neither owns: the triage read's
extraction of a text, which `Cache` passes the store's cache; the triage rules' runners and the
keys their answers are kept under (`StoredReads`); the schema's fingerprint; and whether this
shipmill runs from a source checkout. The CLI's entry point builds a `Cache` and hands it on as a
`model.ItemSource`.
"""

import datetime as dt
import json
import re
import subprocess
import typing
from collections.abc import Callable
from dataclasses import fields
from enum import StrEnum
from pathlib import Path
from typing import Any

from shipmill import item_facts, model
from shipmill.domain.items.item_text import text_asks
from shipmill.forge.reads import BATCH as BATCH
from shipmill.forge.reads import DIRECTION_TEXT as DIRECTION_TEXT
from shipmill.forge.reads import DIRECTION_TREE as DIRECTION_TREE
from shipmill.forge.reads import REPOSITORY as REPOSITORY
from shipmill.forge.reads import GitHubDirection as GitHubDirection
from shipmill.forge.reads import GitHubReads as GitHubReads
from shipmill.forge.reads import words as words
from shipmill.model import ItemFacts, ItemRef, StoredVerdict, VerdictKey
from shipmill.store import answers
from shipmill.store.answers import ANSWER_AGE as ANSWER_AGE
from shipmill.store.cache import BUSY_MS as BUSY_MS
from shipmill.store.cache import CURSOR_OVERLAP as CURSOR_OVERLAP
from shipmill.store.cache import Cache as _StoreCache
from shipmill.store.cache import Mode as Mode
from shipmill.store.cache import NoReads as NoReads
from shipmill.store.cache import Opened as Opened
from shipmill.store.cache import Reads as Reads
from shipmill.store.cache import TextRead as TextRead
from shipmill.store.cache import connect as connect
from shipmill.store.cache import keep_listing as keep_listing
from shipmill.store.cache import now as now
from shipmill.store.cache import open_cache as open_cache
from shipmill.store.cache import record as record
from shipmill.store.cache import schema_of as schema_of
from shipmill.store.cache import verdict_store as verdict_store
from shipmill.store.codec import BLOCKER_KEYS as BLOCKER_KEYS
from shipmill.store.codec import BODY_SEQ as BODY_SEQ
from shipmill.store.codec import DRILL as DRILL
from shipmill.store.codec import EXTRACTION as EXTRACTION
from shipmill.store.codec import HEAD_KEYS as HEAD_KEYS
from shipmill.store.codec import LISTED_KEYS as LISTED_KEYS
from shipmill.store.codec import LISTING_KEYS as LISTING_KEYS
from shipmill.store.codec import LISTING_VERSION as LISTING_VERSION
from shipmill.store.codec import MALFORMED as MALFORMED
from shipmill.store.codec import SCHEMA as SCHEMA
from shipmill.store.codec import TABLES as TABLES
from shipmill.store.codec import Encoded as Encoded
from shipmill.store.codec import Text as Text
from shipmill.store.codec import author_of as author_of
from shipmill.store.codec import author_record as author_record
from shipmill.store.codec import bool_of as bool_of
from shipmill.store.codec import close_of as close_of
from shipmill.store.codec import close_record as close_record
from shipmill.store.codec import closed_blocker as closed_blocker
from shipmill.store.codec import decode as decode
from shipmill.store.codec import drop as drop
from shipmill.store.codec import encode as encode
from shipmill.store.codec import fields_of as fields_of
from shipmill.store.codec import follow as follow
from shipmill.store.codec import goal_key as goal_key
from shipmill.store.codec import goal_of as goal_of
from shipmill.store.codec import goal_record as goal_record
from shipmill.store.codec import insert as insert
from shipmill.store.codec import key as key
from shipmill.store.codec import listing_key as listing_key
from shipmill.store.codec import listing_of as listing_of
from shipmill.store.codec import listing_record as listing_record
from shipmill.store.codec import listing_repo as listing_repo
from shipmill.store.codec import login_key as login_key
from shipmill.store.codec import moment as moment
from shipmill.store.codec import moved as moved
from shipmill.store.codec import older as older
from shipmill.store.codec import parsed as parsed
from shipmill.store.codec import pull_of as pull_of
from shipmill.store.codec import pull_record as pull_record
from shipmill.store.codec import relations as relations
from shipmill.store.codec import stamp as stamp
from shipmill.store.codec import text_of as text_of
from shipmill.store.codec import text_rows as text_rows
from shipmill.store.codec import texts_of as texts_of
from shipmill.store.codec import whole_of as whole_of
from shipmill.store.files import FILE as FILE
from shipmill.store.files import KEEP_OLD as KEEP_OLD
from shipmill.store.files import MOUNT as MOUNT
from shipmill.store.files import NAME as NAME
from shipmill.store.files import NETWORK as NETWORK
from shipmill.store.files import SYNCED as SYNCED
from shipmill.store.files import mount_type as mount_type
from shipmill.store.files import mounts as mounts
from shipmill.store.files import state_folder as state_folder
from shipmill.store.files import sweep as sweep
from shipmill.store.files import synced as synced


def fingerprint() -> list[str]:
    """S-158-4: the shape a row's facts take, each record's fields and their types, nested, and
    every table's columns: a test pins it to SCHEMA, so a change fails until SCHEMA is raised"""
    found: list[str] = [f"table: {table}" for table in TABLES]
    # S-161 section 8: a goal row's facts too; S-159-7: a verdicts row's key and verdict
    todo: list[type] = [ItemFacts, model.GoalFacts, VerdictKey, StoredVerdict]
    seen: set[type] = set()
    while todo:
        record = todo.pop(0)
        if record in seen:
            continue
        seen.add(record)
        hints = typing.get_type_hints(record)  # resolved, so a forward reference prints as its type
        for f in fields(record):
            # without the module's prefix, which Python versions print for an alias or not, nor the
            # domain module a type moved into from model (spec 166) or its area (spec 170), so a
            # move changes no shape
            shown = re.sub(r"shipmill\.(?:model|domain(?:\.[a-z_]\w*)+)\.", "", str(hints[f.name]))
            found.append(f"{record.__name__}.{f.name}: {shown}")
            for name in re.findall(r"[A-Z]\w+", str(hints[f.name])):
                nested = getattr(model, name, None)
                if isinstance(nested, type) and hasattr(nested, "__dataclass_fields__"):
                    todo.append(nested)
                elif isinstance(nested, type) and issubclass(nested, StrEnum):
                    found.append(f"{name}: {sorted(v.value for v in nested)}")
    return sorted(set(found))


DEV_VERSION = re.compile(r"\.dev\d*|\+")  # a version's dev or local segment (PEP 440)


def source_checkout(version: str | None = None, direct_url: str | None = None) -> bool:
    """S-159-3: whether this shipmill runs from a source checkout, an editable install or a
    version with a dev or local segment, whose version doesn't name its rules, so it records and
    reuses no verdict; with no metadata at all it can't name them either. The arguments stand in
    for the installed metadata"""
    import importlib.metadata

    if version is None:
        try:
            found = importlib.metadata.distribution("shipmill")
        except importlib.metadata.PackageNotFoundError:
            return True
        version, direct_url = found.version, found.read_text("direct_url.json")
    try:
        direct = json.loads(direct_url) if direct_url else {}
    except ValueError:
        return True
    info = direct.get("dir_info") if isinstance(direct, dict) else None
    editable = isinstance(info, dict) and info.get("editable") is True
    return editable or DEV_VERSION.search(version) is not None


def text_read(
    ref: ItemRef, body: str, author: model.Author, at: dt.datetime, app: str | None
) -> tuple[bool, tuple[model.Marker, ...], tuple[model.Malformed, ...], tuple[str, ...]]:
    """`store.cache.TextRead` as the triage read extracts a text (`EXTRACTION`): whether it is
    shipmill's own, its markers and malformed lines, and the asks its question names, app the App's
    login where one is set"""
    owner, name = ref.repo.split("/")
    marks, malformed = item_facts.text_marks(body, author, at, (owner, name), app)
    return item_facts.own_text(body, author, app), marks, malformed, text_asks(body, author, app, marks)


class Cache(_StoreCache):
    """S-158-5: `store.cache.Cache`, the store's `model.ItemSource` over items-v<N>.db, whose
    reads extract a text as the triage read does (`text_read`), so it follows shipmill's own
    writes (D-217)"""

    def __init__(
        self,
        folder: Path,
        reads: Reads,
        clock: Callable[[], dt.datetime] = now,
        listed_mounts: str | None = None,
        login: Callable[[], str | None] = lambda: None,
        extraction: int = EXTRACTION,
    ) -> None:
        super().__init__(folder, reads, clock, listed_mounts, login, extraction, text_read)


class StoredReads:
    """#2939, S-158-11, D-196: the runner and executor the triage rules' repo reads go through
    (`items_show.triage_rules`'s run and execute, for a caller that passes it no
    `store.answers.KeptRepoReads`; `items show` passes run for accepted work's reads alone), each of
    GitHub's answers served from the cache while read no longer than max_age ago, at most
    ANSWER_AGE (a release, a veto or a direction change is seen within the hour), else read
    through ``run`` or ``execute`` and kept. A command other than `gh` (the direction's `shipmill
    product show`, a read of the checkout) runs each time and is never kept, so each worktree
    reads its own. Only a whole answer is kept: a GraphQL answer with errors, or a command that
    exited non-zero, is returned as it came and read again next time. Spec 166 (S-2): the store
    keeps each answer under the key this class gives it (the query and its variables, the
    command, a read's name), and the runners are this caller's"""

    def __init__(
        self,
        cache: _StoreCache,
        max_age: dt.timedelta = ANSWER_AGE,
        run: Callable[[str, dict[str, str | int]], dict[str, Any]] | None = None,
        execute: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        from shipmill.state import triage  # the rules' own reads, as the triage read makes them

        self._stored = answers.StoredReads(cache, max_age)
        self._run = run or triage.gh_graphql
        self._execute = execute or triage.capture

    def run(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        asked = json.dumps({"graphql": query, "variables": variables}, sort_keys=True)

        def whole(answer: dict[str, Any]) -> str | None:
            return None if answer.get("errors") else json.dumps(answer, sort_keys=True)

        def back(text: str) -> dict[str, Any]:
            found: dict[str, Any] = json.loads(text)
            return found

        return self._stored.answer(asked, lambda: self._run(query, variables), whole, back)

    def kept(self, name: str, read: Callable[[], str]) -> str:
        """#2913, S-158-11: a GitHub read the rules' setup makes outside run and execute, named
        name (the host's login, `gh api user`; the App's bot login, GET /app), served as run's
        answers are; a read that raises keeps nothing and raises as it came"""
        if not name:
            raise ValueError("a kept read is named")

        def back(text: str) -> str:
            said = json.loads(text)
            if not isinstance(said, str):
                raise ValueError(f"the kept read {name!r} is no text: {text[:80]!r}")
            return said

        def whole(said: str) -> str:
            return json.dumps(said)

        return self._stored.answer(json.dumps({"read": name}), read, whole, back)

    def execute(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if not cmd or cmd[0] != "gh":
            return self._execute(cmd)  # D-196: no read of GitHub, so none is kept

        def whole(proc: subprocess.CompletedProcess[str]) -> str | None:
            return json.dumps({"stdout": proc.stdout, "stderr": proc.stderr}) if proc.returncode == 0 else None

        def back(text: str) -> subprocess.CompletedProcess[str]:
            said = json.loads(text)
            return subprocess.CompletedProcess(cmd, 0, str(said["stdout"]), str(said["stderr"]))

        return self._stored.answer(json.dumps({"command": cmd}), lambda: self._execute(cmd), whole, back)
