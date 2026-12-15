# Heretto CCMS MCP server

The Heretto CCMS MCP server makes AI agents working members of your documentation team in [Heretto CCMS](https://www.heretto.com). It runs on your computer and connects Claude Desktop, Claude Code or another MCP client to Heretto CCMS. With it, an agent can:

- **find and read** topics, maps and folders, and answer questions about them;
- **trace relationships**: what a topic reuses and links to, what reuses or links to it, and what a change would affect;
- **review**: comment on exact text, reply to people, and propose tracked changes, which authors and subject matter experts see in Heretto CCMS's editor;
- **update and revise content**, where you allow it: edit topics element by element, create topics from your templates, set metadata and upload images;
- **publish** and **start translation jobs**, if you turn these on.

All tools, and which are on by default, are in [Tools](#tools).

### Start here

| You are | Read |
|---|---|
| A writer who wants to try it in Claude Desktop | [Install in Claude Desktop](#install-in-claude-desktop), then [TESTING.md](docs/TESTING.md) |
| A Claude Code user | [Install in Claude Code](#install-in-claude-code-and-other-apps), then the [DITA plugin](#dita-plugin-for-claude-code) |
| An administrator who rolls it out to a team | [SETUPS.md](docs/SETUPS.md), then [DEPLOYING.md](docs/DEPLOYING.md) |
| Evaluating governance and security | [Governance](docs/GOVERNANCE.md), then [SECURITY.md](docs/SECURITY.md) |

New terms are in the [glossary](docs/GLOSSARY.md).

## Governance

Anyone can now use AI to write documentation. The hard problem is trusting it. Our principle is that **the amount of autonomy you can safely give an agent is set by how much of its work you can govern**. Structured content makes much of that work verifiable and controllable, so the MCP server is built on it:

- **The agent works inside rules, not on trust.** It has its own Heretto account, works in units of work on one branch, and changes only the places and elements that it is allowed to change. Heretto CCMS and the MCP server enforce this.
- **Every change carries its evidence.** Each change is a commit with the agent's reason, the unit of work and the person accountable for it. At the end, the agent gives a report of everything it did.
- **Edits are granular.** The agent never rewrites a topic to change part of it, so it cannot silently drop content that it did not mean to change.
- **People decide where judgement is needed.** The agent proposes tracked changes and asks questions in comments. For risky actions, such as accepting a colleague's suggestion, rewriting a whole document or publishing, your settings say **Allow**, **Ask first** or **Deny**. With **Ask first**, the MCP server asks you, not the model, before the agent acts. See [When Claude asks you](docs/HOW-IT-WORKS.md#when-claude-asks-you).

It starts read-only, and you choose how much it may do. See [Governance](docs/GOVERNANCE.md) for how each part works, what you decide, and what is not possible yet.

## Quick start

### What you need

> **Give the agent its own Heretto account. Never connect it to your own account.** Otherwise nobody can tell your work from the agent's, and the agent treats your comments as its own. See [Agent identity](docs/HOW-IT-WORKS.md#agent-identity).

- **A Heretto account for the agent**, with an API token. Ask your Heretto administrator for the account, with only the permissions that its setup needs. See [Getting your API token](#getting-your-api-token).
- **Your own Heretto username.** Every change that the agent makes records you as the person accountable for it.
- **Your organization name:** the first part of your Heretto address, `acme` in `acme.heretto.com`.
- **The new Heretto platform** (2026 or later). The MCP server checks the version, and tells you if yours is older.
- **Claude Desktop** (macOS or Windows), **Claude Code** (macOS, Windows or Linux), or another app that runs local MCP servers: Codex, Cursor, VS Code with GitHub Copilot, Gemini CLI or Windsurf. ChatGPT and Claude on the web can't use it yet (see [Other apps](docs/REFERENCE.md#other-apps)). Claude apps that take only remote connectors, such as Claude in Chrome's side panel, can use [hosted mode](docs/REFERENCE.md#hosted-mode-beta) (beta).

### Getting your API token

Create an API token for the agent's account in Heretto CCMS (see Heretto's documentation). An account can have several tokens: give each computer its own. With single sign-on, a token is the only way to use the API.

> **Do not lock the account.** Heretto CCMS locks an account for 30 minutes after 5 failed sign-ins, also after you correct the token. When you replace a token, update every place that uses it before you use them again. After one refused sign-in, the MCP server does not send that token again for 40 minutes, even after a restart.

### Install in Claude Desktop

You do not need Python or a terminal.

1. **Download** `heretto-ccms-1.0.0.mcpb` from the [releases page](https://github.com/Heretto/heretto-ccms-mcp/releases). (Your administrator may give you a different file, made for your team. See [DEPLOYING.md](docs/DEPLOYING.md).)
2. **Install it:** double-click the file, or open **Settings**, then **Extensions**, in Claude Desktop, and drag the file in. Click **Install**. Claude Desktop warns that an extension can access everything on your computer; it shows this for every local extension. The MCP server keeps its files in its own folder, `~/.heretto-ccms-mcp`, and the API token in your system's keychain. It changes other files only when you ask the settings page to connect another app, after a backup. See [SECURITY.md](docs/SECURITY.md).
3. **Fill in the form:** **Organization**, **Agent account**, **API token** and **Your Heretto username**. Leave **Heretto address** blank, unless your address is not `https://<organization>.heretto.com`.
4. **Enable** the extension, then open a new chat.

To change the connection later, open **Settings**, then **Extensions**, then **Heretto CCMS**.

### Install in Claude Code and other apps

You need Python 3.11 or later: check with `python3 --version` (on Windows, `py --list`). If it is older or missing, install it from [python.org](https://www.python.org/downloads/), or see [Installing without Python 3.11](docs/REFERENCE.md#installing-by-hand).

1. **Install the MCP server** in its own folder. macOS and Linux:

   ```bash
   cd ~
   git clone https://github.com/Heretto/heretto-ccms-mcp.git
   cd heretto-ccms-mcp
   python3 -m venv .venv
   .venv/bin/pip install .
   ```

   Windows (PowerShell), with a Python version that `py --list` shows:

   ```powershell
   cd ~
   git clone https://github.com/Heretto/heretto-ccms-mcp.git
   cd heretto-ccms-mcp
   py -3.12 -m venv .venv
   .venv\Scripts\pip install .
   ```

   Without `git`, download the repository as a ZIP file from GitHub (**Code**, then **Download ZIP**), unzip it in your home folder, and rename the folder to `heretto-ccms-mcp`.
2. **Open the settings page:**

   | macOS and Linux | Windows |
   |---|---|
   | `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp configure` | `~\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe configure` |

   It opens in your browser. Under **Connection**, enter the organization, the agent's account, its API token and your Heretto username, and click **Test connection**. The token goes in your system keychain. Click **Save settings**.
3. **Under Connect apps**, click **Connect** next to your app: Claude Code, Codex, Cursor, VS Code, Gemini CLI or Windsurf. Then start it: in Claude Code, Codex and Gemini CLI, `/mcp` shows `heretto-ccms` as connected. Each app's own steps are in [Other apps](docs/REFERENCE.md#other-apps).

To set up by hand instead, for example on Linux without a desktop, see [Installing by hand](docs/REFERENCE.md#installing-by-hand).

### Check that it works

Ask Claude:

> Which Heretto tools do you have, and where can you make changes?

It lists reading tools such as `search`, `read_document` and `get_branches`, and says that it cannot make changes. Then ask a real question, for example "Find the topics in the master branch that mention calibration."

If Claude has no Heretto tools, or says that Heretto is not connected, see [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Turn on changes

By default, **the agent can only read.** It reads everything that its account can read, and changes nothing. To let it change content, open the settings page:

- **Claude Desktop:** in a chat, ask Claude to "open Heretto settings", and click **Open settings** in the panel.
- **Claude Code:** ask Claude to "open Heretto settings" and run the command that it gives you.

Then choose a setup, add the branches and folders where Claude works, with a level for each, and save. Saved from a chat, the new settings apply at once. See [How to configure a setup](docs/SETUPS.md#how-to-configure-a-setup).

<img src="docs/images/settings-places.png" alt="The settings page's Where Claude works section: places with a level for other people's content and a New content choice" width="720">

The five setups, from the least access to the most:

| Setup | For |
|---|---|
| 1. Researcher (default) | Answer questions, find out-of-date or contradictory content, check the impact of a change. Nothing changes |
| 2. Reviewer | Review drafts. Every change is a suggestion or comment for a writer to accept |
| 3. Sandbox author | Edit freely in one folder, to try the agent or draft new topics |
| 4. Branch author | Do a ticket on a working branch, which a person reviews before the merge. Recommended for changes to existing content |
| 5. Trusted maintainer | Bulk maintenance across the documentation, publishing and translation jobs |

Once changes are on, edits are direct unless a place's level, a status or you ask for tracked changes, and the agent edits its own drafts directly. [SETUPS.md](docs/SETUPS.md) tells what each setup does and what the defaults are. To give one setup to every author on a team, build it into your own Claude Desktop extension: see [DEPLOYING.md](docs/DEPLOYING.md).

### Narrowing access during a chat

In Claude Desktop, ask Claude to "limit where you can work". A panel opens in the chat. Choose the branches and folders that Claude may read or change, with a level for each. The choice can only narrow what the settings allow. See [The access picker](docs/HOW-IT-WORKS.md#the-access-picker).

## Tools

The agent sees only the tools that its settings allow. Each tool's arguments and results are in [REFERENCE.md](docs/REFERENCE.md#tools). **On** means on by default, in the read-only default. **With changes** means on wherever an administrator allows changes. Any tool can be turned off with `HERETTO_DISABLE_TOOLS`, and the beta tools are turned on with `HERETTO_ENABLE_TOOLS`. See [Turning tools on and off](docs/REFERENCE.md#turning-tools-on-and-off).

**Finding and reading**

| Tool | What it does | Default |
|---|---|---|
| `search` | Find files in one branch or folder by keywords, metadata and dates | On |
| `get_branches` | List the branches | On |
| `get_releases` | List a resource's releases | On |
| `get_folder` | List a folder's contents | On |
| `get_document` | A document's metadata | On |
| `get_share_links` | Links that open files or folders in Heretto CCMS, to give to people | On |
| `read_document` | Read a topic or map, with a handle on every element, as an outline if it is large | On |
| `find_in_document` | Find elements in a topic or map by XPath or text | On |
| `find_key` | Find where a key is defined, in a map and its submaps | On |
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
| `choose_access` | Show the [access picker](#narrowing-access-during-a-chat), to narrow where the agent works | On |

The settings panel and the access picker also use `settings_open`, `access_find_folders` and `access_save`. Only the panels call them; the agent does not see them.

## Documentation

| Page | What it has |
|---|---|
| [docs/TESTING.md](docs/TESTING.md) | Try it: a short guide for writers, with first tasks |
| [docs/GOVERNANCE.md](docs/GOVERNANCE.md) | How the agent's work is governed, what you decide, and what is not possible yet |
| [docs/SETUPS.md](docs/SETUPS.md) | The defaults and the five setups |
| [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) | Units of work, branches, commits, locks, granular edits, tracked changes, comments, when Claude asks you, and the work report |
| [docs/DEPLOYING.md](docs/DEPLOYING.md) | Rolling out a setup to a team, with your own profiles and Claude Desktop extension |
| [docs/GLOSSARY.md](docs/GLOSSARY.md) | Short definitions of the terms in these pages |
| [docs/REFERENCE.md](docs/REFERENCE.md) | Every setting, the profile and policy file formats, every tool, and installing by hand |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Error messages and what to do, and how to report a problem |
| [docs/SECURITY.md](docs/SECURITY.md) | The safety model and its known limits |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Planned work |
| [CHANGELOG.md](CHANGELOG.md) | Changes in each release |

## DITA plugin for Claude Code

[`dita-plugin/`](dita-plugin/README.md) is a Claude Code plugin that uses the MCP server. It adds DITA authoring and review skills, a reviewer agent whose approval the work needs before it can finish, and DTD checks of new topics and maps. See [its README](dita-plugin/README.md#install).

## Contributing

To build, test or change the MCP server, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).

## Support

- **The MCP server:** [open an issue](https://github.com/Heretto/heretto-ccms-mcp/issues). See [Reporting a problem](docs/TROUBLESHOOTING.md#reporting-a-problem) for what to include. To report a security problem, follow [SECURITY.md](docs/SECURITY.md#reporting-a-problem).
- **Heretto CCMS:** contact Heretto support.
- **MCP:** see the [MCP documentation](https://modelcontextprotocol.io).
