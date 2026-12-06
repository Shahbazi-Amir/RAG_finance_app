"""Offline coverage of the Arvan overlay, queue and release-candidate boundary."""
from dataclasses import replace
import hashlib
import inspect
import json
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
    ArvanLiveDispatch, CITATION_REPAIR_GUIDANCE, LiveAnswerStore, OUT_OF_SCOPE_REPLY,
    PROVIDER_RESPONSE_ISSUES, _parse_scope_route,
    is_follow_up, public_result, user_live_result,
)
from src.phase3.rag_runtime.answer_presentation import (
    ANSWER_SYSTEM_PROMPT, MAX_ANSWER_CLAIMS, answer_markdown, presentation_fields,
)
from src.phase3.rag_runtime.arvan_turn_policy import ResponseCache
from src.phase3.rag_runtime.result_contract_gate import exact_citation_span, overlay_citation_match
from src.phase3.rag_runtime.dispatch_claim_bridge import CommittedDispatchPermit, DispatchClaimDenied
from src.phase3.rag_runtime.staging_invited_result_fixture import InvitedBinding
from src.phase3.rag_runtime.staging_preflight import AttemptBinding

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "infra/nb23-v4"))
try:
    from arvan_gateway import (advisory_style, answer_message, finalize_generation,
                               generate_with_reasoning_retry, isolate_reasoning_content, metadata_issues, producer_issue_category,
                               multipart_rewrite_guidance, overlay_generation, retain_verified_claims)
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
        self.assertEqual(call.call_args_list, [call_args(65, False), call_args(30, False)])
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
                                            clock=Mock(side_effect=[0, 0, 90]), pause=pause)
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
        self.assertEqual(call.call_args_list, [call_args(65, False), call_args(30, True)])


