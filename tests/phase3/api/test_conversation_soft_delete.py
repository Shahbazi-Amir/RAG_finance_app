import unittest
from unittest.mock import MagicMock, Mock, patch

from fastapi.testclient import TestClient

from apps.api import product_session_api as api


class SoftDeleteRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)
        self.path = "/v1/conversations/thread-1/soft-delete"

    def test_requires_signed_session(self):
        self.assertEqual(self.client.post(self.path).status_code, 401)

    def test_rejects_browser_selected_owner_in_query_or_body(self):
        with patch.object(api, "_signed_history") as signed:
            self.assertEqual(self.client.post(self.path + "?owner=foreign").status_code, 422)
            self.assertEqual(self.client.post(self.path, json={"owner": "foreign"}).status_code, 422)
            signed.assert_not_called()

    def test_signed_owner_is_the_only_owner_passed_to_repository(self):
        conn = Mock()

        def run_signed(request, body, path, action):
            self.assertEqual((body, path), (b"", self.path.encode()))
            return None, action({"owner": "verified-owner", "conn": conn})

        with patch.object(api, "_signed_history", side_effect=run_signed):
            for result, status in [("2026-12-02T00:00:00+00:00", 200), (None, 404)]:
                conn.execute.return_value.fetchone.return_value = (
                    {"deleted_at": Mock(isoformat=Mock(return_value=result))} if result else None
                )
                response = self.client.post(self.path)
                self.assertEqual(response.status_code, status)
                scope_call, update_call = conn.execute.call_args_list[-2:]
                self.assertEqual(scope_call.args, (
                    "SELECT set_config('app.owner_id', %s, true)", ("verified-owner",)))
                statement, params = update_call.args
                self.assertIn("state='active'", statement)
                self.assertEqual(params, ("verified-owner", "thread-1"))
                self.assertEqual(response.headers["cache-control"], "no-store")

    def test_existing_read_and_send_fences_reject_tombstoned_thread(self):
        from repository import list_messages, send_t1

        conn = Mock()
        conn.transaction.return_value = MagicMock()
        tombstone = {"state": "deletion_requested"}
        with patch("repository.scoped"), patch("repository.lock_scope"):
            conn.execute.return_value.fetchone.return_value = tombstone
            with self.assertRaises(api.history.NotFound):
                list_messages(conn, "verified-owner", "thread-1")

            payload = {
                "requested_conversation_id": "thread-1",
                "client_message_id": "client-1",
                "idempotency_key": "idempotency-1",
                "question": "Synthetic question",
            }
            with patch("repository.check_wire"):
                for receipt in (None, {"resolved_conversation_id": "thread-1",
                                       "payload_sha256": "different-payload"}):
                    conn.execute.reset_mock()
                    conn.execute.return_value.fetchone.side_effect = [receipt, tombstone]
                    with self.assertRaises(api.history.NotFound):
                        send_t1(conn, "verified-owner", payload, "request", "trace")
                    self.assertFalse(any("INSERT" in call.args[0]
                                         for call in conn.execute.call_args_list))


class FolderCreateRouteTests(unittest.TestCase):
    def test_signed_create_binds_folder_and_rejects_an_unsigned_owner(self):
        client = TestClient(api.app)
        folder = "a" * 32
        path = "/v1/conversations?folder=" + folder
        payload = {"kind": "create_conversation_request", "contract_version": "product.v1",
                   "client_conversation_id": "client", "idempotency_key": "idempotency",
                   "title": None}
        self.assertEqual(client.post(path, json=payload).status_code, 401)
        self.assertEqual(client.post(path + "&owner=foreign", json=payload).status_code, 422)
        conn = Mock()
        receipt = {"disposition": "created"}

        def run_signed(request, body, raw_path, action):
            self.assertEqual(raw_path, b"/v1/conversations")
            self.assertEqual(request.scope["query_string"], ("folder=" + folder).encode())
            self.assertEqual(api.json.loads(body), payload)
            return None, action(dict(conn=conn, owner="verified-owner",
                                     request_id="request", trace_id="trace"))

        with (patch.object(api, "_signed_history", side_effect=run_signed),
              patch.object(api.history, "create_conversation", return_value=receipt) as create,
              patch.object(api.history, "_send_success", return_value=api.JSONResponse(receipt, 201))):
            self.assertEqual(client.post(path, json=payload).status_code, 201)
            create.assert_called_once_with(conn, "verified-owner", payload, "request", "trace", folder=folder)
