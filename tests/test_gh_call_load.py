"""The package's gh_call loader hands every thread the whole module (#2129)"""

import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from shipmill import gh_call

# a script whose top level takes long enough for a second thread to ask for it meanwhile
SLOW = "import time\n\ntime.sleep(0.3)\n\n\ndef run():\n    return 'ran'\n"


def test_two_threads_loading_at_once_both_get_its_functions(tmp_path: Path) -> None:
    script = tmp_path / "slow.py"
    script.write_text(SLOW, encoding="utf-8")
    name = "shipmill_test_gh_call_slow"
    start = threading.Barrier(2)

    def load(_: int) -> object:
        start.wait()
        return gh_call.load(name, script).run()

    try:
        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(load, range(2))) == ["ran", "ran"]
    finally:
        sys.modules.pop(name, None)


def test_a_load_that_fails_registers_nothing(tmp_path: Path) -> None:
    script = tmp_path / "broken.py"
    script.write_text("raise RuntimeError('broken')\n", encoding="utf-8")
    name = "shipmill_test_gh_call_broken"
    with pytest.raises(RuntimeError, match="broken"):
        gh_call.load(name, script)
    assert name not in sys.modules
