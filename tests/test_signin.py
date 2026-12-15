"""Hosted sign-in: Claude registers, the person signs in with their own
Heretto email and token, and only then can MCP requests reach their Person."""

import base64
import hashlib
import html
import secrets
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from heretto_ccms_mcp import hosted
from heretto_ccms_mcp.signin import SignIn

from .test_hosted import reader_only, running

CASEY = "casey@example.com"
AGENT = "casey-agent@example.com"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"


def fake_heretto(request: httpx.Request) -> httpx.Response:
    """Accepts Casey's own token and the agent's."""
    auth = request.headers.get("authorization", "")
    good = {
        "Basic " + base64.b64encode(f"{CASEY}:right".encode()).decode(),
        "Basic " + base64.b64encode(f"{AGENT}:agent".encode()).decode(),
    }
    return httpx.Response(200 if auth in good else 401, text="<branches/>")


@pytest.fixture
async def site():
    person = reader_only()
    holder = {}

    def make(public_url):
        holder["sign_in"] = SignIn(
            public_url=public_url,
            heretto_url="https://heretto.example",
            allowed={CASEY},
            agent_accounts={AGENT},
            http=httpx.AsyncClient(transport=httpx.MockTransport(fake_heretto)),
        )
        return hosted.build_signed_in_app(
            holder["sign_in"], lambda email: person if email == CASEY else None
        )

    make.wants_url = True
    async with running(make) as mcp_url:
        holder["base"] = mcp_url.removesuffix("/mcp")
        async with httpx.AsyncClient(base_url=holder["base"]) as http:
            yield http, holder


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    return verifier, challenge


async def register(http, redirect=CALLBACK):
    return await http.post(
        "/register",
        json={
            "redirect_uris": [redirect],
            "client_name": "Claude",
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
        },
    )


async def start_sign_in(http):
    client = (await register(http)).json()
    verifier, challenge = pkce()
    response = await http.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client["client_id"],
            "redirect_uri": CALLBACK,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "s1",
        },
    )
    assert response.status_code == 302, response.text
    page = urlsplit(response.headers["location"])
    request_id = parse_qs(page.query)["request"][0]
    return client, verifier, request_id


async def sign_in_as(http, request_id, email, token):
    return await http.post(
        "/sign-in", data={"request": request_id, "email": email, "token": token}
    )


async def tokens(http, client, verifier, code):
    return await http.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": CALLBACK,
            "client_id": client["client_id"],
            "code_verifier": verifier,
        },
    )


async def signed_in(http):
    client, verifier, request_id = await start_sign_in(http)
    done = await sign_in_as(http, request_id, CASEY, "right")
    code = parse_qs(urlsplit(done.headers["location"]).query)["code"][0]
    return client, verifier, (await tokens(http, client, verifier, code)).json()


