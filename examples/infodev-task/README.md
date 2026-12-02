# Infodev task folder

A template for having an agent do one documentation ticket in Heretto, with
its own settings, its own browser, and a record of how it went. Built from
the first real trial (November 2026).

## Set up a task

1. **Make the folder** and copy this template into it:
   ```
   mkdir -p ~/infodev-tasks/<TICKET>/{linked,source,screenshots,drafts} ~/.heretto-ccms-mcp/tasks/<TICKET>
   cp start.sh CLAUDE.md friction-log.md heretto.env.example browser.env.example ~/infodev-tasks/<TICKET>/
   ```
2. **Branch the content** in Heretto (a working branch for this ticket).
3. **Settings:** copy `heretto.env.example` to
   `~/.heretto-ccms-mcp/tasks/<TICKET>/heretto.env` (`chmod 600`), outside the
   task folder so the agent can't read or change it:
   - the agent's account. Store its API token in the system keychain
     (`heretto-ccms-mcp store-token`), or put it on the
     `HERETTO_API_TOKEN` line. Never leave that line empty: an empty value
     stops the server;
   - the working set in the comments (branch, folder, map);
   - `HERETTO_WRITE_PATHS`: the one folder the agent may change, kept at `:suggest+create` (writers' topics get tracked changes only; new content is created directly);
   - `HERETTO_STATE_DIR`: `~/.heretto-ccms-mcp/tasks/<TICKET>/state`;
     `HERETTO_UPLOAD_DIRS`: the task folder's `screenshots/`.
4. **Browser sign-in:** copy `browser.env.example` to
   `~/.heretto-ccms-mcp/tasks/<TICKET>/browser.env` and fill it in.
5. **Inputs:**
   - `ticket.md`: the ticket, the team's notes, and where the demo content
     is (the agent tries features only there).
   - `linked/`: exports of everything the ticket links to, each with its
     source URL at the top (a Jira issue list: convert it to one entry per
     issue; a spreadsheet: CSV per tab).
   - `source/`: the feature's code, if it helps settle behaviour.
6. **Fill in** the title and goal at the top of `CLAUDE.md`.

## The browser is outside the server's guardrails

The agent's browser signs in to Heretto and can do anything that account
can do there: the write limit, editing rules, audit log and read-back checks
apply only to the heretto-ccms tools, not to the browser. The brief tells
the agent to change only demo content and to stop and ask when unsure, but
that's an instruction, not enforcement. For unsupervised tasks, sign the
browser in (`browser.env`) with an account whose Heretto permissions cover
only the demo content.

The task's settings, credentials and state are kept outside the task
folder, in `~/.heretto-ccms-mcp/tasks/<TICKET>/`, and `start.sh` adds
deny rules so Claude's file tools can't read or change them (checked). Shell
commands aren't covered by those rules: if the session asks to run a command
that touches that folder, refuse it.

## Run it

```
~/infodev-tasks/<TICKET>/start.sh
```

`start.sh` looks for the server's Python in the checkout's `.venv` (as the
[README](../../README.md#claude-code) installs it), and for the checkout in
`~/Development/heretto-ccms-mcp`. If yours are somewhere else, give these on
the command line:

| Variable | Default | What it is |
|---|---|---|
| `MCP_REPO` | `~/Development/heretto-ccms-mcp` | This repository's checkout (for the DITA plugin) |
| `MCP_PYTHON` | `$MCP_REPO/.venv/bin/python` | A Python with the server installed |
| `TASK_HOME` | `~/.heretto-ccms-mcp/tasks/<TICKET>` | The task's settings, credentials and state |
| `TICKET` | The task folder's name | The ticket |

For example:

```
MCP_PYTHON=~/heretto-ccms-mcp/.venv/bin/python ~/infodev-tasks/<TICKET>/start.sh
```

Give them on the command line only. Don't export them in your shell profile.

It prints the account and write scope the session will have, writes a
`.claude/settings.json` in the task folder that stops the session reading or
changing `~/.heretto-ccms-mcp/tasks/<TICKET>/`, then starts
Claude Code with exactly two tool servers (this task's heretto-ccms and a
headless browser) and the DITA plugin. Don't start the task with plain
`claude`: you'd also get your everyday heretto-ccms server, with your
account and limits.

Then: "Do <TICKET>. Start with CLAUDE.md and ticket.md."

Don't run the test suite against the same account while a task runs: a
refused sign-in in either one stops both, and five lock the account for 30
minutes.

## Afterwards

- Read `friction-log.md` and its retrospective. Keep what matters in your
  own notes.
- Delete `~/.heretto-ccms-mcp/tasks/<TICKET>/` (settings, credentials,
  browser data, audit logs) when you no longer need its records.
