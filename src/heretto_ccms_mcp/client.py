"""Heretto CCMS API Client."""

import json
import logging
import posixpath
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import unquote
from xml.etree import ElementTree as ET

import httpx

from . import __version__
from .backoff import REPEATABLE, AsyncBackoffClient
from .config import Settings
from .policy import (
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

MIN_PLATFORM_YEAR = 2026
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


class PartialCreateError(RuntimeError):
    """The document was created but its content couldn't be uploaded."""

    def __init__(self, document_id: str, cause: Exception):
        self.document_id = document_id
        super().__init__(
            f"Document {document_id} was created but its content upload failed "
            f"({cause}); it is empty. Retry with update_document_content."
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
        self.auth = httpx.BasicAuth(settings.heretto_account, settings.api_token)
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

        Raises PolicyDenied if the policy refuses the operation.
        """
        if (
            OPERATIONS[op].target == "path"
            and path is None
            and self.policy.path_sensitive(op)
        ):
            path = await self._resource_path(resource_id)
        decision = self.policy.check(
            op, path if OPERATIONS[op].target == "path" else None
        )
        if OPERATIONS[op].level == Access.WRITE:
            target = "/".join(path) if path else resource_id
            logger.info(
                f"policy {'ALLOW' if decision.allowed else 'DENY'} {op} {target}"
            )
        if not decision.allowed:
            raise PolicyDenied(decision.reason)
        return decision

    async def _system_get(self, url: str) -> str:
        """GET used only by the policy layer to locate resources.

        Results feed policy decisions and are never returned to callers.
        """
        response = await self._http.get(url, headers=self.headers, auth=self.auth)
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
    ) -> httpx.Response:
        """Make an authenticated request to the Heretto API.

        ``decision`` must be an allowed policy Decision; read operations may only
        GET (or POST to the search endpoint). This backstop stops any code path
        from reaching the API without passing the policy check.
        """
        if not isinstance(decision, Decision) or not decision.allowed:
            raise PolicyDenied("Request was not authorized by the safety policy")
        if OPERATIONS[decision.op].level == Access.READ and not (
            method == "GET" or (method == "POST" and url == self.settings.search_url)
        ):
            raise PolicyDenied(f"Read operation '{decision.op}' cannot send {method}")

        request_headers = self.headers.copy()
        if headers:
            request_headers.update(headers)

        response = await self._http.request(
            method=method,
            url=url,
            headers=request_headers,
            auth=self.auth,
            json=json_data,
            content=data,
            params=params,
            extensions={REPEATABLE: OPERATIONS[decision.op].level == Access.READ},
        )
        response.raise_for_status()
        return response

    async def check_version(self) -> str:
        """Return the platform version, or raise if it predates 2026.x.

        Only ``implementationVersion`` is read; the rest of the response holds
        infrastructure details that must not be logged or returned.
        """
        response = await self._http.get(
            f"{self.settings.base_url}/ezdnxtgen/api/version-info",
            headers={**self.headers, "Accept": "application/json"},
            auth=self.auth,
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
    ) -> str:
        """Create a document in a folder and upload its content.

        The new document's path is checked against the policy before anything is
        sent, so the content upload is covered by the same decision. With
        ``commit_id``, the content upload is attached to that commit; the create
        itself is not tracked by commits.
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

        xml_data = ET.tostring(root, encoding="unicode")

        # The API creates an empty placeholder; content is uploaded separately.
        headers = {"Content-Type": "application/xml"}
        response = await self._request(
            decision, "POST", url, headers=headers, data=xml_data.encode("utf-8")
        )
        doc_id = self._created_id(response)
        if content:
            try:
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
            deps = ET.fromstring(
                await self._system_get(
                    self._file_url(document_id, "links", "dependencies")
                )
            )
            for dep in deps:
                dep_path = self._dependency_path(path, dep)
                if dep_path is None or not all(
                    self.policy.check(op, dep_path).allowed
                    for op in ("get_document_content", "get_document_bundle")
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
        lock = ET.Element("lock", {"locking-user": self.settings.heretto_account})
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
    ) -> str:
        """Start a publishing job for a map; returns the job ID."""
        decision = await self._authorize("publish", map_id)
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

    async def get_publish_job(self, map_id: str, job_id: str) -> Dict[str, Any]:
        decision = await self._authorize("get_publish_job", map_id)
        response = await self._request(
            decision,
            "GET",
            self._publish_url(
                "files", _check_id(map_id), "publishes", _check_id(job_id, "job id")
            ),
            headers={"Accept": "application/json"},
        )
        return response.json()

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
        reads are scoped to a single root. When reads are scoped, hits outside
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
