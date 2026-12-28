import json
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
        if url == TOKEN:
            grant = parse_qs(request.content.decode())
            self.assertEqual(grant["client_id"],["issued"])
            if "refresh_token" in grant:
                self.assertEqual(grant["refresh_token"],["private-refresh"])
                return httpx.Response(200,json={"access_token":"refreshed","refresh_token":"rotated",
                    "expires_in":3600,"token_type":"Bearer"})
            self.assertIn("code_verifier",grant)
            self.assertNotIn("client_secret",grant)
            now = int(time.time())
            claims = dict(iss=ISSUER, sub="test-user", aud="issued", iat=now, exp=now+3600,
                          nonce=self.auth["nonce"][0]) | self.claims
            token = jwt.encode(claims,self.signer,algorithm="RS256",headers={"kid":"demo"})
            return httpx.Response(200,json={"id_token":token,"scope":self.scope,"token_type":"Bearer",
                 "access_token":"private-access","refresh_token":"private-refresh","expires_in":3600})
        if url == ISSUER + "/.well-known/jwks.json":
            return httpx.Response(200,json={"keys":[self.public]})
        if url == API + "/models":
            return httpx.Response(200,json={"models":[{"slug":"test","visibility":"list"},
                                                     {"slug":"other","visibility":"hidden"}]})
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
        return dict(code="example",client_id="issued",state=self.auth["state"][0])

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
