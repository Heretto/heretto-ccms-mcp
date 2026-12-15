"""Governed editing: units of work, granular commits and lock handling.

Agents work inside a *unit of work* (like a pull request being assembled).
Every write carries a reason and lands in its own short-lived commit, or in an
explicit change group for edits that belong together. Writes are live as soon
as they are sent but only appear in history when their commit is finalized, so
commits are never left open longer than one change.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import functools
import logging
import re
import time
import uuid
from dataclasses import asdict, dataclass, replace
from dataclasses import field as dataclass_field
from datetime import datetime
from typing import Any, Awaitable, Callable, Optional
from xml.sax.saxutils import escape

import httpx

from .approvals import (
    ACTIONS,
    DEFAULT_ACTIONS,
    Approvals,
    stricter_rule,
)
from .backoff import NOT_SENT, Paused
from .client import CredentialsRefused, PartialCreateError, web_upload_name
from .comments import (
    ARCHIVED,
    CARD,
    STATUS_CHOICES,
    TOPIC_PREFIX,
    CardChanged,
    open_comments,
    read_threads,
    topic_comment_text,
)
from .content import (
    DITA_EXTENSIONS,
    ContentError,
    check_doctype,
    check_doctype_kept,
    check_name,
    check_reason,
    check_well_formed,
    is_xml,
    single_line,
)
from .docmodel import DocSession, Sessions, describe
from .documents import MAX_CONTENT_BYTES, Documents
from .editing import (
    Scope,
    Target,
    add_draft_comment,
    anchor_comment,
    apply_operations,
    card_text,
    own_changes,
    relabel_change,
    relabel_changes,
    set_disposition,
    suggest,
    unanchor_comment,
)
from .files import BINARY_TYPES, is_text, normalize, stored_type
from .impact import MAX_DOCUMENTS, analyze_impact
from .locks import Lock, LockKind, classify
from .orgconfig import ACTION_NEEDS, EDITING_MODES, Status, fill_template
from .policy import (
    LEVEL_MODES,
    STATUS_RULE_MODES,
    STATUS_RULES,
    Access,
    PolicyConfig,
    PolicyDenied,
    PolicyError,
    is_within,
    normalize_path,
)
from .reviews import check_anchors, check_draft_comments, open_reviews, reviews
from .state import BUSY, AgentState, now
from .tracking import resolve
from .xmltree import serialize

logger = logging.getLogger(__name__)

# A change group left idle this long, or this large, is committed automatically
# so its writes get revisions.
CHANGE_IDLE_SECONDS = 300
CHANGE_MAX_WRITES = 50
WAIT_POLL_SECONDS = 10
# Status codes the API uses when a write or lock conflicts with another lock.
LOCK_CONFLICT_STATUSES = (400, 405, 409, 423)
LOCK_CONFIRM_ATTEMPTS = 3
LOCK_CONFIRM_DELAY = 0.5  # seconds between confirmation reads
# Answers to finalizing a journaled commit at startup. Missing: drop it now.
# Uncertain (may mean the commit is unknown, or may be transient): drop it
# after this many startups. Anything else is retried.
MISSING_COMMIT_STATUSES = {404, 410}
UNCERTAIN_COMMIT_STATUSES = {400, 409, 500}
RECOVERY_ATTEMPTS = 3
MAX_SUSPENDED = 20
MAX_NOTE = 4000
METADATA_FIELD = re.compile(r"[A-Za-z_][\w.:-]*")
ATTRIBUTE_NAME = re.compile(r"^[A-Za-z_][\w.-]*(:[A-Za-z_][\w.-]*)?$")
# Characters of content returned to the agent at once.
SCOPE_LIMIT = 30_000
MAX_SCOPE_TARGETS = 20
MAX_SCOPE_REASON = 1000


def _serialized(method):
    """Run one WorkManager operation at a time.

    The MCP SDK handles tool calls concurrently; overlapping writes would race
    on locks, change groups and the journal.
    """

    @functools.wraps(method)
    async def wrapper(self, *args, **kwargs):
        async with self._operation_lock:
            return await method(self, *args, **kwargs)

    return wrapper


class _NeedsApproval(PolicyDenied):
    """Raised inside a locked edit when the person must be asked first."""

    def __init__(self):
        super().__init__("This needs the person's approval")


def _heretto_default(value: Optional[str]) -> bool:
    """Whether ``value`` is the status Heretto gives every new document
    (draft), whether or not the organization configures it."""
    return (value or "").strip().casefold() == "draft"


# An own-statuses set that matches nothing (unlike the empty set, which means
# "Heretto's first status that allows edits"): see stricter().
NO_OWN_STATUSES: frozenset[str] = frozenset({"\x00none"})


# Metadata values agents may set, beyond what Heretto checks: none limited by
# default. A status must still be one of the organization's (see
# _configured_status); the settings can limit which (HERETTO_ALLOWED_STATUSES).
DEFAULT_ALLOWED_METADATA: dict[str, list[str]] = {}


@dataclass(frozen=True)
class LockSettings:
    hold: str  # "change" or "work"
    when_locked: str  # "skip", "ask" or "wait"
    when_collaborative: str
    wait_timeout: int  # seconds


@dataclass(frozen=True)
class WorkflowSettings:
    locking: LockSettings
    work_type_locking: dict[str, LockSettings]
    work_types: dict[str, Optional[str]]  # name -> description
    allowed_metadata: dict[str, frozenset[str]]
    protected: dict[str, frozenset[str]]
    suggest_only: bool = False
    # Statuses in which a document the agent's account owns is its own: edited
    # as the agent likes, whatever the place's level for others' content.
    own_statuses: frozenset[str] = frozenset()
    # allow, ask or deny for each action in approvals.ACTIONS.
    actions: dict[str, str] = dataclass_field(
        default_factory=lambda: dict(DEFAULT_ACTIONS)
    )
    # Casefolded status name -> what the agent may do in it (policy
    # STATUS_RULES), stricter than Heretto's rule.
    status_rules: dict[str, str] = dataclass_field(default_factory=dict)
    # Casefolded statuses the agent may set only after the person approves.
    ask_statuses: frozenset[str] = frozenset()

    def lock_settings(self, work_type: Optional[str]) -> LockSettings:
        if work_type is None:
            return self.locking
        if work_type not in self.work_type_locking:
            raise PolicyError(
                f"Unknown work type {work_type!r}; configured: "
                f"{sorted(self.work_type_locking) or 'none'}"
            )
        return self.work_type_locking[work_type]


def build_workflow_settings(config: PolicyConfig) -> WorkflowSettings:
    base = LockSettings(**config.locking.model_dump())
    work_type_locking = {
        name: replace(
            base, **{k: v for k, v in wt.locking.model_dump().items() if v is not None}
        )
        for name, wt in config.work_types.items()
    }
    allowed = {**DEFAULT_ALLOWED_METADATA, **config.metadata.allowed}
    return WorkflowSettings(
        locking=base,
        work_type_locking=work_type_locking,
        work_types={name: wt.description for name, wt in config.work_types.items()},
        allowed_metadata={
            field: frozenset(values)
            for field, values in allowed.items()
            if "*" not in values
        },
        protected={
            field: frozenset(values)
            for field, values in config.protect.items()
            if values
        },
        suggest_only=config.suggest_only,
        own_statuses=frozenset(v.strip().casefold() for v in config.own_statuses),
        actions={**DEFAULT_ACTIONS, **config.actions},
        status_rules={k.strip().casefold(): v for k, v in config.status_rules.items()},
        ask_statuses=frozenset(v.strip().casefold() for v in config.ask_statuses),
    )


def stricter(a: WorkflowSettings, b: WorkflowSettings) -> WorkflowSettings:
    """What both sets of rules require: for settings saved while work is open,
    which can take things away at once but add them only once the work ends.
    Locking and work types stay as they are until then."""
    allowed = {}
    for field in a.allowed_metadata.keys() | b.allowed_metadata.keys():
        if field in a.allowed_metadata and field in b.allowed_metadata:
            allowed[field] = a.allowed_metadata[field] & b.allowed_metadata[field]
        else:
            allowed[field] = a.allowed_metadata.get(
                field, b.allowed_metadata.get(field)
            )
    protected = {
        field: a.protected.get(field, frozenset()) | b.protected.get(field, frozenset())
        for field in a.protected.keys() | b.protected.keys()
    }
    return replace(
        a,
        allowed_metadata=allowed,
        protected=protected,
        suggest_only=a.suggest_only or b.suggest_only,
        # Both are effective sets here (see server._narrow_now); nothing in
        # common is "none", never the empty set (Heretto's default).
        own_statuses=(a.own_statuses & b.own_statuses) or NO_OWN_STATUSES,
        actions={
            name: stricter_rule(a.actions.get(name, rule), b.actions.get(name, rule))
            for name, rule in DEFAULT_ACTIONS.items()
        },
        status_rules={
            status: min(
                a.status_rules.get(status, "edit"),
                b.status_rules.get(status, "edit"),
                key=STATUS_RULES.index,
            )
            for status in a.status_rules.keys() | b.status_rules.keys()
        },
        ask_statuses=a.ask_statuses | b.ask_statuses,
    )


def _scope_targets(targets: Any) -> list[Target]:
    """Validate a list of scope targets and build Target objects (handles
    aren't resolved here; apply_operations does that against the document)."""
    if not isinstance(targets, list) or not 1 <= len(targets) <= MAX_SCOPE_TARGETS:
        raise ContentError(
            f"targets must list 1 to {MAX_SCOPE_TARGETS} elements or attributes"
        )
    built = []
    for target in targets:
        if not isinstance(target, dict) or set(target) - {"handle", "attribute"}:
            raise ContentError(
                'Each target is {"handle": "e12"} or {"handle": "e12", '
                '"attribute": "name"}'
            )
        handle = target.get("handle")
        if not isinstance(handle, str) or not handle:
            raise ContentError("Each scope target needs a handle such as e12")
        attribute = target.get("attribute")
        if attribute is not None and not ATTRIBUTE_NAME.match(str(attribute)):
            raise ContentError(f"{attribute!r} isn't a valid attribute name")
        built.append(Target(handle, attribute))
    return built


# Suggestions-only mode: what each refused action is, and what to do instead.
SUGGEST_ONLY_SETTING = (
    'HERETTO_SUGGEST_ONLY, suggest_only in the policy file, or "Suggestions '
    'only" in the Claude Desktop extension'
)
SUGGEST_ONLY_REFUSED = {
    "edit": (
        "direct (untracked) changes",
        "Propose it as tracked changes: set track_changes to true on "
        "edit_document, or use suggest_change",
    ),
    "content": (
        "replacing a document's content",
        "Propose the change as tracked changes with edit_document "
        "(track_changes true) or suggest_change, or describe it in a comment",
    ),
    "resolve": (
        "accepting or rejecting suggestions",
        "Accepting or rejecting a suggestion applies an edit; leave it to a "
        "reviewer",
    ),
    "create": (
        "creating documents, folders or uploads",
        "Describe what should be created in a comment or in your reply",
    ),
    "metadata": (
        "changing metadata",
        "Propose the change in a comment (add_comment) instead",
    ),
    "publish": ("publishing", ""),
    "localize": ("starting localization jobs", ""),
}
SUGGEST_ONLY_NOTE = (
    "Suggestions-only mode is on: propose every change as tracked changes "
    "(edit_document with track_changes true, or suggest_change) or as comments, "
    "for a person to accept. Direct edits, update_document_content, replace_file, "
    "upload_file, create_document, create_folder, update_metadata, "
    "resolve_suggestion, publish and create_localization_job are refused."
)


class WorkError(RuntimeError):
    """A workflow tool was used out of order, e.g. writing without begin_work."""


MAX_BRANCHES_SHOWN = 30
# How much of a removed element the edit result quotes.
REMOVED_EXCERPT = 600

# A DITA file Heretto didn't validate after a write: usually no DOCTYPE, which
# also means publishing leaves it out.
NOT_VALIDATED = (
    "Heretto didn't validate this document. It usually means the DOCTYPE is "
    "missing or unknown, and publishing will leave the document out"
)


def _changeable(policy, branch: str) -> bool:
    """Whether the policy lets the agent change content somewhere in ``branch``."""
    path = (branch,)
    return any(
        policy.check(op, path).allowed
        or any(
            policy.check(op, s.path).allowed
            for s in policy.scopes
            if is_within(s.path, path)
        )
        for op in ("update_document_content", "create_document")
    )


def _require_reason(reason: Optional[str]) -> str:
    return check_reason(reason)


# edit_document operations that only add or resolve draft comments.
COMMENT_OPERATIONS = frozenset({"comment", "resolve_comment"})
# Writes that change what other maps and documents show, so the result says
# who else uses the document.
SHARED_USE_KINDS = frozenset({"content", "edit", "suggestion"})
MAP_EXTENSIONS = (".ditamap", ".bookmap")


def _edit_action(operations: Any, track_changes: bool) -> str:
    """What edit_document's operations amount to, for the status's editing
    rule: comments only, suggestions, direct edits, or resolving a suggestion
    (which applies or discards an edit)."""
    action = "comment"
    for op in operations if isinstance(operations, list) else []:
        name = op.get("op") if isinstance(op, dict) else None
        if name in COMMENT_OPERATIONS:
            continue
        if name == "resolve_suggestion":
            return "resolve"
        action = "suggest" if track_changes else "edit"
    return action


def _used_by(document_id: str, links: list[dict]) -> Optional[dict]:
    """How many other maps and documents link to a document; None if none."""
    sources = {}
    for link in links:
        source = link.get("source-file-id")
        if source and source != document_id:
            sources[source] = (link.get("source-file-uri") or "").lower()
    if not sources:
        return None
    maps = sum(1 for uri in sources.values() if uri.endswith(MAP_EXTENSIONS))
    documents = len(sources) - maps
    users = [
        f"{n} {word}{'' if n == 1 else 's'}"
        for n, word in ((maps, "map"), (documents, "other document"))
        if n
    ]
    return {
        "maps": maps,
        "documents": documents,
        "note": f"Used by {' and '.join(users)}: check the change suits each "
        "(get_inbound_links lists them; analyze_impact, if available, says how "
        "each uses this document)",
    }


def _signals(metadata: dict[str, str]) -> dict:
    """Validity signals Heretto sets on save."""
    valid = metadata.get("is-valid")
    return {
        "is_valid": None if valid is None else valid == "true",
        "error": metadata.get("validation-err-msg") or None,
        "broken_links": metadata.get("__has_broken_links") == "true",
    }


def _regressed(before: dict, after: dict) -> bool:
    return (
        (after["is_valid"] is False and before.get("is_valid") is not False)
        or (after["broken_links"] and not before.get("broken_links"))
        or (before.get("is_valid") is not None and after["is_valid"] is None)
    )


def _baseline(work: dict) -> dict:
    """Each changed document's checksum after this work's last write to it."""
    known = work.get("checksums") or {}
    return {d: known.get(d) for d in work.get("documents_changed") or []}


def _renamed(detail: Any, cards: list[dict]) -> Any:
    """``detail`` with each suggestion ID that took a card's ID replaced by it."""
    ids = {c["change_id"]: c["id"] for c in cards}

    def rename(value):
        if isinstance(value, str):
            return ids.get(value, value)
        if isinstance(value, list):
            return [rename(v) for v in value]
        if isinstance(value, dict):
            return {k: rename(v) for k, v in value.items()}
        return value

    return rename(detail)


def _with_notes(result: dict, extra: dict) -> dict:
    """``result`` updated with ``extra``, keeping both cards_note texts."""
    merged = {**result, **extra}
    notes = [d["cards_note"] for d in (result, extra) if d.get("cards_note")]
    if notes:
        merged["cards_note"] = "; ".join(notes)
    return merged


def _binary_type_check(expected: str, name: str, info: Optional[dict]) -> dict:
    """``stored_type`` read back after an upload of a binary file, and a
    warning if Heretto didn't store the file's real type."""
    if expected not in BINARY_TYPES.values():
        return {}
    if info is None:
        return {"warning": "Could not read back the type Heretto stored"}
    stored = normalize((info.get("mime-type") or {}).get("_text"))
    result = {"stored_type": stored or None}
    if stored != expected:
        why = (
            "its name has characters other than letters, digits, '.', '_' and "
            "'-', so it can't go through Heretto's web upload"
            if not web_upload_name(name)
            # Heretto stores each distinct content once, with the type it was
            # first stored with (seen live, and in Turbo's content table).
            else "Heretto keeps each distinct file content once, with the type "
            "it was first stored with, and these exact bytes are most likely "
            "already stored that way (for example by an earlier upload through "
            "the REST API). Re-saving or re-exporting the file gives it new "
            "bytes, which are stored with the right type"
        )
        result["warning"] = (
            f"Heretto stored {name} as {stored or 'no type'}, not {expected}: {why}. "
            "Publishing and the editor may treat it differently from files "
            "uploaded in Heretto"
        )
    return result


def _flat_metadata(info: dict) -> dict[str, str]:
    metas = (info.get("metadata") or {}).get("meta") or []
    if isinstance(metas, dict):
        metas = [metas]
    return {m.get("name"): m.get("_text", "") for m in metas}


class WorkManager:
    # Set by the server: one line naming the account, settings and write
    # scope, added to refusals about where the agent may work.
    identity: Optional[Callable[[], str]] = None

    """Runs agent edits as units of work made of short, attributed commits.

    Every write: check the document's rules, take (or confirm) our exclusive
    lock, write inside a commit, finalize the commit, then release the lock, in
    that order, so a revision exists before anyone else can edit.
    """

    def __init__(
        self,
        client,
        settings: WorkflowSettings,
        state: AgentState,
        agent_id: str,
        user: Optional[str] = None,
        is_own_account: bool = False,
        client_info: Callable[[], Optional[str]] = lambda: None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        sessions: Optional[Sessions] = None,
    ):
        self.client = client
        self.settings = settings
        # Claude's own statuses when the settings name none: the first status
        # in Heretto's workflow that allows edits (set by _statuses_ready).
        self._own_default: frozenset[str] = frozenset()
        # The person's approvals for the unit of work (approvals.py). The
        # server sets ``approvals.asker`` to the way the app can ask.
        self.approvals = Approvals(record=self._record_approval)
        self.client.on_refused_write = self._ask_to_write
        self.state = state
        self.agent_id = agent_id
        # The person behind the agent (HERETTO_USER).
        self.user = user
        # True when the agent authenticates as the person's own account.
        self.is_own_account = is_own_account
        self.client_info = client_info
        self.sleep = sleep
        self.clock = clock
        self._work: Optional[dict] = None
        self._change: Optional[dict] = None
        # Commits with no writes whose finalize failed: they don't protect any
        # change, so they don't hold locks back.
        self._empty_commits: set[str] = set()
        # Documents being read and edited, with their handles, and the scopes
        # declared in the active unit of work.
        self.documents = Documents(client, sessions)
        self.sessions = self.documents.sessions
        # Reads and writes take turns, so handles never change mid-call.
        self._operation_lock = self.documents.lock
        self._scopes: dict[str, Scope] = {}
        # Which other maps and documents use each document written in the
        # active unit of work: looked up once per document (None: no others,
        # or the lookup failed).
        self._used_by: dict[str, Optional[dict]] = {}
        # Whether suggestions get Review panel cards as they're made, as
        # Heretto's editor gives them. The server turns this off when the
        # administrator turns add_comment off (HERETTO_DISABLE_TOOLS).
        self.suggestion_cards = True

    @property
    def account(self) -> str:
        return self.client.settings.auth_account

    # Units of work

    @_serialized
    async def begin_work(
        self,
        title: str,
        intent: str,
        kind: Optional[str] = None,
        ticket: Optional[str] = None,
        branch: Optional[str] = None,
    ) -> dict:
        if self._work:
            self._refuse_if_active("call finish_work, or suspend_work to pause it")
        title = single_line(title, "title")
        if not title:
            raise ContentError("A title is required for the unit of work")
        ticket = single_line(ticket, "ticket", limit=100) or None
        kind = single_line(kind, "kind", limit=64) or None
        if intent is not None and (not isinstance(intent, str) or len(intent) > 4000):
            raise ContentError("intent must be text of at most 4000 characters")
        locking = self.settings.lock_settings(kind)
        config = await self._statuses_ready()
        self.approvals.reset()
        branch = await self._choose_branch(branch)
        asked = list(self.approvals.log)  # the person's choice of branch
        await self._claim()
        try:
            self._refuse_if_active("call finish_work, or suspend_work to pause it")
        except WorkError:
            self._unclaim()
            raise
        self._work = {
            "id": str(uuid.uuid4()),
            "title": title,
            "intent": intent,
            "kind": kind,
            "ticket": ticket,
            "branch": branch,
            "agent": self.agent_id,
            "started_at": now(),
            "commits": [],
            "documents_changed": [],
            "folders_created": [],
            "skipped": [],
            "validation_issues": [],
            "scopes": [],
        }
        self._scopes = {}
        self._used_by = {}
        self.approvals.reset()
        for entry in asked:
            self._record_approval(entry)
        self._save_work()
        self.client.work_branch = branch
        self._audit(
            "begin_work",
            title=title,
            intent=intent,
            kind=kind,
            ticket=ticket,
            branch=branch,
            agent=self.agent_id,
            client=self._client_name(),
            account=self.account,
            user=self.user,
            own_account=self.is_own_account,
        )
        return {
            "work_id": self._work["id"],
            "title": self._work["title"],
            "kind": kind,
            "branch": branch,
            "locking": asdict(locking),
            "protected": {k: sorted(v) for k, v in self.settings.protected.items()},
            "allowed_metadata": {
                k: sorted(v) for k, v in self.settings.allowed_metadata.items()
            },
            **({"mode": SUGGEST_ONLY_NOTE} if self.settings.suggest_only else {}),
            "own_statuses": sorted(self.own_statuses),
            **self._configuration(config),
        }

    async def _statuses_ready(self):
        """Heretto's configuration, loaded afresh, once it's checked that the
        settings' statuses are all Heretto's. Writing doesn't start without
        it: no status is guessed, and Heretto's per-status editing rules are
        never skipped."""
        try:
            config = await self.client.org_config(refresh=True)
        except CredentialsRefused:
            raise
        except Exception as e:
            raise PolicyDenied(
                "Heretto's statuses couldn't be loaded just now, and changes "
                "don't start without them (Claude follows each status's editing "
                f"rule). Try again in a moment. ({e})"
            ) from None
        if config.unavailable or not config.statuses:
            raise PolicyDenied(
                "Heretto didn't give its statuses ("
                + (config.unavailable or "it lists none")
                + "), and changes don't start without them: Claude follows each "
                "status's editing rule, and the settings name statuses that must "
                "be Heretto's. Reading still works. Ask the user to check that "
                "the agent's account can read the organization's configuration "
                "in Heretto"
            )
        problems = []
        settings_page = (
            " Ask the user to correct them in the settings page (open_settings, "
            "or `heretto-ccms-mcp configure`), which lists Heretto's statuses: "
            + ", ".join(f"{s.label} ({s.name})" for s in config.statuses)
            + "."
        )
        first_editable = next((s for s in config.statuses if s.editing == "full"), None)
        self._own_default = (
            frozenset({first_editable.name.casefold()}) if first_editable else frozenset()
        )

        def unknown(values) -> list[str]:
            return sorted(
                v
                for v in values
                if config.status(v) is None
                and not any(s.label.casefold() == v.casefold() for s in config.statuses)
            )

        named = {
            "Claude's own statuses": self.settings.own_statuses - NO_OWN_STATUSES,
            "Statuses Claude may set": self._allowed_statuses() or set(),
            "Statuses with their own rule": set(self.settings.status_rules),
            "Statuses Claude asks before setting": self.settings.ask_statuses,
            "Statuses never changed": {
                v
                for field, values in self.settings.protected.items()
                if field.casefold() == "status"
                for v in values
            },
        }
        not_editable = sorted(
            v
            for v in self.settings.own_statuses - NO_OWN_STATUSES
            if (config.status(v) is not None and config.status(v).editing != "full")
        )
        if not_editable:
            problems.append(
                f"Claude's own statuses include {', '.join(not_editable)}, which "
                "Heretto doesn't allow edits in: Claude's own documents are its "
                "drafts, so choose statuses that allow edits"
            )
        for what, values in named.items():
            missing = unknown(values)
            if missing:
                problems.append(
                    f"{what} include {', '.join(missing)}, which Heretto doesn't have"
                )
        if problems:
            raise PolicyDenied(
                "Changes can't start: " + "; ".join(problems) + "." + settings_page
            )
        return config

    def _configuration(self, config) -> dict:
        """The organization's statuses and creatable content types for
        begin_work."""
        allowed = self._allowed_statuses()
        result: dict = {
            "statuses": [
                {
                    "name": s.name,
                    "label": s.label,
                    "editing": s.editing,
                    "agent_may_set": allowed is None or s.name.casefold() in allowed,
                }
                for s in config.statuses
            ]
        }
        if config.content_types:
            labels: dict[str, list[str]] = {}
            for t in config.templates:
                labels.setdefault(t.content_type or "", []).append(t.label)
            result["content_types"] = [
                {
                    "name": c.name,
                    **({"templates": labels[c.name]} if c.name in labels else {}),
                }
                for c in config.content_types
                if c.creatable
            ]
        return result

    def _record_approval(self, entry: dict) -> None:
        """An approval question and its answer: in the audit log and, during
        work, in the work report."""
        self._audit("approval", **entry)
        if self._work is None:
            logger.info(f"Approval outside a unit of work: {entry}")
        if self._work is not None:
            self._work.setdefault("approvals", []).append(entry)
            self._save_work()

    async def ask(self, action: str, key: str, question: str) -> None:
        """Apply the settings' rule for ``action`` (approvals.ACTIONS): allow
        returns, deny refuses, ask asks the person."""
        rule = self.settings.actions.get(action, "deny")
        label = ACTIONS[action][0]
        if rule == "allow":
            return
        if rule == "deny":
            raise PolicyDenied(
                f"Your settings don't allow this ({label}): {question} The user "
                f"can allow it, or have Claude ask first, under \"When Claude "
                "asks\" in the settings page (open_settings)."
            )
        await self.approvals.require(
            f"{action}:{key}",
            question,
            f"\"{label}\" under \"When Claude asks\"",
            for_work=self._work is not None,
        )

    async def _ask_to_write(self, kind: str, op: str, where: str) -> bool:
        """The client's gate refused a write that a rule may let the person
        approve: ``kind`` is cross_branch, outside_places or create."""
        if self._work is None:
            return False
        if kind == "create":
            await self.approvals.require(
                f"create:{where}",
                f"Claude wants to create new content in {where}.",
                f"\"New content\" for {where} in \"Where Claude works\"",
            )
            return True
        rule = self.settings.actions.get(kind, "deny")
        if rule == "deny":
            return False  # the gate's own refusal says why
        if rule == "allow":
            return True
        question = {
            "cross_branch": (
                f"Claude wants to change {where}, on another branch than this "
                f"unit of work's ({self._work.get('branch')})."
            ),
            "outside_places": (
                f"Claude wants to change {where}, outside the places where your "
                "settings allow changes."
            ),
        }[kind]
        await self.ask(kind, where, question)
        return True

    @property
    def own_statuses_default(self) -> frozenset[str]:
        """Heretto's first status that allows edits (as of begin_work)."""
        return self._own_default

    @property
    def own_statuses(self) -> frozenset[str]:
        """Claude's own statuses: the settings', or else Heretto's first status
        that allows edits."""
        return self.settings.own_statuses or self._own_default

    def _own_configured(self, config) -> list:
        """Heretto's statuses that are Claude's own statuses, in Heretto's
        order (by name or label, as is_own matches them)."""
        own = self.own_statuses
        return [
            s
            for s in config.statuses
            if s.name.casefold() in own or s.label.casefold() in own
        ]

    def _allowed_statuses(self) -> Optional[set[str]]:
        """The statuses the policy lets agents set, case-folded; None if any."""
        for field, values in self.settings.allowed_metadata.items():
            if field.casefold() == "status":
                return {v.strip().casefold() for v in values}
        return None

    @_serialized
    async def current_work(self) -> dict:
        if not self._work:
            if not self.state.holds_lock:
                self.state.reload()  # another session may have paused work since
            paused = [
                {
                    "work_id": w["id"],
                    "title": w.get("title"),
                    "interrupted": bool(w.get("interrupted")),
                }
                for w in self.state.suspended
            ]
            if not paused:
                return {"active": False}
            return {
                "active": False,
                "paused": paused,
                "note": "Paused or interrupted work can be continued with "
                "resume_work (list_work has details)",
            }
        await self._expire_change()
        work = self._work
        return {
            "active": True,
            "work_id": work["id"],
            "title": work["title"],
            "kind": work["kind"],
            "ticket": work["ticket"],
            "branch": work.get("branch"),
            "open_change": (
                {
                    "commit_id": self._change["commit_id"],
                    "reason": self._change["reason"],
                    "documents": list(self._change["documents"]),
                }
                if self._change
                else None
            ),
            "commits": work["commits"],
            "documents_changed": work["documents_changed"],
            "skipped": work["skipped"],
            "validation_issues": work["validation_issues"],
            **({"approvals": work["approvals"]} if work.get("approvals") else {}),
            "locks_held": sorted(self.state.locks),
            **({"mode": SUGGEST_ONLY_NOTE} if self.settings.suggest_only else {}),
        }

    @_serialized
    async def finish_work(self, summary: str, impact: bool = True) -> dict:
        work = self._require_work()
        if self._change:
            await self._commit_change()
        warning = None
        still_open = await self._retry_pending_commits()
        for document_id in list(self.state.locks):
            if not await self._release_quietly(document_id, always=True):
                warning = (
                    "Some locks could not be released; they are retried when work next "
                    "begins, or on restart"
                )
        if still_open:
            warning = (
                "A commit is still open, so the locks protecting its change are kept; "
                "it is finalized and they are released when work next begins, or on "
                "restart"
            )
        # Whole-topic comments change no document, but are still open reviews.
        reviews_open, unchecked = await self._open_reviews(
            list(
                dict.fromkeys(
                    work["documents_changed"] + work.get("documents_commented", [])
                )
            )
        )
        impact = await self._impact(work["documents_changed"]) if impact else None
        report = {
            "work_id": work["id"],
            "title": work["title"],
            "branch": work.get("branch"),
            "summary": summary,
            "commits": work["commits"],
            "documents_changed": work["documents_changed"],
            "folders_created": work["folders_created"],
            "skipped": work["skipped"],
            "validation_issues": work["validation_issues"],
            **({"approvals": work["approvals"]} if work.get("approvals") else {}),
            **(
                {"documents_commented": work["documents_commented"]}
                if work.get("documents_commented")
                else {}
            ),
            "open_reviews": reviews_open,
            "open_reviews_unchecked": unchecked,
            "scopes": work.get("scopes", []),
            **({"impact": impact} if impact is not None else {}),
            **(
                {"localization_jobs": work["localization_jobs"]}
                if work.get("localization_jobs")
                else {}
            ),
            **(
                {"commits_abandoned": work["commits_abandoned"]}
                if work.get("commits_abandoned")
                else {}
            ),
            **({"warning": warning} if warning else {}),
        }
        self._audit("finish_work", summary=summary, report=report)
        self._scopes = {}
        self._used_by = {}
        self._work = None
        self.approvals.reset()
        self.client.work_branch = None
        self.state.set_work(None)
        self._unclaim()
        return report

    @_serialized
    async def suspend_work(self, note: str) -> dict:
        """Pause the active work: commit, release every lock, keep a resume note."""
        work = self._require_work()
        if not isinstance(note, str) or not note.strip() or len(note) > MAX_NOTE:
            raise ContentError(
                f"A note of at most {MAX_NOTE} characters is required: what's done "
                "and what's next"
            )
        if len(self.state.suspended) >= MAX_SUSPENDED:
            raise WorkError(
                f"{MAX_SUSPENDED} units of work are already suspended; resume and "
                "finish some first"
            )
        if self._change:
            await self._commit_change()
        warning = None
        still_open = await self._retry_pending_commits()
        for document_id in list(self.state.locks):
            if not await self._release_quietly(document_id, always=True):
                warning = (
                    "Some locks could not be released; they are retried when work next "
                    "begins, or on restart"
                )
        if still_open:
            warning = (
                "A commit is still open, so the locks protecting its change are kept; "
                "they are released once it is finalized"
            )
        entry = {
            **work,
            "note": note.strip(),
            "suspended_at": now(),
            "interrupted": False,
            "checksums": _baseline(work),
        }
        self._audit("suspend_work", note=entry["note"])
        self.state.suspend(entry)
        self._work = None
        self.approvals.reset()
        self.client.work_branch = None
        self._scopes = {}
        self._used_by = {}
        self._unclaim()
        return {
            "work_id": work["id"],
            "title": work["title"],
            "suspended": True,
            **({"warning": warning} if warning else {}),
        }

    @_serialized
    async def list_work(self) -> dict:
        if not self.state.holds_lock:
            self.state.reload()  # another session may have paused work since
        work = self._work
        return {
            "active": (
                {
                    "work_id": work["id"],
                    "title": work["title"],
                    "kind": work["kind"],
                    "ticket": work["ticket"],
                    "started_at": work["started_at"],
                }
                if work
                else None
            ),
            "suspended": [
                {
                    "work_id": w["id"],
                    "title": w.get("title"),
                    "kind": w.get("kind"),
                    "ticket": w.get("ticket"),
                    "note": w.get("note"),
                    "started_at": w.get("started_at"),
                    "suspended_at": w.get("suspended_at"),
                    "interrupted": bool(w.get("interrupted")),
                    "documents_changed": len(w.get("documents_changed", [])),
                }
                for w in self.state.suspended
            ],
        }

    @_serialized
    async def resume_work(self, work_id: str) -> dict:
        """Make suspended work active again and say what changed meanwhile."""
        if self._work:
            self._refuse_if_active("finish or suspend it first")
        await self._statuses_ready()
        await self._claim()
        try:
            self._refuse_if_active("finish or suspend it first")
            entry = next((w for w in self.state.suspended if w["id"] == work_id), None)
            if entry is None:
                raise WorkError(f"No suspended work {work_id!r}; see list_work")
        except WorkError:
            self._unclaim()
            raise
        changed, unavailable = [], []
        try:
            for document_id, before in (entry.get("checksums") or {}).items():
                try:
                    info = await self.client.get_document_info(document_id)
                except Exception:
                    unavailable.append({"document_id": document_id})
                    continue
                checksum = _flat_metadata(info).get("normalized-checksum")
                if checksum != before or not before:
                    changed.append(
                        {
                            "document_id": document_id,
                            "path": (info.get("xmldb-uri") or {}).get("_text"),
                        }
                    )
        except BaseException:  # cancelled: don't keep the account claimed
            self._unclaim()
            raise
        work = {
            k: v
            for k, v in entry.items()
            if k not in ("note", "suspended_at", "interrupted")
        }
        work.setdefault("scopes", [])
        self.state.resume(work_id, work)
        self._work = work
        self.client.work_branch = work.get("branch")
        self._scopes = {}
        self._used_by = {}
        self._audit(
            "resume_work",
            changed_while_paused=[d["document_id"] for d in changed],
            unavailable=[d["document_id"] for d in unavailable],
        )
        return {
            "work_id": work["id"],
            "title": work["title"],
            "kind": work.get("kind"),
            "ticket": work.get("ticket"),
            "note": entry.get("note"),
            "interrupted": bool(entry.get("interrupted")),
            "commits": work.get("commits", []),
            "commits_abandoned": work.get("commits_abandoned", []),
            "documents_changed": work.get("documents_changed", []),
            "changed_while_paused": changed,
            "unavailable": unavailable,
            "advice": (
                "Someone else changed these documents while the work was paused: "
                "read them again before editing"
                if changed
                else "Nothing this work changed was changed by anyone else"
            ),
        }

    async def _impact(self, document_ids: list[str]) -> dict:
        """What links to the changed documents, for the reviewer to consider."""
        try:
            impact = await analyze_impact(self.client, document_ids[:MAX_DOCUMENTS])
        except Exception as e:
            logger.warning(f"Impact analysis failed: {e}")
            return {"unchecked": True}
        if len(document_ids) > MAX_DOCUMENTS:
            impact["truncated"] = True
        return impact

    async def _open_reviews(self, document_ids: list[str]) -> tuple[list, list]:
        """What's undecided in these documents, and the ones that couldn't be
        read. Never raises: finishing work must not depend on this check."""
        found, unchecked = [], []
        for document_id in document_ids:
            try:
                content = await self.client.get_document_content(document_id)
                if len(content) > MAX_CONTENT_BYTES:
                    raise ContentError("Document is too large to check")
                items = {**open_reviews(content), "comments": []}
                anchored = {a["id"] for a in items["reviews"] if a["type"] == "comment"}
            except Exception:
                logger.exception(f"Could not check reviews in {document_id}")
                unchecked.append(document_id)
                continue
            try:
                records = await self.client.get_comments(document_id)
            except Exception:
                # The anchors in the content still show where comments are.
                logger.warning(f"Could not read comments on {document_id}")
            else:
                # The store says which comments are settled, and has their
                # text, so their anchors aren't listed again. Anchors with no
                # record stay listed.
                known = {r["id"] for r in records if r["type"] == "comment"}
                items["reviews"] = [
                    r
                    for r in items["reviews"]
                    if r["type"] != "comment" or r["id"] not in known
                ]
                items["comments"] = open_comments(records, anchored)
            if any(items.values()):
                found.append({"document_id": document_id, **items})
        return found, unchecked

    def _pins(self, document_id: str) -> list[str]:
        """Commits with writes our lock on the document protects."""
        entry = self.state.locks.get(document_id) or {}
        pins = list(entry.get("pending_commits", []))
        legacy = entry.get("pending_commit")  # journals written before 0.2
        if legacy and legacy not in pins:
            pins.append(legacy)
        return pins

    def _set_pins(self, document_id: str, pins: list[str]) -> None:
        if document_id in self.state.locks:
            entry = dict(self.state.locks[document_id])
            entry.pop("pending_commit", None)
            self.state.add_lock(document_id, {**entry, "pending_commits": pins})

    def _pin(self, document_id: str, commit_id: str) -> None:
        pins = self._pins(document_id)
        if commit_id not in pins:
            self._set_pins(document_id, pins + [commit_id])

    def _unpin(self, document_id: str, commit_id: Optional[str]) -> None:
        pins = self._pins(document_id)
        if commit_id in pins:
            self._set_pins(document_id, [c for c in pins if c != commit_id])

    def _is_pinned(self, document_id: str) -> bool:
        """Whether our lock protects a written change whose commit is still open."""
        return any(c in self.state.open_commits for c in self._pins(document_id))

    def _pending_commits(self) -> list[str]:
        """Journaled commits with writes that aren't finalized yet."""
        current = self._change["commit_id"] if self._change else None
        return [
            c
            for c in self.state.open_commits
            if c != current and c not in self._empty_commits
        ]

    async def _retry_pending_commits(self) -> list[str]:
        """Try to finalize commits left open by earlier failures; return the rest."""
        for commit_id in self._pending_commits():
            try:
                await self.client.finalize_commit(commit_id)
            except Exception as e:
                logger.warning(f"Commit {commit_id} still can't be finalized: {e}")
                continue
            self.state.remove_commit(commit_id)
            self._audit("finalized_late", commit_id=commit_id)
        return self._pending_commits()

    # Change groups

    @_serialized
    async def begin_change(self, reason: str) -> dict:
        self._require_work()
        reason = _require_reason(reason)
        await self._expire_change()
        if self._change:
            raise WorkError(
                f"A change is already open ({self._change['reason']!r}); "
                "call commit_change first"
            )
        commit_id = await self._open_commit(reason)
        self._change = {
            "commit_id": commit_id,
            "reason": reason,
            "documents": [],
            "writes": 0,
            "last_used": self.clock(),
        }
        self._audit("begin_change", commit_id=commit_id, reason=reason)
        return {"status": "open", "commit_id": commit_id, "reason": reason}

    @_serialized
    async def commit_change(self) -> dict:
        return await self._commit_change()

    async def _commit_change(self) -> dict:
        self._require_work()
        change = self._change
        if not change:
            raise WorkError(
                "No change is open; writes outside a change commit on their own"
            )
        # Finalize first: if it fails, the group stays open for a retry.
        await self._finalize(change["commit_id"], change["reason"])
        self._change = None
        for document_id in change["documents"]:
            self._unpin(document_id, change["commit_id"])
        self._record_commit(change["commit_id"], change["reason"], change["documents"])
        self._audit("commit_change", commit_id=change["commit_id"])
        unreleased = [
            d for d in change["documents"] if not await self._release_quietly(d)
        ]
        return {
            "status": "committed",
            "commit_id": change["commit_id"],
            "documents": change["documents"],
            **(
                {"warning": "Some locks could not be released; finish_work retries"}
                if unreleased
                else {}
            ),
        }

    async def _expire_change(self) -> None:
        change = self._change
        if change and (
            self.clock() - change["last_used"] > CHANGE_IDLE_SECONDS
            or change["writes"] >= CHANGE_MAX_WRITES
        ):
            self._audit("auto_commit_change", commit_id=change["commit_id"])
            await self._commit_change()

    # Documents

    @_serialized
    async def checkout(self, document_id: str, if_locked: Optional[str] = None) -> dict:
        """Take our lock on a document and return its current content."""
        self._require_work()
        # A checkout locks the document for writing, so it needs a status that
        # allows some change (viewing-only statuses allow none).
        info = await self._document(document_id, "lock")
        # Before locking: a lock taken for a read the policy refuses would
        # lock everyone else out for nothing.
        await self.client.authorize("get_document_content", document_id)
        blocked = await self._ensure_lock(document_id, info["path"], if_locked)
        if blocked:
            return blocked
        try:
            content = await self.client.get_document_content(document_id)
            if len(content) > MAX_CONTENT_BYTES:
                raise ContentError(
                    f"Document is too large to check out ({len(content) // 1024} KB, "
                    f"limit {MAX_CONTENT_BYTES // 1024} KB)"
                )
        except BaseException:
            await self._release_quietly(document_id, always=True)
            raise
        self._audit("checkout", document_id=document_id, path=info["path"])
        result = {
            "status": "checked_out",
            "document_id": document_id,
            "path": info["path"],
            "lock": "held",
        }
        try:
            result["content"] = content.decode("utf-8")
        except UnicodeDecodeError:
            # Never decode lossily: writing replaced characters back would
            # corrupt the document.
            result["content_base64"] = base64.b64encode(content).decode("ascii")
        return result

    @_serialized
    async def release(self, document_id: str) -> dict:
        self._require_work()
        if self._change and document_id in self._change["documents"]:
            raise WorkError(
                "This document is part of the open change; commit_change first"
            )
        if self._is_pinned(document_id):
            return {
                "status": "kept",
                "document_id": document_id,
                "reason": (
                    "A change was written but its commit isn't finalized yet; the "
                    "lock is kept until it is"
                ),
            }
        released = await self._release(document_id)
        return {
            "status": "released" if released else "not_held",
            "document_id": document_id,
        }

    @_serialized
    async def update_content(
        self,
        document_id: str,
        content: bytes,
        reason: str,
        if_locked: Optional[str] = None,
        file_mime: Optional[str] = None,
        rewrite_xml: bool = True,
    ) -> dict:
        """Replace a document's content: text from the agent, or with
        ``file_mime``, an uploaded file of that type. With ``rewrite_xml``
        false, XML documents are refused: agents edit those with
        edit_document."""
        self._require_work()
        await self.check_suggest_only("content")

        def check(info):
            # Judged by name: Heretto stores only XML or binary as the type.
            name = info["name"] or document_id
            if (
                not rewrite_xml
                and is_xml(info["mime_type"], info["name"])
                and stored_type(info["name"]) != "image/svg+xml"
            ):
                raise ContentError(
                    f"{name} is an XML document: change it with edit_document "
                    "(declare_scope first). To rewrite it completely, declare a "
                    "scope on its root element and use replace_element."
                )
            if file_mime is None and not is_text(info["mime_type"], info["name"]):
                raise ContentError(
                    f"{name} is a binary file; replace it with replace_file"
                )
            stored = stored_type(info["name"])
            if file_mime is not None and stored != file_mime:
                raise ContentError(
                    f"{name} is {stored or 'of an unsupported type'}, but the file is "
                    f"{file_mime}; upload it as a new file instead"
                )

        notes = []

        async def write(commit_id, info):
            mime = info["mime_type"] or file_mime or "application/xml"
            if (
                file_mime in BINARY_TYPES.values()
                and normalize(info["mime_type"]) != file_mime
                and web_upload_name(info["name"] or "")
            ):
                # Stored with the wrong type (REST uploads are stored as
                # application/octet-stream): a web upload over it corrects it.
                try:
                    await self.client.set_file_type(
                        document_id, info["name"], content, file_mime
                    )
                    mime = file_mime
                except (ContentError, httpx.HTTPStatusError) as e:
                    logger.warning(f"Type correction failed for {document_id}: {e}")
                    notes.append(f"Correcting the stored type failed: {e}")
            # Keep the document's stored type: a different Content-Type could
            # change it, and later XML checks would then be skipped. (Heretto
            # keeps a file's stored type on a REST content write either way.)
            await self.client.update_document_content(
                document_id, content, mime, commit_id=commit_id
            )

        async def keeps_reviews(info):
            # Read after locking, so nobody can add a comment in between.
            if is_xml(info["mime_type"], info["name"]):
                current = await self.client.get_document_content(document_id)
                check_anchors(current, content, self.account)
                check_draft_comments(current, content, self.account)
                check_doctype_kept(current, content, info["name"])

        result = await self._write(
            document_id,
            reason,
            if_locked,
            write,
            "content",
            content=content,
            check=check,
            verify=keeps_reviews,
            action="edit",
        )
        if file_mime in BINARY_TYPES.values() and "commit_id" in result:
            try:
                stored = await self.client.get_document_info(document_id)
            except Exception as e:
                logger.warning(f"Type read-back failed for {document_id}: {e}")
                stored = None
            name = ((stored or {}).get("name") or {}).get("_text") or document_id
            check = _binary_type_check(file_mime, name, stored)
            warnings = [result.get("warning"), *notes, check.pop("warning", None)]
            result.update(check)
            if any(warnings):
                result["warning"] = "; ".join(w for w in warnings if w)
        return result

    # Documents as trees: reading by handle, scoped edits, reviews

    @_serialized
    async def declare_scope(self, document_id: str, targets: list, reason: str) -> dict:
        """Record which parts of a document the agent is about to change, and
        why. Edits must stay inside a declared scope."""
        self._require_work()
        reason = _require_reason(reason)
        if len(reason) > MAX_SCOPE_REASON:
            raise ContentError(
                f"The scope's reason is too long (over {MAX_SCOPE_REASON} characters)"
            )
        _scope_targets(targets)  # validate shape before locking
        info = await self._document(document_id, "lock")
        await self.client.authorize("update_document_content", document_id)
        session = await self.documents.session(document_id)
        scope_targets, shown = [], []
        each = max(1000, SCOPE_LIMIT // len(targets))
        for target in targets:
            if not isinstance(target, dict) or set(target) - {"handle", "attribute"}:
                raise ContentError(  # pragma: no cover - checked by _scope_targets
                    'Each target is {"handle": "e12"} or {"handle": "e12", '
                    '"attribute": "name"}'
                )
            element = session.element(target.get("handle"))
            attribute = target.get("attribute")
            if attribute is not None and not ATTRIBUTE_NAME.match(str(attribute)):
                raise ContentError(f"{attribute!r} isn't a valid attribute name")
            scope_targets.append(Target(element.handle, attribute))
            entry = describe(element)
            if attribute is not None:
                entry.update(attribute=attribute, value=element.get(attribute))
            else:
                entry["xml"] = session.render(element, each)
            shown.append(entry)
        scope = Scope(
            f"scope-{uuid.uuid4().hex[:8]}", document_id, reason, scope_targets
        )
        self._scopes[scope.id] = scope
        record = {
            "scope_id": scope.id,
            "document_id": document_id,
            "path": info["path"],
            "reason": reason,
            "targets": [
                {
                    k: v
                    for k, v in t.items()
                    if k in ("handle", "element", "path", "attribute")
                }
                for t in shown
            ],
        }
        self._work.setdefault("scopes", []).append(record)
        self._save_work()
        self._audit("declare_scope", **record)
        return {"scope_id": scope.id, "document_id": document_id, "targets": shown}

    @_serialized
    async def edit_document(
        self,
        document_id: str,
        operations: list,
        reason: str,
        scope_id: Optional[str] = None,
        targets: Optional[list] = None,
        track_changes: bool = False,
        if_locked: Optional[str] = None,
        track_attributes_as: str = "attribute",
    ) -> dict:
        """Apply atomic operations as one commit, confined to a scope: given
        inline as ``targets`` or by ``scope_id`` from declare_scope. One of
        them is required, so no edit reaches parts the agent didn't name.
        ``track_attributes_as`` "element_replacement" records tracked
        attribute changes as a replacement of the element, which Heretto's
        editor can accept or reject (editing.ATTRIBUTE_MODES)."""
        self._require_work()
        await self.check_suggest_only(_edit_action(operations, track_changes))
        for op in operations if isinstance(operations, list) else []:
            if isinstance(op, dict) and op.get("op") == "resolve_suggestion":
                await self._ask_to_resolve(
                    document_id,
                    str(op.get("suggestion_id"))[:100],
                    op.get("action") == "accept",
                )
        reason = _require_reason(reason)
        message = reason
        if scope_id is not None:
            scope = self._scopes.get(scope_id)
            if scope is None:
                raise ContentError(
                    f"Unknown scope {scope_id!r}; declare_scope first (scopes end with "
                    "the unit of work)"
                )
            if scope.document_id != document_id:
                raise ContentError(
                    f"Scope {scope_id} is for document {scope.document_id}"
                )
            if targets is not None:
                raise ContentError("Give either scope_id or targets, not both")
            message = f"{reason}\n\nScope: {scope.reason}"[:4000]
        elif targets is not None:
            scope = Scope(
                f"inline-{uuid.uuid4().hex[:8]}",
                document_id,
                reason,
                _scope_targets(targets),
            )
        else:
            raise ContentError(
                "Name the parts you'll change: pass targets (the elements or "
                'attributes, for example [{"handle": "e12"}]), or a scope_id from '
                "declare_scope. Operations outside them are refused. To rewrite "
                "the whole document, target its root element"
            )

        rewrites: dict = {}

        removing: dict[str, dict] = {}

        def make(session):
            # What each removal takes out, from the version the agent targeted,
            # so the result can show it (the element is gone afterwards).
            for op in operations:
                if isinstance(op, dict) and op.get("op") == "remove_element":
                    try:
                        element = session.element(op.get("target"))
                    except ContentError:
                        continue
                    removing[op["target"]] = {
                        "element": describe(element)["element"],
                        "xml": session.render(element, REMOVED_EXCERPT),
                    }
            root = session.doc.root.handle
            replaced = {
                op.get("target")
                for op in operations
                if isinstance(op, dict)
                and op.get("op") in ("replace_element", "replace_content", "remove_element")
            }
            top = [
                c.handle
                for c in session.doc.root.children
                if getattr(c, "handle", None) is not None
            ]
            # The root itself, or every one of its parts: either way the
            # whole document is rewritten.
            rewrites["root"] = root in replaced or bool(top) and set(top) <= replaced
            rule = self.settings.actions.get("rewrite_document", "deny")
            if rewrites["root"] and rule != "allow" and not rewrites.get("approved"):
                raise _NeedsApproval()
            edited, results = apply_operations(
                session,
                scope,
                operations,
                track_changes,
                self.account,
                attributes=track_attributes_as,
            )
            removable = {
                r["suggestion_id"]
                for r in results
                if r.get("op") == "resolve_suggestion"
            }
            return edited, {"operations": results, "removable": removable}

        try:
            result = await self._edit_tree(
                document_id,
                message,
                if_locked,
                "edit",
                make,
                action=_edit_action(operations, track_changes),
            )
        except _NeedsApproval:
            # Asked outside the lock, then done again from the start.
            await self.ask(
                "rewrite_document",
                document_id,
                f"Claude wants to rewrite the whole of {document_id} (it targets "
                f"the root element). Its reason: {reason[:300]}",
            )
            rewrites["approved"] = True
            result = await self._edit_tree(
                document_id,
                message,
                if_locked,
                "edit",
                make,
                action=_edit_action(operations, track_changes),
            )
        if result.get("status") not in ("committed", "staged"):
            return result
        session = self.sessions.current(document_id)
        if session is None:
            return {**result, "track_changes": track_changes}
        # Show what changed: the scope's targets, and the elements the
        # operations created next to them (outside every target element).
        report_targets = list(scope.targets)
        shown = {t.handle for t in scope.targets if t.attribute is None}
        for r in result.get("operations", []):
            handle = r.get("handle")
            if not handle or handle in shown:
                continue
            try:
                node = session.element(handle)
            except ContentError:
                continue
            while node is not None and node.handle not in shown:
                node = node.parent
            if node is None:
                shown.add(handle)
                report_targets.append(Target(handle))
        updated = []
        each = max(1000, SCOPE_LIMIT // max(1, len(report_targets)))
        for target in report_targets:
            try:
                element = session.element(target.handle)
            except ContentError:
                updated.append(
                    {
                        "handle": target.handle,
                        "removed": True,
                        **removing.get(target.handle, {}),
                    }
                )
                continue
            entry = describe(element)
            if target.attribute is not None:
                entry.update(
                    attribute=target.attribute, value=element.get(target.attribute)
                )
            else:
                entry["xml"] = session.render(element, each)
            updated.append(entry)
        self._audit(
            "edit",
            document_id=document_id,
            scope_id=scope_id,
            track_changes=track_changes,
            track_attributes_as=track_attributes_as,
            rewrites_document=rewrites.get("root", False),
            operations=[
                {
                    k: v
                    for k, v in r.items()
                    if k in ("op", "target", "handle", "suggestion_ids")
                }
                for r in result.get("operations", [])
            ],
        )
        resolved = {
            r["suggestion_id"]: r.get("action") == "accept"
            for r in result.get("operations", [])
            if r.get("op") == "resolve_suggestion" and r.get("suggestion_id")
        }
        return _with_notes(
            {
                **result,
                "track_changes": track_changes,
                **(
                    {"track_attributes_as": track_attributes_as}
                    if track_attributes_as != "attribute"
                    else {}
                ),
                "updated": updated,
            },
            await self._close_cards(document_id, resolved),
        )

    async def _edit_tree(
        self,
        document_id: str,
        reason: str,
        if_locked: Optional[str],
        kind: str,
        make: Callable[[DocSession], tuple[DocSession, dict]],
        removable: frozenset = frozenset(),
        action: str = "edit",
        cards: Optional[str] = "new",
    ) -> dict:
        """Edit the document as it is once locked, write it, and keep its
        session (and handles) in step with what Heretto stored.

        ``cards``: which of this agent's suggestions get a Review panel card
        before the write, as Heretto's editor gives one when it makes a
        suggestion. "new": those this edit makes or changes (the default, so
        every path that writes tracked changes gives them cards); "all": every
        one of ours without a card (card_suggestions); None: none. The store
        picks a card's ID, so the cards are made first and the content is
        written with their IDs as the suggestions' IDs: one write, and the IDs
        never change afterwards. Cards are withdrawn if the write fails.

        After the write, this agent's existing cards follow the content as
        the editor keeps them (_sync_cards): a carded suggestion the edit
        removed entirely is archived, and one it grew or shrank has its card's
        label and excerpt updated."""
        self._require_work()
        edited: dict = {}

        async def prepare(info):
            name = info["name"] or document_id
            if not is_xml(info["mime_type"], info["name"]):
                raise ContentError(f"{name} isn't an XML document")
            session = await self.documents.session(document_id)
            changed, detail = make(session)
            # Review ops (resolve_suggestion) may remove their own markup; the
            # make hook reports which IDs, so the anchor check allows them.
            allowed = removable | frozenset(detail.pop("removable", ()))
            edited["own_before"] = own_changes(session.doc.root, self.account)
            edited["resolved"] = allowed
            new = serialize(changed.doc).encode("utf-8")
            if new != session.stored:
                check_well_formed(new)
                check_anchors(session.stored, new, self.account, allowed)
                check_draft_comments(session.stored, new, self.account)
            if cards:
                made, note = await self._make_cards(
                    document_id, session, changed, every=cards == "all"
                )
                if made:
                    edited["cards"] = [c["id"] for c in made]
                    changed = relabel_changes(
                        changed, {c["change_id"]: c["id"] for c in made}
                    )
                    new = serialize(changed.doc).encode("utf-8")
                    check_anchors(session.stored, new, self.account, allowed)
                    detail = _renamed(detail, made)
                    for card in made:
                        del card["change_id"]
                    detail["cards"] = made
                if note:
                    detail["cards_note"] = note
            if new == session.stored:
                raise ContentError("These changes leave the document as it was")
            changed.stored = new
            edited.update(content=new, session=changed, detail=detail)

        async def write(commit_id, info):
            await self.client.update_document_content(
                document_id,
                edited["content"],
                info["mime_type"] or "application/xml",
                commit_id=commit_id,
            )
            # Heretto normalizes what it stores; follow it so handles stay valid.
            try:
                stored = await self.client.get_document_content(document_id)
                edited["session"].sync(stored, ours=True)
                self.sessions.put(document_id, edited["session"])
            except Exception:
                logger.warning(f"Could not re-read {document_id} after writing")
                self.sessions.drop(document_id)

        try:
            result = await self._write(
                document_id,
                reason,
                if_locked,
                write,
                kind,
                verify=prepare,
                action=action,
            )
        except BaseException:
            for card_id in edited.get("cards", ()):
                await self._withdraw_comment(document_id, card_id, unless_anchored=True)
            raise
        if result.get("status") not in ("committed", "staged"):
            for card_id in edited.get("cards", ()):
                await self._withdraw_comment(document_id, card_id)
            return result
        if edited.get("cards"):
            self._audit(
                "comment",
                action="cards",
                document_id=document_id,
                cards=edited["cards"],
                reason=reason,
            )
            if result.get("status") == "committed":
                await self._show_cards(document_id, edited["cards"])
        return _with_notes(
            {**result, **edited.get("detail", {})},
            await self._sync_cards(document_id, edited, reason),
        )

    async def _sync_cards(self, document_id: str, edited: dict, reason: str) -> dict:
        """Keep this agent's existing Review panel cards in step with a write,
        as Heretto's editor does after an edit of its own (CommentPlugin's
        TCListener):

        - A carded suggestion the edit removed entirely from the content (its
          element replaced or removed, our own insertion deleted again) has
          its open card archived: status ``closed`` alone, as
          ``removeRecordedPiRemovals`` -> ``removeComment`` -> ``removeRecord``
          -> ``sendArchiveRequest`` sends it.
        - A carded suggestion the edit grew or shrank (a merged insertion) has
          its card's label and excerpt updated to editing.card_text, as
          ``MyTrackedChangeMutationEventHandler`` -> ``updateReviewRecord``
          does (client.update_card, narrowly).

        Only cards by this agent's account, never anyone else's; suggestions
        resolved by this write are left to _close_cards, and cards made by
        it are already current. Best effort: the content change stands, so
        problems are reported in cards_note, or, if Heretto changed more of a
        card than its text, in cards_warning."""
        before = edited.get("own_before") or {}
        session = edited.get("session")
        if not before or session is None:
            return {}
        root = session.doc.root
        after = own_changes(root, self.account)
        skip = set(edited.get("resolved", ())) | set(edited.get("cards", ()))
        gone = [i for i in before if i not in after and i not in skip]
        grown = [
            i for i in before if i in after and before[i] != after[i] and i not in skip
        ]
        if not self.suggestion_cards:
            grown = []
        if not gone and not grown:
            return {}
        try:
            records = {r["id"]: r for r in await self.client.get_comments(document_id)}
        except CredentialsRefused:
            raise
        except Exception as e:  # noqa: BLE001 - reported to the agent
            return {
                "cards_note": "Couldn't read the Review panel to bring this "
                f"agent's cards up to date: {e}"
            }

        def ours(record: Optional[dict]) -> bool:
            return (
                record is not None
                and record["type"] == CARD
                and (record["author"] or "").casefold() == self.account.casefold()
                and not record["archived"]
            )

        archived, updated, notes, warnings = [], [], [], []
        for change_id in gone:
            record = records.get(change_id)
            if not ours(record) or record["status"] != "open":
                continue
            try:
                await self.client.set_comment_status(document_id, change_id, ARCHIVED)
                archived.append({"id": change_id, "archived": True})
            except CredentialsRefused:
                raise
            except Exception as e:  # noqa: BLE001 - reported to the agent
                notes.append(f"card {change_id} couldn't be archived ({e})")
        for change_id in grown:
            record = records.get(change_id)
            if not ours(record):
                continue
            label, excerpt = card_text(root, change_id)
            if (record["text"], record["quote"]) == (label, excerpt):
                continue
            try:
                await self.client.update_card(
                    document_id, change_id, label, excerpt, self.account
                )
                updated.append({"id": change_id, "label": label, "text": excerpt})
            except CredentialsRefused:
                raise
            except CardChanged as e:
                logger.error(f"Card update changed more than its text: {e}")
                warnings.append(str(e))
            except Exception as e:  # noqa: BLE001 - reported to the agent
                notes.append(f"card {change_id}'s text couldn't be updated ({e})")
        out: dict = {}
        if archived:
            out["cards_archived"] = archived
        if updated:
            out["cards_updated"] = updated
        if notes:
            out["cards_note"] = (
                "The content change stands, but the Review panel wasn't brought "
                "up to date: " + "; ".join(notes)
            )
        if warnings:
            out["cards_warning"] = (
                "Tell the user: Heretto's review store changed more than this "
                "agent's card text. " + " ".join(warnings)
            )
        if archived or updated or warnings:
            self._audit(
                "comment",
                action="sync_cards",
                document_id=document_id,
                archived=[c["id"] for c in archived],
                updated=[c["id"] for c in updated],
                **({"warnings": warnings} if warnings else {}),
                reason=reason,
            )
        return out

    async def _make_cards(
        self, document_id: str, stored: DocSession, changed: DocSession, every: bool
    ) -> tuple[list[dict], Optional[str]]:
        """Make a Review panel card, as Heretto's editor makes one, for each of
        this agent's suggestions in ``changed`` that needs one: new or changed
        since ``stored`` (or, with ``every``, any) and with no record in the
        store. Returns the cards (``change_id`` is the suggestion's ID before
        it takes the card's) and a note if none could be made.

        All or nothing: if one card fails, those already made are withdrawn.
        Unless ``every`` (where cards are the point), a failure only leaves
        the suggestion without cards, with a note: the suggestion is what the
        agent was asked for, card_suggestions can give it a card later, and
        Heretto's editor still shows it in the content."""
        if not self.suggestion_cards and not every:
            return [], None
        before = own_changes(stored.doc.root, self.account)
        after = own_changes(changed.doc.root, self.account)
        wanted = [i for i, text in after.items() if every or before.get(i) != text]
        if not wanted:
            return [], None
        made: list[dict] = []
        try:
            have = {r["id"] for r in await self.client.get_comments(document_id)}
            for change_id in (i for i in wanted if i not in have):
                label, excerpt = card_text(changed.doc.root, change_id)
                record = await self.client.add_comment(
                    document_id, label, excerpt, record_type=CARD
                )
                made.append(
                    {
                        "id": record["id"],
                        "change_id": change_id,
                        "label": label,
                        "text": excerpt,
                        **(
                            {"previous_suggestion_id": change_id}
                            if change_id in before
                            else {}
                        ),
                    }
                )
                if record["type"] != CARD:
                    raise ContentError(
                        "Heretto didn't record the card as a suggestion's"
                    )
        except CredentialsRefused:
            raise
        except Exception as e:  # noqa: BLE001 - all or nothing, then decided below
            left = []
            for card in made:
                try:
                    await self.client.delete_comment(document_id, card["id"])
                except CredentialsRefused:
                    raise
                except Exception:  # noqa: BLE001 - reported
                    logger.exception(f"Couldn't withdraw card {card['id']}")
                    left.append(card["id"])
            if every:
                raise
            note = (
                "No Review panel card was made for the suggestions here, so "
                "reviewers see them in the content but not in the Review panel"
            )
            if isinstance(e, PolicyDenied):
                note += f": making cards isn't allowed here ({e})"
            else:
                note += f" ({e}). card_suggestions can add them later"
            if left:
                note += (
                    "; these cards couldn't be withdrawn and show as Not in "
                    f"content: {', '.join(left)}"
                )
            return [], note
        return made, None

    @_serialized
    async def card_suggestions(
        self, document_id: str, reason: str, if_locked: Optional[str] = None
    ) -> dict:
        """Give each of this agent's suggestions in a document that has no
        Review panel card one, as Heretto's editor makes it, in one committed
        write (the suggestions take their cards' IDs). Other people's
        suggestions are never given cards: a card is its suggestion's thread,
        and the store would show it as ours."""
        self._require_work()
        reason = _require_reason(reason)
        content = await self.client.get_document_content(document_id)
        records = await self.client.get_comments(document_id)
        have = {r["id"] for r in records}
        anchors = [
            a
            for a in reviews(content)
            if a["type"] != "comment" and a["id"] not in have
        ]
        mine = list(dict.fromkeys(a["id"] for a in anchors if self._by_me(a)))
        others = sorted(
            {a["author"] or "unknown" for a in anchors if not self._by_me(a)}
        )
        skipped = {
            "others_without_cards": len(
                {a["id"] for a in anchors if not self._by_me(a)}
            ),
            **({"other_authors": others} if others else {}),
        }
        if not mine:
            return {
                "status": "done",
                "document_id": document_id,
                "cards": [],
                **skipped,
                "note": "None of this agent's suggestions here is without a card",
            }
        await self._document(document_id, "comment")
        result = await self._edit_tree(
            document_id,
            reason,
            if_locked,
            "comment",
            lambda session: (session.copy(), {}),
            action="comment",
            cards="all",
        )
        if result.get("status") in ("committed", "staged"):
            self._audit(
                "comment",
                action="card_suggestions",
                document_id=document_id,
                cards=[
                    {"id": c["id"], "previous": c.get("previous_suggestion_id")}
                    for c in result.get("cards", [])
                ],
                reason=reason,
            )
        return {**result, **skipped}

    def _by_me(self, anchor: dict) -> bool:
        return (anchor.get("author") or "").casefold() == self.account.casefold()

    @_serialized
    async def suggest_change(
        self,
        document_id: str,
        find: str,
        replace_with: str,
        reason: str,
        if_locked: Optional[str] = None,
    ) -> dict:
        """Propose replacing exact text as a tracked change for review."""
        return await self._edit_tree(
            document_id,
            reason,
            if_locked,
            "suggestion",
            lambda session: suggest(session, find, replace_with, self.account),
            action="suggest",
        )

    @_serialized
    async def resolve_suggestion(
        self,
        document_id: str,
        suggestion_id: str,
        accept: bool,
        reason: str,
        if_locked: Optional[str] = None,
    ) -> dict:
        """Accept or reject one tracked change, removing only its markup, and
        close its Review panel card if it has one. A card whose suggestion
        isn't in the content ("Not in content") is closed on its own, as
        Heretto's editor does: there is nothing in the content to change."""
        self._require_work()
        await self.check_suggest_only("resolve")
        await self._ask_to_resolve(document_id, suggestion_id, accept)
        if await self._card_only(document_id, suggestion_id) is not None:
            return await self._close_card_only(
                document_id, suggestion_id, accept, reason
            )

        def make(session):
            edited = session.copy()
            detail = resolve(edited.doc.root, suggestion_id, accept)
            edited._assign()
            return edited, detail

        result = await self._edit_tree(
            document_id,
            reason,
            if_locked,
            "suggestion",
            make,
            removable=frozenset({suggestion_id}),
            action="resolve",
        )
        if result.get("status") not in ("committed", "staged"):
            return result
        return _with_notes(
            result, await self._close_cards(document_id, {suggestion_id: accept})
        )

    async def _card_only(self, document_id: str, change_id: str) -> Optional[dict]:
        """The open card of a suggestion with no markers in the content, if
        that's what ``change_id`` is; None otherwise, including when the
        store can't be read (the content resolve then reports the problem)."""
        content = await self.client.get_document_content(document_id)
        if change_id.encode() in content:
            return None  # in the content (resolve checks it's a suggestion)
        try:
            records = await self.client.get_comments(document_id)
        except CredentialsRefused:
            raise
        except Exception:  # noqa: BLE001 - the resolve reports the missing id
            return None
        return next(
            (
                r
                for r in records
                if r["id"] == change_id and r["type"] == CARD and not r["archived"]
            ),
            None,
        )

    async def _close_card_only(
        self, document_id: str, change_id: str, accept: bool, reason: str
    ) -> dict:
        self._require_work()
        reason = _require_reason(reason)
        await self._document(document_id, "resolve")
        closed = await self._close_cards(document_id, {change_id: accept}, strict=True)
        self._audit(
            "comment",
            action="close_card",
            document_id=document_id,
            comment_id=change_id,
            to="accepted" if accept else "rejected",
            reason=reason,
        )
        return {
            "status": "done",
            "suggestion_id": change_id,
            "action": "accepted" if accept else "rejected",
            "in_content": False,
            **closed,
            "note": (
                f"Suggestion {change_id} has no markers in the content (the Review "
                "panel shows it as Not in content), so only its card was closed; "
                "the content is unchanged"
            ),
        }

    async def _close_cards(
        self, document_id: str, decisions: dict, strict: bool = False
    ) -> dict:
        """Close the Review panel cards of resolved suggestions as Heretto's
        editor does: status accepted or rejected, then closed, which archives
        the card. Otherwise they'd stay open as "Not in content". Best effort
        unless ``strict``: the content change already stands, so a failure is
        reported, never raised (except a refused sign-in)."""
        if not decisions:
            return {}
        try:
            records = await self.client.get_comments(document_id)
        except CredentialsRefused:
            raise
        except Exception as e:  # noqa: BLE001 - reported to the agent
            if strict:
                raise
            return {"cards_note": f"Couldn't read the Review panel to close cards: {e}"}
        cards = {
            r.get("id"): r
            for r in records
            if r.get("type") == CARD and r.get("id") in decisions
        }
        closed, notes = [], []
        for change_id, accepted in decisions.items():
            card = cards.get(change_id)
            if card is None or card.get("archived"):
                continue  # no card, or already archived: nothing to close
            status = "accepted" if accepted else "rejected"
            try:
                if card.get("status") != status:
                    await self.client.set_comment_status(document_id, change_id, status)
                await self.client.set_comment_status(document_id, change_id, ARCHIVED)
                closed.append({"id": change_id, "status": status, "archived": True})
            except CredentialsRefused:
                raise
            except Exception as e:  # noqa: BLE001 - reported to the agent
                if strict:
                    raise
                notes.append(f"{change_id}: {e}")
        out = {}
        if closed:
            out["cards_closed"] = closed
        if notes:
            out["cards_note"] = (
                "The suggestions are resolved, but their Review panel cards "
                "couldn't be closed: " + "; ".join(notes)
            )
        return out

    @_serialized
    async def add_draft_comment(
        self,
        document_id: str,
        find: str,
        comment: str,
        reason: str,
        if_locked: Optional[str] = None,
    ) -> dict:
        """Add a DITA draft comment right after exact text."""
        comment_id = f"dc-{uuid.uuid4().hex[:12]}"
        return await self._edit_tree(
            document_id,
            reason,
            if_locked,
            "draft_comment",
            lambda session: (
                add_draft_comment(
                    session, find, comment, self.account, now(), comment_id
                ),
                {"comment_id": comment_id},
            ),
            action="comment",
        )

    # Review panel comments: records in Heretto's review store, anchored in
    # the content

    async def list_comments(self, document_id: str) -> list[dict]:
        return await read_threads(self.client, document_id)

    @_serialized
    async def add_comment(
        self,
        document_id: str,
        find: str,
        comment: str,
        reason: str,
        if_locked: Optional[str] = None,
        within: Optional[str] = None,
    ) -> dict:
        """Add a Review panel comment on exact text. Heretto assigns the ID the
        anchor needs, so the record comes first, and is withdrawn if the anchor
        isn't written."""
        self._require_work()
        reason = _require_reason(reason)
        if not isinstance(comment, str) or not comment.strip():
            raise ContentError("The comment must not be empty")
        # The document's rules first: nothing is created if it can't be changed.
        await self._document(document_id, "comment")
        # Fail on text that can't be anchored before a record exists.
        anchor_comment(
            await self.documents.session(document_id), find, "", "", 0, within
        )
        record = await self.client.add_comment(document_id, comment, find)
        comment_id = record["id"]
        millis = int(time.time() * 1000)
        try:
            result = await self._edit_tree(
                document_id,
                reason,
                if_locked,
                "comment",
                lambda session: (
                    anchor_comment(
                        session, find, comment_id, self.account, millis, within
                    ),
                    {"comment_id": comment_id},
                ),
                action="comment",
            )
        except BaseException:
            await self._withdraw_comment(document_id, comment_id, unless_anchored=True)
            raise
        if result.get("status") in ("blocked", "needs_decision"):
            await self._withdraw_comment(document_id, comment_id)
            return result
        self._audit(
            "comment",
            action="add",
            document_id=document_id,
            comment_id=comment_id,
            reason=reason,
        )
        if result.get("status") == "committed":
            await self._show_cards(document_id, [comment_id])
        return result

    async def _show_cards(self, document_id: str, card_ids: list[str]) -> None:
        """Make new Review panel cards appear in editors that have the
        document open. Heretto's editor shows a card made over REST only after
        a refresh, but does show a status update to it at once (tested on
        2026.12.08): so, once the anchor is saved, set each card's status to
        open, which it already is. Best effort: a card that isn't shown live
        still appears after a refresh."""
        for card_id in card_ids:
            try:
                await self.client.set_comment_status(document_id, card_id, "open")
            except CredentialsRefused:
                raise
            except Exception:  # noqa: BLE001 - only the live display is lost
                logger.warning(f"Couldn't show card {card_id} live", exc_info=True)

    @_serialized
    async def add_topic_comment(self, document_id: str, text: str, reason: str) -> dict:
        """Add a whole-topic comment (experimental): a Review panel comment on
        the document with no anchor in the content, so nothing is locked, read
        or written but the comment's record. Heretto has no document-level
        comments, so its Review panel shows one as "Not in content". It is for
        when an anchored comment isn't possible (someone else has the document
        locked, its rules allow no content changes) or the note is about the
        whole topic. The text starts with "[Whole topic]" so readers know the
        missing anchor is deliberate."""
        self._require_work()
        reason = _require_reason(reason)
        if (
            not isinstance(text, str)
            or not text.strip().removeprefix(TOPIC_PREFIX).strip()
        ):
            raise ContentError("The comment must not be empty")
        text = topic_comment_text(text)
        # Protection and the status's editing rule, as for any comment.
        info = await self._document(document_id, "comment")
        if not is_xml(info["mime_type"], info["name"]):
            raise ContentError(
                f"{info['path'] or document_id} isn't an XML document, so Heretto's "
                "Review panel can't show comments on it"
            )
        record = await self.client.add_comment(document_id, text, "")
        comment_id = record["id"]
        # The store answers some failures with an empty 200: read it back.
        stored = await self.client.get_comment(document_id, comment_id)
        if (stored["type"], stored["text"], stored["archived"]) != (
            "comment",
            text,
            False,
        ):
            raise ContentError(
                f"Heretto's review store didn't keep comment {comment_id} as sent "
                f"(type {stored['type']!r}, archived {stored['archived']}); check "
                "it with list_comments"
            )
        commented = self._work.setdefault("documents_commented", [])
        if document_id not in commented:
            commented.append(document_id)
        self._save_work()
        self._audit(
            "comment",
            action="topic_comment",
            document_id=document_id,
            comment_id=comment_id,
            reason=reason,
        )
        return {
            "status": "done",
            "comment_id": comment_id,
            "text": text,
            "whole_topic": True,
            "note": (
                "Heretto's Review panel shows this comment greyed out as "
                '"Not in content", because Heretto has no comments on a whole '
                "document. It changed nothing in the document"
            ),
        }

    async def _withdraw_comment(
        self, document_id: str, comment_id: str, unless_anchored: bool = False
    ) -> None:
        """Remove a comment record whose anchor wasn't written. If the write
        may have landed and its anchor is (or may be) in the content, the record
        stays: an anchor without one would show nothing in the Review panel."""
        try:
            if unless_anchored:
                content = await self.client.get_document_content(document_id)
                if comment_id.encode() in content:
                    return
            await self.client.delete_comment(document_id, comment_id)
        except Exception:
            logger.exception(f"Couldn't withdraw unanchored comment {comment_id}")

    @_serialized
    async def reply_to_comment(
        self,
        document_id: str,
        comment_id: str,
        text: str,
        reason: str,
        if_locked: Optional[str] = None,
    ) -> dict:
        """Reply to a comment or a suggestion. In Heretto a suggestion's
        Review panel card has the suggestion's ID, and people comment on it by
        replying there. Our own suggestion with no card gets one first."""
        self._require_work()
        reason = _require_reason(reason)
        if not isinstance(text, str) or not text.strip():
            raise ContentError("The reply must not be empty")
        await self._document(document_id, "comment")
        result: dict = {"status": "done"}
        records = await self.client.get_comments(document_id)
        if not any(r["id"] == comment_id for r in records):
            result = await self._suggestion_card(
                document_id, comment_id, reason, if_locked
            )
            if result.get("status") in ("blocked", "needs_decision"):
                return result
            comment_id = result["suggestion_id"]
        reply = await self.client.add_comment_reply(document_id, comment_id, text)
        self._audit(
            "comment",
            action="reply",
            document_id=document_id,
            comment_id=comment_id,
            reply_id=reply["id"],
            reason=reason,
        )
        return {**result, "comment_id": comment_id, "reply_id": reply["id"]}

    async def _suggestion_card(
        self, document_id: str, change_id: str, reason: str, if_locked: Optional[str]
    ) -> dict:
        """Give our own suggestion that has no Review panel card one, as
        Heretto's editor does when it makes a suggestion. The store chooses
        the card's ID, so the suggestion's markers take that ID; the card is
        withdrawn if they aren't written."""
        anchors = reviews(await self.client.get_document_content(document_id))
        parts = [a for a in anchors if a["id"] == change_id]
        if not parts:
            raise ContentError(
                f"{change_id} isn't a comment or suggestion on {document_id}: use "
                "an id from list_comments"
            )
        if parts[0]["type"] == "comment":
            raise ContentError(
                f"Comment {change_id} has no record in Heretto's review store, so "
                "it has no thread to reply to. Add a new comment with add_comment"
            )
        author = parts[0]["author"] or "unknown"
        if author.casefold() != self.account.casefold():
            raise ContentError(
                f"{author}'s suggestion {change_id} has no Review panel card in "
                "Heretto (it wasn't made in Heretto's editor), so it has no thread "
                "to reply to, and only its author can give it one. Comment on "
                "text next to it with add_comment, saying which suggestion you mean"
            )
        label, excerpt = card_text(
            (await self.documents.session(document_id)).doc.root, change_id
        )
        await self._document(document_id, "comment")
        record = await self.client.add_comment(
            document_id, label, excerpt, record_type=CARD
        )
        card_id = record["id"]
        try:
            if record["type"] != CARD:
                raise ContentError("Heretto didn't record the card as a suggestion's")
            result = await self._edit_tree(
                document_id,
                reason,
                if_locked,
                "comment",
                lambda session: (
                    relabel_change(session, change_id, card_id),
                    {"suggestion_id": card_id, "previous_suggestion_id": change_id},
                ),
                action="comment",
                cards=None,
            )
        except BaseException:
            await self._withdraw_comment(document_id, card_id, unless_anchored=True)
            raise
        if result.get("status") in ("blocked", "needs_decision"):
            await self._withdraw_comment(document_id, card_id)
            return result
        self._audit(
            "comment",
            action="card",
            document_id=document_id,
            comment_id=card_id,
            previous_suggestion_id=change_id,
            reason=reason,
        )
        return {
            **result,
            "note": (
                f"Suggestion {change_id} had no Review panel card, so it has one "
                f"now, and its id is {card_id}"
            ),
        }

    @_serialized
    async def set_comment_status(
        self,
        document_id: str,
        comment_id: str,
        status: str,
        reason: str,
        if_locked: Optional[str] = None,
    ) -> dict:
        """Resolve, reopen or archive a Review panel comment, as the panel's
        Resolve, Re-Open and Archive do. Archiving first removes the comment's
        anchor from the content with an ordinary locked, committed write (the
        editor's CommentArchiver), then sets the store status closed, which
        archives the record. A comment that isn't in the content is archived
        in the store alone. Suggestions' cards are closed by resolving the
        suggestion, and archived comments are left as they are, as in the
        editor."""
        self._require_work()
        reason = _require_reason(reason)
        if status not in STATUS_CHOICES:
            raise ContentError(
                f"Unknown status {status!r}: use one of {', '.join(STATUS_CHOICES)}"
            )
        doc = await self._document(document_id, "comment")
        record = await self.client.get_comment(
            document_id, comment_id, "set_comment_status"
        )
        if record["type"] == CARD:
            raise ContentError(
                f"{comment_id} is a suggestion's Review panel card. Accept or reject "
                "the suggestion with resolve_suggestion: that closes its card, as "
                "Heretto's editor does"
            )
        if record["type"] != "comment":
            raise ContentError(
                f"{comment_id} is a {record['type']} record, which Heretto's Review "
                "panel doesn't resolve or archive as a comment"
            )
        if record["archived"]:
            raise ContentError(
                f"Comment {comment_id} is archived. Heretto's Review panel doesn't "
                "reopen or change archived comments: add a new comment instead"
            )
        if status == "archived":
            self._check_archiving(doc["path"], record)
            if (record.get("author") or "").strip().casefold() != self.account.casefold():
                await self.ask(
                    "archive_comment",
                    f"{document_id}:{record['id']}",
                    f"Claude wants to archive {record.get('author') or 'someone'}'s "
                    f"Review panel comment in {doc['path'] or document_id}: "
                    f"\"{(record.get('text') or '')[:200]}\". Archiving removes it "
                    "from the content, and it can't be reopened.",
                )
        if record["status"] == status:
            return {
                "status": "done",
                "comment_id": comment_id,
                "comment_status": status,
                "archived": False,
                "note": f"Comment {comment_id} was already {status}",
            }
        result: dict = {"status": "done"}
        if status == "archived":
            result = await self._unanchor(document_id, comment_id, reason, if_locked)
            if result.get("status") in ("blocked", "needs_decision"):
                return result
        try:
            record = await self.client.set_comment_status(
                document_id, comment_id, ARCHIVED if status == "archived" else status
            )
        except CredentialsRefused:
            raise
        except Exception as e:
            if not result.get("anchor_removed"):
                raise
            raise ContentError(
                f"The anchor of comment {comment_id} was removed (committed), but "
                f"Heretto didn't archive the comment: {e}. Call set_comment_status "
                "archived again to finish: it's now archived in the store alone"
            ) from e
        self._audit(
            "comment",
            action="status",
            document_id=document_id,
            comment_id=comment_id,
            to=status,
            anchor_removed=bool(result.get("anchor_removed")),
            reason=reason,
        )
        return {
            **result,
            "status": result["status"],
            "comment_id": comment_id,
            "comment_status": record["status"],
            "archived": record["archived"],
        }

    async def _ask_to_resolve(
        self, document_id: str, suggestion_id: str, accept: bool
    ) -> None:
        """Apply the resolve_suggestion rule to someone else's suggestion."""
        if self.settings.actions.get("resolve_suggestion") == "allow":
            return
        content = await self.client.get_document_content(document_id)
        found = next((r for r in reviews(content) if r["id"] == suggestion_id), None)
        author = (found or {}).get("author") or ""
        if author.strip().casefold() == self.account.casefold():
            return  # Claude's own suggestion
        await self.ask(
            "resolve_suggestion",
            f"{document_id}:{suggestion_id}",
            f"Claude wants to {'accept' if accept else 'reject'} "
            f"{author or 'someone'}'s suggestion {suggestion_id} in "
            f"{document_id}: \"{((found or {}).get('text') or '')[:200]}\".",
        )

    def _check_archiving(self, path: Optional[str], record: dict) -> None:
        """Refuse archiving someone else's comment unless the place's level
        for other people's content is Edit, and in suggestions-only mode.
        Archiving removes the comment's anchor and the Review panel can't
        reopen it, so unlike resolving it can't be undone."""
        author = (record.get("author") or "").strip()
        if author.casefold() == self.account.casefold():
            return
        whose = f"{author}'s comment" if author else "someone else's comment"
        hint = (
            "Resolve it instead (set_comment_status resolved), which can be "
            "reopened, or leave archiving it to its author"
        )
        if self.settings.suggest_only:
            raise PolicyDenied(
                f"Suggestions-only mode is on ({SUGGEST_ONLY_SETTING}), so archiving "
                f"{whose} {record['id']} isn't allowed: archiving removes it from "
                f"the content and the Review panel can't reopen it. {hint}."
            )
        where = (
            normalize_path(path, self.client.settings.heretto_org) if path else None
        )
        level = self.client.policy.others_level_at(where)
        if level != "edit":
            raise PolicyDenied(
                f"Comment {record['id']} is {whose}. Archiving it removes it from "
                "the content and the Review panel can't reopen it, so it needs the "
                "Edit level for other people's content; where "
                f"{path or 'this document'} is, the settings allow {level}. {hint}."
            )

    async def _unanchor(
        self, document_id: str, comment_id: str, reason: str, if_locked: Optional[str]
    ) -> dict:
        """Remove an archived comment's anchor from the content, if it's there."""
        content = await self.client.get_document_content(document_id)
        if not any(
            a["id"] == comment_id and a["type"] == "comment" for a in reviews(content)
        ):
            return {"status": "done", "anchor_removed": False}
        return await self._edit_tree(
            document_id,
            reason,
            if_locked,
            "comment",
            lambda session: (
                unanchor_comment(session, comment_id),
                {"anchor_removed": True},
            ),
            removable=frozenset({comment_id}),
            action="comment",
        )

    @_serialized
    async def resolve_draft_comment(
        self,
        document_id: str,
        comment_id: str,
        disposition: str,
        reason: str,
        if_locked: Optional[str] = None,
    ) -> dict:
        """Set a draft comment's disposition, e.g. completed or rejected."""
        return await self._edit_tree(
            document_id,
            reason,
            if_locked,
            "draft_comment",
            lambda session: (
                set_disposition(session, comment_id, disposition),
                {"comment_id": comment_id, "disposition": disposition},
            ),
            action="comment",
        )

    @_serialized
    async def update_metadata(
        self,
        document_id: str,
        metadata: dict[str, str],
        reason: str,
        if_locked: Optional[str] = None,
    ) -> dict:
        self._require_work()
        await self.check_suggest_only("metadata")
        metadata = await self._configured_status(metadata)
        self._validate_metadata(metadata)
        await self._ask_to_set(metadata, document_id)

        async def write(commit_id, info):
            await self.client.update_metadata(
                document_id, metadata, commit_id=commit_id
            )

        return await self._write(document_id, reason, if_locked, write, "metadata")

    @_serialized
    async def create_document(
        self,
        folder_id: str,
        name: str,
        content: Optional[bytes],
        reason: str,
        mime_type: str = "application/xml",
        metadata: Optional[dict[str, str]] = None,
        template: Optional[str] = None,
        template_values: Optional[dict[str, str]] = None,
    ) -> dict:
        """Create a document from ``content``, or with ``template`` (a label
        or ID from list_templates) from that template, its placeholders filled
        as Heretto fills them. ``template_values`` gives values for the
        placeholders the server can't fill (such as the author's name)."""
        self._require_work()
        await self.check_suggest_only("create")
        reason = _require_reason(reason)
        check_name(name)
        if template is not None:
            if content is not None:
                raise ContentError(
                    "Give content or template, not both. To change a template's "
                    "content, read it with get_template and pass the result as "
                    "content"
                )
            content = await self._from_template(template, name, template_values or {})
        elif template_values:
            raise ContentError("template_values only go with a template")
        elif content is None:
            raise ContentError("Give the new document's content, or a template")
        if is_xml(mime_type, name):
            check_well_formed(content)  # also refuses empty content
            # Review markup in new content must be the agent's own.
            check_anchors(b"", content, self.account)
            check_draft_comments(b"", content, self.account)
            check_doctype(content, name)
        metadata = await self._configured_status(metadata or {}) or None
        self._validate_metadata(metadata or {})
        await self._ask_to_set(metadata or {}, f"{name} (new, in folder {folder_id})")
        metadata = await self._new_status(metadata)
        await self._expire_change()
        await self._check_unique(folder_id, name)
        change = self._change
        commit_id = change["commit_id"] if change else await self._open_commit(reason)
        error = None
        created = False
        document_id = None
        try:
            try:
                document_id = await self.client.create_document(
                    folder_id,
                    name,
                    content,
                    mime_type,
                    metadata,
                    commit_id=commit_id,
                    fill_file_uuid=template is not None,
                )
                created = True
                # Recorded at once, so a later failure can't lose it.
                self._record_change(document_id)
            except PartialCreateError as e:
                created = True
                # The document exists (empty, or without its metadata or
                # history entry): record it so it isn't lost.
                for stored_id in e.document_ids:
                    self._record_change(stored_id)
                    self._work["validation_issues"].append(
                        {
                            "document_id": stored_id,
                            "path": None,
                            "commit_id": commit_id,
                            "error": f"Content upload failed: {e.__cause__}",
                            "broken_links": False,
                        }
                    )
                    self._audit("partial_create", document_id=stored_id, error=str(e))
                self._save_work()
                raise
            stored_info = await self.client.get_document_info(document_id)
            metadata = _flat_metadata(stored_info)
            after = _signals(metadata)
            self._remember_checksum(document_id, metadata)
        except BaseException as e:
            error = e
            raise
        finally:
            if not change:
                await self._finish_auto_commit(
                    commit_id, reason, document_id, error, created, locked=False
                )
        type_check = _binary_type_check(mime_type, name, stored_info)
        validation = self._record_validation(document_id, None, commit_id, {}, after)
        if change:
            self._touch_change(document_id)
        else:
            self._record_commit(commit_id, reason, [document_id])
        self._record_change(document_id)
        self._audit(
            "write",
            kind="create",
            document_id=document_id,
            folder_id=folder_id,
            name=name,
            commit_id=commit_id,
            reason=reason,
        )
        return {
            "status": "staged" if change else "committed",
            "document_id": document_id,
            "commit_id": commit_id,
            "revision_recorded": change is None,
            "validation": validation,
            **type_check,
            **({"template": template} if template is not None else {}),
        }

    async def _from_template(
        self, wanted: str, name: str, given: dict[str, str]
    ) -> bytes:
        """A template's content with the placeholders filled: the server's
        own, then ``given`` for the rest. Refuses it if any are left, or if
        ``given`` names a placeholder the template doesn't leave to the agent."""
        template, raw = await self.client.get_template(wanted)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ContentError(
                f"Template {template.label!r} isn't UTF-8 text"
            ) from None
        filled, unfilled = fill_template(text, name, self.account, datetime.now())
        extra = sorted(set(given) - set(unfilled))
        if extra:
            raise ContentError(
                f"template_values names placeholders the template doesn't leave "
                f"for you to fill: {', '.join(extra)}. Yours to fill: "
                f"{', '.join(unfilled) or 'none'}"
            )
        missing = [tag for tag in unfilled if tag not in given]
        if missing:
            raise ContentError(
                f"Template {template.label!r} has placeholders the server can't "
                f"fill: {', '.join(missing)}. Pass a value for each in "
                "template_values (for example the author's name for "
                "[CURRENT_USER_FIRSTNAME]), using the exact tag as the key"
            )
        for tag in unfilled:
            filled = filled.replace(
                tag, escape(given[tag], {'"': "&quot;", "'": "&apos;"})
            )
        return filled.encode("utf-8")

    @_serialized
    async def create_folder(
        self,
        parent_folder_id: str,
        name: str,
        reason: str,
        metadata: Optional[dict[str, str]] = None,
    ) -> dict:
        """Create a folder. Folders aren't versioned, so this is recorded only in
        the work log and report."""
        work = self._require_work()
        await self.check_suggest_only("create")
        reason = _require_reason(reason)
        check_name(name)
        self._validate_metadata(metadata or {})
        await self._check_unique(parent_folder_id, name)
        folder_id = await self.client.create_folder(parent_folder_id, name, metadata)
        work["folders_created"].append(folder_id)
        self._save_work()
        self._audit(
            "create_folder",
            folder_id=folder_id,
            parent_folder_id=parent_folder_id,
            name=name,
            reason=reason,
        )
        return {"status": "created", "folder_id": folder_id}

    @_serialized
    async def create_localization_job(
        self,
        map_id: str,
        locales: list[str],
        job_type: str,
        notes: str,
        reason: str,
    ) -> dict:
        """Start a localization job on a map. It changes no content, so it is
        recorded only in the work log and report."""
        work = self._require_work()
        await self.check_suggest_only("localize")
        reason = _require_reason(reason)
        await self.ask(
            "translation",
            f"{map_id}:{job_type}:{','.join(sorted(locales))}",
            f"Claude wants to start a {job_type} translation job for map {map_id}, "
            f"to {', '.join(locales)}. Its reason: {reason[:300]}",
        )
        job = await self.client.create_localization_job(
            map_id, locales, job_type, notes
        )
        work.setdefault("localization_jobs", []).append(job["id"])
        self._save_work()
        self._audit(
            "create_localization_job",
            map_id=map_id,
            job_id=job["id"],
            job_type=job_type,
            locales=job["locales"],
            reason=reason,
        )
        return {"status": "created", "job": job}

    async def _write(
        self,
        document_id: str,
        reason: str,
        if_locked: Optional[str],
        write: Callable[[str, dict], Awaitable[None]],
        kind: str,
        content: Optional[bytes] = None,
        check: Optional[Callable[[dict], None]] = None,
        verify: Optional[Callable[[dict], Awaitable[None]]] = None,
        action: Optional[str] = None,
    ) -> dict:
        self._require_work()
        await self.check_suggest_only("metadata" if kind == "metadata" else action or "")
        reason = _require_reason(reason)
        await self._expire_change()
        place_action = "edit" if kind == "metadata" else None
        info = await self._document(document_id, action, place_action)
        if check:
            check(info)
        if content is not None and is_xml(info["mime_type"], info["name"]):
            # Judged by the stored type, so non-XML can't reach an XML document.
            check_well_formed(content)
        blocked = await self._ensure_lock(document_id, info["path"], if_locked)
        if blocked:
            return blocked

        change = self._change
        commit_id = None
        error = None
        wrote = attempted = rejected = False
        after = None
        warnings = []
        try:
            # Re-read now that we hold the lock: while we waited, someone may
            # have approved or published the document.
            info = await self._document(document_id, action, place_action)
            if verify:
                await verify(info)
            commit_id = (
                change["commit_id"] if change else await self._open_commit(reason)
            )
            # Pin the lock to the commit before writing, so after a crash the
            # journal shows which lock protects which unfinalized change.
            self._pin(document_id, commit_id)
            try:
                attempted = True
                await write(commit_id, info)
            except httpx.HTTPStatusError as e:
                # A 4xx means the write was refused; anything else may have
                # landed even though it failed.
                rejected = 400 <= e.response.status_code < 500
                if e.response.status_code not in LOCK_CONFLICT_STATUSES:
                    raise
                lock = classify(await self.client.get_lock(document_id))
                if lock.kind == LockKind.NONE or self._is_mine(lock, document_id):
                    raise
                # Someone else got in first, e.g. a live editing session.
                self.state.remove_lock(document_id)
                return self._blocked(document_id, lock, "skipped")
            # The write has landed: record it before anything else can fail.
            wrote = True
            if change:
                self._touch_change(document_id)
            self._record_change(document_id)
            try:
                metadata = _flat_metadata(
                    await self.client.get_document_info(document_id)
                )
                after = _signals(metadata)
                self._remember_checksum(document_id, metadata)
            except Exception as e:
                self._remember_checksum(document_id, {})
                logger.warning(f"Validity read-back failed for {document_id}: {e}")
                warnings.append("Could not read the validity flags after the write")
        except BaseException as e:
            error = e
            raise
        finally:
            maybe_wrote = wrote or (attempted and not rejected)
            if not change:
                await self._finish_auto_commit(
                    commit_id, reason, document_id, error, maybe_wrote
                )
            elif error is not None and document_id not in change["documents"]:
                if not maybe_wrote:
                    self._unpin(document_id, commit_id)
                # Kept while pinned: the group's commit may hold this write.
                await self._release_quietly(document_id, always=True)

        if not change:
            self._record_commit(commit_id, reason, [document_id])
        validation = (
            self._record_validation(
                document_id, info["path"], commit_id, _signals(info["metadata"]), after
            )
            if after is not None
            else None
        )
        held = document_id in self.state.locks
        if held and not change and self._lock_settings().hold == "change":
            warnings.append(
                "The lock could not be released; finish_work will release it"
            )
        self._audit(
            "write",
            kind=kind,
            document_id=document_id,
            path=info["path"],
            commit_id=commit_id,
            reason=reason,
            checksum_before=info["metadata"].get("normalized-checksum"),
        )
        used_by = (
            await self._shared_use(document_id) if kind in SHARED_USE_KINDS else None
        )
        return {
            "status": "staged" if change else "committed",
            "document_id": document_id,
            "path": info["path"],
            "commit_id": commit_id,
            "revision_recorded": change is None,
            "lock": "held" if held else "released",
            "validation": validation,
            **({"used_by": used_by} if used_by else {}),
            **({"warning": "; ".join(warnings)} if warnings else {}),
        }

    async def _ask_shared(self, document_id: str, path: Optional[str]) -> None:
        """Apply the shared_content rule before changing a document that other
        maps or documents use (as far as the where-used lookup can tell)."""
        if self.settings.actions.get("shared_content", "allow") == "allow":
            return
        used = await self._shared_use(document_id)
        if not used:
            return
        await self.ask(
            "shared_content",
            document_id,
            f"Claude wants to change {path or document_id}, which "
            f"{used['maps']} map(s) and {used['documents']} other document(s) "
            "use, so the change reaches them too.",
        )

    async def _shared_use(self, document_id: str) -> Optional[dict]:
        """Which other maps and documents link to this one, from one
        where-used request per document per unit of work. Links from places
        the policy hides are left out, as get_inbound_links leaves them out.
        A failed lookup is only logged: the write has already landed."""
        if document_id not in self._used_by:
            try:
                links = await self.client.get_inbound_links(document_id)
                self._used_by[document_id] = _used_by(document_id, links)
            except Exception as e:
                logger.info(f"Where-used lookup failed for {document_id}: {e}")
                self._used_by[document_id] = None
        return self._used_by[document_id]

    async def _finish_auto_commit(
        self,
        commit_id: Optional[str],
        reason: str,
        document_id: Optional[str],
        error: Optional[BaseException],
        wrote: bool,
        locked: bool = True,
    ) -> None:
        """Finalize a one-write commit, then release its lock.

        If a commit with a write can't be finalized, its lock is kept: the
        change has no revision yet, so no one else should edit until it is
        finalized (by finish_work or recover()). An empty commit's failure is
        harmless and only logged. A cleanup failure never hides the original
        error.
        """
        if commit_id is not None:
            try:
                await self._finalize(commit_id, reason)
            except Exception as e:
                logger.exception(f"Could not finalize commit {commit_id}")
                if not wrote:
                    self._empty_commits.add(commit_id)
                else:
                    if document_id and locked:
                        # Keep this lock until the commit is finalized.
                        self._pin(document_id, commit_id)
                    if error is None:
                        self._record_commit(
                            commit_id, reason, [document_id] if document_id else []
                        )
                        raise RuntimeError(
                            f"The change to {document_id or 'the document'} was "
                            f"written, but its commit {commit_id} could not be "
                            f"finalized ({e}). It will be finalized automatically "
                            "later. Do not repeat the write."
                        ) from e
                    return
        if document_id and locked:
            self._unpin(document_id, commit_id)
            # A failed release is retried by finish_work and recover().
            await self._release_quietly(document_id)

    async def _release_quietly(self, document_id: str, always: bool = False) -> bool:
        """Release our lock unless a commit still needs it; True if not held after."""
        if not always and self._lock_settings().hold != "change":
            return True
        if self._is_pinned(document_id):
            return False
        try:
            await self._release(document_id)
        except Exception:
            logger.exception(f"Could not release lock on {document_id}")
            return False
        return True

    def _record_validation(
        self,
        document_id: str,
        path: Optional[str],
        commit_id: str,
        before: dict,
        after: dict,
    ) -> dict:
        validation = {**after, "regressed": _regressed(before, after)}
        unvalidated = after["is_valid"] is None and (path or "").lower().endswith(
            DITA_EXTENSIONS
        )
        if unvalidated:
            validation["error"] = validation["error"] or NOT_VALIDATED
        if validation["regressed"] or unvalidated:
            issue = {
                "document_id": document_id,
                "path": path,
                "commit_id": commit_id,
                "error": validation["error"],
                "broken_links": after["broken_links"],
            }
            self._work["validation_issues"].append(issue)
            self._save_work()
            self._audit("validation_regression", **issue)
        return validation

    async def _check_unique(self, folder_id: str, name: str) -> None:
        """Refuse a name already used in the folder, with a clear error."""
        listing = await self.client.get_folder(folder_id)
        children = listing.get("children") or {}
        existing = set()
        for kind in ("resource", "folder"):
            items = children.get(kind) or []
            for item in items if isinstance(items, list) else [items]:
                existing.add((item.get("name") or "").casefold())
        if name.casefold() in existing:
            raise ContentError(f"{name!r} already exists in this folder")

    # Rules

    async def check_suggest_only(self, action: str) -> None:
        """Refuse ``action`` in suggestions-only mode, before anything is sent,
        unless the settings let the person approve it (suggest_only_edits).
        Actions: those of the editing rules ("edit", "resolve"; "comment",
        "suggest" and "lock" are allowed) and "content", "create", "metadata",
        "publish", "localize"."""
        if not self.settings.suggest_only or action not in SUGGEST_ONLY_REFUSED:
            return
        what, hint = SUGGEST_ONLY_REFUSED[action]
        if self.settings.actions.get("suggest_only_edits") == "ask" and self._work:
            await self.approvals.require(
                f"suggest_only_edits:{action}",
                f"Suggestions-only mode is on, and Claude wants to make {what}. "
                "Allowing it for the unit of work allows this kind of change in "
                "every document until the work ends.",
                "\"Suggestions only\"",
            )
            return
        raise PolicyDenied(
            f"Suggestions-only mode is on ({SUGGEST_ONLY_SETTING}), so {what} "
            "isn't allowed: every change must be a suggestion (tracked change) or "
            "a comment for a person to accept." + (f" {hint}." if hint else "")
        )

    async def _document(
        self,
        document_id: str,
        action: Optional[str] = None,
        place_action: Optional[str] = None,
    ) -> dict:
        """The document's details, refusing it if its rules forbid the change:
        protection, and with ``action``, its status's editing rule and the
        place's level for other people's content. ``place_action`` checks only
        the place's level (metadata changes, which no status rule covers)."""
        info = await self.client.get_document_info(document_id)
        metadata = _flat_metadata(info)
        path = (info.get("xmldb-uri") or {}).get("_text")
        if self.settings.protected and not metadata:
            raise PolicyDenied(
                f"{path or document_id}: Heretto returned no metadata, so protection "
                "can't be checked; it won't be changed"
            )
        # Matched ignoring case and surrounding space, like allowed values.
        stored = {
            name.casefold(): (value or "").strip().casefold()
            for name, value in metadata.items()
        }
        for field, values in self.settings.protected.items():
            value = stored.get(field.casefold())
            if value is not None and value in {v.strip().casefold() for v in values}:
                raise PolicyDenied(
                    f"{path or document_id} is protected ({field}={value!r}); "
                    "it can't be changed"
                )
        if action in ("edit", "suggest", "resolve") and self._work is not None:
            await self._ask_shared(document_id, path)
        # A metadata change (a status change too) is an edit: it obeys the
        # current status's rule, so a status can't be changed to get round it.
        if action or place_action:
            await self._editing_rule(
                path or document_id, metadata, action or place_action
            )
        owner = (info.get("owner") or {}).get("_text")
        if action or place_action:
            await self._place_rule(path, owner, metadata, action or place_action)
        return {
            "path": path,
            "metadata": metadata,
            "name": (info.get("name") or {}).get("_text"),
            "mime_type": (info.get("mime-type") or {}).get("_text"),
        }

    def _validate_metadata(self, metadata: dict[str, str]) -> None:
        allowed_by_field = {
            name.casefold(): values
            for name, values in self.settings.allowed_metadata.items()
        }
        for field, value in metadata.items():
            if not isinstance(field, str) or not METADATA_FIELD.fullmatch(field):
                raise ContentError(f"Invalid metadata field name {field!r}")
            if not isinstance(value, str):
                raise ContentError(f"Metadata value for {field!r} must be text")
            # Match case-insensitively so "Status" can't slip past "status".
            allowed = allowed_by_field.get(field.casefold())
            if field.casefold() == "status" and allowed is not None:
                # Heretto compares statuses ignoring case.
                if value.casefold() in {v.casefold() for v in allowed}:
                    continue
            if allowed is not None and not allowed:
                raise ContentError(
                    f"Claude may set no {field}: the settings choose none. If the "
                    f"user wants Claude to set {field}, they choose the values in "
                    "the settings page (\"Claude may set status to\")"
                )
            if allowed is not None and value not in allowed:
                raise ContentError(
                    f"Invalid {field} {value!r}; allowed values: "
                    f"{', '.join(sorted(allowed))}"
                )

    async def _configured_status(self, metadata: dict) -> dict:
        """``metadata`` with a status value spelled as Heretto configures it.
        A status Heretto doesn't have is refused, listing the ones it has."""
        fields = [
            f for f, v in metadata.items() if isinstance(f, str) and isinstance(v, str)
        ]
        status_fields = [f for f in fields if f.casefold() == "status"]
        if not status_fields:
            return metadata
        config = await self.client.org_config()
        if config.unavailable:
            return metadata
        result = dict(metadata)
        for field in status_fields:
            found = config.status(metadata[field])
            if found is None:
                allowed = self._allowed_statuses()
                may_set = ""
                if allowed is not None:
                    names = [
                        s.name for s in config.statuses if s.name.casefold() in allowed
                    ]
                    may_set = f"; allowed values: {', '.join(names)}"
                raise ContentError(
                    f"Invalid {field} {metadata[field]!r}: Heretto has no such "
                    "status. Use the name, not the label. Its statuses: "
                    + ", ".join(f"{s.name} ({s.label})" for s in config.statuses)
                    + may_set
                )
            result[field] = found.name
        return result

    async def _ask_to_set(self, metadata: dict, what: str) -> None:
        """Ask the person before setting a status the settings ask about."""
        for field, value in metadata.items():
            if (field or "").casefold() != "status" or not isinstance(value, str):
                continue
            config = await self.client.org_config()
            status = None if config.unavailable else config.status(value)
            names = {value.strip().casefold()} | (
                {status.name.casefold(), status.label.casefold()} if status else set()
            )
            if names & self.settings.ask_statuses:
                await self.approvals.require(
                    f"set-status:{value.casefold()}:{what}",
                    f"Claude wants to set the status of {what} to {value}.",
                    f"\"Claude may set it\" for {value} under \"Statuses\"",
                )

    async def _new_status(self, metadata: Optional[dict]) -> Optional[dict]:
        """``metadata`` for a new document. Without a status, Heretto gives it
        the status draft (even where the organization has no such status, or
        it isn't one of Claude's own), so it gets the first of Claude's own
        statuses, in Heretto's order: Claude's new work is its own."""
        if any(isinstance(k, str) and k.casefold() == "status" for k in metadata or {}):
            return metadata
        config = await self.client.org_config()
        if config.unavailable or not config.statuses:
            return metadata
        own = self._own_configured(config)
        if not own:
            return metadata
        return {**(metadata or {}), "status": own[0].name}

    async def is_own(self, owner: Optional[str], metadata: dict) -> bool:
        """Whether a document is the agent's own: its account owns it, and its
        status is one of the own statuses (or it has none, or one Heretto
        doesn't configure: Heretto gives new documents the status draft even
        where it has no such status). Others' content, and the agent's once
        handed on (for example set to In Review), gets the place's level."""
        if (owner or "").strip().casefold() != self.account.casefold():
            return False
        value = next(
            (v for k, v in metadata.items() if (k or "").casefold() == "status"), ""
        )
        value = (value or "").strip().casefold()
        if not value:
            return True
        own = self.own_statuses
        if value in own:
            return True
        config = await self.client.org_config()
        if config.unavailable:
            return False
        status = config.status(value)
        if status is None:
            # Heretto's built-in draft, where the organization has no such
            # status, is what Heretto gives new documents: as good as none.
            # Any other unknown status counts as handed on.
            return bool(config.statuses) and _heretto_default(value)
        return status.name.casefold() in own or status.label.casefold() in own

    async def _place_rule(
        self, path: Optional[str], owner: Optional[str], metadata: dict, action: str
    ) -> None:
        """Refuse ``action`` on someone else's document beyond the level your
        settings give other people's content where it is."""
        if not path:
            return
        policy = self.client.policy
        where = normalize_path(path, self.client.settings.heretto_org)
        if (
            policy.level_at(where) < Access.WRITE
            and self.client.ask_outside
            and self.settings.actions.get("outside_places", "deny") != "deny"
        ):
            return  # outside the places: the client's gate applies the rule
        level = policy.others_level_at(where)
        if level == "edit" or await self.is_own(owner, metadata):
            return
        needs = ACTION_NEEDS.get(action, "full")
        if EDITING_MODES.index(LEVEL_MODES[level]) >= EDITING_MODES.index(needs):
            return
        if level == "ask":
            await self.approvals.require(
                f"place-edit:{path}",
                f"Claude wants to change {path} directly ({action}), not as a "
                "suggestion. Where it is, your settings say to ask first.",
                f"the level for {path} in \"Where Claude works\"",
            )
            return
        whose = (
            "Claude's own, but it's no longer in one of Claude's own statuses "
            "(it was handed on)"
            if (owner or "").casefold() == self.account.casefold()
            else f"owned by {owner}" if owner else "someone else's"
        )
        allowed = {
            "view": "only reading",
            "comment": "only comments",
            "suggest": "only suggestions (tracked changes) and comments",
        }[level]
        hint = {
            "suggest": (
                "Propose it as tracked changes: set track_changes to true on "
                "edit_document, or use suggest_change"
            ),
            "comment": "Leave a comment (add_comment or add_draft_comment) instead",
            "view": "Tell the user what you'd change instead",
        }[level]
        if action == "resolve" and level != "view":
            hint = "Leave accepting or rejecting it to the document's owner"
        raise PolicyDenied(
            f"{path} is {whose}. Where it is, the settings allow {allowed} on "
            f"other people's content, so this isn't allowed. {hint}."
        )

    async def _editing_rule(self, where: str, metadata: dict, action: str) -> None:
        """Refuse ``action`` if the document's status allows less in Heretto's
        editor (its "editing.max-editing-mode"). A document without a status,
        or with Heretto's built-in draft where the organization has no such
        status, has no such rule. Any other status Heretto doesn't configure
        (removed from the workflow, migrated content) allows only suggestions
        and comments: an unknown rule is never taken as no rule."""
        value = next(
            (v for k, v in metadata.items() if (k or "").casefold() == "status"), None
        )
        if not (value or "").strip():
            return
        config = await self.client.org_config()
        status = config.status(value)
        if status is None:
            if _heretto_default(value):
                return
            status = Status(value.strip(), value.strip(), "suggesting")
        if status.allows(action):
            await self._status_rule(where, status, action)
            return
        shown = f"status {status.label!r} ({status.name})"
        if status.editing == "suggesting":
            allowed = "only suggestions (tracked changes) and comments"
            hint = {
                "edit": (
                    "Propose it as tracked changes: set track_changes to true on "
                    "edit_document, or use suggest_change"
                ),
                "resolve": (
                    "Accepting or rejecting a suggestion applies an edit; leave it "
                    "to a reviewer"
                ),
            }.get(action, "")
        elif status.editing == "commenting":
            allowed = "only comments"
            hint = "Leave a comment (add_draft_comment or add_comment) instead"
        else:
            allowed = "no changes at all, not even comments"
            hint = ""
        raise PolicyDenied(
            f"{where} has {shown}, which in Heretto allows {allowed}, so this "
            f"isn't allowed." + (f" {hint}." if hint else "")
        )

    async def _status_rule(self, where: str, status, action: str) -> None:
        """The settings' own rule for ``status``, stricter than Heretto's:
        refuse ``action`` beyond it, or ask the person first."""
        # A rule may name the status or its label; both apply, the stricter
        # wins (so a label-keyed profile rule can't be widened by name).
        found = [
            self.settings.status_rules[k]
            for k in {status.name.casefold(), status.label.casefold()}
            if k in self.settings.status_rules
        ]
        rule = min(found, key=STATUS_RULES.index) if found else None
        if rule is None or rule == "edit":
            return
        if rule == "ask":
            await self.approvals.require(
                f"status:{status.name}:{where}",
                f"Claude wants to change {where} ({action}), which has status "
                f"{status.label}. Your settings say to ask before any change in "
                "that status.",
                f"\"Claude may do\" for {status.label} under \"Statuses\"",
            )
            return
        ours = Status(status.name, status.label, STATUS_RULE_MODES[rule])
        if ours.allows(action):
            return
        allowed = {
            "read": "no changes at all",
            "comment": "only comments",
            "suggest": "only suggestions (tracked changes) and comments",
        }[rule]
        raise PolicyDenied(
            f"{where} has status {status.label!r} ({status.name}). Your settings "
            f"allow Claude {allowed} in that status, so this isn't allowed."
            + (
                " Propose it as tracked changes instead."
                if rule == "suggest" and action == "edit"
                else ""
            )
        )

    # Locks

    def _lock_settings(self) -> LockSettings:
        return self.settings.lock_settings(self._work["kind"] if self._work else None)

    def _is_mine(self, lock: Lock, document_id: str) -> bool:
        # Tokens rotate and a same-account re-lock succeeds silently, so a lock
        # is ours only if we recorded taking it.
        # UNKNOWN covers a new token format on a lock we recorded taking.
        return (
            lock.kind in (LockKind.EXCLUSIVE, LockKind.UNKNOWN)
            and lock.holder == self.account
            and document_id in self.state.locks
        )

    async def _ensure_lock(
        self, document_id: str, path: Optional[str], if_locked: Optional[str]
    ) -> Optional[dict]:
        """Hold our exclusive lock on the document, or return a blocked outcome."""
        settings = self._lock_settings()
        deadline = None
        conflicts = 0
        while True:
            lock = classify(await self.client.get_lock(document_id))
            if self._is_mine(lock, document_id):
                return None
            if lock.kind == LockKind.NONE:
                # Journaled before the request: if it succeeds but we're
                # cancelled or crash before hearing so, the lock is still known
                # to be ours and gets released. Pins carry over from a lock we
                # lost.
                self.state.add_lock(
                    document_id,
                    {
                        "path": path,
                        "work_id": self._work["id"],
                        "acquired_at": now(),
                        "pending_commits": self._pins(document_id),
                    },
                )
                try:
                    await self.client.add_lock(document_id)
                except (Paused, *NOT_SENT):
                    # Never reached Heretto, so the lock isn't ours. Keep the
                    # entry only for the commits it still protects.
                    if not self._pins(document_id):
                        self.state.remove_lock(document_id)
                    raise
                except httpx.HTTPStatusError as e:
                    conflicts += 1
                    if e.response.status_code in LOCK_CONFLICT_STATUSES:
                        self.state.remove_lock(document_id)
                    if (
                        e.response.status_code not in LOCK_CONFLICT_STATUSES
                        or conflicts > 3
                    ):
                        raise
                    continue  # someone locked it first; look again
                if await self._confirm_lock(document_id):
                    return None
                self.state.remove_lock(document_id)  # someone else's
                conflicts += 1
                if conflicts > 3:
                    raise RuntimeError(
                        f"Could not lock {document_id} after several attempts"
                    )
                continue

            self.state.remove_lock(document_id)  # held by someone else, not us
            action = (
                settings.when_collaborative
                if lock.kind == LockKind.COLLABORATIVE
                else settings.when_locked
            )
            if action == "ask":
                if if_locked not in ("wait", "skip"):
                    # The person answers, where the app or browser can ask
                    # them; otherwise Claude relays the question.
                    chosen = await self.approvals.choose(
                        f"{document_id} is locked ({self._lock_reason(lock)}). "
                        "Should Claude wait for the lock, or skip this document?",
                        {"wait": "Wait for the lock", "skip": "Skip this document"},
                    )
                    if chosen not in ("wait", "skip"):
                        return self._needs_decision(document_id, lock)
                    if_locked = chosen
                action = if_locked
            if action == "skip":
                return self._blocked(document_id, lock, "skipped")
            if deadline is None:
                deadline = self.clock() + settings.wait_timeout
            remaining = deadline - self.clock()
            if remaining <= 0:
                return self._blocked(document_id, lock, "timed_out")
            await self.sleep(min(WAIT_POLL_SECONDS, remaining))

    async def _confirm_lock(self, document_id: str) -> bool:
        """After a successful lock request: is the lock now ours?

        True if our account holds it (any non-collaborative kind, since we just
        took it); False if someone else does. Raises if the lock never shows up.
        """
        for attempt in range(LOCK_CONFIRM_ATTEMPTS):
            if attempt:
                await self.sleep(LOCK_CONFIRM_DELAY)
            lock = classify(await self.client.get_lock(document_id))
            if lock.kind == LockKind.NONE:
                continue
            return lock.kind != LockKind.COLLABORATIVE and lock.holder == self.account
        # No blind DELETE here: the lock endpoint removes whatever lock exists,
        # which could be someone else's by now.
        raise RuntimeError(
            f"Could not confirm our lock on {document_id}: the lock request "
            "succeeded but no lock is reported"
        )

    async def _release(self, document_id: str) -> bool:
        if document_id not in self.state.locks:
            return False
        lock = classify(await self.client.get_lock(document_id))
        if self._is_mine(lock, document_id):
            await self.client.remove_lock(document_id)
        self.state.remove_lock(document_id)
        return True

    def _lock_reason(self, lock: Lock) -> str:
        if lock.kind == LockKind.COLLABORATIVE:
            return "being_edited"
        if lock.holder == self.account:
            return "locked_by_another_session_of_this_account"
        return "locked_by_other"

    def _blocked(self, document_id: str, lock: Lock, action: str) -> dict:
        outcome = {
            "status": "blocked",
            "document_id": document_id,
            "reason": self._lock_reason(lock),
            "holder": lock.holder,
            "action": action,
        }
        if self._work is not None:
            self._work["skipped"].append(outcome)
            self._save_work()
        self._audit("blocked", **outcome)
        return outcome

    def _needs_decision(self, document_id: str, lock: Lock) -> dict:
        outcome = {
            "status": "needs_decision",
            "document_id": document_id,
            "reason": self._lock_reason(lock),
            "holder": lock.holder,
            "options": ["wait", "skip"],
            "message": (
                "The document is locked. Ask the user whether to wait for the lock "
                "or skip this document, then call again with if_locked set to their "
                "choice."
            ),
        }
        self._audit("needs_decision", **outcome)
        return outcome

    # Commits

    def _message(self, reason: str) -> str:
        work = self._work or {}
        lines = [
            f"Work-Id: {work.get('id')}",
            f"Work: {work.get('title')}",
            f"Agent: {self.agent_id}",
        ]
        client = self._client_name()
        if client:
            lines.append(f"Client: {client}")
        if self.is_own_account:
            lines.append(f"Account: {self.account}")
        else:
            lines.append(f"Agent-Account: {self.account}")
            if self.user:
                lines.append(f"User: {self.user}")
        if work.get("ticket"):
            lines.append(f"Ticket: {work['ticket']}")
        if work.get("branch"):
            lines.append(f"Branch: {work['branch']}")
        return f"{reason}\n\n" + "\n".join(lines)

    def _client_name(self) -> Optional[str]:
        try:
            return single_line(self.client_info(), "client", limit=100)
        except ContentError:
            return None  # never let a client name add lines

    async def _open_commit(self, reason: str) -> str:
        commit_id = await self.client.open_commit(self._message(reason))
        self.state.add_commit(commit_id)
        return commit_id

    async def _finalize(self, commit_id: str, reason: str) -> None:
        # The journal keeps the commit until this succeeds, so recover() can
        # finish the job after a crash.
        await self.client.finalize_commit(commit_id, self._message(reason))
        self.state.remove_commit(commit_id)

    # Recovery

    @_serialized
    async def recover(self) -> dict:
        return await self._recover()

    async def _recover(self) -> dict:
        """Finish what a crashed session left behind: commits, then locks.

        Each entry is handled on its own so one bad entry can't stop startup.
        A commit that is missing (404, 410) or malformed is dropped. One the API
        refuses in a way that may be transient (400, 409, 500) is dropped after
        RECOVERY_ATTEMPTS startups; other failures are retried every start.
        Dropped commits are reported. Locks are released only if a commit can't
        still need them.
        """
        finalized = released = errors = 0
        abandoned, finalized_ids = [], []
        for commit_id in list(self.state.open_commits):
            try:
                await self.client.finalize_commit(commit_id)
            except ValueError:
                logger.error(f"Dropping malformed commit id {commit_id!r} from journal")
                self.state.remove_commit(commit_id)
                abandoned.append(commit_id)
                errors += 1
                continue
            except httpx.HTTPStatusError as e:
                errors += 1
                status = e.response.status_code
                if status in MISSING_COMMIT_STATUSES or (
                    status in UNCERTAIN_COMMIT_STATUSES
                    and self.state.note_finalize_failure(commit_id) >= RECOVERY_ATTEMPTS
                ):
                    logger.error(
                        f"Abandoning commit {commit_id}: API answered {status}. Its "
                        "changes may be live without a history entry."
                    )
                    self.state.remove_commit(commit_id)
                    abandoned.append(commit_id)
                else:
                    logger.warning(f"Commit {commit_id} not finalized yet: {e}")
                continue
            except Exception as e:
                # Network errors and anything unexpected: keep it for next time,
                # never stop startup.
                errors += 1
                logger.warning(f"Commit {commit_id} not finalized yet: {e}")
                continue
            self.state.remove_commit(commit_id)
            finalized += 1
            finalized_ids.append(commit_id)
        for document_id, entry in list(self.state.locks.items()):
            no_pin_record = "pending_commits" not in entry and (
                "pending_commit" not in entry
            )
            if self._is_pinned(document_id) or (
                no_pin_record and self.state.open_commits
            ):
                # Protects a change whose commit is still open (or, for an
                # entry without pin information, might).
                logger.warning(
                    f"Keeping lock on {document_id} until its commit is finalized"
                )
                continue
            try:
                lock = classify(await self.client.get_lock(document_id))
                if (
                    lock.kind in (LockKind.EXCLUSIVE, LockKind.UNKNOWN)
                    and lock.holder == self.account
                ):
                    await self.client.remove_lock(document_id)
                    released += 1
                self.state.remove_lock(document_id)
            except Exception as e:
                errors += 1
                logger.warning(f"Could not release lock on {document_id}: {e}")
        work = self.state.work
        if work:
            # Interrupted work stays resumable, with what it had changed.
            self.state.audit(
                work["id"],
                {
                    "event": "interrupted",
                    "recovered_at": now(),
                    "commits_finalized": finalized_ids,
                    "commits_abandoned": abandoned,
                },
            )
            recorded = {c.get("commit_id") for c in work.get("commits", [])}
            work = {
                **work,
                "commits": [
                    *work.get("commits", []),
                    *(
                        {
                            "commit_id": c,
                            "reason": "Finalized after a restart",
                            "documents": [],
                        }
                        for c in finalized_ids
                        if c not in recorded
                    ),
                ],
                "commits_abandoned": [*work.get("commits_abandoned", []), *abandoned],
            }
            while len(self.state.suspended) >= MAX_SUSPENDED:
                dropped = self.state.suspended.pop(0)
                logger.warning(
                    f"Dropping suspended work {dropped['id']} to stay within "
                    f"{MAX_SUSPENDED}; its audit log is kept"
                )
                self.state.audit(dropped["id"], {"event": "dropped", "at": now()})
            self.state.suspend(
                {
                    **work,
                    "note": None,
                    "suspended_at": now(),
                    "interrupted": True,
                    "checksums": _baseline(work),
                }
            )
        return {
            "commits_finalized": finalized,
            "commits_abandoned": abandoned,
            "locks_released": released,
            "work": work["id"] if work else None,
            "errors": errors,
        }

    # Bookkeeping

    def _identity_note(self) -> str:
        return f" {self.identity()}" if self.identity else ""

    async def _choose_branch(self, branch: Optional[str]) -> Optional[str]:
        """The branch this work changes: the one asked for, if the agent may
        change content there, or the only one it may change content in."""
        try:
            listed = await self.client.get_branches()
        except PolicyDenied:
            listed = None  # can't list branches: take the one asked for as is
        names = [b.get("name") for b in listed or [] if b.get("name")]
        policy = self.client.policy
        changeable = [n for n in names if _changeable(policy, n)]
        shown = ", ".join(changeable[:MAX_BRANCHES_SHOWN]) or "none"
        if len(changeable) > MAX_BRANCHES_SHOWN:
            shown += f", and {len(changeable) - MAX_BRANCHES_SHOWN} more"
        if branch is not None:
            branch = single_line(branch, "branch", limit=200).strip().strip("/")
            if not branch or "/" in branch:
                raise ContentError("branch is a branch name, such as master")
            if listed is None:
                return branch
            if branch not in names:
                raise WorkError(
                    f"There's no branch {branch!r} you can read. Branches you "
                    f"can change content in: {shown}.{self._identity_note()}"
                )
            if branch not in changeable:
                raise WorkError(
                    f"You can't change content in branch {branch!r}. Branches you "
                    f"can change content in: {shown}.{self._identity_note()}"
                )
            return branch
        if len(changeable) == 1:
            return changeable[0]
        if not changeable:
            return None
        chosen = await self.approvals.choose(
            "Claude is starting a unit of work and can change content in more "
            "than one branch. Which branch does this work change?",
            {name: name for name in changeable[:MAX_BRANCHES_SHOWN]},
        )
        if chosen in changeable:
            return chosen
        raise WorkError(
            "Choose the branch this work changes: call begin_work again with "
            f"branch set to one of: {shown}. If the user hasn't said which, ask "
            "them; the same document often exists on several branches"
        )

    def _refuse_if_active(self, advice: str) -> None:
        if self._work or self.state.work:
            active = (self._work or self.state.work).get("title")
            raise WorkError(f"Work {active!r} is already active; {advice}")

    async def _claim(self) -> None:
        """Take the account's one-writer lock for a unit of work, and finish
        anything an earlier session left in the journal."""
        if self.state.holds_lock:
            return
        if not self.state.try_acquire():
            raise WorkError(BUSY)
        try:
            recovered = await self._recover()
        except BaseException:
            self.state.release_instance_lock()
            raise
        if any(recovered.values()):
            logger.warning(f"Recovered from an earlier session: {recovered}")

    @contextlib.asynccontextmanager
    async def idle(self, refusal: str):
        """Hold the account while no session on this machine has work open."""
        async with self._operation_lock:
            if self._work:
                raise WorkError(refusal)
            await self._claim()
            try:
                if self.state.locks:
                    raise WorkError(refusal)
                yield
            finally:
                self._unclaim()

    def _unclaim(self) -> None:
        """Let other sessions write once no work is active here."""
        if not self._work:
            self.state.release_instance_lock()

    def _require_work(self) -> dict:
        if not self._work:
            raise WorkError("No unit of work is active; call begin_work first")
        return self._work

    def _touch_change(self, document_id: str) -> None:
        change = self._change
        if document_id not in change["documents"]:
            change["documents"].append(document_id)
        change["writes"] += 1
        change["last_used"] = self.clock()

    def _record_commit(self, commit_id: str, reason: str, documents: list[str]) -> None:
        self._work["commits"].append(
            {"commit_id": commit_id, "reason": reason, "documents": list(documents)}
        )
        self._save_work()

    def _record_change(self, document_id: str) -> None:
        if document_id not in self._work["documents_changed"]:
            self._work["documents_changed"].append(document_id)
            self._save_work()

    def _remember_checksum(self, document_id: str, metadata: dict) -> None:
        """The content checksum just after our write, while we hold the lock:
        resume_work compares against it. None if unknown."""
        self._work.setdefault("checksums", {})[document_id] = metadata.get(
            "normalized-checksum"
        )
        self._save_work()

    def _save_work(self) -> None:
        self.state.set_work(self._work)

    def _audit(self, event: str, **fields: Any) -> None:
        if self._work:
            self.state.audit(self._work["id"], {"event": event, **fields})
