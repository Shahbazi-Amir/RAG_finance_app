"""Check AVX2, deployment inputs and the domain bundle without exposing values."""

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import re
from shutil import disk_usage
from urllib.parse import urlsplit

from src.phase4.domain.validator import load_configuration
from src.phase4.release.onnx_cpu import ARVAN_GUIDANCE, Check, check_avx2


def _https(value):
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname) and url.username is None
                and url.password is None and not url.query and not url.fragment
                and (url.port is None or 1 <= url.port <= 65535)
                and not any(char.isspace() for char in value))
    except ValueError:
        return False



# Optional inputs are shared by bare-process preflight and the Compose renderer.
API_INTEGRATION_DEFAULTS = {
    "PHASE4_PAYMENT_PROVIDER": "zarinpal", "PHASE4_PAYMENT_MODE": "offline_sandbox",
    "PHASE4_PAYMENT_MERCHANT_CODE": "", "PHASE4_PAYMENT_CALLBACK_URL": "", "PHASE4_PAYMENT_TIMEOUT": "10",
    "PHASE4_ENRICHMENT_QDRANT_URL": "", "PHASE4_ENRICHMENT_COLLECTION": "",
    "PHASE4_ENRICHMENT_QDRANT_KEY": "", "PHASE4_ENRICHMENT_QDRANT_TIMEOUT": "10",
    "PHASE4_ENRICHMENT_READ_DSN": "",
    "PHASE4_ENRICHMENT_LLM_URL": "", "PHASE4_ENRICHMENT_LLM_KEY": "",
    "PHASE4_ENRICHMENT_LLM_MODEL": "", "PHASE4_ENRICHMENT_LLM_TIMEOUT": "15",
    "PHASE4_OIDC_ISSUER": "", "PHASE4_OIDC_AUDIENCE": "", "PHASE4_OIDC_JWKS_URL": "",
    "PHASE4_CORS_ALLOWED_ORIGINS": "", "PHASE4_CONSULTATION_AUDIO_DIR": "",
}
SMTP_DEFAULTS = {
    "PHASE4_SMTP_HOST": "", "PHASE4_SMTP_FROM": "", "PHASE4_SMTP_SECURITY": "starttls",
    "PHASE4_SMTP_PORT": "", "PHASE4_SMTP_USERNAME": "", "PHASE4_SMTP_PASSWORD": "",
}


def _url(value, *, origin=False, allow_http=False, loopback=False, query=False):
    try:
        parsed = urlsplit(value)
        http_ok = allow_http or loopback and parsed.hostname in ("localhost", "127.0.0.1", "::1")
        return (bool(parsed.hostname) and (parsed.scheme == "https" or parsed.scheme == "http" and http_ok)
                and parsed.username is None and parsed.password is None and not parsed.fragment
                and (query or not parsed.query) and (not origin or parsed.path in ("", "/"))
                and (parsed.port is None or 1 <= parsed.port <= 65535)
                and not any(char.isspace() for char in value))
    except ValueError:
        return False


def _timeout(value):
    try:
        return 0 < float(value) <= 60
    except (TypeError, ValueError):
        return False


