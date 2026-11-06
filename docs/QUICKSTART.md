# Heretto CCMS MCP: what it does and quick setup

The Heretto CCMS MCP server lets an AI assistant such as Claude read, search and edit content in Heretto. It is read-only until you allow writing, and every change it makes is a reviewable commit with a stated reason.

## What it can do

| | Tools | Example ask |
|---|---|---|
| **Find** | `search`, `get_folder`, `get_branches` | "Find every topic that mentions the v4 installer" |
| **Read** | `get_document`, `get_document_content`, `read_document`, `find_in_document`, `get_document_bundle`, `get_releases` | "Summarize the troubleshooting map" |
| **Trace reuse** | `get_inbound_links`, `get_dependencies` | "Where is this warning topic reused?" |
| **Change** (when allowed) | `create_document`, `edit_document`, `update_metadata`, `create_folder` | "Fix step 3 in the install topic and set it to In Review" |
| **Review** (when allowed) | `list_reviews`, `edit_document` (tracked, comments, accept/reject) | "Suggest clearer wording and flag the missing prerequisite" |
| **Add images and files** (when allowed) | `upload_file`, `replace_file` | "Add the new panel screenshot to the install topic" |
| **Track the work** | `begin_work`, `finish_work`, `current_work` | Ends with a report for the reviewer: every commit, document changed and document skipped |

## How it keeps content safe

- **Read-only by default.** Writing is allowed only where you allow it, for example one sandbox folder.
- **Every document change is a commit.** It carries the agent's reason and who it was for, so it shows in the document history.
- **No clobbering.** The agent locks a document before writing. It never writes over someone else's lock or a live editing session; it skips the document and reports it.
- **Bad XML never reaches Heretto.** Malformed content is refused before it's sent. After every write, the agent reports any new validation errors or broken links.
- **No self-approval.** By default the agent can set status only to Draft or In Review. Documents with statuses you protect (for example Published) can't be changed at all.
- **Audit trail.** What the agent read and wrote during a unit of work is logged locally.

## Set it up (about 15 minutes)

You need Python 3.11 or later, a Heretto instance on version `2026.xx.xx` or later, and a **dedicated Heretto account for the agent** (not your own login), with only the permissions it needs.

1. **Get an API token** for the agent's account. Heretto's documentation explains how.
2. **Install:**
   ```bash
   git clone https://github.com/Heretto/heretto-ccms-mcp.git
   cd heretto-ccms-mcp
   python3 -m venv .venv
   .venv/bin/pip install .
   ```
3. **Connect it, read-only.** In Claude Code:
   ```bash
   claude mcp add heretto-ccms \
     -e HERETTO_ORG=your-org \
     -e HERETTO_ACCOUNT=agent-account@yourcompany.com \
     -e HERETTO_API_TOKEN=the-api-token \
     -- /full/path/to/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
   ```
   For Claude Desktop, add the same command and variables under `mcpServers` in its config file. The README has the JSON.
4. **Check it works:** ask Claude "List the Heretto branches."
5. **Allow writing in a sandbox folder** once you're comfortable. Add these variables and reconnect:
   ```
   HERETTO_ACCESS=write
   HERETTO_WRITE_PATHS={branch}/{repository}/documents/agent-sandbox
   HERETTO_AGENT_ID=docs-bot
   ```
   `HERETTO_AGENT_ID` names the agent on every commit. To let it upload images and PDFs, add `HERETTO_UPLOAD_DIRS=/full/path/to/an/assets-folder`; it can read only from there. For finer rules (several folders, protected statuses, lock behavior), use a policy file; see `examples/policy.toml`.

## Add the DITA plugin (optional)

If you use Claude Code, the [DITA plugin](../dita-plugin/README.md) adds DITA authoring and review skills, a read-only reviewer that must approve changes before work can finish, and DTD validation of new topics.

## First things to ask it

- "Search for topics that mention *X* and list them with their status."
- "Where is the topic *Y* reused? What would a change to it affect?"
- "In the sandbox, update *Z* to fix the broken step, then set it to In Review." Then read the work report it returns.

## Good to know

- **It's a guardrail, not a security boundary.** The token sits on your machine, so an agent with shell access could bypass the rules. Heretto permissions on the agent's account are the real limit.
- **No deletes.** The server can't delete anything, so remove test folders and documents in Heretto yourself.
- **One agent per account per machine.** A second session on the same account is refused.
- **Validation is Heretto's own check after each write.** The server reports what Heretto flags; checking against your DTDs before writing is on the roadmap.
- **Status values:** the defaults assume stored IDs `draft` and `in_review`. If your organization uses different IDs, set them in the policy.

More detail: `README.md` (setup and every tool), `docs/SECURITY.md` (safety model and limits), `docs/ROADMAP.md` (what's next).
