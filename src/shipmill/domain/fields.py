"""Spec 161 (review F-5): the field checks the goal's and the graph's answers run in
`__post_init__`, so a field holds its declared type, lifted from `model.py` (spec 166 build 4)"""


def typed(owner: object, name: str, value: object, kinds: type | tuple[type, ...], optional: bool = False) -> None:
    """An answer's field holds its declared type, or None where it may"""
    if optional and value is None:
        return
    if isinstance(value, bool) and bool not in (kinds if isinstance(kinds, tuple) else (kinds,)):
        raise ValueError(f"{owner}: {name} is no {kinds}, got {value!r}")
    if not isinstance(value, kinds):
        raise ValueError(f"{owner}: {name} is {'None or ' if optional else ''}a {kinds}, got {value!r}")


def items(owner: object, name: str, value: object, kind: type) -> None:
    """A tuple field holds its declared items alone"""
    if not isinstance(value, tuple) or not all(isinstance(v, kind) and not isinstance(v, bool) for v in value):
        raise ValueError(f"{owner}: {name} is a tuple of {kind.__name__}, got {value!r}")
