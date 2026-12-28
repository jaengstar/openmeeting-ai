import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from server import shutdown

ROOT = Path(__file__).resolve().parents[1]
CHILD = """
import sys, time
try:
    print("up", flush=True)
    time.sleep(60)
except KeyboardInterrupt:
    time.sleep(1)
    open(sys.argv[1], "w").close()
"""


class ShutdownTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "POSIX process groups")
    def test_launcher_waits_for_server_cleanup_after_ctrl_c(self):
        with TemporaryDirectory() as folder:
            marker = Path(folder)/"cleaned"
            code = "import sys, run_meet; sys.exit(run_meet.launch([sys.executable,'-c',*sys.argv[1:]]))"
            parent = subprocess.Popen([sys.executable,"-c",code,CHILD,str(marker)],cwd=ROOT,
                                      stdout=subprocess.PIPE,start_new_session=True)
            with parent:
                parent.stdout.readline()
                os.killpg(parent.pid,signal.SIGINT)
                time.sleep(.3)
                os.killpg(parent.pid,signal.SIGWINCH)  # Unrelated signals do not end the wait.
                parent.wait(10)
            self.assertTrue(marker.exists())

    def test_revokes_even_while_an_answer_streams(self):
        lock = threading.Lock()
        lock.acquire()
        plan = Mock(lock=lock,attempt={"ticket":"t"})
        plan.cancel.side_effect = lambda ticket: lock.release()
        plan.logout.return_value = {}
        shutdown(SimpleNamespace(participant=None,plan=plan))
        plan.cancel.assert_called_once_with("t")
        plan.logout.assert_called_once()
