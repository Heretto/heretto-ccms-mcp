# Heretto CCMS MCP server

This server makes AI agents working members of your documentation team in [Heretto CCMS](https://www.heretto.com). From Claude Desktop, Claude Code or another MCP client, an agent can research across all of your DITA content, follow a change through every topic and map that reuses it, and write and review content in place. It works inside the governance that Heretto already applies to your writers: its own account and permissions, locks, commits with reasons, tracked changes and workflow statuses, all within limits that an administrator sets.

With it, an agent can:

- **find and read** topics, maps and folders, and answer questions about them;
- **trace relationships**: what a topic reuses and links to, what reuses or links to it, and what a change would affect;
- **review**: comment on exact text, reply to people and work with them on revisions, and propose tracked changes and `<draft-comment>` elements, which authors and subject matter experts see in Heretto's editor;
- **update and revise content**, where you allow it: edit topics element by element, create topics from your templates, set metadata and upload images. Edits are [granular](#edits-are-granular): the agent never rewrites a topic to change part of it;
- **publish** and **start translation jobs**, if you turn these on.

All tools, and which are on by default, are listed in [Tools](#tools).

## Governance comes from the CCMS

Most MCP servers give an agent an API token and leave the control to the client: a prompt, a confirmation dialog, a list of allowed tools. This server is different because Heretto is a CCMS. The controls that already govern your writers (accounts and permissions, branches, locks, commit history, tracked changes, workflow statuses) govern the agent too, and Heretto enforces them whatever the client does.

The server adds rules for agents on top of that foundation. The result is an agent with the accountability of any team member: every change is attributed, explained, reviewable and recoverable.

- **Read-only by default.** The agent changes nothing until an administrator allows changes, and only where they allow them.
- **Every change has a reason.** Each change is a commit in the document's history, with the agent's reason. At the end, the agent gives a report of all it did.
- **No overwriting.** The agent locks a document before it changes it. It skips documents that other people have open or locked.
- **Granular edits.** The agent changes only the elements it names, never a whole topic. See [Edits are granular](#edits-are-granular).
- **Other people's reviews are kept.** The agent cannot remove or change another person's comment or suggestion.
- **No self-approval.** By default, the agent can set a status only to Draft or In Review. Documents with protected statuses cannot change.
- **Heretto's rules apply.** If a status allows only suggestions in Heretto, the agent can only suggest.
- **No deletes.** The agent cannot delete anything.
- **Changes come in units of work.** Every change belongs to a unit of work on one branch. Like a pull request, it is one set of related changes that a person reviews. Only one is active at a time, and each keeps an audit log of every write, skipped document and refusal. See [Units of work](docs/HOW-IT-WORKS.md#units-of-work).

These are guardrails against mistakes. The real limit is the agent's Heretto account and its permissions. See [SECURITY.md](docs/SECURITY.md).

### Edits are granular

The agent never rewrites a topic or a map to change part of it. It changes elements by handle, one operation at a time, and everything else stays exactly as it was, byte for byte. This matters in a CCMS: a whole rewrite can silently drop an ID, a conref, an attribute or another person's comment, and the loss spreads to every publication that reuses the topic. With granular edits, the history shows only what the agent meant to change, and that is what the reviewer reviews.

The server enforces this:

- **Every edit names its targets**, the elements or attributes it may change. The server refuses any operation outside them.
- **Topics and maps are never replaced whole.** A complete rewrite needs the root element as its target, and a reason.
- **Edits are all or nothing**, one commit per call, with a reason.
- **Content the agent has not seen is safe.** If someone changed an element after the agent read it, the edit is refused until the agent reads it again.
- **Other people's comments and suggestions are kept**, and an edit that would make the XML malformed is refused.
- **Every change is reported.** The result shows each changed and removed element, and how many other documents reuse the document. The work report lists what the agent declared it would change, and why.

The server cannot judge whether a change matches the task. It makes every change small, declared, attributed and reported, so that a person can. See [Granular edits](docs/HOW-IT-WORKS.md#granular-edits).

## Quick start

**About security.** The server runs on your computer and signs in to Heretto as its own account. It can only read until an administrator allows changes. What it can do in Heretto is set by that account's permissions and by the safeguards above. On your computer, it writes only in its own folder (by default `~/.heretto-ccms-mcp`). For the full security model, see [SECURITY.md](docs/SECURITY.md).

### What you need

> **Important: give the agent its own Heretto account. Never connect it to your own account.** The agent is a team member, so it needs its own name, role and permissions. Otherwise nobody can tell your work from the agent's, and the agent treats your comments as its own. See [Agent identity](docs/HOW-IT-WORKS.md#agent-identity).

- **A Heretto account for the agent**, with an API token. Ask your Heretto administrator for the account. Give it only the permissions that its setup needs. See [Getting your API token](#getting-your-api-token).
- **Your organization name:** the first part of your Heretto address, `acme` in `acme.heretto.com`.
- **Heretto 2026.xx.xx or later** (the new platform). The server checks the version when it starts, and stops on an older version.
- **Claude Desktop** (macOS or Windows) or **Claude Code** (macOS, Windows or Linux). Other MCP clients also work.

### Getting your API token

Create an API token for the agent's account in Heretto (see Heretto's documentation). An account can have several tokens: give each place its own. With single sign-on, a token is the only way to use the API.

> **Do not lock the account.** Heretto locks an account for 30 minutes after 5 failed sign-ins, also after you correct the token. When you replace a token, first update every place that uses it: the settings page (or the keychain) and the Claude Desktop extension's form. Then use them again. After one refused sign-in, the server stops contacting Heretto until it starts again.

## Install and connect

### Claude Desktop: install the extension

This is the easiest way. You do not need Python or a terminal.

1. **Download** `heretto-ccms-1.0.0.mcpb` from the [releases page](https://github.com/Heretto/heretto-ccms-mcp/releases). (Your administrator may give you a different file, made for your team. See [DEPLOYING.md](docs/DEPLOYING.md).)
2. **Install it:** double-click the file, or open **Settings**, then **Extensions**, in Claude Desktop, and drag the file in. Click **Install**.

   Claude Desktop warns that the extension can access everything on your computer. It shows this warning for every local extension, because an extension runs as a program on your computer. A server installed with Python (see Claude Code, below) has the same access, without the warning. This server writes only in its own folder (by default `~/.heretto-ccms-mcp`), and reads only that folder and the files that you give it, such as a style guide or an images folder. See [SECURITY.md](docs/SECURITY.md).
3. **Fill in the form:** **Organization**, **Account email** and **API token**. Leave **Heretto address** blank, unless your address is not `https://<organization>.heretto.com`. That is all the form has: it only connects Claude to Heretto.
4. **Enable** the extension, then open a new chat.

Claude starts read-only. To choose what Claude may do and where, ask Claude in a chat to "open Heretto settings" (see [Choose a setup](#choose-a-setup)). To change the connection later, open **Settings**, then **Extensions**, then **Heretto CCMS**.

### Claude Code

You need Python 3.11 or later. Check with `python3 --version` (on Windows, `py --list`). If it is older or missing, install it from [python.org](https://www.python.org/downloads/). On macOS, the `python3` from Apple's developer tools is often too old.

**No Python 3.11, and you do not want to upgrade?** Install [uv](https://docs.astral.sh/uv/getting-started/installation/). It downloads its own Python for this one folder, and leaves your system Python alone. Then, in step 1, replace the `venv` line with `uv venv --python 3.12 --seed .venv`. The other steps stay the same.

**1. Install the server** into its own folder.

macOS and Linux:

```bash
cd ~
git clone https://github.com/Heretto/heretto-ccms-mcp.git
cd heretto-ccms-mcp
python3 -m venv .venv
.venv/bin/pip install .
```

Windows (PowerShell). Use a Python version that `py --list` shows, for example `py -3.13`:

```powershell
cd ~
git clone https://github.com/Heretto/heretto-ccms-mcp.git
cd heretto-ccms-mcp
py -3.12 -m venv .venv
.venv\Scripts\pip install .
```

Without `git`, download the repository as a ZIP file from GitHub (**Code**, then **Download ZIP**). Unzip it in your home folder, and rename the folder to `heretto-ccms-mcp`.

The server is now at `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp` (Windows: `C:\Users\<you>\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe`).

**2. Create the settings file** `~/.heretto-ccms-mcp/.env`:

macOS and Linux:

```bash
mkdir -p ~/.heretto-ccms-mcp
touch ~/.heretto-ccms-mcp/.env
chmod 600 ~/.heretto-ccms-mcp/.env
open -e ~/.heretto-ccms-mcp/.env     # macOS: opens it in TextEdit
```

Windows (PowerShell). Notepad asks if it must create the file: choose **Yes**. Save it as `.env`, not `.env.txt`:

```powershell
mkdir $HOME\.heretto-ccms-mcp
notepad $HOME\.heretto-ccms-mcp\.env
```

Put these lines in it, with your values:

```env
HERETTO_ORG=acme
HERETTO_ACCOUNT=agent-account@example.com
```

Each line is `NAME=value`, with no spaces around `=` and no quotes. If your Heretto address is not `https://<organization>.heretto.com`, add `HERETTO_BASE_URL=https://docs.example.com` with your address.

**3. Store the token in the system keychain.** The command asks for the token. Paste it and press Enter. (Nothing shows when you paste. This is correct.)

| macOS and Linux | Windows |
|---|---|
| `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp store-token` | `~\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe store-token` |

The token goes in the macOS Keychain, the Windows Credential Manager, or the Linux desktop keyring. On macOS, if you later see "heretto-ccms-mcp wants to use your confidential information stored in your keychain", choose **Always Allow**. To remove the token, run the same command with `forget-token`.

On Linux without a desktop (SSH, containers, WSL) there is usually no keyring. Then add a line `HERETTO_API_TOKEN=` with the token to the settings file instead. Do not leave that line empty: an empty value stops the server.

**4. Connect Claude Code.** Run this once, with your own paths:

```bash
claude mcp add --scope user heretto-ccms \
  -e HERETTO_ENV_FILE=/Users/<you>/.heretto-ccms-mcp/.env \
  -- /Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
```

On Windows, write it on one line, with `C:\Users\<you>\...` paths and `heretto-ccms-mcp.exe`.

`--scope user` makes the server available in every folder. Start Claude Code and run `/mcp`: `heretto-ccms` must show as connected. `claude mcp add` cannot change a server that you already added. To change it, first run `claude mcp remove heretto-ccms --scope user`, then add it again.

### Other ways to connect

**Claude Desktop without the extension.** Install the server as for Claude Code (steps 1 to 3). Then open **Settings**, **Developer**, **Edit Config**, and add the server under `mcpServers` in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "heretto-ccms": {
      "command": "/Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp",
      "env": {
        "HERETTO_ENV_FILE": "/Users/<you>/.heretto-ccms-mcp/.env"
      }
    }
  }
}
```

On Windows, write each `\` twice, for example `"C:\\Users\\<you>\\heretto-ccms-mcp\\.venv\\Scripts\\heretto-ccms-mcp.exe"`. If the file already has an `mcpServers` section, add the `"heretto-ccms"` entry inside it, with a comma before it. Then quit Claude Desktop completely (macOS: Cmd+Q; Windows: quit from the system tray) and open it again. Closing the window is not sufficient.

**Other MCP clients.** Run the command `heretto-ccms-mcp` by its full path, over stdio, with `HERETTO_ENV_FILE` set to the settings file.

### Check that it works

Ask the agent:

> Which Heretto tools do you have, and where can you make changes?

It must list reading tools such as `search`, `read_document` and `get_branches`, and say that it cannot make changes. All tools are listed in [Tools](#tools). Then ask a real question, for example "Find the topics in the master branch that mention calibration."

If it has no Heretto tools, see [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## What you get by default

By default, **the agent can only read.** It can read everything that its account can read, and it changes nothing. If the agent says "I can't make changes", this is why.

When you turn changes on, know these defaults:

- **Edits are direct.** The agent makes a tracked change (a suggestion) only when you ask for it, when the place's level for other people's content is Suggest, when the document's status in Heretto allows only suggestions, or when suggestions-only mode is on.
- **The agent's own drafts stay clean.** It edits the documents that it created directly while they are drafts, without suggestions or comments on its own work. Levels for other people's content apply per place. See [Your content and other people's](docs/HOW-IT-WORKS.md#your-content-and-other-peoples).
- **The agent can change content anywhere the account can**, until you limit it to folders or branches.
- **The review tools come with writing.** The agent can also suggest changes, comment, reply, accept or reject suggestions, and pause work. Impact analysis is always on: it only reads.
- **The beta tools are off.** These are publishing, translation jobs and whole-topic comments. See [Beta tools](docs/REFERENCE.md#beta-tools).

The details are in [What the default does](docs/SETUPS.md#what-the-default-does).

To turn changes on, open the settings page:

- **Claude Desktop:** in a chat, ask Claude to "open Heretto settings", and click **Open settings** in the panel.
- **Claude Code and other clients:** ask Claude to "open Heretto settings" and run the command that it gives you, or run `heretto-ccms-mcp configure` yourself, with its full path: for example `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp configure`. It edits `~/.heretto-ccms-mcp/.env`, the file from step 4; for another file, add `--env-file /path/to/file`.

Choose a setup, add the branches and folders where Claude works with a level for each, and save. See [How to configure a setup](docs/SETUPS.md#how-to-configure-a-setup).

<img src="docs/images/settings-places.png" alt="The settings page's Where Claude works section: places with a level for other people's content and a Can create switch" width="720">

### Narrowing access during a chat: the access picker

In Claude Desktop, ask Claude to "limit where you can work". A panel opens in the chat. Choose the branches and folders that Claude may read or change, with a level for each, and save. The choice can only narrow what the settings allow. It stays until you change it. See [The access picker](docs/HOW-IT-WORKS.md#the-access-picker).

## Tools

The agent sees only the tools that its settings allow. **On** means on by default, in the read-only default. **With changes** means on wherever an administrator allows changes. Any tool can be turned off with `HERETTO_DISABLE_TOOLS`, and the beta tools are turned on with `HERETTO_ENABLE_TOOLS`. See [Turning tools on and off](docs/REFERENCE.md#turning-tools-on-and-off). Each tool's arguments and results are in [REFERENCE.md](docs/REFERENCE.md#tools).

**Finding and reading**

| Tool | What it does | Default |
|---|---|---|
| `search` | Find files in one branch or folder by keywords, metadata and dates | On |
| `get_branches` | List the branches | On |
| `get_releases` | List a resource's releases | On |
| `get_folder` | List a folder's contents | On |
| `get_document` | A document's metadata | On |
| `read_document` | Read a topic or map, with a handle on every element, as an outline if it is large | On |
| `find_in_document` | Find elements in a topic or map by XPath or text | On |
| `get_document_content` | A document's raw content | On |
| `get_document_bundle` | A document and everything it depends on, as a ZIP | On |
| `get_lock` | Whether a document is locked, and by whom | On |
| `list_templates`, `get_template` | The templates for new documents | On |
| `get_style_rules` | The house style guide's rules | When a style guide is set |

**Links and impact**

| Tool | What it does | Default |
|---|---|---|
| `get_dependencies` | What a document reuses and links to | On |
| `get_inbound_links` | What reuses or links to a document (where used) | On |
| `analyze_impact` | What a change affects, and how each linking document uses it | On |

**Reports**

| Tool | What it does | Default |
|---|---|---|
| `get_quality_report` | Heretto's quality report for a folder or map | On |
| `export_quality_report` | Save a quality report as a CSV file on your computer | On |
| `get_content_overview` | Counts for a folder or map | On |
| `get_insights_report` | A page of a Heretto insights report | On |

**Units of work**

| Tool | What it does | Default |
|---|---|---|
| `begin_work`, `current_work`, `finish_work` | Start a unit of work, show it, and finish it with the work report | With changes |
| `suspend_work`, `list_work`, `resume_work` | Pause work, list paused work, and resume it | With changes |
| `begin_change`, `commit_change` | Group changes that belong together into one commit | With changes |
| `checkout_document`, `release_document` | Lock a document while working on it, and release the lock | With changes |

**Changing content**

| Tool | What it does | Default |
|---|---|---|
| `edit_document` | Change a topic or map with [granular operations](docs/HOW-IT-WORKS.md#granular-edits) on the elements it names, direct or as tracked changes | With changes |
| `declare_scope` | Declare the parts of a document that several edits will change, and why | With changes |
| `create_document` | Create a topic, map or other text document, from a template if you like | With changes |
| `update_document_content` | Replace a text file that is not XML, such as Markdown or CSS | With changes |
| `update_metadata` | Set a document's metadata, such as its status | With changes |
| `create_folder` | Create a folder | With changes |
| `upload_file`, `replace_file` | Upload an image or other file, or replace one, from an upload folder | With changes, when upload folders are set |

**Review**

| Tool | What it does | Default |
|---|---|---|
| `list_reviews` | The comments, tracked changes and draft comments in a document | On |
| `list_comments` | A document's Review panel threads | On |
| `suggest_change` | Propose a small text change as a tracked change | With changes |
| `resolve_suggestion` | Accept or reject a tracked change | With changes |
| `add_comment`, `reply_to_comment` | Comment on exact text in the Review panel, and reply | With changes |
| `set_comment_status` | Resolve, reopen or archive a Review panel comment | With changes |
| `card_suggestions` | Give the agent's older suggestions their Review panel cards | With changes |
| `add_draft_comment`, `resolve_draft_comment` | Add a DITA `<draft-comment>` in the content, and resolve one | With changes |
| `add_topic_comment` | A Review panel comment on a whole document. Experimental | Beta: off |

**Publishing and translation**

| Tool | What it does | Default |
|---|---|---|
| `list_locales`, `get_localization_status`, `list_localization_jobs` | Locales, what needs retranslating, and translation jobs | On |
| `create_localization_job` | Start a translation job on a map | Beta: off |
| `list_publishing_scenarios`, `publish`, `get_publish_job`, `download_publish_output` | Publish a map with an allowed scenario, follow the job and download the output | Beta: off, and needs publishing scenarios |

**Settings**

| Tool | What it does | Default |
|---|---|---|
| `open_settings` | Open the settings page, from a panel in Claude Desktop or with a command to run in a terminal | On, also when the settings can't be used |
| `choose_access` | Show the [access picker](#narrowing-access-during-a-chat-the-access-picker), to narrow where the agent works | On |

The settings panel and the access picker also use `settings_open`, `access_find_folders` and `access_save`. Only the panels call them; the agent does not see them.

## Choose a setup

[SETUPS.md](docs/SETUPS.md) tells what the default does, and gives five setups, from the least access to the most:

| Setup | For |
|---|---|
| 1. Researcher (default) | Answer questions, find out-of-date or contradictory content, check the impact of a change. Nothing changes |
| 2. Reviewer | Review drafts. Every change is a suggestion or comment for a writer to accept |
| 3. Sandbox author | Edit freely in one folder, to try the agent or draft new topics |
| 4. Branch author | Do a ticket on a working branch, which a person reviews before the merge |
| 5. Trusted maintainer | Bulk maintenance across the documentation, publishing and translation jobs |

Each setup is also a built-in profile: a file that holds all the settings of the setup. To use one, choose it under **Setup** in the settings page, or set `HERETTO_PROFILE` in the settings file.

To make one setup the default for every author, build it into your own Claude Desktop extension. See [DEPLOYING.md](docs/DEPLOYING.md).

## Documentation

| Page | What it has |
|---|---|
| [docs/SETUPS.md](docs/SETUPS.md) | The default, the five setups, and your own profiles |
| [docs/DEPLOYING.md](docs/DEPLOYING.md) | Rolling out a setup to a team, with a custom Claude Desktop extension |
| [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) | Units of work, branches, commits, locks, tracked changes, comments and the work report |
| [docs/REFERENCE.md](docs/REFERENCE.md) | Every setting, the policy file and profile formats, and every tool |
| [docs/TESTING.md](docs/TESTING.md) | Try it: a short guide for writers, with first tasks |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Error messages and what to do, and how to report a problem |
| [docs/SECURITY.md](docs/SECURITY.md) | The safety model and its known limits |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Planned work |
| [CHANGELOG.md](CHANGELOG.md) | Changes in each release |

## DITA plugin for Claude Code

[`dita-plugin/`](dita-plugin/README.md) is a Claude Code plugin that uses this server. It adds:

- DITA authoring and review skills, and a DITA language reference;
- a read-only reviewer agent, and a gate that needs the reviewer's approval before `finish_work`;
- DTD checks of new topics and maps before they are written.

See [its README](dita-plugin/README.md#install).

## For developers

Install for development, and run the offline tests (every HTTP call goes to a mock):

```bash
pip install -e ".[dev]"
pytest
```

Integration tests run every operation against a real Heretto instance. They write only in a sandbox folder that you choose. Set the `HERETTO_TEST_*` variables (see [`tests/integration/README.md`](tests/integration/README.md)), then run `pytest -m integration`.

Format and check the code:

```bash
black src/ tests/
ruff check src/ tests/
```

Build the Claude Desktop extension with `python desktop-extension/build.py`. It needs [uv](https://docs.astral.sh/uv/) and Node, and writes `dist/heretto-ccms-<version>.mcpb`. To build one with a profile for a team, see [DEPLOYING.md](docs/DEPLOYING.md).

The server needs Python 3.11 or later and installs its own dependencies (see `pyproject.toml`).

## License

MIT. See [LICENSE](LICENSE).

## Support

- **This server:** [open an issue](https://github.com/Heretto/heretto-ccms-mcp/issues). See [Reporting a problem](docs/TROUBLESHOOTING.md#reporting-a-problem) for what to include. To report a security problem, follow [SECURITY.md](docs/SECURITY.md#reporting-a-problem).
- **Heretto CCMS:** contact Heretto support.
- **MCP:** see the [MCP documentation](https://modelcontextprotocol.io).
