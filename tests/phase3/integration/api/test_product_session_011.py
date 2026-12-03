"""Real SQL + mTLS HTTP Product-session API (no override), pinned #48 login."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urljoin, urlsplit, parse_qs
import base64
import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import time
import unittest
import uuid

import httpx
import jwt
import psycopg
from psycopg.rows import dict_row
from cryptography.hazmat.primitives import serialization

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
import test_bootstrap_oidc_010 as pinned
from initial_oidc_harness import CallbackHarness, LoginForm, IsolatedOIDCFailure
from src.phase3.storage.postgres import auth_session
from src.phase3.storage.postgres.service_replay import _digest_and_exp
from apps.api import history_api
from repository import start_t2

ISSUER = "urn:rag-finance:synthetic-product-session"
AUDIENCE = "urn:rag-finance:api:history-h1-isolated"
KID = "ci-product-session-kid"
REVOKE = "/internal/auth/session/v1/revoke-one"
LIST = "/v1/conversations"


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class RealProductSession011(unittest.TestCase):
    """#48 actual Keycloak issue/ACK -> real 004+005 list / revoke / A-B."""

    @classmethod
    def setUpClass(cls):
        if (os.getenv("CI") != "true" or os.getenv("GITHUB_ACTIONS") != "true"
                or "dbname=history_ci" not in os.getenv("AUTH_MIG_DSN", "")):
            raise RuntimeError("HARD_STOP_EPHEMERAL_CI_ONLY")
        cls.base = pinned.InitialBootstrap010
        cls.base.setUpClass()
        cls.children = []
        cls.hcb = None
        try:
            cls.fixture = cls.base.clients["b"]
            cls.temp = Path(cls.base.tmp.name)
            public = cls.fixture.signer.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
            cls.pubkey = cls.temp / "session_signer_public.pem"
            cls.pubkey.write_bytes(public)
            # This is a live permission-denial reproduction, not a production
            # migration. auth_revoker lacks 003 revoke_one and 004/005 grants.
            with psycopg.connect(os.environ["AUTH_REVOKER_DSN"],
                                 autocommit=True, row_factory=dict_row) as c:
                assert c.execute("SELECT has_function_privilege("
                    "current_user,'auth_l1.revoke_one(text,bigint)','EXECUTE') AS ok"
                    ).fetchone()["ok"] is False
                assert c.execute("SELECT has_function_privilege("
                    "current_user,'auth_l1.admit_session_fenced(text,text,bigint,integer)',"
                    "'EXECUTE') AS ok").fetchone()["ok"] is False
                assert c.execute("SELECT has_function_privilege("
                    "current_user,'auth_l1.consume_service_assertion(text,bigint)',"
                    "'EXECUTE') AS ok").fetchone()["ok"] is False
            print("API011_ROLE_GAP_003_004_005_REPRODUCED_PASS", flush=True)
            with psycopg.connect(os.environ["AUTH_MIG_DSN"], autocommit=True) as c:
                # TEMPORARY CI grants; no migration or production roles changed.
                c.execute("GRANT USAGE ON SCHEMA auth_l1 TO history_app")
                for name in (
                    "consume_service_assertion(text,bigint)",
                    "admit_session_fenced(text,text,bigint,integer)",
                ):
                    c.execute("GRANT EXECUTE ON FUNCTION auth_l1." + name +
                              " TO history_app, auth_revoker")
                c.execute("GRANT EXECUTE ON FUNCTION "
                          "auth_l1.revoke_one(text,bigint) TO auth_revoker")
            cls.api_port = port()
            env = dict(os.environ)
            env.update(
                API_PRODUCT_PROOF_PUBLIC_KEY_PATH=str(cls.pubkey),
                API_PRODUCT_PROOF_ISSUER=ISSUER,
                API_PRODUCT_PROOF_AUDIENCE=AUDIENCE,
                API_PRODUCT_PROOF_KID=KID,
                API_CURSOR_KEY=secrets.token_urlsafe(32),
                API_CURSOR_TTL_SECONDS="300",
            )
            command = [
                sys.executable, "-m", "uvicorn", "apps.api.product_session_api:app",
                "--host", "127.0.0.1", "--port", str(cls.api_port),
                "--ssl-certfile", str(cls.temp / "server.pem"),
                "--ssl-keyfile", str(cls.temp / "server.key"),
                "--ssl-ca-certs", cls.fixture.ca, "--ssl-cert-reqs", "2",
                "--no-access-log",
            ]
            child = subprocess.Popen(command, cwd=ROOT, env=env,
                                     stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            cls.children.append(child)
            tls = ssl.create_default_context(cafile=cls.fixture.ca)
            tls.load_cert_chain(cls.fixture.cert, cls.fixture.key)
            cls.tls = tls
            cls.url = "https://127.0.0.1:" + str(cls.api_port)
            for _ in range(80):
                if child.poll() is not None:
                    raise AssertionError("REAL_PRODUCT_API_EARLY_EXIT")
                try:
                    with httpx.Client(verify=tls, trust_env=False,
                                      timeout=1) as c:
                        res = c.get(cls.url + LIST)
                    if res.status_code == 401:
                        break
                except httpx.HTTPError:
                    time.sleep(0.1)
            else:
                raise AssertionError("REAL_PRODUCT_API_NOT_READY")
        except BaseException:
            cls._cleanup()
            raise

    @classmethod
    def _cleanup(cls):
        for child in getattr(cls, "children", []):
            child.terminate()
            try: child.wait(timeout=4)
            except subprocess.TimeoutExpired:
                child.kill();child.wait(timeout=4)
        if getattr(cls, "hcb", None):
            cls.hcb.stop()
        if getattr(cls, "base", None):
            cls.base.tearDownClass()
        # Last resort clean of temporary, CI-only privilege bridging.
        with psycopg.connect(os.environ["AUTH_MIG_DSN"], autocommit=True) as c:
            for name in (
                "consume_service_assertion(text,bigint)",
                "admit_session_fenced(text,text,bigint,integer)",
            ):
                c.execute("REVOKE EXECUTE ON FUNCTION auth_l1." + name +
                          " FROM history_app, auth_revoker")
            c.execute("REVOKE EXECUTE ON FUNCTION "
                      "auth_l1.revoke_one(text,bigint) FROM auth_revoker")
            c.execute("REVOKE USAGE ON SCHEMA auth_l1 FROM history_app")

    @classmethod
    def tearDownClass(cls):
        cls._cleanup()

    def signed(self, pending, method="GET", path=LIST, body=b"", query=b"", *,
               override=None):
        now = int(time.time())
        claims = {
            "iss": ISSUER, "aud": AUDIENCE, "iat": now, "nbf": now,
            "exp": now + 25, "jti": secrets.token_urlsafe(24),
            "method": method,
            "raw_path_sha256": sha256(path.encode("ascii")).hexdigest(),
            "raw_query_sha256": sha256(query).hexdigest(),
            "body_sha256": sha256(body).hexdigest(),
            "body_len": len(body),
            "session_ref": pending["session_verifier"],
            "owner_id": pending["owner_id"],
            "epoch": pending["epoch"],
            "generation": pending["generation"],
        }
        if override:
            claims.update(override)
        return jwt.encode(
            claims, self.fixture.signer, algorithm="RS256",
            headers={"typ": "JWT", "kid": KID}), claims

    def request(self, method, path, token=None, *, body=None, query="",
                headers=None, cert=True):
        h = dict(headers or {})
        if token is not None:
            h["Authorization"] = "BFF-Assertion " + token
        if body is not None:
            h["Content-Type"] = "application/json"
        tls = ssl.create_default_context(cafile=self.fixture.ca)
        if cert:
            tls.load_cert_chain(self.fixture.cert, self.fixture.key)
        try:
            with httpx.Client(verify=tls, trust_env=False,
                              timeout=12, follow_redirects=False) as c:
                return c.request(method, self.url + path + query, content=body,
                                 headers=h)
        except (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError):
            # OpenSSL/uvicorn may abort the mTLS handshake before HTTP,
            # which HTTPX reports as ConnectError OR RemoteProtocolError.
            if not cert:
                return None
            raise

    def login(self, label, ack=True):
        base = self.base("test_PKCEAPI01_cross_process_start_complete_real_Keycloak_ACK")
        ids, start = base.new_start("b")
        callback = base.callback(start, label)
        status, pending = base.complete("c", ids, start, callback)
        self.assertEqual(status, 201)
        self.assertEqual(pending["state"], "ISSUED_PENDING_BINDING")
        if ack:
            self.assertIsNone(base.inspect(pending["session_verifier"]))
            result, _ = base.alias_ack("b", ids, pending)
            self.assertEqual(result[0], 200)
            self.assertEqual(result[1]["state"], "ACTIVE")
            self.assertEqual(base.inspect(pending["session_verifier"])["owner_id"],
                             pending["owner_id"])
        return pending

    def seed(self, pending, title):
        request = {
            "kind": "create_conversation_request", "contract_version": "product.v1",
            "client_conversation_id": history_api.uid(),
            "idempotency_key": "real011_" + uuid.uuid4().hex,
            "title": title,
        }
        with psycopg.connect(os.environ["DB_APP_DSN"], autocommit=True,
                             row_factory=dict_row) as c:
            created = history_api.create_conversation(c, pending["owner_id"], request,
                                                     history_api.uid(), history_api.uid())
            return created["conversation"]["conversation_id"]

    def list(self, pending, *, override=None, token=None, query=""):
        raw_query = query.removeprefix("?").encode("ascii")
        t = token or self.signed(pending, query=raw_query, override=override)[0]
        return self.request("GET", LIST, t, query=query)

    def test_API011_06_retry_receipt_reuses_owner_message_for_reload(self):
        a = self.login("A")
        owner = a["owner_id"]
        payload = {"kind":"send_message_request","contract_version":"product.v1",
                   "requested_conversation_id":None,"client_message_id":history_api.uid(),
                   "idempotency_key":history_api.uid(),"question":"پرسش مالی برای تلاش مجدد"}
        with psycopg.connect(os.environ["DB_APP_DSN"], autocommit=True, row_factory=dict_row) as conn:
            original = history_api.send_t1(conn, owner, payload, history_api.uid(), history_api.uid())
            thread, message = original["resolved_conversation_id"], original["message_id"]
            retry = {**payload,"requested_conversation_id":thread,"client_message_id":history_api.uid(),
                     "idempotency_key":history_api.uid()}
            created = history_api.send_t1(conn, owner, retry, history_api.uid(), history_api.uid(),
                                          retry_message=message)
            replayed = history_api.send_t1(conn, owner, retry, history_api.uid(), history_api.uid(),
                                           retry_message=message)
            self.assertEqual(created["message_id"],message)
            self.assertEqual(replayed["disposition"],"replayed")
            page = history_api.list_messages(conn,owner,thread)
            self.assertEqual([item["message_id"] for item in page["items"]],[message])
            with self.assertRaises(history_api.NotFound):
                history_api.send_t1(conn, owner, {**retry,"client_message_id":history_api.uid(),
                    "question":"پرسش متفاوت"}, history_api.uid(), history_api.uid(), retry_message=message)

    def test_API011_07_folders_are_owner_scoped_and_preserve_conversations(self):
        a, b = self.login("A"), self.login("B")
        thread, another = self.seed(a, "folder-first"), self.seed(a, "folder-second")
        foreign = self.seed(b, "folder-foreign")

        def post(actor, path, payload):
            body = json.dumps(payload).encode()
            return self.request("POST", path, self.signed(actor, "POST", path, body)[0], body=body)

        def folders(actor):
            path = "/v1/folders"
            response = self.request("GET", path, self.signed(actor, "GET", path)[0])
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["items"]

        def update(actor, action, value, target=thread):
            return post(actor, f"{LIST}/{target}/sidebar", {"action":action,"value":value})

        name = "folder-" + history_api.uid()
        self.assertEqual(post(a, "/v1/folders", {"action":"create","name":" "}).status_code,422)
        response = post(a, "/v1/folders", {"action":"create","name":" "+name+" "})
        self.assertEqual(response.status_code,201,response.text)
        ident = response.json()["id"]
        self.assertEqual(response.json()["name"],name)
        self.assertEqual(post(a, "/v1/folders", {"action":"create","name":name}).status_code,409)
        self.assertEqual(post(b, "/v1/folders", {"action":"create","name":name}).status_code,201)
        self.assertNotIn(ident,{row["id"] for row in folders(b)})
        for action in ({"action":"rename","id":ident,"name":"denied"},{"action":"delete","id":ident}):
            self.assertEqual(post(b, "/v1/folders", action).status_code,404)
        self.assertEqual(update(b,"move",ident,foreign).status_code,404)
        self.assertEqual(update(b,"move",None).status_code,404)
        query = f"?limit=1&view=active&folder={ident}"
        self.assertEqual(self.list(b, query=query).status_code,404)
        self.assertEqual(post(a, "/v1/folders", {"action":"rename","id":ident,"name":name+"-new"}).status_code,200)
        for target in (thread,another):
            self.assertEqual(update(a,"move",ident,target).status_code,200)
        self.assertEqual(update(a,"pin",True).status_code,200)
        self.assertEqual(next(row for row in folders(a) if row["id"]==ident)["active_count"],2)
        first = self.list(a, query=query).json()
        cursor = first["page"]["next_cursor"]
        self.assertEqual([row["conversation_id"] for row in first["items"]],[thread])
        self.assertEqual([row["conversation_id"] for row in self.list(
            a,query=query+"&cursor="+cursor).json()["items"]],[another])
        self.assertEqual(self.list(a,query="?limit=1&view=active&folder=-&cursor="+cursor).status_code,422)
        self.assertEqual(update(a,"archive",True).status_code,200)
        self.assertEqual(next(row for row in folders(a) if row["id"]==ident)["active_count"],1)
        self.assertEqual(update(a,"archive",False).status_code,200)
        self.assertEqual(update(a,"move",None).status_code,200)
        self.assertEqual(post(a,"/v1/folders",{"action":"delete","id":ident}).status_code,200)
        visible = self.list(a,query="?limit=100&view=active&folder=-").json()
        self.assertTrue({thread,another}.issubset({row["conversation_id"] for row in visible["items"]}))
        self.assertEqual(self.list(a,query=query).status_code,404)

    def test_API011_05_sidebar_metadata_mutations_and_filtered_keyset(self):
        a, b = self.login("A"), self.login("B")
        target = self.seed(a, "sidebar-old")
        others = [self.seed(a, f"sidebar-{n}") for n in range(21)]

        def mutate(actor, action, value):
            path = f"{LIST}/{target}/sidebar"
            body = json.dumps({"action":action,"value":value}).encode()
            return self.request("POST", path, self.signed(actor, "POST", path, body)[0], body=body)

        def page(view, cursor=None):
            query = f"?limit=20&view={view}" + (f"&cursor={cursor}" if cursor else "")
            response = self.list(a, query=query)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        self.assertEqual(mutate(b, "pin", True).status_code, 404)
        self.assertEqual(mutate(a, "rename", "  ").status_code, 422)
        self.assertEqual(mutate(a, "rename", "  عنوان جدید  ").status_code, 200)
        self.assertEqual(mutate(a, "pin", True).status_code, 200)
        first = page("active")
        self.assertEqual(first["items"][0]["conversation_id"], target)
        self.assertEqual(first["items"][0]["title"], "عنوان جدید")
        self.assertIsNotNone(first["sidebar"][target]["pinned_at"])
        cursor = first["page"]["next_cursor"]
        second = page("active", cursor)
        ids = [row["conversation_id"] for row in first["items"] + second["items"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue({target, *others}.issubset(ids))
        self.assertEqual(self.list(b, query=f"?limit=20&view=active&cursor={cursor}").status_code,404)
        self.assertEqual(self.list(a, query=f"?limit=20&view=archived&cursor={cursor}").status_code,422)
        self.assertEqual(mutate(a, "pin", False).status_code, 200)
        self.assertNotEqual(page("active")["items"][0]["conversation_id"], target)
        self.assertEqual(mutate(a, "archive", True).status_code, 200)
        self.assertIn(target, page("archived")["sidebar"])
        self.assertNotIn(target, page("active")["sidebar"])
        self.assertEqual(mutate(a, "archive", False).status_code, 200)
        self.assertNotIn(target, page("archived")["sidebar"])
        path = f"{LIST}/{target}/soft-delete"
        self.assertEqual(self.request("POST",path,self.signed(a,"POST",path)[0]).status_code,200)
        self.assertEqual(mutate(a, "rename", "حذف شده").status_code, 404)

    def test_API011_01_pending_denied_then_A_B_real_owner_lists_and_005_replay(self):
        a = self.login("A", ack=False)
        before, _ = self.signed(a)
        self.assertEqual(self.list(a, token=before).status_code, 401)
        # Pending denial rolls back 005 JTI, as with 004 admission.
        base = self.base("test_PKCEAPI01_cross_process_start_complete_real_Keycloak_ACK")
        with psycopg.connect(os.environ["AUTH_SESSION_DSN"],
                             autocommit=True, row_factory=dict_row) as c:
            self.assertIsNone(auth_session.inspect(c, a["session_verifier"]))
        # Pending fixture never ACKs; create a clean active pair.
        a = self.login("A")
        b = self.login("B")
        self.assertNotEqual(a["owner_id"], b["owner_id"])
        self.seed(a, "real-011-private-A")
        self.seed(b, "real-011-private-B")
        for own, expected, foreign in (
            (a, "real-011-private-A", "real-011-private-B"),
            (b, "real-011-private-B", "real-011-private-A"),
        ):
            token, claims = self.signed(own)
            res = self.list(own, token=token)
            self.assertEqual(res.status_code, 200, res.text)
            doc = res.json()
            self.assertEqual(doc["kind"], "conversation_page")
            self.assertEqual(doc["scope_user_id"], own["owner_id"])
            self.assertIn(expected, [x["title"] for x in doc["items"]])
            self.assertNotIn(foreign, [x["title"] for x in doc["items"]])
            self.assertEqual(self.list(own, token=token).status_code, 401)
            bad = self.list(own, override={"owner_id": b["owner_id"] if own is a else a["owner_id"]})
            self.assertEqual(bad.status_code, 401)
        self.assertEqual(self.request("GET", LIST).status_code, 401)
        self.assertEqual(self.request("GET", LIST, headers={"X-Owner-ID": a["owner_id"]}).status_code, 401)
        self.assertIsNone(self.request("GET", LIST, self.signed(a)[0], cert=False))
        print("API011_REAL_HISTORY_PENDING_REPLAY_OWNER_AB_MTLS_PASS", flush=True)

    def test_API011_01_signed_conversation_cursor_pages_at_sidebar_limit(self):
        a = self.login("A")
        b = self.login("B")
        titles = {f"صفحۀ آزمایشی {i}" for i in range(22)}

        def page(query):
            response = self.list(a, query=query)
            self.assertEqual(response.status_code, 200, response.text)
            document = response.json()
            history_api.VALIDATOR.validate(document)
            self.assertEqual(document["scope_user_id"], a["owner_id"])
            return document

        baseline = page("?limit=100")
        self.assertFalse(baseline["page"]["has_more"])
        expected = {item["title"] for item in baseline["items"]}
        self.assertTrue(titles.isdisjoint(expected))
        for title in sorted(titles):
            self.seed(a, title)
        self.seed(b, "Pagination foreign conversation")

        first = page("?limit=20")
        self.assertEqual(len(first["items"]), 20)
        self.assertTrue(first["page"]["has_more"])
        cursor = first["page"]["next_cursor"]
        self.assertRegex(cursor, r"^[A-Za-z0-9_-]{1,512}$")
        second = page(f"?limit=20&cursor={cursor}")
        total = len(baseline["items"]) + len(titles)
        self.assertEqual(len(second["items"]), total - 20)
        self.assertEqual(second["page"],
                         {"limit": 20, "has_more": False, "next_cursor": None})
        items = first["items"] + second["items"]
        self.assertEqual({item["title"] for item in items}, expected | titles)
        self.assertEqual(len({item["conversation_id"] for item in items}), total)
        self.assertTrue(all(item["owner_user_id"] == a["owner_id"] for item in items))
        self.assertEqual(self.list(b, query=f"?limit=20&cursor={cursor}").status_code, 404)

    def test_API011_02_private_revoke_commit_fresh_A_401_B_200(self):
        a, b = self.login("A"), self.login("B")
        self.seed(a, "real-011-revoked-A")
        self.seed(b, "real-011-live-B")
        self.assertEqual(self.list(a).status_code, 200)
        self.assertEqual(self.list(b).status_code, 200)
        op = str(uuid.uuid4())
        raw = json.dumps({"operation_id": op}, separators=(",", ":")).encode("ascii")
        signed, claims = self.signed(a, "POST", REVOKE, raw)
        response = self.request("POST", REVOKE, signed, body=raw)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"state":"REVOKED_COMMITTED","operation_id":op})
        with psycopg.connect(os.environ["AUTH_SESSION_DSN"],
                             autocommit=True, row_factory=dict_row) as c:
            self.assertIsNone(auth_session.inspect(c, a["session_verifier"]))
            self.assertIsNotNone(auth_session.inspect(c, b["session_verifier"]))
        # No false second success and no false success on replay.
        self.assertEqual(self.request("POST", REVOKE, signed, body=raw).status_code, 401)
        self.assertEqual(self.request("POST", REVOKE, self.signed(
            a, "POST", REVOKE, raw)[0], body=raw).status_code, 401)
        self.assertEqual(self.list(a).status_code, 401)
        again = self.list(b)
        self.assertEqual(again.status_code, 200)
        doc = again.json()
        self.assertEqual(doc["scope_user_id"], b["owner_id"])
        self.assertTrue(all(x["owner_user_id"] == b["owner_id"] for x in doc["items"]))
        self.assertNotIn("real-011-revoked-A", [x["title"] for x in doc["items"]])
        print("API011_COMMITTED_REVOKE_A_401_B_OWNER_ONLY_200_PASS", flush=True)

    def test_API011_03_wrong_session_signature_query_body_and_revoker_roles(self):
        a, b = self.login("A"), self.login("B")
        # Same authenticated service key but wrong owner/epoch are DB denied.
        self.assertEqual(self.list(a, override={"owner_id": b["owner_id"]}).status_code, 401)
        self.assertEqual(self.list(a, override={"epoch": a["epoch"]+1}).status_code, 401)
        t, _ = self.signed(a, query=b"limit=2")
        self.assertEqual(self.list(a, token=t).status_code, 401)
        invalid = self.signed(a)[0]
        self.assertEqual(self.request("GET", LIST, invalid, headers={
            "X-Owner-ID":a["owner_id"]}).status_code, 401)
        op=str(uuid.uuid4())
        body=json.dumps({"operation_id":op}).encode()
        token,_=self.signed(a, "POST", REVOKE, body)
        # Valid differently signed JSON has matching schema, but bytes
        # differ from the RSA-bound body: deny proof, not a schema 422.
        tampered = json.dumps({"operation_id":str(uuid.uuid4())}).encode()
        self.assertEqual(self.request("POST", REVOKE, token,
                                     body=tampered).status_code, 401)
        with psycopg.connect(os.environ["AUTH_REVOKER_DSN"],
                             autocommit=True, row_factory=dict_row) as c:
            self.assertFalse(c.execute("SELECT has_table_privilege("
               "current_user,'auth_l1.sessions','SELECT') AS allowed"
            ).fetchone()["allowed"])
            # The restricted revoker lacks even USAGE of history_l1;
            # directly resolving its table name raises InsufficientPrivilege.
            # Test the stronger schema boundary without granting USAGE.
            self.assertFalse(c.execute("SELECT has_schema_privilege("
                "current_user,'history_l1','USAGE') AS allowed"
            ).fetchone()["allowed"])
        print("API011_REVOKE_PROOF_BODY_OWNER_AND_RESTRICTED_ROLE_PASS", flush=True)

    def test_API011_04_real_signed_messages_status_refresh_and_revoke_two_owners(self):
        """Actual HTTPS client cert + RS256 signed BFF + restricted PG17.

        One committed T1/T2, owner-scoped History, read-only refresh,
        cross-owner masking and revoke. No C018 or model dispatch.
        """
        from urllib.parse import urlencode
        a, b = self.login("A"), self.login("B")
        self.assertNotEqual(a["owner_id"], b["owner_id"])
        question = "CI_PRIVATE_A_MESSAGE_NOT_FOR_B"
        req = {
            "kind": "create_conversation_request",
            "contract_version": "product.v1",
            "client_conversation_id": history_api.uid(),
            "idempotency_key": "cihist_" + uuid.uuid4().hex,
            "title": "CI_PRIVATE_A_CONVERSATION",
        }
        with psycopg.connect(os.environ["DB_APP_DSN"], autocommit=True,
                             row_factory=dict_row) as c:
            created = history_api.create_conversation(
                c, a["owner_id"], req, history_api.uid(), history_api.uid())
            cid = created["conversation"]["conversation_id"]
            send = {
                "kind": "send_message_request",
                "contract_version": "product.v1",
                "requested_conversation_id": cid,
                "client_message_id": history_api.uid(),
                "idempotency_key": "cihist_" + uuid.uuid4().hex,
                "question": question,
            }
            persisted = history_api.send_t1(
                c, a["owner_id"], send, history_api.uid(), history_api.uid())
            attempt = start_t2(
                c, a["owner_id"], cid, send["client_message_id"],
                send["idempotency_key"], history_api.uid(), history_api.uid())
        path = "/v1/conversations/" + cid + "/messages"
        status_path = "/v1/message-requests/status"
        query = "?" + urlencode({
            "requested_conversation_id": cid,
            "client_message_id": send["client_message_id"],
            "idempotency_key": send["idempotency_key"],
        })
        def signed_get(actor, endpoint, q=""):
            token, _ = self.signed(
                actor, method="GET", path=endpoint,
                query=q.removeprefix("?").encode("ascii"))
            return self.request("GET", endpoint, token, query=q)

        # A real HTTP response from PostgreSQL, not an in-process history
        # dependency override or forged client-side actor.
        for _ in range(2):
            page = signed_get(a, path)
            self.assertEqual(page.status_code, 200, page.text)
            doc = page.json()
            self.assertEqual(doc["kind"], "conversation_messages_page")
            self.assertEqual(doc["owner_user_id"], a["owner_id"])
            self.assertIn(question, [x["text"] for x in doc["items"]])
            self.assertTrue(all(x["owner_user_id"] == a["owner_id"]
                                for x in doc["items"]))
            status = signed_get(a, status_path, query)
            self.assertEqual(status.status_code, 200, status.text)
            data = status.json()
            self.assertEqual(data["kind"], "message_request_status")
            self.assertEqual(data["status"], "attempt_pending")
            self.assertEqual(data["attempt_id"], attempt["id"])
            self.assertEqual(data["message_id"], persisted["message_id"])
            self.assertIsNone(data["answer"])
        # Owner B has an active valid session but cannot learn the resource.
        for endpoint, q in ((path, ""), (status_path, query)):
            denied = signed_get(b, endpoint, q)
            self.assertEqual(denied.status_code, 404, denied.text)
            self.assertNotIn(question, denied.text)
            self.assertEqual(denied.headers.get("cache-control"), "no-store")
        # Refreshes only read; no additional T1/T2 or synthetic T3.
        with psycopg.connect(os.environ["DB_MIG_DSN"], autocommit=True,
                             row_factory=dict_row) as admin:
            count = admin.execute(
                "SELECT count(*) AS n FROM history_l1.execution_attempts "
                "WHERE owner_id=%s AND send_receipt_id IN "
                "(SELECT id FROM history_l1.send_receipts "
                "WHERE owner_id=%s AND client_message_id=%s)",
                (a["owner_id"], a["owner_id"], send["client_message_id"])
            ).fetchone()["n"]
            self.assertEqual(count, 1)
            answers = admin.execute(
                "SELECT count(*) AS n FROM history_l1.answers "
                "WHERE owner_id=%s AND attempt_id=%s",
                (a["owner_id"], attempt["id"])
            ).fetchone()["n"]
            self.assertEqual(answers, 0)
        # Exercise the live terminal-write boundary with actual restricted
        # PostgreSQL and valid sessions for both owners.
        from types import SimpleNamespace
        from apps.api.product_session_api import _record_arvan_error
        from repository import NotFound

        def session_proof(pending):
            return SimpleNamespace(session_ref=pending["session_verifier"],
                                   owner_id=pending["owner_id"], epoch=pending["epoch"],
                                   generation=pending["generation"])

        a_proof, b_proof = session_proof(a), session_proof(b)
        with self.assertRaises(NotFound):
            _record_arvan_error(b_proof, attempt["id"], "attempt_unknown", "LIVE_TIMEOUT")
        self.assertTrue(_record_arvan_error(a_proof, attempt["id"], "attempt_unknown", "LIVE_TIMEOUT"))
        status = signed_get(a, status_path, query)
        self.assertEqual(status.json()["status"], "attempt_unknown")
        self.assertIsNone(status.json()["answer"])
        with psycopg.connect(os.environ["DB_APP_DSN"], autocommit=True,
                             row_factory=dict_row) as c, c.transaction():
            history_api.scoped(c, a["owner_id"])
            self.assertEqual(c.execute(
                "SELECT error_code FROM history_l1.execution_attempts WHERE id=%s",
                (attempt["id"],)
            ).fetchone()["error_code"], "LIVE_TIMEOUT")
        self.assertTrue(_record_arvan_error(a_proof, attempt["id"], "failed", "LIVE_REVIEW_REQUIRED"))
        status = signed_get(a, status_path, query)
        self.assertEqual(status.json()["status"], "failed")
        self.assertIsNone(status.json()["answer"])
        operation_id = str(uuid.uuid4())
        raw = json.dumps({"operation_id": operation_id},
                         separators=(",", ":")).encode("ascii")
        revocation = self.request(
            "POST", REVOKE, self.signed(a, "POST", REVOKE, raw)[0],
            body=raw)
        self.assertEqual(revocation.status_code, 200, revocation.text)
        self.assertFalse(_record_arvan_error(a_proof, attempt["id"], "failed", "LIVE_REVIEW_REQUIRED"))
        self.assertEqual(signed_get(a, path).status_code, 401)
        self.assertEqual(signed_get(a, status_path, query).status_code, 401)
        # Independent B remains admitted; A is not made readable by B.
        self.assertEqual(self.list(b).status_code, 200)
        self.assertEqual(signed_get(b, status_path, query).status_code, 404)
        print("API_F3_REAL_SIGNED_PG_T1_T2_HISTORY_REFRESH_AB_REVOKE_PASS",
              flush=True)

    def test_API011_99_pinned_https_callback_real_keycloak_and_redirect_denies(self):
        """Actual verified HTTPS callback, same pinned redirect for Code exchange."""
        from cryptography.hazmat.primitives import serialization
        from src.phase3.auth.bootstrap_oidc import BootstrapOIDC, BootstrapDenied
        keycloak = self.base.keycloak
        # The original HTTP callback is no longer used after earlier tests.
        keycloak.callback.stop()
        callback = CallbackHarness()
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(str(self.temp/"server.pem"),str(self.temp/"server.key"))
        callback.server.socket=tls.wrap_socket(callback.server.socket,server_side=True)
        callback.url=("https://127.0.0.1:"+
                      str(callback.server.server_address[1])+"/callback")
        callback.start()
        self.__class__.hcb = callback
        keycloak.callback = callback
        # Test-only Keycloak admin updates EXACT configured client redirect.
        with httpx.Client(trust_env=False, timeout=20) as c:
            token = c.post(keycloak.base+"/realms/master/protocol/openid-connect/token",
                           data={"grant_type":"password","client_id":"admin-cli",
                                 "username":"ci-bootstrap","password":keycloak.password})
            self.assertEqual(token.status_code, 200)
            hdr={"Authorization":"Bearer "+token.json()["access_token"]}
            endpoint=keycloak.base+"/admin/realms/"+keycloak.REALM+"/clients"
            clients=c.get(endpoint,headers=hdr,
                          params={"clientId":keycloak.CLIENT_ID})
            self.assertEqual(clients.status_code,200)
            self.assertEqual(len(clients.json()),1)
            client=clients.json()[0]
            client["redirectUris"]=[callback.url]
            resp=c.put(endpoint+"/"+client["id"],headers=hdr,json=client)
            self.assertEqual(resp.status_code,204)
        # New independent TLS API worker uses pinned HTTPS callback URL.
        template=json.loads((self.temp/"worker_b.json").read_text())
        newport=port()
        template.update(port=newport,worker_id="https",
                        redirect_uri=callback.url)
        path=self.temp/"worker_https.json"
        path.write_text(json.dumps(template));path.chmod(0o600)
        proc=subprocess.Popen(
            [sys.executable,"-u",str(Path(pinned.__file__).with_name(
                "bootstrap_010_worker.py")),str(path)],cwd=ROOT,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.children.append(proc)
        apiurl="https://127.0.0.1:"+str(newport)
        worker=pinned.BFFFixture(apiurl,self.fixture.cert,self.fixture.key,
                                 self.fixture.ca,str(self.temp/"alias.sqlite"),
                                 self.base.alias_key)
        worker.signer=self.fixture.signer
        with httpx.Client(verify=self.tls,trust_env=False,timeout=2) as c:
            for _ in range(70):
                if proc.poll() is not None:raise AssertionError("HTTPS_WORKER_EXIT")
                try:
                    if c.get(apiurl+"/__fixture_health").status_code==200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.1)
            else:raise AssertionError("HTTPS_WORKER_UNAVAILABLE")
        identifiers={
            "attempt_id":str(uuid.uuid4()),
            "initiator_sha256":sha256(secrets.token_bytes(32)).hexdigest(),
            "bff_attempt_id":str(uuid.uuid4()),
            "start_key":secrets.token_urlsafe(22),
        }
        result, start=worker.post("start",identifiers)
        self.assertEqual(result,201)
        parsed=urlsplit(start["authorize_url"])
        self.assertEqual(parse_qs(parsed.query)["redirect_uri"],[callback.url])
        # URI is not an accepted browser/BFF field on START or COMPLETE.
        self.assertEqual(worker.post("start",{**identifiers,
            "redirect_uri":"https://evil.example/callback"})[0],422)
        # Change only the IdP authorization query: unregistered redirect
        # cannot mint a Code, preserving server-pinned challenge.
        from urllib.parse import urlencode
        query=parse_qs(parsed.query)
        query["redirect_uri"]=["https://127.0.0.1:1/callback"]
        with httpx.Client(trust_env=False,timeout=8,follow_redirects=False) as c:
            invalid=c.get(keycloak.oidc["authorization_endpoint"],
                          params={k:v[0] for k,v in query.items()})
            self.assertIn(invalid.status_code,(400,403))
        # Genuine IdP login followed by a CA-verified TLS callback GET.
        with httpx.Client(verify=self.fixture.ca,trust_env=False,
                          timeout=20,follow_redirects=False) as browser:
            response=keycloak.same_origin_local_request(
                browser,"GET",keycloak.oidc["authorization_endpoint"],
                params={k:v[0] for k,v in parse_qs(parsed.query).items()})
            submitted=False
            captured=None
            for _ in range(24):
                if response.status_code in (301,302,303,307,308):
                    dest=urljoin(str(response.url),response.headers.get("location",""))
                    if dest.startswith(callback.url+"?"):
                        received=browser.get(dest)
                        self.assertEqual(received.status_code,200)
                        captured=callback.next()
                        break
                    if not dest.startswith(keycloak.base+"/realms/"+keycloak.REALM+"/"):
                        raise IsolatedOIDCFailure()
                    response=keycloak.same_origin_local_request(browser,"GET",dest)
                elif response.status_code==200 and not submitted:
                    form=LoginForm();form.feed(response.text)
                    if not form.action:raise IsolatedOIDCFailure()
                    data=dict(form.hidden)
                    data.update(username=keycloak.accounts["A"]["email"],
                                password=keycloak.accounts["A"]["password"])
                    submitted=True
                    response=keycloak.same_origin_local_request(
                        browser,"POST",urljoin(str(response.url),form.action),
                        data=data)
                else:
                    raise IsolatedOIDCFailure()
        self.assertIsNotNone(captured)
        payload={"attempt_id":identifiers["attempt_id"],
                 "initiator_sha256":identifiers["initiator_sha256"],
                 "bff_attempt_id":identifiers["bff_attempt_id"],
                 "state":captured["state"][0],"code":captured["code"][0]}
        status,pending=worker.post("complete",payload)
        self.assertEqual(status,201,{"status":status})
        # This verifies same configured HTTPS redirect used by token exchange.
        alias=worker.create_alias(pending)
        ack={k:identifiers[k] for k in ("attempt_id","initiator_sha256")}
        ack.update(receipt_id=pending["receipt_id"],owner_id=pending["owner_id"],
                   epoch=pending["epoch"],alias_sha256=alias)
        self.assertEqual(worker.post("ack",ack)[0],200)
        print("API011_PINNED_CA_VERIFIED_HTTPS_CALLBACK_CODE_ACK_PASS",flush=True)
