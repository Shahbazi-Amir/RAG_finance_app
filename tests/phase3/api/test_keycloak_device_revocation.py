import unittest
from unittest.mock import Mock, patch

import httpx
from src.phase3.auth.keycloak_device_revocation import revoke_keycloak_sessions


class DeviceRevocationTests(unittest.TestCase):
    def test_only_exact_session_paths_are_called_and_absence_is_idempotent(self):
        session = "00000000-0000-4000-8000-000000000001"
        with patch("src.phase3.auth.keycloak_device_revocation.httpx.Client") as factory:
            client = factory.return_value.__enter__.return_value
            client.post.return_value = httpx.Response(200, json={"access_token": "a" * 24})
            client.delete.return_value = httpx.Response(404)
            self.assertTrue(revoke_keycloak_sessions(("fixture", "b" * 24), [session]))
            factory.assert_called_once_with(timeout=5, trust_env=False, follow_redirects=False)
            self.assertTrue(client.delete.call_args.args[0].endswith("/sessions/" + session))
            self.assertEqual(client.delete.call_count, 1)

    def test_missing_credential_and_denied_idp_never_claim_success(self):
        self.assertFalse(revoke_keycloak_sessions(None, ["sid"]))
        self.assertTrue(revoke_keycloak_sessions(None, []))
        with patch("src.phase3.auth.keycloak_device_revocation.httpx.Client") as factory:
            client = factory.return_value.__enter__.return_value
            client.post.return_value = Mock(status_code=401)
            self.assertFalse(revoke_keycloak_sessions(("fixture", "b" * 24),
                                                      ["00000000-0000-4000-8000-000000000001"]))
            client.delete.assert_not_called()

    def test_opaque_ids_remain_case_sensitive_and_path_safe(self):
        session = "Keycloak_26-opaque-ID_01"
        with patch("src.phase3.auth.keycloak_device_revocation.httpx.Client") as factory:
            client = factory.return_value.__enter__.return_value
            client.post.return_value = httpx.Response(200, json={"access_token": "a" * 24})
            client.delete.return_value = httpx.Response(204)
            self.assertTrue(revoke_keycloak_sessions(("fixture", "b" * 24), [session]))
            self.assertTrue(client.delete.call_args.args[0].endswith("/sessions/" + session))
            for invalid in ("", "abcdefgh/ijk", "abcdefgh..ij", "abcdefgh?ij",
                            "abcdefgh#ij", "abcdefgh ij", "abcdefgh\n", None):
                self.assertFalse(revoke_keycloak_sessions(("fixture", "b" * 24), [invalid]))
            self.assertEqual(client.delete.call_count, 1)
