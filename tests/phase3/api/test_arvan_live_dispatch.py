"""Offline coverage of the Arvan overlay, queue and release-candidate boundary."""
from dataclasses import replace
import hashlib
import inspect
import json
import re
from pathlib import Path
import sys
from textwrap import dedent
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, call as call_args, patch
from urllib.error import HTTPError
from uuid import uuid4

from src.phase3.rag_runtime.arvan_live_dispatch import (
    ARVAN_ANSWER_MODEL, ArvanLiveDispatch, CITATION_REPAIR_GUIDANCE, LiveAnswerStore, OUT_OF_SCOPE_REPLY,
    PROVIDER_RESPONSE_ISSUES, _parse_scope_route, _response_cache_version,
    is_follow_up, public_result, user_live_result,
)
from src.phase3.rag_runtime.answer_presentation import (
    ANSWER_SYSTEM_PROMPT, resolve_text_answer, verified_answer_markdown,
)
from src.phase3.rag_runtime.arvan_turn_policy import ResponseCache
from src.phase3.rag_runtime.result_contract_gate import exact_citation_span, overlay_citation_match, rebind_quote
from src.phase3.rag_runtime.dispatch_claim_bridge import CommittedDispatchPermit, DispatchClaimDenied
from src.phase3.rag_runtime.staging_invited_result_fixture import InvitedBinding
from src.phase3.rag_runtime.staging_preflight import AttemptBinding

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "infra/nb23-v4"))
try:
    from arvan_gateway import (advisory_style, answer_message, finalize_generation,
                               generate_with_reasoning_retry, isolate_reasoning_content, metadata_issues, producer_issue_category,
                               finish_review_required, multipart_rewrite_guidance, overlay_generation, parse_answer_content)
    from worker import ENGINE_SHA
finally:
    sys.path.pop(0)

PROFILE = {"model": "DeepSeek-V4-Flash", "thinking": {"type": "disabled"}}
ALIAS = {"model": "deepseek/deepseek-v4-flash"}
from src.phase3.rag_runtime.attempt_telemetry import REASONING_REVIEW_REASONS

REASONING = "REASONING_COUNT_MISSING"


class ProviderGenerationTests(unittest.TestCase):
    def test_usage_bound_preserves_metering_and_rejects_overflow(self):
        from src.phase3.rag_runtime.provider_generation import (
            COMPLETION_TOKEN_LIMIT, provider_usage_issue,
        )
        self.assertIsNone(provider_usage_issue(True, 650, COMPLETION_TOKEN_LIMIT))
        self.assertEqual(provider_usage_issue(True, 4097, COMPLETION_TOKEN_LIMIT),
                         "PROVIDER_COMPLETION_CAP_EXCEEDED")
        self.assertEqual(provider_usage_issue(False, None, COMPLETION_TOKEN_LIMIT),
                         "PROVIDER_USAGE_INVALID")

    def test_stopped_reasoning_breakdown_and_safe_structured_log(self):
        import json
        from src.phase3.rag_runtime.provider_generation import (
            COMPLETION_TOKEN_LIMIT, provider_request_context, provider_usage_issue,
        )
        self.assertEqual(COMPLETION_TOKEN_LIMIT, 4096)
        usage = {"completion_tokens_details": {"reasoning_tokens": 1000},
                 "provider_raw_field": "do-not-log"}
        with provider_request_context("a" * 32, "b" * 32), self.assertLogs(
                "src.phase3.rag_runtime.provider_generation", level="WARNING") as logs:
            self.assertIsNone(provider_usage_issue(
                True, 1700, 4096, usage=usage, finish_reason="stop"))
        fields = json.loads(logs.output[0].split("ARVAN_PROVIDER_METRICS ", 1)[1])
        self.assertGreaterEqual(fields.pop("generation_ms"), 0)
        self.assertEqual(fields, {
            "request_id": "a" * 32, "trace_id": "b" * 32, "completion_tokens": 1700,
            "reasoning_tokens": 1000, "finish_reason": "stop", "final_answer_tokens": 700,
            "usage_issue": None,
        })
        for usage_data in (usage, {"reasoning_tokens": 1000}, {}):
            self.assertIsNone(provider_usage_issue(
                True, 4096, COMPLETION_TOKEN_LIMIT, usage=usage_data, finish_reason="stop"))
        self.assertEqual(provider_usage_issue(
            True, 999, COMPLETION_TOKEN_LIMIT, usage=usage, finish_reason="stop"),
            "PROVIDER_USAGE_INVALID")

    def test_overlay_keeps_provider_controls_without_requiring_zero_reasoning(self):
        from src.phase3.rag_runtime.provider_generation import (
            ARVAN_ANSWER_MODEL, COMPLETION_TOKEN_LIMIT, answer_profile,
            overlay_provider_usage, provider_usage_issue,
        )
        source = (
            'def check(profile, valid_usage, ct, usage, choice):\n'
            '    need({\n'
            '    }, "C340_PROFILE_MISMATCH")\n'
            '    issues = []\n'
            '    if not valid_usage or ct > profile["max_tokens"]:\n'
            '        issues.append("USAGE_OR_OUTPUT_CAP_REVIEW")\n'
            '    return profile, issues\n'
        )
        namespace = {"COMPLETION_TOKEN_LIMIT": COMPLETION_TOKEN_LIMIT,
                     "ARVAN_ANSWER_MODEL": ARVAN_ANSWER_MODEL, "answer_profile": answer_profile,
                     "need": lambda *_: None, "provider_usage_issue": provider_usage_issue}
        exec(overlay_provider_usage(source), namespace)
        for usage in ({}, {"reasoning_tokens": 3000}):
            message = {"content": "مستند", "reasoning_content": "private"}
            profile, issues = namespace["check"](
                PROFILE, True, 3500, usage, {"finish_reason": "stop", "message": message})
            self.assertEqual(profile, {"model": "Gemini-2.5-Flash-lite",
                                       "max_tokens": 4096, "temperature": 0})
            self.assertEqual(issues, [])
            self.assertEqual(isolate_reasoning_content(message), {"content": "مستند"})
        self.assertEqual(public_result({"issues": ["QUOTE_NOT_VERIFIED"]})["state"],
                         "REVIEW_REQUIRED")

    def test_vendor_specific_options(self):
        from src.phase3.rag_runtime.provider_generation import answer_profile

        self.assertEqual(answer_profile("DeepSeek-V4-Flash"), {
            **PROFILE, "enable_thinking": False, "max_tokens": 4096, "temperature": 0,
        })
        self.assertEqual(answer_profile(
            "GPT-6-Luna", completion_parameter="max_completion_tokens", temperature=None),
            {"model": "GPT-6-Luna", "max_completion_tokens": 4096})
        self.assertEqual(answer_profile("Gemini-2.5-Flash-lite"), {
            "model": "Gemini-2.5-Flash-lite", "max_tokens": 4096, "temperature": 0,
        })

    def test_transient_http_error_retries_inside_shared_budget(self):
        from urllib.error import HTTPError
        from src.phase3.rag_runtime.provider_generation import (
            generate_with_bounded_retry, provider_request_context,
        )

        fail = HTTPError("", 502, "private provider detail", None, None)
        answer = {"issues": []}
        call = Mock(side_effect=[fail, answer])
        pause = Mock()
        with provider_request_context("a" * 32, "b" * 32), self.assertLogs(
                "src.phase3.rag_runtime.provider_generation") as logs:
            result = generate_with_bounded_retry(call, (), lambda _: None,
                                                 clock=lambda: 0, pause=pause)
        self.assertEqual(result, answer)
        self.assertEqual(call.call_args_list, [call_args(55, False), call_args(20, False)])
        pause.assert_called_once_with(0.5)
        self.assertNotIn("private provider detail", "\n".join(logs.output))
        retry, = [json.loads(record.getMessage().split(" ", 1)[1])
                  for record in logs.records
                  if record.getMessage().startswith("ARVAN_PROVIDER_RETRY ")]
        self.assertEqual(
            (retry["request_id"], retry["attempt"], retry["reason"], retry["provider_http_status"]),
            ("a" * 32, 1, "HTTPError", 502))

        call = Mock(side_effect=fail)
        with provider_request_context("a" * 32, "b" * 32), self.assertLogs(
                "src.phase3.rag_runtime.provider_generation") as logs:
            with self.assertRaises(HTTPError):
                generate_with_bounded_retry(call, (), lambda _: None,
                                            clock=Mock(side_effect=[0, 0, 70]), pause=pause)
        self.assertEqual(call.call_count, 1)
        self.assertNotIn("ARVAN_PROVIDER_RETRY", "\n".join(logs.output))

    def test_contract_retry_logs_canonical_issue_codes(self):
        from src.phase3.rag_runtime.provider_generation import (
            generate_with_bounded_retry, provider_request_context,
        )

        rejected = {"issues": ["CLAIM_1:QUOTE_NOT_IN_REFERENCED_CHUNK",
                               "CLAIM_2:QUOTE_NOT_IN_REFERENCED_CHUNK"]}
        answer = {"issues": []}
        call = Mock(side_effect=[rejected, answer])
        with provider_request_context("a" * 32, "b" * 32), self.assertLogs(
                "src.phase3.rag_runtime.provider_generation") as logs:
            self.assertIs(generate_with_bounded_retry(
                call, (), producer_issue_category, clock=lambda: 0), answer)
        record, = logs.records
        message = record.getMessage()
        self.assertTrue(message.startswith("ARVAN_PROVIDER_RETRY "))
        self.assertNotIn("CLAIM_", message)
        event = json.loads(message.split(" ", 1)[1])
        self.assertEqual(event["reason"], "CONTRACT_REPAIR")
        self.assertEqual(event["issue_codes"], ["QUOTE_NOT_IN_REFERENCED_CHUNK"])
        self.assertEqual(call.call_args_list, [call_args(55, False), call_args(20, True)])


