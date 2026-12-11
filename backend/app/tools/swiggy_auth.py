"""Swiggy OAuth 2.1 + PKCE helper.

Implements the flow documented at
https://mcp.swiggy.com/builders/docs/start/authenticate/ — Dynamic Client
Registration, PKCE (S256), phone+OTP in-browser auth, code→token exchange,
and rotating refresh.

This module is import-safe. It does NOT touch the network on import. Call
``SwiggyAuth`` methods explicitly when ``mcp_mode == "live"``.

For the prototype:
    - Run ``python -m app.tools.swiggy_auth login`` once to do the browser
      flow and persist a token to ``.swiggy_token.json`` (gitignored).
    - The MCP client calls ``get_access_token()`` before every live request;
      it auto-refreshes ≤60s before expiry.

Token storage:
    Tokens are written to ``settings.swiggy_token_file`` (default
    ``.swiggy_token.json``). This file is in .gitignore. Never commit it.
    A production deployment would use a vault / secret manager instead.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

import httpx

from app.config import get_settings


# --------------------------------------------------------------------------
# PKCE
# --------------------------------------------------------------------------

def generate_pkce() -> Tuple[str, str]:
    """Return ``(verifier, challenge)`` per RFC 7636, method S256.

    The verifier is 43+ chars of base64url from 32 random bytes; the
    challenge is the SHA-256 hash of the verifier, base64url, no padding.
    """
    verifier = secrets.token_urlsafe(32)  # ~43 chars, urlsafe
    return generate_pkce_from_verifier(verifier)


# --------------------------------------------------------------------------
# Token record
# --------------------------------------------------------------------------

@dataclass
class TokenRecord:
    """Persisted OAuth tokens. The refresh token rotates on every refresh."""

    access_token: str
    refresh_token: str
    expires_at: float  # epoch seconds
    client_id: str

    def is_expired(self, skew: float = 60.0) -> bool:
        """True if the access token expires within ``skew`` seconds."""
        return time.time() + skew >= self.expires_at

    def to_dict(self) -> dict:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "client_id": self.client_id,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "TokenRecord":
        return cls(
            access_token=d["access_token"],
            refresh_token=d["refresh_token"],
            expires_at=float(d["expires_at"]),
            client_id=d.get("client_id", ""),
        )


# --------------------------------------------------------------------------
# Token store — single file, process-local
# --------------------------------------------------------------------------

class TokenStore:
    """File-backed token store. One JSON file, locked by atomic write."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = Path(path) if path else Path(get_settings().swiggy_token_file)

    def load(self) -> Optional[TokenRecord]:
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return TokenRecord.from_dict(data)
        except (json.JSONDecodeError, KeyError):
            return None

    def save(self, record: TokenRecord) -> None:
        """Atomic write: write to .tmp then rename."""
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def clear(self) -> None:
        if self.path.exists():
            self.path.unlink()


# --------------------------------------------------------------------------
# Auth client
# --------------------------------------------------------------------------

class AuthError(Exception):
    """Raised when the OAuth flow fails (network, bad code, revoked token)."""


