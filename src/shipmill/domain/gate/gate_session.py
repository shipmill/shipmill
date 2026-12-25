"""The two texts the gate's records name a session and its work by (spec 173, slice 9; spec 166, rows 3
and 9). Each is a `str`, so a record prints, compares and is written as it always was"""


class GateSession(str):
    """The id a session is recorded under: a headless session's UUID, or the short id `claude --bg` prints
    for an interactive one, so it is any text. `domain.items.origin.SessionId` is another thing: the
    `Shipmill-Session` line's value, a UUID or none"""

    __slots__ = ()


class ItemLine(str):
    """The item a session was handed, as a watch row's brief says it: `ISSUES NEW #12`"""

    __slots__ = ()
