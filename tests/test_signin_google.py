"""Hosted sign-in with Google: the person signs in with their Google Workspace
account instead of an email and API token."""

import base64
import hashlib
import html
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from heretto_ccms_mcp import hosted
from heretto_ccms_mcp.signin import GoogleClient, SignIn, load_google_client

from .test_hosted import reader_only, running
from .test_signin import AGENT, CALLBACK, CASEY, list_tools, start_sign_in, tokens

GOOGLE = GoogleClient("cid.apps.googleusercontent.com", "csecret", "example.com")


def id_token(claims: dict) -> str:
    def part(data):
        raw = json.dumps(data).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256'})}.{part(claims)}.c2ln"


class FakeGoogle:
    """Google's token endpoint: checks the exchange, returns an ID token for
    whoever `who` says signed in."""

    def __init__(self):
        self.who = {"email": CASEY, "email_verified": True, "hd": "example.com"}
        self.nonce = None  # the nonce from the last redirect to Google
        self.challenge = None
        self.extra = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url == "https://oauth2.googleapis.com/token"
        form = parse_qs(request.content.decode())
        verifier = form["code_verifier"][0]
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        if (
            form["code"] != ["google-code"]
            or form["client_id"] != [GOOGLE.client_id]
            or form["client_secret"] != [GOOGLE.client_secret]
            or challenge != self.challenge
        ):
            return httpx.Response(400, json={"error": "invalid_grant"})
        claims = {
            "iss": "https://accounts.google.com",
            "aud": GOOGLE.client_id,
            "exp": int(time.time()) + 300,
            "nonce": self.nonce,
            "sub": "1234",
            **self.who,
            **self.extra,
        }
        return httpx.Response(200, json={"id_token": id_token(claims)})


@pytest.fixture
async def site():
    person = reader_only()
    google = FakeGoogle()
    holder = {"google": google}

    def make(public_url):
        holder["sign_in"] = SignIn(
            public_url=public_url,
            heretto_url="https://heretto.example",
            allowed={CASEY},
            agent_accounts={AGENT},
            http=httpx.AsyncClient(transport=httpx.MockTransport(google)),
            google=GOOGLE,
        )
        return hosted.build_signed_in_app(
            holder["sign_in"], lambda email: person if email == CASEY else None
        )

    make.wants_url = True
    async with running(make) as mcp_url:
        holder["base"] = mcp_url.removesuffix("/mcp")
        async with httpx.AsyncClient(base_url=holder["base"]) as http:
            yield http, holder


async def to_google(http, holder, request_id):
    """Follow the sign-in page's Google button to Google's address."""
    page = await http.get("/sign-in", params={"request": request_id})
    assert page.status_code == 200
    text = html.unescape(page.text)
    # Google won't load in the side panel's frame, so it opens in a tab.
    assert f"/sign-in/google?request={request_id}" in text
    assert "target='_blank'" in text
    going = await http.get("/sign-in/google", params={"request": request_id})
    assert going.status_code == 302
    url = urlsplit(going.headers["location"])
    assert f"{url.scheme}://{url.hostname}{url.path}" == (
        "https://accounts.google.com/o/oauth2/v2/auth"
    )
    query = {k: v[0] for k, v in parse_qs(url.query).items()}
    holder["google"].nonce = query["nonce"]
    holder["google"].challenge = query["code_challenge"]
    return query


async def back_from_google(http, query, code="google-code"):
    return await http.get(
        "/sign-in/google/callback", params={"state": query["state"], "code": code}
    )


async def test_google_sign_in_reaches_the_persons_tools(site):
    http, holder = site
    client, verifier, request_id = await start_sign_in(http)
    query = await to_google(http, holder, request_id)
    assert query["client_id"] == GOOGLE.client_id
    assert query["redirect_uri"] == holder["base"] + "/sign-in/google/callback"
    assert query["scope"] == "openid email"
    assert query["hd"] == "example.com"
    assert query["code_challenge_method"] == "S256"

    done = await back_from_google(http, query)
    assert done.status_code == 302, done.text
    back = urlsplit(done.headers["location"])
    assert f"https://{back.hostname}{back.path}" == CALLBACK
    code = parse_qs(back.query)["code"][0]
    issued = await tokens(http, client, verifier, code)
    assert issued.status_code == 200, issued.text
    names = await list_tools(holder["base"], issued.json()["access_token"])
    assert "get_document" in names


@pytest.mark.parametrize(
    "change, says",
    [
        ({"hd": "other.example"}, "isn't a example.com account"),
        ({"email_verified": False}, "isn't verified"),
        ({"email": "someone@example.com"}, "can't sign in"),
        ({"email": AGENT}, "agent account"),
        ({"aud": "someone-else"}, "couldn't confirm"),
        ({"iss": "https://evil.example"}, "couldn't confirm"),
        ({"exp": 1}, "couldn't confirm"),
        ({"nonce": "replayed"}, "couldn't confirm"),
    ],
)
async def test_refused_google_sign_ins(site, change, says):
    http, holder = site
    _, _, request_id = await start_sign_in(http)
    query = await to_google(http, holder, request_id)
    holder["google"].extra = change
    response = await back_from_google(http, query)
    assert response.status_code == 400
    assert says in html.unescape(response.text)


async def test_a_google_answer_works_once(site):
    http, holder = site
    _, _, request_id = await start_sign_in(http)
    query = await to_google(http, holder, request_id)
    assert (await back_from_google(http, query)).status_code == 302
    again = await back_from_google(http, query)
    assert again.status_code == 400 and "expired" in html.unescape(again.text)


async def test_a_code_google_refuses(site):
    http, holder = site
    _, _, request_id = await start_sign_in(http)
    query = await to_google(http, holder, request_id)
    response = await back_from_google(http, query, code="forged")
    assert response.status_code == 400
    assert "couldn't confirm" in html.unescape(response.text)


async def test_cancelled_at_google(site):
    http, holder = site
    _, _, request_id = await start_sign_in(http)
    query = await to_google(http, holder, request_id)
    response = await http.get(
        "/sign-in/google/callback",
        params={"state": query["state"], "error": "access_denied"},
    )
    assert response.status_code == 400
    assert "cancelled" in html.unescape(response.text)


def test_load_the_client_file_google_gives(tmp_path):
    file = tmp_path / "client.json"
    file.write_text(
        json.dumps({"web": {"client_id": "a.apps", "client_secret": "s", "x": 1}})
    )
    file.chmod(0o600)
    loaded = load_google_client(file, "example.com")
    assert loaded == GoogleClient("a.apps", "s", "example.com")


def test_a_client_file_others_can_read_is_refused(tmp_path):
    file = tmp_path / "client.json"
    file.write_text(json.dumps({"web": {"client_id": "a", "client_secret": "s"}}))
    file.chmod(0o644)
    with pytest.raises(ValueError, match="chmod 600"):
        load_google_client(file, "example.com")


async def test_a_google_sign_in_is_never_handed_out_again(site):
    """A Google sign-in finishes in its own tab: the sign-in form can't
    collect its code afterwards (2026-12-14 security scan)."""
    http, holder = site
    _, _, request_id = await start_sign_in(http)
    query = await to_google(http, holder, request_id)
    assert (await back_from_google(http, query)).status_code == 302
    for data in ({"request": request_id}, {"request": request_id, "email": CASEY}):
        stolen = await http.post("/sign-in", data=data)
        assert stolen.status_code == 400 and "code=" not in stolen.text
        assert "location" not in stolen.headers
