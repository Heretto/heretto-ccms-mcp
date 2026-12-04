"""The organization's own configuration, as Heretto publishes it to its editor:
statuses with their editing rules, content types and document templates.

Heretto serves it at ``/ezdnxtgen/api/config/editor-config`` and
``/ezdnxtgen/api/config/create-files-config``; the client loads and caches it
(``HerettoCCMSClient.org_config``). This module turns those answers into the
rules the server follows, and fills templates' placeholders the way Heretto's
"create new" dialog does (ezd ``ReplacedTagsUtil``, ``ReplaceableTagsPresenter``).
"""

from __future__ import annotations

import random
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional
from xml.sax.saxutils import escape

from .content import ContentError

# Heretto's editing modes for a status (settingsMap "editing.max-editing-mode"),
# from least to most a person may do. A status without one allows full editing.
EDITING_MODES = ("viewing", "commenting", "suggesting", "full")
EDITING_SETTING = "editing.max-editing-mode"

# What each kind of agent action needs, as the least editing mode allowing it.
ACTION_NEEDS = {
    "lock": "commenting",  # checkout or declare_scope: only useful for writing
    "comment": "commenting",  # draft comments and Review panel comments
    "suggest": "suggesting",  # tracked changes
    "edit": "full",  # untracked changes
    "resolve": "full",  # accepting or rejecting a suggestion applies an edit
}


@dataclass(frozen=True)
class Status:
    name: str
    label: str
    editing: str  # one of EDITING_MODES

    def allows(self, action: str) -> bool:
        return EDITING_MODES.index(self.editing) >= EDITING_MODES.index(
            ACTION_NEEDS[action]
        )


@dataclass(frozen=True)
class ContentType:
    name: str
    creatable: bool


@dataclass(frozen=True)
class Template:
    label: str
    description: str
    content_type: Optional[str]
    id: str
    file_name: Optional[str]


@dataclass(frozen=True)
class OrgConfig:
    statuses: tuple[Status, ...] = ()
    content_types: tuple[ContentType, ...] = ()
    templates: tuple[Template, ...] = ()
    # Why the configuration couldn't be read; None when it was.
    unavailable: Optional[str] = None

    def status(self, value: Optional[str]) -> Optional[Status]:
        """The configured status matching ``value``, ignoring case and
        surrounding space, as Heretto's editor compares them: by name, or else
        by label (a value stored or chosen as a label is the same status)."""
        wanted = (value or "").strip().casefold()
        return next(
            (s for s in self.statuses if s.name.casefold() == wanted),
            next((s for s in self.statuses if s.label.casefold() == wanted), None),
        )

    def template(self, wanted: str) -> Template:
        """A listed template by ID, or by label ignoring case."""
        if not self.templates:
            raise ContentError(
                "Heretto lists no templates for this organization"
                + (f" ({self.unavailable})" if self.unavailable else "")
            )
        by_id = [t for t in self.templates if t.id == wanted]
        if by_id:
            return by_id[0]
        by_label = [
            t for t in self.templates if t.label.casefold() == wanted.strip().casefold()
        ]
        if len(by_label) == 1:
            return by_label[0]
        if by_label:
            raise ContentError(
                f"Several templates are labelled {wanted!r}; give the template_id "
                f"of one: {', '.join(t.id for t in by_label)}"
            )
        raise ContentError(
            f"No template {wanted!r}; list_templates shows the labels and IDs"
        )


def _editing_mode(settings: Any) -> str:
    mode = (settings or {}).get(EDITING_SETTING) if isinstance(settings, dict) else None
    if mode is None or mode == "":
        return "full"
    mode = str(mode).strip().lower()
    # A mode this server doesn't know is treated as the strictest, so a new
    # Heretto rule can't be read as permission.
    return mode if mode in EDITING_MODES else "viewing"


def parse_editor_config(
    data: Any,
) -> tuple[tuple[Status, ...], tuple[ContentType, ...]]:
    if not isinstance(data, dict):
        raise ValueError("editor-config isn't a JSON object")
    # Statuses carry the editing rules: a shape this server doesn't expect is
    # an error, never read as "no statuses" (which would skip the rules).
    raw_statuses = data.get("statuses")
    if not isinstance(raw_statuses, list):
        raise ValueError("editor-config has no list of statuses")
    statuses = []
    for raw in raw_statuses:
        if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
            raise ValueError("editor-config lists a status without a name")
        name = raw["name"]
        label = raw.get("displayName") or name
        statuses.append(Status(name, str(label), _editing_mode(raw.get("settingsMap"))))
    types = [
        ContentType(raw["name"], raw.get("isCreateable") is True)
        for raw in data.get("contentTypes") or []
        if isinstance(raw, dict) and isinstance(raw.get("name"), str)
    ]
    return tuple(statuses), tuple(types)


def parse_create_files_config(data: Any) -> tuple[Template, ...]:
    if not isinstance(data, dict):
        raise ValueError("create-files-config isn't a JSON object")
    templates = []
    for raw in data.get("templates") or []:
        instance = raw.get("instance") if isinstance(raw, dict) else None
        if not isinstance(instance, dict) or not isinstance(instance.get("ID"), str):
            continue
        templates.append(
            Template(
                label=str(raw.get("label") or instance.get("name") or instance["ID"]),
                description=str(raw.get("desc") or raw.get("description") or ""),
                content_type=instance.get("contentTypeName"),
                id=instance["ID"],
                file_name=instance.get("name"),
            )
        )
    return tuple(templates)


