import hashlib
import json
import socket
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.phase3.rag_runtime import arvan_live_dispatch as live
from src.phase3.rag_runtime.answer_presentation import ANSWER_SYSTEM_PROMPT
from src.phase4.orchestrator.answer_policy import (
    TEACHING_POLICY, apply_answer_link_policy, grounded_answer_prompt,
)


def test_p6_prompt_preserves_pinned_evidence_contract_and_repair():
    prompt = grounded_answer_prompt(ANSWER_SYSTEM_PROMPT, live.CITATION_REPAIR_GUIDANCE)
    assert prompt.startswith(ANSWER_SYSTEM_PROMPT)
    assert prompt.endswith(live.CITATION_REPAIR_GUIDANCE)
    for section in ("<<<ANSWER>>>", "<<<SOURCES>>>", "NO_ANSWER", "شناسهٔ قطعه",
                    "تعریف ساده", "پیش‌نیاز ضروری", "شاخه‌ها", "شکاف",
                    "مثال فرضی را وضعیت واقعی کاربر فرض نکن", "نتیجهٔ ابزار قطعی را تغییر نده",
                    "بدنهٔ Markdown نباید URL"):
        assert section in prompt
    assert grounded_answer_prompt(ANSWER_SYSTEM_PROMPT) == ANSWER_SYSTEM_PROMPT + TEACHING_POLICY


@pytest.mark.parametrize(("draft", "expected"), [
    ("[راهنمای بودجه](https://example.test/guide_(new)) [1]", "راهنمای بودجه [1]"),
    ("[درس بودجه](/phase4-preview/learning) [2]", "درس بودجه [2]"),
    ("[راهنما][درس]\n[درس]: https://example.test/a", "راهنما\n"),
    ("![عکس](data:image/png;base64,abc) [1]", "عکس [1]"),
    ("تعریف <https://example.test> و www.example.test را بخوانید.", "تعریف  و  را بخوانید."),
    ("مرجع [1][2] و [۳،۴]", "مرجع [1][2] و [۳،۴]"),
    ("ثروت خالص = دارایی‌ها − بدهی‌ها [1]", "ثروت خالص = دارایی‌ها − بدهی‌ها [1]"),
    ('```chart\n{"title":"بودجه","unit":"%","items":[{"label":"نیاز","value":30}]}\n```',
     '```chart\n{"title":"بودجه","unit":"%","items":[{"label":"نیاز","value":30}]}\n```'),
])
def test_link_policy_retains_prose_markers_and_exact_citations(draft, expected):
    witness = "نسخهٔ قدیمی در https://example.test/source آمده است."
    claims = [{"text": witness, "citation": {"quote": witness, "chunk_id": "c1"}}]
    producer = {"outcome": "ANSWER", "issues": [], "answer_markdown": draft, "claims": claims}
    projected = apply_answer_link_policy(producer)
    assert projected["answer_markdown"] == expected
    assert projected["claims"] is claims
    assert producer["answer_markdown"] == draft


def test_link_policy_preserves_abstention():
    producer = {"outcome": "NO_ANSWER", "claims": [], "issues": []}
    assert apply_answer_link_policy(producer) is producer


def test_production_factory_uses_p6_policy_after_p3_review(tmp_path, monkeypatch):
    # Synthetic pin with the same callbacks as the production overlay.
    engine_source = b"""
def generate(root, outputs, source, request_id, **options):
    source['seen']['prompt'] = answer_system_prompt(reasoning_retry=options['reasoning_retry'])
    source['seen']['context'] = options['check_context'](source['context'])
    source['seen']['timeout'] = options['provider_timeout']()
    return source['producer']
"""
    engine = tmp_path / "engine.py"
    engine.write_bytes(engine_source)
    for name in ("scratch", "state", "credentials"):
        (tmp_path / name).mkdir(mode=0o700)
    credentials = tmp_path / "credentials"
    (credentials / "arvan-gateway").touch(mode=0o600)
    monkeypatch.setitem(sys.modules, "worker", SimpleNamespace(ENGINE_SHA=hashlib.sha256(engine_source).hexdigest()))
    monkeypatch.setitem(sys.modules, "arvan_gateway", SimpleNamespace(
        metadata_issues=Mock(), overlay_generation=lambda source: source,
        producer_issue_category=lambda issue: None, thread_guidance=lambda _: "",
    ))
    monkeypatch.setattr(live, "overlay_provider_usage", lambda source: source)
    monkeypatch.setattr(live, "overlay_answer_recovery", lambda source: source)
    monkeypatch.setattr(live, "_pinned_gateway_settings", lambda *_: ("https://gateway.invalid", "synthetic"))
    from src.phase4.orchestrator import router
    classifier = Mock(return_value=json.dumps({"decision": "RELEVANT", "ranks": [1]}))
    monkeypatch.setattr(router, "gateway_transport", lambda *_: classifier)
    monkeypatch.setattr(live.ArvanLiveDispatch, "_exchange", Mock(side_effect=[
        {"ready": True}, {"fingerprint": "a" * 64},
    ]))

    question = "بودجه چیست؟"
    quote = "بودجه برنامه‌ای برای درآمد و هزینه است."
    producer = {"outcome": "ANSWER", "issues": [], "answer_markdown":
                quote + " [درس بودجه](https://external.test) [1]",
                "claims": [{"text": quote, "citation": {"quote": quote, "chunk_id": "budget"}}]}
    source = {"question": question, "top10": [{"chunk_id": "budget"}],
              "context": "[1] " + quote, "seen": {}, "producer": producer}
    with tempfile.TemporaryDirectory(prefix="p6-worker-", dir="/tmp") as directory, \
            socket.socket(socket.AF_UNIX) as sock:
        worker = Path(directory) / "worker.sock"
        sock.bind(str(worker))
        worker.chmod(0o600)
        service = live.ArvanLiveDispatch.from_environment({
            "ARVAN_INPUT_REPO": str(tmp_path), "ARVAN_ENGINE_FILE": str(engine),
            "ARVAN_DIAGNOSTIC_ROOT": str(tmp_path), "ARVAN_API_SCRATCH": str(tmp_path / "scratch"),
            "ARVAN_WORKER_SOCKET": str(worker), "CREDENTIALS_DIRECTORY": str(credentials),
            "STATE_DIRECTORY": str(tmp_path / "state"),
        })
        try:
            request = live.ReviewRequest(question, question, "FINANCIAL_KB")
            result = service.generate(source, "attempt", review=request)
            assert result["answer_markdown"] == quote + " درس بودجه [1]"
            assert result["claims"] == producer["claims"]
            assert TEACHING_POLICY in source["seen"]["prompt"]
            assert "شناسه‌های مجاز استناد پس از بررسی ارتباط: budget" in source["seen"]["context"]
            assert source["seen"]["timeout"] > 0
            assert hashlib.sha256(
                grounded_answer_prompt(ANSWER_SYSTEM_PROMPT, live.CITATION_REPAIR_GUIDANCE).encode()
            ).hexdigest() in service.cache.version

            source["seen"].clear()
            classifier.return_value = json.dumps({"decision": "GAP", "ranks": []})
            rejected = service.generate(source, "attempt", review=request)
            assert rejected["outcome"] == "NO_ANSWER" and rejected["claims"] == []
            assert "context" not in source["seen"]
        finally:
            service.close()