class SwiggyAuth:
    """The OAuth 2.1 + PKCE flow against Swiggy's auth endpoints.

    Two public entry points:
        - ``register_client()`` — Dynamic Client Registration (RFC 7591).
          Usually called once; the client_id is then stored in .env.
        - ``login_interactive()`` — run the full browser flow once to get
          the first access + refresh token. Persists to TokenStore.
        - ``get_access_token()`` — called before every live MCP request.
          Auto-refreshes ≤60s before expiry.

    The MCP client uses only ``get_access_token``; the other two are for the
    one-time setup CLI (``python -m app.tools.swiggy_auth login``).
    """

    SCOPE = "mcp:tools"
    CODE_CHALLENGE_METHOD = "S256"

    def __init__(self) -> None:
        s = get_settings()
        self.base = s.swiggy_auth_base.rstrip("/")
        self.client_id = s.swiggy_client_id
        self.redirect_uri = s.swiggy_redirect_uri
        self.store = TokenStore()
        self._http = httpx.Client(timeout=30.0)

    # -- Dynamic Client Registration --------------------------------------

    def register_client(self, redirect_uri: Optional[str] = None) -> str:
        """POST /auth/register → returns a new client_id.

        Per RFC 7591. Swiggy's MCP-compatible clients call this transparently;
        we expose it for the one-time setup CLI.
        """
        redirect_uri = redirect_uri or self.redirect_uri
        resp = self._http.post(
            f"{self.base}/auth/register",
            json={
                "redirect_uris": [redirect_uri],
                "token_endpoint_auth_method": "none",  # public client (PKCE)
            },
        )
        if resp.status_code >= 400:
            raise AuthError(f"DCR failed: {resp.status_code} {resp.text}")
        body = resp.json()
        client_id = body.get("client_id")
        if not client_id:
            raise AuthError(f"DCR response missing client_id: {body}")
        return client_id

    # -- Authorize URL ----------------------------------------------------

    def authorize_url(self, verifier: str, state: str) -> Tuple[str, str]:
        """Build the /auth/authorize URL with PKCE.

        Returns ``(url, challenge)``. The user opens ``url`` in a browser,
        authenticates with phone+OTP, and Swiggy redirects to
        ``redirect_uri?code=...&state=...``.
        """
        _, challenge = generate_pkce_from_verifier(verifier)
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "code_challenge": challenge,
            "code_challenge_method": self.CODE_CHALLENGE_METHOD,
            "state": state,
            "scope": self.SCOPE,
        }
        url = f"{self.base}/auth/authorize?{urllib.parse.urlencode(params)}"
        return url, challenge

    # -- Code → token exchange -------------------------------------------

    def exchange_code(self, code: str, verifier: str) -> TokenRecord:
        """POST /auth/token with the authorization code + PKCE verifier."""
        resp = self._http.post(
            f"{self.base}/auth/token",
            json={
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": self.redirect_uri,
                "client_id": self.client_id,
            },
        )
        if resp.status_code >= 400:
            raise AuthError(f"token exchange failed: {resp.status_code} {resp.text}")
        return self._tokens_from_response(resp.json())

    # -- Refresh ----------------------------------------------------------

    def refresh(self, record: TokenRecord) -> TokenRecord:
        """POST /auth/token with grant_type=refresh_token.

        Swiggy rotates the refresh token on every refresh — the returned
        record has a NEW refresh_token. Persist it; discard the old one.
        """
        resp = self._http.post(
            f"{self.base}/auth/token",
            json={
                "grant_type": "refresh_token",
                "refresh_token": record.refresh_token,
                "client_id": record.client_id or self.client_id,
            },
        )
        if resp.status_code >= 400:
            # invalid_grant means the refresh token is dead — caller must re-auth
            body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            raise AuthError(
                f"refresh failed: {resp.status_code} {body.get('error', resp.text)}"
            )
        new = self._tokens_from_response(resp.json(), client_id=record.client_id)
        self.store.save(new)
        return new

    # -- The one call the MCP client makes --------------------------------

    def get_access_token(self) -> str:
        """Return a valid access token. Refreshes if expiring soon.

        Raises ``AuthError`` if there is no stored token at all (caller must
        run the interactive login first) or if refresh fails (caller must
        re-authenticate).
        """
        record = self.store.load()
        if record is None:
            raise AuthError(
                "No stored Swiggy token. Run `python -m app.tools.swiggy_auth login` "
                "first to do the one-time browser auth flow."
            )
        if record.is_expired(skew=60.0):
            record = self.refresh(record)  # raises AuthError on failure
        return record.access_token

    # -- internals --------------------------------------------------------

    def _tokens_from_response(self, body: dict, client_id: str = "") -> TokenRecord:
        """Parse a token endpoint response into a TokenRecord."""
        access = body.get("access_token")
        refresh = body.get("refresh_token")
        expires_in = body.get("expires_in", 432000)  # 5 days default
        if not access or not refresh:
            raise AuthError(f"token response missing fields: {body}")
        return TokenRecord(
            access_token=access,
            refresh_token=refresh,
            expires_at=time.time() + float(expires_in),
            client_id=client_id or self.client_id,
        )


