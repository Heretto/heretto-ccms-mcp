"""Safety policy: what this MCP server may read and write.

Model
-----
* ``access`` is a global ceiling (``none`` < ``read`` < ``write``). Nothing ever
  exceeds it.
* Each *scope* grants an access level to a path prefix. Paths are canonical
  repository paths, ``{branch}/{repository}/documents/...``; a branch-only scope
  is the one-segment prefix ``{branch}``.
* For a target path, the most specific (longest) matching scope decides the
  level. Targets matched by no scope get ``default_access``.
* Operation deny lists accumulate: the global list plus the list of every scope
  that matches the target. A global ``allow`` list, if given, is an allowlist.

Each place where changes are allowed also has a *level* for other people's
content (``view`` < ``comment`` < ``suggest`` < ``edit``, Heretto's own editing
modes) and says whether new content may be created there. The agent's own
documents aren't limited by the level (workflow.py decides what is the agent's
own); creating needs the place's create permission.

Configuration comes from simple ``HERETTO_*`` environment variables or from a
TOML policy file (``HERETTO_POLICY_FILE``), never both. Anything invalid or
unknown is an error, so a typo can never silently widen access.
"""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from enum import IntEnum
from typing import Awaitable, Callable, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

logger = logging.getLogger(__name__)


class PolicyError(ValueError):
    """The safety policy configuration is invalid."""


class PolicyDenied(PermissionError):
    """An operation was refused by the safety policy."""


class Access(IntEnum):
    NONE = 0
    READ = 1
    WRITE = 2

    @classmethod
    def parse(cls, value: str) -> "Access":
        try:
            return cls[value.strip().upper()]
        except KeyError:
            raise PolicyError(
                f"Invalid access level {value!r}; use none, read or write"
            ) from None


@dataclass(frozen=True)
class OperationSpec:
    level: Access
    # "path": checked against the target's path.
    # "anywhere": not tied to one path; allowed if permitted for at least one
    #     path (listings are then filtered; commit writes are checked per path).
    # "global": not tied to a path; allowed only if permitted everywhere.
    target: Literal["path", "anywhere", "global"]


OPERATIONS: dict[str, OperationSpec] = {
    "get_document": OperationSpec(Access.READ, "path"),
    "get_document_content": OperationSpec(Access.READ, "path"),
    "get_document_bundle": OperationSpec(Access.READ, "path"),
    "get_folder": OperationSpec(Access.READ, "path"),
    "get_lock": OperationSpec(Access.READ, "path"),
    "get_dependencies": OperationSpec(Access.READ, "path"),
    "get_inbound_links": OperationSpec(Access.READ, "path"),
    "get_releases": OperationSpec(Access.READ, "path"),
    "get_branches": OperationSpec(Access.READ, "anywhere"),
    "search": OperationSpec(Access.READ, "anywhere"),
    "get_published_document": OperationSpec(Access.READ, "global"),
    # The organization's statuses, content types and template list, and a
    # listed template's content. Templates usually sit outside the folders an
    # agent reads, so reading one isn't tied to its path: the client reads
    # only the files Heretto lists as templates.
    "get_configuration": OperationSpec(Access.READ, "anywhere"),
    "get_template": OperationSpec(Access.READ, "anywhere"),
    "create_document": OperationSpec(Access.WRITE, "path"),
    "create_folder": OperationSpec(Access.WRITE, "path"),
    "update_document_content": OperationSpec(Access.WRITE, "path"),
    "update_metadata": OperationSpec(Access.WRITE, "path"),
    # Review panel comments, in Heretto's review store: checked against the
    # document they're on.
    "get_comments": OperationSpec(Access.READ, "path"),
    "add_comment": OperationSpec(Access.WRITE, "path"),
    "add_comment_reply": OperationSpec(Access.WRITE, "path"),
    "set_comment_status": OperationSpec(Access.WRITE, "path"),
    "delete_comment": OperationSpec(Access.WRITE, "path"),
    # Quality and insights reports on a folder or map.
    "get_quality_report": OperationSpec(Access.READ, "path"),
    "add_lock": OperationSpec(Access.WRITE, "path"),
    "remove_lock": OperationSpec(Access.WRITE, "path"),
    "list_publishing_scenarios": OperationSpec(Access.READ, "anywhere"),
    "get_publish_job": OperationSpec(Access.READ, "path"),
    "download_publish_output": OperationSpec(Access.READ, "path"),
    # Publishing changes no content, but uses the map and can deploy output, so
    # it needs write access where the map is.
    "publish": OperationSpec(Access.WRITE, "path"),
    # Localization (translation) status and jobs. Starting a job changes no
    # content, but sends the map's content out for translation, so it needs
    # write access where the map is.
    "list_locales": OperationSpec(Access.READ, "anywhere"),
    "get_localization_status": OperationSpec(Access.READ, "path"),
    "list_localization_jobs": OperationSpec(Access.READ, "anywhere"),
    "create_localization_job": OperationSpec(Access.WRITE, "path"),
    "open_commit": OperationSpec(Access.WRITE, "anywhere"),
    "finalize_commit": OperationSpec(Access.WRITE, "anywhere"),
}

