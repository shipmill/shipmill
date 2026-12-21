"""v2's domain (spec 166 section 4): the concepts the Foundation lists, as typed values and pure
functions. It imports nothing of shipmill's outside itself, starts no process, opens no socket or
database, and reads neither the clock nor the environment: the clock is an argument
(`tests/test_v2_imports.py` holds this)"""

from shipmill.domain.errors import ShipmillError as ShipmillError
