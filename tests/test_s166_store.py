"""Spec 166 section 7, build 7 (#3273): `store/` keeps the item cache's tables and codec, the
cache, its file and mounts, the kept answers, the verdict rows and `Kept`, lifted from
`item_cache.py` and `verdict_row.py`; each old module imports the moved names back"""

import ast
import datetime as dt
import inspect
import sqlite3
from pathlib import Path

import pytest

from shipmill import item_cache, verdict_row
from shipmill.domain import ShipmillError
from shipmill.model import ItemRef, StoredVerdict, VerdictKey, VerdictStore
from shipmill.store import Kept, answers, cache, codec, files
from shipmill.store import verdict_row as store_verdict_row

from .test_v2_imports import RE_ALLOWED, SRC, imports, under

T0 = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)
LOCAL = "/dev/disk3s5 on / (apfs, local, journaled)\n"
TRIAGE_READS = ("shipmill.state", "shipmill.item_facts", "shipmill.readings", "shipmill.item_cache")
"""The triage read (`state.triage`), its extraction of an item's facts and texts, the readings
it derives, and the old cache module that reads through them"""


def modules(*packages: str) -> list[Path]:
    return [path for package in packages for path in sorted((SRC / package).rglob("*.py"))]


def opened(tmp_path: Path) -> cache.Cache:
    return cache.Cache(tmp_path / "shipmill", cache.NoReads(), lambda: T0, listed_mounts=LOCAL)


def test_s166_22_store_imports_no_triage_read_and_no_forge_module() -> None:
    """S-166-22 (S-1, S-2): no `store` module imports `forge`, the triage read or its
    extraction, at any depth; the cache reads GitHub through the `Reads` its caller passes and
    a text through its caller's `TextRead`"""
    found = [
        (path.name, imp.target)
        for path in modules("store")
        for imp in imports(SRC, path)
        if under(imp.target, ("shipmill.forge", *TRIAGE_READS))
    ]
    assert found == []
    assert "text" in inspect.signature(cache.Cache).parameters
    assert getattr(cache.Reads, "_is_protocol", False)


def test_s166_22_stored_reads_keeps_an_answer_under_the_key_its_caller_gives(tmp_path: Path) -> None:
    """S-166-22 (S-2): `StoredReads` keeps an answer under the key its caller gives, read through
    the runner its caller passes; it takes no runner of its own, and an answer its caller calls
    not whole is returned and kept not"""
    assert list(inspect.signature(answers.StoredReads).parameters) == ["cache", "max_age"]
    store = opened(tmp_path)
    try:
        stored = answers.StoredReads(store)
        reads: list[str] = []

        def read() -> str:
            reads.append("read")
            return "the answer"

        def whole(said: str) -> str:
            return said.upper()

        assert stored.answer("the caller's key", read, whole, str.lower) == "the answer"
        assert stored.answer("the caller's key", read, whole, str.lower) == "the answer"
        assert reads == ["read"]
        assert store.answer("the caller's key", answers.ANSWER_AGE) == "THE ANSWER"
        assert stored.answer("another key", read, lambda said: None, str.lower) == "the answer"
        assert store.answer("another key", answers.ANSWER_AGE) is None
        with pytest.raises(ValueError, match="at most"):
            answers.StoredReads(store, answers.ANSWER_AGE + dt.timedelta(seconds=1))
    finally:
        store.close()
    db = sqlite3.connect(tmp_path / "shipmill" / files.NAME)
    keys = [row[0] for row in db.execute("SELECT key FROM answers")]
    db.close()
    assert keys == ["the caller's key"]


def test_s166_22_the_old_reads_keep_their_answers_under_the_same_keys(tmp_path: Path) -> None:
    """S-166-2: `item_cache.StoredReads`, the caller that holds the triage rules' runners, keeps
    each answer under the key it kept it under before the lift, so an existing cache still serves
    it"""
    store = item_cache.Cache(tmp_path / "shipmill", item_cache.NoReads(), lambda: T0, listed_mounts=LOCAL)
    try:
        stored = item_cache.StoredReads(store, run=lambda query, variables: {"data": {"n": 1}})
        assert stored.run("{ tags }", {"owner": "acme"}) == {"data": {"n": 1}}
        assert stored.kept("host-login", lambda: "amy") == "amy"
    finally:
        store.close()
    db = sqlite3.connect(tmp_path / "shipmill" / files.NAME)
    keys = sorted(row[0] for row in db.execute("SELECT key FROM answers"))
    db.close()
    assert keys == ['{"graphql": "{ tags }", "variables": {"owner": "acme"}}', '{"read": "host-login"}']


