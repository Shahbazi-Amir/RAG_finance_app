"""Private, explicitly provisioned service-account client for single-session deletion."""
from pathlib import Path
import json
import os
from uuid import UUID

import httpx

_KEYCLOAK = "http://127.0.0.1:18081"
_REALM = "finance-staging"
_CREDENTIAL = "rag-keycloak-device-revoker"


def device_revocation_credential():
    root = os.environ.get("CREDENTIALS_DIRECTORY")
    if not root:
        return None
    path = Path(root) / _CREDENTIAL
    try:
        if path.stat().st_size > 4096:
            return None
        doc = json.loads(path.read_bytes())
        identity = doc["client_id"]
        secret = doc["client_secret"]
        if (identity != "rag-finance-device-revoker" or not isinstance(secret, str)
                or not 16 <= len(secret) <= 1024 or any(c.isspace() for c in secret)):
            return None
        return identity, secret
    except (OSError, ValueError, TypeError, KeyError):
        return None


def revoke_keycloak_sessions(credential, session_ids):
    if not session_ids:
        return True
    if credential is None:
        return False
    identity, secret = credential
    try:
        normalized = [str(UUID(sid)) for sid in session_ids]
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
            response = client.post(f"{_KEYCLOAK}/realms/{_REALM}/protocol/openid-connect/token",
                                   data={"grant_type": "client_credentials",
                                         "client_id": identity, "client_secret": secret})
            if response.status_code != 200:
                return False
            token = response.json().get("access_token")
            if not isinstance(token, str) or not 16 <= len(token) <= 16000:
                return False
            results = [client.delete(f"{_KEYCLOAK}/admin/realms/{_REALM}/sessions/{sid}",
                                     headers={"Authorization": f"Bearer {token}"}).status_code in (204, 404)
                       for sid in normalized]
            return all(results)
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        return False
