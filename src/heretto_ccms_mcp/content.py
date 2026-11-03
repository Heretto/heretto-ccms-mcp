"""Checks on content, names and commit messages before anything is sent.

Content is checked for well-formedness and names for safe characters here, so
problems are reported clearly before anything reaches Heretto. Commit messages
carry provenance lines the agent must not be able to forge.
"""

from __future__ import annotations

import posixpath
import re
import unicodedata
from typing import Optional
from xml.parsers import expat


class ContentError(ValueError):
    """Content, a name or a message was refused before being sent."""


XML_EXTENSIONS = {
    ".dita",
    ".ditamap",
    ".ditaval",
    ".xml",
    ".bookmap",
    ".svg",
    ".xsl",
    ".xslt",
    ".xsd",
    ".xhtml",
    ".xlf",
    ".xliff",
    ".rng",
    ".sch",
}


def is_xml(mime_type: Optional[str], name: Optional[str] = None) -> bool:
    """Whether a resource holds XML, judged by MIME type or file extension."""
    mime = (mime_type or "").split(";")[0].strip().lower()
    if mime in ("application/xml", "text/xml") or mime.endswith("+xml"):
        return True
    return posixpath.splitext((name or "").lower())[1] in XML_EXTENSIONS


class _EntityDeclared(Exception):
    pass


class _InternalSubset(Exception):
    pass


class _UndefinedEntity(Exception):
    pass


class _WrongEncoding(Exception):
    pass


# C0 controls XML 1.0 forbids; tab, LF and CR are allowed.
_XML_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def check_well_formed(content: bytes) -> None:
    """Raise ContentError unless ``content`` is a single well-formed XML document.

    External DTDs are never loaded. Internal DTD subsets and entity
    declarations are refused (DITA content doesn't need them, and they allow
    expansion attacks and declaration tricks). Entity references other than
    the five XML ones must be numeric: with a DOCTYPE, expat would otherwise
    skip an undefined ``&nbsp;`` silently and Heretto would store it.
    """
    if not content or not content.strip():
        raise ContentError("Content is empty; not sent")
    # Content is sent as UTF-8. Checked first, because expat would otherwise
    # read NUL-interleaved bytes as UTF-16 and accept them.
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise ContentError("Content is not valid UTF-8; not sent") from None
    control = _XML_CONTROL.search(text)
    if control:
        raise ContentError(
            f"Content contains control character U+{ord(control.group()):04X}, "
            "which XML doesn't allow; not sent"
        )
    # Not namespace-aware: DITA content may use the ditaarch: prefix declared
    # only by its DTD, which isn't loaded here.
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def refuse_entity(*_):
        raise _EntityDeclared()

    def refuse_internal_subset(name, system_id, public_id, has_internal_subset):
        if has_internal_subset:
            raise _InternalSubset()

    def refuse_skipped_entity(name, is_parameter_entity):
        raise _UndefinedEntity(name)

    def require_utf8(version, encoding, standalone):
        if encoding is not None and encoding.lower() != "utf-8":
            raise _WrongEncoding(encoding)

    parser.XmlDeclHandler = require_utf8
    parser.EntityDeclHandler = refuse_entity
    parser.StartDoctypeDeclHandler = refuse_internal_subset
    parser.SkippedEntityHandler = refuse_skipped_entity
    try:
        parser.Parse(content, True)
    except _EntityDeclared:
        raise ContentError(
            "Content declares XML entities, which aren't allowed; not sent"
        ) from None
    except _InternalSubset:
        raise ContentError(
            "Content has an internal DTD subset (declarations inside "
            "<!DOCTYPE ... [ ]>), which isn't allowed; not sent"
        ) from None
    except _WrongEncoding as e:
        raise ContentError(
            f"Content declares encoding {e.args[0]!r}, but it is sent as UTF-8. "
            'Declare encoding="UTF-8" or leave it out; not sent'
        ) from None
    except (ValueError, LookupError) as e:  # encodings expat can't handle
        raise ContentError(f"Content can't be parsed ({e}); not sent") from None
    except _UndefinedEntity as e:
        raise ContentError(
            f"Content uses the entity &{e.args[0]}; which isn't defined. Write "
            "characters as numeric references instead, e.g. &#160; (non-breaking "
            "space) or &#8212; (em dash); not sent"
        ) from None
    except expat.ExpatError as e:
        raise ContentError(
            f"Content is not well-formed XML (line {e.lineno}, column "
            f"{e.offset + 1}: {expat.ErrorString(e.code)}); not sent. Fix it and "
            "send the complete document again."
        ) from None