def optional_integration_checks(environ):
    """Check shape only; disabled integrations need no credentials or network."""
    def get(name):
        return environ.get("PHASE4_" + name, "")

    merchant, callback = get("PAYMENT_MERCHANT_CODE"), get("PAYMENT_CALLBACK_URL")
    mode = environ.get("PHASE4_PAYMENT_MODE", "zarinpal_production" if merchant else "offline_sandbox")
    provider = environ.get("PHASE4_PAYMENT_PROVIDER", "zarinpal")
    payment = (mode in ("offline_sandbox", "zarinpal_sandbox", "zarinpal_production")
               and provider in ("zarinpal", "offline_sandbox")
               and _timeout(environ.get("PHASE4_PAYMENT_TIMEOUT", "10"))
               and (mode == "offline_sandbox" or bool(merchant) and _url(callback, query=True)))
    qdrant_url, collection = get("ENRICHMENT_QDRANT_URL"), get("ENRICHMENT_COLLECTION")
    qdrant = (_timeout(environ.get("PHASE4_ENRICHMENT_QDRANT_TIMEOUT", "10"))
              and (not any((qdrant_url, collection, get("ENRICHMENT_QDRANT_KEY")))
                   or _url(qdrant_url, origin=True, allow_http=True)
                   and bool(re.fullmatch(r"phase4_enrichment_[a-z0-9_]{1,60}", collection))))
    llm_url, llm_key, llm_model = (get("ENRICHMENT_LLM_" + key) for key in ("URL", "KEY", "MODEL"))
    llm = (_timeout(environ.get("PHASE4_ENRICHMENT_LLM_TIMEOUT", "15"))
           and (not any((llm_url, llm_key, llm_model))
                or _url(llm_url, loopback=True, query=True) and bool(llm_key and llm_model)))
    issuer, audience, jwks = (get("OIDC_" + key) for key in ("ISSUER", "AUDIENCE", "JWKS_URL"))
    oidc = ((not issuer or _url(issuer, loopback=True))
            and (not (audience or jwks) or bool(audience) and _url(issuer, loopback=True) and _url(jwks, loopback=True)))
    origins = get("CORS_ALLOWED_ORIGINS")
    cors = not origins or all(_url(origin.strip(), origin=True, allow_http=True)
                              and urlsplit(origin.strip()).path == "" for origin in origins.split(","))
    audio_dir = get("CONSULTATION_AUDIO_DIR")
    audio = not audio_dir or (Path(audio_dir).is_absolute() and ".." not in Path(audio_dir).parts
                              and "\x00" not in audio_dir)
    smtp = {key: environ[key] for key in SMTP_DEFAULTS if environ.get(key)}
    smtp_valid = smtp.get("PHASE4_SMTP_SECURITY", "starttls") in ("starttls", "implicit_tls")
    if any(key in smtp for key in SMTP_DEFAULTS if key != "PHASE4_SMTP_SECURITY"):
        from infra.phase4.keycloak_recovery import SettingsError, realm_settings
        try:
            realm_settings(smtp)
        except (SettingsError, ValueError):
            smtp_valid = False
    return [
        Check("payment_configuration", bool(payment), "Offline or configured payment adapter."),
        Check("enrichment_index_configuration", bool(qdrant), "Optional separate Qdrant collection."),
        Check("enrichment_model_configuration", bool(llm), "Optional model endpoint, credential and model."),
        Check("standalone_oidc_configuration", bool(oidc), "Optional standalone issuer, audience and JWKS."),
        Check("cors_configuration", bool(cors), "Explicit HTTP(S) origins only."),
        Check("consultation_audio_configuration", bool(audio), "Optional absolute audio storage path."),
        Check("smtp_configuration", smtp_valid, "Optional native Keycloak SMTP transport."),
    ]


def _gateway(environ):
    names = ("ARVAN_GATEWAY_URL", "ARVAN_GATEWAY_API_KEY")
    directory = environ.get("CREDENTIALS_DIRECTORY", "")
    if not directory:
        return tuple(environ.get(name, "").strip() for name in names)
    try:
        values = {}
        for line in (Path(directory) / "arvan-gateway").read_text(encoding="utf-8-sig").splitlines():
            match = re.fullmatch(r"\s*(?:export\s+)?(ARVAN_GATEWAY_URL|ARVAN_GATEWAY_API_KEY)\s*=\s*(.*)", line)
            if not match:
                continue
            name, value = match.groups()
            if name in values:
                return "", ""
            value = value.strip()
            if value.startswith(("'", '"')):
                if len(value) < 2 or value[-1] != value[0]:
                    return "", ""
                value = value[1:-1]
            else:
                value = value.split(" #", 1)[0].strip()
            values[name] = value
        return tuple(values.get(name, "") for name in names)
    except (OSError, UnicodeError):
        return "", ""


def _dsn_check(environ, name, role):
    from psycopg import Error
    from psycopg.conninfo import conninfo_to_dict

    try:
        value = environ.get(name, "").strip()
        options = conninfo_to_dict(value) if value else {}
        ok = bool(options.get("dbname") and options.get("user"))
        ok = ok and (options.get("user") == role if role else options.get("user") != "history_app")
    except (Error, ValueError):
        ok = False
    return Check(name, ok, "Configured." if ok else "Missing or invalid database name or role.")


def _with_cpu_guidance(check):
    return check if check.passed else Check(check.name, False, f"{check.detail} {ARVAN_GUIDANCE}")


