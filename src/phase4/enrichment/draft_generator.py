"""Optional OpenAI-compatible draft-only generator with owner usage metering."""

import json
import os
from urllib.parse import urlsplit

import httpx

from src.phase4.billing.meter import metered_call


_MAX_RESPONSE = 256000


def generate(question, *, transport=None):
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
        raise ValueError()
    url = os.getenv("PHASE4_ENRICHMENT_LLM_URL")
    key = os.getenv("PHASE4_ENRICHMENT_LLM_KEY")
    model = os.getenv("PHASE4_ENRICHMENT_LLM_MODEL")
    fallback = {"status": "draft", "mode": "offline", "content": ""}
    if not all((url, key, model)):
        return fallback
    try:
        parsed = urlsplit(url)
        timeout = float(os.getenv("PHASE4_ENRICHMENT_LLM_TIMEOUT", "15"))
        if (not parsed.hostname or parsed.username or parsed.password or parsed.fragment
                or not (parsed.scheme == "https" or parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1"))
                or not 0 < timeout <= 60):
            raise ValueError()
    except ValueError:
        return {**fallback, "error": "MODEL_CONFIGURATION_INVALID"}

    payload = {"model": model, "max_tokens": 4000, "messages": [
        {"role": "system", "content": "Write an educational draft for scientific review. Do not invent citations."},
        {"role": "user", "content": question},
    ]}

    def receive():
        with httpx.Client(timeout=timeout, transport=transport, follow_redirects=False, trust_env=False) as client:
            with client.stream("POST", url, headers={"Authorization": "Bearer " + key}, json=payload) as response:
                response.raise_for_status()
                raw = bytearray()
                for part in response.iter_bytes(chunk_size=8192):
                    raw.extend(part)
                    if len(raw) > _MAX_RESPONSE:
                        return {"invalid_response": raw[:_MAX_RESPONSE].decode("utf-8", errors="replace")}
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            return {"invalid_response": raw.decode("utf-8", errors="replace")}

    # Keep provider failures distinct from database/usage admission failures.
    try:
        result = metered_call("enrichment", payload, receive)
    except httpx.InvalidURL:
        return {**fallback, "error": "MODEL_CONFIGURATION_INVALID"}
    except httpx.TimeoutException:
        return {**fallback, "error": "MODEL_TIMEOUT"}
    except httpx.HTTPStatusError:
        return {**fallback, "error": "MODEL_HTTP_ERROR"}
    except httpx.RequestError:
        return {**fallback, "error": "MODEL_UNAVAILABLE"}
    try:
        content = result["choices"][0]["message"]["content"]
        if isinstance(content, str) and content.strip() and len(content) <= 50000:
            return {"status": "draft", "mode": "generated", "content": content}
    except (KeyError, IndexError, TypeError):
        pass
    return {**fallback, "error": "MODEL_RESPONSE_INVALID"}
