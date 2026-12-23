"""`present.Result` (spec 166 section 3, P-2): what the renderer prints, a dataclass of fields. It
is a protocol, not a base class, so a result type of any layer (`ops.Result`, `domain`'s
`ItemGraph`) is one without importing `present`, and `present` imports no result type"""

from dataclasses import Field
from typing import Any, ClassVar, Protocol


class Result(Protocol):
    """A result: a dataclass instance, whose fields are the answer"""

    __dataclass_fields__: ClassVar[dict[str, Field[Any]]]