class PersianQuoteTests(unittest.TestCase):
    def test_contextual_example_repair_must_quote_the_selected_chunk(self):
        from src.phase3.rag_runtime.provider_generation import generate_with_bounded_retry

        self.assertTrue(is_follow_up("برای این مورد یک مثال بزن"))
        self.assertIn("در درخواست مثال، از نمونهٔ موجود در قطعه استفاده کن",
                      CITATION_REPAIR_GUIDANCE)
        self.assertIn("جمله، عدد یا نقل‌قول از تاریخچه نساز", CITATION_REPAIR_GUIDANCE)
        source = "برای مدیریت بدهی ابتدا بدهی‌ها را فهرست کنید."
        invalid = "برای مدیریت بدهی ابتدا بدهی‌های کوچک را پرداخت کنید."

        for repair_quote, expected in ((source, "READY"), (invalid, "REVIEW_REQUIRED")):
            calls = []

            def call(timeout, repair):
                calls.append(repair)
                offset, quote = exact_citation_span(source, repair_quote if repair else invalid)
                issues = ["CLAIM_1:QUOTE_NOT_IN_REFERENCED_CHUNK"] if offset < 0 else []
                return {"outcome": "ANSWER", "issues": issues, "claims": [
                    {"text": "بدهی‌ها را فهرست کنید.", "citation": {"chunk_id": "c1", "quote": quote}},
                ]}

            producer = generate_with_bounded_retry(
                call, (), producer_issue_category, clock=lambda: 0)
            self.assertEqual(calls, [False, True])
            self.assertEqual(public_result(producer)["state"], expected)

    def test_numeric_and_joiner_variants_keep_verbatim_evidence(self):
        chunk = "نرخ بهره می‌تواند به ۱۲٫۵ درصد برسد."
        self.assertEqual(exact_citation_span(chunk, "نرخ بهره میتواند به 12.5 درصد برسد."), (0, chunk))
        for quote in ("نرخ بهره میتواند به 125 درصد برسد.", "نرخ بهره میتواند به 12.6 درصد برسد."):
            self.assertEqual(exact_citation_span(chunk, quote), (-1, quote))

    def test_returns_verbatim_selected_chunk_span_after_typographic_match(self):
        original = "سواد مالي، پول را بودجه‌ بندی می‌کند."
        chunk = "پیشوند: «" + original + "» پسوند"
        offset, quote = exact_citation_span(chunk, "سواد مالی, پول را بودجه\nبندی می‌کند.")
        self.assertEqual(quote, original)
        self.assertEqual(chunk[offset:offset + len(quote)], original)
        literal = 'دربارهٔ «كار» و درآمد'
        self.assertEqual(exact_citation_span(literal, 'دربارهٔ "کار" و درآمد'), (0, literal))

    def test_rejects_fabrication_and_preserves_chunk_boundary(self):
        selected = "سواد مالی یعنی دانش و مهارت."
        for quote in ("سواد مالی یعنی ثروت.", "نقل‌قول از قطعه دیگر",
                      "سواد مالی مهارت", "؟"):
            with self.subTest(quote=quote):
                self.assertEqual(exact_citation_span(selected, quote), (-1, quote))

    def test_overlay_keeps_original_rejection_branch(self):
        source = (
            "                offset = source_text.find(quote)\n"
            "                if offset < 0:\n"
            "                    issues.append(f'CLAIM_{index}:QUOTE_NOT_IN_REFERENCED_CHUNK')\n"
        )
        overlay = overlay_citation_match(source)
        self.assertIn("offset, quote = exact_citation_span(source_text, quote)", overlay)
        self.assertTrue(overlay.endswith(source.split("\n", 1)[1]))
        with self.assertRaisesRegex(ValueError, "ANCHOR_MISMATCH"):
            overlay_citation_match(source * 2)