# --------------------------------------------------------------------------
# PKCE helpers (kept at module level for testability)
# --------------------------------------------------------------------------

def generate_pkce_from_verifier(verifier: str) -> Tuple[str, str]:
    """Given a verifier, return ``(verifier, challenge)``. S256, base64url."""
    import base64

    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verifier, challenge


# --------------------------------------------------------------------------
# One-time setup CLI:   python -m app.tools.swiggy_auth <register|login|status|logout>
# --------------------------------------------------------------------------

def _cli_login(auth: "SwiggyAuth") -> None:
    """Browser login: starts a one-shot local server on the redirect URI,
    opens Swiggy's login page, receives ?code=..., exchanges it, saves tokens.

    Stop the FastAPI server first if it is using the same port as the
    redirect URI (default :8000); tokens are saved to a file, so the server
    can be started again afterwards.
    """
    import threading
    import webbrowser
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import parse_qs, urlparse

    if not auth.client_id:
        print("No SWIGGY_CLIENT_ID set — registering a client first...")
        auth.client_id = auth.register_client()
        print(f"  client_id = {auth.client_id}")
        print("  (add SWIGGY_CLIENT_ID to .env so the server can refresh tokens)")

    redirect = urlparse(auth.redirect_uri)
    host, port = redirect.hostname or "localhost", redirect.port or 80
    verifier, _ = generate_pkce()
    state = secrets.token_urlsafe(16)
    url, _ = auth.authorize_url(verifier, state)
    got: dict = {}
    done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = parse_qs(urlparse(self.path).query)
            if urlparse(self.path).path != redirect.path:
                self.send_response(404); self.end_headers(); return
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h3>Swiggy login complete. You can close this tab.</h3>".encode())
            done.set()

        def log_message(self, *a):  # silence request logs
            pass

    try:
        server = HTTPServer((host, port), Handler)
    except OSError as e:
        raise SystemExit(
            f"Can't listen on {host}:{port} ({e}). Stop the backend server (it uses this port) "
            "and try again, or set SWIGGY_REDIRECT_URI to a free port, e.g. "
            "http://localhost:8765/callback, and re-register (clear SWIGGY_CLIENT_ID)."
        )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("Opening your browser to log in with your Swiggy phone number + OTP...")
    print(f"If it doesn't open, paste this URL:\n{url}\n")
    webbrowser.open(url)
    if not done.wait(timeout=300):
        server.shutdown()
        raise SystemExit("Timed out waiting for the Swiggy redirect (5 min).")
    server.shutdown()
    if got.get("state") != state:
        raise SystemExit("State mismatch — aborting (possible CSRF).")
    if "code" not in got:
        raise SystemExit(f"Swiggy returned an error: {got}")
    record = auth.exchange_code(got["code"], verifier)
    record.client_id = auth.client_id
    auth.store.save(record)
    print(f"Logged in. Token saved to {auth.store.path}; valid ~{int((record.expires_at - time.time()) / 3600)} h.")
    print("Never commit that file. Next: python -m app.tools.live_probe")


def main(argv: Optional[list] = None) -> None:
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "help"
    auth = SwiggyAuth()
    if cmd == "register":
        cid = auth.register_client()
        print(f"client_id = {cid}\nAdd to .env:  SWIGGY_CLIENT_ID={cid}")
    elif cmd == "login":
        _cli_login(auth)
    elif cmd == "status":
        rec = auth.store.load()
        if rec is None:
            print("No stored token. Run: python -m app.tools.swiggy_auth login")
        else:
            hours = (rec.expires_at - time.time()) / 3600
            print(f"Token present, client_id={rec.client_id or '(none)'}, "
                  f"{'expired' if hours <= 0 else f'expires in {hours:.1f} h'}.")
    elif cmd == "logout":
        auth.store.clear()
        print("Token deleted.")
    else:
        print("Usage: python -m app.tools.swiggy_auth <register|login|status|logout>")


if __name__ == "__main__":
    main()
