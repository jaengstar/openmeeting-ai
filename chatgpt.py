"""Optional single-user ChatGPT plan client. Keep all tokens in this process."""
import base64
import hashlib
import json
import secrets
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
import jwt

ISSUER = "https://auth.openai.com"
AUTH = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
API = "https://api.openai.com/v1"
REGISTER = "dynamic_agent_client"
PLAN = {"resource.invoke", "chatgpt.tokens.use.direct"}
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"


class Problem(Exception):
    """Only stable codes from this module may reach the UI."""


def check(response):
    if response.status_code == 429:
        raise Problem("limit")
    if response.status_code in (401, 403):
        raise Problem("permission")
    if response.status_code != 200:
        raise Problem("provider")
    return response


class Plan:
    def __init__(self, host, directory=None, client=None):
        self.redirect = "http://" + host + "/auth/callback"
        self.client = client or httpx.Client(timeout=25, trust_env=False, follow_redirects=False)
        self.key = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.session = self.pending = None
        self.models = {}
        self.sent = 0
        path = directory or Path.home() / ".openmeeting-ai"
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file = path / "registrations.json"
        if self.file.exists():
            self.registry = json.loads(self.file.read_text(encoding="utf-8"))
        else:
            self.registry = {"host": uuid.uuid4().urn, "accounts": {}}
            self.save()

    def save(self):
        tmp = self.file.with_suffix("." + secrets.token_hex(8))
        with tmp.open("x", encoding="utf-8") as f:
            tmp.chmod(0o600)
            json.dump(self.registry, f)
        tmp.replace(self.file)

    def state(self):
        return {"active": self.session["id"] if self.session else None,
                "accounts": {cid: row["label"] for cid, row in self.registry["accounts"].items()},
                "models": self.models, "requests": self.sent}

    def start(self, account):
        if self.session:
            raise Problem("sign_out_first")
        if account and account not in self.registry["accounts"]:
            raise Problem("account")
        verifier = secrets.token_urlsafe(48)
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.pending = (state, nonce, verifier, account, time.monotonic()+300)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        params = dict(client_id=account or REGISTER, response_type="code", redirect_uri=self.redirect,
                      scope=SCOPES, resource=API, state=state, nonce=nonce,
                      ext_agent_host_id=self.registry["host"], code_challenge_method="S256",
                      code_challenge=challenge)
        if not account:
            params["agent_name_hint"] = "OpenMeeting AI"
        return {"url": AUTH + "?" + urlencode(params)}

    def verify(self, token, cid, nonce):
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise Problem("identity")
        keys = check(self.client.get(ISSUER + "/.well-known/jwks.json")).json()["keys"]
        matches = [k for k in keys if k.get("kid") == header["kid"] and k.get("kty") == "RSA"
                   and k.get("use", "sig") == "sig" and k.get("alg","RS256") == "RS256"]
        if len(matches) != 1:
            raise Problem("identity")
        claims = jwt.decode(token, jwt.PyJWK.from_dict(matches[0]).key, algorithms=["RS256"],
                            issuer=ISSUER, audience=cid, options={"require": ["exp","iat","sub","nonce"]})
        if claims["nonce"] != nonce or not claims["sub"] or claims.get("azp",cid) != cid:
            raise Problem("identity")
        return claims["sub"]

    def exchange(self, cid, **data):
        response = self.client.post(TOKEN, data=dict(client_id=cid, resource=API, **data))
        if response.status_code == 400:
            raise Problem("permission")
        data = check(response).json()
        if data.get("token_type","").lower() != "bearer" or not data.get("access_token"):
            raise Problem("permission")
        if data.get("scope") is not None and not PLAN.issubset(data["scope"].split()):
            raise Problem("scope")
        return data

    def callback(self, params):
        if not self.pending:
            raise Problem("state")
        state, nonce, verifier, account, deadline = self.pending
        if not secrets.compare_digest(params.get("state",""), state) or time.monotonic() > deadline:
            raise Problem("state")
        self.pending = None
        if "error" in params or not params.get("code"):
            raise Problem("denied")
        cid = params.get("client_id", account)
        if not cid or cid == REGISTER or (account and cid != account):
            raise Problem("account")
        data = self.exchange(cid, grant_type="authorization_code", code=params["code"],
                             code_verifier=verifier, redirect_uri=self.redirect)
        if not data.get("scope") or not data.get("refresh_token"):
            raise Problem("scope")
        subject = self.verify(data["id_token"], cid, nonce)
        accounts = self.registry["accounts"]
        if cid in accounts and accounts[cid]["sub"] != subject:
            raise Problem("account")
        models = check(self.client.get(API + "/models",
                       headers={"Authorization": "Bearer " + data["access_token"]})).json()
        catalog = {m["slug"]: m.get("display_name") or m["slug"]
                   for m in models["models"] if m.get("visibility") == "list"}
        if not catalog:
            raise Problem("models")
        accounts[cid] = {"sub": subject, "label": "ChatGPT · " + cid[-8:]}
        self.save()
        self.models = catalog
        self.session = dict(id=cid, access=data["access_token"], refresh=data["refresh_token"],
                            expires=time.monotonic()+int(data["expires_in"]), ticket=secrets.token_urlsafe(24))

    def refresh(self):
        s = self.session
        if time.monotonic() < s["expires"]-60:
            return
        data = self.exchange(s["id"], grant_type="refresh_token", refresh_token=s["refresh"])
        s.update(access=data["access_token"], refresh=data.get("refresh_token") or s["refresh"],
                 expires=time.monotonic()+int(data["expires_in"]))

    def ask(self, model, prompt, ticket):
        s = self.session
        if not s or model not in self.models or not secrets.compare_digest(s["ticket"], ticket):
            raise Problem("permission")
        if not isinstance(prompt,str) or not prompt.strip() or len(prompt.encode()) > 6000:
            raise Problem("prompt")
        # A ticket authorizes exactly one attempt, even if the network fails midway.
        s["ticket"] = secrets.token_urlsafe(24)
        self.refresh()
        body = {"model":model, "input":[{"role":"user","content":prompt}], "store":False, "stream":True}
        self.sent += 1
        with self.client.stream("POST", API + "/responses", json=body,
                                headers={"Authorization": "Bearer " + s["access"]}) as response:
            check(response)
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                line = line[5:].strip()
                if line == "[DONE]":
                    break
                event = json.loads(line)
                kind = event.get("type")
                if kind == "response.output_text.delta":
                    yield {"delta":event["delta"]}
                if kind == "response.completed":
                    usage = event["response"].get("usage") or {}
                    yield {"done":True, "input":usage.get("input_tokens"),"output":usage.get("output_tokens")}
                    return
                if kind in ("response.failed","response.incomplete","error"):
                    raise Problem("provider")
        raise Problem("incomplete")

    def logout(self):
        s, self.session, self.pending, self.models = self.session, None, None, {}
        if not s:
            return {}
        try:
            info = check(self.client.get(ISSUER + "/.well-known/openid-configuration")).json()
            endpoint = info["revocation_endpoint"]
            parsed = urlsplit(endpoint)
            if parsed.scheme != "https" or parsed.netloc != "auth.openai.com" or info["issuer"] != ISSUER:
                raise Problem("provider")
            for delay in (0, .5):
                time.sleep(delay)
                try:
                    res = self.client.post(endpoint, data=dict(token=s["refresh"],
                        token_type_hint="refresh_token",client_id=s["id"]),timeout=5)
                    if res.status_code == 200:
                        return {}
                    if res.status_code < 500:
                        break
                except httpx.HTTPError:
                    continue
        except Exception:
            pass
        return {"warning":"revoke"}

    def execute(self, command, payload):
        if command == "state":
            values = self.state()
            if self.session:
                values["ticket"] = self.session["ticket"]
            return values
        if command == "login":
            return self.start(payload.get("account",""))
        if command == "logout":
            return self.logout()
        raise Problem("command")