def test_s166_23_verdict_row_is_in_store() -> None:
    """S-166-23 (S-3): the verdicts table's codec is `store.verdict_row`, its table among the
    cache's; `verdict_row.py` declares nothing and imports each name back as the same object"""
    assert store_verdict_row.TABLE in codec.TABLES
    old = ast.parse((SRC / "verdict_row.py").read_text(encoding="utf-8"))
    assert not [n for n in old.body if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Assign))]
    for name in ("COLUMNS", "TABLE", "encode", "decode", "matching", "threads", "pull_key", "key_json"):
        assert getattr(verdict_row, name) is getattr(store_verdict_row, name), name


def test_s166_23_store_files_holds_the_file_and_mount_checks(tmp_path: Path) -> None:
    """S-166-23 (S-9): `store.files` holds the cache's file name, the synced-folder check and
    `mount`'s lines, and it and every other `store` module that imports `re` is on `RE_ALLOWED`"""
    assert files.FILE.fullmatch(files.NAME) and files.NAME.removeprefix("items-v") == f"{codec.SCHEMA}.db"
    assert files.mount_type(Path("/"), LOCAL) == "apfs"
    assert files.mount_type(Path("/"), "server:/x / nfs4 rw 0 0\n") == "nfs4"
    assert files.synced(Path("/Users/amy/Dropbox/repo"), LOCAL) is not None
    assert files.synced(tmp_path, LOCAL) is None
    for name in ("NAME", "FILE", "SYNCED", "NETWORK", "mount_type", "mounts", "synced", "state_folder", "sweep"):
        assert getattr(item_cache, name) is getattr(files, name), name
    users = {imp.module for path in modules("store") for imp in imports(SRC, path) if under(imp.target, ("re",))}
    assert "shipmill.store.files" in users
    assert users <= {module for module, _ in RE_ALLOWED}


def test_s166_23_no_read_in_store_or_forge_takes_a_marker() -> None:
    """S-166-23 (S-8): no function of `store` or `forge` takes a `marker` parameter, and
    `GitHubReads`, which `forge` takes over, dropped its unused one"""
    for path in modules("store", "forge"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                named = [a.arg for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)]
                assert "marker" not in named, (path.name, node.name)
    assert "marker" not in inspect.signature(item_cache.GitHubReads).parameters


def test_s166_the_verdict_store_is_a_kept_judgment(tmp_path: Path) -> None:
    """Spec 166 section 7: `store.Kept[Key, Value]` is the interface of a kept judgment, and the
    cache's verdict store implements it, the one kept judgment"""
    assert getattr(Kept, "_is_protocol", False)
    store = opened(tmp_path)
    try:
        kept: Kept[VerdictKey, StoredVerdict] = store
        verdicts: VerdictStore = store
        assert kept.get(ItemRef("acme/widget", 7), _key()) is None
        assert verdicts.threads(ItemRef("acme/widget", 7)) == ()
    finally:
        store.close()


def test_s166_the_old_cache_reads_texts_as_the_triage_read_does(tmp_path: Path) -> None:
    """S-166-2: `item_cache.Cache` is the store's cache with the triage read's extraction, so it
    follows shipmill's own writes as before; the store's cache given none follows none"""
    old = item_cache.Cache(tmp_path / "old", item_cache.NoReads(), lambda: T0, listed_mounts=LOCAL)
    bare = opened(tmp_path)
    try:
        assert isinstance(old, cache.Cache)
        author = item_cache.author_of(["amy", "OWNER", False])
        ref = ItemRef("acme/widget", 7)
        assert old.extract(ref, "plain prose", author, T0) == (False, (), (), ())
        with pytest.raises(ShipmillError, match="no text extraction"):
            bare.extract(ref, "plain prose", author, T0)
    finally:
        old.close()
        bare.close()


def _key() -> VerdictKey:
    pull = ItemRef("acme/widget", 7)
    return VerdictKey(pull, "a" * 40, None, T0, (), None, "b" * 40, ("shipmill 1.0",), ())
