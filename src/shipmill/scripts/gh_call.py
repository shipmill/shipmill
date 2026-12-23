"""One way every shipmill script runs gh: its logic moved into `shipmill.forge.gh_call` (spec 166,
F-6), which docs/retry-policy.md (D-174) describes. This module stays a shim: it is that module
itself, registered under this name too, so `from shipmill.scripts import gh_call`, `shipmill
script gh-call` and the skill's gh_call.py, which every skill script loads, all get the one
module, its names as the same objects and a rebinding of them seen through each (S-148-4)."""

import sys

from shipmill.forge import gh_call as _lifted
from shipmill.forge.gh_call import GH_BUDGET_WAITED as GH_BUDGET_WAITED
from shipmill.forge.gh_call import GH_CLIENT_ERROR as GH_CLIENT_ERROR
from shipmill.forge.gh_call import GH_FIELDS as GH_FIELDS
from shipmill.forge.gh_call import GH_LIMIT_NAMED as GH_LIMIT_NAMED
from shipmill.forge.gh_call import GH_LIMIT_STATUS as GH_LIMIT_STATUS
from shipmill.forge.gh_call import GH_LIMIT_WAIT as GH_LIMIT_WAIT
from shipmill.forge.gh_call import GH_LIMITED as GH_LIMITED
from shipmill.forge.gh_call import GH_NO_INCLUDE as GH_NO_INCLUDE
from shipmill.forge.gh_call import GH_PAUSE as GH_PAUSE
from shipmill.forge.gh_call import GH_RERUN as GH_RERUN
from shipmill.forge.gh_call import GH_STATUS_LINE as GH_STATUS_LINE
from shipmill.forge.gh_call import GH_TRANSIENT as GH_TRANSIENT
from shipmill.forge.gh_call import Execute as Execute
from shipmill.forge.gh_call import Response as Response
from shipmill.forge.gh_call import api_method as api_method
from shipmill.forge.gh_call import environ as environ
from shipmill.forge.gh_call import environ_with as environ_with
from shipmill.forge.gh_call import environment as environment
from shipmill.forge.gh_call import executing as executing
from shipmill.forge.gh_call import gh_read as gh_read
from shipmill.forge.gh_call import included as included
from shipmill.forge.gh_call import includes as includes
from shipmill.forge.gh_call import is_gh as is_gh
from shipmill.forge.gh_call import limit_wait as limit_wait
from shipmill.forge.gh_call import main as main
from shipmill.forge.gh_call import named as named
from shipmill.forge.gh_call import placed as placed
from shipmill.forge.gh_call import placed_cwd as placed_cwd
from shipmill.forge.gh_call import run as run
from shipmill.forge.gh_call import script_caller as script_caller
from shipmill.forge.gh_call import seconds_until as seconds_until
from shipmill.forge.gh_call import spawn as spawn
from shipmill.forge.gh_call import split_response as split_response
from shipmill.forge.gh_call import transient as transient
from shipmill.forge.gh_call import working as working

sys.modules[__name__] = _lifted  # the importer of this name gets the lifted module itself