class PersianQuoteTests(unittest.TestCase):
    def test_contextual_example_repair_must_quote_the_selected_chunk(self):
        from src.phase3.rag_runtime.provider_generation import generate_with_bounded_retry

        self.assertTrue(is_follow_up("برای این مورد یک مثال بزن"))
        self.assertIn("در درخواست مثال، از نمونهٔ موجود در قطعه استفاده کن",
                      CITATION_REPAIR_GUIDANCE)
        self.assertIn("نقل‌قول از تاریخچه نساز", CITATION_REPAIR_GUIDANCE)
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
    def test_complete_json_fence_keeps_answer_and_discards_separate_reasoning(self):
        from src.phase3.rag_runtime.provider_generation import InvalidProviderResponse, decode_provider_completion
        payload = '{"outcome":"NO_ANSWER","claims":[]}'
        msg = answer_message({"content": "```json\n" + payload + "\n```", "reasoning": "private"})
        self.assertEqual(msg, {"content": payload})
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
        ns = {"__name__": "arvan_engine_test", "metadata_issues": metadata_issues}
        exec(compile(overlay_generation(source.decode()), str(file), "exec"), ns)
        self.assertIn("diagnostic_root", inspect.signature(ns["generate"]).parameters)
        with self.assertRaisesRegex(ValueError, "ANCHOR_MISMATCH"):
            overlay_generation(source.decode().replace("RETURNED_MODEL_REVIEW", "CHANGED"))


    def test_pinned_quote_gate_preserves_structured_answer_and_cache(self):
        file = ROOT / "artifacts/nb23-v4-bundle/engine.py"
        if not file.is_file():
            self.skipTest("local pinned upstream artifact absent")
        source = file.read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), ENGINE_SHA)
        code = overlay_citation_match(overlay_generation(source.decode()))
        self.assertIn('"content": answer_system_prompt(reasoning_retry=reasoning_retry)', code)
        self.assertNotIn('"content": system["content"]', code)
        self.assertIn("همهٔ قطعه‌های بازیابی‌شده", ANSWER_SYSTEM_PROMPT)
        validation = dedent(code[code.index("    resolved = []"):code.index("    status = (")])
        evidence = {i: ({"chunk_id": f"c{i}"}, f"متن شاهد شمارهٔ {i}.") for i in range(1, 11)}
        claims = [
            {"text": f"توضیح **مستند** {i}.", "source": i, "quote": text,
             "heading": f"عنوان {(i - 1) // 2 + 1}"}
            for i, (_, text) in evidence.items()
        ]
        claims[0].update(intro="تعریف کوتاه.", layout="concept", missing_topic="موضوع دوم")
        claims[-1]["closing"] = "جمع‌بندی و سه عدد مرتبط را بفرست."
        namespace = {"parsed": {"outcome": "ANSWER", "claims": claims}, "issues": [],
                     "evidence": evidence, "exact_citation_span": exact_citation_span,
                     "MAX_ANSWER_CLAIMS": MAX_ANSWER_CLAIMS, "presentation_fields": presentation_fields}
        exec(validation, namespace)
        producer = {**{k: namespace[k] for k in ("outcome", "issues")},
                    "claims": namespace["resolved"]}
        projected = public_result(producer)
        self.assertEqual(len(projected["claims"]), 10)
        self.assertEqual(projected["claims"][-1]["quote"], evidence[10][1])
        markdown = projected["answer_markdown"]
        self.assertEqual(markdown.count("\n- "), 5)
        self.assertTrue(markdown.startswith(
            "تعریف کوتاه.\n\nدر منابع فعلی توضیح مستقیمی دربارهٔ «موضوع دوم» نیامده است.\n\n- **عنوان 1**"))
        self.assertIn("**مستند** 2.", markdown)
        self.assertTrue(markdown.endswith("\n\nجمع‌بندی و سه عدد مرتبط را بفرست."))
        with TemporaryDirectory() as folder:
            previous = ResponseCache(Path(folder), 60, "previous")
            self.assertTrue(previous.save("سواد مالی چیه؟", producer, contextual=False))
            cache = ResponseCache(Path(folder), 60, "current")
            self.assertIsNone(cache.read("سواد مالی چیه؟", contextual=False))
            self.assertTrue(cache.save("سواد مالی چیه؟", producer, contextual=False))
            self.assertEqual(public_result(cache.read("سواد مالی چیه", contextual=False)), projected)

        claims[0]["quote"] = evidence[2][1]
        exec(validation, namespace)
        self.assertIn("CLAIM_1:QUOTE_NOT_IN_REFERENCED_CHUNK", namespace["issues"])
        self.assertEqual(public_result({"issues": namespace["issues"]})["state"], "REVIEW_REQUIRED")


    def test_layouts_preserve_grounded_sections_and_report_missing_coverage(self):
        claims = [
            {"text": "هزینهٔ آغاز | از منبع اول", "heading": "هزینهٔ آغاز",
             "intro": "انتخاب به شرایط بستگی دارد.", "missing_topic": "مالیات",
             "option": "خرید"},
            {"text": "هزینهٔ ماهانه از منبع دوم", "heading": "هزینهٔ ماهانه",
             "option": "اجاره", "closing": "مبلغ پس‌انداز و اجاره را بفرستید."},
        ]
        for layout, body in (
            ("concept", "- **هزینهٔ آغاز** —"),
            ("steps", "1. **هزینهٔ آغاز** —"),
            ("comparison", "### مقایسه\n\n| معیار | خرید | اجاره |"),
        ):
            with self.subTest(layout=layout):
                claims[0]["layout"] = layout
                markdown = answer_markdown(claims)
                self.assertTrue(markdown.startswith(
                    "انتخاب به شرایط بستگی دارد.\n\nدر منابع فعلی توضیح مستقیمی دربارهٔ «مالیات» نیامده است.\n\n"
                    + body))
                self.assertTrue(markdown.endswith("\n\nمبلغ پس‌انداز و اجاره را بفرستید."))
                if layout == "steps":
                    self.assertIn("\n2. **هزینهٔ ماهانه**", markdown)
                if layout == "comparison":
                    self.assertIn("| هزینهٔ آغاز | هزینهٔ آغاز \\| از منبع اول | — |", markdown)
                    self.assertIn("| هزینهٔ ماهانه | — | هزینهٔ ماهانه از منبع دوم |", markdown)
        fallback = answer_markdown([{"text": "یک نکتهٔ مستند", "layout": []}])
        self.assertEqual(fallback, "- **نکتهٔ 1** — یک نکتهٔ مستند")
        self.assertEqual(answer_markdown([claims[0], claims[0], claims[1]]).count("از منبع اول"), 1)


    def test_net_worth_keeps_formula_with_a_checked_quote_after_repair(self):
        from src.phase3.rag_runtime.provider_generation import generate_with_bounded_retry

        file = ROOT / "artifacts/nb23-v4-bundle/engine.py"
        if not file.is_file():
            self.skipTest("local pinned upstream artifact absent")
        source = file.read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), ENGINE_SHA)
        code = overlay_citation_match(overlay_generation(source.decode()))
        validation = dedent(code[code.index("    resolved = []"):code.index("    status = (")])
        question = "چطور می‌تونم ارزش خالص دارایی‌هام رو حساب کنم تا بدونم واقعاً چقدر ثروت دارم؟"
        self.assertFalse(is_follow_up(question))
        quote = "ثروت خالص برابر است با دارایی منهای بدهی."
        raw = {"outcome": "ANSWER", "claims": [
            {"text": "جمع بدهی‌ها را از جمع دارایی‌ها کم کنید.", "source": 1, "quote": quote,
             "heading": "محاسبه", "layout": "steps", "intro": quote,
             "closing": "مجموع دارایی و مجموع بدهی‌تان را می‌گویید؟"},
            {"text": "این متن شاهد معتبر ندارد.", "source": 1, "quote": "شاهد ناموجود"},
        ]}
        calls = []

        def call(_, repair):
            calls.append(repair)
            content = raw if repair else "\ufeff```json " + json.dumps(raw, ensure_ascii=False) + "```"
            decoded = answer_message({"content": content})
            namespace = {
                "parsed": json.loads(decoded["content"]), "issues": [],
                "evidence": {1: ({"chunk_id": "net-worth-fixture"}, quote)},
                "exact_citation_span": exact_citation_span,
                "MAX_ANSWER_CLAIMS": MAX_ANSWER_CLAIMS, "presentation_fields": presentation_fields,
            }
            exec(validation, namespace)
            return {"outcome": namespace["outcome"], "issues": namespace["issues"],
                    "claims": namespace["resolved"], "usage": {}}

        producer = generate_with_bounded_retry(call, (), producer_issue_category)
        self.assertEqual(calls, [False, True])
        self.assertEqual(public_result(producer)["state"], "REVIEW_REQUIRED")
        projected = public_result(retain_verified_claims(producer))
        self.assertEqual(projected["state"], "READY")
        self.assertEqual([claim["quote"] for claim in projected["claims"]], [quote])
        self.assertEqual(projected["answer_markdown"],
                         quote + "\n\n1. **محاسبه** — جمع بدهی‌ها را از جمع دارایی‌ها کم کنید."
                         + "\n\nمجموع دارایی و مجموع بدهی‌تان را می‌گویید؟")
        empty = {**producer, "claims": []}
        self.assertIs(retain_verified_claims(empty), empty)
        blocked = {**producer, "issues": [*producer["issues"], "RETURNED_MODEL_REVIEW"]}
        self.assertIs(retain_verified_claims(blocked), blocked)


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
        self.assert_dispatch_route("پایتخت ژاپن کجاست؟", Mock(return_value="OUT_OF_SCOPE"),
                                   expected=OUT_OF_SCOPE_REPLY, uses_router=True)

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
        invalid = {"outcome": None, "issues": ["OUTPUT_NOT_VALID_JSON"], "claims": []}
        no_response = {"state": "REVIEW_REQUIRED", "outcome": None, "claims": [],
                       "failure": "NO_USABLE_RESPONSE"}
        timeout = {"state": "UNKNOWN", "outcome": None, "claims": [], "failure": "TIMEOUT"}
        unavailable = {**timeout, "failure": "PROVIDER_UNAVAILABLE"}
        for value, attempts, terminal, expected in (
            (abstain, 1, None, {"state": "READY", "outcome": "NO_ANSWER", "claims": []}),
            (b"", 2, "LIVE_REVIEW_REQUIRED", no_response),
            (b'{"choices":[]}', 2, "LIVE_REVIEW_REQUIRED", no_response),
            (invalid, 2, "LIVE_REVIEW_REQUIRED", no_response),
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
        second = replace(first, attempt_id="d" * 32, client_message_id="another")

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
                    self.assertTrue(service.slots.acquire(blocking=False))
                    permit = CommittedDispatchPermit("owner", AttemptBinding(
                        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id,
                    ), uuid4())
                    service.enqueue(permit, binding, "سؤال")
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
