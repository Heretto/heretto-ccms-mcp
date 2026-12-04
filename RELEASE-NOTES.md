# Heretto CCMS MCP server 1.0.0 beta 1

The Heretto CCMS MCP server lets AI agents, such as Claude, research and change content in Heretto CCMS. You decide where the agent works and what it may do. Every change is attributed to the agent and to you, recorded with its reason, and reported for review.

This is a beta for testers. Please try it on real work, and tell us what works and what doesn't (see [For beta testers](#for-beta-testers)).

## Highlights

- **Research and write in Heretto.** The agent searches, reads maps and topics, traces reuse and links, and makes changes as tracked suggestions, comments or direct edits. It follows DITA, your style guide and Heretto's own rules.
- **You choose where and how.** For each branch or folder, choose what the agent may do to other people's content: **Read only**, **Comment**, **Suggest**, **Edit, ask first** or **Edit**. Choose whether it may create new content there.
- **Claude asks you first.** For risky actions, the agent stops and the MCP server asks you: accepting someone else's suggestion, rewriting a whole document, publishing, starting a translation job, or changing another branch. In Claude Code the question appears in the app. In Claude Desktop it appears in a system dialog. Claude never sees the question and can't answer it. You choose per action: **Allow**, **Ask first** or **Deny**.
- **Your statuses, from Heretto.** The settings page reads your organization's statuses. The agent follows each status's editing rule in Heretto, and you can make it stricter for the agent, for example "In Review: suggestions only". You choose which statuses the agent may set.
- **Every change is accountable.** The agent works under its own Heretto account. Every commit names the agent, its account and you. Work is grouped in units of work, like a pull request, with a report at the end.
- **One settings page.** Set up the connection, choose a ready-made setup (from read-only Researcher to Trusted maintainer), and connect your apps. Problems are explained in plain words.
- **More apps.** Claude Desktop and Claude Code, and also Codex, Cursor, VS Code with GitHub Copilot, Gemini CLI and Windsurf.

## Install

**What you need:**

- **A Heretto account for the agent, with an API token.** Never connect the agent to your own account. Ask your Heretto administrator for an account with only the permissions the agent needs.
- **Your own Heretto username.** Every change records you as the person accountable for it.
- **The new Heretto platform** (2026 or later).

**Claude Desktop** (macOS or Windows):

1. **If you installed an earlier Heretto CCMS extension, uninstall it first:** open **Settings**, then **Extensions**, select **Heretto CCMS**, and uninstall it. Claude Desktop does not replace an extension that has the same version.
2. Download `heretto-ccms-1.0.0.mcpb` from this release. Double-click it, or drag it into **Settings**, then **Extensions**. Click **Install**.
3. Fill in the form: organization, the agent's account, its API token and your Heretto username. Enable the extension, and open a new chat.
4. Ask Claude to "open Heretto settings" to choose a setup and where Claude works.

**Claude Code and other apps:** install the MCP server with Python 3.11 or later, then open the settings page and click **Connect** next to your app. See [Install in Claude Code and other apps](README.md#install-in-claude-code-and-other-apps).

**Check that it works:** ask Claude "Which Heretto tools do you have, and where can you make changes?"

## Before you start

- **The default setup only reads.** Choose a setup, or places where Claude works, before the agent can change anything. See [SETUPS.md](docs/SETUPS.md).
- **By default, Claude asks you before it:** accepts or rejects someone else's suggestion, archives someone else's comment, rewrites a whole document, publishes, starts a translation job, or changes a document on another branch. It doesn't change content outside your places, or upload files from outside your images folder. Change any of these under **When Claude asks** in the settings page.
- **Claude's own drafts stay clean.** Documents that the agent creates are its own while they are in your first editable status (for example Draft or In Progress). It edits them directly. Once it hands them on, your rules for other people's content apply.

## Known limits

- Codex, Cursor, VS Code, Gemini CLI and Windsurf are supported but not yet tested in each app. Please tell us how they work for you.
- ChatGPT and Claude on the web can't use the MCP server yet: they need an MCP server on the internet. This is planned after 1.0.
- On Linux without `zenity` or `kdialog`, questions appear on a page in your browser instead of a dialog.
- Publishing, translation jobs and whole-topic comments are beta tools, off by default.
- Heretto's editor doesn't show Review panel cards for suggestions written through the API. The MCP server creates them itself.
- See [SECURITY.md](docs/SECURITY.md#known-limits) for the full list.

## For beta testers

Please try:

1. Install, and choose a setup in the settings page. Was anything unclear?
2. A real task: research a question, then make a small change as a suggestion.
3. Set **Rewrite a whole document** to **Ask first**, and ask Claude to rewrite a topic. Answer **Deny**: nothing changes, and Claude tells you what it didn't do.
4. In **Statuses**, make one status stricter for Claude, and check that Claude follows it.
5. If you use Codex, Cursor, VS Code or Gemini CLI, connect it from the settings page and try a question.

**Report problems** as [GitHub issues](https://github.com/Heretto/heretto-ccms-mcp/issues). Include what you asked Claude, what happened, the app you use, and the work report if there is one. Never include your API token.

## More

- [README](README.md): install and quick start
- [SETUPS.md](docs/SETUPS.md): the five setups, and choosing one
- [HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md): units of work, levels, statuses and asking you
- [CHANGELOG.md](CHANGELOG.md): everything in 1.0, setting by setting
- [SECURITY.md](docs/SECURITY.md): the threat model and the known limits