# Operations a unit of work's branch confines: changing content and comments,
# taking locks, publishing and starting localization jobs. Releasing locks and
# finalizing commits are cleanup, allowed anywhere.
BRANCH_OPERATIONS = frozenset(
    {
        "create_document",
        "create_folder",
        "update_document_content",
        "update_metadata",
        "add_comment",
        "add_comment_reply",
        "set_comment_status",
        "delete_comment",
        "add_lock",
        "publish",
        "create_localization_job",
    }
)

Path = tuple[str, ...]


def normalize_path(raw: str, org: str) -> Path:
    """Canonicalize a repository path to segments ``(branch, repo, ...)``.

    Accepts ``branch/repo/documents/...`` (as in ``xmldb-uri``) or the full
    ``/db/organizations/{org}/repositories/branch/...`` form used by search.
    """
    s = raw.strip()
    if s.startswith("/db/"):
        prefix = f"/db/organizations/{org}/repositories/"
        if not s.startswith(prefix):
            raise PolicyError(f"Path {raw!r} is not in organization {org!r}")
        s = s[len(prefix) :]
    segments = s.strip("/").split("/")
    if any(seg in ("", ".", "..") for seg in segments):
        raise PolicyError(f"Invalid repository path {raw!r}")
    return tuple(segments)


def is_within(path: Path, prefix: Path) -> bool:
    return path[: len(prefix)] == prefix


# What the agent may do to other people's content at a place, least first:
# Heretto's editing modes (orgconfig.EDITING_MODES) by the names people use.
# "ask" is "Edit, ask first": suggestions and comments freely, a direct edit
# once the person approves it (approvals.py).
LEVELS = ("view", "comment", "suggest", "ask", "edit")
LEVEL_MODES = {
    "view": "viewing",
    "comment": "commenting",
    "suggest": "suggesting",
    "ask": "suggesting",  # direct edits: after the person approves
    "edit": "full",
}
# Creating new content at a place: no, ask (the person approves), yes.
CREATE_RULES = (False, "ask", True)


def stricter_create(a, b):
    return min(a, b, key=CREATE_RULES.index)


def creates_beyond(wanted, limit) -> bool:
    """Whether ``wanted`` allows more creating than ``limit``."""
    return CREATE_RULES.index(wanted) > CREATE_RULES.index(limit)
# The level names a setting may use. "read" is the name people see (Read
# only); "view" is Heretto's own name, accepted too.
LEVEL_NAMES = {"read": "view", "view": "view", **{n: n for n in LEVELS[1:]}}
# Operations that add content, refused where the place doesn't allow creating.
CREATE_OPERATIONS = frozenset({"create_document", "create_folder"})


def lower_level(a: str, b: str) -> str:
    return min(a, b, key=LEVELS.index)


def parse_place(entry: str) -> tuple[str, str, bool]:
    """A ``place[:level][+create|-create]`` setting: the place (a branch or a
    folder path), the level for other people's content there, and whether new
    content may be created. No level means edit; edit may create unless
    ``-create``, the other levels only with ``+create``."""
    raw = entry.strip()
    place, sep, rest = raw.rpartition(":")
    if not sep:
        place, rest = raw, ""
    place = place.strip()
    rest = rest.strip().lower()
    create = None
    for suffix, value in (("+create", True), ("-create", False), ("?create", "ask")):
        if rest.endswith(suffix):
            rest, create = rest[: -len(suffix)].strip(), value
    level = LEVEL_NAMES.get(rest or "edit")
    if not place or level is None:
        raise PolicyError(
            f"Invalid place {entry!r}: write it as place:level, where level is "
            "read, comment, suggest, ask or edit (for example staging:suggest, "
            "or master/docs/drafts:read+create; ?create asks before creating)"
        )
    return place, level, (level in ("edit", "ask")) if create is None else create


