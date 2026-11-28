"""Exercise the installed worker unit's IPC directory permissions."""

import grp
import os
from pathlib import Path
import pwd
import re
import shlex
import socket
import stat
import subprocess
import tempfile
import unittest

INFRA = Path(__file__).resolve().parents[3] / "infra/arvan-staging"


class WorkerSocketPermissionsTests(unittest.TestCase):
    def test_render_keeps_ipc_private_and_preserves_readiness(self):
        deploy = (INFRA / "deploy-arvan.sh").read_text()
        render = re.search(r"(?ms)^render_worker_unit\(\) \{.*?^\}", deploy)[0]
        template = INFRA / "systemd/rag-arvan-worker.service"
        unit = subprocess.check_output(
            ["bash", "-c", render + '\nrender_worker_unit "$1"', "fixture", str(template)],
            text=True,
        )
        self.assertNotIn("RuntimeDirectory=", unit)
        self.assertIn("ExecStartPost=", unit)
        self.assertIn("wait-private-ready.py worker", unit)
        line = next(line for line in unit.splitlines() if line.startswith(
            "ExecStartPre=/usr/bin/install "))
        self.assertEqual(shlex.split(line.split("=", 1)[1]), [
            "/usr/bin/install", "-d", "-m", "0700", "-o", "rag-arvan-api",
            "-g", "rag-arvan-api", "/run/rag-arvan-worker",
        ])

        with tempfile.TemporaryDirectory() as directory:
            ipc = Path(directory) / "ipc"
            ipc.mkdir(mode=0)
            path = ipc / "worker.sock"

            with socket.socket(socket.AF_UNIX) as listener:
                if os.geteuid() != 0:
                    with self.assertRaises(PermissionError):
                        listener.bind(str(path))
                # Use the same command and permissions under the local fixture
                # account. The staged unit uses rag-arvan-api for both fields.
                subprocess.run([
                    "/usr/bin/install", "-d", "-m", "0700",
                    "-o", pwd.getpwuid(os.geteuid()).pw_name,
                    "-g", grp.getgrgid(os.getegid()).gr_name, str(ipc),
                ], check=True)
                self.assertEqual(stat.S_IMODE(ipc.stat().st_mode), 0o700)
                self.assertEqual(ipc.stat().st_uid, os.geteuid())
                listener.bind(str(path))
                self.assertTrue(path.is_socket())
