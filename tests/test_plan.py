import base64
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from chatgpt import API, ISSUER, Plan, Problem, SCOPES, TOKEN
from server import make_server
from tools.verify_stt import score


class PlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public = jwt.algorithms.RSAAlgorithm.to_jwk(cls.signer.public_key(), as_dict=True)
        cls.public.update(kid="demo", use="sig")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.calls = []
        self.cid = "issued"
        self.override = {}
        self.catalog = [{"slug":"test","visibility":"list"}, {"slug":"other","visibility":"hidden"}]
        self.scope = SCOPES
        self.claims = {}
        self.limit = False
        self.revoke = True
        client = httpx.Client(transport=httpx.MockTransport(self.handle))
        self.addCleanup(client.close)
        self.plan = Plan("127.0.0.1:8765", self.home, client)

    def handle(self, request):
        url = str(request.url)
        self.calls.append(request)
        if url in self.override:
            return self.override[url](request)
        if url == TOKEN:
            grant = parse_qs(request.content.decode())
            self.assertEqual(grant["client_id"],[self.cid])
            if "refresh_token" in grant:
                self.assertEqual(grant["refresh_token"],["private-refresh"])
                return httpx.Response(200,json={"access_token":"refreshed","refresh_token":"rotated",
                    "expires_in":3600,"token_type":"Bearer"})
            self.assertIn("code_verifier",grant)
            self.assertNotIn("client_secret",grant)
            now = int(time.time())
            claims = dict(iss=ISSUER, sub="test-user", aud=self.cid, iat=now, exp=now+3600,
                          nonce=self.auth["nonce"][0]) | self.claims
            token = jwt.encode(claims,self.signer,algorithm="RS256",headers={"kid":"demo"})
            return httpx.Response(200,json={"id_token":token,"scope":self.scope,"token_type":"Bearer",
                 "access_token":"private-access","refresh_token":"private-refresh","expires_in":3600})
        if url == ISSUER + "/.well-known/jwks.json":
            return httpx.Response(200,json={"keys":[self.public]})
        if url == API + "/models":
            return httpx.Response(200,json={"models":self.catalog})
        if url == API + "/responses":
            if self.limit:
                return httpx.Response(429)
            return httpx.Response(200,text='data: {"type":"response.output_text.delta","delta":"수요일"}\n\n'
                 'data: {"type":"response.completed","response":{"usage":{"input_tokens":8,"output_tokens":2}}}\n\n')
        if url == ISSUER + "/.well-known/openid-configuration":
            return httpx.Response(200,json={"issuer":ISSUER,"revocation_endpoint":ISSUER+"/revoke"})
        if url == ISSUER + "/revoke":
            return httpx.Response(200 if self.revoke else 400)
        self.fail("unexpected endpoint")

    def start(self, cid=""):
        url = self.plan.start(cid)["url"]
        self.auth = parse_qs(urlsplit(url).query)
        self.assertEqual(self.auth["client_id"],[cid or "dynamic_agent_client"])
        self.assertEqual(self.auth["code_challenge_method"],["S256"])
        self.assertEqual("agent_name_hint" in self.auth, not cid)
        return dict(code="example",client_id=self.cid,state=self.auth["state"][0])

    def test_connect_refresh_single_use_and_logout(self):
        callback = self.start()
        self.plan.callback(callback)
        with self.assertRaises(Problem):
            self.plan.callback(callback)
        self.assertEqual(self.plan.models,{"test":"test"})
        self.assertEqual(self.plan.sent,0)
        self.plan.session["expires"] = 1
        ticket = self.plan.session["ticket"]
        result = list(self.plan.ask("test","선택한 발언\n질문",ticket))
        self.assertEqual(result,[{"delta":"수요일"},{"done":True,"input":8,"output":2}])
        req = self.calls[-1]
        self.assertEqual(req.headers["Authorization"],"Bearer refreshed")
        self.assertEqual(json.loads(req.content), dict(store=False,stream=True,model="test",
              input=[dict(role="user",content="선택한 발언\n질문")]))
        with self.assertRaises(Problem):
            list(self.plan.ask("test","again",ticket))
        self.assertEqual(self.plan.sent,1)
        self.assertEqual(self.plan.logout(),{})
        self.assertIn(b"token=rotated",self.calls[-1].content)
        self.assertIsNone(self.plan.session)
        self.assertNotIn("private-",self.plan.file.read_text())
        self.plan.callback(self.start("issued"))
        self.assertEqual(self.plan.session["id"],"issued")

    def test_forged_state_and_denial(self):
        cb = self.start()
        with self.assertRaisesRegex(Problem,"state"):
            self.plan.callback(cb | {"state":"invalid"})
        with self.assertRaisesRegex(Problem,"denied"):
            self.plan.callback(cb | {"error":"access_denied"})
        self.assertFalse(self.calls)

    def test_id_alone_does_not_grant_plan_usage(self):
        self.scope = "openid email"
        with self.assertRaisesRegex(Problem,"scope"):
            self.plan.callback(self.start())
        self.assertIsNone(self.plan.session)

    def test_subject_and_client_cannot_change_when_reauthorizing(self):
        self.plan.callback(self.start())
        self.plan.logout()
        with self.assertRaisesRegex(Problem,"account"):
            self.plan.callback(self.start("issued") | {"client_id":"substituted"})
        self.claims = {"sub":"someone-else"}
        with self.assertRaisesRegex(Problem,"account"):
            self.plan.callback(self.start("issued"))

    def test_nonce_expiry_and_audience(self):
        for claims in [{"nonce":"wrong"},{"aud":"wrong"},{"exp":1},{"iss":"wrong"}]:
            self.claims = claims
            with self.assertRaises((Problem,jwt.InvalidTokenError)):
                self.plan.callback(self.start())
        self.assertIsNone(self.plan.session)

    def test_no_retry_and_no_fallback(self):
        self.plan.callback(self.start())
        self.limit = True
        with self.assertRaisesRegex(Problem,"limit"):
            list(self.plan.ask("test","사용자 요청",self.plan.session["ticket"]))
        self.assertEqual(self.plan.sent,1)
        self.revoke = False
        self.assertEqual(self.plan.logout(),{"warning":"revoke"})
        self.assertIsNone(self.plan.session)

    def test_loopback_guard_and_stream(self):
        with make_server(0) as server:
            server.plan = self.plan
            server.plan.redirect = "http://"+server.host+"/auth/callback"
            threading.Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
            try:
                headers = {"X-Local-Meeting":"1","Origin":"http://"+server.host}
                with httpx.Client(base_url=headers["Origin"],trust_env=False) as c:
                    self.assertEqual(c.post("/plan/login",headers=headers,json={}).status_code,403)
                    headers["X-Meeting-Key"] = self.plan.key
                    self.assertEqual(c.post("/plan/login",headers=headers|{"Origin":"https://unknown.invalid"},
                                            json={}).status_code,403)
                    cb = self.start()
                    self.assertEqual(c.get("/auth/callback",params=cb).status_code,200)
                    result = c.post("/plan/state",headers=headers,json={})
                    self.assertNotIn("private-",result.text)
                    payload = dict(prompt="only me",model="test",ticket=result.json()["ticket"])
                    self.assertEqual(c.post("/plan/ask",headers=headers,json=payload).status_code,400)
                    self.assertEqual(self.plan.sent,0)
                    res = c.post("/plan/ask",headers=headers,json=payload|{"confirmed":True})
                    self.assertEqual(json.loads(res.text.splitlines()[0])["delta"],"수요일")
                    self.assertEqual(self.plan.sent,1)
            finally:
                server.shutdown()

    def test_fixture_scoring(self):
        (self.home/"sample.wav").write_bytes(b"test")
        result = score([{"file":"sample.wav","facts":["12 월","목요일"]}],lambda b:"12월, 목요일",self.home)
        self.assertEqual(result["all_facts_present"],1)
        self.assertNotIn("목요일",str(result))

    def ask(self):
        return list(self.plan.ask("test", "미리보기", self.plan.session["ticket"]))

    def inferences(self):
        return [r for r in self.calls if str(r.url) == API + "/responses"]

    def test_pkce_binding_expiry_and_reauthorization_without_cid(self):
        cb = self.start()
        first = self.auth
        self.plan.callback(cb)
        form = parse_qs(self.calls[0].content.decode())
        verifier = form["code_verifier"][0]
        self.assertRegex(verifier, r"^[a-zA-Z0-9._~-]{43,128}$")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        self.assertEqual(challenge.decode().rstrip("="), first["code_challenge"][0])
        self.assertEqual(form["redirect_uri"], first["redirect_uri"])
        self.assertEqual(form["resource"], [API])
        self.plan.logout()
        cb = self.start("issued")
        cb.pop("client_id")
        for key in ("state", "nonce", "code_challenge"):
            self.assertNotEqual(first[key], self.auth[key])
        self.assertEqual(first["ext_agent_host_id"], self.auth["ext_agent_host_id"])
        self.plan.callback(cb)
        self.plan.logout()
        cb = self.start("issued")
        self.plan.pending = (*self.plan.pending[:-1], 0)
        with self.assertRaisesRegex(Problem, "state"):
            self.plan.callback(cb)
        self.assertIsNone(self.plan.pending)
        self.assertFalse(self.inferences())

    def test_identity_only_keeps_registration_without_plan_access(self):
        self.scope = "openid email"
        with self.assertRaisesRegex(Problem, "scope"):
            self.plan.callback(self.start() | {"scope": SCOPES})
        state = self.plan.execute("state", {})
        self.assertEqual(state["active"], self.cid)
        self.assertIn(self.cid, state["accounts"])
        self.assertNotIn("ticket", state)
        self.assertFalse(state["models"])
        self.assertFalse(self.inferences())
        self.assertFalse(any(str(r.url) == API + "/models" for r in self.calls))
        consent = self.plan.execute("consent", {})
        params = parse_qs(urlsplit(consent["url"]).query)
        self.assertEqual(params["client_id"], [self.cid])
        self.assertEqual(params["prompt"], ["consent"])
        self.assertEqual(params["scope"], [SCOPES])

    def test_refresh_rotates_and_rechecks_model_with_new_token(self):
        self.plan.callback(self.start())
        self.catalog = [{"slug":"new", "visibility":"list", "display_name":"다른 모델"}]
        self.plan.session["expires"] = 0
        with self.assertRaisesRegex(Problem, "models"):
            self.ask()
        self.assertEqual(self.plan.models, {"new":"다른 모델"})
        self.assertEqual(self.calls[-1].headers["Authorization"], "Bearer refreshed")
        self.assertFalse(self.inferences())
        self.plan.logout()
        self.assertIn(b"token=rotated", self.calls[-1].content)

    def test_terminal_refresh_failure_drops_credentials(self):
        self.plan.callback(self.start())
        self.plan.session["expires"] = 0
        self.override[TOKEN] = lambda _: httpx.Response(400, json={"error":"invalid_grant"})
        with self.assertRaisesRegex(Problem, "expired"):
            self.ask()
        self.assertIsNone(self.plan.session)
        self.assertFalse(self.plan.models)
        self.assertIn(self.cid, self.plan.state()["accounts"])
        self.assertFalse(self.inferences())

    def test_refresh_requires_valid_lifetime_and_rotated_token(self):
        for extra in ({"expires_in":3600}, {"expires_in":0, "refresh_token":"new"},
                      {"expires_in":3600, "refresh_token":"new", "scope":"openid"}):
            with self.subTest(fields=list(extra)):
                self.override.pop(TOKEN, None)
                self.plan.callback(self.start())
                self.plan.session["expires"] = 0
                self.override[TOKEN] = lambda _: httpx.Response(200, json={
                    "access_token":"next", "token_type":"Bearer", **extra})
                with self.assertRaises(Problem):
                    self.ask()
                self.assertNotIn("ticket", self.plan.execute("state", {}))
                self.assertFalse(self.inferences())
            self.plan.logout()

    def test_http_errors_pause_inference_and_never_retry(self):
        for status, error in [(401,"unauthorized"), (403,"forbidden"), (429,"limit")]:
            with self.subTest(status=status):
                self.plan.callback(self.start())
                ticket = self.plan.session["ticket"]
                self.override[API + "/responses"] = lambda _: httpx.Response(
                    status, json={"detail":"private-access"})
                self.calls.clear()
                with self.assertRaisesRegex(Problem, "^"+error+"$"):
                    self.ask()
                with self.assertRaises(Problem):
                    list(self.plan.ask("test","미리보기",ticket))
                state = self.plan.execute("state", {})
                self.assertNotIn("ticket", state)
                self.assertNotIn("private-", json.dumps(state))
                if status == 429:
                    self.plan.execute("resume", {})
                    self.assertIn("ticket", self.plan.execute("state", {}))
                self.assertEqual(len(self.inferences()), 1)
            self.plan.logout()

    def test_stream_errors_and_interruption_after_delta(self):
        for ending, error in [
            ('{"type":"response.failed","response":{"error":{"code":"subscription_sharing_usage_limit_exceeded"}}}', "limit"),
            ('{"type":"error","code":"subscription_sharing_usage_unavailable"}', "unavailable"),
            ('{"type":"response.incomplete"}', "incomplete"),
            ('[DONE]', "incomplete"), ('{', "incomplete"), (None, "network")
        ]:
            with self.subTest(error=error):
                self.plan.callback(self.start())
                ticket = self.plan.session["ticket"]
                self.calls.clear()

                def parts():
                    yield b'data: {"type":"response.output_text.delta","delta":"part"}\n\n'
                    if ending is None:
                        raise httpx.ReadTimeout("private-access")
                    yield ("data: " + ending + "\n\n").encode()

                self.override[API + "/responses"] = lambda _: httpx.Response(200, content=parts())
                stream = self.plan.ask("test","질문",ticket)
                self.assertEqual(next(stream), {"delta":"part"})
                with self.assertRaisesRegex(Problem, "^"+error+"$"):
                    next(stream)
                with self.assertRaises(Problem):
                    list(self.plan.ask("test","질문",ticket))
                self.assertEqual(len(self.inferences()), 1)
                if error in ("network", "unavailable"):
                    self.assertIsNotNone(self.plan.session)
            self.plan.logout()

    def test_no_retry_even_for_revocation_5xx(self):
        self.plan.callback(self.start())
        self.override[ISSUER + "/revoke"] = lambda _: httpx.Response(503)
        self.calls.clear()
        self.assertEqual(self.plan.logout(), {"warning":"revoke"})
        self.assertEqual(len(self.calls), 2)  # discovery + one POST
        self.assertIsNone(self.plan.session)

    def test_accounts_share_neither_ticket_catalog_nor_usage(self):
        self.plan.callback(self.start())
        self.ask()
        old = self.plan.session["ticket"]
        self.plan.logout()
        self.cid = "second"
        self.claims = {"sub":"another-user"}
        self.catalog = [{"slug":"second-model","visibility":"list"}]
        self.plan.callback(self.start())
        self.assertEqual(self.plan.state()["requests"], 0)
        self.assertEqual(self.plan.models, {"second-model":"second-model"})
        with self.assertRaises(Problem):
            list(self.plan.ask("second-model","old",old))
        with self.assertRaises(Problem):
            self.ask()
        self.assertEqual(len(self.inferences()), 1)

    def test_concurrent_ask_logout_and_cancel(self):
        self.plan.callback(self.start())
        opened, closed = threading.Event(), threading.Event()

        class SlowStream(httpx.SyncByteStream):
            def __iter__(self):
                yield b'data: {"type":"response.output_text.delta","delta":"part"}\n\n'
                opened.set()
                closed.wait(3)
                yield b'data: {"type":"response.output_text.delta","delta":"late"}\n\n'

            def close(self):
                closed.set()

        self.override[API + "/responses"] = lambda _: httpx.Response(200, stream=SlowStream())
        with make_server(0) as server, ThreadPoolExecutor(2) as pool:
            server.plan = self.plan
            threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
            self.addCleanup(server.shutdown)
            origin = "http://" + server.host
            headers = {"Origin":origin, "X-Local-Meeting":"1", "X-Meeting-Key":self.plan.key}
            with httpx.Client(base_url=origin, headers=headers, trust_env=False) as c:
                ticket = self.plan.session["ticket"]
                payload = dict(prompt="질문", model="test", ticket=ticket, confirmed=True)
                future = pool.submit(c.post, "/plan/ask", json=payload)
                try:
                    self.assertTrue(opened.wait(2))
                    self.assertEqual(c.post("/plan/ask", json=payload).status_code, 409)
                    self.assertEqual(c.post("/plan/logout", json={}).status_code, 409)
                    c.post("/plan/cancel", json={"ticket":"stale"})
                    self.assertFalse(closed.is_set())
                    self.assertEqual(c.post("/plan/cancel", json={"ticket":ticket}).status_code, 200)
                    self.assertTrue(closed.wait(1))
                finally:
                    closed.set()
                lines = [json.loads(line) for line in future.result().text.splitlines()]
                self.assertEqual(lines, [{"delta":"part"}, {"error":"cancelled"}])
                c.post("/plan/ask", json=payload)
                self.assertEqual(len(self.inferences()), 1)

    def test_no_cookie_carryover_after_logout(self):
        self.override[API + "/models"] = lambda _: httpx.Response(
            200, json={"models":self.catalog}, headers={"set-cookie":"marker=one; Path=/; Secure"})
        self.plan.callback(self.start())
        self.plan.logout()
        self.cid = "second"
        self.calls.clear()
        self.plan.callback(self.start())
        self.assertFalse(any("cookie" in r.headers for r in self.calls))

    def test_refresh_identity_must_match_and_token_must_rotate(self):
        for wrong_identity in (True, False):
            with self.subTest(wrong_identity=wrong_identity):
                self.override.pop(TOKEN, None)
                self.plan.callback(self.start())
                self.plan.session["expires"] = 0
                now = int(time.time())
                claims = dict(iss=ISSUER, sub="another" if wrong_identity else "test-user",
                              aud=self.cid, iat=now, exp=now+3600)
                token = jwt.encode(claims, self.signer, algorithm="RS256", headers={"kid":"demo"})
                self.override[TOKEN] = lambda _: httpx.Response(200, json={
                    "access_token":"next", "token_type":"Bearer", "id_token":token, "expires_in":3600,
                    "refresh_token":"new" if wrong_identity else "private-refresh"})
                with self.assertRaisesRegex(Problem, "expired"):
                    self.ask()
                self.assertIsNone(self.plan.session)
                self.assertFalse(self.inferences())
            self.plan.logout()

    def test_cancel_before_dispatch_and_while_refreshing(self):
        self.plan.callback(self.start())
        ticket = self.plan.session["ticket"]
        self.plan.cancel(ticket)
        with self.assertRaises(Problem):
            list(self.plan.ask("test","질문",ticket))
        self.plan.session["expires"] = 0
        ticket = self.plan.session["ticket"]
        started, release = threading.Event(), threading.Event()

        def refresh(request):
            started.set()
            release.wait(3)
            return httpx.Response(200, json={"access_token":"next", "token_type":"Bearer",
                                            "refresh_token":"new", "expires_in":3600})

        self.override[TOKEN] = refresh
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.ask)
            try:
                self.assertTrue(started.wait(2))
                self.plan.cancel(ticket)
            finally:
                release.set()
            with self.assertRaisesRegex(Problem, "cancelled"):
                future.result()
        self.assertFalse(self.inferences())

    def test_transient_refresh_error_preserves_session_without_resend(self):
        self.plan.callback(self.start())
        self.plan.session["expires"] = 0
        ticket = self.plan.session["ticket"]
        self.calls.clear()
        self.override[TOKEN] = lambda _: httpx.Response(503, json={"detail":"private-refresh"})
        with self.assertRaisesRegex(Problem, "^unavailable$"):
            self.ask()
        self.assertIsNotNone(self.plan.session)
        with self.assertRaises(Problem):
            list(self.plan.ask("test","질문",ticket))
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.inferences())

    def test_model_failure_after_refresh_cannot_reuse_stale_list(self):
        self.plan.callback(self.start())
        self.plan.session["expires"] = 0
        self.override[API + "/models"] = lambda _: httpx.Response(503)
        with self.assertRaisesRegex(Problem, "unavailable"):
            self.ask()
        self.assertFalse(self.plan.models)
        self.assertNotIn("ticket", self.plan.execute("state", {}))
        self.override.clear()
        self.plan.execute("resume", {})
        self.assertEqual(self.calls[-1].headers["Authorization"], "Bearer refreshed")
        self.assertIn("ticket", self.plan.execute("state", {}))
        self.assertFalse(self.inferences())

    def test_stream_multiline_and_early_eof(self):
        self.plan.callback(self.start())
        self.override[API + "/responses"] = lambda _: httpx.Response(
            200, text=': comment\r\nevent: delta\r\ndata: {"type":"response.output_text.delta",\r\n'
                      'data: "delta":"첫 부분"}\r\n\r\n')
        stream = self.plan.ask("test", "질문", self.plan.session["ticket"])
        self.assertEqual(next(stream), {"delta":"첫 부분"})
        with self.assertRaisesRegex(Problem, "incomplete"):
            next(stream)
        self.assertEqual(len(self.inferences()), 1)

    def test_revocation_cannot_leave_issuer(self):
        self.plan.callback(self.start())
        self.calls.clear()
        self.override[ISSUER + "/.well-known/openid-configuration"] = lambda _: httpx.Response(
            200, json={"issuer":ISSUER, "revocation_endpoint":"https://example.invalid/logout"})
        self.assertEqual(self.plan.logout(), {"warning":"revoke"})
        self.assertEqual(len(self.calls), 1)
        self.assertIsNone(self.plan.session)
        self.assertFalse(self.plan.models)

    def test_no_inference_if_token_expires_during_model_lookup(self):
        from unittest.mock import patch

        self.plan.callback(self.start())
        self.plan.session["expires"] = 0
        clock = 100

        def slow_catalog(request):
            nonlocal clock
            clock += 3601
            return httpx.Response(200, json={"models":self.catalog})

        self.override[API + "/models"] = slow_catalog
        with patch("chatgpt.time.monotonic", side_effect=lambda:clock):
            with self.assertRaisesRegex(Problem, "expired"):
                self.ask()
        self.assertFalse(self.inferences())

    def test_missing_grant_cannot_be_overridden_by_callback_scope(self):
        self.scope = None
        with self.assertRaisesRegex(Problem, "scope"):
            self.plan.callback(self.start() | {"scope":SCOPES})
        self.assertNotIn("ticket", self.plan.execute("state", {}))
        self.assertFalse(self.inferences())

    def test_nonce_and_identity_checked_before_registry_write(self):
        self.claims = {"azp":"different"}
        with self.assertRaisesRegex(Problem, "identity"):
            self.plan.callback(self.start())
        self.assertFalse(self.plan.state()["accounts"])
        self.assertFalse(self.plan.state()["active"])
        self.assertFalse(self.inferences())
