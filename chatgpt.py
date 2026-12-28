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


# Keep provider diagnostics out of exceptions rendered by the loopback handler.
TERMINAL_REFRESH = {"invalid_grant", "invalid_refresh_token", "token_expired",
                    "refresh_token_expired", "refresh_token_invalidated", "refresh_token_reused"}
ERRORS = {
    "subscription_sharing_usage_limit_exceeded": "limit",
    "subscription_sharing_usage_unavailable": "unavailable",
    "subscription_sharing_user_unavailable": "unavailable",
    "subscription_sharing_user_not_eligible": "forbidden",
    "subscription_sharing_invalid_user": "unauthorized",
    "subscription_sharing_unsupported_capability": "unsupported",
    "subscription_sharing_route_not_supported": "forbidden",
    "chatpass_v2_scope_not_authorized": "forbidden",
    "chatpass_v2_invalid_authorization_context": "forbidden",
    "invalid_client": "client",
}


def failure(data, status=None, refreshing=False):
    error = data.get("error", data) if isinstance(data, dict) else {}
    code = error.get("code") if isinstance(error, dict) else error
    if refreshing and isinstance(code, str) and code in TERMINAL_REFRESH:
        return Problem("expired")
    default = {401:"unauthorized", 403:"forbidden", 429:"limit", 503:"unavailable"}
    reason = default.get(status, "provider")
    if isinstance(code, str):
        reason = ERRORS.get(code, reason)
    return Problem(reason)


def check(response, refreshing=False):
    if response.status_code != 200:
        try:
            response.read()  # HTTP failures can precede the SSE stream.
            data = response.json()
        except (ValueError, httpx.HTTPError):
            data = {}
        raise failure(data, response.status_code, refreshing)
    return response


def events(response):
    # Preserve SSE event boundaries, including comments and multi-line data.
    parts = []
    for line in response.iter_lines():
        if line.startswith("data:"):
            parts.append(line[5:].lstrip(" "))
        elif not line and parts:
            raw = "\n".join(parts)
            parts.clear()
            if raw == "[DONE]":
                break
            try:
                event = json.loads(raw)
            except ValueError:
                raise Problem("incomplete") from None
            if not isinstance(event, dict):
                raise Problem("incomplete")
            yield event
    raise Problem("incomplete")


def same_secret(value, expected):
    return isinstance(value, str) and value.isascii() and secrets.compare_digest(value, expected)


