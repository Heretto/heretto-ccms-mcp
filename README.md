# Heretto CCMS MCP Server

A Model Context Protocol (MCP) server that provides tools for interacting with Heretto CCMS (Component Content Management System) via its REST API.

New here? [`docs/QUICKSTART.md`](docs/QUICKSTART.md) is a one-page overview and setup guide. Testing this release as a writer? Follow [`docs/TESTING.md`](docs/TESTING.md), a step-by-step guide that needs no developer help.

## Features

This MCP server provides comprehensive access to Heretto CCMS functionality. Tools marked *beta* are off until an administrator turns them on; see [Turning tools on and off](#turning-tools-on-and-off). Write tools are listed only when the [safety policy](#safety-policy) allows writing.

### Units of Work
- **begin_work** / **finish_work** - Start a unit of work (like a pull request being assembled) and finish it with a report for the reviewer
- **current_work** - Commits, changed documents, skipped documents and locks so far
- **suspend_work** *(beta, off by default)* - Pause unfinished work with a note, releasing its locks
- **list_work** / **resume_work** - List paused and interrupted work, and pick it up again
- **begin_change** / **commit_change** - Group edits that must land in one commit
- **checkout_document** / **release_document** - Lock a document for editing and get its content

### Document Operations
- **get_document** - Get document metadata and information
- **get_document_content** - Retrieve raw content (images come back as images the agent can see); for XML, use read_document
- **read_document** - Read an XML document (or one element) with a handle on every element; large documents come back as an outline
- **find_in_document** - Find elements by XPath or text, with their handles
- **create_document** - Create new text documents (DITA, XML, SVG, Markdown, text) with metadata, from content or from one of the organization's templates
- **list_templates** / **get_template** - The templates Heretto offers for new documents, and a template's XML with its placeholders
- **edit_document** - Change an XML document with atomic operations on elements by handle (insert, replace, remove, move, rename; text and attribute edits; and review actions), tracked or direct, all or none. Everything not targeted stays byte-for-byte unchanged
- **declare_scope** - Optional: reserve a change scope across several edit_document calls (one call takes `targets` inline instead)
- **update_document_content** - Replace a non-XML text file whole (XML documents use edit_document)
- **upload_file** / **replace_file** - Upload images, PDFs and other files from a local upload folder (see [Files](#files))
- **update_metadata** - Update document metadata
- **get_document_bundle** - Download document with all dependencies as ZIP
- **get_style_rules** - The house style guide's rules for a topic type, element or rule ID (when `HERETTO_STYLE_GUIDE` is set)
- **list_reviews** - Comments, tracked changes (insertions, deletions, moves, splits, attribute changes) and draft comments: type, author, time and the text they cover
- **suggest_change** *(beta, off by default)* - Shortcut for a small tracked text change (a single tracked replace_text); like every suggestion the agent makes, it comes with its Review panel card (`cards` in the result)
- **resolve_suggestion** *(beta, off by default)* - Accept or reject one tracked change by id; its Review panel card, if it has one, is set to accepted or rejected as the editor does (`cards_closed` in the result)
- **add_draft_comment** / **resolve_draft_comment** *(beta, off by default)* - Leave a DITA draft comment after exact text, and set a draft comment's disposition

- **list_comments** - A document's Review panel threads: comments (text, replies, status, status history and the text each is about) and suggestions with the replies people left on them
- **add_comment** *(beta, off by default)* - Add a Review panel comment, attached to exact text (not inside a suggestion: reply to the suggestion instead)
- **reply_to_comment** / **set_comment_status** *(beta, off by default)* - Answer a Review panel comment or comment on a suggestion, or resolve, reopen or archive a comment as the Review panel does
- **card_suggestions** *(beta, off by default)* - Give the agent's own older suggestions in a document (made before suggestions came with cards) their Review panel cards

Review actions are also `edit_document` operations (`comment`, `resolve_comment`, `resolve_suggestion`), so one call can change content and review it together. Each of those operations is available only when the matching tool is on: `comment` with `add_draft_comment`, `resolve_comment` with `resolve_draft_comment`, `resolve_suggestion` with `resolve_suggestion`. So with the default settings, agents can't add or resolve draft comments or accept or reject suggestions. Proposing changes with `edit_document`'s `track_changes` is always available.

### Folder Operations
- **get_folder** - List folder contents
- **create_folder** - Create new folders

### Lock Management
- **get_lock** - Check lock status (locking is handled by the unit-of-work tools)

### Link Analysis
- **get_dependencies** - Find resources this document depends on
- **get_inbound_links** - Find resources that link to this document (where used)
- **analyze_impact** *(beta, off by default)* - What else a change affects: documents that reuse the content, maps that include it, cross-references, and links to elements that no longer exist

### Reports
- **get_quality_report** / **export_quality_report** - Heretto's quality report for a folder or map, as a page of issues or a local CSV file
- **get_content_overview** - Counts of a folder's or map's files, folders, words and content types
- **get_insights_report** - Heretto's content and reuse reports for a folder or map, as rows

### Localization
- **list_locales** - The locales Heretto can translate into
- **get_localization_status** - What needs retranslating: for a map or topic, each locale's status and which documents it uses are current, out of date, untranslated or invalid
- **list_localization_jobs** - Localization jobs, newest first, optionally only those covering one document or with one status
- **create_localization_job** *(beta, off by default)* - Start an XLIFF or source package job on a map, managed by the agent's account

### Version Control
- **get_branches** - List all branches
- **get_releases** - Get releases for a resource

### Publishing
- **list_publishing_scenarios** / **publish** / **get_publish_job** / **download_publish_output** *(beta, off by default)* - Publish a map with an allowed scenario, wait for it (a failed job comes with the error lines from its log), and download the output (also needs `HERETTO_PUBLISH_SCENARIOS`)

### Search
- **search** - Keyword, metadata and date search in one branch, repository or folder

## Requirements

- **macOS, Windows or Linux.** The tests run on all three.
- **Python 3.11 or later.** Check with `python3 --version` (on Windows, `py --list`). If it's older or missing, install the latest Python from [python.org](https://www.python.org/downloads/) (on Linux, from your package manager), then open a new terminal and check again. On macOS, the `python3` that comes with Apple's developer tools is often too old.
- **A Heretto instance on version 2026 or later.** The server checks the version at startup and won't run against older instances. Ask your Heretto administrator if you're not sure.
- **A Heretto account for the agent, with an API token.** See [Getting your API token](#getting-your-api-token).
- **An MCP client,** such as Claude Code or Claude Desktop.

The server installs its own dependencies: `mcp` 1.30 or later, `lxml` 6.1 or later, `pydantic` 2.4 or later, and a few others (see `pyproject.toml`).

## Installation

1. Get the repository:
```bash
git clone https://github.com/Heretto/heretto-ccms-mcp.git
cd heretto-ccms-mcp
```
Without `git`, download the ZIP from GitHub (**Code**, then **Download ZIP**) and unzip it.

2. Install it in a virtual environment.

macOS and Linux:
```bash
python3 -m venv .venv
.venv/bin/pip install .
```
This installs the command at `.venv/bin/heretto-ccms-mcp`.

Windows (PowerShell):
```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install .
```
This installs the command at `.venv\Scripts\heretto-ccms-mcp.exe`. Use the Python version you have, for example `py -3.13`; `py --list` shows them.

MCP clients usually can't find the command by name, so configure them with its **full path**, such as `/Users/you/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp`.

3. Create an env file for the settings:

macOS and Linux:
```bash
mkdir -p ~/.heretto-ccms-mcp
cp .env.example ~/.heretto-ccms-mcp/.env
chmod 600 ~/.heretto-ccms-mcp/.env
# Edit it: fill in your values, and delete the lines you don't need
```

Windows (PowerShell):
```powershell
mkdir $HOME\.heretto-ccms-mcp
copy .env.example $HOME\.heretto-ccms-mcp\.env
notepad $HOME\.heretto-ccms-mcp\.env
```
On Windows, file permissions aren't changed: the file is private because it's in your user profile.

## Configuration

Settings come from environment variables, plus an env file if there is one: the file named by `HERETTO_ENV_FILE`, otherwise `~/.heretto-ccms-mcp/.env`. Environment variables win over the env file. A `.env` in the directory the server starts in is **not** read, so a file in an agent's workspace can't change the configuration.

The server stops at startup if a `HERETTO_*` variable or env-file key is unknown, so a misspelling can't leave a limit unapplied. This includes a stray `HERETTO_*` variable exported in your shell profile for something else. (`HERETTO_TEST_*` variables, used by the integration tests, are ignored.)

```env
# Required
HERETTO_ORG=acme
HERETTO_ACCOUNT=agent-account@example.com
# The token: here, or (better) in the system keychain; see below
HERETTO_API_TOKEN=your-api-token
```

- `HERETTO_ORG` is your organization's name: the first part of your Heretto web address, `acme` in `acme.heretto.com`.
- `HERETTO_ACCOUNT` is the agent's Heretto account, and `HERETTO_API_TOKEN` its token. If `HERETTO_API_TOKEN` isn't set, the token is read from the system keychain ([Keeping the token in the system keychain](#keeping-the-token-in-the-system-keychain)).

Optional settings:

| Setting | Effect | Default |
|---|---|---|
| `HERETTO_BASE_URL` | The instance's address, if it isn't `https://{HERETTO_ORG}.heretto.com`. Must be `https://` with nothing after the host | From `HERETTO_ORG` |
| `HERETTO_AGENT_ID` | A short name for the agent, recorded on every commit. Required for writing | None |
| `HERETTO_STATE_DIR` | Where the server keeps its journal and audit logs | `~/.heretto-ccms-mcp` |
| `HERETTO_UPLOAD_DIRS` | Folders `upload_file` may read (see [Files](#files)) | None: no uploads |
| `HERETTO_STYLE_GUIDE` | A Markdown style guide for `get_style_rules` (see [Style Guide](#style-guide)) | None |
| `HERETTO_PUBLISH_SCENARIOS` | Publishing scenario IDs agents may run (see [Publishing](#publishing)) | None: no publishing |
| `HERETTO_ENABLE_TOOLS` | Beta tools to turn on (see below) | None |
| `HERETTO_DISABLE_TOOLS` | Tools to turn off (see below) | None |
| `TIMEOUT` | HTTP timeout, in seconds | 30 |

Plus the safety policy settings in [Safety Policy](#safety-policy).

Include only the settings you need, with real values. Several are checked at startup: folders and files must exist and be given as absolute paths, tool names must be real, and a setting with nothing after `=` stops the server. So don't copy example lines with placeholder paths.

### Turning tools on and off

`HERETTO_DISABLE_TOOLS` takes tool names, such as `edit_document` or `publish`, separated by commas. A turned-off tool isn't listed, and a call to it is refused with the same answer whatever its arguments. Beta tools are off until they're named in `HERETTO_ENABLE_TOOLS`. A tool named in both stays off.

Neither switch can give an agent anything the [safety policy](#safety-policy) refuses: enabling `analyze_impact` on a read-only server gives read access only, and enabling a write tool doesn't allow writing.

The server stops at startup if either setting names a tool that doesn't exist, or is set but empty, so a typo can't leave a tool on that was meant to be off. The error lists the valid names.

These tools are in beta and off by default:

| Tools | Notes |
|---|---|
| `suggest_change`, `add_draft_comment`, `resolve_draft_comment`, `resolve_suggestion` | Review tools. While each is off, the matching `edit_document` operation is off too (`comment`, `resolve_comment`, `resolve_suggestion`). `edit_document` with `track_changes` works either way. |
| `add_comment`, `reply_to_comment`, `set_comment_status`, `card_suggestions` | Review panel comments. `list_comments` is on by default. Turning `add_comment` off with `HERETTO_DISABLE_TOOLS` also stops suggestions getting Review panel cards (see [Review panel cards](#review-panel-cards-for-suggestions)); leaving it off as a beta tool doesn't. |
| `suspend_work` | Pausing work. `list_work` and `resume_work` are on by default: work that a restart interrupted is suspended and can always be resumed and finished. |
| `analyze_impact` | While it's off, the `finish_work` report has no `impact` section. |
| `list_publishing_scenarios`, `publish`, `get_publish_job`, `download_publish_output` | Also need `HERETTO_PUBLISH_SCENARIOS`. |
| `create_localization_job` | Starting translation jobs. The localization read tools are on by default. |

To turn them all on:

```env
HERETTO_ENABLE_TOOLS=suggest_change,add_draft_comment,resolve_draft_comment,resolve_suggestion,add_comment,reply_to_comment,set_comment_status,card_suggestions,suspend_work,analyze_impact,list_publishing_scenarios,publish,get_publish_job,download_publish_output,create_localization_job
```

To turn off a single tool everywhere, use `HERETTO_DISABLE_TOOLS`. `HERETTO_DENY_OPERATIONS` works on policy operations, which can cover several tools (see [Operations](#operations)).

### Getting your API token

The agent needs its own Heretto account, not a person's login, with only the permissions it needs. Your Heretto administrator creates the account and gives it permissions.

To create the token, sign in to Heretto as that account and open `https://<organization>.heretto.com/tools/token-management/tokens.xql` (or your own Heretto address followed by `/tools/token-management/tokens.xql`). Give the token a name that says where it's used, such as "Claude Desktop", click **create token**, and copy it straight away. An account can have several named tokens, so give each place its own. With single sign-on, a token is the only way to use the API; without it, a token is still strongly recommended over the password.

Set `HERETTO_ACCOUNT` to the account the token belongs to and `HERETTO_API_TOKEN` to the token, or store the token in the system keychain.

> **Avoid locking the account.** Heretto locks an account for 30 minutes after 5 failed sign-ins, even once the token is corrected. When you replace a token, update every place that uses it (settings files, the keychain, the Claude Desktop extension) before using any of them, so an old token doesn't keep failing. The server stops contacting Heretto after the first refusal to help avoid this.

#### Keeping the token in the system keychain

So that no settings file or MCP configuration holds the token in plain text, store it in the system keychain and leave `HERETTO_API_TOKEN` unset:

```bash
heretto-ccms-mcp store-token    # asks for the token, without showing it
heretto-ccms-mcp forget-token   # removes it
```

`store-token` takes the organization, account and address from your settings (or asks for them) and stores the token for that account on that Heretto instance. When `HERETTO_API_TOKEN` isn't set, the server reads it from there at startup. A token in `HERETTO_API_TOKEN` always wins, and `store-token` warns if one is still set.

| System | Where it's stored |
|---|---|
| macOS | the login Keychain, readable without a prompt only by the Python that stored it; run `store-token` with the same installation the server uses |
| Windows | the Credential Manager, protected by your Windows login |
| Linux with a desktop | the Secret Service: GNOME Keyring or KWallet, unlocked when you log in |
| Linux without a desktop (SSH, containers, WSL) | usually nowhere: there's no keyring, and the server says so. Use `HERETTO_API_TOKEN` in a settings file that only you can read (`chmod 600`) |

The Claude Desktop extension doesn't need this: Claude Desktop encrypts the token from its settings form itself.

This keeps the token out of files; it doesn't hide it from the server's own process, which needs it. The trust boundary below still applies.

## Safety Policy

The server enforces a safety policy on every API call. **By default it is read-only**: write tools are hidden and refused. A refused call returns an error naming the rule that blocked it, such as `Policy does not allow '<operation>' on <path>`, and nothing is changed in Heretto. (Checking a scoped write may first read the target's location.)

> **Warning: limit where the agent can write.** With `HERETTO_ACCESS=write` and no `HERETTO_WRITE_PATHS` or `HERETTO_WRITE_BRANCHES`, the agent can write **anywhere the agent account can**. Always set a write path, such as a sandbox folder, unless you mean that.

> See [`docs/SECURITY.md`](docs/SECURITY.md) for the full safety model and its known limits.
>
> **Trust boundary.** The policy is a guardrail against a *mistaken* agent, not a security boundary against a *malicious* one. It runs on the agent's machine, next to the API token. An agent that can read the server's environment, or run its own HTTP requests, can bypass it. Grant the account itself only the permissions it needs in Heretto, and don't give agents with shell access a token they shouldn't have. A hosted MCP server, with credentials that never reach the agent's machine, is planned.

Policy decisions on write requests are logged to stderr, for example `policy DENY add_lock main/docs/documents/a.dita`. Reads aren't logged there. The server refuses to start if the policy is invalid, a variable is unknown, or a policy variable is set but empty, so a typo or an unset substitution can't silently widen access.

### Paths

Scopes are repository paths in the form `{branch}/{repository}/documents/...`. The longer form `/db/organizations/{org}/repositories/{branch}/...` is accepted too. A policy file can instead name a folder by its UUID. Paths match on whole segments, and case matters: `docs/sandbox` covers `docs/sandbox/a.dita` but not `docs/sandbox-old`.

### Finding paths and IDs

A folder's repository path and UUID aren't shown in an obvious place in Heretto, so ask the agent. Connect it read-only first (the default), then ask, for example:

> List the Heretto branches. Then find the folder named agent-sandbox (search with search_type FOLDERS_ONLY) and tell me its repository path (xmldb-uri) and UUID.

`search` with `search_type` set to `FOLDERS_ONLY` finds folders by name in a branch; `get_folder` and `get_document` return a folder's or document's repository path as `xmldb-uri`. Copy the path exactly.

A branch or repository name that doesn't exist stops the server at startup. A path below the repository that doesn't exist isn't detected: it just matches nothing. So check the path before relying on it.

### Simple setup: environment variables

| Variable | Effect |
|---|---|
| `HERETTO_ACCESS` | `read` (default), `write`, or `none` |
| `HERETTO_WRITE_PATHS` / `HERETTO_WRITE_BRANCHES` | Writes allowed only here. **If unset with `HERETTO_ACCESS=write`, writes are allowed anywhere** the account can write. |
| `HERETTO_READ_PATHS` / `HERETTO_READ_BRANCHES` | If set, only these (and the write paths) can be read. With `HERETTO_ACCESS=write`, a write path or branch is then required |
| `HERETTO_DENY_OPERATIONS` | Policy operations to disable everywhere (see [Operations](#operations)) |
| `HERETTO_WHEN_LOCKED` | What a write does when someone else holds an **exclusive** lock: `skip` (default), `ask` or `wait`. Documents open in Heretto's editor (collaborative locks) are always skipped, unless a policy file sets `[locking] when_collaborative` |
| `HERETTO_PROTECT_STATUS` | Documents with one of these `status` values are never changed, e.g. `approved,published` |

Values are comma-separated. For example, to allow writes only in two sandbox folders:

```env
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=dev/docs/documents/sandbox,dev/docs/documents/sandbox-2
HERETTO_DENY_OPERATIONS=create_folder
```

### Operations

The policy works on **operations**, not tool names. Deny and allow lists (`HERETTO_DENY_OPERATIONS`, and `[operations]` and `operations.deny` in a policy file) take these names. An unknown name stops the server, and the error lists the valid ones.

| Operation | Tools it covers |
|---|---|
| `get_document` | `get_document`, and every write to an existing document |
| `get_document_content` | `get_document_content`, `read_document`, `find_in_document`, `list_reviews` |
| `get_document_bundle`, `get_folder`, `get_dependencies`, `get_releases`, `get_branches`, `search` | The tool of the same name |
| `get_lock` | `get_lock`, and every write to an existing document |
| `get_inbound_links` | `get_inbound_links`, `analyze_impact` |
| `create_document` | `create_document`, `upload_file` |
| `create_folder` | `create_folder` |
| `update_document_content` | `edit_document`, `declare_scope`, `update_document_content`, `replace_file`, the review tools `suggest_change`, `add_draft_comment`, `resolve_draft_comment`, `resolve_suggestion`, and archiving a comment with `set_comment_status` (which removes its anchor) |
| `update_metadata` | `update_metadata` |
| `get_comments` | `list_comments` (which also reads the content, needing `get_document_content`), and the checks behind `reply_to_comment` and `set_comment_status` |
| `add_comment` | `add_comment` (its anchor also needs `update_document_content`); the Review panel card each new suggestion gets (without it, suggestions are still made, with no card and a `cards_note`); updating the text of the agent's own cards; `card_suggestions`; and `reply_to_comment` when it gives the agent's own suggestion its card (which also rewrites the suggestion's markers) |
| `add_comment_reply` / `set_comment_status` | `reply_to_comment` / `set_comment_status`; `set_comment_status` also for the Review panel card that `resolve_suggestion` closes, and for archiving the agent's own card when an edit removes its suggestion |
| `delete_comment` | No tool: withdraws a comment whose anchor couldn't be written |
| `get_quality_report` | `get_quality_report`, `export_quality_report`, `get_content_overview`, `get_insights_report` |
| `add_lock` / `remove_lock` | `checkout_document` / `release_document`, and every write to an existing document |
| `open_commit` | `begin_work`, `current_work`, `finish_work`, `suspend_work`, `list_work`, `resume_work`, `begin_change`, `commit_change`, and every write |
| `finalize_commit` | Every write |
| `list_publishing_scenarios`, `publish`, `get_publish_job`, `download_publish_output` | The tool of the same name |
| `list_locales`, `get_localization_status`, `list_localization_jobs`, `create_localization_job` | The tool of the same name |
| `get_configuration` | `list_templates` (the server reads statuses and templates for its own rules whatever the policy says) |
| `get_template` | `get_template`, and `create_document` with a template. Reads only the files Heretto lists as templates, wherever they are |
| `get_published_document` | No tool yet |

So denying `update_document_content` turns off `edit_document` and all the review tools. Don't deny `get_document`, `get_lock`, `add_lock`, `remove_lock`, `open_commit` or `finalize_commit` on a server that should write, and include them in an `allow` list: writes need them. To turn off one tool, use [`HERETTO_DISABLE_TOOLS`](#turning-tools-on-and-off) instead.

### Full control: policy file

Set `HERETTO_POLICY_FILE=/path/to/policy.toml`. It can't be combined with the variables above: setting both stops the server. See [`examples/policy.toml`](examples/policy.toml) for an annotated example.

```toml
version = 1
access = "write"          # global ceiling: none | read | write
default_access = "read"   # level for anything no scope matches

[operations]
deny = ["create_folder"]  # or allow = [...] as an allowlist

[[scope]]
path = "dev/docs/documents/sandbox"   # or folder = "<uuid>", or branch = "dev"
access = "write"

[[scope]]
path = "dev/docs/documents/sandbox/published"
access = "read"
operations.deny = ["get_document_bundle"]
```

**How a request is decided:**
1. Global `operations` lists apply first.
2. For the target's path, the most specific (longest) matching scope sets the access level. Paths no scope matches get `default_access`.
3. Nothing exceeds the global `access` ceiling.
4. Operation `deny` lists from every matching scope accumulate.

**When reads are scoped** (`default_access` or a scope below `read`):
- Folder listings, dependencies, inbound links and branches omit anything outside the scope.
- Search runs only in readable folders. Hits outside the scope are removed, and totals and facets are dropped because they could reveal hidden content.
- A bundle is refused if any of its dependencies is outside the scope.

### Locks, work types and metadata rules

These go in the same policy file (see [`examples/policy.toml`](examples/policy.toml)). The simple variables `HERETTO_WHEN_LOCKED` and `HERETTO_PROTECT_STATUS` cover the common cases.

| Section | Purpose |
|---|---|
| `[locking]` | `hold`: release each lock after its change (`"change"`, default) or at `finish_work` (`"work"`). `when_locked` (someone else's exclusive lock) / `when_collaborative` (the document is open in Heretto's editor): `"skip"` (default: record it and carry on), `"ask"` (the agent asks its user) or `"wait"` (up to `wait_timeout` seconds). |
| `[work_types.<name>]` | Work types the agent can choose in `begin_work(kind=...)`, each with a `description` and its own `locking` overrides. Only listed types exist. Agents see each type and its description in `begin_work`'s `kind` argument, so describe when to use it. An unknown type is refused, with the list of configured types. |
| `[metadata.allowed]` | Allowed **stored** values per field; anything else is rejected with the list. Replaces the built-in default for the fields listed. `["*"]` allows anything. |
| `[protect]` | Documents whose metadata has one of these values are never changed, e.g. `status = ["approved", "published"]`. Matched ignoring case and surrounding spaces. If Heretto returns no metadata for a document, it isn't changed. |

Breaking someone else's lock isn't possible through this server.

By default agents may set `status` only to `draft` or `in_review`, so they can't approve or publish their own work. These are the values stored on the document, which can differ from the labels people see. Status values vary between organizations, so set `[metadata.allowed]` to match yours. Field names are matched case-insensitively, and status values too, as Heretto compares them. `begin_work` warns about an allowed status Heretto doesn't have.

### Following Heretto's statuses and templates

The server reads the organization's own configuration from Heretto (the statuses, content types and templates its editor uses) when it first needs it, keeps it while it runs, and loads it again at each `begin_work`:

- **Each status's editing rule is followed.** Heretto can limit what a person may do in a document with a given status: suggest only, comment only, or only view. Agents get the same limit, judged by the document's stored status before anything is locked or sent, and again after the lock is taken:

  | Status allows | Agents may | Refused |
  |---|---|---|
  | full editing (no rule) | everything the policy allows | — |
  | suggesting | `edit_document` with `track_changes`, `suggest_change`, draft comments and Review panel comments | untracked edits, `update_document_content`, `replace_file`, `resolve_suggestion` (accepting or rejecting applies an edit) |
  | commenting | draft comments (`add_draft_comment`, `resolve_draft_comment`, `edit_document`'s comment operations) and Review panel comments, including replies on suggestions and resolving or archiving comments (archiving removes a comment's anchor, as the Review panel's Archive all does in this mode) | any edit, tracked or not |
  | viewing | nothing | every content or comment write, `checkout_document` and `declare_scope` |

  `update_metadata` isn't governed by this rule: statuses are governed by `[metadata.allowed]` and `[protect]`, which still apply. A document whose status Heretto doesn't configure (such as an old `approved`) has no rule. `begin_work` lists each status with its rule (`editing`) and whether the agent may set it.
- **Only configured statuses can be set.** A `status` given to `update_metadata` or `create_document` must be one of Heretto's, matched ignoring case, and is stored as Heretto spells it. Others are refused with the list. Search filters are unaffected.
- **Templates.** `list_templates` and `get_template` show the templates Heretto offers for new documents, and `create_document` can create from one: the server fills the placeholders Heretto would (`[RANDOM]`, `[RANDOM_UUID]`, `[FILE_UUID]`, `[CURRENT_USERNAME]`, the title from the file name, dates) and the agent gives values for the rest, such as the author's first and last name or the organization's own tags, in `template_values` (`get_template` lists them under `for_you_to_fill`). A template with any left unfilled is refused, naming them. Templates usually live outside the folders an agent may read (in `master/__configuration`), so the template files Heretto lists, and only those, can be read wherever they are.
- **If the configuration can't be read** (Heretto answers 403 or 404, as older or restricted accounts may), these checks are skipped, and `begin_work` says so in `configuration`. If Heretto can't be reached for it, a write to a document with a status is refused rather than made unchecked.

### Choosing where Claude works: the access picker

In Claude Desktop (and other clients that show [MCP Apps](https://modelcontextprotocol.io/docs/extensions/apps)), a user can narrow the policy themselves. Ask Claude something like "limit where you can work" and it opens a picker in the conversation, listing the branches and repositories the settings allow, with a search for folders by name. The user chooses locations, marks each **Read** or **Read and change**, chooses whether Claude may still read everything else, and saves.

- **It only narrows.** The settings above are the ceiling; the choice is intersected with them. A choice can't grant anything the settings don't, and the picker refuses locations outside them.
- **The model can't save a choice.** The picker's own tools (`access_find_folders`, `access_save`) are marked app-only, so clients that show MCP Apps hide them from the model. Clients that don't show MCP Apps aren't offered them at all.
- **It lasts.** The choice is saved in the state folder (`<account-key>.access.json`) and applied at every start, after recovering any interrupted work. "Allow everything my settings allow" removes it. A saved file that can't be read stops the server instead of being ignored; delete it to go back to the settings.
- **Not mid-work.** Access can't change while a unit of work is open or documents are checked out: finish or pause the work first, so its documents can be released.

In clients without MCP Apps, such as Claude Code, `choose_access` describes the current access, and the settings are the only way to change it.

## How Agents Make Changes

Writes happen inside a **unit of work**, which the server records and attributes. Until Heretto has a native work id, commits are the record.

1. **`begin_work`** starts the unit of work and returns the rules in force.
2. **Every write needs a `reason`.** It becomes the commit message, followed by provenance lines:
   ```
   Clarify install prerequisites after v4.2 dependency change

   Work-Id: 7f3c…
   Work: Update install docs
   Agent: docs-bot
   Client: claude-code/2.1.0
   Accountable-User: docs-bot@acme.com
   Ticket: DOC-1432
   ```
3. **Each write is its own commit,** finalized immediately. Writes are live in Heretto as soon as they're sent, but only appear in history once their commit is finalized, so commits are never left open. `begin_change` / `commit_change` group edits that must land together: inside a group, each write (including an `edit_document` call) joins the group's commit. A group idle for 5 minutes, or with 50 writes, is committed automatically at the next call.
4. **Locks.** Before writing an existing document the server takes an exclusive lock, so no one else can edit it meanwhile. The order is lock → write → finalize the commit → release, so the revision exists before anyone else can edit.
   - If someone else holds the lock, or the document is open in Heretto's editor (a collaborative lock), the write returns `blocked` or `needs_decision`. This is a normal result, not an error.
   - `blocked` gives a `reason`: `being_edited` (open in Heretto's editor), `locked_by_other` (someone else's lock), or `locked_by_another_session_of_this_account` (the agent's account holds a lock this server didn't take: another session, another machine, or a person signed in as the agent). Its `action` is `skipped`, or `timed_out` after waiting.
   - `needs_decision` means the policy says to ask. The agent asks its user, then repeats the call with `if_locked` set to `wait` or `skip`.
   - The lock is re-checked before every write.
5. **`finish_work`** commits anything open, releases every lock and returns a report for the reviewer:
   - `commits`, `documents_changed`, `folders_created`;
   - `skipped`: documents skipped because they were locked, with the reason;
   - `validation_issues`: writes that made a document invalid or introduced broken links;
   - `open_reviews`: suggestions and draft comments still open in the changed documents (`open_reviews_unchecked` lists documents that couldn't be checked);
   - `scopes`: the targets the agent declared, with its reasons;
   - `impact`: what links to the changed documents (see [analyze_impact](#analyze_impact)), unless `analyze_impact` is turned off;
   - `commits_abandoned`, if a restart had to abandon commits (see [Agent Identity and Local State](#agent-identity-and-local-state)).

**Pausing.** To switch to something else first, **`suspend_work`** *(beta)* commits anything open, releases the work's locks and keeps a note. **`list_work`** shows paused work, and **`resume_work`** makes it active again. Its result lists `changed_while_paused`: documents the work changed that someone else changed since. This compares each document's content checksum with the one recorded right after the work's last write to it, so metadata-only changes aren't detected. Documents it couldn't read are listed in `unavailable`. Locks are taken again on the next write. At most 20 units of work can be suspended; `suspend_work` refuses beyond that.

**Interrupted work.** If the server stops with work active (for example, the user quits their AI client mid-task), the next start finalizes or abandons its open commits, then suspends the work and marks it `interrupted`, recording which commits were finalized or abandoned. Find it with `list_work`, then `resume_work` and `finish_work` it. If 20 units are already suspended, the oldest is dropped to make room; its audit log is kept.

### Safeguards

The server checks these before anything reaches Heretto:

- **XML content** must be well-formed UTF-8, without control characters or a non-UTF-8 encoding declaration. External DTDs are never fetched, and entity declarations are refused.
- **File and folder names** may use letters, digits, spaces and `. _ - ( ) [ ]`, and must not already exist in the folder.
- **IDs** must be plain Heretto IDs, so they can't redirect a request to another endpoint.
- **Reasons** can't contain lines that look like the provenance lines. Titles, tickets and the client name must be single lines.
- **Tool arguments** are checked against each tool's schema: unknown arguments are rejected, and every value has a length or size limit.
- **Search** returns at most 100 results per page. Content and bundles over 5 MB aren't returned in a tool result.
- **Scopes** naming a branch or repository that doesn't exist stop startup, so a typo can't leave a restriction unapplied.
- **Edits** are limited: at most 50 operations per `edit_document` call, at most 1,000 replacements for one `replace_text` with `all`, and no edit may nest a document more than 100 levels deep.
- **XPath searches** in `find_in_document` run in a separate process that is stopped after 10 seconds, so an expensive expression can't stall the server. Long values in the result are shortened, and `truncated` says so.

**Declared targets confine every operation.** When `edit_document` is given `targets` (or a `scope_id` from `declare_scope`), every operation must fall inside them, including review operations: `resolve_comment` needs the draft comment inside a target, and `resolve_suggestion` needs **all** of the suggestion's anchors inside. An element target covers the element and everything in it. It also covers inserting a new element directly before or after it, and moving an element that's in scope to directly before or after it. This is deliberate: a target on a step lets the agent add a step after it. An attribute target covers only that attribute.

**Comments and suggestions are kept.** Heretto anchors each comment and tracked change in the content with `<?ezd-review-start ...?>` / `<?ezd-review-end ...?>` processing instructions, and records tracked attribute changes and element splits with `<?ezd-review-change ...?>`. A write that would remove, alter or reorder any of them is refused, naming whose comment or suggestion would be lost, so an agent's edit can't silently drop a reviewer's work. The check reads the markup with an XML parser, so look-alikes inside XML comments or CDATA don't count, and it uses the content as it is after the lock is taken.

- New review markup and new draft comments must be in the agent's own account's name, including in documents created with `create_document` or `upload_file`. So an agent can't create a suggestion or comment that looks like a colleague's.
- Other people's draft comments can't be changed in any way except their disposition (`resolve_comment`, `resolve_draft_comment`).
- The one exception: `resolve_suggestion` can accept or reject a colleague's suggestion, which removes that suggestion's anchors. It's a beta tool, off by default.

Because `edit_document` changes only what its operations target, these protections mostly hold by construction rather than by rejecting rewrites.

After every write, the server reads back Heretto's validity and broken-link flags. A write that makes a document invalid, or introduces broken links, is reported in the result and in the `finish_work` report under `validation_issues`.

## Files

Agents create documents with `create_document`. They change existing XML documents (topics, maps) with `edit_document`, never by rewriting them. Other text files (Markdown, CSS, plain text) are replaced whole with `update_document_content`. Images, PDFs and videos are uploaded from the local disk with `upload_file` and `replace_file`, which read only from the folders in `HERETTO_UPLOAD_DIRS`:

```env
HERETTO_UPLOAD_DIRS=/Users/me/docs-assets,/Users/me/screenshots
```

- **Off by default.** Without `HERETTO_UPLOAD_DIRS` the upload tools aren't listed, so an agent can't send arbitrary local files to Heretto.
- **Inside the folders only.** Paths must be absolute. `..` and symlinks can't lead outside the folders, and hidden files and folders (such as `.env` or `.git`) are refused. Files are limited to 50 MB.
- **Types come from names.** The extension sets the type, never the agent, and binary files must match it: a JPEG named `.png` is refused. Supported binary types are PNG, JPEG, GIF, WebP, PDF and MP4. `replace_file` only takes a file of the same type.
- **Uploads are writes,** with the same policy checks, locks, commits and reasons as any other write. Denying `create_document` also denies `upload_file`, and denying `update_document_content` denies `replace_file`.
- **Stored with their real type,** as files uploaded in Heretto are. The REST API stores every image, PDF and video as `application/octet-stream`, so `upload_file` sends the file through the web app's upload route (`/ezdnxtgen/database-upload`), which stores `image/png`, `application/pdf` and so on, and then records the content in the write's commit with its reason. `replace_file` corrects a file stored as `application/octet-stream` the same way, replacing it in place (same document ID). Both results give the `stored_type` Heretto reports, and a `warning` if it is still not the file's type. That happens when a name has characters other than letters, digits, `.`, `_` and `-` (the web upload would rename the file, so it goes over REST), or when the exact bytes are already stored in Heretto as `application/octet-stream`: Heretto keeps each distinct content once, with the type it was first stored with. Re-saving or re-exporting the file gives it new bytes.

Reference an uploaded image from a topic by its path, as with any other file, for example `<image href="images/panel.png"/>`.

## Style Guide

Set `HERETTO_STYLE_GUIDE` to a Markdown style guide, and agents can ask for the rules that apply to what they're writing with `get_style_rules`, for example `about: "task"`, `"shortdesc, image"` or a rule ID such as `"TASK-CMD"`. The server tells agents to read the relevant rules before writing or reviewing, and reviewers cite rule IDs in their draft comments.

The guide's format:

- It's a Markdown file of at most 512 KB, given by absolute path.
- Each `##` section has an `Applies to:` line listing topic types and elements, separated by commas (`all` for every topic).
- Each rule is a list item that starts with its ID in bold brackets, like `- **[TASK-CMD]** Each cmd is one imperative sentence.` IDs use uppercase letters and digits, with at least one hyphen, such as `TASK-CMD` or `GEN-2`.

See [`examples/style-guide.md`](examples/style-guide.md), whose rules can all be checked by a program. The file is read on each request, so edits take effect at once. The tool only reads that file; it never contacts Heretto.

## Publishing

Publishing tools are in beta: they're off until named in `HERETTO_ENABLE_TOOLS`, and also need `HERETTO_PUBLISH_SCENARIOS`.

Agents can publish a map and check the result: `list_publishing_scenarios`, `publish`, `get_publish_job` (with `wait_seconds` to wait for the job) and `download_publish_output`, which unpacks the output (for example the PDF and DITA-OT logs) under `HERETTO_STATE_DIR/publish/<job-id>/` and lists any errors from the logs in `log_problems`. Warnings are in `log_warnings`, with the total in `log_warning_count`: a job can succeed with a broken layout, such as text overflowing a table.

When a job fails, `get_publish_job` says why without a download: `errors` lists up to 20 distinct error lines from its DITA-OT log (DITA-OT messages such as `[DOTX008E]`, `[ERROR]` lines and `BUILD FAILED`; stack traces are left out), each at most 300 characters, with the build machine's paths cut to file names. A job that failed before DITA-OT ran (usually a wrong scenario or parameter) has no log, and `errors_note` says so. `errors_note` also says when the log couldn't be read or is over 20 MB; the job's status is returned either way.

- **Off by default.** Only the scenario IDs in `HERETTO_PUBLISH_SCENARIOS` can be run, and the tools aren't listed without it. Some scenarios deploy content (for example to a help site), so allow them one by one; a DITA-OT PDF scenario is a safe start.
- **Policy:** publishing needs write access where the map is; checking jobs and downloading output need read access there.
- **Parameters** are checked against the scenario's own list and allowed values before the job starts. A parameter that picks a file must name a file the agent may read. A parameter without a list of allowed values accepts any text up to 200 characters.
- **Downloading output is refused, and not listed, while reads are limited by path** (`HERETTO_READ_PATHS`, or a policy file that limits reads), because output can include content from outside the readable scope. A failed job's `errors` are still given, since they are only capped error lines (see [SECURITY.md](docs/SECURITY.md)).
- **Output is unpacked privately:** the folders and files are readable only by you on macOS and Linux (0700/0600). On Windows, privacy comes from your user profile's permissions. At most 5,000 files and 500 MB are unpacked, and downloading a job again replaces its folder.
- **Audit:** `publish` is recorded in the work's audit log only while a unit of work is active.

## Localization

Agents can see what needs translating, and (beta) send a map for translation.

- **`get_localization_status`** answers "what needs retranslating after this change?". For a map or topic, each locale lists the documents it uses in four groups: `current`, `out_of_date` (changed since they were translated), `untranslated` and `invalid` (Heretto has a record of a translation but not the translated document). Heretto compares each document's checksum with the one its translation was made from, so the answer is up to date as soon as a change is saved. Without `locale`, it covers the locales the document has translations in; name a locale to see what a first translation would need.
- **Policy:** the read tools need read access; `get_localization_status` on a document needs read access there, and while reads are limited by path it is refused for a document that uses anything outside them. `list_localization_jobs` lists only jobs on documents the agent may read.
- **`create_localization_job`** *(beta)* needs write access where the map is, an active unit of work on the map's branch, and a reason; it is recorded in the work's audit log and its `finish_work` report. Only `xliffpackage` and `sourcepackage` jobs can be started, managed by the server's account, and the locales must be ones `list_locales` shows. XTM jobs, which send content to an outside translation service, are never started, and the server can't reach XTM project actions. Downloading packages and uploading translations are left to people in Heretto.

## Agent Identity and Local State

Writing requires `HERETTO_AGENT_ID`, a short name for the agent that is recorded on every commit: letters, digits and `. _ @ -`, up to 64 characters.

**Use one Heretto account per agent.** The server can't tell two sessions on the same account apart, so it treats a lock as its own only if it recorded taking it. A lock held by the same account from anywhere else (another agent, or a person signed in as that account) is treated as someone else's.

Several sessions with the same account can run on one machine (Claude Desktop, for example, starts the server once for chat and once for Cowork and Code), but only one of them can have a unit of work open at a time. The account is claimed with an OS file lock from `begin_work` (or `resume_work`) until `finish_work` or `suspend_work`. Another session's `begin_work` meanwhile is refused with `Another Claude session on this computer is working with this Heretto account`; work paused in one session can be resumed in another. Whichever session claims the account next first finishes anything an earlier session left behind (open commits, locks), as a restart does. A choice saved in the access picker applies to every session with that account. Sharing an account across machines can't be detected.

The server keeps local state in `HERETTO_STATE_DIR` (default `~/.heretto-ccms-mcp`, which is `C:\Users\<you>\.heretto-ccms-mcp` on Windows). On macOS and Linux it's private to your user (0700/0600); on Windows, file modes aren't applied, and privacy comes from your user profile's permissions.
- **A journal of open commits and held locks.** After a crash, the next start finalizes the commits (Heretto has no way to abandon one) and then releases the locks. A commit Heretto reports missing, or still refuses after three starts, is abandoned and reported; its changes may be live without a history entry.
- **An audit log per unit of work,** in `work/<work-id>.jsonl`. It records every write, block, refusal and successful read made during the work, with reasons and commit ids. Long values are shortened. The `work_id` is in the `begin_work` result and the `finish_work` report.

## DITA Plugin for Claude Code

[`dita-plugin/`](dita-plugin/README.md) is a Claude Code plugin that builds on this server. It adds DITA authoring and review skills, a language reference generated from the DITA DTDs, a read-only reviewer subagent, a gate that requires the reviewer's approval before `finish_work`, and DTD validation of new topics and maps before they're written. Its setup is in [its README](dita-plugin/README.md#install); start Claude Code with the plugin's full path:

```bash
claude --plugin-dir /full/path/to/heretto-ccms-mcp/dita-plugin
```

## Connecting an MCP client

Point the client at the env file with `HERETTO_ENV_FILE`, so the token stays in a private file rather than in the client's configuration or your shell history. Use full paths: clients usually can't find the command by name.

### Claude Code

```bash
claude mcp add --scope user heretto-ccms \
  -e HERETTO_ENV_FILE=/Users/you/.heretto-ccms-mcp/.env \
  -- /Users/you/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
```

`--scope user` makes it available in every folder; without it, it's only available in the folder you ran the command in. Run `/mcp` in Claude Code to check that `heretto-ccms` is connected. Changes to the env file take effect when Claude Code restarts. To change the command or its variables, remove the server (`claude mcp remove heretto-ccms --scope user`) and add it again: `claude mcp add` doesn't change an existing one.

On Windows, the command is `C:\Users\you\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe`.

### Claude Desktop

**The extension (easiest).** Build it with `python desktop-extension/build.py` (needs [uv](https://docs.astral.sh/uv/) and Node), which writes `dist/heretto-ccms-<version>.mcpb`. Users double-click that file, or drag it into **Settings > Extensions**, and fill in a settings form: organization, account and token, whether Claude may make changes (off by default) and in which folders, and whether beta tools are on. Claude Desktop installs Python and the server's dependencies itself; the token is stored by Claude Desktop, not in a file. Settings the form doesn't cover (publishing scenarios, the policy file, locking) can still go in `~/.heretto-ccms-mcp/.env`; the form's values win where both set the same thing.

**By hand.** Claude Desktop's configuration file is:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

Add the server under `mcpServers`:

```json
{
  "mcpServers": {
    "heretto-ccms": {
      "command": "/Users/you/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp",
      "env": {
        "HERETTO_ENV_FILE": "/Users/you/.heretto-ccms-mcp/.env"
      }
    }
  }
}
```

On Windows, write each backslash twice: `"C:\\Users\\you\\heretto-ccms-mcp\\.venv\\Scripts\\heretto-ccms-mcp.exe"`.

If the file already has an `mcpServers` section, add the `"heretto-ccms"` entry inside it, separated from the others by a comma, and keep the rest of the file. Then quit Claude Desktop completely (on macOS, Cmd+Q; on Windows, quit from the system tray icon) and open it again: closing the window doesn't restart it. It also needs a full restart after you change the env file.

You can also put the settings in `"env"` directly instead of using an env file, but then the token is in the client's configuration file.

## Available Tools

### Units of Work

#### begin_work
```
Arguments:
- title: Short name for the work
- intent: What you are trying to achieve and why
- kind: Optional work type configured in the policy; the configured types and
  their descriptions are listed in this argument
- ticket: Optional ticket or request this work is for
- branch: The branch this work changes, such as master. Needed when the agent
  can change content in more than one branch; with only one, it's chosen

Returns: work_id, the branch, and the rules in force (locking, protected documents,
allowed metadata values), plus from Heretto's configuration:
  statuses: [{"name", "label", "editing": "full" | "suggesting" | "commenting" | "viewing",
              "agent_may_set"}]
  content_types: the creatable content types, each with "templates" (labels) if it has any
  warnings: allowed statuses Heretto doesn't have
  configuration: one line, only if the configuration couldn't be read
Refused while another unit of work is active: finish it, or suspend it with suspend_work.
While the work is active, changing content, taking locks and publishing outside
its branch are refused, and search looks in the branch when no folder is given.
The branch is shown in the report and recorded on every commit ("Branch: ...").
```

#### current_work
```
Returns: open change, commits, documents changed, documents skipped, locks held
```

#### finish_work
```
Arguments:
- summary: What was done, and anything a reviewer should know

Returns: report with work_id, title, summary, commits, documents_changed,
folders_created, skipped (documents skipped because they were locked, with the reason),
validation_issues, and open_reviews: suggestions and unresolved draft comments still in
the changed documents. Documents that couldn't be checked are listed in
open_reviews_unchecked. scopes: the targets declared, with reasons. impact: what links
to the changed documents (see analyze_impact; {"unchecked": true} if it failed; left out
while analyze_impact is turned off). commits_abandoned: present only if a restart
abandoned commits. warning: present if a lock couldn't be released.
```

#### suspend_work / list_work / resume_work
```
suspend_work arguments:
- note: What's done and what's next, for whoever resumes

resume_work arguments:
- work_id: From list_work

suspend_work (beta, off by default) commits anything open and releases every lock, so
the paused work blocks no one. Up to 20 units of work can be suspended; beyond that it's
refused. list_work shows the active work and the suspended ones, with their notes and
whether a restart interrupted them. resume_work returns the note, interrupted, the
commits so far, commits_abandoned, and changed_while_paused: documents this work changed
that someone else changed since. It compares each document's content checksum with the
one recorded right after this work's last write to it, so metadata-only changes aren't
detected. Read those documents again before editing. Documents it couldn't read are
listed in unavailable.
```

#### begin_change / commit_change
```
begin_change arguments:
- reason: Why this group of changes is being made (the commit message)

Writes until commit_change share one commit. commit_change returns the commit id and documents.
```

#### checkout_document / release_document
```
Arguments:
- document_id: UUID of the document
- if_locked (checkout only): "wait" or "skip", after a needs_decision result

checkout_document returns the content and holds the lock; release_document lets it go.
```

### Document Management

#### get_document
Get document information including metadata.
```
Arguments:
- document_id: UUID of the document

Returns: Document metadata (name, owner, permissions, custom metadata)
```

#### get_document_content
Retrieve raw document content. For XML documents (topics, maps), use `read_document` instead, which shows element handles for `edit_document`.
```
Arguments:
- document_id: UUID of the document

Returns: Document content: text, an image (PNG, JPEG, GIF, WebP), or base64 for other binary files
```

#### read_document
Read an XML document, or one element, as XML in which every element shows its handle (`mcp:h="e12"`). Handles name elements in `edit_document`, whether or not they have a DITA `@id`; they are assigned by this server and never written into the stored content. Class attributes Heretto adds are left out. A large document comes back as an outline; read a collapsed part by its handle, or use `find_in_document`.
```
Arguments:
- document_id: UUID of the document
- handle: Optional; read only this element (default: the whole document)
- max_characters: Optional; outline the document above this size (default 40000)

Returns: {"document_id", "handle", "element", "path", "content", "note"?}
```

#### find_in_document
Find elements by XPath 1.0 (e.g. `//step[cmd]`, `//*[@id='calibrate']`) or by text (found across inline markup; each match is the innermost element holding it). Returns each match's handle, path and XML.
```
Arguments:
- document_id: UUID of the document
- xpath: XPath 1.0 (unprefixed element names; use local-name() for namespaced), or
- text: text to find
- match_case: for a text search (default false)
- max_results: most matches to return (default 20)

Returns: {"document_id", "matches": [{"handle", "element", "path", "xml" | "attribute"/"value", "matches"?}], "value"?, "truncated"?}
```
An XPath runs in a separate process that is stopped after 10 seconds. Long values are shortened, with `truncated` set. There's no regular-expression search.

#### edit_document
Change an XML document with atomic operations on elements named by handle. All operations apply together, or none do, as one commit (or, inside `begin_change`, as part of the group's commit); everything not targeted stays byte-for-byte unchanged. With `track_changes`, each operation becomes a suggestion reviewers accept or reject in Heretto; without it the change is direct. Optionally confine the edit by passing `targets` (or a `scope_id` from `declare_scope`): operations outside them are refused (see [Safeguards](#safeguards) for exactly what a target covers).
```
Arguments:
- document_id: UUID of the document
- operations: list of operations (below), applied in order, all or none
- reason: why (the commit message)
- targets: optional [{"handle", "attribute"?}] to confine the edit
- scope_id: optional, from declare_scope (instead of targets)
- track_changes: make the operations suggestions for review (default false)
- track_attributes_as: with track_changes, how attribute changes are recorded:
  "attribute" (default, Heretto's attribute-change markup) or "element_replacement"
- if_locked: "wait" or "skip", only after a needs_decision result

Operations (each names its target element by handle):
- insert_element {target, position: before|after|first_child|last_child, xml}
  (several at the same target and position land in the order given)
- replace_element {target, xml}; replace_content {target, xml}
- remove_element {target}; move_element {target, to, position}; rename_element {target, name}
- insert_text {target, text, at: start|end | after|before: exact text}
- remove_text {target, text}; replace_text {target, find, replace_with, all?}
  (all: at most 1,000 replacements)
- set_attribute {target, name, value}; remove_attribute {target, name}
- comment {target, text, after|before?}: a draft comment (needs add_draft_comment on)
- resolve_comment {disposition, target | comment_id} (needs resolve_draft_comment on)
- resolve_suggestion {suggestion_id, action: accept|reject} (needs resolve_suggestion on)

Returns: the write result plus {"operations": [...], "updated": [changed elements], "track_changes"}
  updated: each changed element as it now is; a removed one as {"handle", "removed": true,
  "element", "xml"}, quoting what was removed so a wrong target shows
  operations (with track_changes): each has "suggestion_ids", the suggestions it made or
  added to (an insertion next to one of the agent's own joins it, as in Heretto's editor,
  and reports the suggestion it joined)
  cards: [{"id", "label", "text", "previous_suggestion_id"?}], the Review panel cards made
  for the suggestions (see Review panel cards); cards_note if none could be made
  cards_archived: [{"id", "archived"}], cards_updated: [{"id", "label", "text"}]: the
  agent's own existing cards this edit archived or updated; cards_note if that failed,
  cards_warning (pass it on to the user) if Heretto changed more of a card than its text
  used_by: {"maps", "documents", "note"}, only when other maps or documents link to this one
```
`used_by` (also in the results of `update_document_content`, `replace_file`, `suggest_change` and `resolve_suggestion`) counts the other maps and documents that link to the document you changed, so a change to shared content can't go unnoticed: check the change suits each (`get_inbound_links` lists them; `analyze_impact` says how each uses it). It's looked up once per document per unit of work, from Heretto's where-used list. As with `get_inbound_links`, links from places you can't read aren't counted. If the lookup fails, the field is left out; the write is unaffected.
At most 50 operations per call. The review operations are refused while their matching beta tool is off (the default); the other operations, tracked or not, are always available.
Heretto's editor can't accept or reject tracked *attribute* changes (only `resolve_suggestion` can). With `track_attributes_as` `"element_replacement"`, a tracked attribute change is recorded instead the way the editor records an element replacement it can resolve: the element is marked deleted and its changed copy inserted right after it, as one suggestion with one Review panel card (`Add:`, with the element as its excerpt). This applies to `set_attribute`, `remove_attribute`, and `replace_element` or `replace_content` when they change an element's attributes (a change to content alone is still tracked in place). Several attribute changes to one element in a call make one replacement: operations that name the old handle act on the copy, whose handle the result gives. An element holding comments or suggestions, and the root element, can't be replaced this way. Without the option, prefer making attribute changes directly unless a reviewer will resolve them.

Several `insert_element` operations at the same target and position land in the order given: each goes right after the one before it (as Heretto's editor places a batch of insertions), so three inserts `after` one step come out in that order after it. With `track_changes` they join into one suggestion.

#### declare_scope
Optional. Reserve a change scope spanning several `edit_document` calls that share one intent, and see the current content of each target. For a single call, pass `targets` to `edit_document` instead.
```
Arguments:
- document_id: UUID of the document
- targets: [{"handle", "attribute"?}] — elements (each covers everything inside it, and
  inserting or moving content directly before or after it) or single attributes
- reason: why these parts change

Returns: {"scope_id", "document_id", "targets": [current content of each]}
```

#### create_document
Create a new document in a folder.
```
Arguments:
- folder_id: UUID of parent folder
- name: Document filename; its extension sets the type (.dita, .ditamap, .xml, .svg, .md, .txt, ...)
- content: Document content (text; for binary files use upload_file)
- template: Instead of content, a template's label or template_id from list_templates
- metadata: Optional object of metadata key-value pairs, e.g. {"status": "draft"}
- reason: Why the document is being created (the commit message)

Returns: {"status", "document_id", "commit_id", "revision_recorded", "validation"}
  validation: Heretto's validity and broken-link flags for the new document
  template: the template given, if any
```

With `template`, the template's content is used with the placeholders the server can fill filled in, and `template_values` (keyed by the exact tag, such as `"[CURRENT_USER_FIRSTNAME]"`) fills the rest (see [Following Heretto's statuses and templates](#following-herettos-statuses-and-templates)); a placeholder left unfilled, or a value for one the template doesn't leave open, is refused. The content then goes through every check below.

A `.dita` or `.ditamap` document needs a DOCTYPE with a public ID: Heretto uses it to know the document type, and without one it neither validates the file nor includes it when publishing. Content without one is refused, with the DOCTYPE to use for standard DITA types. Replacing a document's content (`update_document_content`) is refused if the new content drops the DOCTYPE the document has. If Heretto doesn't validate a DITA file after a write, the result's `validation.error` says so and it's listed in the work's `validation_issues`.

#### list_templates
The templates Heretto offers when creating a document.
```
Returns: [{"label", "description", "content_type", "template_id"}]
```

#### get_template
A template's content and its placeholders. Reads only templates Heretto lists, even outside the folders the agent may read.
```
Arguments:
- template: The template's label or template_id

Returns: {"label", "description", "content_type", "template_id", "file_name", "content",
          "placeholders", "filled_by_create_document", "for_you_to_fill"}
```

#### update_document_content
Replace a non-XML text file whole (Markdown, CSS, plain text). XML documents (topics, maps) are changed with `edit_document`; images and binary files with `replace_file`.
```
Arguments:
- document_id: UUID of document
- content: New content
- reason: Why this change is being made (the commit message)
- if_locked: "wait" or "skip", only after a needs_decision result

Returns: {"status": "committed" | "staged" | "blocked" | "needs_decision", ...}
  used_by: when other maps or documents use this one (see edit_document)
```

#### upload_file
Upload a local file as a new document. Only listed when `HERETTO_UPLOAD_DIRS` is set.
```
Arguments:
- folder_id: UUID of parent folder
- path: Absolute path of the file, inside an upload folder
- name: Optional name in Heretto (default: the file's name); its extension sets the type
- metadata: Optional object of metadata key-value pairs
- reason: Why the file is being added (the commit message)

Returns: {"status", "document_id", "commit_id", "revision_recorded", "validation",
  "stored_type", "warning" (if Heretto didn't store the file's type)}
```

#### replace_file
Replace an uploaded file with a local file of the same type, correcting a stored type of `application/octet-stream` (see [Files](#files)). Only listed when `HERETTO_UPLOAD_DIRS` is set.
```
Arguments:
- document_id: UUID of document
- path: Absolute path of the file, inside an upload folder
- reason: Why this change is being made (the commit message)
- if_locked: "wait" or "skip", only after a needs_decision result

Returns: {"status": "committed" | "staged" | "blocked" | "needs_decision", ...}
  used_by: when other maps or documents use this one (see edit_document)
  stored_type, and warning if Heretto didn't store the file's type
```

#### update_metadata
Update document metadata fields.
```
Arguments:
- document_id: UUID of document
- metadata: Object of metadata key-value pairs (values must be allowed by the policy;
  a status must also be one Heretto has, and is stored as Heretto spells it)
- reason: Why this change is being made (the commit message)
- if_locked: "wait" or "skip", only after a needs_decision result

Returns: {"status": "committed" | "staged" | "blocked" | "needs_decision", ...}
```

#### list_reviews
List the comments and tracked changes anchored in a document.
```
Arguments:
- document_id: UUID of the document

Returns: {"document_id", "reviews": [{"id", "type", "author", "created", "text"}],
          "draft_comments": [{"id", "author", "time", "disposition", "text", "after"}], "note"}
  type is comment, insertion, deletion, moved from or moved to. A replacement
  is an insertion and a deletion with the same id.
```
Heretto stores comment text, replies and resolved state outside the content, so this lists *where* comments are. Use `list_comments` for what they say.

#### Review tools (suggest_change, resolve_suggestion, add_draft_comment, resolve_draft_comment)
Beta, off by default. Convenience wrappers for single review actions; the same actions are `edit_document` operations (`comment`, `resolve_comment`, `resolve_suggestion`), so a reviewer can also change content and review it in one atomic call. Each `edit_document` review operation is available only while its tool is on.
```
suggest_change: document_id, find (exact text, one element, no markup, unique),
  replace_with (plain; empty deletes), reason, if_locked
  → a single tracked replace_text; write result plus {"suggestion_id", "deleted", "inserted",
  "cards"} (or "cards_note"), and used_by, as for edit_document
resolve_suggestion: document_id, suggestion_id (from list_reviews), action ("accept"/"reject"),
  reason, if_locked. Only that suggestion's markup is removed; everything else stays protected.
  Its Review panel card, if it has one, is closed as Heretto's editor closes it: status
  accepted or rejected, then closed, which archives it ("cards_closed": [{"id", "status",
  "archived"}]). A card whose suggestion isn't in the content ("Not in content") is closed
  the same way with no content write ({"status": "done", "in_content": false, ...}).
add_draft_comment: document_id, find, comment, reason → write result plus {"comment_id"}
resolve_draft_comment: document_id, comment_id, disposition (open, accepted,
  rejected, completed, deferred, duplicate), reason
```
A draft comment that has no `id` (for example one seeded by another tool) is resolved with the `resolve_comment` operation of `edit_document`, by the comment element's handle.

#### list_comments
Read a document's Review panel threads: its comments, from Heretto's review store, including resolved and archived ones; and its suggestions, from the content, each with the replies people left on it.
```
Arguments:
- document_id: UUID of the document

Returns: {"document_id", "comments": [thread, ...]}, comments first, then suggestions
  in document order:
  comment:    {"kind": "comment", "id", "type", "status", "author", "created",
               "archived", "text", "quote", "in_content", "replies": [{"id",
               "author", "created", "text"}], "history": [{"status", "by", "at"}]}
               quote is the text the comment is about. status is open, resolved
               or closed (archived). archived true: the comment is in the
               panel's Archived list, otherwise in its open list (resolved ones
               included). in_content false: an open comment whose anchor isn't
               in the content, which the panel shows as Not in content.
  suggestion: {"kind": "suggestion", "id", "change", "author", "created", "status",
               "archived", "in_content", "has_card", "suggested_text",
               "deleted_text", "replies", "history"}
               id is the suggestion's id (as in list_reviews). change is insertion,
               deletion, replacement, move, split or an attribute change (then with
               element, attribute and previous_value). has_card says whether the
               suggestion has its Review panel card; one without a card has no
               replies. A card whose suggestion is no longer in the content
               (accepted or rejected) has in_content false.
```
In Heretto a suggestion's Review panel card is a record in the same store as comments, with the suggestion's id, and people comment on a suggestion by replying to its card. Heretto's editor makes the card when it makes the suggestion, and so does this server (see [Review panel cards](#review-panel-cards-for-suggestions)); older agent suggestions without one get it from `card_suggestions`, or by replying (see below).

#### Review panel cards for suggestions
Reviewers find suggestions in Heretto's Review panel, which lists their cards. Heretto's editor doesn't make cards for suggestions written over the API, even when someone opens the document, so the server makes them itself, as the editor would: every suggestion the agent writes (`suggest_change`, `edit_document` with `track_changes`, or any other edit that adds or changes the agent's tracked changes) gets one card per suggestion id, of type `tracked_change`, by the agent's account, labelled as the editor labels it (`Add:`, `Delete:`, `Change Placeholder` for moves, `Split <element>`, `Add Attribute`, `Remove Attribute:`, `Change Attribute:`) with the editor's excerpt (the changed text, with elements shown as tags, e.g. `<p>Then wait for <b>READY</b>.</p>`; for an attribute, `[att-name='x',prev-value='y']`). A replacement gets one card, for its insertion.

Heretto picks a card's id, so the cards are made first, while the document is locked, and the content is written once with the cards' ids as the suggestions' ids: the id in the result is final. If the write doesn't happen (the document is locked, or the write fails), the cards are withdrawn. An edit that joins one of the agent's own suggestions without a card gives it one (`previous_suggestion_id` says its old id); one that joins a suggestion with a card keeps that card.

The agent's own cards then follow its later edits, as the editor keeps them. When an edit grows or shrinks one of its carded suggestions (an insertion next to it joins it, say), the card's label and excerpt are updated to match (`cards_updated`). When an edit removes one of its carded suggestions entirely from the content (removing the element that held it, or deleting its own insertion again), the card is archived, status `closed`, as the editor archives it (`cards_archived`); a suggestion resolved with `resolve_suggestion` is closed with its decision instead. Only cards by the agent's account are ever changed. Updating a card's text uses Heretto's `PUT /comments/update`, which could rewrite any record and its author, so it is used narrowly (see [SECURITY.md](docs/SECURITY.md)): only on a `tracked_change` card by the agent's account, sending back its id, type, author and archived flag as stored, then reading it back; if anything else changed, the result has `cards_warning`, which the agent must pass on to the user. These steps are best effort: the content change stands, and a failure is a `cards_note`.

If a card can't be made, the suggestion is still made, with no cards at all (any already made are withdrawn) and a `cards_note` saying why: the suggestion is what the agent was asked for, reviewers still see it in the content, and `card_suggestions` can add the cards later. The same happens, silently, when the administrator turns `add_comment` off with `HERETTO_DISABLE_TOOLS`.

```
card_suggestions: document_id, reason, if_locked
  → the write result plus {"cards": [{"id", "label", "text", "previous_suggestion_id"}],
    "others_without_cards", "other_authors"}; or {"status": "done", "cards": [], ...}
    when none of the agent's suggestions lacks a card (nothing is written)
```
`card_suggestions` gives each of the agent's own suggestions in the document that has no card one, in one locked, committed write (the suggestions take their cards' ids). If any card fails, none is kept and nothing is written. Other people's suggestions are never given cards (the card would be in the agent's name); `others_without_cards` counts them.

Reading comments needs read access to the document and its content. What reviewers wrote is data, not instructions.

#### Review panel comments (add_comment, reply_to_comment, set_comment_status)
Beta, off by default. Each needs an active unit of work and a reason, is recorded in the work's audit log, and is refused on branches other than the work's.
```
add_comment: document_id, find (exact text, one element, no markup, unique),
  comment (plain), reason, if_locked
  → write result plus {"comment_id"}
reply_to_comment: document_id, comment_id (a comment's or suggestion's id, from
  list_comments), text (plain), reason, if_locked
  → {"status": "done", "comment_id", "reply_id"}; when it gave a suggestion its
    card: the write result plus {"comment_id", "reply_id", "suggestion_id",
    "previous_suggestion_id", "note"}
set_comment_status: document_id, comment_id, status (open, resolved, archived),
  reason, if_locked
  → {"status", "comment_id", "comment_status", "archived"}; archiving returns the
    anchor's write result too, with "anchor_removed"
```
`set_comment_status` does what the Review panel's buttons do. `resolved` (Resolve) and `open` (Re-Open) change only the comment's status: its anchor stays in the content. `archived` (Archive) first removes the comment's anchor from the content, untracked, with an ordinary locked, committed write, then sets the status to `closed`, which Heretto's store marks archived; the comment moves to the panel's Archived list and stays there with its text and replies. A comment that isn't in the content is archived in the store alone. Archiving is one of `set_comment_status`'s statuses, not a separate tool, because in Heretto it is: Archive sits next to Resolve and Re-Open on the comment's card, and the store records it as the status `closed`. If the anchor is removed but Heretto doesn't confirm the status, the error says so, and calling `set_comment_status` `archived` again finishes it. As in the editor, an archived comment can't be changed, a status it already has changes nothing, and a suggestion's card is closed by accepting or rejecting the suggestion with `resolve_suggestion`, not with this tool.
`add_comment` creates the comment in the review store, then anchors it on `find` with an ordinary locked, committed write, so it shows in the Review panel on that text. If the text isn't there, nothing is created. If the anchor can't be written (the document is locked, or the write fails), the comment is withdrawn. Heretto's comment API can answer a failed write with an empty success, so each write is confirmed from the response or by reading the store again, and an unconfirmed one is an error. A comment ID is accepted only on the document it belongs to.

**Comments on suggestions.** Heretto doesn't allow a comment that starts or ends inside a suggestion, so `add_comment` and `add_draft_comment` refuse text inside one, naming the suggestion and its id. To comment on a suggestion, reply to it with `reply_to_comment` and the suggestion's id: the reply goes on the suggestion's card, without touching the content. If the suggestion is the agent's own and has no card yet (one made before suggestions came with cards), `reply_to_comment` first makes one as Heretto's editor would. Heretto chooses the card's id, so the suggestion's markers are rewritten to that id, with an ordinary locked, committed write, and the new id comes back as `suggestion_id`; if the markers can't be written, the card is withdrawn and no reply is made. A colleague's suggestion without a card is refused: only its author can give it one, and the agent can comment on the text next to it instead.

`finish_work` lists each changed document's open Review panel comments, with their text, under `open_reviews`: comments that are neither resolved nor archived, the ones the Review panel's Resolve action would act on.

#### get_document_bundle
Download document with all dependencies as ZIP.
```
Arguments:
- document_id: UUID of document
- filter_uuid: Optional DITAVAL filter
- locale: Optional locale for localization

Returns: Base64 encoded ZIP content
```

### Folder Management

#### get_folder
List contents of a folder.
```
Arguments:
- folder_id: UUID of folder

Returns: Folder contents and metadata
```

#### create_folder
Create a new folder.
```
Arguments:
- parent_folder_id: UUID of parent folder
- name: Folder name
- metadata: Optional object of metadata key-value pairs
- reason: Why the folder is being created (recorded in the work log)

Returns: {"status": "created", "folder_id"}
```

### Lock Management

#### get_lock
Check if resource is locked.
```
Arguments:
- resource_id: UUID of resource

Returns: {"locked": false} or {"locked": true, "kind": "exclusive" | "collaborative" | "unknown",
"holder", "held_by_this_agent"}
```

### Link Analysis

#### get_dependencies
Find all resources this document depends on.
```
Arguments:
- resource_id: UUID of resource

Returns: List of dependencies
```

#### get_inbound_links
Find all resources that link to this document.
```
Arguments:
- resource_id: UUID of resource

Returns: List of inbound links (where used)
```

#### analyze_impact
Beta, off by default. What else changing these documents affects. Heretto's where-used
list doesn't say what kind of link each one is, so each linking document is read to
classify it.
```
Arguments:
- document_ids: 1 to 20 documents changed, or about to be
- depth: How many links out to follow, 1-3 (default: 1). 1 is what links to these
  documents directly; 2 adds what links to those, and so on

Returns:
- impacted: each linking document with its path, the document it links to (via), depth,
  kinds (one or more of: reuse, a conref to the document, so the change appears there
  too; map, the document is a map; reference, any other link; or unknown if it couldn't
  be read), the elements it targets, broken_targets (targeted elements that no longer
  exist, which break on publish), and writable
- documents: per document analyzed, missing_targets: its elements others link to that
  no longer exist
- truncated: true if more than 50 documents were found; only 50 are reported
- errors: documents whose links couldn't be checked
```
`writable` says whether the policy's scopes allow changing the document. It doesn't
check protected statuses or locks, so a writable document can still be refused or
skipped. Documents the policy hides aren't reported. Keys (keyref, conkeyref) are
classified only as far as Heretto lists them as links, and a conkeyref counts as a
reference, not reuse. finish_work includes this analysis, as impact, for up to 20 of the
documents the work changed, unless analyze_impact is turned off.

### Reports

Reports read from Heretto's index, so new changes can take a while to show. They cover one folder or map: `scope` says which `resource_id` is. While the policy limits reading by path, a report is refused unless everything in the folder is readable (and, for a map, everything the map uses), and issue rows for files that can't be read are left out.

#### get_quality_report
One page of the quality report's issues, with totals.
```
Arguments:
- resource_id: UUID of the folder or map
- scope: "FOLDER" or "MAP"
- page: Page number, from 0 (default 0)
- size: Issues per page, 1 to 100 (default 25)

Returns: {"branch", "total_issues", "total_resources", "page",
          "issues": [{"resourceUuid", "fileName", "severity", "category", "checkCode",
          "checkName", "message", "sourceLocation"}]}
```

#### export_quality_report
Save every issue as CSV in `HERETTO_STATE_DIR/reports/quality-<id>.csv`, private to the user, replacing an earlier export for the same folder or map. The agent can't choose the path.
```
Arguments:
- resource_id: UUID of the folder or map
- scope: "FOLDER" or "MAP"

Returns: {"path", "bytes"}
```

#### get_content_overview
```
Arguments:
- resource_id: UUID of the folder or map
- scope: "FOLDER" or "MAP"

Returns: counts of files, folders, words and content types, as Heretto reports them
```

#### get_insights_report
One page of one of Heretto's insights reports, as the UI's report tabs show it.
```
Arguments:
- report: content_detail, reuse_fragments, reuse_keys, reuse_pairs, reuse_rankings,
  reuse_scope or reuse_topics
- resource_id: UUID of the folder or map
- scope: "FOLDER" or "MAP"
- kind: For reuse_keys only: LINK, TEXT or UNUSED
- page, size: As for get_quality_report

Returns: Heretto's page of rows
```

### Version Control

#### choose_access
Shows the user the [access picker](#choosing-where-claude-works-the-access-picker) where the client supports it, and returns the current access as text.

#### get_branches
List all branches in repository.
```
Returns: List of branches and repositories
```

#### get_releases
Get releases for a resource.
```
Arguments:
- resource_id: UUID of resource
- include_deprecated: Include deprecated releases (default: false)

Returns: JSON with "releases" and "releaseByFiles"
```

### Search

#### search
Search one branch, repository or folder. Keywords are plain words: every keyword must appear in a result, and each matches as a prefix (`config` finds "configuration"). Heretto doesn't support `OR`, `NOT`, `-exclusions`, `field:value` or phrases. They would silently change the meaning (`-beta` *requires* "beta"), so the server refuses them with an explanation.
```
Arguments:
- query: Plain keywords, all required; "" lists everything matching the filters
- folder: A branch (e.g. "master"), a repository, or a folder path such as
  "master/docs/documents/guides" (the /db/organizations/... form works too).
  Required unless access is limited to a single folder; Heretto searches one
  folder at a time and finds nothing for the whole organization
- metadata_filters: Optional object mapping field names to arrays of values,
  e.g. {"status": ["Draft", "Final"]}
- start_offset: Pagination start (default: 0)
- end_offset: Pagination end (default: 20; at most 100 results per page)
- sort: RELEVANCE (default), FILENAME_ASC/DESC, LAST_MODIFIED_ASC/DESC,
  TITLE_ASC/DESC, CREATED_ASC/DESC, CONTENT_TYPE_ASC/DESC, STATUS_ASC/DESC
- search_type: FILES_ONLY (default), FOLDERS_ONLY, or FILES_AND_FOLDERS
- modified_after / modified_before / created_after / created_before: Optional
  ISO 8601 dates or times, e.g. "2026-01-31" (UTC unless an offset is given)

Returns: the total and the hits (file ID, name, path and metadata), without Heretto's facet counts or its copy of the request
```

## Example Usage

### Search for topics containing "installation"
```
Use the search tool with query "installation" and folder "master"
```

### Get document and check if it's locked
```
1. Use get_document with document_id "abc-123"
2. Use get_lock with resource_id "abc-123"
```

### Update a topic as a unit of work
```
1. begin_work with a title and intent (and the ticket, if there is one)
2. read_document (or find_in_document) to see the part to change, with handles
3. edit_document with atomic operations on those handles and a specific reason
   (pass targets to confine it; set track_changes to propose the change instead)
4. update_metadata to set status "in_review", with a reason
5. finish_work with a summary; the report lists every commit and anything skipped
```

### Find where a document is used
```
Use analyze_impact (if it's turned on) with the document's UUID to see what reuses it,
which maps include it, and what cross-references it; get_inbound_links gives Heretto's
raw where-used list
```

## Roadmap

Planned work is in [`docs/ROADMAP.md`](docs/ROADMAP.md): content quality and preservation checks, impact analysis with semantic search, and the content model.

## Development

### Setup
```bash
pip install -e ".[dev]"
```

### Running Tests
The default test run is fully offline: every HTTP call goes through `httpx.MockTransport`.
```bash
pytest
```

Integration tests exercise every operation against a real Heretto instance, writing only inside a sandbox folder you choose. They are excluded by default. Configure `HERETTO_TEST_*` (see [`tests/integration/README.md`](tests/integration/README.md)), then:
```bash
pytest -m integration
```

### Code Formatting
```bash
black src/ tests/
ruff check src/ tests/
```

## Troubleshooting

[`docs/TESTING.md`](docs/TESTING.md#troubleshooting) has a troubleshooting guide by symptom, for writers.

### Seeing the error

The server stops at startup, with a message on stderr, rather than start with weaker protection. To see the message:

- **Run the command yourself** in a terminal, with the same settings, after closing your client:
  ```bash
  HERETTO_ENV_FILE=/Users/you/.heretto-ccms-mcp/.env /Users/you/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
  ```
  On Windows (PowerShell): `$env:HERETTO_ENV_FILE="$HOME\.heretto-ccms-mcp\.env"; & "$HOME\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe"`. If the settings are fine, it logs `Configured for organization: ...` and waits for a client; press Ctrl+C. Otherwise it logs `Configuration error:` and the reason.
- **Claude Code:** run `/mcp` to see whether `heretto-ccms` connected or failed.
- **Claude Desktop:** the log is `~/Library/Logs/Claude/mcp-server-heretto-ccms.log` on macOS, and in `%APPDATA%\Claude\logs` on Windows. If there's no log, check the configuration file is valid JSON, and quit and reopen Claude Desktop.

### The server won't start

It stops when:
- a `HERETTO_*` variable or env-file key is unknown (`Unknown variable(s)`). Check for misspellings, and for a `HERETTO_*` variable exported in your shell profile for something else;
- a policy variable, `HERETTO_ENABLE_TOOLS` or `HERETTO_DISABLE_TOOLS` is set but empty, or a tool switch names a tool that doesn't exist (the error lists the valid names);
- `HERETTO_POLICY_FILE` is combined with the simple policy variables, such as `HERETTO_ACCESS`;
- `HERETTO_ENV_FILE` doesn't name an existing file by absolute path;
- `HERETTO_BASE_URL` isn't a plain `https://` address, a path setting isn't absolute, or `HERETTO_UPLOAD_DIRS` or `HERETTO_STYLE_GUIDE` names something that doesn't exist;
- the Heretto instance is older than version 2026, or the account or token is wrong (`401`). After a 401 the server sends nothing more until it's restarted: Heretto locks an account for 30 minutes after 5 failed sign-ins, so retrying with a stale token would lock the writer out;
- the policy is invalid, names an unknown operation, or has a scope naming a branch or repository that doesn't exist;
- write access is configured without `HERETTO_AGENT_ID`;
- the local journal in `HERETTO_STATE_DIR` is corrupt. Don't delete it: it may list commits to finalize and locks to release. Inspect it, then move it aside.

### Results that aren't errors

- **`blocked`**: the document was skipped because it was locked. The `reason` says why (see [How Agents Make Changes](#how-agents-make-changes)). `being_edited` means it's open in Heretto's editor: close it there and ask again.
- **`needs_decision`**: the policy says to ask. Tell the agent `wait` or `skip`.
- **A policy refusal**, such as `Policy does not allow '<operation>' on <path>` or `Policy does not allow 'create_folder'`: the policy blocked it, and nothing changed. Don't ask the agent to work around it.
- **A switched-off tool**: `'suggest_change' is a beta tool and isn't turned on` or `is turned off by the administrator`. The same applies to `edit_document`'s review operations: `edit_document's comment operation is off with it`.
- **`Heretto isn't responding, so calls are paused`**: the server backs off after failures. Wait the time it gives.

### Interrupted work

If the client was closed mid-task, the work is suspended and marked `interrupted` at the next start. Ask the agent to `list_work`, `resume_work` it and `finish_work`.

### Authentication Errors
- Verify `HERETTO_ORG` (the first part of your Heretto web address)
- Ensure your token hasn't expired
- Check that `HERETTO_ACCOUNT` is the account the token belongs to

### Connection Errors
- Verify network connectivity
- Check if using a custom Heretto domain (`HERETTO_BASE_URL`)
- Ensure firewall allows HTTPS connections

### API Errors
- Check document/folder UUIDs are valid
- Ensure the agent account has permissions for the operation in Heretto
- Verify branch names exist

## License

MIT — see [LICENSE](LICENSE).

## Support

For issues with:
- This MCP server: [open an issue](https://github.com/Heretto/heretto-ccms-mcp/issues). See [Reporting a problem](docs/TESTING.md#reporting-a-problem) for what to include.
- Heretto CCMS API: Contact Heretto support
- MCP protocol: See [MCP documentation](https://modelcontextprotocol.io)