def _vision_check(environ):
    enabled = environ.get("PHASE4_VISION_ENABLED", "false").strip().lower()
    if enabled == "false":
        return Check("vision_configuration", True, "Optional Vision disabled.")
    if enabled != "true":
        return Check("vision_configuration", False, "PHASE4_VISION_ENABLED must be true or false.")
    key_path = Path(environ.get("PHASE4_VISION_API_KEY_FILE", ""))
    try:
        key_file = key_path.is_absolute() and key_path.is_file() and os.access(key_path, os.R_OK)
    except (OSError, ValueError):
        key_file = False
    valid = (_https(environ.get("PHASE4_VISION_API_URL", "").strip())
             and bool(environ.get("PHASE4_VISION_MODEL", "").strip())
             and (bool(environ.get("PHASE4_VISION_API_KEY", "").strip()) or key_file))
    return Check("vision_configuration", valid, "Enabled Vision requires HTTPS, model and a credential.")


def run_preflight(environ=None, *, avx2_check=check_avx2, domain_check=load_configuration):
    environ = os.environ if environ is None else environ
    url, key = _gateway(environ)
    key_ok = bool(key) and not any(char.isspace() for char in key) and "*" not in key and not key.startswith("<")
    checks = [
        _with_cpu_guidance(avx2_check()),
        _dsn_check(environ, "PHASE4_MIGRATION_DSN", None),
        _dsn_check(environ, "DB_APP_DSN", "history_app"),
        _dsn_check(environ, "AUTH_REVOKER_DSN", "auth_revoker"),
        Check("ARVAN_GATEWAY_URL", _https(url), "HTTPS gateway configuration."),
        Check("ARVAN_GATEWAY_API_KEY", key_ok, "Gateway key presence and format."),
        Check("PHASE4_OIDC_ISSUER", _https(environ.get("PHASE4_OIDC_ISSUER", "")), "HTTPS OIDC issuer."),
        _vision_check(environ),
        *optional_integration_checks(environ),
    ]
    for name in ("PHASE4_OIDC_CLIENT_ID", "API_PRODUCT_PROOF_ISSUER", "API_PRODUCT_PROOF_AUDIENCE",
                 "API_PRODUCT_PROOF_KID"):
        passed = bool(re.fullmatch(r"[A-Za-z0-9._:/-]{1,256}", environ.get(name, "")))
        checks.append(Check(name, passed, "Authentication identifier configuration."))
    public_key = Path(environ.get("API_PRODUCT_PROOF_PUBLIC_KEY_PATH", ""))
    try:
        key_file = public_key.is_absolute() and public_key.is_file() and os.access(public_key, os.R_OK)
    except (OSError, ValueError):
        key_file = False
    checks.append(Check("API_PRODUCT_PROOF_PUBLIC_KEY_PATH", key_file, "Readable service proof public key file."))
    try:
        domain_check()
    except (OSError, ValueError):
        checks.append(Check("domain_configuration", False, "Active domain bundle did not validate."))
    else:
        checks.append(Check("domain_configuration", True, "Active domain bundle validated."))
    return checks


def bootstrap_preflight(mode, storage, *, avx2_check=check_avx2, meminfo=Path("/proc/meminfo")):
    """Host checks before Docker or the Python API environment is available."""
    cpu = _with_cpu_guidance(avx2_check())
    if mode == "ip_test" and not cpu.passed:
        cpu = Check("avx2", True, cpu.detail + " Isolated preview does not load the frozen Worker.")
    try:
        memory_kib = int(next(line.split()[1] for line in meminfo.read_text().splitlines()
                              if line.startswith("MemTotal:")))
    except (OSError, ValueError, StopIteration, IndexError):
        memory_kib = 0
    ram_min = 8 if mode == "production" else 3
    disk_min = 30 if mode == "production" else 12
    path = Path(storage)
    while not path.exists():
        path = path.parent
    try:
        free = disk_usage(path).free
    except OSError:
        free = 0
    checks = [
        cpu,
        Check("ram", memory_kib >= ram_min * 1024**2, f"{memory_kib // 1024} MiB visible; need {ram_min} GiB."),
        Check("disk", free >= disk_min * 1024**3, f"{free // 1024**3} GiB free; need {disk_min} GiB."),
    ]
    try:
        load_configuration()
    except (OSError, ValueError):
        checks.append(Check("domain_configuration", False, "Active domain bundle did not validate."))
    else:
        checks.append(Check("domain_configuration", True, "Active domain bundle validated."))
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", choices=("ip_test", "production"))
    parser.add_argument("--storage", default="/var/lib/docker")
    args = parser.parse_args()
    checks = bootstrap_preflight(args.bootstrap, args.storage) if args.bootstrap else run_preflight()
    ok = all(check.passed for check in checks)
    print(json.dumps({"ok": ok, "checks": [asdict(check) for check in checks]}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
