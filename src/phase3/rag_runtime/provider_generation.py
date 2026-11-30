"""Bounded provider calls and usage checks for the Arvan generation path."""
from time import monotonic, sleep
from urllib.error import HTTPError

COMPLETION_TOKEN_LIMIT = 900
TEMPORARY_PROVIDER_STATUSES = frozenset({502, 503, 504})
USAGE_REVIEW_REASONS = ("PROVIDER_USAGE_INVALID", "PROVIDER_COMPLETION_CAP_EXCEEDED")


def provider_usage_issue(valid_usage, completion_tokens, limit):
    if not valid_usage:
        return USAGE_REVIEW_REASONS[0]
    if completion_tokens > limit:
        return USAGE_REVIEW_REASONS[1]
    return None


def overlay_provider_usage(source):
    anchors = {
        '    }, "C340_PROFILE_MISMATCH")\n': (
            '    }, "C340_PROFILE_MISMATCH")\n'
            '    profile = {**profile, "max_tokens": COMPLETION_TOKEN_LIMIT}\n'
        ),
        '    if not valid_usage or ct > profile["max_tokens"]:\n'
        '        issues.append("USAGE_OR_OUTPUT_CAP_REVIEW")\n': (
            '    usage_issue = provider_usage_issue(valid_usage, ct, profile["max_tokens"])\n'
            '    if usage_issue:\n'
            '        issues.append(usage_issue)\n'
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
