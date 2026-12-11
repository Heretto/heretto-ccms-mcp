"""Asking the person, not the model, before the agent does something.

A rule can say allow, ask or deny. Ask means the MCP server puts the question
to the person and waits, the first way that works:

1. in the app, through MCP elicitation, where the app supports it (Claude
   Code);
2. in a native dialog on the person's computer (macOS: osascript; Windows:
   PowerShell; Linux: zenity or kdialog), since the MCP server runs there;
3. on a one-time page in the browser (127.0.0.1, with a random key), where
   no dialog can be shown;
4. not at all: the action is refused, and the refusal says which setting
   would allow it.

The model never sees the question and can't answer it: it sees only the
outcome.

An answer is "allow once", "allow for this unit of work" or "deny". Approvals
for the unit of work, and denials, last until the work ends or is paused; a
denied request isn't asked again in the same work. Every question and answer
is recorded (audit log and work report).
"""

from __future__ import annotations

import asyncio
import contextvars
import html
import logging
import re
import secrets
import socket
import webbrowser
from dataclasses import dataclass, field
from typing import Callable, Optional, Protocol

from .policy import PolicyDenied

logger = logging.getLogger(__name__)

RULES = ("deny", "ask", "allow")  # strictest first
ALLOW_ONCE, ALLOW_FOR_WORK, DENY = "allow_once", "allow_for_work", "deny"
ANSWERS = {
    ALLOW_ONCE: "Allow once",
    ALLOW_FOR_WORK: "Allow for this unit of work",
    DENY: "Deny",
}
ANSWER_TIMEOUT = 300  # seconds; no answer is a deny
# An asker's answer when it can't ask at all here (as opposed to no answer):
# the next way is tried.
UNAVAILABLE = "\x00unavailable"

# Actions a rule can govern, with the words people see and the default.
ACTIONS: dict[str, tuple[str, str]] = {
    "resolve_suggestion": ("Accept or reject other people's suggestions", "ask"),
    "archive_comment": ("Archive other people's Review panel comments", "ask"),
    "rewrite_document": ("Rewrite a whole document", "ask"),
    "shared_content": ("Change content that other documents use", "allow"),
    "cross_branch": ("Change a document on another branch during a unit of work", "ask"),
    "outside_places": ("Change content outside the places listed", "deny"),
    "publish": ("Publish", "ask"),
    "translation": ("Start a translation job", "ask"),
    "upload_outside": ("Upload a file from outside the images folder", "deny"),
    "suggest_only_edits": ("Direct changes in suggestions-only mode", "deny"),
}
DEFAULT_ACTIONS = {name: default for name, (_, default) in ACTIONS.items()}


WAYS = ("app", "dialog", "browser")


def ask_ways(value: Optional[str]) -> list[str]:
    """HERETTO_ASK_WITH: the ways to ask, in order (default: all); none: no
    way, so an ask is refused."""
    names = [v.strip().lower() for v in (value or "").split(",") if v.strip()]
    if not names:
        return list(WAYS)
    if names == ["none"]:
        return []
    unknown = sorted(set(names) - set(WAYS))
    if unknown:
        raise ValueError(
            f"HERETTO_ASK_WITH: unknown {', '.join(unknown)}; use app, dialog, "
            "browser (in the order to try), or none"
        )
    return names


def stricter_rule(a: str, b: str) -> str:
    return min(a, b, key=RULES.index)


def parse_rules(value: Optional[str], known: dict, what: str) -> dict[str, str]:
    """``name:rule,...`` (rule allow, ask or deny) for the names in ``known``."""
    rules: dict[str, str] = {}
    for item in (value or "").split(","):
        item = item.strip()
        if not item:
            continue
        name, sep, rule = item.rpartition(":")
        name, rule = name.strip(), rule.strip().lower()
        if not sep or name not in known or rule not in RULES:
            raise ValueError(
                f"Invalid {what} entry {item!r}: write name:rule, where rule is "
                f"allow, ask or deny and name is one of {', '.join(sorted(known))}"
            )
        rules[name] = rule
    return rules


class Asker(Protocol):
    """One way of putting a question to the person."""

    via: str

    async def ask(self, question: str, choices: dict[str, str]) -> Optional[str]:
        """The chosen key of ``choices``, or None if the person can't be asked
        this way or gave no answer."""


