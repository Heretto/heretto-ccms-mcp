"""Heretto CCMS API Client."""

import asyncio
import csv
import io
import json
import logging
import posixpath
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote, unquote
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import httpx

from . import __version__, refusals
from .backoff import REPEATABLE, AsyncBackoffClient
from .comments import (
    ARCHIVED,
    CARD,
    STATUSES,
    CardChanged,
    card_update,
    parse_record,
    parse_records,
    parse_reply,
    raw_record,
    record_of,
)
from .config import Settings
from .content import ContentError
from .files import BINARY_TYPES
from .orgconfig import (
    FILE_UUID,
    OrgConfig,
    Template,
    parse_create_files_config,
    parse_editor_config,
)
from .policy import (
    BRANCH_OPERATIONS,
    CREATE_OPERATIONS,
    OPERATIONS,
    Access,
    Decision,
    Path,
    Policy,
    PolicyDenied,
    PolicyError,
    is_within,
    normalize_path,
)

logger = logging.getLogger(__name__)

# Web uploads refused as "too many open requests": retries, and seconds to wait.
UPLOAD_BUSY_RETRIES = 3
UPLOAD_BUSY_WAIT = 1.0


class CredentialsRefused(RuntimeError):
    """Heretto refused the account's credentials; nothing more is sent."""


RECENTLY_REFUSED = (
    "Heretto refused this account's API token less than 40 minutes ago, so it "
    "isn't sent again: Heretto locks an account for 30 minutes after 5 failed "
    "sign-ins. Enter a new token in the settings (in Claude Desktop: Settings, "
    "Extensions, Heretto CCMS), or wait 40 minutes, then restart."
)


class TooLarge(ValueError):
    """A response was larger than the caller allowed; the rest wasn't read."""


CREDENTIALS_REFUSED = (
    "Heretto refused this account's credentials (HTTP 401). The server has "
    "stopped contacting Heretto: Heretto locks an account for 30 minutes after "
    "5 failed sign-ins, even once the token is corrected. Check the account and "
    "API token in the settings (or the system keychain), make sure no other "
    "session is using an old token for the same account, then restart the "
    "server (in Claude Code: /mcp, reconnect). If the account was locked, wait "
    "30 minutes first."
)

MIN_PLATFORM_YEAR = 2026
# Requests in flight at once once signed in: a token revoked mid-session
# costs at most this many refusals (Heretto locks the account at 5).
IN_FLIGHT = 2
MAX_SEARCH_PAGE = 100

SORT_OPTIONS = (
    "RELEVANCE",
    "FILENAME_ASC",
    "FILENAME_DESC",
    "LAST_MODIFIED_ASC",
    "LAST_MODIFIED_DESC",
    "TITLE_ASC",
    "TITLE_DESC",
    "CREATED_ASC",
    "CREATED_DESC",
    "CONTENT_TYPE_ASC",
    "CONTENT_TYPE_DESC",
    "STATUS_ASC",
    "STATUS_DESC",
)


_RESOURCE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}")


def _check_id(value: Optional[str], what: str = "resource id") -> str:
    if not isinstance(value, str) or not _RESOURCE_ID.fullmatch(value):
        raise ValueError(f"Invalid {what} {value!r}: expected a Heretto UUID")
    return value


JSON_HEADERS = {"Content-Type": "application/json", "Accept": "application/json"}

# Reports cover one folder or map. The whole-repository scopes aren't offered,
# because the safety policy couldn't confine them.
QUALITY_SCOPES = frozenset({"FOLDER", "MAP"})
MAX_REPORT_PAGE = 100
QUALITY_COLUMNS = (
    ("fileName", "File"),
    ("severity", "Severity"),
    ("category", "Category"),
    ("checkCode", "Check"),
    ("message", "Message"),
    ("sourceLocation", "Location"),
    ("resourceUuid", "Document ID"),
)
# Insights reports, by the path under insights/ that reads them. Heretto's
# relationships, localization and links reports answered 404 on 2026-11-24, so
# they aren't offered.
SCOPED_REPORTS = {
    "content_detail": "content/detail",
    "reuse_fragments": "reuse/fragments",
    "reuse_keys": "reuse/keys",
    "reuse_pairs": "reuse/pairs",
    "reuse_rankings": "reuse/rankings",
    "reuse_topics": "reuse/topics",
    "reuse_scope": "reuse/scope",
}
KEY_KINDS = frozenset({"LINK", "TEXT", "UNUSED"})
# The only POSTs a report read may send, as paths under insights/. Other paths
# there change things, such as views and snapshots.
REPORT_POSTS = frozenset(
    {
        "quality/session",
        "quality/issues",
        "quality/export/csv",
        *(p for r, p in SCOPED_REPORTS.items() if r != "reuse_keys"),
        *(f"{SCOPED_REPORTS['reuse_keys']}/{kind}" for kind in KEY_KINDS),
    }
)
# Localization jobs: the statuses Heretto files them under, and the job types
# an agent may start. XTM jobs (xtmpackage) send content to an outside service.
JOB_STATUSES = ("active", "overdue", "completed", "cancelled")
JOB_TYPES = frozenset({"xliffpackage", "sourcepackage"})
MAX_JOBS_LISTED = 200
# A publishing job's DITA-OT log, read to explain a failure. log.txt is the
# build's own log; ot-runner-log.txt repeats it with a prefix on every line.
PUBLISH_LOGS = ("log.txt", "ot-runner-log.txt")
MAX_LOG_BYTES = 20 * 1024 * 1024
# How far back a map's publishing history is searched for a job.
HISTORY_PAGE_SIZE = 100
MAX_HISTORY_PAGES = 5


def _millis(value: Any) -> Optional[str]:
    """An epoch-milliseconds time as ISO 8601 UTC; None for 0 or missing."""
    try:
        millis = int(value)
    except (TypeError, ValueError):
        return None
    if millis <= 0:
        return None
    return datetime.fromtimestamp(millis / 1000, timezone.utc).isoformat()


# A report shows a scope's content (file names, messages, reused text), so it
# needs both everywhere it covers.
REPORT_READS = ("get_quality_report", "get_document_content")


class PartialCreateError(RuntimeError):
    """The document was created but its content couldn't be uploaded."""

    def __init__(
        self,
        document_id: str,
        cause: Exception,
        empty: bool = True,
        also: tuple[str, ...] = (),
    ):
        self.document_id = document_id
        # Every file stored, when an upload stored more than one.
        self.document_ids = (document_id, *also)
        super().__init__(
            f"Document {document_id} was created but its content upload failed "
            f"({cause}); it is empty. Retry with update_document_content."
            if empty
            else f"File {document_id} was uploaded, but finishing it failed "
            f"({cause}): it is there, possibly without its metadata or a history "
            "entry, and is listed in the work report"
        )


class UploadStoredError(ContentError):
    """A web upload failed, but Heretto stored the files in ``stored``."""

    def __init__(self, message: str, stored: tuple[str, ...]):
        self.stored = stored
        super().__init__(f"{message} (stored: {', '.join(stored)})")


# Types created the web app's way. SVG too: Heretto's PDF generator doesn't
# draw an SVG made by the REST create (seen live 2026-12-13).
WEB_UPLOAD_TYPES = {*BINARY_TYPES.values(), "image/svg+xml"}

# Names Heretto's web upload keeps as they are; it rewrites any others.
WEB_UPLOAD_NAME = re.compile(r"[0-9A-Za-z_.-]+")


def web_upload_name(name: str) -> bool:
    """Whether ``name`` survives Heretto's web upload unchanged, so a file
    uploaded that way gets exactly this name (and an overwrite finds it)."""
    return (
        bool(WEB_UPLOAD_NAME.fullmatch(name))
        and not name.startswith(".")  # refused as hidden
        and "." in name.strip(".")  # refused without an extension
    )


class UnsupportedVersion(RuntimeError):
    """The Heretto instance is older than this server supports."""


def _commit_params(commit_id: Optional[str]) -> Optional[Dict[str, str]]:
    """Query params attaching a write to a commit, validating the id first.

    Checked locally so callers get a clear error.
    """
    if commit_id is None:
        return None
    return {"commit": _valid_commit_id(commit_id)}


def _valid_commit_id(commit_id: str) -> str:
    try:
        if str(uuid.UUID(commit_id)) == commit_id.lower():
            return commit_id
    except (ValueError, AttributeError, TypeError):
        pass
    raise ValueError(
        f"Invalid commit id {commit_id!r}: expected a UUID from open_commit"
    )


# Query syntax Heretto's search ignores: it takes plain keywords, all required,
# each matched as a prefix. "-term" even becomes a required term.
_IGNORED_SYNTAX = re.compile(r"^(?:OR|AND|NOT)$|^[-+]\S|^[A-Za-z_][\w.-]*:\S")


def _check_query(query: str) -> None:
    for token in query.split():
        if _IGNORED_SYNTAX.search(token):
            raise ValueError(
                f"Search takes plain keywords, and {token!r} wouldn't do what it "
                "looks like: every keyword must appear in a result and each matches "
                "as a prefix (config finds configuration). OR/AND/NOT, -exclusions "
                "and field:value aren't supported; use metadata_filters for field "
                "values, and separate searches for alternatives."
            )


def _date_filters(**bounds: Optional[str]) -> List[str]:
    """Heretto query filters for date bounds given as ISO 8601 dates or times
    (UTC unless an offset is given)."""
    filters = []
    for name, value in bounds.items():
        if value is None:
            continue
        try:
            when = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(
                f"{name} must be an ISO 8601 date or time, e.g. 2026-01-31 or "
                f"2026-01-31T09:00:00Z: {value!r}"
            ) from None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        field, op = name.split("_")
        filters.append(
            f"{'last_modified' if field == 'modified' else 'created'}"
            f"{'>=' if op == 'after' else '<'}{int(when.timestamp() * 1000)}"
        )
    return filters


