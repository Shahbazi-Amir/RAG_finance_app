"""Bounded provider calls and usage checks for the Arvan generation path."""
from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
import json
import logging
import re
from time import monotonic, sleep
from urllib.error import HTTPError, URLError

COMPLETION_TOKEN_LIMIT = 4096
GENERATION_BUDGET_SECONDS = 75
FIRST_CALL_TIMEOUT_SECONDS = 55
RETRY_TIMEOUT_SECONDS = 20
ARVAN_ANSWER_MODEL = "Gemini-2.5-Flash-lite"
_REQUEST_CONTEXT = ContextVar("provider_request_context", default=None)
_LOG = logging.getLogger(__name__)
_GENERATION = ContextVar("metered_generation", default=None)


@contextmanager
def metered_generation(stage, source, turns):
    from src.phase4.billing.meter import admitted_call
    with ExitStack() as stack:
        payload = {"source": source, "turns": turns}
        state = {"record": None, "close": stack.close}
        def begin():
            state["record"] = stack.enter_context(admitted_call(stage, payload))
        token = _GENERATION.set(state)
        try:
            yield begin, payload
        finally:
            _GENERATION.reset(token)


_FINISH_REASONS = frozenset({"stop", "length", "content_filter", "tool_calls",
                             "function_call", "insufficient_system_resource"})
NON_REASONING_REVIEW = "PROVIDER_NON_REASONING_UNVERIFIED"
TEMPORARY_PROVIDER_STATUSES = frozenset({502, 503, 504})
USAGE_REVIEW_REASONS = ("PROVIDER_USAGE_INVALID", "PROVIDER_COMPLETION_CAP_EXCEEDED")
REASONING_MESSAGE_FIELDS = ("reasoning_content", "reasoning", "reasoning_details")
PROVIDER_RESPONSE_INVALID = "PROVIDER_RESPONSE_INVALID"
PROVIDER_BODY_EMPTY = "PROVIDER_BODY_EMPTY"
PROVIDER_CHOICES_EMPTY = "PROVIDER_CHOICES_EMPTY"
PROVIDER_CONTENT_EMPTY = "PROVIDER_CONTENT_EMPTY"
PROVIDER_REASONING_ONLY = "PROVIDER_REASONING_ONLY"
PROVIDER_REFUSAL = "PROVIDER_REFUSAL"
PROVIDER_ENVELOPE_ISSUES = (
    PROVIDER_RESPONSE_INVALID, PROVIDER_BODY_EMPTY, PROVIDER_CHOICES_EMPTY,
    PROVIDER_CONTENT_EMPTY, PROVIDER_REASONING_ONLY,
)


class InvalidProviderResponse(ValueError):
    """The gateway returned no usable completion envelope."""


def decode_provider_completion(raw):
    if (generation := _GENERATION.get()) is not None and generation["record"] is not None:
        try:
            envelope = json.loads(raw)
        except (ValueError, TypeError):
            envelope = {"invalid_response": raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw}
        generation["record"](envelope)
        generation["record"] = None
        generation["close"]()
    if not raw.strip():
        raise InvalidProviderResponse(PROVIDER_BODY_EMPTY)
    try:
        doc = json.loads(raw)
        choices = doc["choices"]
        if choices == []:
            raise InvalidProviderResponse(PROVIDER_CHOICES_EMPTY)
        if isinstance(choices, list) and choices and isinstance(choices[0]["message"], dict):
            return doc, choices[0]
    except InvalidProviderResponse:
        raise
    except (ValueError, KeyError, TypeError):
        pass
    raise InvalidProviderResponse(PROVIDER_RESPONSE_INVALID)


def without_reasoning_fields(message):
    """Keep content and validation metadata while dropping private side channels."""
    return {key: value for key, value in message.items() if key not in REASONING_MESSAGE_FIELDS}


@contextmanager
def provider_request_context(request_id, trace_id, *, deadline=None, evidence_deadline=None):
    token = _REQUEST_CONTEXT.set((request_id, trace_id, monotonic(), deadline, evidence_deadline))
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
    final = count - included if breakdown_valid and finish == "stop" else None
    if not valid_usage or count is None or (
            included is not None and not breakdown_valid):
        issue = USAGE_REVIEW_REASONS[0]
    elif count > limit:
        issue = USAGE_REVIEW_REASONS[1]
    else:
        issue = None
    _log_provider_event(completion_tokens=count, reasoning_tokens=reasoning,
                        finish_reason=finish, final_answer_tokens=final, usage_issue=issue)
    return issue


