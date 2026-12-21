"""Spec 166, O-8: the name of a forge failure to read or write a native relation (a sub-issue, a
blocked-by link). Only the name is taken in 4.0: `scripts/chains.py`'s `Refused` switches to it
when `link` moves in 4.2, and the operation maps it to `FAILED` there"""


class RelationFailed(Exception):
    """The forge refused to read or write the native relation; its first error line"""