def format_place(place: str, level: str, create: bool) -> str:
    """The setting parse_place reads back as the same place, level and
    create permission, as short as possible."""
    default = level in ("edit", "ask")
    shown = "read" if level == "view" else level
    text = place if level == "edit" and create is True else f"{place}:{shown}"
    if create != default:
        text += {True: "+create", False: "-create", "ask": "?create"}[create]
    return text


@dataclass(frozen=True)
class Scope:
    path: Path
    access: Access
    deny: frozenset[str] = frozenset()
    # Where changes are allowed: the level for other people's content, and
    # whether new content may be created. Unused where only reading is.
    level: str = "edit"
    create: object = True  # True, False or "ask" (CREATE_RULES)


@dataclass(frozen=True)
class Decision:
    op: str
    allowed: bool
    reason: str


class Policy:
    def __init__(
        self,
        access: Access = Access.READ,
        default_access: Access = Access.READ,
        allow: Optional[frozenset[str]] = None,
        deny: frozenset[str] = frozenset(),
        scopes: tuple[Scope, ...] = (),
        default_level: str = "edit",
        default_create: bool = True,
    ):
        self.access = access
        self.default_access = default_access
        self.allow = allow
        self.deny = deny
        self.scopes = scopes
        # For places no scope covers, when default_access allows changes.
        self.default_level = default_level
        self.default_create = default_create

    # Evaluation

    def _scope_at(self, path: Optional[Path]) -> Optional[Scope]:
        if path is None:
            return None
        matching = [s for s in self.scopes if is_within(path, s.path)]
        return max(matching, key=lambda s: len(s.path)) if matching else None

    def _level_at(self, path: Optional[Path]) -> Access:
        scope = self._scope_at(path)
        level = scope.access if scope else self.default_access
        return min(level, self.access)

    def others_level_at(self, path: Optional[Path]) -> str:
        """What the agent may do to other people's content at ``path``:
        view, comment, suggest or edit."""
        if self._level_at(path) < Access.WRITE:
            return "view"
        scope = self._scope_at(path)
        return scope.level if scope else self.default_level

    def may_create_at(self, path: Optional[Path]) -> bool:
        """Whether new content may be created at ``path``."""
        if self._level_at(path) < Access.WRITE:
            return False
        scope = self._scope_at(path)
        return scope.create if scope else self.default_create

    def level_at(self, path: Optional[Path]) -> Access:
        """The access level at ``path`` (None: anywhere no scope covers)."""
        return self._level_at(path)

    def denied_at(self, path: Optional[Path]) -> frozenset[str]:
        """The operations switched off at ``path``."""
        return self._denies_at(path)

    def _denies_at(self, path: Optional[Path]) -> frozenset[str]:
        if path is None:
            return frozenset()
        denied = frozenset()
        for s in self.scopes:
            if is_within(path, s.path):
                denied |= s.deny
        return denied

    def _globally_allowed(self, op: str) -> bool:
        if op in self.deny:
            return False
        return self.allow is None or op in self.allow

    def _permits_at(self, op: str, path: Optional[Path]) -> bool:
        if op in CREATE_OPERATIONS and not self.may_create_at(path):
            return False
        return self._level_at(path) >= OPERATIONS[
            op
        ].level and op not in self._denies_at(path)

    def path_sensitive(self, op: str) -> bool:
        """Whether the decision for ``op`` can depend on the target path."""
        default = self._permits_at(op, None)
        return any(self._permits_at(op, s.path) != default for s in self.scopes)

    def reads_restricted(self) -> bool:
        """Whether some paths are less readable than others."""
        default = self._level_at(None) >= Access.READ
        return any(
            (min(s.access, self.access) >= Access.READ) != default for s in self.scopes
        )

    def possible(self, op: str) -> bool:
        """Whether ``op`` is permitted for at least one target."""
        if not self._globally_allowed(op):
            return False
        if OPERATIONS[op].target == "global":
            return self._permits_at(op, None) and not self.path_sensitive(op)
        return self._permits_at(op, None) or any(
            self._permits_at(op, s.path) for s in self.scopes
        )

    def check(self, op: str, path: Optional[Path] = None) -> Decision:
        """Decide ``op`` on ``path``.

        ``path`` may be None for path operations only when the policy is not
        path-sensitive for ``op``.
        """
        spec = OPERATIONS[op]
        if not self._globally_allowed(op):
            return Decision(op, False, f"Operation '{op}' is disabled by policy")
        if spec.target == "path":
            if path is None and self.path_sensitive(op):
                raise ValueError(f"{op} needs a target path under this policy")
            if not self._permits_at(op, path):
                # Don't name a place the agent can't read: refusals would
                # otherwise show what's there (2026-12-14 security scan).
                if path and self.can_read_under(path):
                    where = "/".join(path)
                else:
                    where = "a place these settings don't let you read"
                if (
                    op in CREATE_OPERATIONS
                    and self._level_at(path) >= Access.WRITE
                    and op not in self._denies_at(path)
                ):
                    return Decision(
                        op,
                        False,
                        f"New content can't be created in {where}: your settings "
                        "allow changes there, but not creating. Ask the user to "
                        "allow creating there, or work somewhere that allows it",
                    )
                return Decision(op, False, f"Policy does not allow '{op}' on {where}")
        elif not self.possible(op):
            return Decision(op, False, f"Policy does not allow '{op}'")
        return Decision(op, True, "allowed")

    def can_read(self, path: Path) -> bool:
        return self._level_at(path) >= Access.READ

    def can_read_under(self, path: Path) -> bool:
        """Whether anything at or below ``path`` is readable."""
        return self.can_read(path) or any(
            is_within(s.path, path) and min(s.access, self.access) >= Access.READ
            for s in self.scopes
        )

    def permits_all_under(self, op: str, path: Path) -> bool:
        """Whether ``op`` is permitted at ``path`` and everywhere below it: no
        scope inside it lowers access or denies the operation."""
        return (
            self._globally_allowed(op)
            and self._permits_at(op, path)
            and all(
                self._permits_at(op, s.path)
                for s in self.scopes
                if is_within(s.path, path)
            )
        )

    def readable_roots(self) -> Optional[list[Path]]:
        """Top-most readable prefixes, or None if the repository root is readable."""
        if self._level_at(None) >= Access.READ:
            return None
        readable = [
            s.path for s in self.scopes if min(s.access, self.access) >= Access.READ
        ]
        return sorted(
            p for p in readable if not any(q != p and is_within(p, q) for q in readable)
        )


