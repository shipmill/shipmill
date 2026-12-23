"""The config's top-level `requires` (spec 031), lifted into `policy.requires` (spec 166 section 6,
R-1); every name is imported back, so its importers keep working"""

from shipmill.policy.requires import _BOUND as _BOUND
from shipmill.policy.requires import FILE as FILE
from shipmill.policy.requires import KEY as KEY
from shipmill.policy.requires import Requires as Requires
from shipmill.policy.requires import check as check
from shipmill.policy.requires import invalid as invalid
from shipmill.policy.requires import running as running
from shipmill.policy.requires import unmet as unmet
