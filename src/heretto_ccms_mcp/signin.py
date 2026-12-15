"""Sign-in for hosted mode: an OAuth authorization server for Claude.

Claude registers itself (dynamic client registration), sends the person to
our sign-in page, and gets tokens with PKCE. On the sign-in page the person
enters their own Heretto email and API token; we check them with Heretto
once and discard the token. Their tokens from us say who they are (subject =
their email); the server then works as their Person, through its agent
account, never through the person's own account.

With a Google client (`google`), the person can sign in with their Google
Workspace account instead: we send them to Google, exchange Google's code
ourselves (with PKCE and a nonce), and take the verified email from the ID
token, which comes straight from Google over TLS (OpenID Connect Core 3.1.3.7
allows trusting it without checking its signature).

Proof of concept: registrations and issued tokens (as hashes) are kept in
files, so a restart signs no one out; codes and sign-ins in progress are kept
in memory. Only the emails in `allowed` may sign in.
"""

import base64
import hashlib
import html
import json
import logging
import os
import secrets
import stat
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.routing import Route

ACCESS_SECONDS = 60 * 60
REFRESH_SECONDS = 30 * 24 * 60 * 60
CODE_SECONDS = 5 * 60
SIGN_IN_SECONDS = 10 * 60
MAX_TRIES = 5  # wrong sign-ins for one request before it's dropped
# Heretto locks an account for 30 minutes after 5 refused sign-ins. Anyone who
# can reach the page can start sign-ins, so wrong tokens are counted per email
# across all of them, and after this many in REFUSED_WINDOW the page stops
# asking Heretto, leaving room for the person's own tools.
MAX_REFUSED = 3
REFUSED_WINDOW = 40 * 60
# Registration and starting a sign-in need no sign-in, so both are capped.
MAX_CLIENTS = 50
MAX_PENDING = 100
# Only Claude may get tokens: any other registered client could otherwise
# send a person here and collect their sign-in.
logger = logging.getLogger(__name__)

CLAUDE_REDIRECT_HOSTS = ("claude.ai", "claude.com")


def _new() -> str:
    return secrets.token_urlsafe(32)  # 256 bits


def _write_private(path: Path, data) -> None:
    """Write JSON readable by this account only, atomically, never through a
    link, making the state folder if it isn't there yet."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    handle = os.open(temporary, flags, 0o600)
    try:
        with os.fdopen(handle, "w") as out:
            json.dump(data, out)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _read_json(path: Path | None):
    """A state file's content, or None if it's missing or damaged: a damaged
    file only signs people out, it doesn't stop the server."""
    if not path or not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        logger.warning("Ignoring the damaged file %s", path)
        return None


def _proof(email: str, token: str) -> str:
    """What a finished token sign-in keeps to recognise the same form sent
    again, without keeping the token."""
    return hashlib.sha256(f"{email.casefold()}\0{token}".encode()).hexdigest()


def _hash(token: str) -> str:
    """How an issued token is kept: tokens are random 256-bit values, so a
    plain SHA-256 can't be reversed or guessed."""
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class _Pending:
    client_id: str
    client_name: str
    params: AuthorizationParams
    expires_at: float
    tries: int = 0


GOOGLE_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")


@dataclass(frozen=True)
class GoogleClient:
    """An OAuth client from Google Cloud ("Web application"), and the
    Workspace domain whose accounts may sign in."""

    client_id: str
    client_secret: str
    domain: str

    def __repr__(self) -> str:  # never show the secret
        return f"GoogleClient({self.client_id!r}, domain={self.domain!r})"


def load_google_client(path: Path, domain: str) -> GoogleClient:
    """The client file Google Cloud gives for download. It holds a secret, so
    only its owner may read it."""
    if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError(f"{path} can be read by others: chmod 600 it")
    web = json.loads(path.read_text())["web"]
    return GoogleClient(web["client_id"], web["client_secret"], domain.casefold())