class FirstOf:
    """The first asker that can ask here."""

    def __init__(self, *askers):
        self.askers = askers
        self.via = askers[0].via if askers else "none"

    async def ask(self, question: str, choices: dict[str, str]) -> Optional[str]:
        for asker in self.askers:
            self.via = asker.via
            answer = await asker.ask(question, choices)
            if answer != UNAVAILABLE:
                return answer
        self.via = "none"
        return UNAVAILABLE


class DialogAsker:
    """A native dialog on this computer. The question and choices are passed
    as arguments or environment variables, never put into a script."""

    via = "dialog"

    async def ask(self, question: str, choices: dict[str, str]) -> Optional[str]:
        import os
        import shutil
        import sys

        keys, labels = list(choices), list(choices.values())
        title = "Heretto CCMS: Claude asks"
        env = None
        if sys.platform == "darwin" and shutil.which("osascript"):
            if len(labels) <= 3:
                # Left to right: Deny, then the allows; Deny is the default,
                # so pressing Return never allows anything.
                script = [
                    "on run argv",
                    "set n to count of argv",
                    "set theButtons to items 3 thru n of argv",
                    "set r to display dialog (item 1 of argv) with title (item 2 of argv) "
                    "buttons theButtons default button (item 3 of argv) "
                    f"with icon caution giving up after {ANSWER_TIMEOUT}",
                    'if gave up of r then return ""',
                    "return button returned of r",
                    "end run",
                ]
                order = list(reversed(labels))
            else:
                script = [
                    "on run argv",
                    "set r to choose from list (items 3 thru -1 of argv) with prompt "
                    "(item 1 of argv) with title (item 2 of argv)",
                    'if r is false then return ""',
                    "return item 1 of r",
                    "end run",
                ]
                order = labels
            command = ["osascript"]
            for line in script:
                command += ["-e", line]
            command += [question, title, *order]
        elif os.name == "nt" and shutil.which("powershell"):
            env = {
                **os.environ,
                "HCCMS_Q": question,
                "HCCMS_T": title,
                "HCCMS_C": "\n".join(labels),
            }
            command = [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-STA",
                "-Command",
                _WINDOWS_DIALOG,
            ]
        elif (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and (
            shutil.which("zenity") or shutil.which("kdialog")
        ):
            # zenity reads --text as Pango markup with backslash escapes, and
            # kdialog may render rich text: the question is escaped for both.
            if shutil.which("zenity"):
                shown = html.escape(question, quote=False).replace("\\", "\\\\")
                command = [
                    "zenity", "--list", f"--title={title}", f"--text={shown}",
                    "--column=Answer", f"--timeout={ANSWER_TIMEOUT}", *labels,
                ]
            else:
                shown = "<qt>" + html.escape(question).replace("\n", "<br>") + "</qt>"
                command = ["kdialog", "--title", title, "--menu", shown]
                for label in labels:
                    command += [label, label]
        else:
            return UNAVAILABLE
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=env,
            )
        except OSError:
            return UNAVAILABLE
        try:
            out, _ = await asyncio.wait_for(process.communicate(), ANSWER_TIMEOUT + 10)
        except asyncio.TimeoutError:
            process.kill()
            return None
        chosen = out.decode("utf-8", "replace").strip()
        return keys[labels.index(chosen)] if chosen in labels else None


# A small always-on-top window with one button per choice; the text comes
# from environment variables, so nothing the agent wrote is code here.
_WINDOWS_DIALOG = r"""
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object Windows.Forms.Form
$f.Text = $env:HCCMS_T; $f.TopMost = $true; $f.AutoSize = $true
$f.StartPosition = 'CenterScreen'; $f.FormBorderStyle = 'FixedDialog'
$p = New-Object Windows.Forms.FlowLayoutPanel
$p.FlowDirection = 'TopDown'; $p.AutoSize = $true; $p.Padding = 12
$l = New-Object Windows.Forms.Label
$l.Text = $env:HCCMS_Q; $l.MaximumSize = New-Object Drawing.Size(460, 0)
$l.AutoSize = $true; $p.Controls.Add($l)
$script:answer = ''
foreach ($c in $env:HCCMS_C -split "`n") {
  $b = New-Object Windows.Forms.Button
  $b.Text = $c; $b.AutoSize = $true; $b.Tag = $c
  $b.Add_Click({ $script:answer = $this.Tag; $f.Close() })
  $p.Controls.Add($b)
  # The last choice (Deny) is what Enter and Esc do: never an allow.
  $f.AcceptButton = $b; $f.CancelButton = $b
}
$f.Controls.Add($p)
$t = New-Object Windows.Forms.Timer; $t.Interval = 300000
$t.Add_Tick({ $f.Close() }); $t.Start()
[void]$f.ShowDialog()
[Console]::Out.Write($script:answer)
"""


