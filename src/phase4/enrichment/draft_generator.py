"""Optional OpenAI-compatible draft-only generator."""

import json
import os
from urllib.request import Request, urlopen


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
        request = Request(url, method="POST", headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json",
        }, data=json.dumps({"model": model, "messages": [
            {"role": "system", "content": "Write an educational draft for scientific review. Do not invent citations."},
            {"role": "user", "content": question},
        ]}).encode())
        with urlopen(request, timeout=15) as response:
            content = json.loads(response.read(256000))["choices"][0]["message"]["content"]
        if isinstance(content, str) and content.strip() and len(content) <= 50000:
            return {"status": "draft", "mode": "generated", "content": content}
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        pass
    return fallback
