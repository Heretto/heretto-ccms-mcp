# Testing the Heretto CCMS MCP server: a guide for writers

This guide takes you from nothing to a working setup, then through three short tasks. It's written for technical writers who know DITA and Heretto. You don't need to be a developer: you'll copy a few commands into a terminal and edit one settings file.

Plan on about an hour the first time.

## What this is

The Heretto CCMS MCP server connects an AI assistant (Claude) to Heretto. With it, Claude can:

- **find and read** topics, maps and folders;
- **trace reuse**: what links to a topic, what it pulls in, and what a change would affect;
- **change content** where you allow it: edit topics element by element, create topics, set metadata;
- **review**: propose tracked changes and leave comments, which you see as cards in Heretto's Review panel; accept, reject or reply there, and Claude can pick up your replies.

What it can't do:

- **Delete anything.** Remove test files in Heretto yourself.
- **Break locks.** If someone has a topic open in Heretto's editor, Claude skips it and tells you.
- **Write outside the folders you allow.** This guide allows one sandbox folder.
- **Approve its own work.** By default it can set status only to Draft or In Review.

Every change Claude makes is a commit in the document's history, with Claude's reason for the change. When it finishes, it gives you a report of everything it did.

> **Writing outside a sandbox.** Whether testers may let Claude write outside a sandbox folder is still being decided. Until you're told otherwise, use the sandbox setup below.

## What you need