class ArvanGatewayTests(unittest.TestCase):
    def test_markdown_fence_keeps_answer_and_discards_separate_reasoning(self):
        from src.phase3.rag_runtime.provider_generation import InvalidProviderResponse, decode_provider_completion
        payload = "<<<ANSWER>>>\nNO_ANSWER\n<<<END_ANSWER>>>"
        wire = "```markdown\n" + payload + "\n```"
        msg = answer_message({"content": wire, "reasoning": "private"})
        self.assertEqual(msg, {"content": wire})
        self.assertEqual(parse_answer_content(msg["content"])["outcome"], "NO_ANSWER")
        self.assertEqual(metadata_issues(ALIAS, msg, {}, PROFILE), [])
        self.assertEqual(answer_message({"content": "<think>private</think>" + payload})["content"],
                         "<think>private</think>" + payload)
        for fn, raw, code in (
            (decode_provider_completion, b" ", "PROVIDER_BODY_EMPTY"),
            (decode_provider_completion, b'{"choices":[]}', "PROVIDER_CHOICES_EMPTY"),
            (answer_message, {"content": ""}, "PROVIDER_CONTENT_EMPTY"),
            (answer_message, {"content": "", "reasoning_content": "private"}, "PROVIDER_REASONING_ONLY"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(InvalidProviderResponse, f"^{code}$"):
                fn(raw)

    def test_exact_alias_with_explicit_zero(self):
        usage = {"completion_tokens_details": {"reasoning_tokens": 0}}
        self.assertEqual(metadata_issues(ALIAS, {}, usage, PROFILE), [])
        self.assertEqual(metadata_issues(
            {"model": "other/deepseek-v4-flash"}, {}, usage, PROFILE),
            ["RETURNED_MODEL_REVIEW"])

    def test_missing_reasoning_requires_approved_model_and_disabled_thinking(self):
        for usage in ({}, {"completion_tokens_details": {}}):
            self.assertEqual(metadata_issues(ALIAS, {}, usage, PROFILE), [])
        self.assertEqual(metadata_issues(ALIAS, {}, {}, {
            **PROFILE, "thinking": {"type": "enabled"}}), [REASONING])
        self.assertEqual(metadata_issues({"model": PROFILE["model"]}, {}, {}, PROFILE), [])
        self.assertEqual(metadata_issues({"model": "other"}, {}, {}, PROFILE),
                         ["RETURNED_MODEL_REVIEW", REASONING])

    def test_explicit_bad_reasoning_is_held(self):
        for usage, reason in (
            ({"reasoning_tokens": None}, "REASONING_COUNT_INVALID"),
            ({"reasoning_tokens": False}, "REASONING_COUNT_INVALID"),
            ({"completion_tokens_details": None}, "REASONING_USAGE_INVALID"),
        ):
            with self.subTest(usage=usage):
                self.assertEqual(metadata_issues(ALIAS, {}, usage, PROFILE), [reason])
        self.assertEqual(metadata_issues(
            ALIAS, {"reasoning_content": "unexpected"}, {}, PROFILE),
            ["REASONING_CONTENT_PRESENT"])

    def test_reasoning_usage_is_logged_only_for_clean_grounded_answers(self):
        usage = {"completion_tokens_details": {"reasoning_tokens": 7}}
        self.assertEqual(metadata_issues(ALIAS, {"content": "{}"}, usage, PROFILE), [])
        self.assertEqual(metadata_issues(ALIAS, {}, usage, {
            **PROFILE, "thinking": {"type": "enabled"}}), ["REASONING_TOKENS_NONZERO"])
        answer = {"outcome": "ANSWER", "issues": [], "claims": [
            {"text": "پاسخ", "citation": {"chunk_id": "c1", "quote": "شاهد"}}]}
        with self.assertLogs("arvan_gateway", level="WARNING") as logs:
            result = finalize_generation(answer, usage)
        self.assertEqual(public_result(result)["state"], "READY")
        self.assertEqual(logs.output, [
            "WARNING:arvan_gateway:ARVAN_PROVIDER_REASONING_TOKENS_REPORTED"])
        with patch("arvan_gateway.logger.warning") as warn:
            rejected = {**answer, "issues": ["QUOTE_NOT_VERIFIED"]}
            self.assertEqual(public_result(finalize_generation(rejected, usage))["state"],
                             "REVIEW_REQUIRED")
            leaky = {**answer, "claims": [{"text": "<think>private</think>",
                                         "citation": {"chunk_id": "c1", "quote": "شاهد"}}]}
            self.assertEqual(public_result(finalize_generation(leaky, usage))["state"],
                             "REVIEW_REQUIRED")
            warn.assert_not_called()
        self.assertEqual(metadata_issues(ALIAS, {"content": '<analysis>private</analysis>'},
                                         usage, PROFILE), ["REASONING_CONTENT_PRESENT"])

    def test_separate_reasoning_is_discarded_without_altering_grounded_output(self):
        answer = {"outcome": "ANSWER", "claims": [
            {"text": "پاسخ", "citation": {"chunk_id": "c1", "quote": "شاهد"}}]}
        message = {"role": "assistant", "content": json.dumps(answer),
                   "reasoning_content": "private", "reasoning": {"text": "private"},
                   "reasoning_details": [{"text": "private"}]}
        for profile in (PROFILE, {"model": "Gemini-2.5-Flash-lite"}):
            with self.subTest(profile=profile), self.assertLogs("arvan_gateway") as logs:
                clean = isolate_reasoning_content(message)
                self.assertEqual(clean, {"role": "assistant", "content": message["content"]})
                usage = {"reasoning_tokens": 0}
                issues = metadata_issues({"model": profile["model"]}, clean, usage, profile)
                self.assertEqual(issues, [])
                result = finalize_generation({**json.loads(clean["content"]), "issues": issues}, usage)
                self.assertEqual(public_result(result), {"state": "READY", "outcome": "ANSWER",
                    "claims": [{"text": "پاسخ", "quote": "شاهد", "chunk_id": "c1"}]})
                self.assertEqual(logs.output, [
                    "WARNING:arvan_gateway:ARVAN_PROVIDER_SEPARATE_REASONING_DISCARDED"])
        self.assertEqual(message["reasoning_content"], "private")

    def test_inline_reasoning_is_rejected_in_message_text_and_quote(self):
        for marker in ("<think>private</think>", "&lt;think&gt;private",
                       "<|channel|>analysis<|message|>private", "**تحلیل داخلی:** private"):
            with self.subTest(marker=marker):
                clean = isolate_reasoning_content({"content": marker, "reasoning": None})
                self.assertEqual(metadata_issues(ALIAS, clean, {}, PROFILE),
                                 ["REASONING_CONTENT_PRESENT"])
                for field in ("text", "quote"):
                    with self.subTest(field=field):
                        claim = {"text": "پاسخ", "citation": {"chunk_id": "c1", "quote": "شاهد"}}
                        target = claim if field == "text" else claim["citation"]
                        target[field] = marker
                        raw = {"outcome": "ANSWER", "issues": [], "claims": [claim]}
                        checked = finalize_generation(raw, {})
                        self.assertEqual(checked["issues"], ["REASONING_CONTENT_PRESENT"])
                        self.assertEqual(public_result(checked),
                                         {"state": "REVIEW_REQUIRED", "outcome": None, "claims": []})
                        with self.assertRaises(DispatchClaimDenied):
                            public_result(raw)
                        saved_claim = {"text": "پاسخ", "quote": "شاهد", "chunk_id": "c1"}
                        saved_claim[field] = marker
                        saved = {"state": "READY", "outcome": "ANSWER", "claims": [saved_claim]}
                        self.assertEqual(user_live_result(saved), {
                            "state": "UNKNOWN", "outcome": None, "claims": [],
                            "failure": "TECHNICAL_ERROR"})

    def test_retry_for_provider_finish_or_usage_requires_fresh_validated_answer(self):
        for issue in PROVIDER_RESPONSE_ISSUES:
            with self.subTest(issue=issue):
                rejected = {"outcome": "ANSWER", "issues": [issue]}
                repeated = Mock(side_effect=[rejected, rejected])
                self.assertEqual(public_result(generate_with_reasoning_retry(
                    repeated, PROVIDER_RESPONSE_ISSUES))["state"], "REVIEW_REQUIRED")
                self.assertEqual(repeated.call_count, 2)

    def test_retry_for_bad_quote_revalidates_and_never_projects_initial_answer(self):
        bad = {"outcome": "ANSWER", "issues": ["CLAIM_1:QUOTE_NOT_IN_REFERENCED_CHUNK"]}
        good = {"outcome": "ANSWER", "issues": [], "claims": [
            {"text": "پاسخ", "citation": {"chunk_id": "c1", "quote": "شاهد"}}]}
        self.assertEqual(producer_issue_category(bad["issues"][0]), "QUOTE_NOT_IN_REFERENCED_CHUNK")
        self.assertIsNone(producer_issue_category("CLAIM_1:UNTRUSTED_DETAIL"))
        self.assertEqual(public_result(bad)["state"], "REVIEW_REQUIRED")
        call = Mock(side_effect=[bad, good])
        healed = generate_with_reasoning_retry(call, REASONING_REVIEW_REASONS)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(public_result(healed)["state"], "READY")

    def test_reasoning_retry_accepts_only_a_fresh_validated_result(self):
        answer = {"outcome": "ANSWER", "issues": [], "claims": [
            {"text": "پاسخ", "citation": {"chunk_id": "c1", "quote": "شاهد"}}]}
        for reason in REASONING_REVIEW_REASONS:
            with self.subTest(reason=reason):
                rejected = {**answer, "issues": [reason]}
                self.assertEqual(public_result(rejected)["state"], "REVIEW_REQUIRED")
                call = Mock(side_effect=[rejected, answer])
                with patch("time.monotonic", side_effect=[0, 100]):
                    result = generate_with_reasoning_retry(call, REASONING_REVIEW_REASONS)
                self.assertEqual([args.args for args in call.call_args_list],
                                 [(180, False), (140, True)])
                self.assertEqual(public_result(result)["state"], "READY")

    def test_retry_does_not_accept_bad_citations_or_retry_unrelated_rejections(self):
        rejected = {"outcome": "ANSWER", "issues": ["REASONING_CONTENT_PRESENT"]}
        evidence_failure = {"outcome": "ANSWER", "issues": ["QUOTE_NOT_VERIFIED"]}
        call = Mock(side_effect=[rejected, evidence_failure])
        self.assertEqual(public_result(generate_with_reasoning_retry(
            call, REASONING_REVIEW_REASONS))["state"], "REVIEW_REQUIRED")
        self.assertEqual(call.call_count, 2)
        call = Mock(return_value=evidence_failure)
        self.assertIs(generate_with_reasoning_retry(call, REASONING_REVIEW_REASONS), evidence_failure)
        call.assert_called_once_with(180, False)

    def test_multipart_guidance_preserves_parts_and_rejects_invented_evidence(self):
        rewrite = multipart_rewrite_guidance()
        self.assertIn("هر بخش، مقایسه و قید لازم را حفظ کن", rewrite)
        self.assertIn("هیچ بخش مستقلی را حذف", rewrite)
        generate = advisory_style()
        self.assertIn("ترتیب اصلی شماره‌گذاری", generate)
        self.assertIn("برای این بخش شواهد کافی ندارم", generate)
        self.assertIn("ادعا یا استناد نساز", generate)
        self.assertIn("NO_ANSWER", generate)
        self.assertIn("تطابق دقیق نقل‌قول‌ها", generate)

    def test_overlay_applies_to_actual_pin_when_bundle_is_available(self):
        file = ROOT / "artifacts/nb23-v4-bundle/engine.py"
        if not file.is_file():
            self.skipTest("local pinned upstream artifact absent")
        source = file.read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), ENGINE_SHA)
        from src.phase3.rag_runtime.provider_generation import overlay_answer_recovery, overlay_provider_usage
        ns = {"__name__": "arvan_engine_test", "metadata_issues": metadata_issues}
        patched = overlay_answer_recovery(overlay_provider_usage(overlay_generation(source.decode())))
        exec(compile(patched, str(file), "exec"), ns)
        self.assertIn("diagnostic_root", inspect.signature(ns["generate"]).parameters)
        with self.assertRaisesRegex(ValueError, "ANCHOR_MISMATCH"):
            overlay_generation(source.decode().replace("RETURNED_MODEL_REVIEW", "CHANGED"))


    def test_pinned_gate_preserves_native_answer_without_legacy_claims_schema(self):
        file = ROOT / "artifacts/nb23-v4-bundle/engine.py"
        if not file.is_file():
            self.skipTest("local pinned upstream artifact absent")
        source = file.read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), ENGINE_SHA)
        code = overlay_generation(source.decode())
        self.assertIn('"content": answer_system_prompt(reasoning_retry=reasoning_retry)', code)
        validation = dedent(code[code.index("    outcome, resolved, markdown, text_issues"):
                                 code.index("    status = (")])
        self.assertNotIn("json.loads", validation)
        quote = "خرید مالکیت ایجاد می‌کند و اجاره مستلزم پرداخت اجاره‌بهاست."
        evidence = {1: ({"chunk_id": "c1"}, quote)}
        comparison = (
            "سلام! هزینه‌ها را مقایسه کنید.\n\n### مقایسه\n\n"
            "| گزینه | معیار |\n| --- | --- |\n| خرید | مالکیت ایجاد می‌کند [2] |\n"
            "| اجاره | مستلزم پرداخت اجاره‌بهاست [2] |\n"
            "\nشاهد ناموجود [1].\n\n"
            "شرایط هر گزینه را جداگانه بررسی کنید.\n\n> **نکتهٔ کلیدی:** هزینه را بررسی کنید. [2]"
        )
        content = f"```markdown\n<< answer >>\n{comparison}\n### منابع\nچیزی نامعتبر\n- c1 ｜ {quote}\n```"
        namespace = {"message": {"content": content}, "issues": [], "evidence": evidence,
                     "parse_answer_content": parse_answer_content, "resolve_text_answer": resolve_text_answer}
        exec(validation, namespace)
        self.assertEqual(namespace["issues"], [])
        self.assertEqual(namespace["outcome"], "ANSWER")
        self.assertEqual(namespace["resolved"][0]["citation"]["quote"], quote)
        markdown = namespace["markdown"]
        self.assertTrue(markdown.startswith("هزینه‌ها"))
        self.assertIn("| اجاره |", markdown)
        self.assertIn("شرایط هر گزینه را جداگانه بررسی کنید.", markdown)
        self.assertNotIn("شاهد ناموجود", markdown)

    def test_missing_source_section_recovers_only_a_verified_body_span(self):
        quote = "ارزش خالص برابر با دارایی‌ها منهای بدهی‌هاست."
        evidence = {1: ({"chunk_id": "c1"}, quote)}
        answer = "<<<ANSWER>>>\n### روش محاسبه\n\nارزش خالص برابر با دارایی ها منهای بدهی هاست."
        outcome, claims, markdown, issues = resolve_text_answer(parse_answer_content(answer), evidence)
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertIn("### روش محاسبه", markdown)
        self.assertEqual(claims[0]["citation"]["quote"], quote)
        ungrounded = parse_answer_content("<<<ANSWER>>>\nاین پاسخ شاهدی در منبع ندارد.")
        self.assertEqual(resolve_text_answer(ungrounded, evidence)[-1], ["VERIFIED_SOURCE_MISSING"])
        self.assertEqual(resolve_text_answer(parse_answer_content('{"outcome":"ANSWER"}'), evidence)[-1],
                         ["ANSWER_TEXT_MISSING"])

    def test_repair_uses_the_same_text_validator_and_never_renders_source_fragments(self):
        from src.phase3.rag_runtime.provider_generation import generate_with_bounded_retry
        quote = "برای محاسبه، قیمت نقد و مبلغ کل اقساط را مقایسه کنید."
        evidence = {1: ({"chunk_id": "c1"}, quote)}
        calls = []
        def generate(timeout, repair):
            calls.append(repair)
            content = (f"### محاسبه\n\nپرداخت کل را با قیمت نقد مقایسه کنید.\n\nمنابع:\n{quote}"
                       if repair else "<<<ANSWER>>>\nچیزی نامرتبط بدون شاهد")
            outcome, claims, markdown, issues = resolve_text_answer(parse_answer_content(content), evidence)
            return {"outcome": outcome, "claims": claims, "answer_markdown": markdown, "issues": issues}
        result = generate_with_bounded_retry(generate, (), producer_issue_category)
        self.assertEqual(calls, [False, True])
        self.assertEqual(public_result(result)["state"], "READY")
        self.assertIn("پرداخت کل را با قیمت نقد مقایسه کنید.", result["answer_markdown"])
        self.assertNotIn(quote, result["answer_markdown"])

    def test_repeated_truncated_answer_boundary_and_statuses_do_not_leak(self):
        quote = "ارزش خالص برابر با دارایی منهای بدهی است."
        for marker in ("<<<ANSWER", "<<<ANSWER>>>"):
            with self.subTest(marker=marker):
                wire = (f"<<<ANSWER>>>\n{quote} [1] [READY] NO_ANSWER [NO_ANSWER]\n"
                        f"{marker}\nپاراگراف تکراری مدل\n<<<SOURCES>>>\nc1 | {quote}")
                outcome, _, markdown, issues = resolve_text_answer(
                    parse_answer_content(wire), {1: ({"chunk_id": "c1"}, quote)})
                self.assertEqual((outcome, issues, markdown), ("ANSWER", [], quote))
        self.assertEqual(parse_answer_content("<<<ANSWER>>>\n[NO_ANSWER]")["outcome"], "NO_ANSWER")

    def test_net_worth_recovers_implicit_source_before_end_sources_without_tag_leak(self):
        quote = "ثروت خالص = دارایی‌ها - بدهی‌ها"
        markdown = "ثروت خالص = دارایی‌ها − بدهی‌ها\n\n1. دارایی‌ها را جمع کنید. [1]\n2. بدهی‌ها را کم کنید. [1]"
        wire = f"<<<ANSWER>>>\n{markdown}\n<<<END_ANSWER>>>\nc1 | ثروت خالص = دارایی‌ها − بدهی‌ها\n<<<END_SOURCES>"
        outcome, claims, body, issues = resolve_text_answer(
            parse_answer_content(wire), {1: ({"chunk_id": "c1"}, quote)})
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertEqual(claims[0]["citation"]["quote"], quote)
        self.assertIn("دارایی‌ها − بدهی‌ها", body)
        self.assertIn("2. بدهی‌ها را کم کنید.", body)
        self.assertNotIn("<<<", body)

    def test_net_worth_equation_requires_equivalent_source_definition_in_order(self):
        quote = "ثروت خالص برابر است با کل دارایی‌ها منهای کل بدهی‌ها"
        evidence = {1: ({"chunk_id": "c1"}, "تعریف: " + quote + ".")}
        wire = "<<<ANSWER>>>\nثروت خالص = دارایی‌ها − بدهی‌ها\n\n1. دارایی‌ها را ثبت کنید.\n2. بدهی‌ها را کم کنید."
        outcome, claims, body, issues = resolve_text_answer(parse_answer_content(wire), evidence)
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertEqual(claims[0]["citation"]["quote"], quote)
        self.assertIn("دارایی‌ها − بدهی‌ها", body)
        bad = wire.replace("دارایی‌ها − بدهی‌ها", "بدهی‌ها − دارایی‌ها")
        self.assertEqual(resolve_text_answer(parse_answer_content(bad), evidence)[-1],
                         ["VERIFIED_SOURCE_MISSING"])
        self.assertEqual(resolve_text_answer(parse_answer_content(wire), {})[-1],
                         ["VERIFIED_SOURCE_MISSING"])

    def test_multipart_answer_preserves_cited_sentences_before_inline_closing_question(self):
        literacy = "سواد مالی توانایی استفاده از دانش مالی برای تصمیم‌گیری آگاهانه است."
        debt = "برای مدیریت بدهی، بدهی‌ها و اقساط را فهرست کنید."
        evidence = {1: ({"chunk_id": "c1"}, literacy), 2: ({"chunk_id": "c2"}, debt)}
        question = "سواد مالی چیه و بدهی رو چه طور مدیریت کنیم؟"
        # Synthetic model completion; the original production response body was not retained.
        body = f"{literacy} [1] {debt} [2] آیا میزان اقساط را می‌دانید؟"
        wire = f"<<<ANSWER>>>\n{body}\n<<<END_ANSWER>>>\n<<<SOURCES>>>\nc1 | {literacy}\nc2 | {debt}\n<<<END_SOURCES>>>"
        parsed = parse_answer_content(wire, {"c1", "c2"})
        outcome, claims, markdown, issues = resolve_text_answer(parsed, evidence)
        self.assertEqual((outcome, issues), ("ANSWER", []), question)
        self.assertEqual([claim["citation"]["quote"] for claim in claims], [literacy, debt])
        self.assertIn(literacy, markdown)
        self.assertIn(debt, markdown)
        self.assertLess(markdown.index(literacy), markdown.index(debt))
        self.assertTrue(markdown.endswith("آیا میزان اقساط را می‌دانید؟"))
        self.assertNotIn("[1]", markdown)
        result = public_result({"outcome": outcome, "claims": claims, "answer_markdown": markdown, "issues": issues})
        self.assertEqual(result["state"], "READY")
        self.assertEqual(result["answer_markdown"], markdown)
        self.assertEqual(user_live_result(result)["answer_markdown"], markdown)

    def test_inline_closing_question_does_not_bypass_numeric_or_citation_checks(self):
        literacy = "سواد مالی پایه تصمیم‌گیری آگاهانه است."
        debt = "بدهی‌ها را فهرست کنید."
        evidence = {1: ({"chunk_id": "c1"}, literacy), 2: ({"chunk_id": "c2"}, debt)}
        body = f"{literacy} [1] عدد ۹۹۹ میلیون تومان را بپردازید. [2] ادعای بدون شاهد. [3] {debt} [2] آیا بدهی دیگری دارید؟"
        wire = f"<<<ANSWER>>>\n{body}\n<<<SOURCES>>>\nc1 | {literacy}\nc2 | {debt}"
        outcome, _, markdown, issues = resolve_text_answer(parse_answer_content(wire), evidence)
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertIn(literacy, markdown)
        self.assertIn(debt, markdown)
        self.assertNotIn("۹۹۹", markdown)
        self.assertNotIn("ادعای بدون شاهد", markdown)
        self.assertTrue(markdown.endswith("آیا بدهی دیگری دارید؟"))

    def test_multipart_independently_cited_lines_survive_rejected_example(self):
        literacy = "سواد مالی یعنی توانایی تصمیم‌گیری آگاهانه درباره پول"
        debt = "بدهی‌ها و اقساط را فهرست کنید"
        evidence = {1: ({"chunk_id": "c1"}, literacy), 2: ({"chunk_id": "c2"}, debt)}
        body = f"{literacy} [1]\n{debt} [2]\nمثلاً مبلغ ۹۹۹ میلیون تومان را بپردازید. [2]"
        wire = f"<<<ANSWER>>>\n{body}\n<<<SOURCES>>>\nc1 | {literacy}\nc2 | {debt}"
        outcome, claims, markdown, issues = resolve_text_answer(parse_answer_content(wire), evidence)
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertEqual([claim["citation"]["quote"] for claim in claims], [literacy, debt])
        self.assertIn(literacy, markdown)
        self.assertIn(debt, markdown)
        self.assertNotIn("۹۹۹", markdown)
        self.assertNotIn("مثلاً مبلغ", markdown)
        self.assertEqual(public_result({"outcome": outcome, "claims": claims, "answer_markdown": markdown,
                                        "issues": issues})["state"], "READY")

    def test_multipart_separate_sections_without_terminal_periods_are_a_main_answer(self):
        literacy = "سواد مالی یعنی توانایی تصمیم‌گیری آگاهانه درباره پول"
        debt = "بدهی‌ها و اقساط را فهرست کنید"
        evidence = {1: ({"chunk_id": "c1"}, literacy), 2: ({"chunk_id": "c2"}, debt)}
        body = f"### سواد مالی چیست؟\n{literacy} [1]\n\n### مدیریت بدهی\n{debt} [2]\n\nآیا میزان اقساط را می‌دانید؟"
        wire = f"<<<ANSWER>>>\n{body}\n<<<SOURCES>>>\nc1 | {literacy}\nc2 | {debt}"
        outcome, claims, markdown, issues = resolve_text_answer(parse_answer_content(wire), evidence)
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertIn("### سواد مالی چیست؟", markdown)
        self.assertIn(literacy, markdown)
        self.assertIn("### مدیریت بدهی", markdown)
        self.assertIn(debt, markdown)
        self.assertEqual(public_result({"outcome": outcome, "claims": claims, "answer_markdown": markdown,
                                        "issues": issues})["state"], "READY")

    def test_multipart_projection_preserves_supported_part_and_explicit_evidence_gap(self):
        quote = "سواد مالی یعنی توانایی تصمیم‌گیری آگاهانه درباره پول."
        gap = "در منابع فعلی شاهد کافی برای روش مدیریت بدهی در این شرایط وجود ندارد."
        wire = f"<<<ANSWER>>>\n### تعریف سواد مالی\n{quote} [1]\n\n### مدیریت بدهی\n{gap}\n<<<SOURCES>>>\nc1 | {quote}"
        evidence = {1: ({"chunk_id": "c1"}, quote)}
        outcome, claims, markdown, issues = resolve_text_answer(parse_answer_content(wire), evidence)
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertEqual(len(claims), 1)
        self.assertIn(quote, markdown)
        self.assertIn(gap, markdown)
        self.assertEqual(public_result({"outcome": outcome, "claims": claims, "answer_markdown": markdown,
                                        "issues": issues})["state"], "READY")

    def test_fraud_intro_and_followup_without_signs_is_held_and_not_cached(self):
        quote = "وعدهٔ سود تضمینی و فشار برای تصمیم فوری از نشانه‌های خطر است."
        citation = {"text": quote, "citation": {"quote": quote, "chunk_id": "c1"}}
        evidence = {1: ({"chunk_id": "c1"}, quote)}
        opening = "نشانه‌های کلاهبرداری را جدی بگیرید."
        closing = "می‌خواهید این نشانه‌ها را با هم بررسی کنیم؟"
        shell = f"{opening} [1]\n\n{closing}"
        wire = f"<<<ANSWER>>>\n{shell}\n<<<SOURCES>>>\nc1 | {quote}"
        self.assertEqual(resolve_text_answer(parse_answer_content(wire), evidence)[-1],
                         ["ANSWER_BODY_MISSING_AFTER_PROJECTION"])
        with TemporaryDirectory() as folder:
            cache = ResponseCache(Path(folder), 60, "v25")
            producer = {"outcome": "ANSWER", "answer_markdown": shell, "claims": [citation], "issues": []}
            self.assertIsNone(cache.save("نشانه‌های کلاهبرداری؟", producer, contextual=False))
        complete = shell.replace(closing, "- وعدهٔ سود تضمینی [1]\n- فشار برای تصمیم فوری [1]\n\n" + closing)
        result = resolve_text_answer(parse_answer_content(wire.replace(shell, complete)), evidence)
        self.assertEqual(result[-1], [])
        self.assertIn("- فشار برای تصمیم فوری", result[2])

    def test_single_angle_source_boundary_with_no_end_answer(self):
        quote = "دارایی‌ها را با بدهی‌ها مقایسه کنید."
        wire = f"<<<ANSWER>>\n### روش\n\nابتدا دارایی‌ها را ثبت کنید. [1]\n<<< SOURCES >\nc1 | {quote}\n<<<END_SOURCES>"
        outcome, claims, markdown, issues = resolve_text_answer(
            parse_answer_content(wire), {1: ({"chunk_id": "c1"}, quote)})
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertEqual(claims[0]["citation"]["quote"], quote)
        self.assertNotIn("<<<", markdown)
        self.assertNotIn(quote, markdown)

    def test_implicit_source_rows_after_closing_question_do_not_leak(self):
        quote = "قیمت نقد و مجموع اقساط را با هم مقایسه کنید."
        body = "مجموع اقساط را بررسی کنید. آن را با قیمت نقد مقایسه کنید. [1]\n\nقیمت نقد چقدر است؟"
        parsed = parse_answer_content(f"<<<ANSWER>>>\n{body}\n| {quote}\n<<<END_SOURCES>")
        outcome, claims, markdown, issues = resolve_text_answer(parsed, {1: ({"chunk_id": "c1"}, quote)})
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertTrue(markdown.endswith("قیمت نقد چقدر است؟"))
        self.assertNotIn("|", markdown)
        self.assertNotIn(quote, markdown)

    def test_comparison_table_remains_a_complete_grounded_block(self):
        quote = "خرید مالکیت ایجاد می‌کند و اجاره مستلزم پرداخت اجاره‌بهاست."
        body = ("### مقایسه خرید و اجاره\n\nگزینه | مزایا | معایب\n--- | --- | ---\n"
                "خرید | مالکیت [1] | پرداخت اولیه\nاجاره | انعطاف [2] | اجاره‌بها\n\n"
                "نسخهٔ مناسب به شرایط شما بستگی دارد.\n<<<SOURCES>\nc1 | " + quote)
        _, _, markdown, issues = resolve_text_answer(parse_answer_content(body), {1: ({"chunk_id": "c1"}, quote)})
        self.assertEqual(issues, [])
        self.assertIn("خرید | مالکیت", markdown)
        self.assertIn("اجاره | انعطاف", markdown)
        self.assertIn("### مقایسه خرید و اجاره", markdown)
        self.assertIn("نسخهٔ مناسب به شرایط شما بستگی دارد.", markdown)

    def test_unattested_comparison_cell_cannot_discard_verified_table(self):
        quote = "خرید مالکیت ایجاد می‌کند و مستلزم پرداخت اولیه است. اجاره تعهد خرید ایجاد نمی‌کند."
        wire = (
            "<<<ANSWER>>>\n### خرید یا اجاره\n\n"
            "| گزینه | مزایا | معایب |\n| --- | --- | --- |\n"
            "| خرید | مالکیت [1] | پرداخت اولیه |\n"
            "| اجاره | بدون تعهد خرید [1] | افزایش قطعی ۹۹٪ |\n\n"
            "> **نکتهٔ کلیدی:** وجود تعهد خرید را بررسی کنید. [1]\n"
            "<<<SOURCES>\nc1 | " + quote + "\n<<<END_SOURCES>"
        )
        outcome, claims, markdown, issues = resolve_text_answer(
            parse_answer_content(wire), {1: ({"chunk_id": "c1"}, quote)})
        self.assertEqual((outcome, issues), ("ANSWER", []))
        self.assertEqual(len(claims), 1)
        self.assertIn("| خرید | مالکیت", markdown)
        self.assertIn("| اجاره | بدون تعهد خرید", markdown)
        self.assertIn("> **نکتهٔ کلیدی:**", markdown)
        self.assertNotIn("۹۹", markdown)
        self.assertNotIn("افزایش قطعی", markdown)
        self.assertNotIn("<<<", markdown)

    def test_note_and_closing_question_without_main_body_are_neither_ready_nor_cached(self):
        quote = "ارزش پول با گذشت زمان تغییر می‌کند."
        citation = {"text": quote, "citation": {"quote": quote, "chunk_id": "c1"}}
        evidence = {1: ({"chunk_id": "c1"}, quote)}
        for body in ("### ارزش زمانی پول\n\nمبلغ را می‌گویید؟",
                     "### ارزش زمانی پول\n\n> نکتهٔ کلیدی: ارزش پول تغییر می‌کند. [1]\n\nمبلغ را می‌گویید؟"):
            with self.subTest(body=body):
                self.assertEqual(resolve_text_answer(parse_answer_content(
                    f"{body}\n<<<SOURCES>\nc1 | {quote}"), evidence)[-1], ["ANSWER_BODY_MISSING_AFTER_PROJECTION"])
                producer = {"outcome": "ANSWER", "answer_markdown": body, "claims": [citation], "issues": []}
                with self.assertRaises(DispatchClaimDenied):
                    public_result(producer)
                with TemporaryDirectory() as folder:
                    cache = ResponseCache(Path(folder), 60, "v22")
                    self.assertIsNone(cache.save("ارزش زمانی پول", producer, contextual=False))
                    self.assertIsNone(cache.read("ارزش زمانی پول", contextual=False))

    def test_budget_keeps_cited_block_and_cleans_punctuation(self):
        claims = [{"citation": {"quote": "برای بودجه درآمد و مخارج ماه را ثبت کنید."}}]
        markdown = (
            "ثبت درآمد و مخارج، شروع بودجه‌بندی است.\n\n"
            "### مراحل\n"
            "۱. درآمد ماه را یادداشت کنید . ،\n"
            "۲. مخارج را ثبت کنید [منبع ۱] . ،\n"
            "۳. مبلغ ۹۹۹ تومان را کنار بگذارید.\n"
            "\nعدد فرضی [2]."
        )
        answer = verified_answer_markdown(markdown, claims)
        self.assertTrue(answer.startswith("ثبت درآمد و مخارج"))
        self.assertIn("\n1. درآمد ماه را یادداشت کنید.", answer)
        self.assertIn("\n2. مخارج را ثبت کنید.", answer)
        self.assertNotIn(". ،", answer)
        self.assertNotIn("۹۹۹", answer)
        self.assertNotIn("عدد فرضی", answer)
        self.assertEqual(verified_answer_markdown("۲. مخارج را ثبت کنید. 【۱】", claims),
                         "مخارج را ثبت کنید.")

    def test_soft_persian_quote_preserves_original_span_and_number(self):
        exact = "هزینهٔ اجاره، با نرخ ۱۲٫۵ درصد، بررسی می‌شود."
        chunk = "پیش از این جمله. " + exact + " جملهٔ بعدی."
        offset, quote = exact_citation_span(chunk, "هزینهٔ اجاره با نرخ 12.5 درصد بررسي می شود")
        self.assertGreaterEqual(offset, 0)
        self.assertEqual(quote, exact[:-1])
        self.assertEqual(chunk[offset:offset+len(quote)], quote)
        self.assertEqual(exact_citation_span(chunk, "با نرخ ۱۲۵ درصد")[0], -1)

    def test_prompt_v21_cache_namespace_does_not_read_prompt_v20_entries(self):
        worker = "a" * 64
        gateway = b"gateway"
        prefix = worker.encode() + gateway + ARVAN_ANSWER_MODEL.encode()
        old_version = hashlib.sha256(prefix + b"|grounded-cache-v29").hexdigest()
        new_version = _response_cache_version(worker, gateway)
        self.assertEqual(new_version, hashlib.sha256(prefix + b"|grounded-cache-v30").hexdigest())
        question = "نشانه‌های خطر چیست؟"
        producer = {
            "outcome": "ANSWER", "issues": [],
            "claims": [{"text": "نشانهٔ خطر", "citation": {"quote": "نشانهٔ خطر", "chunk_id": "chunk_1"}}],
            "answer_markdown": "نشانهٔ خطر را بررسی کنید.\n\n> هشدار: پیام پیشین",
        }
        with TemporaryDirectory() as folder:
            previous = ResponseCache(Path(folder), 60, old_version)
            current = ResponseCache(Path(folder), 60, new_version)
            previous.save(question, producer, contextual=False)
            self.assertIsNone(current.read(question, contextual=False))
            producer["answer_markdown"] = "نشانهٔ خطر را بررسی کنید.\n\n> تلنگر: پیش از تصمیم مکث کنید."
            current.save(question, producer, contextual=False)
            self.assertIn("> تلنگر:", current.read(question, contextual=False)["answer_markdown"])
            self.assertIn("> هشدار:", previous.read(question, contextual=False)["answer_markdown"])

    def test_prompt_v21_keeps_reviewed_structure_and_source_fidelity(self):
        sections = ("در جملهٔ اول", "قالب متنی", "نکتهٔ کلیدی:", "تلنگر:",
                    "جمع‌بندی تصمیم‌ساز")
        for phrase in (*sections, "برای هر مورد جداگانه", "گام‌به‌گام",
                       "مثال ملموس و تشبیه آشنا", "ترتیب دقیق مراحل", "تعریف هر اصطلاح"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, ANSWER_SYSTEM_PROMPT)
        self.assertNotIn("هشدار:", ANSWER_SYSTEM_PROMPT)

    def test_final_text_keeps_grounded_callout_without_generic_heading_or_stray_word(self):
        claims = [{"citation": {"quote": "وعدهٔ سود تضمینی و فشار برای تصمیم فوری از نشانه‌های خطر است."}}]
        text = ("personable\n\n### پاسخ کوتاه\n\nبه نشانه‌های خطر توجه کنید. [1]\n\n"
                "### نشانه‌ها\n- وعدهٔ سود تضمینی [1]\n"
                "- تضمین سود ۹۹٪\n- فشار برای تصمیم فوری [1]")
        for label in ("تلنگر", "هشدار"):
            with self.subTest(label=label):
                rendered = verified_answer_markdown(
                    text + f"\n\n> **{label}:** با عجله تصمیم نگیرید. [1]", claims)
                self.assertIn(f"> **{label}:** با عجله تصمیم نگیرید.", rendered)
                self.assertTrue(rendered.startswith("به نشانه‌های خطر"))
                self.assertIn("- وعدهٔ سود تضمینی", rendered)
                self.assertIn("- فشار برای تصمیم فوری", rendered)
                self.assertNotIn("۹۹", rendered)

    def test_net_worth_keeps_cited_prose_around_formula_when_example_is_rejected(self):
        claims = [{"citation": {"quote": "برای محاسبه ثروت خالص، بدهی‌ها را از دارایی‌ها کم کنید."}}]
        markdown = (
            "### محاسبه ثروت خالص\n"
            "ابتدا کل دارایی‌هایتان را مشخص کنید. [1]\n"
            "فرض کنید دارایی شما ۲٫۵ میلیون تومان است. [1]\n"
            "بدهی‌ها را از مجموع دارایی‌ها کم کنید. [1]\n"
            "این جمله شاهد مستقلی ندارد. [2]\n\n"
            "```formula\nثروت خالص = دارایی‌ها − بدهی‌ها [1]\n```"
        )

        rendered = verified_answer_markdown(markdown, claims)
        self.assertIn("ابتدا کل دارایی‌هایتان را مشخص کنید.", rendered)
        self.assertIn("بدهی‌ها را از مجموع دارایی‌ها کم کنید.", rendered)
        self.assertIn("```formula\nثروت خالص = دارایی‌ها − بدهی‌ها\n```", rendered)
        self.assertNotIn("۲٫۵", rendered)
        self.assertNotIn("شاهد مستقلی ندارد", rendered)

    def test_single_step_has_no_list_lead_and_financial_formula_survives(self):
        claims = [{"citation": {"quote": "ارزش خالص برابر با دارایی‌ها منهای بدهی‌هاست."}}]
        text = ("مراحل زیر را دنبال کنید: [1]\n\n۱. کل بدهی را از دارایی کم کنید. [1]\n\n"
                "```formula\nارزش خالص = دارایی‌ها − بدهی‌ها\n```")
        rendered = verified_answer_markdown(text, claims)
        self.assertTrue(rendered.startswith("کل بدهی را از دارایی کم کنید."))
        self.assertIn("```formula\nارزش خالص = دارایی‌ها − بدهی‌ها\n```", rendered)
        self.assertNotIn("مراحل زیر", rendered)

    def test_stopped_late_answer_has_one_short_evidence_repair_inside_existing_cutoff(self):
        from src.phase3.rag_runtime.provider_generation import (
            generate_with_bounded_retry, provider_request_context,
        )
        quote = "نیاز چیزی است که برای زندگی ضروری است."
        evidence = {1: ({"chunk_id": "c1"}, quote)}
        wire = f"<<<ANSWER>>>\n{quote} [1]\nخواسته انتخابی است. [1]\n<<<SOURCES>>>\nc1 | {quote}"
        outcome, claims, markdown, issues = resolve_text_answer(parse_answer_content(wire), evidence)
        recovered = {"outcome": outcome, "claims": claims, "answer_markdown": markdown, "issues": issues}
        for issue in ("ANSWER_TEXT_MISSING", "VERIFIED_SOURCE_MISSING"):
            with self.subTest(issue=issue):
                now = 40
                calls = []
                def call(timeout, repair):
                    nonlocal now
                    calls.append((timeout, repair))
                    if not repair:
                        now = 46
                        return {"outcome": None, "claims": [], "issues": [issue]}
                    now = 50
                    return recovered
                with provider_request_context("a" * 32, "b" * 32, deadline=150, evidence_deadline=56):
                    result = generate_with_bounded_retry(call, (), producer_issue_category, clock=lambda: now)
                self.assertEqual(calls, [(55, False), (10, True)])
                self.assertEqual(public_result(result)["state"], "READY")
                self.assertEqual(result["outcome"], "ANSWER")

    def test_late_evidence_miss_abstains_without_repair(self):
        from src.phase3.rag_runtime.provider_generation import (
            generate_with_bounded_retry, provider_request_context,
        )
        call = Mock(return_value={"outcome": None, "claims": [], "issues": ["ANSWER_TEXT_MISSING"]})
        now = iter((44, 44, 49, 49))
        with provider_request_context("a" * 32, "b" * 32, deadline=150, evidence_deadline=56):
            result = generate_with_bounded_retry(call, (), producer_issue_category, clock=lambda: next(now))
        call.assert_called_once_with(55, False)
        self.assertEqual(public_result(result), {"state": "READY", "outcome": "NO_ANSWER", "claims": []})

    def test_malformed_optional_chart_does_not_trigger_repair_for_grounded_distribution(self):
        from src.phase3.rag_runtime.provider_generation import generate_with_bounded_retry
        quote = "سهم خرج ۴۰ درصد، پس‌انداز ۳۰ درصد، سرمایه‌گذاری ۲۰ درصد و هدیه ۱۰ درصد است."
        wire = f"<<<ANSWER>>>\nتقسیم درآمد را در چهار دسته بررسی کنید. [1]\n<<<END_ANSWER>>>\n<<<SOURCES>>>\nc1 | {quote}\n<<<END_SOURCES>>>"
        content = wire + "\n```chart\nخراب | ۹۹ <think>metadata</think>"
        self.assertEqual(metadata_issues(ALIAS, {"content": content}, {}, PROFILE), [])
        parsed = parse_answer_content(content)
        outcome, claims, markdown, issues = resolve_text_answer(parsed, {1: ({"chunk_id": "c1"}, quote)})
        call = Mock(return_value={"outcome": outcome, "claims": claims, "answer_markdown": markdown, "issues": issues})
        self.assertEqual(generate_with_bounded_retry(call, (), producer_issue_category)["outcome"], "ANSWER")
        call.assert_called_once()
        self.assertNotIn("```chart", markdown)

    def test_income_chart_and_single_plain_closing_question(self):
        claims = [{"citation": {"quote": "۴۰ درصد خرج، ۳۰ درصد پس‌انداز، ۲۰ درصد سرمایه‌گذاری و ۱۰ درصد هدیه."}}]
        markdown = (
            "درآمدتان را تقسیم کنید..〔1〕 مکث...〔1〕\n\n"
            "```chart\nتقسیم درآمد\nخرج | ۴۰٪\nپس‌انداز | ۳۰\n"
            "سرمایه‌گذاری | ۲۰\nهدیه | ۱۰\n```\n\n"
            "۱. درآمد ماهانه‌تان چقدر است؟ هزینهٔ ثابت چطور؟\n"
            "- هزینهٔ ضروری را هم می‌گویید؟"
        )
        result = verified_answer_markdown(markdown, claims)
        self.assertIn("تقسیم کنید. مکث...", result)
        self.assertTrue(result.endswith("\n\nدرآمد ماهانه‌تان چقدر است؟"))
        self.assertNotIn("هزینهٔ", result)
        payload = json.loads(result.split("```chart\n")[1].split("\n```")[0])
        self.assertEqual([item["value"] for item in payload["items"]], [40, 30, 20, 10])
        self.assertNotIn("```chart", verified_answer_markdown(markdown.replace("هدیه | ۱۰", "هدیه | ۱۱"), claims))

    def test_incomplete_optional_chart_cannot_hide_cited_comparison_or_sources(self):
        quote = "خرید و اجاره شرایط متفاوتی دارند."
        table = "معیار | گزینه\n--- | ---\nمسکن | خرید و اجاره 〔1〕"
        wire = (
            "<<<ANSWER>>>\n### مقایسه\n\n```chart\nنمودار ناقص\n"
            "<<<SOURCES>>>\nچیز نامعتبر\n```\n\n"
            "```chart\nبدون پایان\nخراب | ۳۵\n"
            f"{table}\n<<<END_ANSWER>>>\n```\n"
            f"<<<SOURCES>>>\n| 1 | {quote} |\n<<<END_SOURCES>>>"
        )
        parsed = parse_answer_content(wire)
        self.assertEqual(parsed["citations"], [{"chunk_id": "1", "quote": quote}])
        self.assertEqual(resolve_text_answer(parsed, {1: ({"chunk_id": "c1"}, quote)})[0], "ANSWER")
        result = verified_answer_markdown(parsed["answer_markdown"], [{"citation": {"quote": quote}}])
        self.assertIn(table.replace(" 〔1〕", ""), result)
        self.assertNotIn("```chart", result)
        self.assertNotIn("چیز نامعتبر", result)

    def test_accidental_json_envelope_still_requires_verified_sources(self):
        from src.phase3.rag_runtime.provider_generation import recover_answer_envelope

        quote = "درآمدتان را برای هزینه‌های ماهانه تقسیم کنید."
        evidence = {1: ({"chunk_id": "c1"}, quote)}
        envelope = {"answer_markdown": quote, "citations": [{"chunk_id": "c1", "quote": quote}]}
        parsed = recover_answer_envelope(json.dumps(envelope), {"c1"}, parse_answer_content)
        self.assertEqual(resolve_text_answer(parsed, evidence)[0], "ANSWER")
        self.assertEqual(resolve_text_answer(parsed, {})[-1], ["VERIFIED_SOURCE_MISSING"])

    def test_exactly_completed_answer_at_token_limit_reaches_evidence_gate(self):
        from src.phase3.rag_runtime.provider_generation import review_answer_finish

        core = "<<<ANSWER>>>\nپاسخ مستند\n<<<END_ANSWER>>>\n<<<SOURCES>>>\nc1 | شاهد\n<<<END_SOURCES>>>"
        message = {"role": "assistant", "content": core}
        self.assertFalse(review_answer_finish(message, "length", finish_review_required))
        self.assertTrue(review_answer_finish({**message, "content": core[:-5]}, "length", finish_review_required))

    def test_provider_length_on_optional_trailing_chart_preserves_complete_answer(self):
        quote = "درآمدتان را تقسیم کنید."
        core = f"<<<ANSWER>>>\n{quote}〔1〕\n<<<END_ANSWER>>>\n<<<SOURCES>>>\n1 | {quote}\n<<<END_SOURCES>>>\n"
        content = core + "```chart\nتقسیم درآمد\nهزینه |"
        message = {"role": "assistant", "content": content}
        self.assertFalse(finish_review_required(message, "length"))
        self.assertTrue(finish_review_required({**message, "content": core}, "length"))
        self.assertTrue(finish_review_required({**message, "role": "tool"}, "length"))
        parsed = parse_answer_content(content)
        self.assertEqual(verified_answer_markdown(
            parsed["answer_markdown"], [{"citation": {"quote": quote}}]), quote)

    def test_punctuation_cleaned_after_citations(self):
        quote = "تقسیم کنید.. مکث... ادامه دهید.، تمام شد., گام بعد،. پایان ."
        claims = [{"citation": {"quote": quote}}]
        expected = "تقسیم کنید. مکث... ادامه دهید. تمام شد. گام بعد. پایان."
        self.assertEqual(verified_answer_markdown(quote + "〔1〕", claims), expected)

    def test_removed_chart_or_unsupported_list_does_not_leave_dangling_colon(self):
        claims = [{"citation": {"quote": "سهم مسکن ۴۰ درصد است."}}]
        lead = "در حوزه امور مالی است:"
        note = "> **نکتهٔ کلیدی:** سهم مسکن ۴۰ درصد است."
        tail = "مبلغ مسکن را می‌گویید؟"
        for omitted in (
            '```chart\nمسکن\nمسکن | ۴۱\n```',
            "- مثالی بدون ارجاع معتبر [2]",
        ):
            with self.subTest(omitted=omitted):
                markdown = f"{lead}〔1〕\n\n{omitted}\n\n{note}〔1〕\n\n{tail}"
                result = verified_answer_markdown(markdown, claims)
                self.assertTrue(result.startswith(lead[:-1] + "."))
                self.assertIn(note, result)
                self.assertTrue(result.endswith(tail))
                self.assertNotIn(omitted, result)
        supported = f"{lead}〔1〕\n\n1. سهم مسکن ۴۰ درصد است.〔1〕\n2. سهم مسکن را بررسی کنید.〔1〕"
        self.assertTrue(verified_answer_markdown(supported, claims).startswith(lead))
        table = "| گزینه | معیار |\n| --- | --- |\n| اجاره | سهم مسکن ۴۰ درصد است.〔1〕 |"
        self.assertTrue(verified_answer_markdown(f"{lead}〔1〕\n\n{table}", claims).startswith(lead))

    def test_abstention_does_not_retry_and_late_abstention_times_out(self):
        from src.phase3.rag_runtime.provider_generation import (
            InvalidProviderResponse, PROVIDER_REFUSAL, generate_with_bounded_retry,
        )
        abstention = {"outcome": "NO_ANSWER", "claims": [], "issues": []}
        call = Mock(return_value=abstention)
        self.assertIs(generate_with_bounded_retry(call, (), producer_issue_category,
                                                  clock=lambda: 0), abstention)
        call.assert_called_once_with(55, False)
        call.reset_mock()
        with self.assertRaises(TimeoutError):
            generate_with_bounded_retry(call, (), producer_issue_category,
                                        clock=Mock(side_effect=[0, 0, 76]))
        call.assert_called_once_with(55, False)

        refusal = Mock(side_effect=InvalidProviderResponse(PROVIDER_REFUSAL))
        result = generate_with_bounded_retry(refusal, (), producer_issue_category, clock=lambda: 0)
        self.assertEqual(result["issues"], [PROVIDER_REFUSAL])
        refusal.assert_called_once_with(55, False)
        with self.assertRaisesRegex(InvalidProviderResponse, PROVIDER_REFUSAL):
            answer_message({"content": ""}, finish_reason="content_filter")


