import json
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from apps.api import product_session_api as api


class LiveCancelTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)
        self.query = ("?requested_conversation_id=thread&client_message_id=message"
                      "&idempotency_key=request_key")

    def test_cancel_requires_signed_session(self):
        self.assertEqual(self.client.post("/v1/message-requests/cancel" + self.query).status_code, 401)

    def test_list_503_logs_only_allowlisted_failure_phase_and_kind(self):
        def signed(request, raw_body, path, action, **kwargs):
            try:
                action({"request_id": "a" * 32, "trace_id": "b" * 32})
            except api.psycopg.errors.SerializationFailure:
                raise api.AdmissionSerializationUnavailable() from None

        with (patch.object(api, "_signed_history", side_effect=signed) as run,
              patch.object(api.history, "conversations", side_effect=api.psycopg.errors.SerializationFailure(
                  "private database diagnostic")),
              patch("builtins.print") as log):
            response = self.client.get("/v1/conversations")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(response.json()["error"]["code"], "TEMPORARILY_UNAVAILABLE")
        line = log.call_args.args[0]
        self.assertNotIn("private database diagnostic", line)
        event = json.loads(line.removeprefix("F3_HISTORY_EVENT "))
        self.assertEqual((event["route"], event["failure_phase"], event["failure_kind"]),
                         ("list", "action", "transaction_conflict"))

    def test_list_retries_one_rolled_back_admission_conflict(self):
        response = api.JSONResponse({"items": []})
        calls = []

        def signed(request, raw_body, path, action, **kwargs):
            calls.append((request, raw_body, path, kwargs))
            if len(calls) == 1:
                raise api.AdmissionSerializationUnavailable()
            return None, action({"request_id": "a" * 32, "trace_id": "b" * 32})

        with (patch.object(api, "_signed_history", side_effect=signed),
              patch.object(api.history, "conversations", return_value=response)):
            result = self.client.get("/v1/conversations")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])

    def test_cancel_marks_verified_owner_attempt_before_signalling(self):
        service = Mock()
        conn = Mock()
        doc = {"attempt_id": "attempt", "status": "attempt_pending", "message_id": "message"}
        binding = object()

        def run_signed(request, body, raw_path, action):
            self.assertEqual((body, raw_path), (b"", b"/v1/message-requests/cancel"))
            result = action({"conn": conn, "owner": "verified-owner", "request_id": "r", "trace_id": "t"})
            service.cancel.assert_not_called()
            return None, result

        with (patch.object(api, "_signed_history", side_effect=run_signed),
              patch.object(api, "_arvan_service", return_value=service),
              patch.object(api.history, "read_status", return_value=doc),
              patch.object(api, "_invited_binding_from_status", return_value=binding),
              patch.object(api, "mark_attempt") as mark):
            response = self.client.post("/v1/message-requests/cancel" + self.query)
        self.assertEqual(response.status_code, 200)
        mark.assert_called_once_with(conn, "verified-owner", "attempt", "cancelled")
        service.cancel.assert_called_once_with(binding)

    def test_cold_pending_lookup_miss_does_not_surface_technical_error(self):
        service = Mock()
        service.read.return_value = {"state": "UNKNOWN", "outcome": None, "claims": [],
                                     "failure": "TECHNICAL_ERROR"}
        doc = {"owner_user_id": "owner", "attempt_id": "attempt", "attempt_trace_id": "trace",
               "message_id": "message", "terminal_code": None, "status": "attempt_pending"}
        ctx = {"conn": Mock(), "owner": "owner", "request_id": "r", "trace_id": "t"}

        def run_read(request, path, action, **kwargs):
            return action(ctx)

        with (patch.object(api, "_signed_read", side_effect=run_read),
              patch.object(api, "_arvan_service", return_value=service),
              patch.object(api, "_invited_binding_from_status", return_value=object()),
              patch.object(api.history, "read_status", return_value=doc)):
            result = self.client.get("/v1/message-requests/live-result" + self.query).json()
            self.assertEqual(result["state"], "PENDING")
            self.assertNotIn("failure", result)
            doc.update(status="failed", terminal_code="LIVE_EXECUTION_ERROR")
            result = self.client.get("/v1/message-requests/live-result" + self.query).json()
            self.assertEqual((result["state"], result["failure"]), ("UNKNOWN", "TECHNICAL_ERROR"))
