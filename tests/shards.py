"""The suite split into groups CI runs as parallel jobs (#2510): `pytest --shard N/M` keeps the
tests of group N of M and deselects the rest"""

import zlib
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Shard:
    """Group `index` of `count`, both counted from 1"""

    index: int
    count: int

    def __post_init__(self) -> None:
        if not 1 <= self.index <= self.count:
            raise ValueError(f"a shard is N/M with 1 <= N <= M, not {self.index}/{self.count}")

    @classmethod
    def parse(cls, text: str) -> Shard:
        index, sep, count = text.partition("/")
        if not sep or not index.isdecimal() or not count.isdecimal():
            raise ValueError(f"a shard is N/M, such as 2/4, not {text!r}")
        return cls(int(index), int(count))

    def holds(self, nodeid: str) -> bool:
        """Whether the test of this node id is in the group: a crc32 of the id, the same in every
        process and xdist worker (unlike `hash`), and stored nowhere, so no list goes stale"""
        return zlib.crc32(nodeid.encode("utf-8")) % self.count == self.index - 1