async def list_tools(base, access_token):
    headers = {"authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(headers=headers) as http:
        async with streamable_http_client(f"{base}/mcp", http_client=http) as (r, w, _):
            async with ClientSession(r, w) as session:
                await session.initialize()
                return {t.name for t in (await session.list_tools()).tools}


async def test_only_claude_can_register(site):
    http, _ = site
    assert (await register(http, "https://evil.example/cb")).status_code == 400
    assert (await register(http, "http://claude.ai/cb")).status_code == 400
    assert (await register(http)).status_code == 201


async def test_the_whole_sign_in_reaches_the_persons_tools(site):
    http, holder = site
    client, verifier, request_id = await start_sign_in(http)
    page = await http.get("/sign-in", params={"request": request_id})
    assert page.status_code == 200 and "claude.ai" in page.text
    # Only Claude's pages and the side panel (an extension) may frame it.
    ancestors = page.headers["content-security-policy"].split("frame-ancestors ")[1]
    assert ancestors.split() == [
        "https://claude.ai", "https://*.claude.ai",
        "https://claude.com", "https://*.claude.com",
        "chrome-extension:",
    ]
    # A browser follows the form's redirect to Claude only if form-action
    # allows Claude's address.
    policy = page.headers["content-security-policy"]
    assert "form-action 'self' https://claude.ai" in policy

    done = await sign_in_as(http, request_id, CASEY, "right")
    assert done.status_code == 302
    back = urlsplit(done.headers["location"])
    assert f"https://{back.hostname}{back.path}" == CALLBACK
    query = parse_qs(back.query)
    assert query["state"] == ["s1"]

    issued = await tokens(http, client, verifier, query["code"][0])
    assert issued.status_code == 200, issued.text
    names = await list_tools(holder["base"], issued.json()["access_token"])
    assert "get_document" in names

    # The code works once.
    again = await tokens(http, client, verifier, query["code"][0])
    assert again.status_code == 400


@pytest.mark.parametrize(
    "email, token, says",
    [
        (CASEY, "wrong", "didn't accept"),
        (AGENT, "agent", "agent account"),
        ("someone@example.com", "x", "didn't accept"),
    ],
)
async def test_refused_sign_ins(site, email, token, says):
    http, _ = site
    _, _, request_id = await start_sign_in(http)
    response = await sign_in_as(http, request_id, email, token)
    assert response.status_code == 400 and says in html.unescape(response.text)


async def test_too_many_wrong_tries_drop_the_sign_in(site):
    http, _ = site
    _, _, request_id = await start_sign_in(http)
    for _ in range(5):
        await sign_in_as(http, request_id, CASEY, "wrong")
    response = await sign_in_as(http, request_id, CASEY, "right")
    assert "expired" in html.unescape(response.text)


async def test_mcp_needs_a_valid_token(site):
    http, holder = site
    response = await http.post(
        "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert response.status_code == 401
    assert "resource_metadata" in response.headers.get("www-authenticate", "")
    bad = await http.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"authorization": "Bearer made-up"},
    )
    assert bad.status_code == 401


async def test_refresh_rotates_and_the_old_token_stops_working(site):
    http, holder = site
    client, _, issued = await signed_in(http)
    refreshed = await http.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": issued["refresh_token"],
            "client_id": client["client_id"],
        },
    )
    assert refreshed.status_code == 200, refreshed.text
    new = refreshed.json()
    assert new["access_token"] != issued["access_token"]
    assert "get_document" in await list_tools(holder["base"], new["access_token"])
    old = await http.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"authorization": f"Bearer {issued['access_token']}"},
    )
    assert old.status_code == 401


async def test_registrations_survive_a_restart(tmp_path):
    from mcp.shared.auth import OAuthClientInformationFull

    file = tmp_path / "clients.json"
    first = SignIn("https://h.example", "https://heretto.example", {CASEY}, clients_file=file)
    client = OAuthClientInformationFull(
        client_id="c1", redirect_uris=[CALLBACK], token_endpoint_auth_method="none"
    )
    await first.register_client(client)
    again = SignIn("https://h.example", "https://heretto.example", {CASEY}, clients_file=file)
    assert (await again.get_client("c1")).redirect_uris == client.redirect_uris


async def test_sign_ins_survive_a_restart(tmp_path):
    """A restart doesn't make everyone sign in again; the file holds only
    hashes of the tokens, and only its owner can read it."""
    from mcp.server.auth.provider import AuthorizationCode
    from mcp.shared.auth import OAuthClientInformationFull

    file = tmp_path / "sessions.json"
    first = SignIn("https://h.example", "https://heretto.example", {CASEY}, sessions_file=file)
    client = OAuthClientInformationFull(
        client_id="c1", redirect_uris=[CALLBACK], token_endpoint_auth_method="none"
    )
    code = AuthorizationCode(
        code="k", scopes=[], expires_at=9e9, client_id="c1", code_challenge="x",
        redirect_uri=CALLBACK, redirect_uri_provided_explicitly=True, subject=CASEY,
    )
    first.codes["k"] = code
    issued = await first.exchange_authorization_code(client, code)

    saved = file.read_text()
    assert issued.access_token not in saved and issued.refresh_token not in saved
    assert file.stat().st_mode & 0o077 == 0

    again = SignIn("https://h.example", "https://heretto.example", {CASEY}, sessions_file=file)
    access = await again.load_access_token(issued.access_token)
    assert access is not None and access.subject == CASEY
    refresh = await again.load_refresh_token(client, issued.refresh_token)
    assert refresh is not None
    # Refreshing after the restart rotates as usual, and is saved too.
    new = await again.exchange_refresh_token(client, refresh, [])
    assert await again.load_access_token(issued.access_token) is None
    third = SignIn("https://h.example", "https://heretto.example", {CASEY}, sessions_file=file)
    assert await third.load_access_token(new.access_token) is not None
    assert await third.load_refresh_token(client, issued.refresh_token) is None
    assert await third.load_access_token("made-up") is None