def _log_provider_event(*, event="ARVAN_PROVIDER_METRICS", **fields):
    ids = _REQUEST_CONTEXT.get()
    if ids and all(isinstance(v, str) and re.fullmatch("[a-f0-9]{32}", v) for v in ids[:2]):
        _LOG.warning("%s %s", event, json.dumps({
            "request_id": ids[0], "trace_id": ids[1],
            "generation_ms": round((monotonic() - ids[2]) * 1000), **fields,
        }, sort_keys=True))


def answer_profile(model, *, completion_parameter="max_tokens", temperature=0):
    """Keep the answer cap independent of the gateway's parameter spelling."""
    if completion_parameter not in {"max_tokens", "max_completion_tokens"}:
        raise ValueError("INVALID_COMPLETION_PARAMETER")
    profile = {"model": model, completion_parameter: COMPLETION_TOKEN_LIMIT}
    if temperature is not None:
        profile["temperature"] = temperature
    if model.lower().startswith("deepseek"):
        profile.update(thinking={"type": "disabled"}, enable_thinking=False)
    return profile


def recover_answer_envelope(content, chunk_ids, parse):
    """Accept an accidental JSON wrapper and leave all evidence checks in place."""
    if isinstance(content, str):
        text = content.strip()
        fence = re.fullmatch(r"```json[ \t]*\r?\n(.*?)\r?\n```", text, re.I | re.S)
        if fence:
            text = fence[1].strip()
        if text.startswith("{"):
            try:
                envelope = json.loads(text)
            except (ValueError, RecursionError):
                envelope = None
            if (isinstance(envelope, dict) and isinstance(envelope.get("answer_markdown"), str)
                    and isinstance(envelope.get("citations"), list)):
                from src.phase3.rag_runtime.answer_presentation import MAX_ANSWER_CLAIMS, split_answer_artifacts
                markdown, _ = split_answer_artifacts(envelope["answer_markdown"], chunk_ids)
                citations = [
                    entry if isinstance(entry, dict) and all(isinstance(entry.get(k), str)
                           for k in ("chunk_id", "quote")) else None
                    for entry in envelope["citations"][:MAX_ANSWER_CLAIMS]
                ]
                return {"outcome": "ANSWER", "answer_markdown": markdown, "citations": citations}
    return parse(content, chunk_ids)


def review_answer_finish(message, reason, review):
    if (reason == "length" and message.get("role") == "assistant"
            and isinstance(message.get("content"), str)):
        lines = message["content"].strip().splitlines()
        tags = [line.strip() for line in lines if line.lstrip().startswith("<<<")]
        if (lines and lines[-1].strip() == "<<<END_SOURCES>>>"
                and tags == ["<<<ANSWER>>>", "<<<END_ANSWER>>>", "<<<SOURCES>>>", "<<<END_SOURCES>>>"]):
            return False
    return review(message, reason)


def overlay_answer_recovery(source):
    anchors = {
        '    from src.phase3.rag_runtime.provider_generation import decode_provider_completion\n': (
            '    from src.phase3.rag_runtime.provider_generation import (decode_provider_completion, '
            'recover_answer_envelope, review_answer_finish)\n'
        ),
        'finish_review_required(message, choice.get("finish_reason"))': (
            'review_answer_finish(message, choice.get("finish_reason"), finish_review_required)'
        ),
        'parse_answer_content(message.get("content"), {row["chunk_id"] for row, _ in evidence.values()})': (
            'recover_answer_envelope(message.get("content"), '
            '{row["chunk_id"] for row, _ in evidence.values()}, parse_answer_content)'
        ),
    }
    for old, new in anchors.items():
        if source.count(old) != 1:
            raise ValueError("ARVAN_ANSWER_RECOVERY_OVERLAY_ANCHOR_MISMATCH")
        source = source.replace(old, new, 1)
    return source


def overlay_provider_usage(source):
    anchors = {
        '    }, "C340_PROFILE_MISMATCH")\n': (
            '    }, "C340_PROFILE_MISMATCH")\n'
            '    profile = answer_profile(ARVAN_ANSWER_MODEL)\n'
        ),
        '    if not valid_usage or ct > profile["max_tokens"]:\n'
        '        issues.append("USAGE_OR_OUTPUT_CAP_REVIEW")\n': (
            '    usage_issue = provider_usage_issue(valid_usage, ct, COMPLETION_TOKEN_LIMIT, usage=usage, finish_reason=choice.get("finish_reason"))\n'
            '    if usage_issue:\n'
            '        issues.append(usage_issue)\n'
        ),
    }
    for old, new in anchors.items():
        if source.count(old) != 1:
            raise ValueError("ARVAN_PROVIDER_USAGE_OVERLAY_ANCHOR_MISMATCH")
        source = source.replace(old, new, 1)
    return source


