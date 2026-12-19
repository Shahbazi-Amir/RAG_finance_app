"""Optional OpenAI-compatible draft-only generator."""

import json
import os
from urllib.request import Request, urlopen

from src.phase4.billing.meter import metered_call
from src.phase4.billing.service import PlanQuotaExceeded


def generate(question):
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
        raise ValueError()
    url = os.getenv("PHASE4_ENRICHMENT_LLM_URL")
    key = os.getenv("PHASE4_ENRICHMENT_LLM_KEY")
    model = os.getenv("PHASE4_ENRICHMENT_LLM_MODEL")
    fallback = {"status": "draft", "mode": "offline", "content": ""}
    if not all((url, key, model)):
        return fallback
    try:
        payload = {"model": model, "messages": [
            {"role": "system", "content": "Write an educational draft for scientific review. Do not invent citations."},
            {"role": "user", "content": question},
        ]}
        request = Request(url, method="POST", headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json",
        }, data=json.dumps(payload).encode())
        def receive():
            with urlopen(request, timeout=15) as response:
                raw = response.read(256000)
            try:
                return json.loads(raw)
            except ValueError:
                return {"invalid_response": raw.decode("utf-8", errors="replace")}
        content = metered_call("enrichment", payload, receive)["choices"][0]["message"]["content"]
        if isinstance(content, str) and content.strip() and len(content) <= 50000:
            return {"status": "draft", "mode": "generated", "content": content}
    except PlanQuotaExceeded:
        raise
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        pass
    return fallback