async def test_the_token_field_can_be_saved_by_a_password_manager(site):
    http, _ = site
    _, _, request_id = await start_sign_in(http)
    page = await http.get("/sign-in", params={"request": request_id})
    assert "autocomplete='current-password'" in page.text


async def test_a_form_sent_twice_gets_the_same_answer(site):
    """Claude's side panel sends the sign-in form twice."""
    http, _ = site
    client, verifier, request_id = await start_sign_in(http)
    first = await sign_in_as(http, request_id, CASEY, "right")
    again = await sign_in_as(http, request_id, CASEY, "right")
    assert again.status_code == 302
    assert again.headers["location"] == first.headers["location"]
    code = parse_qs(urlsplit(first.headers["location"]).query)["code"][0]
    assert (await tokens(http, client, verifier, code)).status_code == 200
    # Once the code is used, the form is finished.
    late = await sign_in_as(http, request_id, CASEY, "right")
    assert late.status_code == 400 and "expired" in html.unescape(late.text)


async def test_in_a_frame_claude_opens_in_a_new_tab(site):
    """Claude's page won't load in the side panel's frame: offer it in a tab."""
    http, _ = site
    _, _, request_id = await start_sign_in(http)
    response = await http.post(
        "/sign-in",
        data={"request": request_id, "email": CASEY, "token": "right"},
        headers={"Sec-Fetch-Dest": "iframe"},
    )
    assert response.status_code == 200
    page = html.unescape(response.text)
    assert "target='_blank'" in page and CALLBACK + "?code=" in page


# --- found by the 2026-12-14 security scan ---------------------------------


@pytest.mark.parametrize("email, token", [(CASEY, ""), (CASEY, "wrong"), ("", "")])
async def test_only_the_person_who_signed_in_gets_the_answer_again(
    site, email, token
):
    """Someone who started the sign-in and sent its link to the person must
    not collect the code after the person signs in."""
    http, _ = site
    _, _, request_id = await start_sign_in(http)
    await sign_in_as(http, request_id, CASEY, "right")
    stolen = await sign_in_as(http, request_id, email, token)
    assert stolen.status_code == 400
    assert "location" not in stolen.headers and "code=" not in stolen.text
    framed = await http.post(
        "/sign-in",
        data={"request": request_id, "email": email, "token": token},
        headers={"Sec-Fetch-Dest": "iframe"},
    )
    assert "code=" not in framed.text


