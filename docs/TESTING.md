# Try it: a guide for writers

This guide lets you try the agent safely, in a sandbox folder in Heretto. It is for technical writers who know DITA and Heretto. You do not need to be a developer. Plan on about an hour the first time.

You will:

1. Install the MCP server and connect Claude, read-only.
2. Make a sandbox folder in Heretto.
3. Let Claude change content in the sandbox only.
4. Do five short tasks: a question, an edit, a review, a reply to your feedback, and Claude's own draft with the levels.

What Claude can and cannot do, and why, is in [SETUPS.md](SETUPS.md#what-the-default-does). How it works is in [HOW-IT-WORKS.md](HOW-IT-WORKS.md).

## Step 1: Install and connect, read-only

Follow the [quick start](../README.md#quick-start) in the README. It tells you how to get the agent's account and API token, and how to install for Claude Desktop (the extension) or Claude Code.

**Use an account for the agent, not your own Heretto login.** Ask your Heretto administrator for it. With your own account, Heretto cannot show which changes are yours and which are the agent's, and the agent treats your comments as its own. See [Agent identity](HOW-IT-WORKS.md#agent-identity).

Do not change any other settings yet: Claude starts read-only. Then ask Claude:

> Which Heretto tools do you have?

It must list reading tools, such as `search`, `get_folder`, `read_document`, `find_in_document`, `get_inbound_links` and `get_branches`, and no tools that change content. If it has no Heretto tools, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Step 2: Make a sandbox folder in Heretto

1. In Heretto, create a folder for the trial, for example `agent-sandbox`.
2. Make sure that the agent's account can edit in it. Your Heretto administrator may need to do this.
3. Copy two or three topics into it, and a map that uses them, if you like. Use copies, not your real content.

You do not need the folder's path: the settings page finds the folder by name.

## Step 3: Let Claude change content in the sandbox

This is the [Sandbox author](SETUPS.md#3-sandbox-author) setup.

1. Open the settings page. In Claude Desktop, ask Claude to "open Heretto settings" and click **Open settings**. In Claude Code, ask Claude to "open Heretto settings" and run the command that it gives you (or run `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp configure`).
2. Under **Setup**, choose **Sandbox**.
3. Under **Where Claude works**, click **Folder**, search for `agent-sandbox`, and add it. Leave it at **Edit**, with **New content** at **Can create**.
4. Under **How Claude works**, set **Name recorded on changes**, for example `claude-yourname`.
5. Check **What Claude can do**, and click **Save settings**.

The new settings apply at Claude's next Heretto tool call. If Claude's list of Heretto tools does not change (for example, the change tools are still missing), start a new session.

**Or, with the settings file:** add these lines to `~/.heretto-ccms-mcp/.env`, with your sandbox's path, then restart Claude Code. To find the path, ask Claude: "Find the folder named agent-sandbox and tell me its repository path."

```env
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=master/docs/documents/agent-sandbox
HERETTO_AGENT_ID=claude-yourname
HERETTO_USER=you@example.com
```

The review tools (suggestions and comments), pausing and impact analysis are on whenever writing is on. See [Review tools and beta tools](REFERENCE.md#review-tools-and-beta-tools).

Optional: if you have a house style guide in the [right format](HOW-IT-WORKS.md#style-guide), add it (**Style guide** in the settings page, or `HERETTO_STYLE_GUIDE=` with its full path). Claude then reads the rules before it writes or reviews.

Ask again:

> Which Heretto tools do you have, and where can you make changes?

The list must now also include `begin_work`, `finish_work`, `edit_document`, `create_document`, `update_metadata`, `suggest_change` and `add_comment`. Claude must say that it can make changes only in the sandbox.

## Step 4: Five first tasks

Do these in order. Replace the names in *italics* with your own.

### Task 1: a question

> In the *master* branch, find topics that mention *calibration*. List their titles, paths and status. Then tell me what links to the first one.

**What to expect:** Claude searches, reads metadata and lists the inbound links. It does not start a unit of work, because nothing changes.

### Task 2: a small edit in the sandbox

> In the sandbox, in the topic *t-installing.dita*, fix *the typo in step 2*. Do it as a unit of work, and when you are done, show me the finish_work report.

**What to expect:** Claude starts a unit of work (`begin_work`), reads the part of the topic it needs, makes the change (`edit_document`) with a reason, and finishes (`finish_work`). By default, the edit is direct, not a tracked change. Read the report. Its fields are explained in [The work report](HOW-IT-WORKS.md#the-work-report).

Then open the topic's history in Heretto. The commit message is Claude's reason, followed by lines such as `Work-Id`, `Agent` and `User` (or `Account`, if Claude uses your own account).

Also ask Claude to change a topic **outside** the sandbox. Claude must refuse, with a message such as `Policy does not allow '<operation>' on <path>`. Nothing changes.

Then ask for a change that needs your approval:

> In the sandbox, rewrite the whole of *t-installing.dita* as a shorter topic.

**What to expect:** before the rewrite, the MCP server asks you. In Claude Code, the question appears in the app. In Claude Desktop, a dialog opens on your computer. Click **Deny**. Claude tells you that it did not rewrite the topic, and does not ask again in this unit of work. The work report lists the question and your answer under `approvals`. See [When Claude asks you](HOW-IT-WORKS.md#when-claude-asks-you).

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

### Task 5: Claude's own draft, and the levels

This task shows how Claude treats its own drafts and other people's content. See [Your content and other people's](HOW-IT-WORKS.md#your-content-and-other-peoples). Before you change a level, ask Claude to finish any open work.

1. In the settings page, under **Where Claude works**, set the sandbox's level to **Suggest**. Keep **New content** at **Can create**. Click **Save settings**.
2. Ask:

   > In the sandbox, create a concept topic *t-agent-draft.dita* about *calibration intervals*. Then fix *one sentence* in it. Then, in *t-installing.dita*, *shorten the first paragraph*. Finish the work and show me the report.

   **What to expect:** the new topic is Claude's own draft: its account created it, and it is still a draft. Claude edits it directly, with no tracked changes or comments. *t-installing.dita* is not Claude's, so its change is a tracked change, with a card in the Review panel. If Claude tries a direct edit there, the MCP server refuses it with a message such as `<path> is owned by <owner>. Where it is, the settings allow only suggestions (tracked changes) and comments on other people's content, so this isn't allowed. Propose it as tracked changes`.
3. Set the sandbox's level to **Comment**, and save. Ask Claude to change another of your sandbox topics.

   **What to expect:** Claude does not edit the topic, directly or with tracked changes. If it tries, the MCP server refuses, with a message such as `... the settings allow only comments on other people's content, so this isn't allowed. Leave a comment (add_comment or add_draft_comment) instead`. Claude can add a comment instead.
4. Set the level to **Read only**, and save. Ask again.

   **What to expect:** Claude neither edits nor comments on your topics. If it tries, the MCP server refuses, with a message such as `... the settings allow only reading on other people's content`. Claude tells you what it would change instead. At every level, Claude can still edit *t-agent-draft.dita* directly while it is a draft.

When you are done, set the sandbox back to **Edit**.

## Rules of thumb

- **Let Claude finish its work.** Before you close Claude, ask it to call `finish_work`. This releases the agent's locks and gives you the report. If you must stop during a task, ask Claude to pause the work. If Claude closes during a task, see [The client closed during a task](TROUBLESHOOTING.md#the-client-closed-during-a-task).
- **Close the topic in Heretto's editor** before you ask Claude to change it.
- **One task at a time for each account.** Several Claude sessions can use the agent's account, but only one at a time can have a unit of work active.
- **The audit log** of each unit of work is at `~/.heretto-ccms-mcp/work/<work-id>.jsonl` (Windows: `C:\Users\<you>\.heretto-ccms-mcp\work\`).
- **Clean up yourself.** Claude cannot delete anything. Delete the test topics and folders in Heretto.

## Next steps

- To use the agent on real content, choose a setup in [SETUPS.md](SETUPS.md).
- If something does not work, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md). To report a problem, see [Reporting a problem](TROUBLESHOOTING.md#reporting-a-problem).
