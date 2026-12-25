"""v2's operations (spec 166 section 5): the base types every operation shares, `Code`,
`Refusal`, `Refused`, `Done`, `Result` and `Failure`, and what a write gives back, `Effect` or
`Partial`. An operation family is a module of its own here. It imports only `domain`, `policy` and
itself"""

from shipmill.ops.done import NOTHING as NOTHING
from shipmill.ops.done import Done as Done
from shipmill.ops.done import checked as checked
from shipmill.ops.effect import Effect as Effect
from shipmill.ops.effect import Partial as Partial
from shipmill.ops.effect import Recorded as Recorded
from shipmill.ops.effect import Writes as Writes
from shipmill.ops.effect import failed as failed
from shipmill.ops.effect import reported as reported
from shipmill.ops.refusal import Code as Code
from shipmill.ops.refusal import Next as Next
from shipmill.ops.refusal import Refusal as Refusal
from shipmill.ops.refusal import Refused as Refused
from shipmill.ops.refusal import collect as collect
from shipmill.ops.refusal import refuse as refuse
from shipmill.ops.result import Failure as Failure
from shipmill.ops.result import Result as Result
