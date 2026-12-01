# Try it: a guide for writers

This guide lets you try the agent safely, in a sandbox folder in Heretto. It is for technical writers who know DITA and Heretto. You do not need to be a developer. Plan on about an hour the first time.

You will:

1. Install the server and connect Claude, read-only.
2. Make a sandbox folder in Heretto.
3. Let Claude change content in the sandbox only.
4. Do four short tasks: a question, an edit, a review and a reply to your feedback.

What Claude can and cannot do, and why, is in [SETUPS.md](SETUPS.md#what-the-default-does). How it works is in [HOW-IT-WORKS.md](HOW-IT-WORKS.md).

## Step 1: Install and connect, read-only

Follow the [quick start](../README.md#quick-start) in the README. It tells you how to get the agent's account and API token, and how to install for Claude Desktop (the extension) or Claude Code.

**Use an account for the agent, not your own Heretto login.** Ask your Heretto administrator for it. With your own account, Heretto cannot show which changes are yours and which are the agent's, and the agent treats your comments as its own. See [Agent identity](HOW-IT-WORKS.md#agent-identity).

Leave **Allow changes** off for now (Claude Desktop), or put only your organization and account in the settings file (Claude Code). Then ask Claude:

> Which Heretto tools do you have?

It must list reading tools, such as `search`, `get_folder`, `read_document`, `find_in_document`, `get_inbound_links` and `get_branches`, and no tools that change content. If it has no Heretto tools, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Step 2: Make a sandbox folder in Heretto

1. In Heretto, create a folder for the trial, for example `agent-sandbox`.
2. Make sure that the agent's account can edit in it. Your Heretto administrator may need to do this.
3. Copy two or three topics into it, and a map that uses them, if you like. Use copies, not your real content.

Then find the folder's path. Ask Claude:

> List the Heretto branches. Then find the folder named agent-sandbox (search with search_type FOLDERS_ONLY) and tell me its repository path (xmldb-uri) and its UUID.

The path looks like `master/docs/documents/agent-sandbox`: the branch, the repository, `documents`, then the folders. Copy it exactly, with the same capital letters.

## Step 3: Let Claude change content in the sandbox

This is the [Sandbox author](SETUPS.md#3-sandbox-author) setup.

**Claude Desktop extension:**

1. Open **Settings**, then **Extensions**, then **Heretto CCMS**. Turn on **Allow changes**. Turn on **Turn on beta features**, for the review tools and comments. Set **Name recorded on changes**, for example `claude-yourname`.
2. In a new chat, ask Claude to "limit where you can work". A panel opens. Choose your sandbox folder, mark it **Read and change**, and save.

Until you choose the folder, Claude can change content anywhere the account can. Choose the folder before you ask for changes.

**Claude Code (settings file):** add these lines to `~/.heretto-ccms-mcp/.env`, with your sandbox path, then restart Claude Code:

```env
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=master/docs/documents/agent-sandbox
HERETTO_AGENT_ID=claude-yourname
HERETTO_ENABLE_TOOLS=suggest_change,add_draft_comment,resolve_draft_comment,resolve_suggestion,add_comment,reply_to_comment,set_comment_status,card_suggestions,suspend_work,analyze_impact
```

The last line turns on the review tools, pausing and impact analysis. See [Beta tools](REFERENCE.md#beta-tools).

Optional: if you have a house style guide in the [right format](HOW-IT-WORKS.md#style-guide), add it (**Style guide** in the extension, or `HERETTO_STYLE_GUIDE=` with its full path). Claude then reads the rules before it writes or reviews.

Ask again:

> Which Heretto tools do you have, and where can you make changes?

The list must now also include `begin_work`, `finish_work`, `edit_document`, `create_document`, `update_metadata`, `suggest_change` and `add_comment`. Claude must say that it can make changes only in the sandbox.

## Step 4: Four first tasks

Do these in order. Replace the names in *italics* with your own.

### Task 1: a question

> In the *master* branch, find topics that mention *calibration*. List their titles, paths and status. Then tell me what links to the first one.

**What to expect:** Claude searches, reads metadata and lists the inbound links. It does not start a unit of work, because nothing changes.

### Task 2: a small edit in the sandbox

> In the sandbox, in the topic *t-installing.dita*, fix *the typo in step 2*. Do it as a unit of work, and when you are done, show me the finish_work report.

**What to expect:** Claude starts a unit of work (`begin_work`), reads the part of the topic it needs, makes the change (`edit_document`) with a reason, and finishes (`finish_work`). By default, the edit is direct, not a tracked change. Read the report. Its fields are explained in [The work report](HOW-IT-WORKS.md#the-work-report).

Then open the topic's history in Heretto. The commit message is Claude's reason, followed by lines such as `Work-Id`, `Agent` and `Accountable-User`.

Also ask Claude to change a topic **outside** the sandbox. Claude must refuse, with a message such as `Policy does not allow '<operation>' on <path>`. Nothing changes.

### Task 3: a review with tracked changes

> Review the sandbox topic *t-calibrating.dita* for clarity and DITA structure. Propose wording fixes as tracked changes, not direct edits, and comment on anything that needs my judgment. Finish the work and show me the report.

**What to expect:** Claude proposes fixes with tracked changes, and adds comments for questions, one issue in each comment. Open the topic in Heretto's editor and open the **Review panel**:

- each of Claude's suggestions has its own card ("Add:", "Delete:"), the same as a colleague's. You can accept, reject or reply on it;
- each question is a comment card on the text it is about.

The report's `open_reviews` lists them too.

When you are done, close the topic in Heretto's editor. While it is open there, Claude skips it.

### Task 4: answer review feedback

In the Review panel, reply to one of Claude's suggestion cards with a question. Reject a second suggestion, with a reply that says why. Accept a third. Close the topic. Then ask:

> I reviewed your changes to *t-calibrating.dita* in the Review panel. Address my feedback.

**What to expect:** Claude reads the cards and your replies (`list_comments`). It answers your question on the card (`reply_to_comment`), proposes a new tracked change where you rejected one, and does not change the accepted change. It resolves the comments that it dealt with. It archives a comment only when you ask, as with **Archive** in the panel.

## Rules of thumb

- **Let Claude finish its work.** Before you close Claude, ask it to call `finish_work`. This releases the agent's locks and gives you the report. If you must stop during a task, ask Claude to pause the work. If Claude closes during a task, see [The client closed during a task](TROUBLESHOOTING.md#the-client-closed-during-a-task).
- **Close the topic in Heretto's editor** before you ask Claude to change it.
- **One task at a time for each account.** Several Claude sessions can use the agent's account, but only one at a time can have a unit of work active.
- **The audit log** of each unit of work is at `~/.heretto-ccms-mcp/work/<work-id>.jsonl` (Windows: `C:\Users\<you>\.heretto-ccms-mcp\work\`).
- **Clean up yourself.** Claude cannot delete anything. Delete the test topics and folders in Heretto.

## Next steps

- To use the agent on real content, choose a setup in [SETUPS.md](SETUPS.md).
- If something does not work, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md). To report a problem, see [Reporting a problem](TROUBLESHOOTING.md#reporting-a-problem).
