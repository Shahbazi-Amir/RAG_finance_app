"""Render Keycloak 26.8 SMTP settings without connecting to an identity provider."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import stat


class SettingsError(ValueError):
    """Invalid configuration. Messages may name keys, never their values."""


_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                   r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*")
_LOCAL = re.compile(r"[A-Za-z0-9_+%-]+(?:\.[A-Za-z0-9_+%-]+)*")
_REPO = Path(__file__).resolve().parents[2]


def _integer(raw, lower, upper, key):
    if not re.fullmatch(r"[0-9]{1,5}", raw) or not lower <= int(raw) <= upper:
        raise SettingsError(f"Invalid {key}")
    return int(raw)


def _mailbox(value):
    local, separator, domain = value.partition("@")
    if (not separator or len(value) > 254 or len(local) > 64
            or not _LOCAL.fullmatch(local) or "." not in domain or not _HOST.fullmatch(domain)):
        raise SettingsError("Invalid PHASE4_SMTP_FROM")
    return value


# This plan preserves the native token and password authenticators. The only
# additional execution is the verified-email eligibility check.
def recovery_policy(*, enable_reset=False):
    return {
        "flow": {"alias": "finance-verified-email-reset-v1", "description": "Verified email native reset",
                 "providerId": "basic-flow", "topLevel": True, "builtIn": False},
        "executions": ["reset-credentials-choose-user", "finance-verified-reset-email",
                       "reset-credential-email", "reset-password"],
        "email_config": {"alias": "finance-reset-force-login", "config": {"force-login": "true"}},
        # Do not reset an enrolled OTP factor through a password recovery email.
        "realm_patch": {"resetCredentialsFlow": "finance-verified-email-reset-v1",
                        "verifyEmail": True, "resetPasswordAllowed": enable_reset,
                        "emailTheme": "moshaver-mali", "actionTokenGeneratedByUserLifespan": 180},
    }


def smtp_public_matches(expected, actual):
    """Only compare the transport contract; Keycloak can omit or mask other keys."""
    fields = ("host", "port", "from", "starttls", "ssl", "auth")
    if not isinstance(actual, dict):
        return False
    for key in fields:
        if key not in expected or key not in actual:
            return False
        left, right = str(expected[key]), str(actual[key])
        if key in {"starttls", "ssl", "auth"}:
            left, right = left.lower(), right.lower()
        if left != right:
            return False
    return True


def configure_recovery(admin, policy):
    """Install an isolated, explicit reset flow before enabling password reset."""
    from urllib.parse import quote

    alias = policy["flow"]["alias"]
    admin.call("POST", "/authentication/flows", json=policy["flow"], expected=201)
    path = "/authentication/flows/" + quote(alias, safe="") + "/executions"
    for index, provider in enumerate(policy["executions"], start=1):
        admin.call("POST", path + "/execution", json={"provider": provider, "priority": index * 10}, expected=201)
        executions = admin.call("GET", path).json()
        matches = [item for item in executions if item.get("providerId") == provider]
        assert len(matches) == 1, "RECOVERY_EXECUTION_MISSING"
        execution = matches[0]
        admin.call("PUT", path, json={**execution, "requirement": "REQUIRED"}, expected=204)
        if provider == "reset-credential-email":
            admin.call("POST", "/authentication/executions/" + execution["id"] + "/config",
                       json=policy["email_config"], expected=201)
    actual = admin.call("GET", path).json()
    assert [item.get("providerId") for item in actual] == policy["executions"], "RECOVERY_FLOW_ORDER_MISMATCH"
    assert all(item.get("requirement") == "REQUIRED" for item in actual), "RECOVERY_FLOW_REQUIREMENT_MISMATCH"
    email = next(item for item in actual if item["providerId"] == "reset-credential-email")
    assert email.get("authenticationConfig"), "RECOVERY_FORCE_LOGIN_CONFIG_MISSING"
    config = admin.call("GET", "/authentication/config/" + email["authenticationConfig"]).json()
    assert config["config"].get("force-login") == "true", "RECOVERY_FORCE_LOGIN_MISMATCH"
    admin.call("PUT", "", json=policy["realm_patch"], expected=204)
    state = admin.call("GET", "").json()
    assert all(state.get(key) == value for key, value in policy["realm_patch"].items()), "RECOVERY_REALM_POLICY_MISMATCH"


def credential_settings(path):
    """Read the parked branch's private JSON format without following links."""
    try:
        if not path.is_absolute() or path.parent.resolve(strict=True).is_relative_to(_REPO):
            raise ValueError()
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.geteuid())
                    or stat.S_IMODE(info.st_mode) != 0o600):
                raise ValueError()
            raw = stream.read(16385)
        if len(raw) > 16384:
            raise ValueError()
        doc = json.loads(raw)
        if not isinstance(doc, dict) or set(doc) != {"host", "port", "mode", "sender", "username", "password"}:
            raise ValueError()
        if type(doc["port"]) is not int or any(not isinstance(doc[key], str) for key in doc if key != "port"):
            raise ValueError()
        return {
            "PHASE4_SMTP_HOST": doc["host"], "PHASE4_SMTP_PORT": str(doc["port"]),
            "PHASE4_SMTP_SECURITY": "implicit_tls" if doc["mode"] == "ssl" else doc["mode"],
            "PHASE4_SMTP_FROM": doc["sender"], "PHASE4_SMTP_USERNAME": doc["username"],
            "PHASE4_SMTP_PASSWORD": doc["password"],
        }
    except (OSError, ValueError, TypeError):
        raise SettingsError("Invalid private SMTP credential file") from None