class NoAsker:
    via = "none"

    async def ask(self, question: str, choices: dict[str, str]) -> Optional[str]:
        return UNAVAILABLE


class ElicitationAsker:
    """The app asks the person (MCP elicitation)."""

    via = "app"

    def __init__(self, session):
        self.session = session

    async def ask(self, question: str, choices: dict[str, str]) -> Optional[str]:
        # Deny first, and nothing preselected: the form's Accept button only
        # submits it, so a preselected answer was sent by people who pressed
        # Accept meaning "allow". The answer is required, so they must choose.
        keys = sorted(choices, key=lambda k: k != DENY)
        schema = {
            "type": "object",
            "properties": {
                "answer": {
                    "type": "string",
                    "title": "Your answer",
                    "enum": keys,
                    "enumNames": [choices[k] for k in keys],
                }
            },
            "required": ["answer"],
        }
        message = f"{question}\n\nChoose an answer below, then submit."
        try:
            result = await asyncio.wait_for(
                self.session.elicit(message=message, requestedSchema=schema),
                ANSWER_TIMEOUT,
            )
        except asyncio.TimeoutError:
            return None
        except Exception as e:  # the app refused or can't elicit after all
            logger.warning(f"The app couldn't ask the person: {e}")
            return UNAVAILABLE
        if getattr(result, "action", None) != "accept":
            return DENY if DENY in choices else None
        answer = (getattr(result, "content", None) or {}).get("answer")
        return answer if answer in choices else None