_MIN_EVIDENCE_REPAIR_SECONDS = 8
_EVIDENCE_MISSES = frozenset({"ANSWER_TEXT_MISSING", "VERIFIED_SOURCE_MISSING", PROVIDER_CONTENT_EMPTY})


def _evidence_abstention(issue_codes):
    _log_provider_event(event="ARVAN_EVIDENCE_ABSTAIN", reason="INSUFFICIENT_VERIFIED_ANSWER",
                        issue_codes=list(dict.fromkeys(issue_codes)))
    return {"outcome": "NO_ANSWER", "claims": [], "issues": []}


def generate_with_bounded_retry(call, retryable_issues, issue_category, *,
                                clock=monotonic, pause=sleep):
    """Share one retry between a transient transport error and a repair."""
    deadline = clock() + GENERATION_BUDGET_SECONDS
    context = _REQUEST_CONTEXT.get()
    if context and context[3] is not None:
        deadline = min(deadline, context[3])
    evidence_deadline = context[4] if context else None
    evidence_repair = False
    repair = False
    for attempt in range(2):
        remaining = deadline - clock()
        if remaining <= 0:
            if evidence_repair:
                return _evidence_abstention(["EVIDENCE_REPAIR_TIMEOUT"])
            raise TimeoutError()
        try:
            result = call(min(RETRY_TIMEOUT_SECONDS if attempt else FIRST_CALL_TIMEOUT_SECONDS,
                              remaining), repair)
        except InvalidProviderResponse as exc:
            issue = str(exc)
            if issue == PROVIDER_REFUSAL:
                if clock() >= deadline:
                    raise TimeoutError() from None
                return (_evidence_abstention([PROVIDER_REFUSAL]) if evidence_deadline is not None else
                        {"outcome": None, "claims": [], "issues": [PROVIDER_REFUSAL]})
            result = {"outcome": None, "claims": [],
                      "issues": [issue if issue in PROVIDER_ENVELOPE_ISSUES else PROVIDER_RESPONSE_INVALID]}
        except HTTPError as exc:
            status = exc.code
            if type(status) is int and 100 <= status <= 599:
                _log_provider_event(provider_http_status=status)
            if evidence_repair and status == 504:
                return _evidence_abstention(["EVIDENCE_REPAIR_TIMEOUT"])
            delay = 0.5
            if (exc.code not in TEMPORARY_PROVIDER_STATUSES or attempt == 1
                    or deadline - clock() < delay + 15):
                raise
            _log_provider_event(event="ARVAN_PROVIDER_RETRY", attempt=attempt + 1,
                                reason="HTTPError", provider_http_status=status)
            pause(delay)
            continue
        except (TimeoutError, URLError) as exc:
            if evidence_repair and isinstance(getattr(exc, "reason", exc), TimeoutError):
                return _evidence_abstention(["EVIDENCE_REPAIR_TIMEOUT"])
            raise
        if evidence_repair and clock() >= deadline:
            return _evidence_abstention(["EVIDENCE_REPAIR_TIMEOUT"])
        remaining = deadline - clock()
        if remaining <= 0:
            raise TimeoutError()
        issues = result.get("issues")
        if (evidence_deadline is not None and isinstance(issues, list) and issues
                and all(isinstance(issue, str) and issue in _EVIDENCE_MISSES for issue in issues)):
            # A stopped response with unusable text or witnesses can often be
            # repaired quickly. Keep the same absolute evidence cutoff.
            minimum = 15 if PROVIDER_CONTENT_EMPTY in issues else _MIN_EVIDENCE_REPAIR_SECONDS
            repair_deadline = min(deadline, evidence_deadline)
            if attempt == 1 or repair_deadline - clock() < minimum:
                return _evidence_abstention(issues)
            deadline = repair_deadline
            evidence_repair = True
        if (attempt == 1 or (remaining < 15 and not evidence_repair)
                or not isinstance(issues, list) or not issues):
            return result
        reasons = []
        for issue in issues:
            if not isinstance(issue, str):
                return result
            reason = issue if issue in retryable_issues else issue_category(issue)
            if not reason:
                return result
            reasons.append(reason)
        _log_provider_event(event="ARVAN_PROVIDER_RETRY", attempt=attempt + 1,
                            reason="CONTRACT_REPAIR", issue_codes=list(dict.fromkeys(reasons)))
        repair = True
