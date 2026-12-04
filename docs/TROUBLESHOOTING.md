# Troubleshooting

Find the symptom, then read what to do.

- [Heretto is not connected: repair mode](#heretto-is-not-connected-repair-mode)
- [The agent has no Heretto tools, or the MCP server shows as failed](#the-agent-has-no-heretto-tools-or-the-mcp-server-shows-as-failed)
- [The agent can read but can't make changes](#the-agent-can-read-but-cant-make-changes)
- [A change was refused](#a-change-was-refused)
- [A document was skipped: blocked](#a-document-was-skipped-blocked)
- [The agent asks if it must wait or skip: needs_decision](#the-agent-asks-if-it-must-wait-or-skip-needs_decision)
- [A question from the MCP server appears](#a-question-from-the-mcp-server-appears)
- [The client closed during a task](#the-client-closed-during-a-task)
- [The DITA plugin on Windows](#the-dita-plugin-on-windows)
- [Reporting a problem](#reporting-a-problem)

## Heretto is not connected: repair mode

The MCP server does not run with settings that it cannot fully use. It never runs with only some of its rules. Instead it starts in **repair mode**: Claude has only the `open_settings` tool, and tells you that Heretto is not connected, and why.

**Fix the settings in the settings page.** In Claude Desktop, ask Claude to "open Heretto settings" and click **Open settings**. Save the fixed settings, and Claude uses them at once. In Claude Code, ask Claude to "open Heretto settings" and run the command that it gives you (`heretto-ccms-mcp configure`, with `--env-file` if needed). Claude uses the saved settings at its next Heretto tool call; if its list of Heretto tools does not change, start a new session. The messages below tell what each problem means.

A wrong API token is the exception: Claude does not send a token that Heretto refused again for 40 minutes, because 5 refused sign-ins lock the account for 30 minutes. Enter a new token (in Claude Desktop, in the extension's form), then restart the client.

If Heretto can't be reached when the MCP server starts (no network, or Heretto is down), that is not a settings problem: the MCP server tries again at your next request.

## The agent has no Heretto tools, or the MCP server shows as failed

If the MCP server cannot start at all, or Claude has no Heretto tools, the MCP server writes a message that tells you why.

### See the message

- **Claude Desktop:** the log is `~/Library/Logs/Claude/mcp-server-heretto-ccms.log` on macOS, and in `%APPDATA%\Claude\logs` on Windows. If there is no log, check that the configuration file is valid JSON. A missing comma is the usual cause. Also check that you quit Claude Desktop completely.
- **Claude Code:** run `/mcp` to see if `heretto-ccms` connected or failed.
- **Run the MCP server yourself** in a terminal, with the same settings. Close the client first.

  macOS and Linux:

  ```bash
  HERETTO_ENV_FILE=~/.heretto-ccms-mcp/.env ~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
  ```

  Windows (PowerShell):

  ```powershell
  $env:HERETTO_ENV_FILE="$HOME\.heretto-ccms-mcp\.env"; & "$HOME\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe"
  ```

  If the settings are correct, it shows `Configured for organization: ...` and waits. Press Ctrl+C to stop it. If not, it shows `Configuration error:`, the reason, and that it starts in repair mode.

### What the message means

| The message contains | What to do |
|---|---|
| `Unknown variable(s): HERETTO_...` | A setting name is spelled wrong, in the settings file or in your environment. Check your shell profile (such as `~/.zshrc`) for a `HERETTO_` variable that another program uses |
| `is set but empty` | A setting has nothing after `=`. Delete the line, or give a value. For `HERETTO_API_TOKEN`: if the token is in the keychain, delete the line |
| `names unknown tool(s)` | A tool name in `HERETTO_ENABLE_TOOLS` or `HERETTO_DISABLE_TOOLS` is spelled wrong. The message lists the valid names |
| `HERETTO_ENV_FILE must name an existing file` | The path to the settings file is wrong. Use the full path |
| `Writing requires HERETTO_AGENT_ID` | Add `HERETTO_AGENT_ID` (in the settings page: **Name recorded on changes**) |
| `Writing requires HERETTO_ACCOUNTABLE_USER` | Enter your own Heretto username: in Claude Desktop, in the extension's form; otherwise under **Connection** in the settings page (`HERETTO_ACCOUNTABLE_USER`) |
| `HERETTO_ACCOUNTABLE_USER is the agent's own account` | Enter your own username, not the agent's account |
| `No API token` | The token is not in the keychain for this account. Run `store-token` (see [Installing by hand](REFERENCE.md#installing-by-hand)). If you changed `HERETTO_ACCOUNT` or `HERETTO_BASE_URL`, store it again: the keychain keeps one token for each account and address |
| `There's no system keychain available here` | On Linux without a desktop: put `HERETTO_API_TOKEN` in the settings file |
| `HERETTO_POLICY_FILE cannot be combined with` | Use a policy file or the simple settings, not both |
| `Scope ...: branch ... doesn't exist` or `repository ... doesn't exist` | A path in `HERETTO_WRITE_PATHS` or the policy is wrong. Find it again (see [Finding paths and IDs](REFERENCE.md#finding-paths-and-ids)) |
| `needs HERETTO_WRITE_PATHS` or `needs HERETTO_WRITE_BRANCHES` | The profile needs the folders or the branch that Claude may change. In the settings page, add them under **Where Claude works**. In a team's extension, fill in the field in the extension's form. In the settings file, add the setting |
| `Invalid place` | A place in `HERETTO_WRITE_BRANCHES` or `HERETTO_WRITE_PATHS` has a wrong level. Write it as `place:level`, with `read`, `comment`, `suggest` or `edit`. See [Places and levels](REFERENCE.md#places-and-levels) |
| A message that names a profile | The profile cannot be found or read, or another setting contradicts it. Other settings can only narrow a profile. See [Profiles](REFERENCE.md#profiles) |
| `Heretto refused this account's credentials` (`401`) | The account or the token is wrong, or the token was replaced. After one refusal, the MCP server stops contacting Heretto and no process tries that token again for 40 minutes, because 5 failed sign-ins lock the account for 30 minutes (also for the correct token). Correct the token in every place that uses it (in Claude Desktop: the extension's form), wait 30 minutes if the account is locked, then restart |
| `403` | Heretto does not let the account do this. Ask your Heretto administrator |
| `is not supported` | Your Heretto instance is older than version 2026 |
| `Agent journal ... is corrupt` | Report it (see below). Do not delete the file: it can list changes that must be finished. Examine it, then move it to a different place |

Other settings problems that start repair mode:

- `HERETTO_BASE_URL` is not a plain `https://` address.
- A path setting is not absolute, or `HERETTO_UPLOAD_DIRS` or `HERETTO_STYLE_GUIDE` names something that does not exist.
- The policy is not valid, or names an unknown operation.
- The access picker's saved choice cannot be read. Delete `<account>.access.json` in the state folder to go back to the settings.

Settings in your environment win over the settings file. If a setting seems to have no effect, check your shell profile.

## The agent can read but can't make changes

The MCP server started read-only. This is the default.

- **Settings page:** choose a setup that allows changes, or add a place under **Where Claude works** with a level above Read only. Set **Name recorded on changes**, and save.
- **Settings file:** add `HERETTO_ACCESS=write`, `HERETTO_AGENT_ID` and `HERETTO_ACCOUNTABLE_USER`, or a profile that allows changes. See [SETUPS.md](SETUPS.md). Then restart the client. Ask "Which Heretto tools do you have?" The list must now include `begin_work`, `edit_document` and `finish_work`.

The agent may have these tools but refuse a direct edit. Then the setup or the document's status allows only suggestions. See [A change was refused](#a-change-was-refused).

## A change was refused

A refusal is a normal result. Nothing in Heretto changed. Do not ask the agent to work around it. The message says why:

| The message contains | Meaning |
|---|---|
| `Policy does not allow '...' on ...` | The document is outside the places where the agent may make changes. The message ends with the account and where changes are allowed. If that is not the setup you expect, the session has the wrong settings |
| `the settings allow only suggestions` (or `only comments`, `only reading`) `on other people's content` | The document belongs to someone else, and its place's level is lower than the change needs. Ask for tracked changes or comments, or raise the level in the settings page. See [Your content and other people's](HOW-IT-WORKS.md#your-content-and-other-peoples) |
| `it's no longer a draft` | The agent created the document, but it has been handed on (its status is not an own status), so the place's level applies |
| `New content can't be created in` | The place allows changes but not creating. Turn on **Can create** for it in the settings page, or ask the agent to create the content somewhere that allows it |
| `Suggestions-only mode is on` | The setup allows only tracked changes and comments. Ask for a suggestion or a comment instead |
| `is a beta tool and isn't turned on` | Turn the tool on (see [Beta tools](REFERENCE.md#beta-tools)), if you want it |
| `is turned off by the administrator` | `HERETTO_DISABLE_TOOLS` turns the tool off |
| `edit_document's comment operation is off` (or `resolve_comment`, `resolve_suggestion`) | Adding or resolving draft comments, or accepting suggestions, needs the matching review tool |
| `is protected` | The document has a protected status (**Read only** under **Claude may do** in the settings page) |
| `Your settings allow Claude` ... `in that status` | A status rule in your settings (**Claude may do** in the **Statuses** table) is stricter than Heretto's rule. Ask for tracked changes or comments, or change the rule |
| `Your settings don't allow this` | The action is set to **Deny** under **When Claude asks**. Set it to **Ask first** or **Allow**, if you want it |
| `The person denied this` | You answered **Deny** to the MCP server's question. The agent does not ask again in this unit of work. To try again, start a new unit of work |
| `This needs the person's approval, and they couldn't be asked` | The MCP server could not ask you (no app question, dialog or browser), or you did not answer in 5 minutes. The message names the setting that allows the action without asking. See [A question from the MCP server appears](#a-question-from-the-mcp-server-appears) |
| `Hidden files and folders can't be uploaded` | The file, or a folder in its path, starts with `.`. Move the file to the images folder |
| `which in Heretto allows only suggestions` (or `only comments`, `no changes at all`) | Your organization's settings for the document's status limit editing in Heretto (for example, if In Review allows only suggestions), and the agent follows the same rule. Ask for tracked changes or comments, or change the status first |
| `Heretto has no such status` | The agent tried to set a status that your organization does not have. The message lists the statuses it has |
| `Choose the branch this work changes` | The agent can change more than one branch. Tell it which branch |
| `Another Claude session on this computer is working with this Heretto account` | Another chat, Cowork or Code session has a unit of work active with the same account. Let it finish (or ask it to pause), then try again |
| `Heretto isn't responding, so calls are paused` | Heretto did not answer. Wait for the time in the message |

## A document was skipped: blocked

The agent reports `blocked` with a reason when it cannot lock a document:

| Reason | Meaning |
|---|---|
| `being_edited` | A person (maybe you) has the topic open in Heretto's editor. Close it there and ask again |
| `locked_by_other` | Another person holds a lock on it |
| `locked_by_another_session_of_this_account` | The agent's account holds a lock that this session did not take: another Claude session, another computer, or a person who signed in as the agent's account |

## The agent asks if it must wait or skip: needs_decision

The settings say to ask you when a document is locked, and the MCP server could not ask you itself. Answer "wait" or "skip". The agent then tries again with your answer.

## A question from the MCP server appears

Your settings say **Ask first** for something that the agent wants to do. The question comes from the MCP server, not from Claude, and only you can answer it. See [When Claude asks you](HOW-IT-WORKS.md#when-claude-asks-you).

- **In Claude Code,** the question is in the app. **In Claude Desktop,** it is a dialog on your computer. Look behind other windows if the agent seems to wait.
- **If you get no question,** and the agent says that you couldn't be asked: on Linux, install `zenity` or `kdialog`. Check that `HERETTO_ASK_WITH` is not `none`. Or allow the action without asking under **When Claude asks**.
- **If you get too many questions,** answer **Allow for this unit of work**, or set the action to **Allow** under **When Claude asks**.

## The client closed during a task

The work is not lost. When the MCP server starts again, it pauses the unfinished work and marks it `interrupted`. Ask:

> List my Heretto work, resume the interrupted one, and finish it.

The agent calls `list_work`, then `resume_work`, which tells it which documents another person changed in the meantime, and then `finish_work`.

## The DITA plugin on Windows

The plugin runs Python as `python3`, unless `DITA_PLUGIN_PYTHON` is set. On Windows, set it to the MCP server's Python, `C:\Users\<you>\heretto-ccms-mcp\.venv\Scripts\python.exe`. See the [plugin README](../dita-plugin/README.md#install).

## Reporting a problem

Open an issue at [github.com/Heretto/heretto-ccms-mcp/issues](https://github.com/Heretto/heretto-ccms-mcp/issues). Include:

- **What you asked** the agent, what you expected, and what happened.
- **Your client and its version:** Claude Code (`claude --version`) or Claude Desktop (**About Claude**), and your operating system.
- **The MCP server's version.** For the extension, see **Settings**, then **Extensions**. For an MCP server installed with Python, run `~/heretto-ccms-mcp/.venv/bin/python -c "import heretto_ccms_mcp; print(heretto_ccms_mcp.__version__)"` (Windows: `.venv\Scripts\python`).
- **Your settings, without the `HERETTO_API_TOKEN` line.**
- **The `finish_work` report,** if there is one.
- **The work's audit log,** `~/.heretto-ccms-mcp/work/<work-id>.jsonl`.
- **The MCP server's error output:** the terminal output or Claude Desktop's log (see [See the message](#see-the-message)).

Everyone with access to the repository can read issues. Audit logs and reports contain document IDs, paths and the agent's reasons. Remove what you cannot share. Never post your token.

To report a security problem, do not open an issue. Follow [SECURITY.md](SECURITY.md#reporting-a-problem).