class BrowserAsker:
    """A one-time page on 127.0.0.1, opened in the person's browser."""

    via = "browser"

    def __init__(self, opener: Callable[[str], bool] = webbrowser.open):
        self.opener = opener

    async def ask(self, question: str, choices: dict[str, str]) -> Optional[str]:
        from starlette.applications import Starlette
        from starlette.requests import Request
        from starlette.responses import HTMLResponse
        from starlette.routing import Route

        key = secrets.token_urlsafe(24)
        answer: asyncio.Future = asyncio.get_running_loop().create_future()
        buttons = "".join(
            f'<button name="answer" value="{html.escape(k)}">{html.escape(v)}</button>'
            for k, v in choices.items()
        )
        page = (
            "<!doctype html><meta charset=utf-8><meta name=viewport "
            'content="width=device-width,initial-scale=1"><title>Claude asks</title>'
            "<style>body{font:16px system-ui,sans-serif;max-width:40rem;margin:3rem "
            "auto;padding:0 1rem}p.q{white-space:pre-wrap;font-size:1.1rem}"
            "button{font:inherit;margin:.25rem .5rem .25rem 0;padding:.5rem 1rem}"
            "</style><h1>Heretto CCMS: Claude asks</h1>"
            f'<p class="q">{html.escape(question)}</p>'
            f'<form method="post" action="/{key}">{buttons}</form>'
        )

        async def show(request: Request):
            if request.path_params["key"] != key:
                return HTMLResponse("Not found", status_code=404)
            if request.method == "POST":
                form = await request.form()
                chosen = form.get("answer")
                if chosen in choices and not answer.done():
                    answer.set_result(chosen)
                    return HTMLResponse(
                        "<!doctype html><meta charset=utf-8><p>Answered: "
                        f"{html.escape(choices[chosen])}. You can close this tab.</p>"
                    )
                return HTMLResponse("Already answered", status_code=409)
            return HTMLResponse(
                page,
                headers={
                    "Content-Security-Policy": "default-src 'none'; style-src "
                    "'unsafe-inline'; form-action 'self'",
                    "Cache-Control": "no-store",
                },
            )

        import uvicorn

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = Starlette(routes=[Route("/{key}", show, methods=["GET", "POST"])])

        class Quiet(uvicorn.Server):
            def capture_signals(self):
                import contextlib

                return contextlib.nullcontext()

        server = Quiet(
            uvicorn.Config(
                app, log_config=None, access_log=False, lifespan="off",
                log_level="warning",
            )
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:
                    break
                await asyncio.sleep(0.02)
            opened = await asyncio.to_thread(self.opener, f"http://127.0.0.1:{port}/{key}")
            if not opened:
                return UNAVAILABLE
            try:
                return await asyncio.wait_for(answer, ANSWER_TIMEOUT)
            except asyncio.TimeoutError:
                return None
        finally:
            server.should_exit = True
            with_timeout = asyncio.wait_for(task, 5)
            try:
                await with_timeout
            except Exception:
                task.cancel()
            sock.close()


# "Allow once" answers of the current tool call. Each MCP request runs in
# its own task with its own copy of the context, so concurrent calls never
# share them (Approvals.new_call starts a fresh set for a call).
_ONCE: contextvars.ContextVar[Optional[set]] = contextvars.ContextVar(
    "approvals_once", default=None
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]+")
QUESTION_LIMIT = 900


def clean_question(text: str) -> str:
    """One paragraph of plain text, of bounded length: no line breaks or
    control characters from document text or the agent's words, so they can't
    push the question out of view or fake the MCP server's own lines."""
    text = _CONTROL.sub(" ", text).strip()
    return text if len(text) <= QUESTION_LIMIT else text[: QUESTION_LIMIT - 1] + "…"


def framed(question: str) -> str:
    """The question as the person sees it: who asks first, then the question."""
    return (
        "The Heretto CCMS MCP server asks you (Claude can't see or answer "
        "this):\n\n" + clean_question(question)
    )


@dataclass
class Approvals:
    """The approvals of one unit of work."""

    record: Callable[[dict], None] = lambda entry: None
    asker: Callable[[], Asker] = NoAsker
    granted: set[str] = field(default_factory=set)
    denied: set[str] = field(default_factory=set)
    log: list[dict] = field(default_factory=list)

    def reset(self) -> None:
        self.granted.clear()
        self.denied.clear()
        self.log.clear()

    @staticmethod
    def new_call() -> None:
        """A new tool call: "allow once" answers of other calls don't apply.
        "Allow once" covers the rest of this call, which can check the same
        rule more than once (before and after taking a lock)."""
        _ONCE.set(set())

    @staticmethod
    def _once() -> set:
        once = _ONCE.get()
        if once is None:
            once = set()
            _ONCE.set(once)
        return once

    async def require(
        self, key: str, question: str, setting: str, for_work: bool = True
    ) -> None:
        await self._require(key, question, setting, for_work)

    async def _require(
        self, key: str, question: str, setting: str, for_work: bool
    ) -> None:
        """Return if the person allows it (now or earlier in this unit of
        work); raise PolicyDenied otherwise. ``key`` identifies the rule and
        its subject; ``setting`` names what would allow it without asking.
        Without a unit of work (``for_work`` false), "for this unit of work"
        isn't offered."""
        once = self._once()
        if key in self.granted or key in once:
            return
        if key in self.denied:
            raise PolicyDenied(
                f"The person denied this earlier in this unit of work: {question} "
                "Don't ask again; tell the user what you didn't do."
            )
        asker = self.asker()
        choices = (
            ANSWERS if for_work else {k: v for k, v in ANSWERS.items() if k != ALLOW_FOR_WORK}
        )
        answer = await asker.ask(framed(question), choices)
        unavailable = answer == UNAVAILABLE
        entry = {
            "question": question,
            "answer": "couldn't ask" if unavailable else (answer or "no answer"),
            "via": asker.via,
        }
        self.log.append(entry)
        self.record(entry)
        if answer == ALLOW_FOR_WORK:
            self.granted.add(key)
            return
        if answer == ALLOW_ONCE:
            once.add(key)
            return
        if answer == DENY:
            self.denied.add(key)
            raise PolicyDenied(
                f"The person denied this: {question} Don't ask again in this "
                "unit of work; tell the user what you didn't do."
            )
        raise PolicyDenied(
            f"This needs the person's approval, and they couldn't be asked "
            f"({'this computer has no way to ask them' if unavailable else 'no answer in 5 minutes'}): "
            f"{question} To allow it without asking, the user can change "
            f"{setting} in the settings page (open_settings)."
        )

    async def choose(self, question: str, choices: dict[str, str]) -> Optional[str]:
        """The person's choice among ``choices`` (None: they couldn't be
        asked, or didn't answer). Recorded like an approval."""
        asker = self.asker()
        if asker.via == "none":
            return None
        answer = await asker.ask(framed(question), choices)
        if answer == UNAVAILABLE:
            return None
        entry = {"question": question, "answer": answer or "no answer", "via": asker.via}
        self.log.append(entry)
        self.record(entry)
        return answer

