"""Spec 159, section 3: the one codec between a `model.StoredVerdict` with its `model.VerdictKey`
and a row of the item cache's `verdicts` table, as `store.codec` is for facts. Spec 166 (S-3)
lifted it from `verdict_row.py` into `store/` with the cache; `verdict_row.py` imports it back.

A row is keyed by its pull request's `model.ItemRef` string form, the repo folded as `ItemRef`
compares it, and holds the key in canonical JSON, the verdict word, its reason lines and `--json`
refusals as the run printed them before the land window's step, its held labels and the window's
`last_held_merge`, and `judged_at`. Every column is written from its model type and parsed back by
that type's parser, and a value the type refuses is refused. It imports neither the cache nor
`sqlite3` (S-159-15).
"""

import datetime as dt
import json
from collections.abc import Mapping
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.verdict import VERDICT_KEY_SCHEMA, BaseHead, StoredRefusal, StoredVerdict, VerdictKey
from shipmill.domain.reference import ItemRef

COLUMNS = ("pull", "repo", "key", "word", "lines", "refusals", "held", "last_held_merge", "judged_at")
TABLE = (
    "CREATE TABLE IF NOT EXISTS verdicts (pull TEXT PRIMARY KEY, repo TEXT NOT NULL, key TEXT NOT NULL,"
    " word TEXT NOT NULL, lines TEXT NOT NULL, refusals TEXT NOT NULL, held TEXT NOT NULL, last_held_merge TEXT,"
    " judged_at TEXT NOT NULL)"
)


def pull_key(pull: ItemRef) -> str:
    """A row's key: its ItemRef's one string form, the repo folded as ItemRef compares it"""
    return f"{pull.key[0]}#{pull.key[1]}"


def stamp(at: dt.datetime) -> str:
    return at.astimezone(dt.UTC).isoformat()


def moment(text: object, what: str) -> dt.datetime:
    if not isinstance(text, str):
        raise ShipmillError(f"the verdict store's {what} is no time: {text!r}")
    found = dt.datetime.fromisoformat(text)
    if found.utcoffset() != dt.timedelta(0):
        raise ShipmillError(f"the verdict store's {what} is no time in UTC: {text!r}")
    return found


def rollup(value: object) -> Rollup | None:
    if value is not None and not isinstance(value, str):
        raise ShipmillError(f"the verdict store holds a rollup state that is no word: {value!r}")
    return None if value is None else Rollup(value)


def key_record(key: VerdictKey) -> dict[str, object]:
    base = key.base
    based = None if base is None else {"branch": base.branch, "commit": base.commit, "rollup": base.rollup}
    return {
        "schema": key.schema,
        "pull": str(key.pull),
        "head": key.head,
        "checks": None if key.checks is None else key.checks.value,
        "updated": stamp(key.updated),
        "threads": [[str(ref), stamp(at)] for ref, at in key.threads],
        "base": based,
        "policy": key.policy,
        "rules": list(key.rules),
        "args": list(key.args),
    }


def key_json(key: VerdictKey) -> str:
    """S-159-1: the key's canonical JSON, its parts in one order and nothing else"""
    return json.dumps(key_record(key), sort_keys=True, separators=(",", ":"))


def key_of(text: str) -> VerdictKey:
    """S-159-1: a key back from its canonical JSON; a part missing, unknown, or of a shape its type
    refuses is refused"""
    try:
        record = json.loads(text)
        if not isinstance(record, dict) or set(record) != set(key_record_names()):
            raise ShipmillError(f"the verdict store holds a key that is no key record: {text[:200]!r}")
        base = record["base"]
        if base is not None and (not isinstance(base, dict) or set(base) != {"branch", "commit", "rollup"}):
            raise ShipmillError(f"the verdict store holds a key whose base is no record: {base!r}")
        threads = record["threads"]
        if not isinstance(threads, list) or not all(isinstance(t, list) and len(t) == 2 for t in threads):
            raise ShipmillError(f"the verdict store holds a key whose threads are no pairs: {threads!r}")
        return VerdictKey(
            ItemRef.parse(record["pull"]),
            record["head"],
            rollup(record["checks"]),
            moment(record["updated"], "key's updated"),
            tuple((ItemRef.parse(ref), moment(at, "key's thread time")) for ref, at in threads),
            None if base is None else BaseHead(base["branch"], base["commit"], rollup(base["rollup"])),
            record["policy"],
            tuple(words(record["rules"], "rules")),
            tuple(words(record["args"], "args")),
            record["schema"],
        )
    except (ValueError, KeyError, TypeError) as error:
        raise ShipmillError(f"the verdict store's key doesn't parse: {error!r}") from error


