"""Keycloak session identifiers are opaque, case-sensitive URL path segments."""
import re

_IDP_SESSION_ID = re.compile(r"[A-Za-z0-9_~-]{8,128}")


def valid_idp_session_id(value: object) -> bool:
    return isinstance(value, str) and _IDP_SESSION_ID.fullmatch(value) is not None
