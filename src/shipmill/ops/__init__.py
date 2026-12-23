"""v2's operations (spec 166 section 5): the base types every operation shares, `Code`,
`Refusal`, `Refused`, `Done`, `Result` and `Failure`, lifted from `operations.py` in 4.0's fifth pull
request; the operation families move here in 4.2. It imports only `domain`, `policy` and itself"""

from shipmill.ops.done import Done as Done
from shipmill.ops.done import checked as checked
from shipmill.ops.refusal import RULES as RULES
from shipmill.ops.refusal import Code as Code
from shipmill.ops.refusal import Next as Next
from shipmill.ops.refusal import Refusal as Refusal
from shipmill.ops.refusal import Refused as Refused
from shipmill.ops.refusal import collect as collect
from shipmill.ops.refusal import refuse as refuse
from shipmill.ops.result import Failure as Failure
from shipmill.ops.result import Result as Result
