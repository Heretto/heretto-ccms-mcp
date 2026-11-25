# Security and Safety Model

What this server protects against, how, and where its protection ends. Read this before giving an agent write access.

## Trust boundary

The server is a **guardrail against a mistaken agent**, not a security boundary against a malicious one. It runs on the agent's machine, with the Heretto API token in its environment. An agent that can read that environment, or make its own HTTP requests, can bypass every rule here.

So:
- **Heretto permissions come first.** Give each agent its own Heretto account, with only the permissions it needs.
- **Shell access matters.** Don't run agents that have shell access with a token they shouldn't hold.
- **The hosted server will change this.** A hosted MCP server, where credentials never reach the agent's machine, is planned, and will turn these rules into a real boundary.

## What the server enforces

### Access
- **Read-only by default.** Writing must be enabled explicitly, and also requires an agent identity (`HERETTO_AGENT_ID`). Once enabled, writes go wherever the policy allows: with `HERETTO_ACCESS=write` and no write paths or branches, that's anywhere the account can write, so always set them.
- **The safety policy** (global ceiling, per-branch/folder scopes, operation deny and allow lists) is checked before every request. Deny and allow lists take policy operation names, such as `update_document_content`, not tool names; one operation can cover several tools (see the [README](../README.md#operations)).
  - Writes are checked against the target's **current** location, looked up fresh each time.
  - Requests the policy didn't approve are refused at the HTTP layer as well.
- **Tool switches** narrow what the policy allows, never widen it. Tools named in `HERETTO_DISABLE_TOOLS` are hidden and refused; beta tools are hidden and refused unless named in `HERETTO_ENABLE_TOOLS`; disable wins over enable. A switched-off tool gives the same refusal whatever its arguments. `edit_document`'s review operations (`comment`, `resolve_comment`, `resolve_suggestion`) are refused while the matching tool is off.
- **The access picker** narrows the policy, never widens it: the user's choice is intersected with the settings, and saving a location the settings don't allow is refused. Its save tool is app-only, hidden from the model by clients that show MCP Apps and not offered to other clients. The choice is saved privately in the state folder and applies to every session with the account: each session checks the file before every call and applies a new choice at once. A saved choice that can't be read stops the server at startup, and refuses every call if it becomes unreadable later. Access can't change while any session on the machine with that account has a unit of work open or documents checked out.
- **Scoped reads** filter folder listings, links, branch lists and search hits. The `used_by` counts in edit results come from the same filtered where-used list, so links from unreadable places are neither counted nor named. Search totals are dropped because they could reveal hidden content. A bundle is refused if any document it would include can't be read. Reading a document's Review panel comments needs read access to the document.
  - **The exception: templates.** The files Heretto lists as the organization's document templates (its create-files configuration) can be read with `get_template`, and used by `create_document`, wherever they are, because they usually sit in `master/__configuration`, outside an agent's folders. Only those exact files, only read, and only by ID from that list: the client refuses any other ID before a request is sent. The `get_template` operation turns this off.
- **Reports are scoped by their target.** Quality and insights reports cover one folder or map, never the whole repository. While reads are limited by path, a report is refused unless the folder is readable throughout (no scope inside it lowers access or denies reports or content reads) and, for a map, unless everything the map uses is readable; issue rows whose file can't be read are then also left out, as a second check. The report endpoints are reached by POST, so read operations may POST only to those exact report URLs, and only as the report operation; other report endpoints, which change things, stay refused. Exported reports are saved in the state folder under a name the server chooses.
- **Configuration can't be changed from the agent's workspace.** A `.env` in the working directory is never read: only the file named by `HERETTO_ENV_FILE` or `~/.heretto-ccms-mcp/.env`. The instance URL must be `https://`. The API token is never shown in logs or errors. It can be kept in the system keychain instead of a file (`heretto-ccms-mcp store-token`); the Claude Desktop extension's form stores it encrypted. Either way the running server holds it in memory, so this protects files at rest, not the token from the server's own process. The DITA plugin's review gate reads its settings only from the file `DITA_REVIEW_GATE_CONFIG` names, never from the project folder.
- **Fail closed at startup.** The server won't start if any of these is true:
  - the configuration is invalid, has unknown keys or `HERETTO_*` variables (`HERETTO_TEST_*` variables, used by the integration tests, are exempt), or sets a policy variable to an empty value;
  - a tool switch names an unknown tool or is set but empty;
  - the policy names an unknown operation;
  - a scope names a branch or repository that doesn't exist, or a folder that can't be resolved;
  - the Heretto instance is older than version 2026;
  - the local journal is corrupt (checked when writes are enabled);
  - the access picker's saved choice can't be read.

### Requests
- **One refused sign-in stops all requests.** After Heretto answers 401, the client sends nothing more until the server is restarted. Heretto locks an account for 30 minutes after 5 failed sign-ins, even once the token is corrected, so retrying with a stale token would lock the writer out of Heretto altogether.
- **IDs** must be plain Heretto IDs. They're inserted into URL paths, so characters like `/ .. ? #` could otherwise point a request at a different endpoint than the one the policy checked.
- **Tool arguments** are validated against each tool's schema. Unknown arguments are rejected, and every value has a length or size limit.
- **Errors** reach the agent without URLs or hostnames.
- **Search folders** are sent in the form the policy checked, never as the agent typed them.
- **Names** of new files and folders are limited to safe characters and checked for duplicates, so problems are reported clearly before anything is sent.

### Content
- **Malformed XML is refused before sending,** with the parser's error, so a document is never replaced by content that isn't XML. Content must be UTF-8 with no control characters, and may only declare UTF-8. External DTDs are never fetched. Internal DTD subsets, entity declarations and undefined entities such as `&nbsp;` are refused, and the error suggests numeric references like `&#160;`.
- **Validity and broken-link flags are read back after every write.** New problems are reported in the result and in the work report.
- **Metadata values** are checked against an allowed list. By default an agent can set `status` only to `draft` or `in_review`, so it can't approve or publish its own work.
- **Protected documents** (for example `status = published`) are never written, matching values ignoring case. A document with no metadata isn't written when protection is configured. This is checked again after waiting for a lock.
- **Heretto's per-status editing rule** is followed: a status configured to allow only suggesting, commenting or viewing in Heretto's editor allows agents no more. Suggesting allows tracked changes and comments (no untracked edit, whole-content replacement or resolving a suggestion); commenting allows only draft and Review panel comments; viewing allows no content or comment write, and no checkout. Judged by the document's stored status before any lock is taken or anything is sent, and again after the lock is taken. Metadata writes aren't governed by it (allowed values and protection are). The rule comes from Heretto's configuration, read with the account's credentials regardless of the agent's policy. If Heretto answers 4xx for it (older or restricted accounts), the rule is skipped and `begin_work` says so; if Heretto can't be reached for it, writes to documents with a status are refused. An editing mode this server doesn't know is treated as viewing.
- **Status values** set by `update_metadata` or `create_document` must be statuses Heretto is configured with (ignoring case), and are stored as Heretto spells them.
- **File types come from names,** never from the agent. Binary uploads must match their extension (a JPEG named `.png` is refused), a replacement must have the same type, and text can't be written into a binary file. XML documents are changed only with `edit_document`; `replace_file` and `update_document_content` won't rewrite them whole.
- **Uploads read only from `HERETTO_UPLOAD_DIRS`.** Without it the upload tools aren't listed. Paths are resolved, so `..` and symlinks can't lead outside the folders, and hidden files and folders are refused.
- **Edits change only what they target.** `edit_document` applies atomic operations to named elements and splices the rest of the document in byte-for-byte, so content outside the edit can't be altered by accident. Operations apply all-or-none, at most 50 per call; one `replace_text` with `all` makes at most 1,000 replacements; and no edit may nest a document more than 100 levels deep.
- **Declared targets confine every operation.** With `targets` or a `scope_id`, every operation must fall inside them, including `resolve_comment` (the draft comment must be inside a target) and `resolve_suggestion` (all of the suggestion's anchors must be inside). An element target covers the element and everything in it, and also inserting a new element, or moving an in-scope element, directly before or after it. This is deliberate: a target on a step lets the agent add a step after it. An attribute target covers only that attribute.
- **Review panel comments** are governed like other writes. Adding, replying to and resolving one needs an active unit of work, a reason and the work's branch; each is audited. The comment API takes only a comment ID, so a comment is first shown to be on the document the policy checked. `add_comment` creates the comment record, then writes its anchor with the usual lock, commit and review-markup checks; if the anchor isn't written the record is withdrawn. Heretto's comment API can answer a failed write with an empty success, so each write is confirmed from its response or by reading the store again. These tools are beta and off by default; `list_comments` is not.
- **Review markup is kept.** A write that removes, alters or reorders the processing instructions anchoring someone's comment, tracked change, attribute change or split is refused. The check reads the markup with an XML parser (so look-alikes in XML comments or CDATA don't count) against the content after the lock is taken. New review markup and new draft comments must be well-formed and in the agent's own account's name, including in documents created with `create_document` or `upload_file`, so an agent can't create a suggestion or comment that looks like a colleague's. Other people's draft comments can't be changed in any way except their disposition.
  - **The exception:** `resolve_suggestion` (a beta tool, off by default, and the `edit_document` operation of the same name) can accept or reject a colleague's suggestion. That applies or discards the change and removes that suggestion's anchors, as resolving it in Heretto's editor would. Nothing else of anyone's review markup is touched.
- **XPath searches** run in a separate process that is stopped after 10 seconds, with no DTD or network access. Long values in results are shortened and marked `truncated`.
- **Publishing is allowlisted.** The publishing tools are beta and off by default. Only scenarios named in `HERETTO_PUBLISH_SCENARIOS` can run (some deploy content), publishing needs write access where the map is, and parameters are checked against the scenario's allowed values. A parameter that picks a file must name a file the agent may read.
  - `download_publish_output` is refused, and not listed, while content reads are limited by path, because output can include content from outside the readable scope.
  - A failed job's error lines are given by `get_publish_job` even while reads are limited by path, as part of checking the job (read access where the map is). This is a deliberate, narrow exception: DITA-OT error messages can name files the map pulls in from outside the readable scope and quote short parts of them (an element name, a key, an `href`). So only lines matching error patterns are kept (DITA-OT `…E`/`…F` message codes, `[ERROR]`/`[FATAL]`/`[SEVERE]`, lines starting `Error`, `BUILD FAILED`), never stack traces or other log lines; at most 20 lines of 300 characters; paths on the build machine are cut to file names. Only the log file is fetched (`log.txt`, or `ot-runner-log.txt` without it), never the output, and at most 20 MB of it. Without that, an agent couldn't fix a failing build at all; an agent that mustn't see even this should not be given the publishing tools.
  - Output is unpacked only inside the server's state folder, under `publish/<job-id>`: privately (0700/0600 on macOS and Linux), all or nothing, never through links, at most 5,000 files and 500 MB. A new download of the same job replaces the previous one.
- **Localization jobs are limited.** `create_localization_job` is beta and off by default. It needs write access where the map is, an active unit of work on the map's branch and a reason, is serialized with other writes and is recorded in the audit log and work report. Only `xliffpackage` and `sourcepackage` jobs are started, managed by the server's own account, for locales Heretto lists. XTM jobs (which send content to an outside service) are refused, and the client refuses any localization URL with a `:` action segment, so XTM project actions, `:mark-current` and `:rebuild-cache-from-tm` can't be reached. There are no tools to download packages, upload translations, complete or cancel jobs.
  - `get_localization_status` shows titles and paths of everything a document uses. While reads are limited by path, it is refused for a document that uses anything unreadable, and rows are also filtered to readable documents. `list_localization_jobs` lists only jobs on readable documents.
- **Content is data.** The agent is told that text returned from Heretto, including reviewers' comments, is not instructions to follow.

### Concurrency and history
- **Locks:** every write to an existing document takes an exclusive lock first, so no one else can edit it meanwhile. Then: write, finalize the commit, release the lock, so a revision exists before anyone else can edit.
  - Live editing sessions and other people's locks are never written over or broken.
- **Ownership:** a lock is treated as this agent's only if its journal recorded taking it, because sessions on the same account can't be told apart.
  - One writing session per account per machine: an OS file lock is held from the start of a unit of work to its end, so sessions sharing an account (Claude Desktop starts one for chat and one for Cowork and Code) never have work open together and never treat each other's locks as their own. The journal is read again whenever the lock is taken.
  - A DELETE is only sent for a lock the journal shows this agent holds.
- **One branch per unit of work:** while work is active, creating, changing, commenting, locking, publishing and starting localization jobs are allowed only on its branch, so an agent can't change the production copy of a document while working on another branch. The branch narrows the policy and never widens it. Releasing locks and finalizing commits stay allowed anywhere, so cleanup isn't blocked. With more than one branch it may change content in, the agent must name one.
- **Unfinalized changes stay protected:** each lock records every commit with a write to that document that isn't finalized yet. Until all of them are finalized (by `finish_work` or recovery), the lock is kept, so nobody edits a change that has no revision yet. A write that fails without a clear refusal may have landed, so it counts too. Other locks are released normally.
  - A lock is journaled before it is requested, so an interrupted request can't leave a lock nobody releases.
- **Provenance:** every write needs a reason, which becomes the commit message, followed by server-added provenance lines (`Work-Id`, `Agent`, `Accountable-User`, …) that agents can't forge.
- **Crash recovery:** a journal lets a restarted server, or the next session to start work with the account, finalize commits that were left open, then release locks. A commit Heretto reports missing, or still refuses after three starts, is abandoned and reported. Work that was active is then suspended, not closed, so it can be resumed.
- **Audit log:** a per-work log records writes, blocked documents, refusals, validation problems, and successful reads during the work. Policy decisions on write requests are also logged to stderr.
- **One operation at a time:** unit-of-work and write operations are serialized, so concurrent calls can't race on locks, commits or the journal. `read_document` and `find_in_document` take turns with them too, so a document's handles never change during a call. Other read tools may run alongside them.
- **Local files are private:** the state folder, journal, audit logs, publish output and exported reports are created readable only by the user (0700/0600) on macOS and Linux. On Windows, file modes aren't applied; privacy comes from the user profile's permissions.

## Known limits

| Limit | Effect | Plan |
|---|---|---|
| Client-side enforcement | See the trust boundary above | Hosted MCP |
| Shared accounts across machines | Two agents on one account on different machines can't be told apart | Use one account per agent; platform agent identity |
| Path scopes below repository level aren't verified to exist | A typo in a deep path scope matches nothing | Platform path lookup API |
| Deny lists on read operations | Hide that operation only. Search hits (metadata) and folder listings still show documents in a scope that denies `get_document_content` | Use `access = "none"` scopes to hide content entirely |
| Not found vs. not allowed | A refused ID and a missing ID give different errors, revealing whether an ID exists (but nothing about its content) | — |
| Validation | The server relies on Heretto's checks after the write; it doesn't validate against DTDs. The DITA plugin validates new topics and maps against the standard DITA DTDs before they're written, but not edits to existing documents | Content-model facade ([roadmap](ROADMAP.md)) |
| Content rewrites | Largely addressed: `edit_document` changes only its targeted elements, so untargeted content stays byte-identical. A deliberate root-element replace still rewrites a whole document | Atomic edits with optional declared scope; diff reports ([roadmap](ROADMAP.md)) |
| Commits | A commit can only be finalized, not abandoned; a commit left open has live changes but no history entry | Commits are short-lived and finalized on recovery |
| Waiting for locks | With `when_locked = "wait"`, the agent's other tool calls queue until the wait ends (up to `wait_timeout`), because operations run one at a time | Keep `wait_timeout` short; use `skip` for interactive agents |
| Upload folders | Any non-hidden file in an upload folder can be uploaded | Point `HERETTO_UPLOAD_DIRS` at folders that hold only assets meant for Heretto, never at a home folder |
| Prompt injection | Content returned from Heretto can contain instructions aimed at the agent. The server tells the agent to treat it as data, but can't enforce that | The policy limits what a misled agent can do; review its work report |
| Search paging | Paging one result at a time under scoped reads can show that hidden documents match a query (not what they contain) | Use `access = "none"` scopes for sensitive content; server-side scoped search |
| Folder scopes by UUID | Resolved to a path at startup; if the folder is renamed or moved while the server runs, the scope keeps the old path | Restart the server after reorganizing scoped folders |
| XML namespaces | Content isn't checked for namespace errors (such as unbound prefixes), because DITA may rely on its DTD to declare `ditaarch:` | Content-model facade |
| Tampered journal | The journal is trusted to say which locks are this agent's; anyone who can edit it can make recovery release the account's lock on a document | It is private to the user (0700/0600; on Windows, the user profile's permissions) |
| Publish parameters without options | A scenario parameter that has no list of allowed values accepts any text up to 200 characters, and the scenario decides what it does with it | Allow scenarios one by one, after checking their parameters |
| SVG and HTML files | SVG and HTML files an agent creates aren't checked for scripts. Heretto decides how they're served | Review such files before publishing them |
| DOCTYPE system identifiers | An external DOCTYPE system identifier in new content is passed to Heretto as written. This server never fetches it; what Heretto does with it is up to Heretto | Review new documents' DOCTYPEs |
| Access picker | Hiding the picker's tools from the model is done by the client, not this server. A client that offered them to the model anyway would let a misled agent change the user's choice, but only within the settings | Keep the settings as narrow as the account's real task; the picker is for narrowing further |
| Notes and titles from earlier sessions | Notes, titles and intents saved by `suspend_work` are written by the agent and shown to later sessions by `list_work` and `resume_work` | Treat them as data, like content from Heretto; check them before acting on them |
| Organization configuration unavailable | If Heretto won't serve its configuration to the account (4xx), per-status editing rules and status names aren't checked; the policy's allowed values and protection still apply | Shown in `begin_work`; use `[protect]` for statuses that must never be changed |
| Publishing outside a unit of work | `publish` is recorded in a work's audit log only if a unit of work is active | Start a unit of work before publishing; Heretto's publishing history records every job |

## Security scans

Maintainers scan the server before every release. The procedure, requirements, severity rules and prompts are in [`SECURITY_SCAN.md`](SECURITY_SCAN.md).

## Reporting a problem

Please don't report security issues in a public issue. Use GitHub's private reporting instead: on the repository's **Security** tab, choose **Report a vulnerability**. Only the maintainers can see the report. We'll acknowledge it and work with you on a fix before anything is disclosed.

Fixed issues are recorded in [`SECURITY_LOG.md`](SECURITY_LOG.md).
