"""Render Keycloak 26.8 SMTP settings without connecting to an identity provider."""

import argparse
import json
import os
from pathlib import Path
import re
import sys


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


def realm_settings(env, *, isolated_mailpit=False):
    """Only the disposable Mailpit profile may emit an enabled reset flag."""
    timeout = {"connectionTimeout": "5000", "timeout": "5000", "writeTimeout": "5000", "debug": "false"}
    if isolated_mailpit:
        # Keep this route on the existing CI-only network with a synthetic sender.
        smtp = {"host": "mailpit", "port": "1025", "from": "idp-only@example.test",
                "ssl": "false", "starttls": "false", "auth": "false", **timeout}
        return {"smtpServer": smtp, "resetPasswordAllowed": True,
                "actionTokenGeneratedByUserLifespan": 180}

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
    parser.add_argument("--isolated-mailpit", action="store_true", help="synthetic authidpci fixture only")
    args = parser.parse_args()
    try:
        write_settings(args.output, realm_settings(os.environ, isolated_mailpit=args.isolated_mailpit))
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError:
        print("Could not write private Keycloak settings file", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
