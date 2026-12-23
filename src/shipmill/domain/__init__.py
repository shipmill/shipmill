"""v2's domain (spec 166 section 4): the concepts the Foundation lists, as typed values and pure
functions. It imports nothing of shipmill's outside itself, starts no process, opens no socket or
database, and reads neither the clock nor the environment: the clock is an argument
(`tests/test_v2_imports.py` holds this). `triage_states` alone still reads two old modules,
through `ALLOWED`, so this package doesn't import it.

The protocols `ops` reaches the outside through (section 2) and the start predicate's clause are
exported here (S-166-10)"""

from shipmill.domain.clause import Clause as Clause
from shipmill.domain.errors import ShipmillError as ShipmillError
from shipmill.domain.hub import Hub as Hub
from shipmill.domain.repo_reads import RepoReads as RepoReads
from shipmill.domain.source import ItemSource as ItemSource
from shipmill.domain.verdict import VerdictStore as VerdictStore
