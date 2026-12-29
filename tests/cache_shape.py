"""The shape of what the item cache keeps, which a test pins to its schema number"""

import re
import typing
from dataclasses import fields
from enum import StrEnum

from shipmill.domain.items import goal
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.verdict import StoredVerdict, VerdictKey
from shipmill.store.codec import TABLES


def own_types(hint: object) -> list[type]:
    """The classes of shipmill's own a resolved hint names, at any depth"""
    found = [hint] if isinstance(hint, type) and hint.__module__.startswith("shipmill.") else []
    return found + [one for arg in typing.get_args(hint) for one in own_types(arg)]


def fingerprint() -> list[str]:
    """S-158-4: the shape a row's facts take, each record's fields and their types, nested, and
    every table's columns: a test pins it to SCHEMA, so a change fails until SCHEMA is raised"""
    found: list[str] = [f"table: {table}" for table in TABLES]
    # S-161 section 8: a goal row's facts too; S-159-7: a verdicts row's key and verdict
    todo: list[type] = [ItemFacts, goal.GoalFacts, VerdictKey, StoredVerdict]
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
            for nested in own_types(hints[f.name]):
                if hasattr(nested, "__dataclass_fields__"):
                    todo.append(nested)
                elif issubclass(nested, StrEnum):
                    found.append(f"{nested.__name__}: {sorted(v.value for v in nested)}")
    return sorted(set(found))
