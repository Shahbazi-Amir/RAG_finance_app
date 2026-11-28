"""Bounded startup waits. Security assertions run separately after readiness."""

import argparse
import os
from pathlib import Path
import socket
import stat
import sys
import time


def worker_ready(path, timeout):
    info = path.lstat()
    if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o077):
        raise ValueError("UNSAFE_WORKER_SOCKET")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(timeout)
        connection.connect(str(path))
        connection.sendall(b'{"probe":true}\n')
        with connection.makefile("rb") as stream:
            return stream.readline(64) == b'{"ready":true}\n'


def listeners_ready(timeout):
    deadline = time.monotonic() + timeout
    for port in (18443, 18444):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        with socket.create_connection(("127.0.0.1", port), timeout=remaining):
            pass
    return True


def wait_ready(check, timeout, interval=0.25):
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            if check(min(1.0, remaining)):
                return True
        except (FileNotFoundError, ConnectionRefusedError, TimeoutError):
            pass
        time.sleep(min(interval, max(0, deadline - time.monotonic())))
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("worker", "listeners"))
    args = parser.parse_args()
    if args.target == "worker":
        def check(timeout):
            return worker_ready(Path("/run/rag-arvan-worker/retrieval.sock"), timeout)
        budget = 120
    else:
        check, budget = listeners_ready, 30
    try:
        ready = wait_ready(check, budget)
    except (OSError, ValueError):
        ready = False
    if not ready:
        print(f"PRIVATE_READINESS_FAILED target={args.target}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
