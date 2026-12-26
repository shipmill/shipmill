"""What the tests take of the old gate's own, `shipmill/gate.py`, in one place: they import it here and nowhere else
(spec 173, slice 18). The switch deletes that module and writes here what the old cases still read of a tick, over
v2's report. Slice 22 deletes this file with the cases"""

from shipmill.gate import AUTH as AUTH
from shipmill.gate import CONFIG_COPY as CONFIG_COPY
from shipmill.gate import DRY_RUN_FIX as DRY_RUN_FIX
from shipmill.gate import STATE_FILES as STATE_FILES
from shipmill.gate import Decision as Decision
from shipmill.gate import Every as Every
from shipmill.gate import Prechecker as Prechecker
from shipmill.gate import SessionEnv as SessionEnv
from shipmill.gate import SessionStart as SessionStart
from shipmill.gate import Ticked as Ticked
from shipmill.gate import bucket_held as bucket_held
from shipmill.gate import busy as busy
from shipmill.gate import cleared_pulls as cleared_pulls
from shipmill.gate import decide as decide
from shipmill.gate import decision_fix as decision_fix
from shipmill.gate import end_step as end_step
from shipmill.gate import held_items as held_items
from shipmill.gate import history_step as history_step
from shipmill.gate import host_login as host_login
from shipmill.gate import known_queued as known_queued
from shipmill.gate import limit_status as limit_status
from shipmill.gate import load_tick as load_tick
from shipmill.gate import prechecked as prechecked
from shipmill.gate import prune_step as prune_step
from shipmill.gate import pruner as pruner
from shipmill.gate import pull_waits as pull_waits
from shipmill.gate import record_tick as record_tick
from shipmill.gate import run_command as run_command
from shipmill.gate import run_state as run_state
from shipmill.gate import state_scripts as state_scripts
from shipmill.gate import still_working as still_working
from shipmill.gate import tick_hold as tick_hold
from shipmill.gate import tick_lines as tick_lines
from shipmill.gate import tick_record as tick_record
from shipmill.gate import tick_state as tick_state
from shipmill.gate import tick_waits as tick_waits
from shipmill.gate import to_stderr as to_stderr
from shipmill.gate import utc_now as utc_now
from shipmill.gate import walked_decision as walked_decision
from shipmill.gate import watch_state as watch_state
