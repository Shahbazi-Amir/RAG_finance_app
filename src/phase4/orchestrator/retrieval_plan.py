"""Bounded search variants and composition of already verified answers."""

from src.phase3.rag_runtime.answer_presentation import (
    _without_charts, MAX_ANSWER_CLAIMS, MAX_ANSWER_MARKDOWN, has_main_answer,
)


# Reserve time for generation and the existing answer/citation repair.
GENERATION_RESERVE_SECONDS = 78
VARIANT_RETRIEVAL_TIMEOUT_SECONDS = 25
NO_EVIDENCE = {"ANSWER_TEXT_MISSING", "VERIFIED_SOURCE_MISSING"}


def parse_retrieval_queries(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 2:
        return ()
    if any(not isinstance(query, str) or not 4 <= len(query.strip()) <= 120
           or len(query.splitlines()) != 1 for query in value):
        return ()
    queries = tuple(" ".join(query.split()) for query in value)
    if min(map(len, queries)) < 4 or len(set(queries)) != len(queries):
        return ()
    return queries


def search_variants(question, queries):
    if len(queries) == 1 and queries[0] != " ".join(question.split()):
        # Keep the original as a fallback when the rewrite doesn't find a witness.
        return (question, queries[0])
    return queries if len(queries) == 2 else ()


def evidence_missing(producer):
    issues = producer["issues"]
    if issues:
        return all(isinstance(issue, str) and issue in NO_EVIDENCE for issue in issues)
    return producer["outcome"] == "NO_ANSWER"


def compose_parts(producers):
    """Combine independently verified bodies within the public projection limits."""
    claims, sections = [], []
    for label, producer in zip(("اول", "دوم"), producers, strict=True):
        if evidence_missing(producer):
            sections.append(f"### بخش {label}\nدر منابع فعلی برای این بخش شواهد کافی ندارم.")
            continue
        if producer["issues"] or producer["outcome"] != "ANSWER":
            return producer

        section_claims = producer["claims"]
        body = _without_charts(producer.get("answer_markdown") or "")
        limit = MAX_ANSWER_MARKDOWN // 2 - 100
        if not has_main_answer(body) or len(body) > limit or len(section_claims) > MAX_ANSWER_CLAIMS // 2:
            retained, quotes = [], []
            used = 0
            for claim in section_claims[:MAX_ANSWER_CLAIMS // 2]:
                quote = claim["citation"]["quote"]
                if used + len(quote) + 2 > limit:
                    break
                retained.append(claim)
                quotes.append(quote)
                used += len(quote) + 2
            section_claims, body = retained, "\n\n".join(quotes)
        sections.append(f"### بخش {label}\n{body}")
        claims.extend({**claim, "claim_id": len(claims) + 1} for claim in section_claims)
    if not claims:
        return {"outcome": "NO_ANSWER", "claims": [], "issues": []}
    return {"outcome": "ANSWER", "claims": claims, "issues": [],
            "answer_markdown": "\n\n".join(sections)}