class HerettoCCMSClient:
    """Client for interacting with Heretto CCMS REST API."""

    def __init__(
        self,
        settings: Settings,
        http_client: Optional[httpx.AsyncClient] = None,
        policy: Optional[Policy] = None,
    ):
        """Initialize the Heretto CCMS client.

        A single ``httpx.AsyncClient`` is reused across requests so connections
        are pooled. Pass ``http_client`` to supply your own (e.g. in tests).

        Every API call is checked against ``policy`` before it is sent. Without
        one, the client is read-only.
        """
        self.settings = settings
        self.policy = policy or Policy()
        # The active unit of work's branch: changes elsewhere are refused.
        self.work_branch: Optional[str] = None
        # Set by the work manager: asked when a rule may let the person
        # approve a write the gate refuses (kind, op, where) -> True, or
        # PolicyDenied. None: no one to ask, so refused.
        self.on_refused_write = None
        # False while the access picker narrows the settings: then nothing
        # outside the chosen places can be approved.
        self.ask_outside = True
        # Set once Heretto refuses the credentials; nothing is sent after that.
        self._credentials_refused = False
        # Requests go one at a time until one is answered with these
        # credentials, then at most IN_FLIGHT at once: parallel tool calls
        # with a stale token would otherwise each count as a refusal.
        self._signed_in = False
        self._first_request = asyncio.Lock()
        self._in_flight = asyncio.Semaphore(IN_FLIGHT)
        # The organization's statuses, content types and templates, loaded on
        # first need (org_config).
        self._org_config: Optional[OrgConfig] = None
        self.auth = httpx.BasicAuth(settings.auth_account, settings.api_token)
        self.headers = {
            "Accept": "application/xml",
            "User-Agent": f"Heretto-CCMS-MCP/{__version__}",
        }
        self._http = http_client or AsyncBackoffClient(timeout=settings.timeout)

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._http.aclose()

    # Resource URLs

    def _file_url(self, resource_id: str, *suffix: str) -> str:
        """The URL of a resource, refusing ids that could change the path.

        Ids are interpolated into URL paths; ``..``, ``/``, ``?`` or ``#`` in an
        id would make the request hit a different endpoint than the one the
        policy checked.
        """
        _check_id(resource_id)
        return "/".join([f"{self.settings.api_url}/all-files", resource_id, *suffix])

    # Safety policy enforcement

    async def authorize(self, operation: str, resource_id: str) -> None:
        """Raise PolicyDenied unless ``operation`` is allowed on the resource."""
        await self._authorize(operation, resource_id)

    async def _authorize(
        self,
        op: str,
        resource_id: Optional[str] = None,
        path: Optional[Path] = None,
    ) -> Decision:
        """Check ``op`` against the policy, resolving the target path if needed.

        While a unit of work has a branch, changes elsewhere are refused too.
        Raises PolicyDenied if the policy refuses the operation.
        """
        on_branch = self.work_branch is not None and op in BRANCH_OPERATIONS
        if (
            OPERATIONS[op].target == "path"
            and path is None
            and (on_branch or self.policy.path_sensitive(op))
        ):
            path = await self._resource_path(resource_id)
        decision = self.policy.check(
            op, path if OPERATIONS[op].target == "path" else None
        )
        where = "/".join(path) if path else (resource_id or "that location")
        if not decision.allowed and await self._approved(op, path, "outside_places"):
            decision = Decision(op, True, "approved by the person")
        if (
            decision.allowed
            and op in CREATE_OPERATIONS
            and self.policy.may_create_at(path) == "ask"
        ):
            if not self.on_refused_write:
                raise PolicyDenied(
                    f"Creating new content in {where} needs the person's approval, "
                    "and only a unit of work can ask: call begin_work first"
                )
            if not await self.on_refused_write("create", op, where):
                raise PolicyDenied(
                    f"Creating new content in {where} needs the person's approval, "
                    "and only a unit of work can ask: call begin_work first"
                )
        if decision.allowed and on_branch and (not path or path[0] != self.work_branch):
            where = "/".join(path) if path else "that location"
            copy = (
                " Each branch has its own copy of a document, with its own ID: "
                "look for this one's at "
                f"{'/'.join((self.work_branch, *path[1:]))} (get_folder or "
                "search on that branch)."
                if path and len(path) > 1
                else ""
            )
            refusal = (
                f"This unit of work is on branch {self.work_branch!r}, and {where} "
                f"isn't.{copy} To change {where} itself, finish or pause this "
                "work, then begin work on its branch"
            )
            if self.on_refused_write is None:
                decision = Decision(op, False, refusal)
            else:
                try:
                    if not await self.on_refused_write("cross_branch", op, where):
                        decision = Decision(op, False, refusal)
                except PolicyDenied as e:
                    decision = Decision(op, False, f"{refusal}. {e}")
        if OPERATIONS[op].level == Access.WRITE:
            target = "/".join(path) if path else resource_id
            logger.info(
                f"policy {'ALLOW' if decision.allowed else 'DENY'} {op} {target}"
            )
        if not decision.allowed:
            raise PolicyDenied(decision.reason)
        return decision

    async def _approved(self, op: str, path: Optional[Path], kind: str) -> bool:
        """Whether the person approves a write that the settings refuse only
        because ``path`` is outside the places they allow changes in (it's
        readable, the operation isn't switched off, and the access picker
        isn't narrowing them)."""
        if (
            self.on_refused_write is None
            or not self.ask_outside
            or OPERATIONS[op].level != Access.WRITE
            or op in CREATE_OPERATIONS
            or path is None
            or not self.policy.possible(op)
            or self.policy.level_at(path) < Access.READ
            or op in self.policy.denied_at(path)
        ):
            return False
        return await self.on_refused_write(kind, op, "/".join(path))

    async def _system_get(self, url: str) -> str:
        """GET used only by the policy layer to locate resources.

        Results feed policy decisions and are never returned to callers.
        """
        response = await self._send("GET", url, headers=self.headers)
        response.raise_for_status()
        return response.text

    async def resolve_folder_uri(self, folder_id: str) -> str:
        """The repository path (xmldb-uri) of a folder, for policy setup."""
        text = await self._system_get(self._file_url(folder_id))
        uri = ET.fromstring(text).findtext("xmldb-uri")
        if not uri:
            raise PolicyError(f"Folder {folder_id} has no repository path")
        return uri

    async def _resource_path(self, resource_id: Optional[str]) -> Path:
        """Look up a resource's canonical repository path by UUID."""
        if not resource_id:
            raise PolicyDenied("Cannot check policy: no target resource")
        text = await self._system_get(self._file_url(resource_id))
        return self._path_from_xmldb_uri(ET.fromstring(text).findtext("xmldb-uri"))

    def _path_from_xmldb_uri(self, uri: Optional[str]) -> Path:
        try:
            if not uri:
                raise PolicyError("missing xmldb-uri")
            return normalize_path(uri, self.settings.heretto_org)
        except PolicyError as e:
            raise PolicyDenied(f"Cannot determine resource location: {e}") from None

    def _try_path(self, raw: Optional[str]) -> Optional[Path]:
        """Normalize a path from an API response; None if it can't be trusted."""
        try:
            return normalize_path(raw, self.settings.heretto_org) if raw else None
        except PolicyError:
            return None

    def _readable(self, path: Optional[Path]) -> bool:
        return path is not None and self.policy.can_read(path)

    @staticmethod
    def _child_name(name: str) -> str:
        if not name or "/" in name or name in (".", ".."):
            raise PolicyDenied(f"Invalid name {name!r}: must be a single path segment")
        return name

    async def _request(
        self,
        decision: Decision,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        json_data: Optional[Dict[str, Any]] = None,
        data: Optional[bytes] = None,
        params: Optional[Dict[str, str]] = None,
        max_bytes: Optional[int] = None,
    ) -> httpx.Response:
        """Make an authenticated request to the Heretto API.

        ``decision`` must be an allowed policy Decision; read operations may only
        GET (or POST to the search endpoint, or reports to the report reads). This backstop stops any code path
        from reaching the API without passing the policy check.
        """
        if not isinstance(decision, Decision) or not decision.allowed:
            raise PolicyDenied("Request was not authorized by the safety policy")
        if OPERATIONS[decision.op].level == Access.READ and not (
            method == "GET"
            or (method == "POST" and url == self.settings.search_url)
            or (
                method == "POST"
                and decision.op == "get_quality_report"
                and self._reads_report(url)
            )
        ):
            raise PolicyDenied(f"Read operation '{decision.op}' cannot send {method}")

        request_headers = self.headers.copy()
        if headers:
            request_headers.update(headers)

        response = await self._send(
            method,
            url,
            headers=request_headers,
            json=json_data,
            content=data,
            params=params,
            extensions={REPEATABLE: OPERATIONS[decision.op].level == Access.READ},
            max_bytes=max_bytes,
        )
        response.raise_for_status()
        return response

    def _sign_in(self) -> str:
        """This client's address, account and token, as refusals keys them."""
        return refusals.key(
            self.settings.base_url,
            self.settings.auth_account,
            self.settings.api_token,
        )

    async def _send(
        self, method: str, url: str, max_bytes: Optional[int] = None, **kwargs
    ) -> httpx.Response:
        """Every request to Heretto goes through here.

        Heretto locks an account for 30 minutes after 5 failed sign-ins, even
        for a correct token afterwards, so after one refusal nothing more is
        sent until the server is restarted with corrected credentials. Until
        a request has been answered with these credentials, requests go one
        at a time, also across processes sharing the state folder; after
        that, at most IN_FLIGHT at once, so a token revoked mid-session costs
        at most that many refusals.

        With ``max_bytes``, the body is read only that far: a longer one
        raises TooLarge.
        """
        if not self._signed_in:
            async with self._first_request:
                if not self._signed_in:
                    state_dir = self.settings.heretto_state_dir
                    async with refusals.sign_in_locked(state_dir):
                        response = await self._send_checked(
                            method, url, max_bytes, **kwargs
                        )
                    if response.status_code < 500:
                        self._signed_in = True
                    return response
        async with self._in_flight:
            return await self._send_checked(method, url, max_bytes, **kwargs)

    async def _send_checked(
        self, method: str, url: str, max_bytes: Optional[int], **kwargs
    ) -> httpx.Response:
        """Send one request unless these credentials were refused; remember
        a refusal."""
        if self._credentials_refused:
            raise CredentialsRefused(CREDENTIALS_REFUSED)
        if refusals.refused(self.settings.heretto_state_dir, self._sign_in()):
            # Refused recently, maybe by another process: don't count again.
            self._credentials_refused = True
            raise CredentialsRefused(RECENTLY_REFUSED)
        response = await self._transmit(method, url, max_bytes, **kwargs)
        if response.status_code == 401:
            self._credentials_refused = True
            refusals.record(self.settings.heretto_state_dir, self._sign_in())
            raise CredentialsRefused(CREDENTIALS_REFUSED)
        return response

    async def _transmit(
        self, method: str, url: str, max_bytes: Optional[int], **kwargs
    ) -> httpx.Response:
        """The request itself."""
        if max_bytes is None:
            return await self._http.request(method, url, auth=self.auth, **kwargs)
        request = self._http.build_request(method, url, **kwargs)
        streamed = await self._http.send(request, auth=self.auth, stream=True)
        try:
            body = bytearray()
            if streamed.status_code != 401:
                async for chunk in streamed.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise TooLarge(f"The response is over {max_bytes} bytes")
        finally:
            await streamed.aclose()
        # The body is decoded already, so it mustn't say it's compressed.
        headers = [
            (k, v)
            for k, v in streamed.headers.multi_items()
            if k.lower()
            not in ("content-encoding", "content-length", "transfer-encoding")
        ]
        return httpx.Response(
            streamed.status_code,
            headers=headers,
            content=bytes(body),
            request=request,
        )

    async def check_version(self) -> str:
        """Return the platform version, or raise if it predates 2026.x.

        Only ``implementationVersion`` is read; the rest of the response holds
        infrastructure details that must not be logged or returned.
        """
        response = await self._send(
            "GET",
            f"{self.settings.base_url}/ezdnxtgen/api/version-info",
            headers={**self.headers, "Accept": "application/json"},
        )
        response.raise_for_status()
        version = response.json().get("implementationVersion") or ""
        year = version.split(".")[0]
        if not (year.isdigit() and len(year) == 4 and int(year) >= MIN_PLATFORM_YEAR):
            raise UnsupportedVersion(
                f"Heretto version {version!r} is not supported; this server requires "
                f"an instance on the new platform ({MIN_PLATFORM_YEAR}.xx.xx or later)"
            )
        return version

    @staticmethod
    def _created_id(response: httpx.Response) -> str:
        """The id of a newly created resource or folder, from the response body."""
        new_id = ET.fromstring(response.text).get("id") if response.text else None
        if not new_id:
            raise ValueError("Create succeeded but the response had no id")
        return new_id

    # Document Operations

    async def get_document_info(self, document_id: str) -> Dict[str, Any]:
        """Get document information."""
        decision = await self._authorize("get_document", document_id)
        url = self._file_url(document_id)
        response = await self._request(decision, "GET", url)
        # The same endpoint answers for folders, with their children listed.
        root = ET.fromstring(response.text)
        if self.policy.reads_restricted():
            self._filter_children(root)
        return self._element_to_dict(root)

    async def share_link(
        self, resource_id: str, editor: bool = False
    ) -> Dict[str, str]:
        """A link that opens a file or folder in Heretto CCMS, for a person:
        the address the web app's own links use. Each branch copy has its own
        ID, so the link opens that copy. Only for places the agent may read."""
        decision = await self._authorize("get_document", resource_id)
        response = await self._request(decision, "GET", self._file_url(resource_id))
        root = ET.fromstring(response.text)
        path = self._path_from_xmldb_uri(root.findtext("xmldb-uri"))
        if not self.policy.can_read(path):
            raise PolicyDenied("Policy does not allow reading this file")
        url = f"{self.settings.base_url.rstrip('/')}/share/{quote(resource_id)}"
        return {
            "id": resource_id,
            "name": root.findtext("name") or root.get("name") or path[-1],
            "path": "/".join(path),
            "url": url + ("?view=lightbox" if editor else ""),
        }

    async def get_document_content(
        self,
        document_uuid: str,
    ) -> bytes:
        """Get document content."""
        decision = await self._authorize("get_document_content", document_uuid)
        url = self._file_url(document_uuid, "content")
        response = await self._request(decision, "GET", url)
        return response.content

    async def create_document(
        self,
        folder_id: str,
        name: str,
        content: bytes,
        mime_type: str = "application/xml",
        metadata: Optional[Dict[str, str]] = None,
        commit_id: Optional[str] = None,
        fill_file_uuid: bool = False,
    ) -> str:
        """Create a document in a folder and upload its content.

        The new document's path is checked against the policy before anything is
        sent, so the content upload is covered by the same decision. With
        ``commit_id``, the content upload is attached to that commit; the create
        itself is not tracked by commits. With ``fill_file_uuid`` (content from
        a template), ``[FILE_UUID]`` becomes the new document's ID, as Heretto
        fills it.
        """
        commit_params = _commit_params(commit_id)
        path = None
        if self.policy.path_sensitive("create_document"):
            path = await self._resource_path(folder_id) + (self._child_name(name),)
        decision = await self._authorize("create_document", folder_id, path)
        url = self._file_url(folder_id)

        # Build XML request body
        root = ET.Element("resource")
        ET.SubElement(root, "name").text = name
        ET.SubElement(root, "mime-type").text = mime_type

        if metadata:
            meta_elem = ET.SubElement(root, "metadata")
            for key, value in metadata.items():
                meta = ET.SubElement(meta_elem, "meta", name=key)
                meta.text = value

        if mime_type in WEB_UPLOAD_TYPES and web_upload_name(name) and content:
            return await self._create_by_upload(
                decision, folder_id, name, content, mime_type, metadata, commit_params
            )

        xml_data = ET.tostring(root, encoding="unicode")

        # The API creates an empty placeholder; content is uploaded separately.
        headers = {"Content-Type": "application/xml"}
        response = await self._request(
            decision, "POST", url, headers=headers, data=xml_data.encode("utf-8")
        )
        doc_id = self._created_id(response)
        if fill_file_uuid:
            content = content.replace(FILE_UUID.encode(), doc_id.encode())
        try:
            # The create POST doesn't apply metadata (the response always has
            # <metadata/>), so set it via the metadata endpoint, as the binary
            # upload path does.  Without this, documents get Heretto's default
            # status instead of the one the workflow chose.
            if metadata:
                await self._put_metadata(decision, doc_id, metadata, commit_params)
            if content:
                await self._request(
                    decision,
                    "PUT",
                    self._file_url(doc_id, "content"),
                    headers={"Content-Type": mime_type},
                    data=content,
                    params=commit_params,
                )
        except Exception as e:
            raise PartialCreateError(doc_id, e) from e
        return doc_id

    async def _create_by_upload(
        self,
        decision: Decision,
        folder_id: str,
        name: str,
        content: bytes,
        mime_type: str,
        metadata: Optional[Dict[str, str]],
        commit_params: Optional[Dict[str, str]],
    ) -> str:
        """Create a binary file as Heretto's web app does, so it is stored
        with its real type: the REST create stores every binary file as
        application/octet-stream. Then the metadata and the same content are
        written over REST, attached to the commit, which keeps the type."""
        folder = await self._resource_path(folder_id)
        try:
            doc_id = await self._web_upload(decision, folder, name, content, mime_type)
        except UploadStoredError as e:
            raise PartialCreateError(e.stored[0], e, False, e.stored[1:]) from e
        try:
            # A name taken since the caller's check is stored as name_1.ext
            # (seen live): don't write to a file under a name nobody asked for.
            stored = await self._resource_path(doc_id)
            if stored != folder + (name,):
                raise ContentError(
                    f"the name was taken, so Heretto stored it as {stored[-1]!r}"
                )
            if metadata:
                await self._put_metadata(decision, doc_id, metadata, commit_params)
            await self._request(
                decision,
                "PUT",
                self._file_url(doc_id, "content"),
                headers={"Content-Type": mime_type},
                data=content,
                params=commit_params,
            )
        except Exception as e:
            raise PartialCreateError(doc_id, e, empty=False) from e
        return doc_id

    async def set_file_type(
        self, document_id: str, name: str, content: bytes, mime_type: str
    ) -> None:
        """Replace a binary file's content as Heretto's web app does, which
        stores it with its real type: the only way found to correct a file
        stored as application/octet-stream. ``name`` must be the file's stored
        name. Not attached to a commit; write the content over REST in the
        commit afterwards (that keeps the type)."""
        if mime_type not in BINARY_TYPES.values():
            raise ContentError(f"{mime_type} isn't a binary type")
        if not web_upload_name(name):
            raise ContentError(f"{name!r} can't be replaced by a web upload")
        decision = await self._authorize("update_document_content", document_id)
        path = await self._resource_path(document_id)
        if path[-1] != name:
            raise ContentError(f"{document_id} is not named {name!r}")
        uploaded = await self._web_upload(
            decision, path[:-1], name, content, mime_type, overwrite=True
        )
        if uploaded != document_id:
            raise RuntimeError(
                f"Heretto stored the upload as {uploaded} instead of replacing "
                f"{document_id}"
            )

    async def _web_upload(
        self,
        decision: Decision,
        folder: Path,
        name: str,
        content: bytes,
        mime_type: str,
        overwrite: bool = False,
    ) -> str:
        """One file through the web app's upload route; returns its id.

        ``commit=false``: the caller records the write in its own commit.
        Heretto answers 200 with the files it stored and the ones it refused.
        """
        org = self.settings.heretto_org
        location = f"/db/organizations/{org}/repositories/{'/'.join(folder)}"
        multipart = httpx.Request(
            "POST", "http://upload", files={"files": (name, content, mime_type)}
        )
        body_bytes = multipart.read()
        # Heretto allows only a few uploads at once per session and refuses
        # the rest with 412 "too many open requests" before doing anything
        # (seen live, 2026-11-30): send one at a time, and retry only that
        # refusal, briefly. Any other 412 is the upload failing: not retried.
        if getattr(self, "_upload_turn", None) is None:
            self._upload_turn = asyncio.Lock()
        async with self._upload_turn:
            for attempt in range(UPLOAD_BUSY_RETRIES + 1):
                try:
                    response = await self._request(
                        decision,
                        "POST",
                        f"{self.settings.base_url}/ezdnxtgen/database-upload",
                        headers={
                            "Content-Type": multipart.headers["Content-Type"],
                            "Accept": "application/json",
                        },
                        data=body_bytes,
                        params={
                            "location": location,
                            "manifest": "false",
                            "forceUnzip": "[]",
                            "overwrite": f"[{name}]" if overwrite else "[]",
                            "client-upload-id": str(uuid.uuid4()),
                            "commit": "false",
                        },
                    )
                    break
                except httpx.HTTPStatusError as e:
                    busy = (
                        e.response.status_code == 412
                        and "too many open requests" in e.response.text
                    )
                    if not busy or attempt == UPLOAD_BUSY_RETRIES:
                        raise
                    await asyncio.sleep(UPLOAD_BUSY_WAIT * (attempt + 1))
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        uploaded = body.get("uploaded-files") or []
        refused = body.get("exceptions") or {}
        if refused or len(uploaded) != 1 or not isinstance(uploaded[0], str):
            detail = json.dumps(refused)[:300] if refused else "no file id returned"
            if not refused and uploaded:
                detail = f"{len(uploaded)} files stored"
            message = f"Heretto refused the upload of {name!r}: {detail}"
            stored = tuple(
                i for i in uploaded if isinstance(i, str) and _RESOURCE_ID.fullmatch(i)
            )
            if stored:
                # Something was stored anyway: say what, so it's recorded.
                raise UploadStoredError(message, stored)
            raise ContentError(message)
        _check_id(uploaded[0])
        return uploaded[0]

    async def update_document_content(
        self,
        document_id: str,
        content: bytes,
        mime_type: str = "application/xml",
        commit_id: Optional[str] = None,
    ) -> None:
        """Update document content, optionally as part of an open commit."""
        params = _commit_params(commit_id)
        decision = await self._authorize("update_document_content", document_id)
        url = self._file_url(document_id, "content")
        headers = {"Content-Type": mime_type}
        await self._request(
            decision, "PUT", url, headers=headers, data=content, params=params
        )

    async def update_metadata(
        self,
        document_id: str,
        metadata: Dict[str, str],
        commit_id: Optional[str] = None,
    ) -> None:
        """Update document metadata, optionally as part of an open commit."""
        params = _commit_params(commit_id)
        decision = await self._authorize("update_metadata", document_id)
        await self._put_metadata(decision, document_id, metadata, params)

    async def _put_metadata(
        self,
        decision: Decision,
        document_id: str,
        metadata: Dict[str, str],
        params: Optional[Dict[str, str]],
    ) -> None:
        url = self._file_url(document_id, "metadata")

        # Build XML request body
        root = ET.Element("metadata")
        for key, value in metadata.items():
            meta = ET.SubElement(root, "meta", name=key)
            meta.text = value

        xml_data = ET.tostring(root, encoding="unicode")
        headers = {"Content-Type": "application/xml"}
        await self._request(
            decision,
            "PUT",
            url,
            headers=headers,
            data=xml_data.encode("utf-8"),
            params=params,
        )

    # Commit Operations

    async def open_commit(self, message: Optional[str] = None) -> str:
        """Open a commit and return its UUID.

        Pass the UUID as ``commit_id`` to content and metadata writes, then call
        ``finalize_commit``. There is no way to abandon an open commit.
        """
        decision = await self._authorize("open_commit")
        body = {"message": message} if message else {}
        response = await self._request(
            decision,
            "POST",
            f"{self.settings.api_url}/commits/",
            headers={"Accept": "application/json"},
            json_data=body,
        )
        commit_id = response.json().get("uuid")
        if not commit_id:
            raise ValueError("Commit opened but the response had no uuid")
        return commit_id

    async def finalize_commit(
        self, commit_id: str, message: Optional[str] = None
    ) -> None:
        """Finalize a commit so it appears in the activity feed and history."""
        commit_id = _valid_commit_id(commit_id)
        decision = await self._authorize("finalize_commit")
        await self._request(
            decision,
            "POST",
            f"{self.settings.api_url}/commits/{commit_id}",
            json_data={"message": message} if message else {},
        )

    async def get_document_bundle(
        self,
        document_id: str,
        filter_uuid: Optional[str] = None,
        locale: Optional[str] = None,
    ) -> bytes:
        """Get document bundle as ZIP.

        A bundle delivers the content of every dependency, so when access varies
        by path it is refused unless each dependency's content could be read on
        its own (scope access and deny lists both apply).
        """
        check_dependencies = (
            self.policy.reads_restricted()
            or self.policy.path_sensitive("get_document_bundle")
            or self.policy.path_sensitive("get_document_content")
        )
        path = await self._resource_path(document_id) if check_dependencies else None
        decision = await self._authorize("get_document_bundle", document_id, path)
        if check_dependencies:
            if not self.policy.check("get_document_content", path).allowed:
                raise PolicyDenied(
                    "Policy does not allow reading this document's content"
                )
            if not await self._dependencies_allow(
                document_id, path, ("get_document_content", "get_document_bundle")
            ):
                raise PolicyDenied(
                    "Bundle includes dependencies outside what this policy "
                    "allows to be read"
                )

        url = self._file_url(document_id, "bundle")
        params = {}
        if filter_uuid is not None:
            params["filter"] = _check_id(filter_uuid, "filter id")
        if locale:
            params["locale"] = locale

        response = await self._request(decision, "GET", url, params=params)
        return response.content

    async def _dependencies_allow(
        self, document_id: str, path: Path, ops: tuple[str, ...]
    ) -> bool:
        """Whether the policy allows ``ops`` on every dependency of a document."""
        deps = ET.fromstring(
            await self._system_get(self._file_url(document_id, "links", "dependencies"))
        )
        for dep in deps:
            dep_path = self._dependency_path(path, dep)
            if dep_path is None or not all(
                self.policy.check(op, dep_path).allowed for op in ops
            ):
                return False
        return True

    async def get_published_document(self, output_id: str) -> bytes:
        """Download published output.

        Output isn't tied to a path the policy can check, so it is refused
        wherever reading content depends on the path.
        """
        if self.policy.path_sensitive("get_document_content"):
            raise PolicyDenied(
                "Published output can't be downloaded while content reads are "
                "limited by path"
            )
        decision = await self._authorize("get_published_document")
        url = self._file_url(output_id, "download")
        response = await self._request(decision, "GET", url)
        return response.content

    # Folder Operations

    async def get_folder(self, folder_id: str) -> Dict[str, Any]:
        """Get folder contents.

        When reads are scoped, children outside the readable scope are omitted.
        """
        decision = await self._authorize("get_folder", folder_id)
        # A folder UUID identifies one location (branch included), so the
        # branch-scoped endpoint adds nothing.
        url = self._file_url(folder_id)

        response = await self._request(decision, "GET", url)
        root = ET.fromstring(response.text)
        if self.policy.reads_restricted():
            folder_path = self._path_from_xmldb_uri(root.findtext("xmldb-uri"))
            if not self.policy.can_read(folder_path):
                raise PolicyDenied("Policy does not allow reading this folder")
            self._filter_children(root)
        return self._element_to_dict(root)

    def _filter_children(self, root: ET.Element) -> None:
        """Remove listed children outside the readable scope."""
        children = root.find("children")
        if children is None:
            return
        folder_path = self._path_from_xmldb_uri(root.findtext("xmldb-uri"))
        for child in list(children):
            name = child.get("name")
            child_path = folder_path + (name,) if name and "/" not in name else None
            if not self._readable(child_path):
                children.remove(child)

    async def create_folder(
        self,
        parent_folder_id: str,
        name: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> str:
        """Create a new folder."""
        path = None
        if self.policy.path_sensitive("create_folder"):
            path = await self._resource_path(parent_folder_id) + (
                self._child_name(name),
            )
        decision = await self._authorize("create_folder", parent_folder_id, path)
        url = self._file_url(parent_folder_id)

        # Build XML request body
        root = ET.Element("folder")
        ET.SubElement(root, "name").text = name

        if metadata:
            meta_elem = ET.SubElement(root, "metadata")
            for key, value in metadata.items():
                meta = ET.SubElement(meta_elem, "meta", name=key)
                meta.text = value

        xml_data = ET.tostring(root, encoding="unicode")
        headers = {"Content-Type": "application/xml"}
        response = await self._request(
            decision, "POST", url, headers=headers, data=xml_data.encode("utf-8")
        )
        return self._created_id(response)

    # Lock Operations

    async def get_lock(self, resource_id: str) -> Optional[Dict[str, str]]:
        """Get lock information for a resource."""
        decision = await self._authorize("get_lock", resource_id)
        url = self._file_url(resource_id, "lock")
        response = await self._request(decision, "GET", url)
        lock = self._parse_xml_response(response.text)
        # An unlocked resource returns an empty <lock />.
        return lock if lock.get("locking-user") else None

    async def add_lock(self, resource_id: str) -> None:
        """Lock a resource for editing."""
        decision = await self._authorize("add_lock", resource_id)
        url = self._file_url(resource_id, "lock")
        lock = ET.Element("lock", {"locking-user": self.settings.auth_account})
        await self._request(
            decision,
            "POST",
            url,
            headers={"Content-Type": "application/xml"},
            data=ET.tostring(lock),
        )

    async def remove_lock(self, resource_id: str) -> None:
        """Remove lock from a resource."""
        decision = await self._authorize("remove_lock", resource_id)
        url = self._file_url(resource_id, "lock")
        await self._request(decision, "DELETE", url)

    # Link Operations

    def _dependency_path(self, base: Optional[Path], dep: ET.Element) -> Optional[Path]:
        """Path of a dependency, from its URI relative to the resource's folder."""
        rel = dep.get("relative-uri")
        if base is None or not rel:
            return None
        # A URI reference: drop query and fragment, then decode, so an encoded
        # name can't slip past a scope that names it plainly.
        rel = unquote(re.split(r"[?#]", rel, maxsplit=1)[0])
        rel = unicodedata.normalize("NFC", rel)
        if not rel or rel.startswith("/") or "\\" in rel:
            return None
        joined = posixpath.normpath(posixpath.join("/".join(base[:-1]), rel))
        if joined.startswith(".."):
            return None
        return self._try_path(joined)

    async def get_dependencies(self, resource_id: str) -> List[Dict[str, Any]]:
        """Get resource dependencies.

        When reads are scoped, dependencies outside the readable scope are omitted.
        """
        path = None
        if self.policy.path_sensitive("get_dependencies") or (
            self.policy.reads_restricted()
        ):
            path = await self._resource_path(resource_id)
        decision = await self._authorize("get_dependencies", resource_id, path)
        url = self._file_url(resource_id, "links", "dependencies")
        response = await self._request(decision, "GET", url)
        root = ET.fromstring(response.text)
        if self.policy.reads_restricted():
            for dep in list(root):
                if not self._readable(self._dependency_path(path, dep)):
                    root.remove(dep)
        return [self._element_to_dict(child) for child in root]

    async def get_inbound_links(self, resource_id: str) -> List[Dict[str, Any]]:
        """Get inbound links (where used).

        When reads are scoped, links from files outside the readable scope are
        omitted.
        """
        decision = await self._authorize("get_inbound_links", resource_id)
        url = self._file_url(resource_id, "links", "inbound")
        response = await self._request(decision, "GET", url)
        root = ET.fromstring(response.text)
        if self.policy.reads_restricted():
            for link in list(root):
                if not self._readable(self._try_path(link.get("source-file-uri"))):
                    root.remove(link)
        return [self._element_to_dict(child) for child in root]

    # Branch and Release Operations

    async def get_branches(
        self, policy: Optional[Policy] = None
    ) -> List[Dict[str, Any]]:
        """Get all branches.

        When reads are scoped, only branches and repositories containing
        readable content are listed. ``policy`` replaces the client's own, for
        the access picker, which shows what the administrator's settings allow.
        """
        policy = policy or self.policy
        decision = policy.check("get_branches")
        if not decision.allowed:
            raise PolicyDenied(decision.reason)
        url = f"{self.settings.api_url}/branches/"
        response = await self._request(decision, "GET", url)
        root = ET.fromstring(response.text)
        if policy.reads_restricted():
            for branch in list(root):
                name = branch.get("name", "")
                if not name or "/" in name or not policy.can_read_under((name,)):
                    root.remove(branch)
                    continue
                for repo in list(branch):
                    repo_name = repo.get("name", "")
                    if (
                        not repo_name
                        or "/" in repo_name
                        or not policy.can_read_under((name, repo_name))
                    ):
                        branch.remove(repo)
        return [self._element_to_dict(child) for child in root]

    async def find_folders(
        self, policy: Policy, within: str, query: str, limit: int = 50
    ) -> List[str]:
        """Paths of folders under ``within`` whose names match ``query``, for the
        access picker. Only folders ``policy`` lets the user read are returned."""
        _check_query(query)
        decision = policy.check("search")
        if not decision.allowed:
            raise PolicyDenied(decision.reason)
        folder_path = None if re.search(r"[%\\]", within) else self._try_path(within)
        if folder_path is None or not policy.can_read_under(folder_path):
            raise PolicyDenied(f"Not a folder you can choose: {within}")
        response = await self._request(
            decision,
            "POST",
            self.settings.search_url,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            json_data={
                "queryString": query,
                "startOffset": 0,
                "endOffset": limit,
                "sort": "FILENAME_ASC",
                "searchResultType": "FOLDERS_ONLY",
                "foldersToSearch": {self._search_folder_uri(folder_path): True},
            },
        )
        paths = []
        for hit in response.json().get("hits") or []:
            path = self._try_path((hit.get("fileEntity") or {}).get("URI"))
            if (
                path is not None
                and is_within(path, folder_path)
                and policy.can_read(path)
            ):
                paths.append("/".join(path))
        return paths

    async def get_releases(
        self, resource_id: str, include_deprecated: bool = False
    ) -> Dict[str, Any]:
        """Get releases for a resource."""
        decision = await self._authorize("get_releases", resource_id)
        url = self._file_url(resource_id, "releases")
        params = {}
        if include_deprecated:
            params["withDepreciated"] = "true"

        response = await self._request(
            decision, "GET", url, params=params, headers={"Accept": "application/json"}
        )
        return response.json()

    # Search Operations

    def _search_folder_uri(self, path: Path) -> str:
        org = self.settings.heretto_org
        return f"/db/organizations/{org}/repositories/{'/'.join(path)}/"

    # Review store: Review panel comments, plain REST with the API token

    def _store_url(self, *parts: str) -> str:
        return "/".join([f"{self.settings.base_url}/ezdnxtgen/api", *parts])

    async def _comment(self, operation: str, document_id: str, comment_id: str):
        """The policy decision for acting on a comment, once the comment is
        shown to belong to the document. The API takes only a comment ID, which
        the policy can't place, so the document is what it checks."""
        decision, _ = await self._comment_record(operation, document_id, comment_id)
        return decision

    async def _comment_record(self, operation: str, document_id: str, comment_id: str):
        decision = await self._authorize(operation, document_id)
        _check_id(comment_id, "comment id")
        for record in await self.get_comments(document_id):
            if record["id"] == comment_id:
                return decision, record
        raise ContentError(f"Comment {comment_id} isn't on {document_id}")

    async def get_comment(
        self, document_id: str, comment_id: str, operation: str = "get_comments"
    ) -> Dict[str, Any]:
        """One record on the document, once ``operation`` is allowed there:
        checking before a multi-step action that the last step will be."""
        return (await self._comment_record(operation, document_id, comment_id))[1]

    async def get_comments(self, document_id: str) -> List[Dict[str, Any]]:
        """Comments and tracked-change records, with text, replies and status."""
        decision = await self._authorize("get_comments", document_id)
        url = self._store_url("file", _check_id(document_id), "comments")
        response = await self._request(decision, "GET", url)
        return parse_records(response.text)

    async def add_comment(
        self, document_id: str, text: str, quote: str, record_type: str = "comment"
    ) -> Dict[str, Any]:
        """Create a comment in the store, or with ``record_type``
        "tracked_change" a suggestion's card. Heretto chooses its ID (it
        ignores one sent), and anchoring it in the content is up to the
        caller. The record is always by this account: no user is sent."""
        if record_type not in ("comment", CARD):
            raise ContentError(f"Unknown review record type {record_type!r}")
        decision = await self._authorize("add_comment", document_id)
        body = (
            f'<record type="{record_type}"><comment>{escape(text)}</comment>'
            f"<original_text>{escape(quote)}</original_text></record>"
        )
        response = await self._request(
            decision,
            "POST",
            self._store_url("file", _check_id(document_id), "comments"),
            headers={"Content-Type": "application/xml"},
            data=body.encode("utf-8"),
        )
        return parse_record(response.text)

    async def update_card(
        self, document_id: str, card_id: str, label: str, excerpt: str, owner: str
    ) -> Dict[str, Any]:
        """Change the label and excerpt of one of ``owner``'s suggestion cards,
        as Heretto's editor does when a suggestion grows or shrinks
        (ReviewModelContainer.updateReviewRecord, GWT UpdateReviewRecord).

        Over REST that's PUT /comments/update, which rewrites whatever the body
        says (type, author, archived) on any record, with no ownership check.
        So it is used only here, narrowly: the record must be on the document,
        a ``tracked_change`` card by ``owner``; the body sends back its id,
        type, user and archived flag exactly as stored; and the record is read
        again. CardChanged if anything but the label and excerpt changed;
        ContentError if they didn't change."""
        decision = await self._authorize("add_comment", document_id)
        _check_id(card_id, "comment id")
        read = await self._authorize("get_comments", document_id)
        url = self._store_url("file", _check_id(document_id), "comments")

        async def stored() -> Optional[ET.Element]:
            return raw_record((await self._request(read, "GET", url)).text, card_id)

        element = await stored()
        if element is None:
            raise ContentError(f"Comment {card_id} isn't on {document_id}")
        before = record_of(element)
        if before["type"] != CARD or (before["author"] or "").casefold() != (
            owner.casefold()
        ):
            raise ContentError(
                f"Record {card_id} isn't a suggestion card by {owner}; only this "
                "account's own cards are updated"
            )
        await self._request(
            decision,
            "PUT",
            self._store_url("comments", "update"),
            headers={"Content-Type": "application/xml"},
            data=card_update(element, label, excerpt),
        )
        element = await stored()
        if element is None:
            raise CardChanged(
                f"Card {card_id} is no longer in Heretto's review store after "
                "updating its text"
            )
        after = record_of(element)
        changed = sorted(
            k
            for k in before
            if k not in ("text", "quote", "in_content") and after[k] != before[k]
        )
        if changed:
            raise CardChanged(
                f"Updating card {card_id}'s text also changed its "
                f"{', '.join(changed)} in Heretto's review store (before: "
                + ", ".join(f"{k}={before[k]!r}" for k in changed)
                + "; after: "
                + ", ".join(f"{k}={after[k]!r}" for k in changed)
                + ")"
            )
        if (after["text"], after["quote"]) != (label, excerpt):
            raise ContentError(f"Heretto didn't confirm the update of card {card_id}")
        return after

    async def add_comment_reply(
        self, document_id: str, comment_id: str, text: str
    ) -> Dict[str, Any]:
        decision = await self._comment("add_comment_reply", document_id, comment_id)
        response = await self._request(
            decision,
            "POST",
            self._store_url("comments", comment_id, "replies", ""),
            headers={"Content-Type": "application/xml"},
            data=f"<reply>{escape(text)}</reply>".encode("utf-8"),
        )
        return parse_reply(response.text)

    async def set_comment_status(
        self, document_id: str, comment_id: str, status: str
    ) -> Dict[str, Any]:
        """Change a record's status, confirmed by the response or, if that's
        empty, by reading the store again. The store archives a record whose
        status is set to "closed" and unarchives it for any other status."""
        if status not in STATUSES:
            raise ContentError(
                f"Unknown status {status!r}: use one of {sorted(STATUSES)}"
            )
        decision = await self._comment("set_comment_status", document_id, comment_id)
        response = await self._request(
            decision,
            "POST",
            self._store_url("comments", comment_id, "status"),
            params={"status": status},
        )

        def done(record) -> bool:
            return (
                record is not None
                and record["status"] == status
                and record["archived"] == (status == ARCHIVED)
            )

        try:
            record = parse_record(response.text)
        except ContentError:
            record = None
        if not done(record):
            record = next(
                (
                    c
                    for c in await self.get_comments(document_id)
                    if c["id"] == comment_id
                ),
                None,
            )
            if not done(record):
                raise ContentError(
                    f"Heretto didn't confirm the status change of {comment_id}"
                )
        return record

    async def delete_comment(self, document_id: str, comment_id: str) -> None:
        """Remove a comment, confirmed by reading the store again: the API
        answers with an empty 200 either way."""
        decision = await self._comment("delete_comment", document_id, comment_id)
        await self._request(
            decision, "DELETE", self._store_url("comments", comment_id, "delete")
        )
        if any(c["id"] == comment_id for c in await self.get_comments(document_id)):
            raise ContentError(f"Heretto didn't remove comment {comment_id}")

    # The organization's configuration: statuses, content types, templates

    async def org_config(self, refresh: bool = False) -> OrgConfig:
        """The organization's statuses, content types and templates, loaded
        once and kept for the server process (``refresh`` loads them again).

        The server follows these rules whatever the agent's policy, so they're
        read like the policy's own lookups, not as an agent operation. An
        endpoint that answers 403 or 404 (a restricted account or an older
        instance) leaves the configuration unavailable, and the rules that need
        it are skipped. A refused sign-in (401) stops everything, as for any
        request. Other failures (no connection, 5xx, other 4xx such as 429 or
        408, an answer that isn't JSON or isn't in the expected form) are
        raised and nothing is cached, so
        the write that needed the configuration is refused and the next use
        tries again.
        """
        if self._org_config is not None and not refresh:
            return self._org_config
        loaded = []
        for name in ("editor-config", "create-files-config"):
            response = await self._send(
                "GET",
                self._store_url("config", name),
                headers={**self.headers, "Accept": "application/json"},
            )
            if response.status_code in (403, 404):
                self._org_config = OrgConfig(
                    unavailable=(
                        f"Heretto's {name} answered HTTP {response.status_code}"
                    )
                )
                return self._org_config
            response.raise_for_status()
            try:
                loaded.append(response.json())
            except ValueError:
                raise ContentError(
                    f"Heretto's {name} answered with something that isn't JSON"
                ) from None
        try:
            statuses, types = parse_editor_config(loaded[0])
            templates = parse_create_files_config(loaded[1])
        except (ValueError, TypeError, AttributeError) as e:
            # Not cached: like a failed request, the write that needed it is
            # refused and the next use tries again.
            raise ContentError(
                f"Heretto's configuration has a form this server doesn't expect "
                f"({e}), so its per-status editing rules can't be checked"
            ) from None
        if not statuses:
            self._org_config = OrgConfig(
                content_types=types,
                templates=templates,
                unavailable="Heretto listed no statuses",
            )
        else:
            self._org_config = OrgConfig(statuses, types, templates)
        return self._org_config

    async def list_templates(self) -> List[Template]:
        """The templates Heretto offers when creating a document."""
        await self._authorize("get_configuration")
        config = await self.org_config()
        if config.unavailable and not config.templates:
            raise ContentError(
                f"The organization's templates can't be read ({config.unavailable})"
            )
        return list(config.templates)

    async def get_template(self, wanted: str) -> tuple[Template, bytes]:
        """A template, by label or ID, and its content.

        Templates usually live outside the folders an agent may read (in
        master/__configuration), so this reads only the exact files Heretto
        lists as templates, whatever the policy's path scopes say; anything
        else is refused before a request is sent.
        """
        decision = await self._authorize("get_template")
        config = await self.org_config()
        if config.unavailable and not config.templates:
            raise ContentError(
                f"The organization's templates can't be read ({config.unavailable})"
            )
        template = config.template(wanted)
        # Only an ID Heretto listed, so no other file can be read this way.
        if not any(t.id == template.id for t in config.templates):
            raise PolicyDenied("Only templates Heretto lists can be read this way")
        response = await self._request(
            decision, "GET", self._file_url(template.id, "content")
        )
        return template, response.content

    # Quality and insights reports

    def _insights_url(self, path: str) -> str:
        return self._store_url("turbo", "proxy", "insights", path)

    def _reads_report(self, url: str) -> bool:
        """Whether a POST is one of the report reads, and nothing else there."""
        base = self._insights_url("")
        if not url.startswith(base):
            return False
        rest = url[len(base) :]
        return rest in REPORT_POSTS

    def _reports_scoped(self) -> bool:
        return self.policy.reads_restricted() or any(
            self.policy.path_sensitive(op) for op in REPORT_READS
        )

    async def _report_target(self, resource_id: str, scope: str) -> tuple:
        """Authorize a report on a folder or map: (decision, scoped).

        While reads depend on the path, a report could show content the agent
        can't read, so the folder must be readable throughout, and a map and
        everything it pulls in must be readable.
        """
        if scope not in QUALITY_SCOPES:
            raise ValueError(f"scope must be one of {sorted(QUALITY_SCOPES)}")
        _check_id(resource_id)
        scoped = self._reports_scoped()
        path = None
        if scoped:
            root = ET.fromstring(await self._system_get(self._file_url(resource_id)))
            path = self._path_from_xmldb_uri(root.findtext("xmldb-uri"))
            if (root.tag == "folder") != (scope == "FOLDER"):
                raise ValueError(f"{resource_id} isn't a {scope.lower()}")
        decision = await self._authorize("get_quality_report", resource_id, path)
        if scoped:
            if not all(self.policy.permits_all_under(op, path) for op in REPORT_READS):
                raise PolicyDenied(
                    "Policy does not allow reading all of this folder, so its "
                    "reports could show content you can't read. Ask for a report "
                    "on a folder or map you can read in full"
                )
            if scope == "MAP" and not await self._dependencies_allow(
                resource_id, path, REPORT_READS
            ):
                raise PolicyDenied(
                    "This map uses content outside what this policy allows to be "
                    "read, so its reports could show it"
                )
        return decision, scoped

    async def _readable_ids(self, ids) -> set:
        """The resource IDs whose content the policy allows reading."""
        readable = set()
        for resource_id in set(ids):
            try:
                path = await self._resource_path(_check_id(resource_id))
            except (ValueError, PolicyDenied, httpx.HTTPStatusError):
                continue
            if all(self.policy.check(op, path).allowed for op in REPORT_READS):
                readable.add(resource_id)
        return readable

    async def insights_report(
        self,
        report: str,
        resource_id: str,
        scope: Optional[str] = None,
        kind: Optional[str] = None,
        page: int = 0,
        size: int = 25,
    ) -> Dict[str, Any]:
        """One page of an insights report on a folder or map.

        While reads are scoped, content_detail rows are filtered to readable
        files (as quality report rows are), and the reuse reports are refused:
        they compare the scope's content with content wherever it is reused,
        and their rows can't be checked one by one.
        """
        if not 1 <= size <= MAX_REPORT_PAGE:
            raise ValueError(f"size must be 1 to {MAX_REPORT_PAGE}")
        if report not in SCOPED_REPORTS:
            raise ValueError(f"Unknown report {report!r}")
        path = SCOPED_REPORTS[report]
        if report == "reuse_keys":
            if kind not in KEY_KINDS:
                raise ValueError(f"kind must be one of {sorted(KEY_KINDS)}")
            path = f"{path}/{kind}"
        decision, scoped = await self._report_target(resource_id, scope)
        if scoped and report != "content_detail":
            raise PolicyDenied(
                "The reuse reports can name and quote content from outside the "
                "folder or map, so they aren't available while reads are "
                "limited by path"
            )
        response = await self._request(
            decision,
            "POST",
            self._insights_url(path),
            headers=JSON_HEADERS,
            params={"page": str(page), "size": str(size)},
            json_data={"context": {"type": scope, "id": resource_id}},
        )
        result = response.json()
        if scoped:
            # A second check, as for quality rows: each row's file must be
            # readable on its own.
            rows = result.get("content") if isinstance(result, dict) else None
            if not isinstance(rows, list):
                raise PolicyDenied("The report has no rows to check against the policy")
            rows = [r for r in rows if isinstance(r, dict)]
            readable = await self._readable_ids(
                r["resourceUuid"]
                for r in rows
                if isinstance(r.get("resourceUuid"), str)
            )
            result["content"] = [r for r in rows if r.get("resourceUuid") in readable]
            result["resultsScopedByPolicy"] = True
        return result

    async def _quality_session(self, decision, resource_id: str, scope: str) -> dict:
        response = await self._request(
            decision,
            "POST",
            self._insights_url("quality/session"),
            headers=JSON_HEADERS,
            json_data={"context": {"type": scope, "id": resource_id}},
        )
        return response.json()

    async def _quality_read(self, decision, resource_id, scope, read):
        """Call ``read`` with a session, rebuilding it once if it has expired,
        as the sessions do after 30 minutes or on a server restart."""
        session = await self._quality_session(decision, resource_id, scope)
        try:
            return session, await read(session["sessionId"])
        except httpx.HTTPStatusError as error:
            if error.response.status_code != 404:
                raise
        session = await self._quality_session(decision, resource_id, scope)
        return session, await read(session["sessionId"])

    async def quality_report(
        self, resource_id: str, scope: str, page: int = 0, size: int = 25
    ) -> Dict[str, Any]:
        """One page of the quality report's issues, with totals."""
        if not 1 <= size <= MAX_REPORT_PAGE:
            raise ValueError(f"size must be 1 to {MAX_REPORT_PAGE}")
        decision, scoped = await self._report_target(resource_id, scope)

        async def read(session_id):
            response = await self._request(
                decision,
                "POST",
                self._insights_url("quality/issues"),
                headers=JSON_HEADERS,
                params={"page": str(page), "size": str(size)},
                json_data={"sessionId": session_id},
            )
            return response.json()

        session, issues = await self._quality_read(decision, resource_id, scope, read)
        rows = issues.get("content", [])
        result = {
            "branch": session.get("branchName"),
            "total_issues": session.get("totalIssues"),
            "total_resources": session.get("totalResources"),
            "page": issues.get("page"),
            "issues": rows,
        }
        if scoped:
            # A second check: every row's file must be readable on its own.
            readable = await self._readable_ids(r.get("resourceUuid") for r in rows)
            result["issues"] = [r for r in rows if r.get("resourceUuid") in readable]
            result["resultsScopedByPolicy"] = True
        return result

    async def content_overview(self, resource_id: str, scope: str) -> Dict[str, Any]:
        """Counts of a folder's or map's files, folders, words and content types."""
        decision, _ = await self._report_target(resource_id, scope)
        response = await self._request(
            decision,
            "GET",
            self._insights_url("overview"),
            headers=JSON_HEADERS,
            params={"type": scope, "id": resource_id},
        )
        return response.json()

    async def quality_report_csv(self, resource_id: str, scope: str) -> str:
        """Every issue in the report, as CSV."""
        decision, scoped = await self._report_target(resource_id, scope)

        async def read(session_id):
            response = await self._request(
                decision,
                "POST",
                self._insights_url("quality/export/csv"),
                headers={**JSON_HEADERS, "Accept": "text/csv"},
                json_data={
                    "sessionId": session_id,
                    "filters": [],
                    "columns": [
                        {"id": key, "displayName": name}
                        for key, name in QUALITY_COLUMNS
                    ],
                },
            )
            return response.text

        text = (await self._quality_read(decision, resource_id, scope, read))[1]
        return await self._readable_csv(text) if scoped else text

    async def _readable_csv(self, text: str) -> str:
        """The CSV with only rows whose file is readable."""
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            return text
        header, body = rows[0], rows[1:]
        column = dict(QUALITY_COLUMNS)["resourceUuid"]
        if column not in header:
            raise PolicyDenied(
                "The report has no document IDs to check against the policy"
            )
        at = header.index(column)
        readable = await self._readable_ids(r[at] for r in body if len(r) > at)
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(r for r in body if len(r) > at and r[at] in readable)
        return out.getvalue()

    # Localization (v2 API)

    def _l10n_url(self, *parts: str) -> str:
        """A URL under the v2 localization-jobs API.

        Action routes there (``:startXtmProject``, ``:mark-current``,
        ``:rebuild-cache-from-tm``) end in a colon form; no part may hold one,
        so nothing here can reach them.
        """
        for part in parts:
            if ":" in part or "/" in part or part in (".", ".."):
                raise ValueError(f"Invalid localization path part {part!r}")
        return "/".join([self.settings.l10n_url, *parts])

    async def _l10n_get(self, decision: Decision, *parts: str, params=None) -> Any:
        response = await self._request(
            decision,
            "GET",
            self._l10n_url(*parts),
            headers={"Accept": "application/json"},
            params=params,
        )
        return response.json() if response.content else None

    async def _system_locales(self, decision: Decision) -> List[Dict[str, Any]]:
        data = await self._l10n_get(decision, "system-locales")
        return [
            {"locale": d.get("localeName"), "name": d.get("localeDisplayName")}
            for d in data or []
            if d.get("localeName")
        ]

    async def list_locales(self) -> List[Dict[str, Any]]:
        """The locales Heretto can translate into: code and display name."""
        decision = await self._authorize("list_locales")
        return await self._system_locales(decision)

    async def _check_locales(self, decision: Decision, locales: List[str]) -> List[str]:
        """The locales as Heretto names them, refusing any it doesn't know.

        Heretto answers for an unknown locale as if it were merely untranslated,
        so a typo would otherwise look like missing translations.
        """
        known = {
            entry["locale"].lower(): entry["locale"]
            for entry in await self._system_locales(decision)
        }
        unknown = [loc for loc in locales if loc.lower() not in known]
        if unknown:
            raise ValueError(
                f"Unknown locale(s) {unknown}; list_locales shows the ones Heretto has"
            )
        return [known[loc.lower()] for loc in locales]

    async def localization_status(
        self, resource_id: str, locale: Optional[str] = None
    ) -> Dict[str, Any]:
        """Each locale's translation status for a document and what it uses.

        Heretto's dependency list for a locale leaves out documents that have
        never been translated, so they are found by comparing it with the
        document's own dependencies. While reads depend on the path, a document
        that uses anything the agent can't read is refused, and rows are
        filtered to readable documents as well.
        """
        _check_id(resource_id)
        op = "get_localization_status"
        scoped = self.policy.reads_restricted() or self.policy.path_sensitive(op)
        path = await self._resource_path(resource_id) if scoped else None
        decision = await self._authorize(op, resource_id, path)

        response = await self._request(
            decision, "GET", self._file_url(resource_id, "links", "dependencies")
        )
        deps_root = ET.fromstring(response.text)
        base = path or self._try_path(deps_root.get("target-resource-uri"))
        uses = []  # (id, path) of everything the document uses
        for dep in deps_root:
            dep_path = self._dependency_path(base, dep)
            if scoped and (
                dep_path is None or not self.policy.check(op, dep_path).allowed
            ):
                raise PolicyDenied(
                    "This document uses content outside what this policy allows "
                    "to be read, so its translation status could show it"
                )
            dep_id = dep.get("id")
            if dep_id and dep_id != resource_id:
                uses.append((dep_id, dep_path))

        summaries = {
            (s.get("localeDto") or {}).get("localeName", "").lower(): s
            for s in await self._l10n_get(
                decision, "locales-status", params={"context-id": resource_id}
            )
            or []
        }
        if locale:
            locales = await self._check_locales(decision, [locale])
        else:
            locales = [
                (s.get("localeDto") or {}).get("localeName") for s in summaries.values()
            ]

        def readable(row_path: Optional[Path]) -> bool:
            return not scoped or (
                row_path is not None and self.policy.check(op, row_path).allowed
            )

        result_locales = []
        for code in locales:
            detail = await self._l10n_get(
                decision, "resources", resource_id, "locales", code, "detail"
            )
            translated = await self._l10n_get(
                decision, "resources", resource_id, "locales", code, "dependencies"
            )
            groups: Dict[str, List[Dict[str, Any]]] = {
                "out_of_date": [],
                "untranslated": [],
                "invalid": [],
                "current": [],
            }
            seen = {resource_id}
            for translation_id, entry in (translated or {}).items():
                file = entry.get("fileDto") or {}
                source_id = file.get("uuid")
                if not source_id or source_id in seen:
                    continue
                seen.add(source_id)
                row_path = self._try_path(file.get("uri"))
                if not readable(row_path):
                    continue
                status = entry.get("status") or "UNAVAILABLE"
                group = {
                    "CURRENT": "current",
                    "OUT_OF_DATE": "out_of_date",
                    "INVALID": "invalid",
                }.get(status, "untranslated")
                groups[group].append(
                    {
                        "id": source_id,
                        "path": "/".join(row_path) if row_path else None,
                        "title": file.get("title"),
                        "translation_id": translation_id,
                        "translated": _millis(entry.get("lastUpdated")),
                        "source_modified": _millis(file.get("lastModifiedDate")),
                    }
                )
            for dep_id, dep_path in uses:
                if dep_id in seen or not readable(dep_path):
                    continue
                seen.add(dep_id)
                groups["untranslated"].append(
                    {"id": dep_id, "path": "/".join(dep_path) if dep_path else None}
                )
            summary = summaries.get(code.lower()) or {}
            result_locales.append(
                {
                    "locale": code,
                    "name": (summary.get("localeDto") or {}).get("localeDisplayName"),
                    "status": (detail or {}).get("status"),
                    "translated": _millis((detail or {}).get("lastUpdated")),
                    "counts": {k: len(v) for k, v in groups.items()},
                    **groups,
                }
            )
        result: Dict[str, Any] = {
            "resource_id": resource_id,
            "path": "/".join(base) if base else None,
            "locales": result_locales,
        }
        if not result_locales:
            result["note"] = (
                "Nothing here has been translated yet. Pass a locale to see what "
                "a translation into it would need"
            )
        if scoped:
            result["resultsScopedByPolicy"] = True
        return result

    def _job_row(self, raw: Dict[str, Any], status: Optional[str]) -> Dict[str, Any]:
        job_path = self._try_path(raw.get("content"))
        return {
            "id": raw.get("id"),
            "type": (raw.get("type") or "").lower().replace("_", "") or None,
            "status": status,
            "resource_id": raw.get("resourceUuid"),
            "path": "/".join(job_path) if job_path else None,
            "locales": raw.get("locales"),
            "created": raw.get("createdTime"),
            "completed": raw.get("completed"),
            "due": _millis(raw.get("dueTime")),
            "manager": raw.get("manager"),
            "notes": raw.get("projectNotes"),
        }

    async def list_localization_jobs(
        self,
        resource_id: Optional[str] = None,
        statuses: Optional[List[str]] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        """Localization jobs, newest first, optionally for one document.

        Heretto's job records carry no status, and with no status filter it
        returns none, so each status is asked for in turn and labels its jobs.
        While reads are limited by path, only jobs on readable documents are
        listed.
        """
        if not 1 <= limit <= MAX_JOBS_LISTED:
            raise ValueError(f"limit must be 1 to {MAX_JOBS_LISTED}")
        statuses = statuses or list(JOB_STATUSES)
        bad = [s for s in statuses if s not in JOB_STATUSES]
        if bad:
            raise ValueError(f"Unknown job status {bad}; use {list(JOB_STATUSES)}")
        decision = await self._authorize("list_localization_jobs")
        restricted = self.policy.reads_restricted()
        params: List[tuple] = []
        if resource_id is not None:
            _check_id(resource_id)
            if restricted and not self._readable(
                await self._resource_path(resource_id)
            ):
                raise PolicyDenied("Policy does not allow reading that document")
            params.append(("context-id", resource_id))
        jobs: Dict[Any, Dict[str, Any]] = {}
        for status in statuses:
            data = await self._l10n_get(
                decision, params=[*params, ("status", status.upper())]
            )
            for raw in (data or {}).get("content") or []:
                jobs.setdefault(raw.get("id"), self._job_row(raw, status))
        rows = sorted(jobs.values(), key=lambda j: j["id"] or 0, reverse=True)
        if restricted:
            rows = [j for j in rows if self._readable(self._try_path(j["path"]))]
        return {
            "jobs": rows[:limit],
            "total": len(rows),
            **({"resultsScopedByPolicy": True} if restricted else {}),
        }

    async def create_localization_job(
        self,
        map_id: str,
        locales: List[str],
        job_type: str,
        notes: str = "",
    ) -> Dict[str, Any]:
        """Start a localization job on a map, managed by this account.

        Only package jobs are offered: XTM jobs hand content to an outside
        translation service, so they are refused here.
        """
        if job_type not in JOB_TYPES:
            raise PolicyDenied(
                f"Job type {job_type!r} isn't allowed; use one of {sorted(JOB_TYPES)}"
            )
        if not locales:
            raise ValueError("Name at least one locale")
        path = await self._resource_path(_check_id(map_id))
        decision = await self._authorize("create_localization_job", map_id, path)
        locales = list(dict.fromkeys(await self._check_locales(decision, locales)))
        org = self.settings.heretto_org
        response = await self._request(
            decision,
            "POST",
            self._l10n_url(),
            headers=JSON_HEADERS,
            json_data={
                "jobType": job_type,
                "contextUri": f"/db/organizations/{org}/repositories/{'/'.join(path)}",
                "manager": self.settings.auth_account,
                "locales": locales,
                "notes": notes,
                "localeJobFilesIncluded": "all",
                "xliffIncludeMatches": "false",
            },
        )
        return self._job_row(response.json(), "active")

    # Publishing (v2 API)

    def _publish_url(self, *parts: str) -> str:
        return "/".join([self.settings.publish_url, *parts])

    async def list_publishing_scenarios(self) -> List[Dict[str, Any]]:
        decision = await self._authorize("list_publishing_scenarios")
        response = await self._request(
            decision,
            "GET",
            self._publish_url("publishes", "scenarios"),
            headers={"Accept": "application/json"},
            params={"size": "100"},
        )
        data = response.json()
        return data.get("content", []) if isinstance(data, dict) else data

    async def get_scenario_parameters(self, scenario_id: int) -> List[Dict[str, Any]]:
        decision = await self._authorize("list_publishing_scenarios")
        response = await self._request(
            decision,
            "GET",
            self._publish_url(
                "publishes", "scenarios", str(int(scenario_id)), "parameters"
            ),
            headers={"Accept": "application/json"},
        )
        data = response.json()
        return data.get("content", []) if isinstance(data, dict) else data

    async def start_publish(
        self,
        map_id: str,
        scenario_id: int,
        parameters: Dict[str, str],
        description: str = "",
        locale: Optional[str] = None,
    ) -> str:
        """Start a publishing job for a map; returns the job ID.

        With a locale, Heretto publishes the map's translation: "locale" goes in
        the parameters, though no scenario lists it.
        """
        decision = await self._authorize("publish", map_id)
        if locale:
            (locale,) = await self._check_locales(decision, [locale])
            parameters = {**parameters, "locale": locale}
        response = await self._request(
            decision,
            "POST",
            self._publish_url("files", _check_id(map_id), "publishes"),
            headers={"Accept": "application/json"},
            # A list holding one name->value object; the {"name", "value"} form
            # is accepted but the job then fails.
            json_data={
                "scenario": int(scenario_id),
                "description": description,
                "parameters": [parameters] if parameters else [],
            },
        )
        return _check_id(response.json().get("jobId"), "job id")

    async def _check_job(self, decision: Decision, map_id: str, job_id: str) -> None:
        """Refuse a job that isn't in the map's own publishing history.

        Heretto finds a job by its ID alone: under any file ID in the URL, a
        job's status, log and output are returned (seen live, 2026-12-01), so
        authorizing the map in the URL proves nothing about the job.
        """
        checked = getattr(self, "_map_jobs", None)
        if checked is None:
            checked = self._map_jobs = set()
        if (map_id, job_id) in checked:
            return
        url = self._publish_url("files", _check_id(map_id), "publishes")
        for page in range(MAX_HISTORY_PAGES):
            response = await self._request(
                decision,
                "GET",
                url,
                headers={"Accept": "application/json"},
                params={"page": str(page), "size": str(HISTORY_PAGE_SIZE)},
            )
            data = response.json()
            rows = data.get("content") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                break
            if any(isinstance(r, dict) and r.get("jobId") == job_id for r in rows):
                checked.add((map_id, job_id))
                return
            total = data.get("totalPages")
            if not rows or not isinstance(total, int) or page + 1 >= total:
                break
        raise PolicyDenied(
            f"{job_id} isn't a publishing job of map {map_id} (or is older than "
            f"its last {MAX_HISTORY_PAGES * HISTORY_PAGE_SIZE} jobs)"
        )

    async def get_publish_job(self, map_id: str, job_id: str) -> Dict[str, Any]:
        decision = await self._authorize("get_publish_job", map_id)
        await self._check_job(decision, map_id, _check_id(job_id, "job id"))
        response = await self._request(
            decision,
            "GET",
            self._publish_url(
                "files", _check_id(map_id), "publishes", _check_id(job_id, "job id")
            ),
            headers={"Accept": "application/json"},
        )
        return response.json()

    async def get_publish_log(self, map_id: str, job_id: str) -> Optional[str]:
        """A job's DITA-OT log, to explain a failure; None if it has none.

        A job that failed before DITA-OT ran (bad parameters or scenario) has
        no files at all. Reading the log is part of checking the job, so it
        needs only get_publish_job. Only the log is fetched, never the output,
        and at most MAX_LOG_BYTES of it (TooLarge beyond that).
        """
        decision = await self._authorize("get_publish_job", map_id)
        await self._check_job(decision, map_id, _check_id(job_id, "job id"))
        job_url = self._publish_url(
            "files", _check_id(map_id), "publishes", _check_id(job_id, "job id")
        )
        try:
            response = await self._request(
                decision,
                "GET",
                job_url + "/assets",
                headers={"Accept": "application/json"},
                params={"size": "100"},
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None
            raise
        data = response.json()
        rows = data.get("content", []) if isinstance(data, dict) else data
        paths = [r.get("filePath") for r in rows or [] if isinstance(r, dict)]
        for name in PUBLISH_LOGS:
            path = next(
                (
                    p
                    for p in paths
                    if isinstance(p, str)
                    and p.rsplit("/", 1)[-1] == name
                    and not p.startswith("/")
                    and ".." not in p.split("/")
                ),
                None,
            )
            if path is None:
                continue
            response = await self._request(
                decision,
                "GET",
                f"{job_url}/assets/{quote(path, safe='/')}",
                headers={"Accept": "application/octet-stream"},
                max_bytes=MAX_LOG_BYTES,
            )
            return response.content.decode("utf-8", errors="replace")
        return None

    async def get_publish_output(self, map_id: str, job_id: str) -> bytes:
        """All of a job's output files, as a zip.

        Output holds everything the map pulls in, from anywhere, so like
        get_published_document it is refused while content reads depend on
        the path.
        """
        if self.policy.path_sensitive("get_document_content"):
            raise PolicyDenied(
                "Publish output can't be downloaded while content reads are limited "
                "by path: it can include content from outside the readable scope"
            )
        decision = await self._authorize("download_publish_output", map_id)
        await self._check_job(decision, map_id, _check_id(job_id, "job id"))
        response = await self._request(
            decision,
            "GET",
            self._publish_url(
                "files",
                _check_id(map_id),
                "publishes",
                _check_id(job_id, "job id"),
                "assets-all",
            ),
            headers={"Accept": "application/octet-stream"},
        )
        return response.content

    async def search(
        self,
        query: str,
        folder: Optional[str] = None,
        metadata_filters: Optional[Dict[str, List[str]]] = None,
        start_offset: int = 0,
        end_offset: int = 20,
        sort: str = "RELEVANCE",
        search_type: str = "FILES_ONLY",
        modified_after: Optional[str] = None,
        modified_before: Optional[str] = None,
        created_after: Optional[str] = None,
        created_before: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Search one branch, repository or folder.

        Heretto searches exactly one folder per request, and finds nothing when
        asked to search the whole organization, so a folder is required unless
        a unit of work has a branch (it's searched) or reads are scoped to a
        single root. When reads are scoped, hits outside
        the readable scope are removed.
        """
        _check_query(query)
        query_filters = _date_filters(
            modified_after=modified_after,
            modified_before=modified_before,
            created_after=created_after,
            created_before=created_before,
        )
        if start_offset < 0 or end_offset <= start_offset:
            raise ValueError("Invalid offsets: need 0 <= start_offset < end_offset")
        if end_offset - start_offset > MAX_SEARCH_PAGE:
            raise ValueError(
                f"Page too large: end_offset - start_offset must be at most "
                f"{MAX_SEARCH_PAGE}"
            )
        if sort not in SORT_OPTIONS:
            raise ValueError(
                f"Invalid sort {sort!r}; use one of {', '.join(SORT_OPTIONS)}"
            )
        decision = await self._authorize("search")
        restricted = self.policy.reads_restricted()
        url = self.settings.search_url

        # Build search request
        search_request = {
            "queryString": query,
            "startOffset": start_offset,
            "endOffset": end_offset,
            "sort": sort,
            "searchResultType": search_type,
        }

        if folder:
            # Sent in the form that was checked, never as typed: Heretto might
            # decode or trim it differently.
            folder_path = (
                None if re.search(r"[%\\]", folder) else (self._try_path(folder))
            )
            if folder_path is None:
                raise PolicyDenied(f"Not a folder in this organization: {folder}")
            if restricted and not self.policy.can_read_under(folder_path):
                raise PolicyDenied(f"Policy does not allow searching in {folder}")
        elif self.work_branch and self.policy.can_read_under((self.work_branch,)):
            folder_path = (self.work_branch,)  # the unit of work's branch
        else:
            roots = self.policy.readable_roots() if restricted else None
            if roots and len(roots) == 1:
                folder_path = roots[0]
            elif roots:
                raise ValueError(
                    "Search needs a folder: Heretto searches one at a time. "
                    f"Readable: {', '.join('/'.join(r) for r in roots)}"
                )
            else:
                raise ValueError(
                    "Search needs a folder: a branch such as 'master', a repository, "
                    "or a folder path such as 'master/docs/documents/guides'. "
                    "Heretto can't search every branch at once."
                )
        search_request["foldersToSearch"] = {self._search_folder_uri(folder_path): True}
        if query_filters:
            search_request["queryFilters"] = query_filters

        # Metadata filters: fields are AND-ed, values within a field OR-ed.
        if metadata_filters:
            search_request["drilldowns"] = [
                [[field, value] for value in values]
                for field, values in metadata_filters.items()
            ]

        headers = {"Content-Type": "application/json", "Accept": "application/json"}

        # Log the request for debugging
        logger.debug(f"Search URL: {url}")
        logger.debug(f"Search request: {json.dumps(search_request, indent=2)}")

        response = await self._request(
            decision, "POST", url, headers=headers, json_data=search_request
        )
        results = response.json()
        if restricted:
            hits = results.get("hits") or []
            visible = [
                hit
                for hit in hits
                if self._readable(
                    self._try_path((hit.get("fileEntity") or {}).get("URI"))
                )
            ]
            # Totals and facet counts can include content outside the scope,
            # so scoped results carry only the visible hits.
            results = {
                "hits": visible,
                # Counting hidden hits would reveal that unreadable content matches.
                "moreResultsMayExist": len(visible) >= end_offset - start_offset,
                "resultsScopedByPolicy": True,
            }
        return results

    # Utility Methods

    def _parse_xml_response(self, xml_str: str) -> Dict[str, Any]:
        """Parse XML response to dictionary."""
        root = ET.fromstring(xml_str)
        return self._element_to_dict(root)

    def _parse_xml_list_response(self, xml_str: str) -> List[Dict[str, Any]]:
        """Parse XML list response."""
        root = ET.fromstring(xml_str)
        items = []
        for child in root:
            items.append(self._element_to_dict(child))
        return items

    def _element_to_dict(self, element: ET.Element) -> Dict[str, Any]:
        """Convert XML element to dictionary."""
        result = {"_tag": element.tag}

        # Add attributes
        if element.attrib:
            result.update(element.attrib)

        # Add text content if present
        if element.text and element.text.strip():
            result["_text"] = element.text.strip()

        # Add children
        for child in element:
            child_data = self._element_to_dict(child)
            if child.tag in result:
                # Handle multiple children with same tag
                if not isinstance(result[child.tag], list):
                    result[child.tag] = [result[child.tag]]
                result[child.tag].append(child_data)
            else:
                result[child.tag] = child_data

        return result
