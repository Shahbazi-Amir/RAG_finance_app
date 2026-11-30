"""Bounded provider calls and usage checks for the Arvan generation path."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import logging
import re
from time import monotonic, sleep
from urllib.error import HTTPError

COMPLETION_TOKEN_LIMIT = 2048
FINAL_ANSWER_TOKEN_LIMIT = 900
_REQUEST_CONTEXT = ContextVar("provider_request_context", default=None)
_LOG = logging.getLogger(__name__)
_FINISH_REASONS = frozenset({"stop", "length", "content_filter", "tool_calls",
                             "function_call", "insufficient_system_resource"})
NON_REASONING_REVIEW = "PROVIDER_NON_REASONING_UNVERIFIED"
TEMPORARY_PROVIDER_STATUSES = frozenset({502, 503, 504})
USAGE_REVIEW_REASONS = ("PROVIDER_USAGE_INVALID", "PROVIDER_COMPLETION_CAP_EXCEEDED")


@contextmanager
def provider_request_context(request_id, trace_id):
    token = _REQUEST_CONTEXT.set((request_id, trace_id))
    try:
        yield
    finally:
        _REQUEST_CONTEXT.reset(token)


def _counter(value):
    return value if type(value) is int and 0 <= value <= 2**63 - 1 else None


def provider_usage_issue(valid_usage, completion_tokens, limit, *, usage=None, finish_reason=None):
    usage = usage if isinstance(usage, dict) else {}
    nested = usage.get("completion_tokens_details")
    nested = nested if isinstance(nested, dict) else {}
    reported = nested.get("reasoning_tokens", usage.get("reasoning_tokens"))
    count = _counter(completion_tokens)
    reasoning = _counter(reported)
    finish = (finish_reason if isinstance(finish_reason, str)
              and finish_reason in _FINISH_REASONS else None)
    # Only the documented nested breakdown establishes inclusion in the total.
    included = _counter(nested.get("reasoning_tokens"))
    breakdown_valid = (included is not None and count is not None and included <= count
                       and ("reasoning_tokens" not in usage
                            or _counter(usage["reasoning_tokens"]) == included))
    final = count - included if breakdown_valid and finish == "stop" else count
    if not valid_usage or count is None or (
            included is not None and not breakdown_valid):
        issue = USAGE_REVIEW_REASONS[0]
    elif count > limit or final > FINAL_ANSWER_TOKEN_LIMIT:
        issue = USAGE_REVIEW_REASONS[1]
    else:
        issue = None
    _log_provider_event(completion_tokens=count, reasoning_tokens=reasoning,
                        finish_reason=finish, final_answer_tokens=final, usage_issue=issue)
    return issue


def _log_provider_event(**fields):
    ids = _REQUEST_CONTEXT.get()
    if ids and all(isinstance(v, str) and re.fullmatch("[a-f0-9]{32}", v) for v in ids):
        _LOG.warning("ARVAN_PROVIDER_METRICS %s", json.dumps({
            "request_id": ids[0], "trace_id": ids[1], **fields,
        }, sort_keys=True))


def require_non_reasoning_issue(usage, message):
    if not isinstance(usage, dict) or not isinstance(message, dict):
        return NON_REASONING_REVIEW
    details = usage.get("completion_tokens_details", {})
    if not isinstance(details, dict):
        return NON_REASONING_REVIEW
    counts = [value["reasoning_tokens"] for value in (details, usage)
              if "reasoning_tokens" in value]
    if (not counts or any(type(count) is not int or count != 0 for count in counts)
            or any(message.get(key) not in (None, "") for key in
                   ("reasoning", "reasoning_content", "reasoning_details"))):
        return NON_REASONING_REVIEW
    return None


def overlay_provider_usage(source):
    anchors = {
        '    }, "C340_PROFILE_MISMATCH")\n': (
            '    }, "C340_PROFILE_MISMATCH")\n'
            '    profile = {**profile, "max_tokens": COMPLETION_TOKEN_LIMIT, "enable_thinking": False}\n'
        ),
        '    if not valid_usage or ct > profile["max_tokens"]:\n'
        '        issues.append("USAGE_OR_OUTPUT_CAP_REVIEW")\n': (
            '    usage_issue = provider_usage_issue(valid_usage, ct, profile["max_tokens"], usage=usage, finish_reason=choice.get("finish_reason"))\n'
            '    if usage_issue:\n'
            '        issues.append(usage_issue)\n'
            '    reasoning_issue = require_non_reasoning_issue(usage, choice["message"])\n'
            '    if reasoning_issue:\n'
            '        issues.append(reasoning_issue)\n'
        ),
    }
    for old, new in anchors.items():
        if source.count(old) != 1:
            raise ValueError("ARVAN_PROVIDER_USAGE_OVERLAY_ANCHOR_MISMATCH")
        source = source.replace(old, new, 1)
    return source


def generate_with_bounded_retry(call, retryable_issues, issue_category, *,
                                clock=monotonic, pause=sleep):
    """Allow two transient retries and at most one contract retry in three calls."""
    deadline = clock() + 240
    repair = False
    for attempt in range(3):
        remaining = deadline - clock()
        if remaining <= 0:
            raise TimeoutError()
        try:
            result = call(min(180, remaining), repair)
        except HTTPError as exc:
            status = exc.code
            if type(status) is int and 100 <= status <= 599:
                _log_provider_event(provider_http_status=status)
            delay = 0.5 * 2**attempt
            if (exc.code not in TEMPORARY_PROVIDER_STATUSES or attempt == 2
                    or deadline - clock() < delay + 15):
                raise
            pause(delay)
            continue
        issues = result.get("issues")
        if (attempt == 2 or repair or deadline - clock() < 15
                or not isinstance(issues, list) or not issues
                or not all(isinstance(issue, str) and (
                    issue in retryable_issues or issue_category(issue)) for issue in issues)):
            return result
        repair = True
