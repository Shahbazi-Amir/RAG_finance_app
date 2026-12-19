import json
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from infra.phase4.keycloak_recovery import (SettingsError, credential_settings, realm_settings, recovery_policy,
                                           write_settings, configure_recovery, smtp_public_matches)
from test_slice8_release_pack import postgres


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


def test_native_recovery_plan_is_fail_closed_and_preserves_otp():
    policy = recovery_policy()
    assert policy["realm_patch"]["resetPasswordAllowed"] is False
    assert policy["realm_patch"]["verifyEmail"] is True
    assert policy["realm_patch"]["resetCredentialsFlow"] == policy["flow"]["alias"]
    assert policy["executions"] == [
        "reset-credentials-choose-user", "finance-verified-reset-email",
        "reset-credential-email", "reset-password",
    ]
    assert policy["email_config"]["config"] == {"force-login": "true"}
    isolated = realm_settings({}, isolated_mailpit=True)
    assert isolated["recoveryPolicy"]["realm_patch"]["resetPasswordAllowed"] is True
    assert isolated["recoveryPolicy"]["realm_patch"]["emailTheme"] == "moshaver-mali"


def test_private_input_credential_supports_parked_branch_format(tmp_path):
    path = tmp_path / "smtp.json"
    path.write_text(json.dumps({"host": "smtp.example.test", "port": 465, "mode": "ssl",
                                "sender": "recovery@example.test", "username": "fixture",
                                "password": "synthetic-only"}))
    path.chmod(0o644)
    with pytest.raises(SettingsError, match="Invalid private SMTP credential file"):
        credential_settings(path)
    path.chmod(0o600)
    config = realm_settings(credential_settings(path))["smtpServer"]
    assert config["ssl"] == "true" and config["starttls"] == "false"
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(SettingsError):
        credential_settings(link)
    with pytest.raises(SettingsError):
        credential_settings(Path(__file__).resolve())
    path.write_text("invalid synthetic-only")
    with pytest.raises(SettingsError) as raised:
        credential_settings(path)
    assert "synthetic-only" not in str(raised.value)


def test_admin_public_smtp_readback_and_flow_activation():
    from types import SimpleNamespace
    expected = realm_settings(TLS)["smtpServer"]
    actual = {key: expected[key] for key in ("host", "port", "from", "starttls", "ssl", "auth")}
    actual.update(password="********", user="masked", timeout=999)
    assert smtp_public_matches(expected, actual)
    assert not smtp_public_matches(expected, {**actual, "starttls": "false"})
    assert not smtp_public_matches(expected, {k: v for k, v in actual.items() if k != "host"})

    policy = recovery_policy(enable_reset=True)
    class Admin:
        def __init__(self, fail=False):
            self.executions = []
            self.config = {}
            self.patch = None
            self.fail = fail

        def call(self, method, path, *, json=None, expected=200):
            result = None
            if method == "POST" and path.endswith("/flows"):
                assert json == policy["flow"]
            elif method == "POST" and path.endswith("/execution"):
                self.executions.append({"id": str(len(self.executions)), "providerId": json["provider"],
                                        "requirement": "DISABLED"})
            elif method == "PUT" and path.endswith("/executions"):
                self.executions[int(json["id"])].update(json)
            elif method == "GET" and path.endswith("/executions"):
                result = [dict(item) for item in self.executions]
            elif method == "POST" and path.endswith("/config"):
                self.config = json
                self.executions[2]["authenticationConfig"] = "native-mail-config"
            elif method == "GET" and path.endswith("/native-mail-config"):
                result = {"config": {"force-login": "false"}} if self.fail else self.config
            elif method == "PUT" and path == "":
                assert all(item["requirement"] == "REQUIRED" for item in self.executions)
                self.patch = json
            elif method == "GET" and path == "":
                result = self.patch
            else:
                raise AssertionError((method, path))
            return SimpleNamespace(json=lambda: result)
    admin = Admin()
    configure_recovery(admin, policy)
    assert admin.patch == policy["realm_patch"]
    rejected = Admin(fail=True)
    with pytest.raises(AssertionError, match="RECOVERY_FORCE_LOGIN_MISMATCH"):
        configure_recovery(rejected, policy)
    assert rejected.patch is None


def test_persian_public_reset_messages_and_native_email_template():
    theme = Path(__file__).resolve().parents[2] / "infra/arvan-staging/themes/moshaver-mali"
    login = dict(line.split("=", 1) for line in (theme / "login/messages/messages_fa.properties").read_text().splitlines() if "=" in line)
    assert login["emailSentMessage"] == login["emailSendError"]
    email = dict(line.split("=", 1) for line in (theme / "email/messages/messages_fa.properties").read_text().splitlines() if "=" in line)
    assert "{0}" in email["passwordResetBody"] and "{3}" in email["passwordResetBody"]
    assert 'href="{0}"' in email["passwordResetBodyHtml"] and "{3}" in email["passwordResetBodyHtml"]


def test_existing_product_session_revocation_contract_on_disposable_postgres(postgres):
    """Native IdP recovery still needs a trusted cross-system revocation trigger."""
    import psycopg
    from psycopg.rows import dict_row
    from src.phase3.storage.postgres import auth_session

    if not isinstance(postgres, psycopg.Connection):
        pytest.skip("Requires actual disposable PostgreSQL restricted roles")
    postgres.execute("CREATE ROLE history_app; CREATE ROLE auth_mapper; CREATE ROLE auth_sessions; "
                     "CREATE ROLE auth_revoker; CREATE ROLE auth_reauth")
    migrations = Path(__file__).resolve().parents[2] / "infra/postgres/migrations"
    for filename in ("003_auth_session.up.sql", "004_session_aware_fence.up.sql"):
        postgres.execute((migrations / filename).read_text())
    postgres.row_factory = dict_row
    postgres.execute("SET ROLE auth_mapper")
    owner = auth_session.map_identity(postgres, "https://synthetic.invalid", "reset-fixture")["owner_id"]
    other = auth_session.map_identity(postgres, "https://synthetic.invalid", "other-fixture")["owner_id"]
    postgres.execute("SET ROLE auth_sessions")
    first = auth_session.issue(postgres, owner, 0, idle_seconds=40, absolute_seconds=400)
    second = auth_session.issue(postgres, owner, 0, idle_seconds=40, absolute_seconds=400)
    unrelated = auth_session.issue(postgres, other, 0, idle_seconds=40, absolute_seconds=400)
    assert auth_session.revoke_one(postgres, first.opaque, 0) is True
    assert auth_session.inspect(postgres, first.opaque) is None
    assert auth_session.inspect(postgres, second.opaque)["owner_id"] == owner
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        auth_session.revoke_all(postgres, owner, 0)
    postgres.execute("SET ROLE auth_revoker")
    assert auth_session.revoke_all(postgres, owner, 0) == 1
    postgres.execute("SET ROLE auth_sessions")
    assert auth_session.inspect(postgres, second.opaque) is None
    assert auth_session.inspect(postgres, unrelated.opaque)["owner_id"] == other
    for epoch in (0, 1):
        with pytest.raises(psycopg.Error):
            auth_session.issue(postgres, owner, epoch, idle_seconds=40, absolute_seconds=400)
    postgres.execute("RESET ROLE")
