import json
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from infra.phase4.keycloak_recovery import SettingsError, realm_settings, write_settings


TLS = {"PHASE4_SMTP_HOST": "smtp.example.test", "PHASE4_SMTP_FROM": "recovery@example.test",
       "PHASE4_SMTP_USERNAME": "synthetic-user", "PHASE4_SMTP_PASSWORD": "synthetic-password"}


@pytest.mark.parametrize(("security", "port", "ssl", "starttls"), [
    ("starttls", "587", "false", "true"),
    ("implicit_tls", "465", "true", "false"),
])
def test_smtp_only_patch_uses_tls_and_never_toggles_recovery(security, port, ssl, starttls):
    patch = realm_settings({**TLS, "PHASE4_SMTP_SECURITY": security})
    assert patch.keys() == {"smtpServer"}
    smtp = patch["smtpServer"]
    assert smtp["host"] == TLS["PHASE4_SMTP_HOST"]
    assert (smtp["port"], smtp["ssl"], smtp["starttls"], smtp["debug"]) == (port, ssl, starttls, "false")
    assert smtp["user"] == TLS["PHASE4_SMTP_USERNAME"] and smtp["password"] == TLS["PHASE4_SMTP_PASSWORD"]


def test_isolated_mailpit_fixture_cannot_route_to_environment_relay():
    patch = realm_settings({**TLS, "PHASE4_SMTP_PORT": "465"}, isolated_mailpit=True)
    smtp = patch["smtpServer"]
    assert patch["resetPasswordAllowed"] is True
    assert patch["actionTokenGeneratedByUserLifespan"] == 180
    assert (smtp["host"], smtp["port"], smtp["from"], smtp["auth"]) == (
        "mailpit", "1025", "idp-only@example.test", "false",
    )
    assert {"user", "password"}.isdisjoint(smtp)


@pytest.mark.parametrize(("key", "value"), [
    ("PHASE4_SMTP_SECURITY", "plain"),
    ("PHASE4_SMTP_HOST", "https://user:pass@example.test"),
    ("PHASE4_SMTP_PORT", "65536"),
    ("PHASE4_SMTP_FROM", "mailer@example.test\r\nBcc: other@example.test"),
    ("PHASE4_SMTP_PASSWORD", ""),
    ("PHASE4_SMTP_USERNAME", "embedded\nnewline"),
])
def test_invalid_config_fails_with_no_embedded_values(key, value):
    with pytest.raises(SettingsError) as raised:
        realm_settings({**TLS, key: value})
    assert not value or value not in str(raised.value)
    assert TLS["PHASE4_SMTP_PASSWORD"] not in str(raised.value)


def test_private_file_rejects_reuse_symlinks_and_repo_path(tmp_path):
    destination = tmp_path / "smtp.json"
    document = realm_settings(TLS)
    write_settings(destination, document)
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600
    assert json.loads(destination.read_text()) == document
    with pytest.raises(FileExistsError):
        write_settings(destination, {})
    link = tmp_path / "other.json"
    link.symlink_to(destination)
    with pytest.raises(FileExistsError):
        write_settings(link, {})
    assert json.loads(destination.read_text()) == document
    with pytest.raises(SettingsError, match="outside the repository"):
        write_settings(Path(__file__).resolve().with_name("should-not-exist.json"), document)


def test_cli_invalid_environment_writes_no_secrets_or_file(tmp_path):
    destination = tmp_path / "settings.json"
    script = Path(__file__).resolve().parents[2] / "infra/phase4/keycloak_recovery.py"
    run = subprocess.run([sys.executable, str(script), "--output", str(destination)],
                         env={**TLS, "PHASE4_SMTP_SECURITY": "plain"}, capture_output=True, text=True)
    assert run.returncode == 2 and not destination.exists()
    assert run.stdout == ""
    assert TLS["PHASE4_SMTP_PASSWORD"] not in run.stderr