# Letters, digits, underscore (any script), then also space . ( ) [ ] -
_NAME = re.compile(r"^\w[\w .()\[\]-]*$")
MAX_NAME_LENGTH = 255


def check_name(name: str) -> str:
    """Return ``name`` if it is a safe file or folder name, else raise."""
    if (
        not isinstance(name, str)
        or not name
        or name != name.strip()
        or len(name) > MAX_NAME_LENGTH
        or len(name.encode("utf-8")) > MAX_NAME_LENGTH
        or name.endswith(".")
        or not _NAME.match(name)
    ):
        raise ContentError(
            f"Invalid name {name!r}: use letters, digits, spaces and . _ - ( ) [ ], "
            f"starting with a letter or digit and not ending with a dot, at most "
            f"{MAX_NAME_LENGTH} bytes"
        )
    return name


# Characters some renderers treat as line breaks; never needed in a reason.
UNUSUAL_LINE_BREAKS = "\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"

PROVENANCE_KEYS = ("work-id", "work", "agent", "client", "accountable-user", "ticket")
# A provenance key at the start of a line, after any markup or symbols
# (``- ``, ``> ``, ``**``, backticks, ``#``), then a colon or a lookalike.
_COLONS = ":\u2236\u2237\ua789\u0589\u02d0\u01c3"
_PROVENANCE_LINE = re.compile(
    r"^[\W_]*("
    + "|".join(re.escape(k) for k in PROVENANCE_KEYS)
    + r")[\s*_`]*["
    + _COLONS
    + "]",
    re.IGNORECASE | re.MULTILINE,
)
# Letters that render as blank space; removed before matching.
_BLANK_LETTERS = dict.fromkeys(map(ord, "\u115f\u1160\u3164\uffa0\u2800"))
_DASHES = {0x2212: "-"}  # minus sign; Unicode Pd dashes are folded below
MAX_REASON_LENGTH = 4000


def _has_invisible(text: str) -> bool:
    return any(unicodedata.category(ch) == "Cf" for ch in text)


def _for_matching(text: str) -> str:
    """Fold lookalikes (fullwidth letters and colons, Unicode dashes)."""
    text = unicodedata.normalize("NFKC", text).translate(_BLANK_LETTERS)
    text = text.translate(_DASHES)
    return "".join("-" if unicodedata.category(ch) == "Pd" else ch for ch in text)


def _has_control(text: str, allowed: str = "") -> bool:
    return any(unicodedata.category(ch) == "Cc" and ch not in allowed for ch in text)


def check_reason(reason: Optional[str]) -> str:
    """Validate a commit reason: required, bounded, and unable to forge provenance."""
    if not isinstance(reason, str) or not reason.strip():
        raise ContentError(
            "A reason is required: say why this change is being made. It becomes "
            "the commit message reviewers see in the document history."
        )
    if any(ch in reason for ch in UNUSUAL_LINE_BREAKS):
        raise ContentError(
            "Reason contains an unusual line-break character; use plain newlines"
        )
    reason = reason.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(reason) > MAX_REASON_LENGTH:
        raise ContentError(f"Reason is too long (over {MAX_REASON_LENGTH} characters)")
    if _has_invisible(reason):
        raise ContentError("Reason contains invisible formatting characters")
    if _has_control(reason, "\n\t"):
        raise ContentError("Reason contains control characters")
    match = _PROVENANCE_LINE.search(_for_matching(reason))
    if match:
        raise ContentError(
            f"Reason can't contain a line starting with {match.group(1)!r}: those "
            "lines are reserved for the provenance the server adds"
        )
    return reason


def single_line(value: Optional[str], field: str, limit: int = 200) -> Optional[str]:
    """Validate a one-line field that goes into commit messages."""
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or len(value.splitlines()) > 1
        or any(ch in value for ch in "\r\n" + UNUSUAL_LINE_BREAKS)
        or _has_invisible(value)
        or _has_control(value)
    ):
        raise ContentError(f"{field} must be a single line of text")
    value = value.strip()
    if len(value) > limit:
        raise ContentError(f"{field} is too long (over {limit} characters)")
    return value