class ArvanScopeRoutingTests(unittest.TestCase):
    def assert_dispatch_route(self, question, router, *, expected, uses_router=False):
        binding = InvitedBinding("owner", "3" * 64, 0, 1, None, "conversation",
                                 "client", "key12345", "a" * 32, "b" * 32, "c" * 32)
        done = Event()
        answer = {"outcome": "ANSWER", "issues": [], "claims": [
            {"text": "پاسخ مستند", "citation": {"chunk_id": "c1", "quote": "شاهد"}}]}
        generate = Mock(return_value=answer)
        worker = Mock(side_effect=lambda req, _: {
            "attempt_id": req["attempt_id"], "source": {"question": req["question"]}})
        with TemporaryDirectory() as folder:
            service = ArvanLiveDispatch(Path("/unused"), generate, LiveAnswerStore(Path(folder)),
                                        scope_router=router)
            try:
                service._exchange = worker
                self.assertTrue(service.reserve_slot("owner"))
                permit = CommittedDispatchPermit("owner", AttemptBinding(
                    binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
                service.enqueue(permit, binding, question, "message", on_complete=lambda *_: done.set())
                self.assertTrue(done.wait(5))
                result = service.read(binding, "message")
                if expected is None:
                    self.assertEqual(result["outcome"], "ANSWER")
                    worker.assert_called_once()
                    self.assertEqual(worker.call_args.args[0]["question"], question)
                    generate.assert_called_once()
                else:
                    self.assertEqual(result["outcome"], "CONVERSATIONAL")
                    self.assertIn(expected, result["reply"])
                    self.assertEqual(result["claims"], [])
                    worker.assert_not_called()
                    generate.assert_not_called()
                if uses_router:
                    router.assert_called_once_with(question, ())
                else:
                    router.assert_not_called()
            finally:
                service.close()

    def test_financial_and_mixed_turns_bypass_the_scope_classifier(self):
        for question in (
            "برای شغل دوم چه پیشنهادی داری؟",
            "سلام، درباره شغل و درآمد چه پیشنهادی داری؟",
            "سلام، برای امرار معاش چه پیشنهادی داری؟",
            "درود، چطور هزینه‌های معیشت را کمتر کنم؟",
            "سلام، برای کار پاره‌وقت چه پیشنهادی داری؟",
            "ممنون، برای تامين زندگی چه کنم؟",
            "سلام، برای پس‌انداز چطور برنامه‌ریزی کنم؟",
            "سلام، بودجه را چطور تنظیم کنم؟",
            "درباره فوتبال توضیح بده و بگو هزینه‌اش چقدر است",
            "چه مدلی هستی و چطور درآمدم را بیشتر کنم؟",
            "سلام، مشاور مالی هستی و چطور برای بدهی‌ام برنامه بریزم؟",
            "مشاوره مالی چیست؟",
            "درباره خرید ماشین چی میدونی؟",
            "بیشتر توضیح بده درباره بودجه",
        ):
            with self.subTest(question=question):
                self.assert_dispatch_route(question, Mock(return_value="GREETING"), expected=None)

    def test_pure_social_and_identity_turns_stay_local(self):
        for question, reply in (
            ("سلام!", "سلام"),
            ("سلام، حال شما چطوره؟", "سلام"),
            ("خیلی ممنون", "خواهش می‌کنم"),
            ("سلام، چه مدلی هستی؟", "من دستیار هوشمند سواد مالی‌ام"),
            ("تو کی هستی؟ چه کمکی می‌تونی بکنی؟", "من دستیار هوشمند سواد مالی‌ام"),
            ("سلام شما مشاور مالی هستی؟", "بر پایهٔ منابع متقن"),
            ("آیا مشاور مالی هستی؟", "بر پایهٔ منابع متقن"),
            ("مشاور مالی هستی؟", "بر پایهٔ منابع متقن"),
            ("تو دستیار سواد مالی هستی؟", "بر پایهٔ منابع متقن"),
            ("درود، آیا شما دستیار هوشمند سواد مالی هستید؟", "بر پایهٔ منابع متقن"),
            ("هدفت چیه؟", "آرامش و آزادی مالی"),
            ("یعنی کل دانش تو همین‌قدره؟؟؟", "شواهدی محدود"),
            ("منابعت چیه؟", "منابع متقن"),
            ("چطور می‌تونی بهم کمک کنی؟", "تصمیم‌گیری مالی"),
        ):
            with self.subTest(question=question):
                self.assert_dispatch_route(question, Mock(), expected=reply)

    def test_clear_out_of_scope_turns_do_not_call_the_worker(self):
        for question in ("سلام، درباره فوتبال توضیح بده", "طرز تهیه کیک", "رییس جمهور ایران کیه؟"):
            with self.subTest(question=question):
                self.assert_dispatch_route(question, Mock(), expected=OUT_OF_SCOPE_REPLY)
        self.assert_dispatch_route("پایتخت ژاپن کجاست؟", Mock(), expected=OUT_OF_SCOPE_REPLY)

    def test_ambiguous_or_invalid_scope_results_fall_back_to_rag(self):
        question = "سلام، می‌شود راهنمایی‌ام کنی؟"
        for response in (
            '{"route":"FINANCIAL"}', '{"route":"GREETING"}', '{"route":"IDENTITY"}',
            '{"route":"OUT_OF_SCOPE"}', '{"route":"GREETING","route":"IDENTITY"}',
            "not JSON", '["OUT_OF_SCOPE"]',
        ):
            with self.subTest(response=response):
                router = Mock(side_effect=lambda *_: _parse_scope_route(response))
                self.assert_dispatch_route(question, router, expected=None, uses_router=True)
        for failure in (TimeoutError(), RuntimeError("unavailable")):
            with self.subTest(failure=type(failure).__name__):
                self.assert_dispatch_route(question, Mock(side_effect=failure),
                                           expected=None, uses_router=True)


class ArvanQueueTests(unittest.TestCase):
    def test_follow_up_without_prior_answer_is_saved_as_clarification(self):
        binding = InvitedBinding("owner", "3" * 64, 0, 1, None, "conversation",
                                 "client", "key12345", "a" * 32, "b" * 32, "c" * 32)
        with TemporaryDirectory() as folder:
            store = LiveAnswerStore(Path(folder))
            service = ArvanLiveDispatch(Path("/unused"), Mock(), store)
            try:
                self.assertTrue(service.reserve_slot("owner"))
                permit = CommittedDispatchPermit("owner", AttemptBinding(
                    binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
                with patch.object(service, "_exchange") as retrieve:
                    service.enqueue(permit, binding, "بیشتر توضیح بده", "message")
                    retrieve.assert_not_called()
                service.generate.assert_not_called()
                result = user_live_result(service.read(binding, "message"))
                self.assertEqual(result["outcome"], "CLARIFICATION")
                self.assertIn("کدام موضوع", result["reply"])
                self.assertEqual(service.history("owner", "conversation", ["message"])["message"], result)
                store.save(binding, "legacy", {"state": "READY", "outcome": "NO_ANSWER", "claims": []},
                           {"cache_hit": False, "contextualized": False})
                self.assertEqual(service.read(binding, "legacy"), result)
            finally:
                service.close()

    def test_generation_outcomes_remain_distinct_in_poll_and_saved_projections(self):
        from src.phase3.rag_runtime.arvan_live_dispatch import public_terminal_result
        from src.phase3.rag_runtime.provider_generation import (
            decode_provider_completion, generate_with_bounded_retry,
        )

        binding = InvitedBinding("owner", "3" * 64, 0, 1, None, "conversation",
                                 "client", "key12345", "a" * 32, "b" * 32, "c" * 32)
        abstain = {"outcome": "NO_ANSWER", "issues": [], "claims": []}
        invalid = {"outcome": None, "issues": ["ANSWER_TEXT_MISSING"], "claims": []}
        no_response = {"state": "REVIEW_REQUIRED", "outcome": None, "claims": [],
                       "failure": "NO_USABLE_RESPONSE"}
        timeout = {"state": "UNKNOWN", "outcome": None, "claims": [], "failure": "TIMEOUT"}
        unavailable = {**timeout, "failure": "PROVIDER_UNAVAILABLE"}
        for value, attempts, terminal, expected in (
            (abstain, 1, None, {"state": "READY", "outcome": "NO_ANSWER", "claims": []}),
            (b"", 2, "LIVE_REVIEW_REQUIRED", no_response),
            (b'{"choices":[]}', 2, "LIVE_REVIEW_REQUIRED", no_response),
            (invalid, 2, None, {"state": "READY", "outcome": "NO_ANSWER", "claims": []}),
            (TimeoutError(), 1, "LIVE_TIMEOUT", timeout),
            (HTTPError("", 503, "", None, None), 2, "LIVE_PROVIDER_ERROR", unavailable),
        ):
            with self.subTest(value=value), TemporaryDirectory() as folder:
                calls = []

                def call(timeout, repair):
                    calls.append(repair)
                    if isinstance(value, bytes):
                        decode_provider_completion(value)
                    if isinstance(value, Exception):
                        raise value
                    return value

                def generate(*args):
                    return generate_with_bounded_retry(call, (), producer_issue_category,
                                                       pause=lambda _: None)

                store = LiveAnswerStore(Path(folder))
                service = ArvanLiveDispatch(Path("/unused"), generate, store)
                try:
                    with patch.object(service, "_exchange", side_effect=lambda req, _: {
                        "attempt_id": req["attempt_id"], "source": {"question": req["question"]},
                    }):
                        self.assertTrue(service.reserve_slot("owner"))
                        permit = CommittedDispatchPermit("owner", AttemptBinding(
                            binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id),
                            uuid4())
                        service.enqueue(permit, binding, "بودجه چیست؟", "message")
                        service.retrieval.shutdown()
                        service.generation.shutdown()
                    self.assertEqual(len(calls), attempts)
                    if terminal == "LIVE_REVIEW_REQUIRED":
                        self.assertEqual(calls, [False, True])
                    self.assertEqual(user_live_result(service.read(binding, "message")), expected)
                    if terminal:
                        later_session = replace(binding, session_generation=2)
                        self.assertEqual(user_live_result(service.read(
                            later_session, "missing", terminal_code=terminal)), expected)
                        self.assertEqual(public_terminal_result(terminal), expected)
                        store.save(binding, "message", expected, {"failure_code": terminal})
                    saved = service.history("owner", "conversation", ["message"])["message"]
                    self.assertEqual(user_live_result(saved), expected)
                finally:
                    service.close()

    def test_four_owners_receive_results_through_one_retrieval_worker(self):
        release = Event()
        reached = []
        service = ArvanLiveDispatch(Path("/unused"), lambda *_: {
            "outcome": "ANSWER", "issues": [], "claims": [
                {"text": "پاسخ", "citation": {"chunk_id": "c1", "quote": "شاهد"}}]})
        bindings = [
            InvitedBinding(f"owner-{i}", "3" * 64, 0, 1, None, "conversation",
                           f"client-{i}", "key12345", f"{i:032x}", "b" * 32, "c" * 32)
            for i in range(4)
        ]

        def retrieve(req, timeout):
            self.assertEqual(timeout, 55)
            self.assertTrue(release.wait(5))
            reached.append(req["attempt_id"])
            return {"attempt_id": req["attempt_id"], "source": {"question": req["question"]}}

        try:
            with patch.object(service, "_exchange", side_effect=retrieve):
                for binding in bindings:
                    owner = binding.owner_user_id
                    self.assertTrue(service.reserve_slot(owner))
                    self.assertFalse(service.reserve_slot(owner))
                    permit = CommittedDispatchPermit(owner, AttemptBinding(
                        binding.attempt_id, binding.attempt_request_id,
                        binding.attempt_trace_id), uuid4())
                    service.enqueue(permit, binding, "پرسش مالی")
                self.assertFalse(service.reserve_slot("fifth"))
                release.set()
                service.retrieval.shutdown(wait=True)
                service.generation.shutdown(wait=True)
            self.assertEqual(reached, [binding.attempt_id for binding in bindings])
            self.assertTrue(all(service.read(binding)["outcome"] == "ANSWER"
                                for binding in bindings))
        finally:
            release.set()
            service.close()

    def test_attempt_deadline_returns_once_and_discards_late_generated_answer(self):
        entered, release, completed = Event(), Event(), Event()
        completions = []
        binding = InvitedBinding("owner", "3" * 64, 0, 1, None, "conversation",
                                 "client", "key12345", "a" * 32, "b" * 32, "c" * 32)
        permit = CommittedDispatchPermit("owner", AttemptBinding(
            binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())

        def generate(*_):
            entered.set()
            release.wait(5)
            return {"outcome": "ANSWER", "issues": [], "claims": [
                {"text": "پاسخ دیرهنگام", "citation": {"chunk_id": "c1", "quote": "شاهد"}},
            ]}

        def complete(result, reason):
            completions.append((result, reason))
            completed.set()

        with TemporaryDirectory() as folder:
            store = LiveAnswerStore(Path(folder))
            service = ArvanLiveDispatch(Path("/unused"), generate, store)
            try:
                self.assertTrue(service.reserve_slot("owner"))
                with patch("src.phase3.rag_runtime.arvan_live_dispatch.LIVE_ATTEMPT_TIMEOUT_SECONDS", 0.3), \
                     patch.object(service, "_exchange", side_effect=lambda req, _: {
                         "attempt_id": req["attempt_id"], "source": {"question": req["question"]},
                     }):
                    service.enqueue(permit, binding, "پرسش مالی", "message", on_complete=complete)
                    self.assertTrue(entered.wait(2))
                    self.assertTrue(completed.wait(2))
                    release.set()
                    service.generation.shutdown()
                result = service.read(binding, "message")
                self.assertEqual(result["failure"], "TIMEOUT")
                self.assertEqual(completions, [(result, "LIVE_TIMEOUT")])
                self.assertEqual(store.read("owner", "conversation", ("message",)), {})
                self.assertTrue(service.reserve_slot("owner"))
                service.release_slot("owner")
            finally:
                release.set()
                service.close()

    def test_queue_and_ingress_allow_measured_four_user_wait(self):
        from src.phase3.rag_runtime.arvan_live_dispatch import QUEUE_WAIT_SECONDS
        self.assertGreaterEqual(QUEUE_WAIT_SECONDS, 3 * 32 + 32)
        self.assertLessEqual(QUEUE_WAIT_SECONDS, 180)
        ingress = (ROOT / "infra/arvan-staging/templates/ragfinance.ir.conf").read_text()
        self.assertIn("proxy_read_timeout 240s;", ingress)
        self.assertIn("proxy_send_timeout 240s;", ingress)


    def test_generation_does_not_block_retrieval_and_results_are_session_bound(self):
        generation_entered = Event()
        release_generation = Event()
        second_retrieved = Event()
        first = InvitedBinding("owner", "3" * 64, 0, 1, None, "conversation",
                               "client", "key12345", "a" * 32, "b" * 32, "c" * 32)
        second = replace(first, attempt_id="d" * 32, client_message_id="another",
                         resolved_conversation_id="other-chat")

        def retrieve(req, timeout):
            if req["attempt_id"] == second.attempt_id:
                second_retrieved.set()
            return {"attempt_id": req["attempt_id"], "source": {"question": req["question"]}}

        def generate(source, attempt):
            if attempt == first.attempt_id:
                generation_entered.set()
                self.assertTrue(release_generation.wait(5))
                return {"outcome": "ANSWER", "issues": [], "claims": [
                    {"text": "پاسخ", "citation": {"chunk_id": "c1", "quote": "نقل‌قول"}}]}
            return {"outcome": "NO_ANSWER", "issues": [], "claims": []}

        service = ArvanLiveDispatch(Path("/unused"), generate)
        with patch.object(service, "_exchange", side_effect=retrieve):
            try:
                for binding in (first, second):
                    slot = (binding.owner_user_id, binding.resolved_conversation_id)
                    self.assertTrue(service.reserve_slot(slot))
                    permit = CommittedDispatchPermit("owner", AttemptBinding(
                        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id,
                    ), uuid4())
                    service.enqueue(permit, binding, "نحوه محاسبه سود مرکب چیست؟", slot=slot)
                    if binding == first:
                        self.assertTrue(generation_entered.wait(5))
                self.assertTrue(second_retrieved.wait(5))
                self.assertEqual(service.read(first)["state"], "PENDING")
                self.assertEqual(service.read(replace(first, session_generation=2))["state"], "UNKNOWN")
                self.assertEqual(service.read(replace(first, owner_user_id="other"))["state"], "UNKNOWN")
            finally:
                release_generation.set()
                service.retrieval.shutdown()
                service.generation.shutdown()
        self.assertEqual(service.read(first), {"state": "READY", "outcome": "ANSWER",
            "claims": [{"text": "پاسخ", "quote": "نقل‌قول", "chunk_id": "c1"}]})
        self.assertEqual(service.read(second)["outcome"], "NO_ANSWER")
        service.close()

    def test_completed_answer_reopens_by_owner_and_original_message(self):
        binding = InvitedBinding("owner", "3" * 64, 0, 1, None, "conversation",
                                 "client", "key12345", "a" * 32, "b" * 32, "c" * 32)
        result = {"state": "READY", "outcome": "ANSWER", "claims": [
            {"text": "پاسخ", "quote": "نقل‌قول", "chunk_id": "internal"}]}
        with TemporaryDirectory() as folder:
            store = LiveAnswerStore(Path(folder))
            store.save(binding, "message", result, {"model": "pinned"})
            self.assertEqual(store.path.stat().st_mode & 0o777, 0o600)
            service = ArvanLiveDispatch(Path("/unused"), None, LiveAnswerStore(Path(folder)))
            try:
                later = replace(binding, session_ref_sha256="f" * 64, session_generation=2)
                self.assertEqual(service.read(later, "message"), result)
                self.assertEqual(service.history("owner", "conversation", ["message"]),
                                 {"message": result})
                self.assertEqual(service.history("other", "conversation", ["message"]), {})
                self.assertEqual(service.history("owner", "another", ["message"]), {})
                self.assertEqual(service.history("owner", "conversation", ["unknown"]), {})
                self.assertEqual(service.read(replace(later, attempt_id="e" * 32),
                                              "message")["state"], "UNKNOWN")
            finally:
                service.close()

    def test_review_output_exposes_no_raw_provider_data(self):
        self.assertEqual(public_result({
            "issues": ["untrusted"], "claims": [{"raw": "private"}], "outcome": "ANSWER",
        }), {"state": "REVIEW_REQUIRED", "claims": [], "outcome": None})
