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
