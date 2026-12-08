# Glossary

Short definitions of the terms in these pages. Each one links to where the term is explained.

**Access picker.** A panel in a Claude Desktop chat where you narrow where the agent works, with a level for each place. It can only narrow what the settings allow. See [The access picker](HOW-IT-WORKS.md#the-access-picker).

**Accountable person.** The person who uses the connector. They enter their own Heretto username: **Your Heretto username** in the settings page and the extension's form, or `HERETTO_USER` in a settings file. Every commit names them. See [How the agent's name appears](HOW-IT-WORKS.md#how-the-agents-name-appears).

**Agent.** The AI assistant that does the work, such as Claude in Claude Desktop or Claude Code. See [The parts](HOW-IT-WORKS.md#the-parts).

**Agent account.** An optional dedicated Heretto CCMS account for the agent (`HERETTO_AGENT_ACCOUNT`). When configured, the agent signs in with this account instead of the person's own. Its permissions in Heretto CCMS are the real limit on what the agent can do. When not configured, the agent signs in with the person's account (`HERETTO_USER`). See [Agent identity](HOW-IT-WORKS.md#agent-identity).

**Agent ID.** A short name for the agent, recorded in the `Agent` line of every commit: **Name recorded on changes** in the settings page, or `HERETTO_AGENT_ID`. See [How the agent's name appears](HOW-IT-WORKS.md#how-the-agents-name-appears).

**Allow for this unit of work.** An answer to an approval question. The agent does the action, and the MCP server does not ask about the same action on the same subject again until the unit of work finishes or is paused. See [When Claude asks you](HOW-IT-WORKS.md#when-claude-asks-you).

**Allow once.** An answer to an approval question. The agent does the action in the current tool call only. Next time, the MCP server asks again. See [When Claude asks you](HOW-IT-WORKS.md#when-claude-asks-you).

**Approval (ask).** A question that the MCP server puts to the person before the agent does an action that the settings set to **Ask first**. Only the person answers: the model never sees the question. The answers are **Allow once**, **Allow for this unit of work** and **Deny**. No answer in 5 minutes is a refusal. See [When Claude asks you](HOW-IT-WORKS.md#when-claude-asks-you) and [Asking the person](REFERENCE.md#asking-the-person-approvals).

**Audit log.** A file on your computer for each unit of work, `~/.heretto-ccms-mcp/work/<work-id>.jsonl`. It records each read, each write, each skipped document, each refusal, and each approval question with its answer. See [The work report](HOW-IT-WORKS.md#the-work-report).

**Branch copy.** The copy of a document on one branch. The same document often exists on several branches, for example a working branch and the production branch. Each copy has its own ID. See [Branches](HOW-IT-WORKS.md#branches) and [get_share_links](REFERENCE.md#get_share_links).

**Draft comment.** A DITA `<draft-comment>` element in the content. The agent adds one with `add_draft_comment` and resolves one with `resolve_draft_comment`. See [Comments](HOW-IT-WORKS.md#comments).

**Edit, ask first.** A level for other people's content at a place. The agent suggests and comments freely, and changes content directly only after the person allows it when asked. In settings files, `ask`. See [Your content and other people's](HOW-IT-WORKS.md#your-content-and-other-peoples).

**Handle.** A short name for an element, such as `e12`. `read_document` shows it on each element as `mcp:h="e12"`. The agent names the elements that it changes by their handles. If someone changes an element after the agent read it, its handle no longer works. See [Granular edits](HOW-IT-WORKS.md#granular-edits).

**Heretto CCMS.** The component content management system that keeps your content. It enforces the account's permissions, locks, each status's editing rule and the history of every change. See [Who enforces what](GOVERNANCE.md#who-enforces-what).

**Level.** How much the agent may do to other people's content in a place:

- **Read only:** it reads and changes nothing.
- **Comment:** it also adds, replies to, resolves and reopens comments.
- **Suggest:** it also proposes tracked changes.
- **Edit, ask first:** it also changes content directly, after you allow each change when asked.
- **Edit:** it also changes content directly, accepts or rejects suggestions, and changes metadata.

The level does not apply to the agent's own drafts. See [Your content and other people's](HOW-IT-WORKS.md#your-content-and-other-peoples).

**MCP server.** The program that gives the agent its Heretto CCMS tools. It runs on your computer. Before each request to Heretto CCMS, it checks the rules that your settings set. See [The parts](HOW-IT-WORKS.md#the-parts).

**Own draft.** A document that the account the agent signs in with owns (it created it) and whose status is still a draft, or that has no status. The agent edits its own drafts directly, without tracked changes or comments on its own work. A document stops being the agent's own when it leaves a draft status, or when a person takes ownership of it. See [Your content and other people's](HOW-IT-WORKS.md#your-content-and-other-peoples).

**Place.** A branch or folder where the agent may change content. Each place has a level for other people's content, and says if the agent can create content there. See [Your content and other people's](HOW-IT-WORKS.md#your-content-and-other-peoples) and [Places and levels](REFERENCE.md#places-and-levels).

**Profile.** One TOML file that defines a whole setup. A profile is a limit: other settings can only narrow it. An administrator can build one into a Claude Desktop extension for a team. See [Your own setup: profiles](SETUPS.md#your-own-setup-profiles) and [Profiles](REFERENCE.md#profiles).

**Protected status.** A status value, such as `published`, that your settings protect. The agent cannot change a document with a protected status. Set it with **Read only** under **Claude may do** in the settings page's **Statuses** table, `HERETTO_PROTECT_STATUS`, or `[protect]` in a policy file. See [Locking, work types, metadata and protection](REFERENCE.md#locking-work-types-metadata-and-protection).

**Reason.** Why the agent made a change. Every change needs one. It becomes the commit message in the document's history in Heretto CCMS. See [Commits and reasons](HOW-IT-WORKS.md#commits-and-reasons).

**Repair mode.** How the MCP server starts when it cannot fully use its settings. Claude has only the `open_settings` tool, and tells you what to fix. See [Heretto is not connected: repair mode](TROUBLESHOOTING.md#heretto-is-not-connected-repair-mode).

**Review panel comment.** A comment in the Review panel of Heretto CCMS's editor, on exact text, with replies and a status. The agent reads them with `list_comments` and adds them with `add_comment`. See [Comments](HOW-IT-WORKS.md#comments).

**Settings page.** A page in your browser where you set up the MCP server: the connection, the setup, the places with their levels, the statuses, when Claude asks, and how Claude works. It runs only on your computer. See [The settings page](HOW-IT-WORKS.md#the-settings-page).

**Setup.** A ready-made set of settings for one way of working. There are five: Researcher (the default), Reviewer, Sandbox author, Branch author and Trusted maintainer. Each is a built-in profile. See [SETUPS.md](SETUPS.md).

**Share link.** A link that opens a file or folder in Heretto CCMS, for a person: `https://{your-org}.heretto.com/share/{id}`. The agent gets them with `get_share_links`, only for places that it may read. A link opens the branch copy whose ID it has. See [get_share_links](REFERENCE.md#get_share_links).

**Status rule.** A rule for the agent in documents with one status, stricter than Heretto's own rule for that status: **Ask first**, **Suggest only**, **Comment only** or **Read only**. Set it under **Claude may do** in the settings page's **Statuses** table, or with `HERETTO_STATUS_RULES`. See [Stricter rules for the agent](HOW-IT-WORKS.md#stricter-rules-for-the-agent).

**Suggestions-only mode.** A setting in which the agent cannot change content directly. Every change is a tracked change or a comment, for a person to accept. See [Suggestions-only mode](HOW-IT-WORKS.md#suggestions-only-mode).

**Targets and scope.** The elements or attributes that one `edit_document` call says it will change (`targets`). An operation outside them is refused. For several edits with one intent, the agent declares the targets once with `declare_scope`, and passes its `scope_id` to each edit. The work report lists each scope and its reason. See [Granular edits](HOW-IT-WORKS.md#granular-edits) and [What a target covers](HOW-IT-WORKS.md#what-a-target-covers).

**Tracked change (suggestion).** A proposed change that a person accepts or rejects in Heretto CCMS's editor. Each of the agent's suggestions has a card in the Review panel. See [Direct edits and tracked changes](HOW-IT-WORKS.md#direct-edits-and-tracked-changes) and [Review panel cards](HOW-IT-WORKS.md#review-panel-cards).

**Unit of work.** A set of related changes that one person reviews, like a pull request. The agent starts it with `begin_work` and ends it with `finish_work`. Every change belongs to one, on one branch. See [Units of work](HOW-IT-WORKS.md#units-of-work).

**Work ID.** The ID of a unit of work. Every commit carries it in a `Work-Id` line, so you can find the unit of work's changes in each document's history. See [Undoing the agent's work](HOW-IT-WORKS.md#undoing-the-agents-work).

**Work report.** What `finish_work` returns: every commit and its reason, the documents changed and skipped, open reviews, scopes, the approval questions with their answers, and what reuses the changed documents. See [The work report](HOW-IT-WORKS.md#the-work-report).
