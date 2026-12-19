"""One owner-scoped recorder for successful provider calls, including invalid outputs."""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from hashlib import sha256
import json

from . import service

_current = ContextVar("token_usage_meter", default=None)


def token_count(response, payload):
    """Use provider totals, otherwise a conservative UTF-8 byte estimate."""
    if isinstance(response, dict):
        for name, total, prompt, completion in (
            ("usage", "total_tokens", "prompt_tokens", "completion_tokens"),
            ("usageMetadata", "totalTokenCount", "promptTokenCount", "candidatesTokenCount"),
        ):
            usage = response.get(name)
            if not isinstance(usage, dict):
                continue
            count = usage.get(total)
            if type(count) is int and 0 < count <= 1_000_000_000:
                return count, False
            counts = usage.get(prompt), usage.get(completion)
            if all(type(n) is int and n >= 0 for n in counts) and 0 < sum(counts) <= 1_000_000_000:
                return sum(counts), False
    return min(1_000_000_000, max(1, len(json.dumps(payload, ensure_ascii=False, default=str).encode())
                                   + len(json.dumps(response, ensure_ascii=False, default=str).encode()))), True


class TokenUsageMeter:
    def __init__(self, connection, attempt_id):
        self.connection = connection
        self.attempt_id = str(attempt_id)
        self.sequence = {}

    @contextmanager
    def admission(self):
        # The billing_state advisory lock remains held until recording commits.
        with self.connection() as conn, conn.transaction():
            service.check_usage(conn, tokens=1)
            yield conn

    def record(self, conn, stage, response, payload):
        index = self.sequence.get(stage, 0)
        self.sequence[stage] = index + 1
        event = "llm:" + stage + ":" + sha256(f"{self.attempt_id}:{stage}:{index}".encode()).hexdigest()
        count, estimated = token_count(response, payload)
        return service.result(conn.execute(
            "SELECT coach_l1.record_llm_usage(%s,%s,%s,%s) AS result",
            (event, count, estimated, service.billing_mode())))


@contextmanager
def meter_context(meter):
    token = _current.set(meter)
    try:
        yield
    finally:
        _current.reset(token)


@contextmanager
def admitted_call(stage, payload):
    meter = _current.get()
    if meter is None:
        yield lambda response: None
        return
    with meter.admission() as conn:
        yield lambda response: meter.record(conn, stage, response, payload)


def metered_call(stage, payload, transport):
    with admitted_call(stage, payload) as record:
        response = transport()
        record(response)
        return response


def connection_meter(conn, attempt_id):
    return TokenUsageMeter(lambda: nullcontext(conn), attempt_id)
