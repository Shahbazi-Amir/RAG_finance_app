"""Offline persistent V4 worker over inherited pipes; no public socket."""

import argparse
import os
from contextlib import ExitStack, redirect_stdout
import hashlib
import json
from pathlib import Path
import resource
import runpy
import signal
import socketserver
import sys
import time

ENGINE_SHA = "91a1a34628f221f7f8bc892a0fb6a917328817dae1328856d84aad7f880f406e"
MAX_LINE = 16384


def emit(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def terminate(*_):
    raise SystemExit(143)


def run(args):
    source = args.engine.read_bytes()
    if hashlib.sha256(source).hexdigest() != ENGINE_SHA:
        raise ValueError("ENGINE_PIN_MISMATCH")
    with ExitStack() as resources:
        _run(args, source, resources)


def _run(args, source, resources):
    started = time.monotonic()
    with redirect_stdout(sys.stderr):
        if os.environ.get("NB23_CP45_STARTUP_STATE") == "1":
            from worker_startup_state import prepare_engine

            engine = prepare_engine(source.decode(), args.engine,
                                    spec03e=os.environ.get("NB23_SPEC03E") == "1")
        else:
            engine = runpy.run_path(str(args.engine))
    try:
        with redirect_stdout(sys.stderr):
            counts = engine["d08_worker_initialize"](args.repo, args.artifacts)
            if "_prepare_cp45_retrieval" in engine:
                from worker_startup_state import initialize_retrieval

                initialize_retrieval(engine, args.repo, args.artifacts, resources)
        if counts != {"E5": 1, "ONNX_SESSION": 1, "TOKENIZER": 1}:
            raise RuntimeError("INVALID_CONSTRUCTION_COUNTS")
        emit(event="ready", seconds=time.monotonic()-started, constructions=counts,
             rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        if getattr(args, "socket", None):
            serve_retrieval(args, engine)
            return
        while line := sys.stdin.buffer.readline(MAX_LINE + 1):
            if len(line) > MAX_LINE:
                raise ValueError("REQUEST_TOO_LARGE")
            request = json.loads(line)
            if not isinstance(request, dict) or set(request) != {"attempt_id", "question"}:
                raise ValueError("INVALID_REQUEST")
            entered, cpu = time.monotonic(), time.process_time()
            with redirect_stdout(sys.stderr):
                result = engine["answer_question"](
                    request["question"], repo_root=args.repo,
                    artifacts_root=args.artifacts, request_id=request["attempt_id"],
                    dispatch=False,
                )
            if result["status"] != "CONTEXT_READY" or result["generation_calls"] != 0:
                raise RuntimeError("INVALID_RESULT")
            emit(event="result", attempt_id=request["attempt_id"],
                 seconds=time.monotonic()-entered, cpu_seconds=time.process_time()-cpu,
                 rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, result=result)
    finally:
        engine["d08_worker_close"]()
        emit(event="closed")


def serve_retrieval(args, engine):
    """One serial retrieval service on a private, bind-mounted Unix socket."""
    import re

    fingerprint_input = b"".join(path.read_bytes() for path in (
        args.engine, Path(__file__), Path(__file__).with_name("worker_startup_state.py")
    ))
    if os.environ.get("NB23_CP45_STARTUP_STATE") == "1" and os.environ.get("NB23_SPEC03E") == "1":
        fingerprint_input += b"\0SPEC-03E"
    version = hashlib.sha256(fingerprint_input).hexdigest()

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(5)
            try:
                line = self.rfile.readline(MAX_LINE + 1)
                if not line or len(line) > MAX_LINE:
                    return
                request = json.loads(line)
                if request == {"version": True}:
                    self.wfile.write(json.dumps({"fingerprint": version}).encode() + b"\n")
                    return
                if request == {"probe": True}:
                    self.wfile.write(b'{"ready":true}\n')
                    return
                if (not isinstance(request, dict) or set(request) != {"attempt_id", "question"}
                        or not isinstance(request["attempt_id"], str)
                        or not re.fullmatch("[0-9a-f]{32}", request["attempt_id"])
                        or not isinstance(request["question"], str)
                        or not 1 <= len(request["question"].strip()) <= 2000):
                    return
                with redirect_stdout(sys.stderr):
                    source = engine["retrieve_context"](
                        args.repo.resolve(), args.artifacts.resolve(), request["question"].strip())
                self.wfile.write(json.dumps({
                    "attempt_id": request["attempt_id"], "source": source,
                }, ensure_ascii=False).encode() + b"\n")
            except Exception:
                # The caller records UNKNOWN. Do not log the question or evidence.
                return

    os.umask(0o077)
    with socketserver.UnixStreamServer(str(args.socket), Handler) as server:
        try:
            server.serve_forever()
        finally:
            args.socket.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("engine", "repo", "artifacts"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--socket", type=Path)
    signal.signal(signal.SIGTERM, terminate)
    try:
        run(parser.parse_args())
    except PermissionError as exc:
        frame = exc.__traceback__
        while frame.tb_next is not None:
            frame = frame.tb_next
        emit(event="failed", error_type="PermissionError", errno=exc.errno,
             source=Path(frame.tb_frame.f_code.co_filename).name, line=frame.tb_lineno)
        return 1
    except Exception as exc:
        emit(event="failed", error_type=type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