def realm_settings(env, *, isolated_mailpit=False):
    """Only the disposable Mailpit profile may emit an enabled reset flag."""
    timeout = {"connectionTimeout": "5000", "timeout": "5000", "writeTimeout": "5000", "debug": "false"}
    if isolated_mailpit:
        # Keep this route on the existing CI-only network with a synthetic sender.
        smtp = {"host": "mailpit", "port": "1025", "from": "idp-only@example.test",
                "ssl": "false", "starttls": "false", "auth": "false", **timeout}
        return {"smtpServer": smtp, "resetPasswordAllowed": True,
                "actionTokenGeneratedByUserLifespan": 180, "recoveryPolicy": recovery_policy(enable_reset=True)}

    mode = env.get("PHASE4_SMTP_SECURITY", "starttls")
    if mode not in {"starttls", "implicit_tls"}:
        raise SettingsError("Invalid PHASE4_SMTP_SECURITY")
    host = env.get("PHASE4_SMTP_HOST", "")
    if len(host) > 253 or not _HOST.fullmatch(host):
        raise SettingsError("Invalid PHASE4_SMTP_HOST")
    port = _integer(env.get("PHASE4_SMTP_PORT", "587" if mode == "starttls" else "465"),
                    1, 65535, "PHASE4_SMTP_PORT")
    username = env.get("PHASE4_SMTP_USERNAME", "")
    password = env.get("PHASE4_SMTP_PASSWORD", "")
    if bool(username) != bool(password) or any(
        len(value) > 4096 or any(ord(char) < 32 or ord(char) == 127 for char in value)
        for value in (username, password)
    ):
        raise SettingsError("Invalid SMTP username/password pair")

    smtp = {"host": host, "port": str(port), "from": _mailbox(env.get("PHASE4_SMTP_FROM", "")),
            "ssl": str(mode == "implicit_tls").lower(), "starttls": str(mode == "starttls").lower(),
            "auth": str(bool(username)).lower(), **timeout}
    if username:
        smtp.update({"authType": "basic", "user": username, "password": password})
    # Applying transport settings cannot enable recovery on an existing realm.
    return {"smtpServer": smtp}


def write_settings(destination, document):
    if not destination.is_absolute():
        raise SettingsError("Output must be an absolute path")
    directory = destination.parent.resolve(strict=True)
    if directory.is_relative_to(_REPO):
        raise SettingsError("Output must be outside the repository")
    path = directory / destination.name
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(document, file, ensure_ascii=False)
            file.write("\n")
    except BaseException:
        path.unlink()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new private JSON file outside the repository")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--isolated-mailpit", action="store_true", help="synthetic authidpci fixture only")
    mode.add_argument("--credential-file", type=Path, help="private 0600 SMTP JSON outside repository")
    mode.add_argument("--recovery-policy", action="store_true", help="render flow plan; does not contact or activate Keycloak")
    args = parser.parse_args()
    try:
        env = credential_settings(args.credential_file) if args.credential_file else os.environ
        document = recovery_policy() if args.recovery_policy else realm_settings(env, isolated_mailpit=args.isolated_mailpit)
        write_settings(args.output, document)
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError:
        print("Could not write private Keycloak settings file", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
