"""Hosted mode: the server over Streamable HTTP, for people signed in through
Claude (OAuth, see signin.py).

Each request is for one Person (server.Person): a resolver says which, from
the HTTP request's sign-in.

Proof of concept (`heretto-ccms-mcp serve`): one person, the HERETTO_USER of
the usual settings, working through its HERETTO_AGENT_ACCOUNT; approvals ask
in a dialog on the computer running the server.
"""

import argparse
import contextlib
import logging
from pathlib import Path
from typing import Awaitable, Callable

from mcp.server.auth.middleware.auth_context import AuthContextMiddleware
from mcp.server.auth.middleware.bearer_auth import (
    BearerAuthBackend,
    RequireAuthMiddleware,
)
from mcp.server.auth.provider import ProviderTokenVerifier
from mcp.server.auth.routes import (
    build_resource_metadata_url,
    create_auth_routes,
    create_protected_resource_routes,
)
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from pydantic import AnyHttpUrl, ValidationError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.requests import Request
from starlette.routing import BaseRoute, Route

from . import server
from .config import get_settings
from .signin import SignIn, load_google_client

logger = logging.getLogger(__name__)

Resolver = Callable[[Request], Awaitable["server.Person"]]


class _Endpoint:
    """The MCP endpoint as an ASGI app (a Route passes it the raw request)."""

    def __init__(self, sessions: StreamableHTTPSessionManager):
        self.sessions = sessions

    async def __call__(self, scope, receive, send):
        await self.sessions.handle_request(scope, receive, send)


def build_app(
    resolver: Resolver,
    *,
    routes: list[BaseRoute] = (),
    middleware: list[Middleware] = (),
    wrap_mcp: Callable | None = None,
) -> Starlette:
    """The ASGI app: the MCP endpoint at /mcp, plus `routes` (sign-in pages).
    `wrap_mcp` wraps the MCP endpoint, e.g. to require a signed-in person."""
    sessions = StreamableHTTPSessionManager(app=server.server)
    endpoint = _Endpoint(sessions)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        server.person_for_request = resolver
        try:
            async with sessions.run():
                yield
        finally:
            server.person_for_request = None

    return Starlette(
        routes=[*routes, Route("/mcp", endpoint=wrap_mcp(endpoint) if wrap_mcp else endpoint)],
        middleware=list(middleware),
        lifespan=lifespan,
    )


def build_signed_in_app(
    sign_in: SignIn, people: Callable[[str], "server.Person | None"]
) -> Starlette:
    """The app with sign-in: OAuth routes, the sign-in page, and the MCP
    endpoint only for requests with a valid token. `people` gives the Person
    for a signed-in email, or None."""
    issuer = AnyHttpUrl(sign_in.public_url)
    resource = AnyHttpUrl(f"{sign_in.public_url}/mcp")
    verifier = ProviderTokenVerifier(sign_in)

    async def resolver(request: Request) -> "server.Person":
        token = getattr(request.user, "access_token", None)
        person = people(token.subject) if token and token.subject else None
        if person is None:
            raise server.PolicyDenied("Not signed in to this server")
        return person

    routes = [
        *create_auth_routes(
            provider=sign_in,
            issuer_url=issuer,
            client_registration_options=ClientRegistrationOptions(enabled=True),
            revocation_options=RevocationOptions(enabled=True),
        ),
        *create_protected_resource_routes(
            resource_url=resource, authorization_servers=[issuer]
        ),
        *sign_in.routes(),
    ]
    middleware = [
        Middleware(AuthenticationMiddleware, backend=BearerAuthBackend(verifier)),
        Middleware(AuthContextMiddleware),
    ]
    metadata = build_resource_metadata_url(resource)
    return build_app(
        resolver,
        routes=routes,
        middleware=middleware,
        wrap_mcp=lambda app: RequireAuthMiddleware(app, [], metadata),
    )


def serve(argv: list[str]) -> int:
    """`heretto-ccms-mcp serve`: the proof of concept for one person."""
    parser = argparse.ArgumentParser(prog="heretto-ccms-mcp serve")
    parser.add_argument(
        "--public-url",
        required=True,
        help="the https address Claude reaches this server at (e.g. a tunnel's)",
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--google-client-file",
        type=Path,
        help="sign in with Google: the OAuth client file (JSON) downloaded from "
        "Google Cloud; its redirect URI must be PUBLIC_URL/sign-in/google/callback",
    )
    args = parser.parse_args(argv)
    if not args.public_url.startswith("https://"):
        parser.error("--public-url must be https")

    try:
        loaded = get_settings()
    except ValidationError as e:
        # The problems without their input values, which may be secrets.
        parser.error(
            "the settings can't be used: "
            + "; ".join(
                f"{'.'.join(str(x) for x in err['loc']) or 'settings'}: {err['msg']}"
                for err in e.errors()
            )
        )
    except (OSError, ValueError) as e:
        parser.error(f"the settings can't be used: {e}")
    if not loaded.heretto_user or not loaded.heretto_agent_account:
        parser.error("set HERETTO_USER and HERETTO_AGENT_ACCOUNT in the settings")
    user = loaded.heretto_user.strip().casefold()

    def load_settings():
        settings = get_settings()
        if settings.heretto_user.strip().casefold() != user:
            raise server.PolicyError("The settings' HERETTO_USER changed; restart")
        # Elicitation isn't shown in every app (the Chrome side panel): ask
        # in a dialog on this computer, where this proof of concept runs.
        settings.heretto_ask_with = "dialog"
        return settings

    google = None
    if args.google_client_file:
        try:
            # People sign in with an account in their own Workspace domain.
            google = load_google_client(
                args.google_client_file.expanduser(), user.rpartition("@")[2]
            )
        except (OSError, ValueError, KeyError) as e:
            parser.error(f"--google-client-file: {e}")
        logger.info(
            f"Google sign-in on: add {args.public_url}/sign-in/google/callback "
            "to the client's redirect URIs"
        )

    person = server.Person()
    person.load_settings = load_settings
    sign_in = SignIn(
        google=google,
        public_url=args.public_url,
        heretto_url=loaded.base_url,
        allowed={user},
        agent_accounts={loaded.heretto_agent_account.strip()},
        clients_file=Path(loaded.heretto_state_dir).expanduser() / "hosted-clients.json",
        sessions_file=Path(loaded.heretto_state_dir).expanduser() / "hosted-sessions.json",
    )
    app = build_signed_in_app(sign_in, lambda email: person if email == user else None)

    import uvicorn

    logger.info(f"Serving {args.public_url}/mcp for {user} (listening on 127.0.0.1:{args.port})")
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)
    return 0
