"""The [environments] section of the config, lifted into `policy.environments` (spec 166 section
1); every name is imported back, so its importers keep working"""

from shipmill.policy.environments import _INCIDENT_LABEL as _INCIDENT_LABEL
from shipmill.policy.environments import _MAX_BAKE as _MAX_BAKE
from shipmill.policy.environments import _MAX_PROBES as _MAX_PROBES
from shipmill.policy.environments import _MAX_ROLLBACK_AFTER as _MAX_ROLLBACK_AFTER
from shipmill.policy.environments import _NAME as _NAME
from shipmill.policy.environments import _PROBE_NAME as _PROBE_NAME
from shipmill.policy.environments import _PROBE_PATH as _PROBE_PATH
from shipmill.policy.environments import _PUSH as _PUSH
from shipmill.policy.environments import _ROLLBACK_AFTER as _ROLLBACK_AFTER
from shipmill.policy.environments import _TAG as _TAG
from shipmill.policy.environments import _WILDCARD as _WILDCARD
from shipmill.policy.environments import Environment as Environment
from shipmill.policy.environments import OperateConfig as OperateConfig
from shipmill.policy.environments import Pointer as Pointer
from shipmill.policy.environments import Probe as Probe
from shipmill.policy.environments import _chain as _chain
from shipmill.policy.environments import _environment as _environment
from shipmill.policy.environments import _health as _health
from shipmill.policy.environments import _probes as _probes
from shipmill.policy.environments import _push as _push
from shipmill.policy.environments import _workflow as _workflow
from shipmill.policy.environments import deployed_from as deployed_from
from shipmill.policy.environments import parse as parse