class Plan:
    def __init__(self, host, directory=None, client=None):
        self.redirect = "http://" + host + "/auth/callback"
        self.client = client or httpx.Client(timeout=25, trust_env=False, follow_redirects=False)
        self.key = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        # The server serializes account operations; cancellation must bypass that lock.
        self.guard = threading.Lock()
        self.attempt = None
        self.active = self.session = self.pending = self.blocked = None
        self.refresh_token = None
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
        return {"active": self.active, "blocked": self.blocked, "pending": self.pending is not None,
                "accounts": {cid: row["label"] for cid, row in self.registry["accounts"].items()},
                "models": self.models, "requests": self.sent}

    def start(self, account, consent=False):
        if consent and (not self.active or self.blocked != "scope" or account != self.active):
            raise Problem("permission")
        if self.active and not consent:
            raise Problem("sign_out_first")
        if account and account not in self.registry["accounts"]:
            raise Problem("account")
        # The direct OAuth flow uses bearer credentials, never cookies from
        # a previous registration (including failed callbacks).
        self.client.cookies.clear()
        verifier = secrets.token_urlsafe(48)
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.pending = (state, nonce, verifier, account, self.redirect, time.monotonic()+300)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        params = dict(client_id=account or REGISTER, response_type="code", redirect_uri=self.redirect,
                      scope=SCOPES, resource=API, state=state, nonce=nonce,
                      ext_agent_host_id=self.registry["host"], code_challenge_method="S256",
                      code_challenge=challenge)
        if consent:
            params["prompt"] = "consent"
        if not account:
            params["agent_name_hint"] = "OpenMeeting AI"
        return {"url": AUTH + "?" + urlencode(params)}

    def verify(self, token, cid, nonce=None):
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise Problem("identity")
        keys = check(self.client.get(ISSUER + "/.well-known/jwks.json")).json()["keys"]
        matches = [k for k in keys if k.get("kid") == header["kid"] and k.get("kty") == "RSA"
                   and k.get("use", "sig") == "sig" and k.get("alg","RS256") == "RS256"]
        if len(matches) != 1:
            raise Problem("identity")
        required = ["exp", "iat", "sub"] + (["nonce"] if nonce is not None else [])
        claims = jwt.decode(token, jwt.PyJWK.from_dict(matches[0]).key, algorithms=["RS256"],
                            issuer=ISSUER, audience=cid, options={"require": required})
        if nonce is not None and not same_secret(claims["nonce"], nonce):
            raise Problem("identity")
        if not claims["sub"] or claims.get("azp", cid) != cid:
            raise Problem("identity")
        return claims["sub"]

    def exchange(self, cid, **form):
        response = self.client.post(TOKEN, data=dict(client_id=cid, resource=API, **form))
        try:
            data = check(response, form["grant_type"] == "refresh_token").json()
        except ValueError:
            raise Problem("expired") from None
        if not isinstance(data, dict):
            raise Problem("expired")
        return data, time.monotonic()

    def install(self, data, received, previous=None):
        # A successful grant consumes the old refresh token, even if the new
        # response is unusable. Never fall back to the old credential pair.
        self.models = {}
        self.session = None
        refresh = data.get("refresh_token")
        self.refresh_token = refresh if isinstance(refresh, str) and refresh.strip() else None
        scope = data.get("scope", previous["scope"] if previous else "")
        if not isinstance(scope, str) or not PLAN.issubset(scope.split()):
            raise Problem("scope")
        access, lifetime = data.get("access_token"), data.get("expires_in")
        if (not isinstance(access, str) or not access.strip() or not self.refresh_token
                or str(data.get("token_type")).lower() != "bearer"
                or type(lifetime) is not int or lifetime <= 0):
            raise Problem("expired")
        self.session = dict(id=self.active, access=access, scope=scope,
                            expires=received+lifetime, ticket=secrets.token_urlsafe(24))
        self.load_models()

    def load_models(self):
        self.blocked = "models"
        self.models = {}
        try:
            response = self.client.get(API + "/models",
                                       headers={"Authorization":"Bearer " + self.session["access"]})
            rows = check(response).json()["models"]
            catalog = {m["slug"]: m.get("display_name") or m["slug"] for m in rows
                       if m.get("visibility") == "list" and isinstance(m.get("slug"), str) and m["slug"]}
        except httpx.HTTPError:
            raise Problem("network") from None
        except (ValueError, KeyError, TypeError, AttributeError):
            raise Problem("models") from None
        if time.monotonic() >= self.session["expires"]:
            # Keep the rotated refresh token for a subsequent user action.
            raise Problem("models")
        if not catalog:
            raise Problem("models")
        self.models = catalog
        self.blocked = None

    def callback(self, params):
        if not self.pending:
            raise Problem("state")
        state, nonce, verifier, account, redirect, deadline = self.pending
        if time.monotonic() >= deadline:
            self.pending = None
            raise Problem("state")
        if not same_secret(params.get("state"), state):
            raise Problem("state")
        self.pending = None
        if "error" in params or not params.get("code"):
            raise Problem("denied")
        cid = params.get("client_id", account)
        if not cid or cid == REGISTER or (account and cid != account):
            raise Problem("account")
        data, received = self.exchange(cid, grant_type="authorization_code", code=params["code"],
                             code_verifier=verifier, redirect_uri=redirect)
        subject = self.verify(data["id_token"], cid, nonce)
        accounts = self.registry["accounts"]
        if cid in accounts and accounts[cid]["sub"] != subject:
            raise Problem("account")
        if cid not in accounts:
            accounts[cid] = {"sub": subject, "label": f"ChatGPT {len(accounts)+1} · {cid[-8:]}"}
            self.save()
        self.active = cid
        self.sent = 0
        try:
            self.install(data, received)
        except Problem as exc:
            self.pause(exc)
            raise

    def refresh(self):
        s = self.session
        if time.monotonic() < s["expires"] - 60:
            return False
        data, received = self.exchange(s["id"], grant_type="refresh_token", refresh_token=self.refresh_token)
        if data.get("refresh_token") == self.refresh_token:
            raise Problem("expired")
        if "id_token" in data:
            try:
                subject = self.verify(data["id_token"], s["id"])
                if subject != self.registry["accounts"][s["id"]]["sub"]:
                    raise Problem("account")
            except (Problem, jwt.PyJWTError, ValueError, KeyError, httpx.HTTPError):
                raise Problem("expired") from None
        self.install(data, received, s)
        return True

    def pause(self, error):
        code = str(error)
        if code == "expired":
            self.active = self.session = self.refresh_token = None
            self.client.cookies.clear()
            self.sent = 0
            self.models = {}
        if code in ("expired", "scope", "unauthorized", "forbidden", "limit", "client"):
            self.blocked = code

    def cancel(self, ticket):
        with self.guard:
            attempt = self.attempt
            if attempt and same_secret(ticket, attempt["ticket"]):
                attempt["stop"].set()
                response = attempt["response"]
            elif self.session and same_secret(ticket, self.session["ticket"]):
                # Cancellation can reach the loopback listener before /ask.
                self.session["ticket"] = secrets.token_urlsafe(24)
                return {}
            else:
                raise Problem("permission")
        if response is not None:
            response.close()
        return {}

    def ask(self, model, prompt, ticket):
        with self.guard:
            s = self.session
            if (not s or self.blocked or self.attempt or model not in self.models
                    or not same_secret(ticket, s["ticket"])):
                raise Problem("permission")
            if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode()) > 6000:
                raise Problem("prompt")
            s["ticket"] = secrets.token_urlsafe(24)
            self.attempt = attempt = dict(ticket=ticket, stop=threading.Event(), response=None)
        try:
            self.refresh()
            if attempt["stop"].is_set():
                raise Problem("cancelled")
            if model not in self.models:
                raise Problem("models")
            yield from self.stream(model, prompt, attempt)
        except Problem as exc:
            self.pause(exc)
            raise
        except (httpx.HTTPError, httpx.StreamError):
            raise Problem("cancelled" if attempt["stop"].is_set() else "network") from None
        finally:
            with self.guard:
                self.attempt = None

    def stream(self, model, prompt, attempt):
        body = {"model":model, "input":[{"role":"user","content":prompt}], "store":False, "stream":True}
        self.sent += 1
        with self.client.stream("POST", API + "/responses", json=body,
                                headers={"Authorization":"Bearer " + self.session["access"]}) as response:
            with self.guard:
                attempt["response"] = response
                if attempt["stop"].is_set():
                    raise Problem("cancelled")
            check(response)
            for event in events(response):
                if attempt["stop"].is_set():
                    raise Problem("cancelled")
                kind = event.get("type")
                if kind == "response.output_text.delta":
                    if not isinstance(event.get("delta"), str):
                        raise Problem("incomplete")
                    yield {"delta":event["delta"]}
                elif kind == "response.completed":
                    result = event.get("response")
                    if not isinstance(result, dict) or result.get("status", "completed") != "completed":
                        raise Problem("incomplete")
                    usage = result.get("usage") or {}
                    yield {"done":True, "input":usage.get("input_tokens"), "output":usage.get("output_tokens")}
                    return
                elif kind == "response.incomplete":
                    raise Problem("incomplete")
                elif kind in ("response.failed", "error"):
                    raise failure(event.get("response", event))

    def logout(self):
        cid, token = self.active, self.refresh_token
        self.active = self.refresh_token = self.session = self.pending = self.blocked = None
        self.models = {}
        self.sent = 0
        try:
            if not token:
                return {}
            info = check(self.client.get(ISSUER + "/.well-known/openid-configuration", timeout=5)).json()
            endpoint = info["revocation_endpoint"]
            parsed = urlsplit(endpoint)
            if parsed.scheme != "https" or parsed.netloc != "auth.openai.com" or info["issuer"] != ISSUER:
                raise Problem("provider")
            res = self.client.post(endpoint, data=dict(token=token, token_type_hint="refresh_token",
                                                       client_id=cid), timeout=5)
            if res.status_code == 200:
                return {}
        except (Problem, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            pass
        finally:
            self.client.cookies.clear()
        return {"warning":"revoke"}

    def execute(self, command, payload):
        if command == "state":
            values = self.state()
            if self.session and not self.blocked:
                values["ticket"] = self.session["ticket"]
            return values
        if command == "login":
            return self.start(payload.get("account",""))
        if command == "consent":
            return self.start(self.active, consent=True)
        if command == "resume" and self.session and self.blocked in ("limit", "models"):
            try:
                if not self.refresh():
                    self.load_models()
            except Problem as exc:
                self.pause(exc)
                raise
            return {}
        if command == "logout":
            return self.logout()
        raise Problem("command")