- **A computer running macOS, Windows or Linux.**
- **Python 3.11 or later**, unless you use the Claude Desktop extension. See [Check Python](#check-python).
- **Claude Code or Claude Desktop.** Claude Desktop runs on macOS and Windows. Claude Code runs on all three.
- **A Heretto agent account and API token.** This is a separate Heretto account for Claude, not your own login, so its changes are clearly Claude's and its permissions can be kept small. Ask your Heretto administrator to create the account and to give it permission to read the content you'll test with and edit your sandbox folder. To create its API token, sign in to Heretto as that account and open `https://<organization>.heretto.com/tools/token-management/tokens.xql`: name the token (for example "Claude testing"), click **create token**, and copy it. Use one token everywhere you set up this account, and when you replace it, update every place before using any of them: 5 failed sign-ins lock the account for 30 minutes.
- **Your organization name.** It's the first part of your Heretto web address: `acme` in `acme.heretto.com`.

Your Heretto instance must be on version 2026 or later. The server checks this when it starts. If you're not sure, ask your Heretto administrator.

### Check Python

Open a terminal (macOS: **Terminal**; Windows: **PowerShell**; Linux: your terminal app) and run:

| macOS and Linux | Windows |
|---|---|
| `python3 --version` | `py --list` |

You need `Python 3.11` or later (3.12 and 3.13 are fine).

If Python is missing or older:

- **macOS:** install the latest Python from [python.org](https://www.python.org/downloads/), then open a new terminal window and check again. The `python3` that comes with Apple's developer tools is often too old.
- **Windows:** install the latest Python from [python.org](https://www.python.org/downloads/). Keep the option to install the `py` launcher.
- **Linux:** install `python3` (3.11 or later) and its `venv` module with your package manager.

## Claude Desktop: install the extension (recommended)

If you use Claude Desktop (macOS or Windows), install the extension and skip Steps 1 to 4. You don't need Python: Claude Desktop installs what the server needs.

1. **Download** `heretto-ccms-1.0.0.mcpb` from the release page of the GitHub repository.
2. **Install it:** double-click the file, or in Claude Desktop go to **Settings**, then **Extensions**, and drag the file in. Click **Install**.
3. **Fill in the settings form:**
   - **Organization**, **Account email** and **API token**: the agent account from [What you need](#what-you-need).
   - **Heretto address**: leave blank unless your address isn't `https://<organization>.heretto.com`.
   - **Allow changes**: leave off for now. Claude can then only read.
   - **Turn on beta features**: on, for the review tools and comments.
   - **Name recorded on changes**: for example `claude-yourname`.
   - Leave **Advanced: hard limit on changes** blank.
4. **Enable** the extension, then open a new chat.
5. Do [Step 2](#step-2-set-up-a-sandbox-folder-in-heretto) and [Step 5](#step-5-check-it-works-and-find-your-sandbox-path).
6. **To let Claude write in your sandbox:** turn on **Allow changes** in the extension's settings, then ask Claude in a chat to "limit where you can work". A panel opens: choose your sandbox folder. Claude can then change content only there.
7. Continue with [Step 7](#step-7-three-first-tasks).

To change a setting later, open **Settings**, then **Extensions**, then **Heretto CCMS**. To update, install the new `.mcpb` file over the old one.

## Step 1: Install the server

This step and Steps 3, 4 and 6 are for Claude Code, or for Claude Desktop without the extension. You install the server once, into its own folder.

### macOS and Linux

```bash
cd ~
git clone https://github.com/Heretto/heretto-ccms-mcp.git
cd heretto-ccms-mcp
python3 -m venv .venv
.venv/bin/pip install .
```

### Windows (PowerShell)

```powershell
cd ~
git clone https://github.com/Heretto/heretto-ccms-mcp.git
cd heretto-ccms-mcp
py -3.12 -m venv .venv
.venv\Scripts\pip install .
```

Use the version `py --list` showed, for example `py -3.13`, if you don't have 3.12.

If you don't have `git`, download the repository from GitHub as a ZIP file (**Code**, then **Download ZIP**), unzip it in your home folder, rename the folder to `heretto-ccms-mcp`, and run the commands from `cd heretto-ccms-mcp` on.

The server is now installed at:

| macOS and Linux | Windows |
|---|---|
| `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp` | `C:\Users\<you>\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe` |

You'll need this full path later. On macOS, `~` is your home folder, `/Users/<you>`.

To check the install and see the server's version:

| macOS and Linux | Windows |
|---|---|
| `.venv/bin/python -c "import heretto_ccms_mcp; print(heretto_ccms_mcp.__version__)"` | `.venv\Scripts\python -c "import heretto_ccms_mcp; print(heretto_ccms_mcp.__version__)"` |

## Step 2: Set up a sandbox folder in Heretto

Claude will only be allowed to write in this folder.

1. In Heretto, create a folder for the trial, for example `agent-sandbox`.
2. Make sure the agent account can edit in it. Your Heretto administrator may need to do this.
3. Copy two or three topics into it, and a map that uses them if you like. Use copies, not your real content.

You'll find the folder's exact path in [Step 5](#step-5-check-it-works-and-find-your-sandbox-path).

## Step 3: Create your settings file

The server reads its settings from a file, which makes changes easy. Your API token doesn't go in the file: it goes in your computer's keychain (next section), where it's encrypted.

### macOS and Linux

```bash
mkdir -p ~/.heretto-ccms-mcp
touch ~/.heretto-ccms-mcp/.env
chmod 600 ~/.heretto-ccms-mcp/.env
open -e ~/.heretto-ccms-mcp/.env     # macOS: opens it in TextEdit
```

`chmod 600` makes the file readable only by you, because it holds your token. On Linux, open the file in any text editor.

### Windows (PowerShell)

```powershell
mkdir $HOME\.heretto-ccms-mcp
notepad $HOME\.heretto-ccms-mcp\.env
```

Notepad asks whether to create the file: choose **Yes**. Make sure it's saved as `.env`, not `.env.txt`. On Windows, `chmod` doesn't apply: the file is private because it's in your user folder.

### What to put in it

Start read-only. Paste this and fill in your values:

```env
HERETTO_ORG=acme
HERETTO_ACCOUNT=agent-account@example.com
```

Save the file. Each line is `NAME=value`, with no spaces around `=` and no quotes. Lines starting with `#` are notes.

If your Heretto address isn't `https://<organization>.heretto.com`, add a line `HERETTO_BASE_URL=` with the address you sign in at, such as `https://docs.example.com`.

### Store your API token in the keychain

Run this once. It asks for the token; paste it and press Enter (nothing appears as you paste, on purpose).

| macOS and Linux | Windows |
|---|---|
| `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp store-token` | `~\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe store-token` |

It reads the organization and account from your settings file, and stores the token in the macOS Keychain, the Windows Credential Manager, or on Linux your desktop's keyring (GNOME Keyring or KWallet). Run it again to replace the token, or with `forget-token` instead to remove it.

- **macOS:** if you later see "heretto-ccms-mcp wants to use your confidential information stored in your keychain" (for example after updating Python), choose **Always Allow**.
- **Linux without a desktop** (over SSH, in a container or in WSL) usually has no keyring, and `store-token` says so. Put the token in the settings file instead, as a line `HERETTO_API_TOKEN=paste-the-token-here`. The file is readable only by you (`chmod 600` above).

Only use the setting names in this guide or the [README](../README.md#configuration). A misspelled `HERETTO_` name stops the server, on purpose, so a typo can't leave a limit switched off.

## Step 4: Connect Claude

The settings file is at:

| macOS and Linux | Windows |
|---|---|
| `/Users/<you>/.heretto-ccms-mcp/.env` (Linux: `/home/<you>/...`) | `C:\Users\<you>\.heretto-ccms-mcp\.env` |

### Claude Code

Run this once, with your own paths:

macOS and Linux:

```bash
claude mcp add --scope user heretto-ccms \
  -e HERETTO_ENV_FILE=/Users/<you>/.heretto-ccms-mcp/.env \
  -- /Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
```

Windows (one line):

```powershell
claude mcp add --scope user heretto-ccms -e HERETTO_ENV_FILE=C:\Users\<you>\.heretto-ccms-mcp\.env -- C:\Users\<you>\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe
```

`--scope user` makes it available in every folder you start Claude Code in. Then start Claude Code (`claude`) and run `/mcp`: `heretto-ccms` should show as connected.

Settings in the file take effect the next time the server starts: restart Claude Code after editing it. `claude mcp add` can't change a server that's already added; to change the command or file path, remove it first with `claude mcp remove heretto-ccms --scope user`, then add it again.

### Claude Desktop

1. Open Claude Desktop's configuration file. In Claude Desktop, go to **Settings**, then **Developer**, then **Edit Config**. The file is:
   - macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
   - Windows: `%APPDATA%\Claude\claude_desktop_config.json`
2. Add the server under `mcpServers`, with the full path to the command.

   macOS:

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

   Windows (every `\` in a path is written twice):

   ```json
   {
     "mcpServers": {
       "heretto-ccms": {
         "command": "C:\\Users\\<you>\\heretto-ccms-mcp\\.venv\\Scripts\\heretto-ccms-mcp.exe",
         "env": {
           "HERETTO_ENV_FILE": "C:\\Users\\<you>\\.heretto-ccms-mcp\\.env"
         }
       }
     }
   }
   ```

   If the file already has an `mcpServers` section, add the `"heretto-ccms": { ... }` entry inside it, with a comma between it and the entry before it. If it has other settings, keep them.
3. Quit Claude Desktop completely and open it again. Closing the window isn't enough: on macOS, choose **Quit** from the Claude menu (Cmd+Q); on Windows, quit it from the icon in the system tray.

Claude Desktop also needs a full restart after you edit the settings file.

## Step 5: Check it works and find your sandbox path

Ask Claude:

> Which Heretto tools do you have?

With the read-only settings, it should list reading tools such as `search`, `get_folder`, `read_document`, `find_in_document`, `get_inbound_links` and `get_branches`, and no tools for changing content. If it has no Heretto tools, see [Troubleshooting](#troubleshooting).

Then ask:

> List the Heretto branches. Then find the folder named agent-sandbox (search with search_type FOLDERS_ONLY) and tell me its repository path (xmldb-uri) and its UUID.

The repository path looks like `master/docs/documents/agent-sandbox`: branch, repository, `documents`, then the folders. If Claude shows the longer form `/db/organizations/acme/repositories/master/docs/documents/agent-sandbox`, that works too. Copy it exactly, including capital letters.

## Step 6: Allow writing in the sandbox

Add these lines to your settings file, with your sandbox path:

```env
# Writing, only in the sandbox folder
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=master/docs/documents/agent-sandbox

# A short name for Claude, recorded on every commit
HERETTO_AGENT_ID=claude-yourname

# Beta tools for the trial: review tools, pausing work, impact analysis
HERETTO_ENABLE_TOOLS=suggest_change,add_draft_comment,resolve_draft_comment,resolve_suggestion,add_comment,reply_to_comment,set_comment_status,suspend_work,analyze_impact
```

> **Always set `HERETTO_WRITE_PATHS`.** With `HERETTO_ACCESS=write` and no `HERETTO_WRITE_PATHS`, Claude can write anywhere the agent account can.

The complete file now looks like this:

```env
HERETTO_ORG=acme
HERETTO_ACCOUNT=agent-account@example.com
HERETTO_API_TOKEN=paste-the-token-here

# Writing, only in the sandbox folder
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=master/docs/documents/agent-sandbox

# A short name for Claude, recorded on every commit
HERETTO_AGENT_ID=claude-yourname

# Beta tools for the trial: review tools, pausing work, impact analysis
HERETTO_ENABLE_TOOLS=suggest_change,add_draft_comment,resolve_draft_comment,resolve_suggestion,add_comment,reply_to_comment,set_comment_status,suspend_work,analyze_impact
```

Optional: if you have a house style guide in the [right format](../README.md#style-guide), add `HERETTO_STYLE_GUIDE=` followed by its full path. Claude then reads the rules before writing or reviewing.

Restart Claude Code, or quit and reopen Claude Desktop. Then ask again:

> Which Heretto tools do you have?

Now the list should also include `begin_work`, `finish_work`, `edit_document`, `create_document`, `update_metadata`, `suggest_change` and `add_draft_comment`. If it doesn't, writing isn't on: check the file and restart again.

## Step 7: Three first tasks

Do these in order. Replace the names in *italics* with your own.

### Task 1: a read-only question

> In the *master* branch, find topics that mention *calibration*. List their titles, paths and status. Then tell me what links to the first one.

**What to expect:** Claude searches, reads metadata and lists inbound links. It doesn't start a unit of work, because nothing changes.

### Task 2: a small edit in the sandbox

> In the sandbox, in the topic *t-installing.dita*, fix *the typo in step 2*. Do it as a unit of work, and when you're done, show me the finish_work report.

**What to expect:** Claude calls `begin_work`. If it may change content in more than one branch, it needs to know which one this task is in: the same topic often exists on several branches, such as a working copy and the production copy. It may ask you; say the sandbox's branch. Until the task ends, it can't change anything on other branches. Then it reads the part of the topic it needs with `read_document` or `find_in_document`, makes the change with `edit_document` and a reason, and calls `finish_work`. Check the report:

| Report field | What it tells you |
|---|---|
| `branch` | The branch the task worked on |
| `commits` | Each commit and its reason |
| `documents_changed` | The documents Claude changed |
| `skipped` | Documents it skipped because they were locked, and why |
| `validation_issues` | Changes that made a document invalid or broke a link, according to Heretto |
| `open_reviews` | Suggestions and draft comments still open in the changed documents |
| `scopes` | The parts of documents Claude said it would change, and why |
| `impact` | Documents that reuse, include or link to what changed |

Then open the topic's history in Heretto. The commit message is Claude's reason, followed by lines such as `Work-Id`, `Agent` and `Accountable-User`.

Also try asking Claude to change a topic **outside** the sandbox. It should be refused with a message such as `Policy does not allow '<operation>' on <path>`, and nothing changes.

### Task 3: a review pass with tracked changes

> Review the sandbox topic *t-calibrating.dita* for clarity and DITA structure. Propose wording fixes as tracked changes, not direct edits, and comment on anything that needs my judgment. Finish the work and show me the report.

**What to expect:** Claude uses `suggest_change` or `edit_document` with `track_changes` for fixes, and `add_comment` for questions, one issue per comment. Open the topic in Heretto's editor and open the **Review panel**:

- each of Claude's suggestions has its own card ("Add:", "Delete:"), the same as a person's, so you can accept, reject or reply on it there;
- each question is a comment card on the text it's about.

The report's `open_reviews` lists them too.

Close the topic in Heretto's editor when you're done: while it's open there, Claude skips it.

### Task 4: answer review feedback

In the Review panel, reply to one of Claude's suggestion cards with a question, reject another with a reply saying why, and accept a third. Close the topic, then ask:

> I reviewed your changes to *t-calibrating.dita* in the Review panel. Address my feedback.

**What to expect:** Claude reads the cards with `list_comments` (suggestions show up with your replies), answers your question by replying on the card (`reply_to_comment`), proposes a new tracked change where you rejected one, and leaves the accepted change alone. Comments it has dealt with, it resolves; it archives a comment only when asked, as you would with **Archive** in the panel (archiving also removes the comment's highlight from the text, as the editor does).

## Rules of thumb

- **Let Claude finish its work.** Ask it to call `finish_work` before you close Claude. It releases the agent's locks and gives you the report. If you have to stop mid-task, ask it to pause the work with `suspend_work`, and pick it up later (see [Interrupted work](#claude-was-closed-in-the-middle-of-a-task)).
- **Close the topic in Heretto's editor** before asking Claude to change it. While a topic is open in the editor, Claude skips it and reports it as `being_edited`.
- **One task at a time per account.** Several Claude sessions (for example Claude Code and Claude Desktop) can share the agent account, but only one can be in the middle of a unit of work: the others are told the account is busy until it finishes.
- **The audit log** of each unit of work is at `~/.heretto-ccms-mcp/work/<work-id>.jsonl` (Windows: `C:\Users\<you>\.heretto-ccms-mcp\work\`). It records each write, each skipped document and each read during the work. The `work_id` is in the `finish_work` report.
- **Clean up yourself.** Claude can't delete anything. Delete test topics and folders in Heretto.

## Troubleshooting

### Claude has no Heretto tools, or the server shows as failed

The server stops at startup, with a message, if anything in its settings is wrong. To see the message, run the server yourself in a terminal. Close Claude first.

macOS and Linux:

```bash
HERETTO_ENV_FILE=~/.heretto-ccms-mcp/.env ~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
```

Windows (PowerShell):

```powershell
$env:HERETTO_ENV_FILE="$HOME\.heretto-ccms-mcp\.env"; & "$HOME\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe"
```

If the settings are fine, it prints `Configured for organization: ...` and waits. Press Ctrl+C to stop it. Otherwise it prints `Configuration error:` and the reason:

| Message contains | What to do |
|---|---|
| `Unknown variable(s): HERETTO_...` | A setting name is misspelled, in the file or in your environment. Check your shell profile (such as `~/.zshrc`) for a `HERETTO_` variable set for something else |
| `names unknown tool(s)` | A tool name in `HERETTO_ENABLE_TOOLS` or `HERETTO_DISABLE_TOOLS` is misspelled. The message lists the valid names |
| `is set but empty` | A setting has nothing after `=`. Remove the line, or fill it in |
| `HERETTO_ENV_FILE must name an existing file` | The path to the settings file is wrong. Use the full path |
| `Writing requires HERETTO_AGENT_ID` | Add `HERETTO_AGENT_ID` |
| `No API token` | The token isn't in the keychain for this account. Run `store-token` ([Step 3](#store-your-api-token-in-the-keychain)). If you changed `HERETTO_ACCOUNT` or `HERETTO_BASE_URL`, store it again: the keychain keeps one token per account and address |
| `There's no system keychain available here` | On Linux without a desktop: put `HERETTO_API_TOKEN` in the settings file instead |
| `Scope ...: branch ... doesn't exist` or `repository ... doesn't exist` | The path in `HERETTO_WRITE_PATHS` is wrong. Find it again ([Step 5](#step-5-check-it-works-and-find-your-sandbox-path)) |
| `HERETTO_POLICY_FILE cannot be combined with` | Use either a policy file or the simple settings, not both |
| `Heretto refused this account's credentials` (`401`) | The account name or token is wrong, or the token was replaced. The server stops contacting Heretto after the first refusal, because 5 failed sign-ins lock the account for 30 minutes, even for the right token. Fix the token (and anywhere else the same account's old token is still used, such as Claude Desktop), wait 30 minutes if the account was locked, then restart the server |
| `403` | The account isn't allowed to do this in Heretto. Ask your Heretto administrator |
| `is not supported` | Your Heretto instance is older than version 2026 |
| `Agent journal ... is corrupt` | Report it (see below). Don't delete the file: it lists changes that may still need finishing |

Settings already in your environment win over the file. If a setting seems to be ignored, check your shell profile.

**Claude Desktop** writes the server's messages to a log: `~/Library/Logs/Claude/mcp-server-heretto-ccms.log` on macOS, and in `%APPDATA%\Claude\logs` on Windows. If the log is empty, check the configuration file is valid JSON (a missing comma is the usual cause) and that you quit Claude Desktop completely.

### Claude has reading tools but can't write

The server didn't start with writing on. Check the file has `HERETTO_ACCESS=write`, then restart Claude.

### A change was refused

Refusals are normal; nothing in Heretto changed. The message says why:

| Message contains | Meaning |
|---|---|
| `Policy does not allow '...' on ...` | The document is outside the folders Claude may write in |
| `is a beta tool and isn't turned on` | Add the tool to `HERETTO_ENABLE_TOOLS` if you want it |
| `edit_document's comment operation is off` (or `resolve_comment`, `resolve_suggestion`) | Adding or resolving draft comments, or accepting suggestions, needs the matching review tool turned on |
| `is protected` | The document's status is protected from changes |
| `which in Heretto allows only suggestions` (or `only comments`, `no changes at all`) | The document's status limits editing in Heretto (for example, In Review allows only suggestions), and Claude follows the same rule. Ask for tracked changes or comments instead, or change the status first |
| `Heretto has no such status` | Claude tried to set a status your organization doesn't have; the message lists the ones it has |
| `Another Claude session on this computer is working with this Heretto account` | Another chat, Cowork or Code session is in the middle of a task with the same account. Let it finish (or ask it to pause), then try again |
| `Heretto isn't responding, so calls are paused` | Heretto didn't answer. Wait the time it says |

### A document was skipped: `blocked`

Claude reports `blocked` with a reason when it can't lock a document:

| Reason | Meaning |
|---|---|
| `being_edited` | Someone, maybe you, has the topic open in Heretto's editor. Close it and ask again |
| `locked_by_other` | Another person holds a lock on it |
| `locked_by_another_session_of_this_account` | The agent account holds a lock this session didn't take: another Claude session, another computer, or someone signed in as the agent account |

### Claude asks whether to wait or skip: `needs_decision`

The settings say to ask you when a document is locked. Answer "wait" or "skip", and Claude repeats the request with your answer.

### Claude was closed in the middle of a task

The work isn't lost. The next time the server starts, the unfinished work is paused and marked `interrupted`. Ask:

> List my Heretto work, resume the interrupted one, and finish it.

Claude calls `list_work`, then `resume_work`, which says which documents someone else changed meanwhile, and then `finish_work`.

### The DITA plugin on Windows

The plugin runs Python as `python3` unless `DITA_PLUGIN_PYTHON` is set. On Windows, set it to the server's Python, `C:\Users\<you>\heretto-ccms-mcp\.venv\Scripts\python.exe`. See the [plugin README](../dita-plugin/README.md#install).

## Reporting a problem

Open an issue at [github.com/Heretto/heretto-ccms-mcp/issues](https://github.com/Heretto/heretto-ccms-mcp/issues). Include:

- **What you asked** Claude, what you expected, and what happened.
- **Your client and its version:** Claude Code (`claude --version`) or Claude Desktop (**About Claude**), and your operating system.
- **The server's version** (see [Step 1](#step-1-install-the-server)).
- **Your settings, with the `HERETTO_API_TOKEN` line removed.**
- **The `finish_work` report,** if there was one.
- **The work's audit log,** `~/.heretto-ccms-mcp/work/<work-id>.jsonl`.
- **The server's error output:** the terminal output from [Troubleshooting](#claude-has-no-heretto-tools-or-the-server-shows-as-failed), or Claude Desktop's log.

Everyone with access to the repository can read issues. Audit logs and reports contain document IDs, paths and Claude's reasons; remove anything you can't share. Never post your token.

To report a security problem, don't open an issue: follow [`SECURITY.md`](SECURITY.md#reporting-a-problem).
