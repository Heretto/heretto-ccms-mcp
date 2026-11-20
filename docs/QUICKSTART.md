# Heretto CCMS MCP: what it does and quick setup

The Heretto CCMS MCP server lets an AI assistant such as Claude read, search and edit content in Heretto. It is read-only until you allow writing, and every change it makes is a reviewable commit with a stated reason.

Testing this release as a writer? [`TESTING.md`](TESTING.md) is a complete step-by-step guide, with troubleshooting and how to report problems.

## What it can do

| | Tools | Example ask |
|---|---|---|
| **Find** | `search`, `get_folder`, `get_branches` | "Find every topic that mentions the v4 installer" |
| **Read** | `get_document`, `get_document_content`, `read_document`, `find_in_document`, `get_document_bundle`, `get_releases` | "Summarize the troubleshooting map" |
| **Trace reuse** | `get_inbound_links`, `get_dependencies`, `analyze_impact` (beta) | "Where is this warning topic reused?" |
| **Change** (when allowed) | `create_document`, `edit_document`, `update_metadata`, `create_folder` | "Fix step 3 in the install topic and set it to In Review" |
| **Review** (when allowed) | `list_reviews`, `edit_document` with tracked changes; `suggest_change`, `add_draft_comment`, `resolve_draft_comment`, `resolve_suggestion` (beta) | "Suggest clearer wording and flag the missing prerequisite" |
| **Add images and files** (when allowed) | `upload_file`, `replace_file` | "Add the new panel screenshot to the install topic" |
| **Track the work** | `begin_work`, `finish_work`, `current_work`, `list_work`, `resume_work`, `suspend_work` (beta) | Ends with a report for the reviewer: every commit, document changed and document skipped |

Tools marked *beta* are off until you turn them on with `HERETTO_ENABLE_TOOLS` (see step 5). Without the beta review tools, the agent can still propose tracked changes, but it can't add or resolve draft comments or accept or reject suggestions.

## How it keeps content safe

- **Read-only by default.** Writing is allowed only where you allow it, for example one sandbox folder.
- **Every document change is a commit.** It carries the agent's reason and who it was for, so it shows in the document history.
- **No clobbering.** The agent locks a document before writing. It never writes over someone else's lock or a live editing session; it skips the document and reports it.
- **Bad XML never reaches Heretto.** Malformed content is refused before it's sent. After every write, the agent reports any new validation errors or broken links.
- **Other people's reviews are kept.** Edits that would drop or change someone's comment or suggestion are refused.
- **No self-approval.** By default the agent can set status only to Draft or In Review. Documents with statuses you protect (for example Published) can't be changed at all.
- **Audit trail.** What the agent read and wrote during a unit of work is logged locally, in `~/.heretto-ccms-mcp/work/`.

## Set it up (about 15 minutes)

You need:

- macOS, Windows or Linux;
- Python 3.11 or later. Check with `python3 --version` (Windows: `py --list`). If it's older or missing, install the latest from [python.org](https://www.python.org/downloads/);
- Heretto version 2026 or later (ask your Heretto administrator if you're not sure);
- a **dedicated Heretto account for the agent** (not your own login), with only the permissions it needs, and an API token for it. Your Heretto administrator creates both.

1. **Install.** macOS and Linux:
   ```bash
   git clone https://github.com/Heretto/heretto-ccms-mcp.git
   cd heretto-ccms-mcp
   python3 -m venv .venv
   .venv/bin/pip install .
   ```
   On Windows (PowerShell), use `py -3.12 -m venv .venv` and `.venv\Scripts\pip install .`. The [README](../README.md#installation) has the details.
2. **Create a settings file** at `~/.heretto-ccms-mcp/.env` (Windows: `C:\Users\<you>\.heretto-ccms-mcp\.env`), readable only by you (`chmod 600` on macOS and Linux):
   ```env
   HERETTO_ORG=acme
   HERETTO_ACCOUNT=agent-account@yourcompany.com
   HERETTO_API_TOKEN=the-api-token
   ```
   `HERETTO_ORG` is the first part of your Heretto address: `acme` in `acme.heretto.com`. Keeping the token in this file keeps it out of command lines and client settings.
3. **Connect it, read-only.** In Claude Code, with full paths:
   ```bash
   claude mcp add --scope user heretto-ccms \
     -e HERETTO_ENV_FILE=/Users/you/.heretto-ccms-mcp/.env \
     -- /Users/you/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
   ```
   `--scope user` makes it work from any folder. `claude mcp add` can't change a server you've already added: to change it, run `claude mcp remove heretto-ccms --scope user` and add it again. For Claude Desktop, see the [README](../README.md#claude-desktop): it needs the full command path, and a full quit and restart.
4. **Check it works:** ask Claude "List the Heretto branches." Then find your sandbox folder's path: ask "Find the folder named agent-sandbox (search with search_type FOLDERS_ONLY) and tell me its repository path." It looks like `master/docs/documents/agent-sandbox`.
5. **Allow writing in a sandbox folder** once you're comfortable. In Heretto, create the folder and give the agent account permission to edit there. Add these lines to the settings file, then restart Claude:
   ```env
   HERETTO_ACCESS=write
   HERETTO_WRITE_PATHS=master/docs/documents/agent-sandbox
   HERETTO_AGENT_ID=docs-bot
   HERETTO_ENABLE_TOOLS=suggest_change,add_draft_comment,resolve_draft_comment,resolve_suggestion,suspend_work,analyze_impact
   ```
   > **Always set `HERETTO_WRITE_PATHS`.** With `HERETTO_ACCESS=write` and no write path, the agent can write anywhere the agent account can.

   `HERETTO_WRITE_PATHS` takes several paths, separated by commas. `HERETTO_AGENT_ID` names the agent on every commit. `HERETTO_ENABLE_TOOLS` turns on the beta tools. To let it upload images and PDFs, add `HERETTO_UPLOAD_DIRS=/full/path/to/an/assets-folder`; it can read only from there. For finer rules (protected statuses, lock behavior, read limits), see the [README](../README.md#safety-policy) and `examples/policy.toml`.
6. **Check writing is on:** ask "Which Heretto tools do you have?" The list should now include `begin_work`, `edit_document` and `finish_work`. If not, check the file and restart Claude.

If something doesn't work, see [Troubleshooting](TESTING.md#troubleshooting).

## Add the DITA plugin (optional)

If you use Claude Code, the [DITA plugin](../dita-plugin/README.md) adds DITA authoring and review skills, a read-only reviewer that must approve changes before work can finish, and DTD validation of new topics and maps before they're written.

## First things to ask it

- "Search for topics that mention *X* and list them with their status."
- "Where is the topic *Y* reused? What would a change to it affect?"
- "In the sandbox, update *Z* to fix the broken step, then set it to In Review." Then read the work report it returns.

## Good to know

- **Ask it to call `finish_work`** before you close Claude. It releases the agent's locks and gives you the report. Work interrupted by closing Claude isn't lost: the next session can find it with `list_work` and finish it.
- **Close the topic in Heretto's editor** before asking the agent to change it. While it's open there, the agent skips it.
- **One Claude session at a time with writing on.** A second session with the same agent account on the same computer won't start its Heretto connection. Read-only sessions aren't limited.
- **It's a guardrail, not a security boundary.** The token sits on your machine, so an agent with shell access could bypass the rules. Heretto permissions on the agent's account are the real limit.
- **No deletes.** The server can't delete anything, so remove test folders and documents in Heretto yourself.
- **Validation.** The server reports what Heretto's own check flags after each write; it doesn't check against DTDs itself. The DITA plugin checks new topics and maps against the DITA DTDs before they're written.
- **Status values:** the defaults assume stored IDs `draft` and `in_review`. If your organization uses different IDs, set them in a policy file.
- **Problems:** [open an issue](https://github.com/Heretto/heretto-ccms-mcp/issues). [TESTING.md](TESTING.md#reporting-a-problem) says what to include.

More detail: `README.md` (setup and every tool), `docs/TESTING.md` (tester guide), `docs/SECURITY.md` (safety model and limits), `docs/ROADMAP.md` (what's next).