@dataclass
class _GoogleTrip:
    """A sign-in sent to Google, by its state."""

    request_id: str
    nonce: str
    verifier: str
    expires_at: float


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


class SignIn:
    """The OAuth authorization server (mcp.server.auth provider) and the
    sign-in page."""

    def __init__(
        self,
        public_url: str,
        heretto_url: str,
        allowed: set[str],
        agent_accounts: set[str] = frozenset(),
        redirect_hosts: tuple[str, ...] = CLAUDE_REDIRECT_HOSTS,
        http: httpx.AsyncClient | None = None,
        clients_file: Path | None = None,
        google: GoogleClient | None = None,
        sessions_file: Path | None = None,
    ):
        self.public_url = public_url.rstrip("/")
        self.google = google
        self.trips: dict[str, _GoogleTrip] = {}
        self.heretto_url = heretto_url.rstrip("/")
        self.allowed = {e.casefold() for e in allowed}
        self.agent_accounts = {e.casefold() for e in agent_accounts}
        self.redirect_hosts = redirect_hosts
        self.http = http or httpx.AsyncClient(timeout=20)
        # Registrations, kept in a private file so a restart doesn't strand a
        # connected Claude (a client registered as confidential has a secret).
        self.clients_file = clients_file
        self.clients: dict[str, OAuthClientInformationFull] = {}
        saved = _read_json(clients_file)
        try:
            for item in saved if isinstance(saved, list) else []:
                client = OAuthClientInformationFull.model_validate(item)
                self.clients[client.client_id] = client
        except ValueError:
            logger.warning("Ignoring the damaged file %s", clients_file)
            self.clients = {}
        self.pending: dict[str, _Pending] = {}
        self.codes: dict[str, AuthorizationCode] = {}
        # A finished token sign-in's redirect, by request, with the proof of
        # who signed in: Claude's side panel sends the form twice, and the
        # second must get the same answer, but only from the same person.
        self.finished: dict[str, tuple[str, str, str]] = {}
        # When each email's token was refused, for MAX_REFUSED.
        self.refused: dict[str, list[float]] = {}
        # Issued tokens, by the SHA-256 of the token: the tokens themselves
        # are never kept, so the sessions file can't be used to sign in.
        self.access: dict[str, dict] = {}
        self.refresh: dict[str, dict] = {}
        self.sessions_file = sessions_file
        saved = _read_json(sessions_file)
        now = time.time()
        try:
            self.access = {k: v for k, v in saved["access"].items() if v["expires_at"] > now}
            self.refresh = {k: v for k, v in saved["refresh"].items() if v["expires_at"] > now}
        except (TypeError, KeyError, AttributeError):
            if saved is not None:
                logger.warning("Ignoring the damaged file %s", sessions_file)
            self.access, self.refresh = {}, {}

    # --- registration -----------------------------------------------------

    async def get_client(self, client_id: str):
        return self.clients.get(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        for uri in client_info.redirect_uris or []:
            host = (urlsplit(str(uri)).hostname or "").lower()
            if str(uri).startswith("https://") and any(
                host == h or host.endswith("." + h) for h in self.redirect_hosts
            ):
                continue
            raise RegistrationError(
                "invalid_redirect_uri", f"Only Claude can connect: {uri} isn't Claude's"
            )
        self.clients[client_info.client_id] = client_info
        # Anyone can register: keep the newest, dropping first clients that
        # no live sign-in uses.
        while len(self.clients) > MAX_CLIENTS:
            used = {t["client_id"] for t in self.refresh.values()}
            idle = [c for c in self.clients if c not in used] or list(self.clients)
            del self.clients[idle[0]]
        if self.clients_file:
            _write_private(
                self.clients_file,
                [c.model_dump(mode="json") for c in self.clients.values()],
            )

    # --- authorization ------------------------------------------------------

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        self._expire()
        while len(self.pending) >= MAX_PENDING:  # anyone can start one
            del self.pending[next(iter(self.pending))]
        request_id = _new()
        self.pending[request_id] = _Pending(
            client.client_id,
            client.client_name or "An app",
            params,
            time.time() + SIGN_IN_SECONDS,
        )
        return f"{self.public_url}/sign-in?request={request_id}"

    async def load_authorization_code(self, client, authorization_code: str):
        code = self.codes.get(authorization_code)
        if code and code.client_id == client.client_id and code.expires_at > time.time():
            return code
        return None

    async def exchange_authorization_code(self, client, authorization_code) -> OAuthToken:
        if self.codes.pop(authorization_code.code, None) is None:
            raise TokenError("invalid_grant", "This code was already used")
        return self._issue(client.client_id, authorization_code.scopes, authorization_code.subject)

    async def load_refresh_token(self, client, refresh_token: str):
        found = self.refresh.get(_hash(refresh_token))
        if found and found["client_id"] == client.client_id and found["expires_at"] > time.time():
            return RefreshToken(
                token=refresh_token, client_id=found["client_id"],
                scopes=found["scopes"], expires_at=found["expires_at"],
                subject=found["subject"],
            )
        return None

    async def exchange_refresh_token(self, client, refresh_token, scopes) -> OAuthToken:
        self._revoke_subject_tokens(refresh_token.token)
        return self._issue(client.client_id, scopes or refresh_token.scopes, refresh_token.subject)

    async def load_access_token(self, token: str):
        found = self.access.get(_hash(token))
        if found and found["expires_at"] > time.time():
            return AccessToken(
                token=token, client_id=found["client_id"], scopes=found["scopes"],
                expires_at=found["expires_at"], subject=found["subject"],
            )
        return None

    async def revoke_token(self, token) -> None:
        self._revoke_subject_tokens(token.token)

    def _issue(self, client_id: str, scopes: list[str], subject: str | None) -> OAuthToken:
        if not subject:
            raise TokenError("invalid_grant", "No one signed in")
        now = int(time.time())
        access, refresh = _new(), _new()
        common = {"client_id": client_id, "scopes": list(scopes), "subject": subject}
        self.access[_hash(access)] = {
            **common, "expires_at": now + ACCESS_SECONDS, "refresh": _hash(refresh)
        }
        self.refresh[_hash(refresh)] = {**common, "expires_at": now + REFRESH_SECONDS}
        self._save_sessions()
        return OAuthToken(
            access_token=access, token_type="Bearer", expires_in=ACCESS_SECONDS,
            refresh_token=refresh, scope=" ".join(scopes) or None,
        )

    def _revoke_subject_tokens(self, token: str) -> None:
        """Drop an access token and its refresh token, given either."""
        key = _hash(token)
        self.refresh.pop(key, None)
        for access_key, access in list(self.access.items()):
            if access_key == key or access["refresh"] == key:
                self.refresh.pop(access["refresh"], None)
                del self.access[access_key]
        self._save_sessions()

    def _save_sessions(self) -> None:
        """Write the issued tokens' hashes, readable by this account only."""
        if not self.sessions_file:
            return
        now = time.time()
        for store in (self.access, self.refresh):
            for key in [k for k, v in store.items() if v["expires_at"] < now]:
                del store[key]
        _write_private(
            self.sessions_file, {"access": self.access, "refresh": self.refresh}
        )

    def _expire(self) -> None:
        now = time.time()
        for store in (self.pending, self.trips):
            for key in [k for k, v in store.items() if v.expires_at < now]:
                del store[key]
        for key in [k for k, v in self.codes.items() if v.expires_at < now]:
            del self.codes[key]
        for key in [k for k, (c, _, _) in self.finished.items() if c not in self.codes]:
            del self.finished[key]
        for email in list(self.refused):
            recent = [t for t in self.refused[email] if t > now - REFUSED_WINDOW]
            if recent:
                self.refused[email] = recent
            else:
                del self.refused[email]

    # --- the sign-in page -----------------------------------------------------

    def _html(self, body: str, status: int = 200) -> HTMLResponse:
        # The form's redirect back to Claude counts as a form target: Chrome
        # blocks it unless form-action allows Claude's address.
        targets = " ".join(
            f"https://{h} https://*.{h}" for h in self.redirect_hosts
        )
        # Claude's side panel opens the page in a frame: allow Claude's own
        # pages and browser extensions (which a website can't be) to frame
        # it, and nothing else, so other sites can't overlay it.
        return _page_html(body, status, targets, f"{targets} chrome-extension:")

    def routes(self) -> list[Route]:
        routes = [Route("/sign-in", self._page, methods=["GET", "POST"])]
        if self.google:
            routes += [
                Route("/sign-in/google", self._to_google),
                Route("/sign-in/google/callback", self._from_google),
            ]
        return routes

    def _form(self, pending: _Pending, request_id: str, problem: str) -> str:
        return _form(pending, request_id, problem, google=self.google is not None)

    # --- Google -------------------------------------------------------------

    @property
    def _google_callback(self) -> str:
        return f"{self.public_url}/sign-in/google/callback"

    async def _to_google(self, request: Request) -> Response:
        self._expire()
        request_id = request.query_params.get("request", "")
        if request_id not in self.pending:
            return self._html(_EXPIRED, 400)
        state, nonce, verifier = _new(), _new(), _new()
        self.trips[state] = _GoogleTrip(
            request_id, nonce, verifier, time.time() + SIGN_IN_SECONDS
        )
        query = urlencode(
            {
                "client_id": self.google.client_id,
                "redirect_uri": self._google_callback,
                "response_type": "code",
                "scope": "openid email",
                "state": state,
                "nonce": nonce,
                "code_challenge": _challenge(verifier),
                "code_challenge_method": "S256",
                "hd": self.google.domain,
                "prompt": "select_account",
            }
        )
        return RedirectResponse(f"{GOOGLE_AUTHORIZE}?{query}", status_code=302)

    async def _from_google(self, request: Request) -> Response:
        self._expire()
        trip = self.trips.pop(request.query_params.get("state", ""), None)
        pending = self.pending.get(trip.request_id) if trip else None
        if pending is None:
            return self._html(_EXPIRED, 400)
        if request.query_params.get("error"):
            return self._refused(trip, pending, "Sign-in with Google was cancelled.")
        email, problem = await self._google_email(
            request.query_params.get("code", ""), trip
        )
        problem = problem or self._who(email)
        if problem:
            return self._refused(trip, pending, problem)
        return self._finish(request, trip.request_id, pending, email, proof="")

    def _refused(self, trip: _GoogleTrip, pending: _Pending, problem: str) -> Response:
        pending.tries += 1
        if pending.tries >= MAX_TRIES:
            del self.pending[trip.request_id]
            return self._html(_EXPIRED, 400)
        return self._html(self._form(pending, trip.request_id, problem), 400)

    async def _google_email(self, code: str, trip: _GoogleTrip) -> tuple[str, str]:
        """The verified email Google signed this person in with, or why not."""
        unconfirmed = "", "Google couldn't confirm who you are. Try again."
        try:
            response = await self.http.post(
                GOOGLE_TOKEN,
                data={
                    "code": code,
                    "client_id": self.google.client_id,
                    "client_secret": self.google.client_secret,
                    "redirect_uri": self._google_callback,
                    "grant_type": "authorization_code",
                    "code_verifier": trip.verifier,
                },
            )
        except httpx.HTTPError:
            return "", "Google couldn't be reached. Try again."
        try:
            claims = _claims(response.json()["id_token"])
        except (ValueError, KeyError, IndexError, TypeError):
            return unconfirmed
        if (
            response.status_code != 200
            or claims.get("iss") not in GOOGLE_ISSUERS
            or claims.get("aud") != self.google.client_id
            or not isinstance(claims.get("exp"), (int, float))
            or claims["exp"] < time.time()
            or not secrets.compare_digest(str(claims.get("nonce", "")), trip.nonce)
        ):
            return unconfirmed
        if str(claims.get("hd", "")).casefold() != self.google.domain:
            return "", f"That isn't a {self.google.domain} account."
        if claims.get("email_verified") is not True:
            return "", "That Google account's email isn't verified."
        return str(claims.get("email", "")).strip(), ""

    def _who(self, email: str) -> str:
        """Why this person may not sign in, or "" if they may."""
        if email.casefold() in self.agent_accounts:
            return "That's an agent account. Sign in with your own Heretto account."
        if email.casefold() not in self.allowed:
            return "This email can't sign in to this server."
        return ""

    async def _page(self, request: Request) -> Response:
        self._expire()
        if request.method == "GET":
            request_id = request.query_params.get("request", "")
            if request_id not in self.pending:
                return self._html(_EXPIRED, 400)
            return self._html(self._form(self.pending[request_id], request_id, ""))
        form = await request.form()
        request_id = str(form.get("request", ""))
        logger.info(
            "Sign-in form sent (%s, from a %s)",
            "again" if request_id in self.finished else "first time",
            request.headers.get("sec-fetch-dest", "?"),
        )
        email = str(form.get("email", "")).strip()
        token = str(form.get("token", "")).strip()
        if request_id in self.finished:
            # Only the same email and token get the answer again: the link to
            # this page may have come from someone else, who started this
            # sign-in to collect the code (2026-12-14 security scan).
            code, url, proof = self.finished[request_id]
            if (
                proof
                and code in self.codes
                and secrets.compare_digest(proof, _proof(email, token))
            ):
                return self._back_to_claude(request, url)
            return self._html(_EXPIRED, 400)
        pending = self.pending.get(request_id)
        if pending is None:
            return self._html(_EXPIRED, 400)
        problem = await self._check(email, token)
        if problem:
            pending.tries += 1
            if pending.tries >= MAX_TRIES:
                del self.pending[request_id]
                return self._html(_EXPIRED, 400)
            return self._html(self._form(pending, request_id, problem), 400)
        return self._finish(request, request_id, pending, email, _proof(email, token))

    def _finish(
        self,
        request: Request,
        request_id: str,
        pending: _Pending,
        email: str,
        proof: str,
    ) -> Response:
        """The person is who they say: give Claude a code for them."""
        del self.pending[request_id]
        code = _new()
        self.codes[code] = AuthorizationCode(
            code=code,
            scopes=pending.params.scopes or [],
            expires_at=time.time() + CODE_SECONDS,
            client_id=pending.client_id,
            code_challenge=pending.params.code_challenge,
            redirect_uri=pending.params.redirect_uri,
            redirect_uri_provided_explicitly=pending.params.redirect_uri_provided_explicitly,
            resource=pending.params.resource,
            subject=email.casefold(),
        )
        url = construct_redirect_uri(
            str(pending.params.redirect_uri), code=code, state=pending.params.state
        )
        if proof:
            self.finished[request_id] = (code, url, proof)
        return self._back_to_claude(request, url)

    def _back_to_claude(self, request: Request, url: str) -> Response:
        """Send the browser back to Claude with the code. In a frame (Claude's
        side panel shows this page in one) Claude's page won't load, so offer
        it in a new tab instead."""
        if request.headers.get("sec-fetch-dest") != "iframe":
            return RedirectResponse(url, status_code=302)
        return self._html(
            "<h1>Signed in</h1><p>One more step: open Claude to finish "
            "connecting. You can close that tab afterwards.</p>"
            f"<p><a href='{html.escape(url, quote=True)}' target='_blank' "
            "rel='noopener'><button type='button'>Finish connecting</button></a></p>"
        )

    async def _check(self, email: str, token: str) -> str:
        """Why this sign-in is refused, or "" if it's fine. The token is
        used for this one request and not kept."""
        if not email or not token:
            return "Enter your email and API token."
        refused = "Heretto didn't accept that email and token."
        if email.casefold() in self.agent_accounts:
            return self._who(email)
        if email.casefold() not in self.allowed:
            return refused  # don't tell outsiders who may sign in
        if len(self.refused.get(email.casefold(), [])) >= MAX_REFUSED:
            return (
                "Too many wrong tokens for this email. To keep Heretto from "
                "locking your account, try again later, in 40 minutes."
            )
        try:
            response = await self.http.get(
                f"{self.heretto_url}/rest/branches/",
                auth=httpx.BasicAuth(email, token),
                headers={"Accept": "application/xml"},
            )
        except httpx.HTTPError:
            return "Heretto couldn't be reached. Try again."
        if response.status_code in (401, 403):
            self.refused.setdefault(email.casefold(), []).append(time.time())
            return refused
        if response.status_code != 200:
            return "Heretto couldn't check your sign-in. Try again."
        return ""


def _page_html(
    body: str, status: int, form_targets: str, frame_ancestors: str
) -> HTMLResponse:
    page = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Sign in to Heretto</title><style>"
        "body{font:16px system-ui,sans-serif;max-width:28rem;margin:4rem auto;padding:0 1rem}"
        "label{display:block;margin:1rem 0 .3rem}input{width:100%;padding:.5rem;font:inherit}"
        "button{margin-top:1.5rem;padding:.6rem 1.2rem;font:inherit}.err{color:#b00020}"
        "</style></head><body>" + body + "</body></html>"
    )
    return HTMLResponse(
        page,
        status,
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
            f"form-action 'self' {form_targets}; frame-ancestors {frame_ancestors}",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


_EXPIRED = (
    "<h1>This sign-in has expired</h1>"
    "<p>Go back to Claude and connect to Heretto again.</p>"
)


def _form(pending: _Pending, request_id: str, problem: str, google: bool = False) -> str:
    redirect_host = urlsplit(str(pending.params.redirect_uri)).hostname or ""
    error = f"<p class='err'>{html.escape(problem)}</p>" if problem else ""
    intro = (
        "<h1>Sign in to Heretto</h1>"
        f"<p><b>{html.escape(pending.client_name)}</b> "
        f"({html.escape(redirect_host)}) wants to work in Heretto for you, "
        "through your agent account.</p>"
    )
    token_form = _token_form(request_id)
    if not google:
        return (
            intro + "<p>Enter <b>your own</b> Heretto email and API token. We check "
            "them with Heretto once and don't keep the token.</p>" + error + token_form
        )
    # Google won't show its sign-in inside a frame (Claude's side panel shows
    # this page in one), so it opens in a new tab, which finishes there.
    google_link = html.escape(f"/sign-in/google?request={request_id}", quote=True)
    return (
        intro + error
        + f"<p><a href='{google_link}' target='_blank' rel='noopener'>"
        "<button type='button'>Sign in with Google</button></a></p>"
        "<p>It opens in a new tab; when it's done, close the tab and go back "
        "to Claude.</p>"
        "<details><summary>Use a Heretto API token instead</summary>"
        "<p>Enter <b>your own</b> Heretto email and API token. We check them with "
        "Heretto once and don't keep the token.</p>" + token_form + "</details>"
    )


def _token_form(request_id: str) -> str:
    return (
        "<form method='post' action='/sign-in'>"
        f"<input type='hidden' name='request' value='{html.escape(request_id)}'>"
        "<label for='email'>Email</label>"
        "<input id='email' name='email' type='email' autocomplete='username' required>"
        "<label for='token'>API token</label>"
        # A password manager may keep it for the person: their choice, on
        # their device. This server still never stores it.
        "<input id='token' name='token' type='password' "
        "autocomplete='current-password' required>"
        "<button type='submit'>Sign in</button></form>"
    )