def intersect(a: Policy, b: Policy) -> Policy:
    """What both policies allow.

    Both give each path the level of its most specific scope, so the
    intersection is exact with a scope at every path either one names; deny
    lists accumulate.
    """
    paths = sorted({s.path for s in a.scopes} | {s.path for s in b.scopes})
    denies: dict[Path, frozenset[str]] = {}
    for s in (*a.scopes, *b.scopes):
        denies[s.path] = denies.get(s.path, frozenset()) | s.deny
    if a.allow is None or b.allow is None:
        allow = a.allow if b.allow is None else b.allow
    else:
        allow = a.allow & b.allow
    return Policy(
        access=min(a.access, b.access),
        default_access=min(a.level_at(None), b.level_at(None)),
        allow=allow,
        deny=a.deny | b.deny,
        scopes=tuple(
            Scope(
                path,
                min(a.level_at(path), b.level_at(path)),
                denies[path],
                lower_level(a.others_level_at(path), b.others_level_at(path)),
                stricter_create(a.may_create_at(path), b.may_create_at(path)),
            )
            for path in paths
        ),
        default_level=lower_level(a.others_level_at(None), b.others_level_at(None)),
        default_create=stricter_create(a.may_create_at(None), b.may_create_at(None)),
    )


# Configuration

Level = Literal["none", "read", "write"]
EditLevel = Literal["view", "comment", "suggest", "ask", "edit"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _GlobalOps(_Strict):
    allow: Optional[list[str]] = None
    deny: list[str] = []


class _ScopeOps(_Strict):
    deny: list[str] = []


class _ScopeConfig(_Strict):
    branch: Optional[str] = None
    path: Optional[str] = None
    folder: Optional[str] = None
    access: Level
    operations: _ScopeOps = _ScopeOps()
    # Where access is write: the level for other people's content (default
    # edit) and whether new content may be created (default: only at edit).
    level: Optional[EditLevel] = None
    create: Optional[Union[bool, Literal["ask"]]] = None

    @model_validator(mode="after")
    def _one_target(self):
        if self.access != "write" and (self.level or self.create is not None):
            raise ValueError("'level' and 'create' need access = \"write\"")
        if self.path and self.folder:
            raise ValueError("a scope takes 'path' or 'folder', not both")
        if not (self.branch or self.path or self.folder):
            raise ValueError("a scope needs 'branch', 'path' or 'folder'")
        if self.branch and self.folder:
            raise ValueError("'branch' cannot be combined with 'folder'")
        return self


LockAction = Literal["skip", "ask", "wait"]


class _LockingOverride(_Strict):
    hold: Optional[Literal["change", "work"]] = None
    when_locked: Optional[LockAction] = None
    when_collaborative: Optional[LockAction] = None
    wait_timeout: Optional[int] = Field(default=None, gt=0)


class _Locking(_Strict):
    """How the server handles document locks (see workflow.py)."""

    hold: Literal["change", "work"] = "change"
    when_locked: LockAction = "skip"
    when_collaborative: LockAction = "skip"
    wait_timeout: int = Field(default=600, gt=0)  # seconds


class _WorkType(_Strict):
    description: Optional[str] = None
    locking: _LockingOverride = _LockingOverride()


class _Metadata(_Strict):
    # field -> allowed stored values; ["*"] allows anything
    allowed: dict[str, list[str]] = {}

    @model_validator(mode="after")
    def _non_empty(self):
        empty = [field for field, values in self.allowed.items() if not values]
        if empty:
            raise ValueError(f"metadata.allowed lists must not be empty: {empty}")
        return self


class PolicyConfig(_Strict):
    version: Literal[1]
    access: Level = "read"
    default_access: Level = "read"
    operations: _GlobalOps = _GlobalOps()
    scope: list[_ScopeConfig] = []
    locking: _Locking = _Locking()
    work_types: dict[str, _WorkType] = {}
    metadata: _Metadata = _Metadata()
    # field -> values: documents with these metadata values are never written
    protect: dict[str, list[str]] = {}
    # Every change a tracked change (suggestion) or a comment for a person to
    # accept: no direct edits, new documents or folders, metadata changes,
    # resolving suggestions, publishing or localization jobs.
    suggest_only: bool = False
    # Where default_access is write: the level for other people's content and
    # whether new content may be created there.
    default_level: EditLevel = "edit"
    default_create: Optional[Union[bool, Literal["ask"]]] = None
    # The statuses in which a document the agent's account owns counts as the
    # agent's own (edited directly, whatever the place's level). A document
    # with no status counts too. None named by default: then the first status
    # in Heretto's workflow that allows edits (see WorkManager.own_statuses).
    own_statuses: list[str] = []
    # allow, ask or deny for each action in approvals.ACTIONS (the rest keep
    # their defaults). Ask means the person approves it (approvals.py).
    actions: dict[str, Literal["allow", "ask", "deny"]] = {}
    # What the agent may do in documents with a status, stricter than
    # Heretto's own rule for it: edit (as Heretto), ask (ask before any
    # change), suggest, comment or read. Keys are stored status names.
    status_rules: dict[str, Literal["edit", "ask", "suggest", "comment", "read"]] = {}
    # Statuses the agent may set only after the person approves.
    ask_statuses: list[str] = []

    @model_validator(mode="after")
    def _known_actions(self):
        from .approvals import ACTIONS

        unknown = sorted(set(self.actions) - set(ACTIONS))
        if unknown:
            raise ValueError(
                f"unknown actions {unknown}; known: {sorted(ACTIONS)}"
            )
        return self


STATUS_RULES = ("read", "comment", "suggest", "ask", "edit")  # strictest first
# The editing mode each status rule allows without asking.
STATUS_RULE_MODES = {
    "read": "viewing",
    "comment": "commenting",
    "suggest": "suggesting",
    "ask": "full",
    "edit": "full",
}


def _status_rules(value: Optional[str]) -> dict[str, str]:
    """``status:rule,...`` with rule one of STATUS_RULES."""
    rules = {}
    for item in _split(value):
        status, sep, rule = item.rpartition(":")
        rule = rule.strip().lower()
        if not sep or not status.strip() or rule not in STATUS_RULES:
            raise ValueError(
                f"Invalid HERETTO_STATUS_RULES entry {item!r}: write status:rule, "
                "where rule is edit, ask, suggest, comment or read"
            )
        rules[status.strip()] = rule
    return rules


def _split(value: Optional[str]) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def _branch_of(path: str) -> str:
    """The branch a write path is on: its first part, or the part after
    /db/organizations/<org>/repositories/ in the full form."""
    parts = path.strip("/").split("/")
    if parts[:2] == ["db", "organizations"] and parts[3:4] == ["repositories"]:
        return parts[4] if len(parts) > 4 else ""
    return parts[0]


def write_targets(paths, branches) -> list:
    """Where changes are allowed, from write paths and write branches, each
    ``place[:level][+create]`` (see parse_place). Both given: changes only in
    those folders, and each folder must be on one of the branches (both must
    match, never either); a folder's level and create permission can't go
    beyond its branch's."""

    def target(kind, entry):
        place, level, create = parse_place(entry)
        return {kind: place, "level": level, "create": create}

    folders = [target("path", p) for p in sorted(paths)]
    trunks = [target("branch", b) for b in sorted(branches)]
    if folders and trunks:
        by_branch = {t["branch"]: t for t in trunks}
        stray = [t["path"] for t in folders if _branch_of(t["path"]) not in by_branch]
        if stray:
            raise PolicyError(
                f"HERETTO_WRITE_PATHS {', '.join(stray)} isn't on "
                f"HERETTO_WRITE_BRANCHES {', '.join(by_branch)}: with both set, "
                "changes are allowed only in those folders on those branches"
            )
        for t in folders:
            branch = by_branch[_branch_of(t["path"])]
            t["level"] = lower_level(t["level"], branch["level"])
            t["create"] = stricter_create(t["create"], branch["create"])
        return folders
    return folders + trunks


def config_from_env(
    access: Optional[str] = None,
    read_paths: Optional[str] = None,
    read_branches: Optional[str] = None,
    write_paths: Optional[str] = None,
    write_branches: Optional[str] = None,
    deny_operations: Optional[str] = None,
    when_locked: Optional[str] = None,
    protect_status: Optional[str] = None,
    own_statuses: Optional[str] = None,
    allowed_statuses: Optional[str] = None,
    ask: Optional[str] = None,
    status_rules: Optional[str] = None,
    ask_statuses: Optional[str] = None,
) -> PolicyConfig:
    """Build a policy from the simple ``HERETTO_*`` environment variables.

    * ``HERETTO_ACCESS``: ``read`` (default), ``write`` or ``none``.
    * ``HERETTO_READ_PATHS`` / ``HERETTO_READ_BRANCHES``: if set, only these
      can be read.
    * ``HERETTO_WRITE_PATHS`` / ``HERETTO_WRITE_BRANCHES``: if set, writes are
      limited to these; if unset with ``HERETTO_ACCESS=write``, writes are
      allowed anywhere readable.
    * ``HERETTO_DENY_OPERATIONS``: operations (tool names) to disable.
    * ``HERETTO_WHEN_LOCKED``: ``skip`` (default), ``ask`` or ``wait`` when a
      document is locked by someone else.
    * ``HERETTO_PROTECT_STATUS``: statuses whose documents are never written.
    * ``HERETTO_OWN_STATUSES``: statuses in which the agent's documents are its
      own.
    * ``HERETTO_ALLOWED_STATUSES``: statuses the agent may set (any of the
      organization's if unset).
    * ``HERETTO_ASK``: ``action:allow|ask|deny`` for actions in
      approvals.ACTIONS.
    * ``HERETTO_STATUS_RULES``: ``status:edit|ask|suggest|comment|read``.
    * ``HERETTO_ASK_STATUSES``: statuses the agent may set after asking.
    """
    from .approvals import ACTIONS, parse_rules

    try:
        actions = parse_rules(ask, ACTIONS, "HERETTO_ASK")
        rules = _status_rules(status_rules)
    except ValueError as e:
        raise PolicyError(str(e)) from None
    level = (access or "read").strip().lower()
    reads = [{"path": p} for p in _split(read_paths)] + [
        {"branch": b} for b in _split(read_branches)
    ]
    writes = write_targets(_split(write_paths), _split(write_branches))
    # A place listed for reading and for changes is a place for changes.
    written = {(t.get("path"), t.get("branch")) for t in writes}
    reads = [t for t in reads if (t.get("path"), t.get("branch")) not in written]
    if level == "write" and reads and not writes:
        raise PolicyError(
            "HERETTO_ACCESS=write with read limits needs HERETTO_WRITE_PATHS or "
            "HERETTO_WRITE_BRANCHES"
        )
    if read_paths or read_branches:
        default = "none"
    elif level == "write" and not writes:
        default = "write"
    else:
        default = "read"
    try:
        return PolicyConfig(
            version=1,
            access=level,
            default_access=default,
            operations={"deny": _split(deny_operations)},
            scope=[{**t, "access": "read"} for t in reads]
            + [{**t, "access": "write"} for t in writes],
            locking={"when_locked": when_locked.strip()} if when_locked else {},
            protect={"status": _split(protect_status)} if protect_status else {},
            **({"own_statuses": _split(own_statuses)} if own_statuses else {}),
            **(
                {"metadata": {"allowed": {"status": _split(allowed_statuses)}}}
                if allowed_statuses
                else {}
            ),
            actions=actions,
            status_rules=rules,
            ask_statuses=_split(ask_statuses),
        )
    except ValidationError as e:
        raise PolicyError(f"Invalid HERETTO_* policy settings: {e}") from None


def config_from_file(path: str) -> PolicyConfig:
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise PolicyError(f"Cannot read policy file {path}: {e}") from None
    try:
        return PolicyConfig.model_validate(data)
    except ValidationError as e:
        raise PolicyError(f"Invalid policy file {path}: {e}") from None


async def build_policy(
    config: PolicyConfig,
    org: str,
    resolve_folder: Callable[[str], Awaitable[str]],
) -> Policy:
    """Turn a validated config into a Policy, resolving folder UUIDs to paths."""

    def ops(names: list[str]) -> frozenset[str]:
        unknown = sorted(set(names) - OPERATIONS.keys())
        if unknown:
            raise PolicyError(
                f"Unknown operation(s) {unknown}; valid: {sorted(OPERATIONS)}"
            )
        return frozenset(names)

    ceiling = Access.parse(config.access)
    scopes: list[Scope] = []
    for sc in config.scope:
        if sc.folder:
            try:
                raw = await resolve_folder(sc.folder)
            except Exception as e:
                raise PolicyError(
                    f"Cannot resolve scope folder {sc.folder}: {e}"
                ) from None
            path = normalize_path(raw, org)
        elif sc.path:
            path = normalize_path(sc.path, org)
            if sc.branch and path[0] != sc.branch:
                raise PolicyError(
                    f"Scope path {sc.path!r} is not in branch {sc.branch!r}"
                )
        else:
            path = normalize_path(sc.branch, org)
            if len(path) != 1:
                raise PolicyError(f"Invalid branch name {sc.branch!r}")
        level = Access.parse(sc.access)
        if level > ceiling:
            logger.warning(
                f"Scope {'/'.join(path)} grants {sc.access} but global access is "
                f"{config.access}; capping"
            )
        others = sc.level or "edit"
        create = (others in ("edit", "ask")) if sc.create is None else sc.create
        scopes.append(Scope(path, level, ops(sc.operations.deny), others, create))

    paths = [s.path for s in scopes]
    duplicates = {"/".join(p) for p in paths if paths.count(p) > 1}
    if duplicates:
        raise PolicyError(f"Duplicate scopes for {sorted(duplicates)}")

    return Policy(
        access=ceiling,
        default_access=Access.parse(config.default_access),
        allow=None if config.operations.allow is None else ops(config.operations.allow),
        deny=ops(config.operations.deny),
        scopes=tuple(scopes),
        default_level=config.default_level,
        default_create=(
            config.default_level in ("edit", "ask")
            if config.default_create is None
            else config.default_create
        ),
    )