def key_record_names() -> tuple[str, ...]:
    return ("schema", "pull", "head", "checks", "updated", "threads", "base", "policy", "rules", "args")


def words(value: object, what: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(w, str) for w in value):
        raise ShipmillError(f"the verdict store's {what} are no list of words: {value!r}")
    return value


def refusal_record(refusal: StoredRefusal) -> dict[str, str | None]:
    return {
        "code": refusal.code,
        "rule": refusal.rule,
        "message": refusal.message,
        "fix": refusal.fix,
        "next": refusal.next,
    }


def refusal_of(record: object) -> StoredRefusal:
    """A refusal as `pr_gate.py --json` prints it (spec 154): code, rule, message, fix and next"""
    if not isinstance(record, dict) or set(record) != {"code", "rule", "message", "fix", "next"}:
        raise ShipmillError(f"the verdict store holds a refusal that is no record: {record!r}")
    code, rule, message, fix, step = (record[k] for k in ("code", "rule", "message", "fix", "next"))
    texts = (code, message, step)
    if not all(isinstance(t, str) for t in texts) or not all(t is None or isinstance(t, str) for t in (rule, fix)):
        raise ShipmillError(f"the verdict store holds a refusal of another shape: {record!r}")
    return StoredRefusal(code, rule, message, fix, step)


def encode(pull: ItemRef, key: VerdictKey, verdict: StoredVerdict) -> dict[str, object]:
    """S-159-16: a verdict and its key as their `verdicts` row; a key of another pull request is
    refused"""
    if key.pull != pull:
        raise ShipmillError(f"{pull}'s verdict is kept under its own key, got {key.pull}'s")
    return {
        "pull": pull_key(pull),
        "repo": pull.repo.casefold(),
        "key": key_json(key),
        "word": verdict.word,
        "lines": json.dumps(list(verdict.lines)),
        "refusals": json.dumps([refusal_record(r) for r in verdict.refusals]),
        "held": json.dumps(list(verdict.held)),
        "last_held_merge": None if verdict.last_held_merge is None else stamp(verdict.last_held_merge),
        "judged_at": stamp(verdict.judged_at),
    }


def decode(row: Mapping[str, Any]) -> tuple[VerdictKey, StoredVerdict]:
    """S-159-16: a `verdicts` row back into its key and verdict, every column parsed by its type's
    parser; a value the type refuses is refused, as a ReleaseError naming the row"""
    try:
        key = key_of(str(row["key"]))
        if pull_key(key.pull) != row["pull"]:
            raise ShipmillError(f"the verdict store's row {row['pull']} holds the key of {key.pull}")
        lines = json.loads(row["lines"])
        refusals = json.loads(row["refusals"])
        held = json.loads(row["held"])
        if not isinstance(refusals, list):
            raise ShipmillError(f"the verdict store's refusals are no list: {refusals!r}")
        last = row["last_held_merge"]
        verdict = StoredVerdict(
            row["word"],
            tuple(words(lines, "lines")),
            tuple(refusal_of(r) for r in refusals),
            tuple(words(held, "held labels")),
            None if last is None else moment(last, "last_held_merge"),
            moment(row["judged_at"], "judged_at"),
        )
        return key, verdict
    except (ValueError, KeyError, TypeError) as error:
        raise ShipmillError(f"the verdict store's row {row.get('pull')} doesn't parse: {error!r}") from error


def schema_of(row: Mapping[str, Any]) -> object:
    """The key schema a row's key names, read before its parts, which another schema may change; a
    key that is no JSON object is refused, naming the row, never read as another schema (#3076
    F-5)"""
    text = str(row["key"])
    try:
        record = json.loads(text)
    except ValueError:
        record = None
    if not isinstance(record, dict):
        raise ShipmillError(f"the verdict store's row {row['pull']} holds a key that is no JSON object: {text[:200]!r}")
    return record.get("schema")


def threads(row: Mapping[str, Any] | None) -> tuple[ItemRef, ...]:
    """Section 5: the items a row's key names as its threads; none for no row or another schema"""
    if row is None or schema_of(row) != VERDICT_KEY_SCHEMA:
        return ()
    stored, _ = decode(row)
    return tuple(ref for ref, _ in stored.threads)


def matching(row: Mapping[str, Any] | None, key: VerdictKey) -> StoredVerdict | None:
    """Section 5: the row's verdict when its key equals key part for part, else None; a key of
    another schema matches none, whatever its parts (section 7: it is replaced, never migrated)"""
    if row is None or schema_of(row) != VERDICT_KEY_SCHEMA:
        return None
    stored, verdict = decode(row)
    return verdict if stored == key else None