# Placeholders

RANDOM = "[RANDOM]"
RANDOM_UUID = "[RANDOM_UUID]"
FILE_UUID = "[FILE_UUID]"
CURRENT_USERNAME = "[CURRENT_USERNAME]"
CURRENT_USER_FIRSTNAME = "[CURRENT_USER_FIRSTNAME]"
CURRENT_USER_LASTNAME = "[CURRENT_USER_LASTNAME]"
FILE_NAME = "[REQUESTED_FILE_NAME_WITHOUT_EXTENSION]"
FILE_NAME_ESCAPED = "[REQUESTED_FILE_NAME_ESCAPED_WITHOUT_EXTENSION]"
DATE_PREFIX = "[DATE_FORMATTED_BY_"
DATETIME_PREFIX = "[CURRENT_DATETIME_FORMATTED_BY_"

# Heretto's own pattern for a template's tags (ConfigEXistAPI
# .getReplaceableTagsForTemplate), plus date tags whose format holds other
# characters, such as yyyy-MM-dd.
PLACEHOLDER = re.compile(
    r"\[(?:DATE|CURRENT_DATETIME)_FORMATTED_BY_[^\[\]<>\"&\n]*\]|\[[A-Za-z\d_/]+\]"
)


def placeholders(content: str) -> list[str]:
    """The placeholder tags in a template, each once, in order."""
    return list(dict.fromkeys(PLACEHOLDER.findall(content)))


def fills(tag: str) -> bool:
    """Whether create_document fills ``tag`` itself."""
    if tag in (RANDOM, RANDOM_UUID, FILE_UUID, CURRENT_USERNAME):
        return True
    if tag in (FILE_NAME, FILE_NAME_ESCAPED):
        return True
    for prefix in (DATE_PREFIX, DATETIME_PREFIX):
        if tag.startswith(prefix):
            return java_date(tag[len(prefix) : -1], datetime.now()) is not None
    return False


def fill_template(
    content: str, file_name: str, account: str, now: datetime
) -> tuple[str, list[str]]:
    """Substitute the placeholders the server can fill, as Heretto does when a
    person creates a document from the template. ``[FILE_UUID]`` is left for
    the client to fill once Heretto has assigned the ID. Returns the content
    and the tags left unfilled (FILE_UUID aside)."""
    stem = file_name.rsplit(".", 1)[0] if "." in file_name else file_name
    values = {
        CURRENT_USERNAME: account,
        FILE_NAME: stem,
        FILE_NAME_ESCAPED: stem.replace(" ", "_"),
    }
    unfilled: list[str] = []

    def value(match: re.Match) -> str:
        tag = match.group(0)
        if tag == FILE_UUID:
            return tag
        if tag == RANDOM:
            return str(random.randrange(10000))
        if tag == RANDOM_UUID:
            return str(uuid.uuid4())
        if tag in values:
            return escape(values[tag], {'"': "&quot;", "'": "&apos;"})
        for prefix in (DATE_PREFIX, DATETIME_PREFIX):
            if tag.startswith(prefix):
                text = java_date(tag[len(prefix) : -1], now)
                if text is not None:
                    return escape(text, {'"': "&quot;", "'": "&apos;"})
        if tag not in unfilled:
            unfilled.append(tag)
        return tag

    return PLACEHOLDER.sub(value, content), unfilled


_MONTHS = (
    "January February March April May June July August September October "
    "November December"
).split()
_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
_DATE_TOKEN = re.compile(r"'(?:[^']|'')*'|([A-Za-z])\1*|[^A-Za-z']+")


def java_date(pattern: str, when: datetime) -> Optional[str]:
    """Format ``when`` by a Java/GWT date pattern (MM/dd/yyyy, yyyy-MM-dd
    HH:mm), or None if the pattern uses a letter this doesn't support."""
    if not pattern:
        return None
    out = []
    for match in _DATE_TOKEN.finditer(pattern):
        token = match.group(0)
        if token.startswith("'"):
            out.append(token[1:-1].replace("''", "'") if token != "''" else "'")
            continue
        if not token[0].isalpha():
            out.append(token)
            continue
        letter, n = token[0], len(token)
        hour12 = when.hour % 12 or 12
        if letter == "y":
            out.append(f"{when.year % 100:02d}" if n == 2 else str(when.year).zfill(n))
        elif letter == "M":
            if n >= 4:
                out.append(_MONTHS[when.month - 1])
            elif n == 3:
                out.append(_MONTHS[when.month - 1][:3])
            else:
                out.append(str(when.month).zfill(n))
        elif letter == "d":
            out.append(str(when.day).zfill(n))
        elif letter == "E":
            day = _DAYS[when.weekday()]
            out.append(day if n >= 4 else day[:3])
        elif letter == "H":
            out.append(str(when.hour).zfill(n))
        elif letter == "h":
            out.append(str(hour12).zfill(n))
        elif letter == "m":
            out.append(str(when.minute).zfill(n))
        elif letter == "s":
            out.append(str(when.second).zfill(n))
        elif letter == "S":
            out.append(f"{when.microsecond // 1000:03d}"[:n].ljust(n, "0"))
        elif letter == "a":
            out.append("AM" if when.hour < 12 else "PM")
        else:
            return None
    return "".join(out)
