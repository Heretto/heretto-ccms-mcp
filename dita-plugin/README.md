# Heretto DITA plugin for Claude Code

This plugin makes Claude a stronger DITA author and reviewer in Heretto CCMS. It works through the [Heretto CCMS MCP server](../README.md), and adds what the server's tools can't do alone: DITA knowledge, an independent review, and checks that run whether or not the agent remembers them.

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

You need Claude Code, and Python with the MCP server installed:

```bash
pip install /path/to/heretto-ccms-mcp
```

Create an env file with your server settings, as described in the [main README](../README.md), and set up your shell:

```bash
export HERETTO_ENV_FILE=/path/to/agent.env
export HERETTO_MCP_PYTHON=/path/to/python   # if the server isn't on python3's path
```

Then start Claude Code with the plugin:

```bash
claude --plugin-dir /path/to/heretto-ccms-mcp/dita-plugin
```

The plugin starts its own copy of the MCP server, and its tools are named `mcp__plugin_heretto-dita_heretto-ccms__<tool>`. The server allows one process per account on a machine, so if you've also registered `heretto-ccms` yourself, remove it or give the plugin a different account. Otherwise the second copy won't start.

## Using it

Ask for DITA work, and Claude loads the skills it needs:

> Extract the warning repeated in the three tasks into a reuse warehouse.

Before it finishes, Claude runs the `dita-reviewer` subagent. If the subagent requests changes, Claude fixes them and asks for another review.

## The review gate

When an agent calls `finish_work`, the gate checks the unit of work's audit log. It blocks the call if content changed after the last review, or if the last review didn't approve.

- **What counts as a review:** the configured subagent finishing, recorded by a `SubagentStop` hook. It records on stop because subagents run in the background, so a hook on the Agent tool would fire when the review starts.
- **What counts as approval:** the subagent's reply having `VERDICT: APPROVED` as its last verdict line. A reply with no verdict isn't an approval.
- **What counts as a change:** any write except draft comments and metadata.
- **Where evidence goes:** `HERETTO_STATE_DIR/review-gate/<work-id>.jsonl`.
- **When it can't tell:** if it can't read the logs, it lets the work finish. `finish_work` releases the agent's locks, so a broken gate must not strand them.

### Configuration

Put settings in `.claude/heretto-dita.json` in your project, or point `HERETTO_REVIEW_GATE_CONFIG` at a file. Anything you leave out keeps its default.

```json
{
  "enabled": true,
  "reviewer": "heretto-dita:dita-reviewer",
  "require_approval": true,
  "max_rounds": 3,
  "ignore_kinds": ["draft_comment", "metadata"]
}
```

| Setting | Meaning |
|---|---|
| `enabled` | Set to `false` to turn the gate off |
| `reviewer` | The subagent that counts as a review, as `plugin:agent`, or `agent` for your own |
| `require_approval` | If `false`, any completed review opens the gate, whatever its verdict |
| `max_rounds` | After this many reviews without approval, work can finish, and the agent is told to report the open findings. This stops an author and reviewer who disagree from looping forever |
| `ignore_kinds` | Kinds of write that don't need a new review |

To use your own reviewer, add a subagent and set `reviewer`. Its reply must end with `VERDICT: APPROVED` or `VERDICT: CHANGES REQUESTED`.

The gate is a workflow check, not a security control. An agent with write access to the state folder could forge evidence, so for a hard guarantee, use the server's safety policy.

## DTD validation

A `PreToolUse` hook on `create_document` validates `.dita` and `.ditamap` files. An invalid document isn't written, and the agent is told what to fix.

You can also run it yourself:

```bash
python dita-plugin/scripts/validate_dita.py topic.dita map.ditamap
```

It needs lxml. Without it, validation is skipped and writes go through. Documents with a company specialization doctype are skipped, because the standard DTDs can't judge them. Edits to existing documents aren't validated this way, since `edit_document` works on fragments; Heretto's validation result covers those.

## Maintaining it

`dtd/` and `skills/dita-reference/reference/` are generated, so don't edit them by hand:

```bash
python dita-plugin/scripts/build_dtds.py /path/to/oasis-dita-1.3-dtds
python dita-plugin/scripts/generate_reference.py
```

`build_dtds.py` flattens the OASIS DTDs, because libxml2 can't load them directly: their layers of parameter entities trip its entity amplification limit. Flattening keeps libxml2's limits switched on.

The DTDs are copyright OASIS Open, from the DITA Version 1.3 OASIS Standard.
