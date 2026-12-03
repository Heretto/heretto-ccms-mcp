# Heretto DITA plugin for Claude Code

This plugin makes Claude a stronger DITA author and reviewer in Heretto CCMS. It works through the [Heretto CCMS MCP server](../README.md), and adds what the MCP server's tools can't do alone: DITA knowledge, an independent review, and checks that run whether or not the agent remembers them.

| Part | What it does |
|---|---|
| `dita-authoring` skill | Information typing, reuse with keys and conrefs, maps, glossaries, and safe atomic edits |
| `dita-review` skill | The review method: findings with rule IDs, tracked changes or draft comments, second rounds and verdicts |
| `dita-reference` skill | The DITA 1.3 language reference, generated from the DTDs and loaded only when needed |
| `dita-reviewer` subagent | A read-only, adversarial reviewer that ends with a verdict |
| Review gate | Refuses `finish_work` until the reviewer has approved the latest content |
| DTD validation | Checks new topics and maps against the DITA DTDs before they're written |
| Rewrite flag | Tells the agent when an edit replaced a whole document |

## Install

You need Claude Code, and the MCP server installed in its virtual environment, as [Install in Claude Code](../README.md#install-in-claude-code) describes. The plugin uses that environment's Python to run the MCP server and its own checks, so use it rather than installing into your system Python (which Homebrew's Python refuses with `externally-managed-environment`).

**1. Create a settings file** for the MCP server, for example `~/.heretto-ccms-mcp/.env`, readable only by you (`chmod 600` on macOS and Linux). Store the API token in the system keychain with `heretto-ccms-mcp store-token` (see [Installing by hand](../docs/REFERENCE.md#installing-by-hand)). For authoring and review in a sandbox folder, the file needs at least:

```env
HERETTO_ORG=acme
HERETTO_ACCOUNT=agent-account@example.com

# Write only in the sandbox folder
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=master/docs/documents/agent-sandbox
HERETTO_AGENT_ID=claude-yourname

# Optional: your house style guide, for get_style_rules
HERETTO_STYLE_GUIDE=/Users/you/style-guide.md
```

Leave out `HERETTO_STYLE_GUIDE` if you don't have one: it must name a file that exists. On Linux without a desktop there is no keychain: add a `HERETTO_API_TOKEN=` line with the token instead (never an empty one).

The review tools that the skills use are on whenever writing is on (see [Review tools and beta tools](../docs/REFERENCE.md#review-tools-and-beta-tools)). Every setting is in [REFERENCE.md](../docs/REFERENCE.md#all-settings). For other setups, such as suggestions only or a working branch, see [SETUPS.md](../docs/SETUPS.md).

**2. Set two variables in your shell profile** (`~/.zshrc` on macOS, `~/.bashrc` on most Linux), so every Claude Code session gets them:

```bash
export HERETTO_ENV_FILE=/Users/you/.heretto-ccms-mcp/.env
export DITA_PLUGIN_PYTHON=/Users/you/heretto-ccms-mcp/.venv/bin/python
```

Set `HERETTO_ENV_FILE` to your settings file; if it isn't set, the MCP server reads `~/.heretto-ccms-mcp/.env`. `DITA_PLUGIN_PYTHON` is the Python that runs the MCP server and the plugin's hooks; it defaults to `python3`, which usually doesn't have the MCP server installed.

On Windows, set them as user environment variables (in PowerShell, then open a new terminal):

```powershell
setx HERETTO_ENV_FILE "C:\Users\you\.heretto-ccms-mcp\.env"
setx DITA_PLUGIN_PYTHON "C:\Users\you\heretto-ccms-mcp\.venv\Scripts\python.exe"
```

`DITA_PLUGIN_PYTHON` is required on Windows, where `python3` usually isn't the right Python.

**3. Start Claude Code with the plugin**, using its full path so it works from any folder:

```bash
claude --plugin-dir /Users/you/heretto-ccms-mcp/dita-plugin
```

**4. Check it loaded.** In Claude Code, `/mcp` should show `plugin:heretto-dita:heretto-ccms` as connected, and `/agents` should list `dita-reviewer`.

**If you already added `heretto-ccms` with `claude mcp add`**, Claude Code now runs two servers on the same account, and the second one's `begin_work` is refused while the first has work open. Remove the one you added: `claude mcp remove heretto-ccms --scope user`.

The plugin starts its own copy of the MCP server, and its tools are named `mcp__plugin_heretto-dita_heretto-ccms__<tool>`. The skills, the reviewer agent and the hooks also work with an MCP server you connect yourself under the name `heretto-ccms` (tools named `mcp__heretto-ccms__<tool>`), for example a task's own MCP server started with `claude --strict-mcp-config --mcp-config mcp.json --plugin-dir ...`, which keeps every other MCP server out. Several sessions can use the same account on one computer, but only one of them at a time can have a unit of work open; the others' `begin_work` is refused until it finishes. Use one account per agent.

## Using it

Ask for DITA work, and Claude loads the skills it needs:

> Extract the warning repeated in the three tasks into a reuse warehouse.

Before it finishes, Claude runs the `dita-reviewer` subagent. If the subagent requests changes, Claude fixes them and asks for another review.

## The review gate

When an agent calls `finish_work`, the gate checks the unit of work's audit log. It blocks the call if content changed after the last review, or if the last review didn't approve.

- **What counts as a review:** the configured subagent finishing, recorded by a `SubagentStop` hook. It records on stop because subagents run in the background, so a hook on the Agent tool would fire when the review starts. A reviewer resumed with `SendMessage` for a second round counts too: each time it finishes is a review round.
- **What counts as approval:** the latest review's report ending with the exact line `VERDICT: APPROVED` (a verdict line anywhere else, for example in quoted content, doesn't count). The report is the subagent's final message, or the message it handed back with the `SubagentHandback` tool, which the gate reads from the reviewer's transcript. A report with no verdict isn't an approval.
- **What counts as a change:** writes that change content: `edit_document` (tracked or not), `update_document_content`, `create_document`, `upload_file`, `replace_file`, `suggest_change` and `resolve_suggestion`, and any other kind of write the gate doesn't know. Review panel comments and replies (`add_comment`, `add_topic_comment`, `reply_to_comment`, `set_comment_status`, `card_suggestions`), draft comments and metadata don't need another review.
- **Where evidence goes:** `HERETTO_STATE_DIR/review-gate/<work-id>.jsonl`.
- **When it can't tell:** if it can't read the logs, it lets the work finish. `finish_work` releases the agent's locks, so a broken gate must not strand them.

### Configuration

Put settings in a JSON file and point `DITA_REVIEW_GATE_CONFIG` at it. A file in the project folder isn't read, so an agent can't switch its own review off. Anything you leave out, or set to a value of the wrong type, keeps its default.

```json
{
  "enabled": true,
  "reviewer": "heretto-dita:dita-reviewer",
  "require_approval": true,
  "max_rounds": 3,
  "ignore_kinds": ["comment", "draft_comment", "metadata"]
}
```

| Setting | Meaning |
|---|---|
| `enabled` | Set to `false` to turn the gate off |
| `reviewer` | The subagent that counts as a review, as `plugin:agent`, or `agent` for your own |
| `require_approval` | If `false`, any completed review opens the gate, whatever its verdict |
| `max_rounds` | After this many reviews that didn't approve, work can finish, and the agent is told the latest verdict and to report the open findings. This stops an author and reviewer who disagree from looping forever. It never skips a review of changes made after an approval |
| `ignore_kinds` | Kinds of write that don't need a new review |

To use your own reviewer, add a subagent and set `reviewer`. Its reply must end with `VERDICT: APPROVED` or `VERDICT: CHANGES REQUESTED`.

The gate is a workflow check, not a security control. An agent with write access to the state folder could forge evidence, so for a hard guarantee, use the MCP server's safety policy.

## DTD validation

A `PreToolUse` hook on `create_document` validates `.dita` and `.ditamap` files. An invalid document isn't written, and the agent is told what to fix.

You can also run it yourself:

```bash
"$DITA_PLUGIN_PYTHON" dita-plugin/scripts/validate_dita.py topic.dita map.ditamap
```

It needs lxml, which the MCP server's virtual environment has. Without it (for example, if `DITA_PLUGIN_PYTHON` isn't set and `python3` lacks lxml), validation is skipped and writes go through. Documents with a company specialization doctype are skipped, because the standard DTDs can't judge them. Edits to existing documents aren't validated this way, since `edit_document` works on fragments; Heretto's validation result covers those.

## Maintaining it

`dtd/` and `skills/dita-reference/reference/` are generated, so don't edit them by hand:

```bash
"$DITA_PLUGIN_PYTHON" dita-plugin/scripts/build_dtds.py /path/to/oasis-dita-1.3-dtds
"$DITA_PLUGIN_PYTHON" dita-plugin/scripts/generate_reference.py
```

`build_dtds.py` flattens the OASIS DTDs, because libxml2 can't load them directly: their layers of parameter entities trip its entity amplification limit. Flattening keeps libxml2's limits switched on.

The DTDs are copyright OASIS Open, from the DITA Version 1.3 OASIS Standard.

## License

MIT, like the rest of this repository. The DTDs in `dtd/` are flattened from the DITA 1.3 OASIS Standard DTDs (Copyright © OASIS Open 2015) and keep OASIS's terms.