async def test_wrong_tokens_stop_reaching_heretto_before_it_locks_the_account(site):
    """Heretto locks an account after 5 refusals: however many sign-ins an
    outsider starts, the page sends at most 3 wrong tokens for one email."""
    http, holder = site
    asked = []
    inner = holder["sign_in"].http

    class Counting(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            asked.append(request)
            return await inner._transport.handle_async_request(request)

    holder["sign_in"].http = httpx.AsyncClient(transport=Counting())
    for _ in range(4):
        _, _, request_id = await start_sign_in(http)
        for _ in range(3):
            response = await sign_in_as(http, request_id, CASEY, "wrong")
            assert response.status_code == 400
    assert len(asked) == 3
    assert "later" in html.unescape(response.text)
    # The person's own right token is refused too until the window ends:
    # it would be the 4th try Heretto counts if the others came from it.
    _, _, request_id = await start_sign_in(http)
    late = await sign_in_as(http, request_id, CASEY, "right")
    assert late.status_code == 400 and len(asked) == 3


async def test_registrations_and_sign_ins_in_progress_are_capped(site):
    from heretto_ccms_mcp import signin

    http, holder = site
    for _ in range(signin.MAX_CLIENTS + 10):
        assert (await register(http)).status_code == 201
    assert len(holder["sign_in"].clients) <= signin.MAX_CLIENTS
    for _ in range(signin.MAX_PENDING + 10):
        await start_sign_in(http)
    assert len(holder["sign_in"].pending) <= signin.MAX_PENDING


async def test_state_files_are_private_and_made_on_a_fresh_machine(tmp_path):
    state = tmp_path / "fresh" / "state"
    sign_in = SignIn(
        "https://h.example",
        "https://heretto.example",
        {CASEY},
        clients_file=state / "hosted-clients.json",
        sessions_file=state / "hosted-sessions.json",
    )
    from mcp.shared.auth import OAuthClientInformationFull

    await sign_in.register_client(
        OAuthClientInformationFull(
            client_id="c1", client_secret="s", redirect_uris=[CALLBACK]
        )
    )
    sign_in._issue("c1", [], CASEY)
    for name in ("hosted-clients.json", "hosted-sessions.json"):
        assert (state / name).stat().st_mode & 0o777 == 0o600, name
    assert state.stat().st_mode & 0o777 == 0o700


async def test_a_damaged_sessions_file_starts_empty(tmp_path):
    for text in ("{not json", '{"access": {}}', "[]"):
        (tmp_path / "s.json").write_text(text)
        (tmp_path / "c.json").write_text(text)
        sign_in = SignIn(
            "https://h.example",
            "https://heretto.example",
            {CASEY},
            sessions_file=tmp_path / "s.json",
            clients_file=tmp_path / "c.json",
        )
        assert sign_in.access == {} and sign_in.clients == {}


async def test_an_email_not_allowed_never_reaches_heretto(site):
    """Even with a token Heretto would accept (area 7 of the scan)."""
    http, holder = site
    asked = []
    holder["sign_in"].http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: asked.append(r) or httpx.Response(200))
    )
    _, _, request_id = await start_sign_in(http)
    response = await sign_in_as(http, request_id, "someone@example.com", "any")
    assert response.status_code == 400 and asked == []


async def test_a_revoked_sign_in_stops_working(site):
    http, holder = site
    client, _, issued = await signed_in(http)
    revoked = await http.post(
        "/revoke",
        # The SDK's revocation form needs client_secret, empty for a public
        # client.
        data={
            "token": issued["refresh_token"],
            "client_id": client["client_id"],
            "client_secret": "",
        },
    )
    assert revoked.status_code == 200, revoked.text
    mcp = await http.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"authorization": f"Bearer {issued['access_token']}"},
    )
    assert mcp.status_code == 401
    again = await http.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": issued["refresh_token"],
            "client_id": client["client_id"],
        },
    )
    assert again.status_code == 400


async def test_the_sign_in_page_escapes_what_others_chose(site):
    """Anyone can register a client and choose its name."""
    http, _ = site
    evil = "<img src=x onerror=alert(1)>"
    client = (
        await http.post(
            "/register",
            json={
                "redirect_uris": [CALLBACK],
                "client_name": evil,
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
            },
        )
    ).json()
    verifier, challenge = pkce()
    going = await http.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client["client_id"],
            "redirect_uri": CALLBACK,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "s1",
        },
    )
    request_id = parse_qs(urlsplit(going.headers["location"]).query)["request"][0]
    page = await http.get("/sign-in", params={"request": request_id})
    assert evil not in page.text and html.escape(evil) in page.text
    refused = await sign_in_as(http, request_id, "<b>x</b>@example.com", "t")
    assert "<b>x</b>" not in refused.text


async def test_an_unknown_sign_in_shows_nothing(site):
    http, _ = site
    await start_sign_in(http)  # someone else's, in progress
    page = await http.get("/sign-in", params={"request": "made-up"})
    assert page.status_code == 400 and "expired" in html.unescape(page.text)
    assert "wants to work" not in page.text and "<form" not in page.text
