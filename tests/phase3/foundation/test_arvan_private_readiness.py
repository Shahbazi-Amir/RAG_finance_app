"""Regression for the Arvan API starting before its offline worker."""

import importlib.util
from pathlib import Path
import socket
import tempfile
from threading import Event, Thread
import unittest

INFRA = Path(__file__).resolve().parents[3] / "infra/arvan-staging"
SPEC = importlib.util.spec_from_file_location("private_readiness", INFRA / "wait-private-ready.py")
readiness = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(readiness)


class PrivateReadinessTests(unittest.TestCase):
    def test_waits_until_delayed_worker_can_answer_probe(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "worker.sock"
            attempted = Event()
            received = []

            def worker():
                if not attempted.wait(2):
                    return
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
                    listener.bind(str(path))
                    path.chmod(0o700)
                    listener.listen(1)
                    listener.settimeout(2)
                    client, _ = listener.accept()
                    with client, client.makefile("rb") as stream:
                        received.append(stream.readline(64))
                        client.sendall(b'{"ready":true}\n')

            def check(timeout):
                try:
                    return readiness.worker_ready(path, timeout)
                except FileNotFoundError:
                    attempted.set()
                    raise

            thread = Thread(target=worker)
            thread.start()
            try:
                self.assertTrue(readiness.wait_ready(check, 2, interval=0.01))
            finally:
                thread.join(timeout=3)
            self.assertEqual(received, [b'{"probe":true}\n'])

    def test_missing_worker_exhausts_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.sock"
            self.assertFalse(readiness.wait_ready(
                lambda timeout: readiness.worker_ready(path, timeout), 0.05, interval=0.01))

    def test_regular_file_does_not_satisfy_worker_probe(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "worker.sock"
            path.write_text('{"ready":true}\n')
            with self.assertRaisesRegex(ValueError, "UNSAFE_WORKER_SOCKET"):
                readiness.worker_ready(path, 1)

    def test_systemd_readiness_and_tls_gate_are_ordered(self):
        worker = (INFRA / "systemd/rag-arvan-worker.service").read_text()
        api = (INFRA / "systemd/rag-arvan-api.service").read_text()
        deploy = (INFRA / "deploy-arvan.sh").read_text()
        self.assertRegex(worker, r"(?m)^ExecStartPost=.*runuser -u rag-arvan-api .*wait-private-ready\.py worker$")
        self.assertRegex(api, r"(?m)^After=.*rag-arvan-worker\.service$")
        self.assertLess(deploy.index("wait-private-ready.py\" listeners"),
                        deploy.index("protected-profile-check.py\" --smoke-mtls"))
