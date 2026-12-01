# Choose a setup

The agent can do only what its setup allows. This page tells you what the default setup does, and gives five setups, from the least access to the most. Each setup tells you who it is for, what the agent can do, what writers see in Heretto, and how to configure it.

If you did not install the server yet, start with the [quick start](../README.md#quick-start).

- [Which setup do I need?](#which-setup-do-i-need)
- [What the default does](#what-the-default-does)
- [1. Researcher (the default)](#1-researcher-the-default)
- [2. Reviewer](#2-reviewer)
- [3. Sandbox author](#3-sandbox-author)
- [4. Branch author](#4-branch-author)
- [5. Trusted maintainer](#5-trusted-maintainer)
- [Mix and match](#mix-and-match)
- [Your own setup: profiles](#your-own-setup-profiles)

## Which setup do I need?

| You want the agent to… | Setup | Built-in profile |
|---|---|---|
| Answer questions about your content, find out-of-date or contradictory topics, or tell you what a change would affect | [1. Researcher](#1-researcher-the-default) | `researcher` |
| Review drafts against the style guide and the facts, and propose every change for a writer to accept | [2. Reviewer](#2-reviewer) | `reviewer` |
| Try out editing, or draft new topics, in one folder only | [3. Sandbox author](#3-sandbox-author) | `sandbox` |
| Do a ticket from start to end on a working branch, which a person reviews before it is merged | [4. Branch author](#4-branch-author) | `branch` |
| Do bulk maintenance across the documentation: product renames, style sweeps, publishing, translation jobs | [5. Trusted maintainer](#5-trusted-maintainer) | `maintainer` |

| Setup | Reads | Changes | How changes show in Heretto |
|---|---|---|---|
| Researcher | Everything the account can read | Nothing | — |
| Reviewer | Everything the account can read | Suggestions and comments only | Tracked changes with Review panel cards, and comments |
| Sandbox author | Everything the account can read | One folder | Direct edits. Tracked changes when you ask, or when a status requires them |
| Branch author | Everything the account can read | One branch; published documents protected | Direct edits. Tracked changes when you ask, or when a status requires them |
| Trusted maintainer | Everything the account can read | Anywhere the account can; published documents protected | Direct edits. Tracked changes when you ask, or when a status requires them |

In all setups, Heretto's permissions for the agent's account are the outer limit. The agent cannot do more than the account can do.

## What the default does

If you set only the organization, the account and the API token, you get these defaults:

- **The agent works as its own Heretto account.** Never connect it to a person's own account. Give the account only the permissions that the setup needs. Each setup below says which. See [Agent identity](HOW-IT-WORKS.md#agent-identity).
- **The agent is read-only.** It can read everything that the account can read. It cannot change anything. The tools that change content are not in its list. This is why the agent may tell you "I can't make changes".
- **Once writing is on, edits are direct by default.** The agent does *not* use tracked changes for every change. It makes a tracked change (a suggestion) only in these cases:
  - you ask it to, for example "propose these as tracked changes";
  - the document's status in Heretto allows only suggestions (for example, if your organization sets In Review to allow only suggestions);
  - [suggestions-only mode](HOW-IT-WORKS.md#suggestions-only-mode) is on (the Reviewer setup).
- **Once writing is on, the agent can change content anywhere the account can**, unless you limit it to folders or branches.
- **The beta tools are off.** These include adding Review panel comments, pausing work, impact analysis, publishing and translation jobs. See [Beta tools](REFERENCE.md#beta-tools).
- **Branch choice.** Each unit of work changes one branch. If the agent can change more than one branch, it asks you which one.
- **Nothing is protected.** No status stops changes, unless you set protected statuses. The agent can set `status` only to `draft` or `in_review`, so it cannot approve its own work.
- **Locked documents are skipped.** If a person has a document open in Heretto's editor, the agent skips it and reports it.
- **Every change is recorded.** Each change is a commit with the agent's reason. The agent gives a report at the end of each unit of work.

To see what a session can do, ask the agent: "Which Heretto tools do you have, and where can you make changes?"

## How to configure a setup

Each setup below shows two ways to configure it:

- **Claude Desktop extension:** fields in the extension's settings form. Open **Settings**, then **Extensions**, then **Heretto CCMS**.
- **Settings file:** lines in your settings file, `~/.heretto-ccms-mcp/.env` (Claude Code, or Claude Desktop without the extension). See the [quick start](../README.md#quick-start).

The simplest way is a **built-in profile**. A profile is a file that sets all the settings of a setup at once. To use one:

- In the extension, type its name in the **Setup** field, for example `reviewer`. Case does not matter. For a setup that makes changes, also turn on **Allow changes**. (The field is a text field because Claude Desktop extension forms cannot have dropdown lists. This is a Claude Desktop limit, not a limit of this server.)
- In the settings file, set `HERETTO_PROFILE` to its name.

<img src="images/claude-desktop-setup-field.png" alt="The Setup field in the Claude Desktop extension's form, with researcher typed in" width="480">

A profile is a limit: other settings can only narrow it. Each setup also shows the separate settings, if you prefer to set them yourself. With separate settings, you can also combine features freely (see [Mix and match](#mix-and-match)).

![Nested boxes: the Heretto permissions of the agent's account contain the profile, which contains the settings file and extension form, which contain the access picker. Each layer can only narrow the one outside it, and Heretto's own rules apply inside every layer.](images/setup-limits.svg)

After a change, restart your client: in Claude Code, start a new session; in Claude Desktop, quit it completely and open it again.

---

## 1. Researcher (the default)

**Built-in profile:** `researcher`. This is also what you get without a profile.

### Who it is for

Writers, editors and documentation managers who want answers from the content, with no risk of change. For example:

- "Which topics still mention the v3 installer?"
- "Do the install guide and the release notes give the same port number?"
- "We are going to rename the *Calibrate* command. What does that affect?"
- "Which topics in the admin guide are out of date in French?"
- "Summarize the troubleshooting map for a new support engineer."

### What the agent can do

- Search, read and compare topics, maps and folders.
- Trace reuse: what a topic uses and what uses it.
- Read comments, suggestions and draft comments.
- Read Heretto's quality, content and reuse reports.
- Read translation status and translation jobs.

### What the agent can't do

Change anything. It cannot edit, comment, create, publish or start translations.

### What writers see in Heretto

Nothing changes. The agent's account appears only as a reader.

### Configuration

**The agent's Heretto account:** its own account, never a person's. Give it read permission only. Then even a wrong setting cannot change content.

**Claude Desktop extension:** set **Setup** to `researcher` (or leave it blank), and leave **Allow changes** off.

**Settings file:**

```env
HERETTO_ORG=acme
HERETTO_ACCOUNT=agent-account@example.com
HERETTO_PROFILE=researcher
```

Without the `HERETTO_PROFILE` line, you get the same, but without `analyze_impact`. Store the token in the system keychain (see the [quick start](../README.md#claude-code)), or add a `HERETTO_API_TOKEN=` line with the token.

The built-in profile ([`examples/profiles/researcher.toml`](../examples/profiles/researcher.toml)) also turns on `analyze_impact`, which only reads:

```toml
name = "Researcher"
description = "Claude reads and searches everything the account can read, and changes nothing."

[settings]
access = "read"
enable_tools = ["analyze_impact"]
```

### Moving up

- To let the agent propose changes for writers to accept, use [2. Reviewer](#2-reviewer).
- Without the profile, you can still turn on the beta tool `analyze_impact`. It shows which topics reuse, include or link to a document. It reads only. See [Mix and match](#mix-and-match).

---

## 2. Reviewer

**Built-in profile:** `reviewer`.

### Who it is for

Teams that want help with review, but want a person to accept every change. For example:

- "Review the new topics in *Release 5.2* against our style guide. Suggest fixes."
- "Check the values in the API reference against the configuration topic, and comment on any that differ."
- "Answer my replies in the Review panel on your suggestions."

### What the agent can do

It works in [suggestions-only mode](HOW-IT-WORKS.md#suggestions-only-mode):

- Propose changes as tracked changes (`edit_document` with `track_changes`, `suggest_change`).
- Add Review panel comments on exact text, reply to comments and to suggestion cards, and resolve, reopen or archive comments.
- Add DITA draft comments and set their disposition.
- Only if you turn on the experimental beta tool `add_topic_comment`: comment on a whole topic, also while someone else has it locked. The built-in profile does not turn it on. Turn it on in the settings file without the profile, or in your own profile. See [Whole-topic comments](HOW-IT-WORKS.md#whole-topic-comments-experimental).
- Everything that the Researcher can do.

### What the agent can't do

- Change content directly.
- Accept or reject suggestions.
- Create documents or folders, upload files, or change metadata.
- Publish or start translation jobs.

If you ask for one of these, the agent tells you that the setup does not allow it, and offers a suggestion or comment instead.

### What writers see in Heretto

- **Tracked changes** in the document, each with a **card in the Review panel**, in the agent's account's name. Accept, reject or reply on each card, as for a colleague's suggestion. See [Review panel cards](HOW-IT-WORKS.md#review-panel-cards).
- **Comments** in the Review panel, on the text they are about, often with a style rule ID.
- **Commits** in the document history, with the agent's reason. (A tracked change is also a commit.)
- **A work report** in the chat, which lists the open suggestions and comments.

Close a topic in Heretto's editor before you ask the agent to review it. While it is open there, the agent skips it.

### Configuration

**The agent's Heretto account:** its own account, never a person's. It needs read permission, and edit permission where it reviews: suggestions and comment anchors are written into the document. Its name is on every suggestion and comment, so writers know which ones are the agent's.

**Claude Desktop extension:**

- **Setup:** `reviewer`
- **Allow changes:** on
- **Style guide:** your house style guide, if you have one in the [right format](HOW-IT-WORKS.md#style-guide).

(Without a profile: turn on **Allow changes**, **Suggestions only** and **Turn on beta features**. The beta switch turns on all beta tools. Suggestions-only mode still refuses `resolve_suggestion`, `publish` and `create_localization_job`.)

**Settings file:**

```env
HERETTO_PROFILE=reviewer
HERETTO_AGENT_ID=claude-review
```

Or, without a profile:

```env
HERETTO_ACCESS=write
HERETTO_SUGGEST_ONLY=true
HERETTO_AGENT_ID=claude-review
HERETTO_ENABLE_TOOLS=suggest_change,add_draft_comment,resolve_draft_comment,add_comment,reply_to_comment,set_comment_status,card_suggestions,suspend_work,analyze_impact
```

The built-in profile ([`examples/profiles/reviewer.toml`](../examples/profiles/reviewer.toml)):

```toml
name = "Reviewer"
description = "Claude reviews content: it proposes every change as a suggestion (tracked change) or comment for a person to accept, and can't change content directly."

[settings]
access = "write"
suggest_only = true
enable_tools = [
  "analyze_impact",
  "suspend_work",
  "suggest_change",
  "add_comment",
  "reply_to_comment",
  "set_comment_status",
  "card_suggestions",
  "add_draft_comment",
  "resolve_draft_comment",
]
```

To limit the review to some folders, also set `HERETTO_WRITE_PATHS` (in the extension, **Advanced: hard limit on changes**), or use the [access picker](HOW-IT-WORKS.md#the-access-picker). This narrows the profile.

### Moving up

To let the agent write new topics or make direct edits, use [3. Sandbox author](#3-sandbox-author) for a trial, or [4. Branch author](#4-branch-author) for real work.

---

## 3. Sandbox author

**Built-in profile:** `sandbox`.

### Who it is for

People who want to try the agent's editing safely, or draft new content away from the real documentation. For example:

- "Draft three concept topics about the new reporting feature in the sandbox."
- "Copy the install topic into the sandbox and rewrite it as a task topic."
- A first trial for a team that has not used the agent before. See [TESTING.md](TESTING.md).

### What the agent can do

- Change content in **one folder**, or in a few folders that you choose. It can create topics, maps and folders, edit directly or with tracked changes, set metadata, and comment.
- Read everything else that the account can read.

### What the agent can't do

- Change anything outside the folder.
- Delete anything. (The server has no delete tool. Delete test files in Heretto yourself.)
- Set a status other than `draft` or `in_review`.

### What writers see in Heretto

- **Direct edits** in the sandbox topics, each with a commit and the agent's reason in the history.
- **Tracked changes with Review panel cards**, when you ask for tracked changes, or when the topic's status allows only suggestions.
- **New topics** in the folder, created as the agent's account.
- **A work report** in the chat.

### Configuration

**The agent's Heretto account:** its own account, never a person's. Give it read permission, and edit permission only in the sandbox folder.

First, create the folder in Heretto. Give the agent's account permission to edit there. Then ask the agent for the folder's path:

> Find the folder named agent-sandbox (search with search_type FOLDERS_ONLY) and tell me its repository path.

The path looks like `master/docs/documents/agent-sandbox`.

**Claude Desktop extension:**

- **Simplest (no profile):** turn on **Allow changes** and **Turn on beta features**. Then, in a chat, ask Claude to "limit where you can work". A panel opens. Choose the sandbox folder, mark it **Read and change**, and save. See [The access picker](HOW-IT-WORKS.md#the-access-picker). **Until you choose a folder, Claude can change content anywhere the account can.**
- **With the profile:** set **Setup** to `sandbox`, turn on **Allow changes**, and put the folder path in **Advanced: hard limit on changes**. The profile needs this field: without it, the server does not start. Then Claude can never change content outside the folder.

**Settings file:**

```env
HERETTO_PROFILE=sandbox
HERETTO_WRITE_PATHS=master/docs/documents/agent-sandbox
HERETTO_AGENT_ID=claude-yourname
```

Or, without a profile:

```env
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=master/docs/documents/agent-sandbox
HERETTO_AGENT_ID=claude-yourname
```

> **Always set the write path.** With `HERETTO_ACCESS=write` and no write path or write branch, the agent can change content anywhere the account can.

The built-in profile ([`examples/profiles/sandbox.toml`](../examples/profiles/sandbox.toml)). `needs` means that you must give the folder in `HERETTO_WRITE_PATHS`:

```toml
name = "Sandbox"
description = "Claude edits directly, but only in the folders you name (HERETTO_WRITE_PATHS); it reads everything the account can read."
needs = ["write_paths"]

[settings]
access = "write"
enable_tools = [
  "analyze_impact",
  "suspend_work",
  "suggest_change",
  "resolve_suggestion",
  "add_comment",
  "reply_to_comment",
  "set_comment_status",
  "card_suggestions",
  "add_draft_comment",
  "resolve_draft_comment",
]
```

To separate several folders, use commas. To let the agent upload images, set an upload folder (`HERETTO_UPLOAD_DIRS`, or **Images folder** in the extension).

### Moving up

When the trial goes well, use [4. Branch author](#4-branch-author) to let the agent work on real content, on a branch that a person reviews.

---

## 4. Branch author

**Built-in profile:** `branch`.

### Who it is for

Teams that use working branches, and want the agent to do a ticket from start to end, with a person's review before the merge. For example:

- "DOC-1432: update the docs for the new export feature on the `export-2026` branch. Update the affected tasks, add a concept topic, add it to the user guide map, and add screenshots."
- "Rename *Workspace* to *Project* in the admin guide on the release branch."

(A real trial was like the first example. The agent updated one feature's documentation on a working branch. A writer reviewed it before the merge.)

### What the agent can do

- Change content anywhere on **one branch**: edit, create documents and folders, set metadata, comment.
- Read everything else, including the production branch, to compare.
- It cannot publish or start translation jobs. The `branch` profile does not turn on those tools, and other settings cannot add them. To allow them, use the settings without a profile, or write [your own profile](#your-own-setup-profiles).

### What the agent can't do

- Change anything on other branches, including production.
- Change documents with a protected status (in the built-in profile, `published`).
- Approve its own work: it can set `status` only to `draft` or `in_review`.

### What writers see in Heretto

- **Direct edits** on the branch, each with a commit that has the agent's reason, the ticket and the branch.
- **Tracked changes with Review panel cards**, if you ask for them. Many teams want direct edits for new content and tracked changes for existing content. Say so in your request, for example: "Create new topics directly. Make changes to existing topics as tracked changes." The agent then sets `track_changes` on edits to existing topics. (Settings cannot require this for existing content only. Suggestions-only mode would also stop the agent from creating topics.)
- **Skipped documents**: if a writer has a topic open in Heretto's editor, the agent skips it and lists it in the report.
- **A work report** in the chat. It lists every commit, every changed document, the skipped documents, validation problems, and open suggestions and comments. If `analyze_impact` is on, it also lists what else uses the changed content.

### Configuration

**The agent's Heretto account:** its own account, never a person's. Give it read permission, and edit permission only on the working branch, if your Heretto roles allow that.

First, create the working branch in Heretto.

**Claude Desktop extension:**

- **Setup:** `branch`. **Allow changes:** on.
- **Advanced: branches Claude may change:** the branch, for example `export-2026`. The profile needs it: without it, the server does not start.

  <img src="images/claude-desktop-branches-field.png" alt="The Advanced: branches Claude may change field in the Claude Desktop extension's form, with branch names separated by commas" width="480">

**Settings file:**

```env
HERETTO_PROFILE=branch
HERETTO_WRITE_BRANCHES=export-2026
HERETTO_AGENT_ID=claude-doc-1432
```

Or, without a profile:

```env
HERETTO_ACCESS=write
HERETTO_WRITE_BRANCHES=export-2026
HERETTO_PROTECT_STATUS=published
HERETTO_AGENT_ID=claude-doc-1432
HERETTO_ENABLE_TOOLS=suggest_change,add_draft_comment,resolve_draft_comment,resolve_suggestion,add_comment,reply_to_comment,set_comment_status,card_suggestions,suspend_work,analyze_impact
```

To limit the agent to one folder on the branch, also set `HERETTO_WRITE_PATHS=export-2026/docs/documents/export`. When you set both, the agent can change content only in that folder, on that branch. A folder on another branch stops the server. This works with and without the profile. In Claude Desktop, you can also narrow to a folder in the [access picker](HOW-IT-WORKS.md#the-access-picker).

The built-in profile ([`examples/profiles/branch.toml`](../examples/profiles/branch.toml)). `needs` means that you must give the branch in `HERETTO_WRITE_BRANCHES`:

```toml
name = "Branch"
description = "Claude edits directly in the branch you name (HERETTO_WRITE_BRANCHES), never in documents with status published; it reads everything the account can read."
needs = ["write_branches"]

[settings]
access = "write"
protect_status = "published"
enable_tools = [
  "analyze_impact",
  "suspend_work",
  "suggest_change",
  "resolve_suggestion",
  "add_comment",
  "reply_to_comment",
  "set_comment_status",
  "card_suggestions",
  "add_draft_comment",
  "resolve_draft_comment",
]
```

**Protected statuses use stored values.** Your organization's stored value for "Published" can be different, for example `final`. `begin_work` lists the stored names of your statuses. Ask the agent: "Start a unit of work and show me the statuses."

When the agent starts the work, `begin_work` chooses the branch, because it is the only one that the agent can change.

### Moving up

For work across many branches or the whole repository, use [5. Trusted maintainer](#5-trusted-maintainer).

---

## 5. Trusted maintainer

**Built-in profile:** `maintainer`.

### Who it is for

Documentation managers and experienced teams with large, repeated maintenance work. For example:

- "The product *DataFlow* is now *StreamWorks*. Update every topic and map, and show me the impact first."
- "Apply style rule GEN-2 across the admin guide."
- "Publish the user guide PDF and tell me about any build errors."
- "Start French and German XLIFF packages for the release map."

### What the agent can do

- Change content anywhere that the account can, with guardrails:
  - documents with a protected status cannot change;
  - only allowed metadata values can be set;
  - locked documents are skipped (or waited for, if you choose);
  - each unit of work changes one branch, and every change is recorded.
- Use all the beta tools: impact analysis, pausing work, review tools, Review panel comments, translation jobs and publishing.
- Publish with the scenarios that you allow.

### What the agent can't do

- Change protected documents (in the built-in profile, `published`).
- Run publishing scenarios that you did not allow.
- Start XTM translation jobs, delete anything, or break locks.

### What writers see in Heretto

- **Many commits**, each with a reason, all with the same `Work-Id` for one unit of work. Use the ticket and the work report to review them.
- **Tracked changes with Review panel cards**, if you ask for them.
- **Publishing jobs** in the map's publishing history, and **translation jobs** with the agent's account as manager.
- **A work report** with the impact section, which lists what else uses the changed content.

### Configuration

**The agent's Heretto account:** its own account, never a person's. Give it read and edit permission where it maintains content. If it publishes or starts translation jobs, it also needs those permissions in Heretto.

**Claude Desktop extension:**

- **Setup:** `maintainer`. **Allow changes:** on.
- Put the allowed publishing scenarios in the settings file `~/.heretto-ccms-mcp/.env`, which the extension also reads: `HERETTO_PUBLISH_SCENARIOS=500009`. Without them, the publishing tools stay hidden.

**Settings file:**

```env
HERETTO_PROFILE=maintainer
HERETTO_AGENT_ID=claude-maintenance
HERETTO_PUBLISH_SCENARIOS=500009
```

Or, without a profile:

```env
HERETTO_ACCESS=write
HERETTO_PROTECT_STATUS=published
HERETTO_AGENT_ID=claude-maintenance
HERETTO_PUBLISH_SCENARIOS=500009
HERETTO_ENABLE_TOOLS=suggest_change,add_draft_comment,resolve_draft_comment,resolve_suggestion,add_comment,add_topic_comment,reply_to_comment,set_comment_status,card_suggestions,suspend_work,analyze_impact,list_publishing_scenarios,publish,get_publish_job,download_publish_output,create_localization_job
```

The built-in profile ([`examples/profiles/maintainer.toml`](../examples/profiles/maintainer.toml)). Publishing also needs `HERETTO_PUBLISH_SCENARIOS`:

```toml
name = "Maintainer"
description = "Claude edits directly anywhere the account can, except documents with status published, and can start translation jobs and publish (publishing needs HERETTO_PUBLISH_SCENARIOS)."

[settings]
access = "write"
protect_status = "published"
enable_tools = [
  "analyze_impact",
  "suspend_work",
  "suggest_change",
  "resolve_suggestion",
  "add_comment",
  "add_topic_comment",
  "reply_to_comment",
  "set_comment_status",
  "card_suggestions",
  "add_draft_comment",
  "resolve_draft_comment",
  "create_localization_job",
  "list_publishing_scenarios",
  "publish",
  "get_publish_job",
  "download_publish_output",
]
```

**Stronger guardrails with a policy file.** A policy file (without a profile), or the `[policy]` table of your own profile, can also:

- allow statuses for metadata, for example `[metadata.allowed] status = ["draft", "in_review", "ready"]`;
- protect more values, for example `[protect] status = ["approved", "published"]`;
- make the agent wait for locks during long bulk work, with a work type: `[work_types.bulk-metadata]` with `locking.when_locked = "wait"`;
- make some folders read-only, or deny some operations.

See [`examples/policy.toml`](../examples/policy.toml) and [Policy file](REFERENCE.md#policy-file).

**Work on a working branch.** For large changes, branch first, and let the agent change the branch. A person then reviews before the merge, as in the Branch author setup.

---

## Mix and match

You can add these features to any setup that allows changes:

| Switch | Setting | Extension form |
|---|---|---|
| Suggestions-only mode | `HERETTO_SUGGEST_ONLY=true` | Suggestions only |
| A house style guide | `HERETTO_STYLE_GUIDE=/path/to/style-guide.md` | Style guide |
| Image and file uploads | `HERETTO_UPLOAD_DIRS=/path/to/assets` | Images folder |
| Beta tools | `HERETTO_ENABLE_TOOLS=...` (see the [list](REFERENCE.md#beta-tools)) | Turn on beta features (all of them) |
| Publishing | `HERETTO_PUBLISH_SCENARIOS=...`, and the publishing beta tools | Settings file only |
| Translation jobs | The beta tool `create_localization_job` | Turn on beta features |
| Protected statuses | `HERETTO_PROTECT_STATUS=approved,published` | Settings file only |
| Waiting for locks | `HERETTO_WHEN_LOCKED=wait` | Settings file only |
| Read limits | `HERETTO_READ_PATHS`, `HERETTO_READ_BRANCHES` | Settings file only |

The style guide and impact analysis are also useful in the Researcher setup.

**With a profile, you can add only what narrows it.** You can add suggestions-only mode, protected statuses, read limits, a style guide, an images folder and lock waiting. You cannot turn on a beta tool that the profile does not turn on: the server does not start. For example, the `branch` profile cannot get publishing. Without a profile, or with your own profile, you can combine everything.

Every setting is in [REFERENCE.md](REFERENCE.md#all-settings).

## Your own setup: profiles

If none of the five setups fits, write your own profile. A profile is one TOML file that holds a whole setup. Then everyone who uses it gets the same setup.

### Write a profile

1. Copy the built-in profile that is nearest to what you want, from [`examples/profiles/`](../examples/profiles/).
2. Give it a new `name` and a `description` that says who it is for.
3. Change the `[settings]`. Use the setting names in lowercase, without `HERETTO_`. Do not put the account or the token in a profile.
4. If each person must give a folder or a branch, list it in `needs`, for example `needs = ["write_paths"]`.
5. For rules that the simple settings cannot express, use a `[policy]` table in the [policy file format](REFERENCE.md#policy-file) instead of the policy settings.

The format is in [Profiles](REFERENCE.md#profile-format).

Example: a review team with its own style guide:

```toml
name = "Acme reviewers"
description = "Acme review team: suggestions and comments only, with the Acme style guide."

[settings]
access = "write"
suggest_only = true
style_guide = "/Users/Shared/acme/style-guide.md"
enable_tools = [
  "suggest_change",
  "add_comment",
  "reply_to_comment",
  "set_comment_status",
  "card_suggestions",
  "add_draft_comment",
  "resolve_draft_comment",
]
```

### Test it

1. Save it as `~/.heretto-ccms-mcp/profiles/acme-reviewers.toml`.
2. In your settings file, set `HERETTO_PROFILE=acme-reviewers`. Restart the client.
3. If the server does not start, read its message (see [TROUBLESHOOTING.md](TROUBLESHOOTING.md)).
4. Ask the agent to start a unit of work and show the `connection`. It names the profile, says if suggestions-only mode is on, and says where changes are allowed.
5. Try something that the profile must refuse, and check that it is refused.

### Share it

- **A few people:** send them the file. Each person saves it in `~/.heretto-ccms-mcp/profiles/` and sets `HERETTO_PROFILE` to its name, or chooses the file in the extension's **Setup file** field.

  <img src="images/claude-desktop-setup-file.png" alt="The Setup file field in the Claude Desktop extension's form, with a profile file chosen" width="480">
- **A whole team:** build the profile into a Claude Desktop extension for your team. Then authors enter only their organization, account and token. See [DEPLOYING.md](DEPLOYING.md).

**Other settings can only narrow a profile.** A person can limit a profile further, for example to one folder. They cannot widen it: for example, they cannot turn a reviewer profile into direct editing from the extension form. A setting that contradicts the profile stops the server, with a message. See [Profiles](REFERENCE.md#profiles).
