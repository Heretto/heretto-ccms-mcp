# Heretto CCMS MCP Server

A Model Context Protocol (MCP) server that provides tools for interacting with Heretto CCMS (Component Content Management System) via its REST API.

New here? [`docs/QUICKSTART.md`](docs/QUICKSTART.md) is a one-page overview and setup guide.

## Features

This MCP server provides comprehensive access to Heretto CCMS functionality:

### Units of Work
- **begin_work** / **finish_work** - Start a unit of work (like a pull request being assembled) and finish it with a report for the reviewer
- **current_work** - Commits, changed documents, skipped documents and locks so far
- **begin_change** / **commit_change** - Group edits that must land in one commit
- **checkout_document** / **release_document** - Lock a document for editing and get its content

### Document Operations
- **get_document** - Get document metadata and information
- **get_document_content** - Retrieve document content (images come back as images the agent can see)
- **create_document** - Create new text documents (DITA, XML, SVG, Markdown, text) with metadata
- **update_document_content** - Update existing text content
- **upload_file** / **replace_file** - Upload images, PDFs and other files from a local upload folder (see [Files](#files))
- **update_metadata** - Update document metadata
- **get_document_bundle** - Download document with all dependencies as ZIP
- **get_style_rules** - The house style guide's rules for a topic type, element or rule ID (when `HERETTO_STYLE_GUIDE` is set)
- **list_reviews** - Comments, tracked changes and draft comments in a document: type, author, time and the text they cover
- **suggest_change** - Propose a precise text change as a tracked change that reviewers accept or reject in Heretto
- **resolve_suggestion** - Accept or reject one tracked change, removing only its anchors
- **add_draft_comment** / **resolve_draft_comment** - Leave a DITA draft comment after exact text, and mark one completed, rejected and so on

### Folder Operations
- **get_folder** - List folder contents
- **create_folder** - Create new folders

### Lock Management
- **get_lock** - Check lock status (locking is handled by the unit-of-work tools)

### Link Analysis
- **get_dependencies** - Find resources this document depends on
- **get_inbound_links** - Find resources that link to this document (where used)

### Version Control
- **get_branches** - List all branches
- **get_releases** - Get releases for a resource

### Publishing
- **list_publishing_scenarios** / **publish** / **get_publish_job** / **download_publish_output** - Publish a map with an allowed scenario, wait for it, and download the output (when `HERETTO_PUBLISH_SCENARIOS` is set)

### Search
- **search** - Keyword, metadata and date search in one branch, repository or folder

## Requirements

- Python 3.11 or later
- A Heretto instance on version `2026.xx.xx` or later. The server checks the version at startup and won't run against older instances.

## Installation

1. Clone the repository:
```bash
git clone https://github.com/Heretto/heretto-ccms-mcp.git
cd heretto-ccms-mcp
```

2. Install it in a virtual environment:
```bash
python3 -m venv .venv
.venv/bin/pip install .
```
This installs the `heretto-ccms-mcp` command at `.venv/bin/heretto-ccms-mcp`.

3. Configure it, either with variables in your MCP client's configuration (below) or in an env file:
```bash
mkdir -p ~/.heretto-ccms-mcp
cp .env.example ~/.heretto-ccms-mcp/.env
chmod 600 ~/.heretto-ccms-mcp/.env
# Edit it with your Heretto credentials
```

## Configuration

Settings come from environment variables, plus an env file if there is one: the file named by `HERETTO_ENV_FILE`, otherwise `~/.heretto-ccms-mcp/.env`. A `.env` in the directory the server starts in is **not** read, so a file in an agent's workspace can't change the configuration. Unknown `HERETTO_*` variables or env-file keys stop the server, so a misspelling can't leave a limit unapplied.

```env
# Required
HERETTO_ORG=your-organization-name
HERETTO_ACCOUNT=agent-account@example.com
HERETTO_API_TOKEN=your-api-token

# Optional
HERETTO_BASE_URL=https://custom.heretto.com  # https only; default: https://{HERETTO_ORG}.heretto.com
HERETTO_UPLOAD_DIRS=/abs/path/to/assets      # folders upload_file may read; default: none
HERETTO_STYLE_GUIDE=/abs/path/style-guide.md # house style for get_style_rules; default: none
HERETTO_PUBLISH_SCENARIOS=500009             # publishing scenario IDs agents may run; default: none
TIMEOUT=30                                   # HTTP timeout, seconds
```

### Getting Your API Token

Create an API token for the agent's account; Heretto's documentation explains how. Set `HERETTO_ACCOUNT` to the account the token belongs to and `HERETTO_API_TOKEN` to the token.

## Safety Policy

The server enforces a safety policy on every API call. **By default it is read-only**: write tools are hidden and refused. A refused call returns an error naming the rule that blocked it, and nothing is changed in Heretto. (Checking a scoped write may first read the target's location.)

> See [`docs/SECURITY.md`](docs/SECURITY.md) for the full safety model and its known limits.
>
> **Trust boundary.** The policy is a guardrail against a *mistaken* agent, not a security boundary against a *malicious* one. It runs on the agent's machine, next to the API token. An agent that can read the server's environment, or run its own HTTP requests, can bypass it. Grant the account itself only the permissions it needs in Heretto, and don't give agents with shell access a token they shouldn't have. A hosted MCP server, with credentials that never reach the agent's machine, is planned.

Policy decisions on requests are logged to stderr, for example `policy DENY add_lock main/docs/documents/a.dita`. The server refuses to start if the policy is invalid, a variable is unknown, or a policy variable is set but empty, so a typo or an unset substitution can't silently widen access.

### Paths

Scopes are repository paths in the form `{branch}/{repository}/documents/...`. The longer form `/db/organizations/{org}/repositories/{branch}/...` is accepted too. A policy file can instead name a folder by its UUID. Paths match on whole segments: `docs/sandbox` covers `docs/sandbox/a.dita` but not `docs/sandbox-old`.

### Simple setup: environment variables

| Variable | Effect |
|---|---|
| `HERETTO_ACCESS` | `read` (default), `write`, or `none` |
| `HERETTO_WRITE_PATHS` / `HERETTO_WRITE_BRANCHES` | Writes allowed only here. If unset with `HERETTO_ACCESS=write`, writes are allowed anywhere. |
| `HERETTO_READ_PATHS` / `HERETTO_READ_BRANCHES` | If set, only these (and the write paths) can be read |
| `HERETTO_DENY_OPERATIONS` | Comma-separated tool names to disable everywhere |
| `HERETTO_WHEN_LOCKED` | What a write does when the document is locked: `skip` (default), `ask` or `wait` |
| `HERETTO_PROTECT_STATUS` | Documents with one of these `status` values are never changed, e.g. `approved,published` |

Values are comma-separated. For example, to allow writes only in one sandbox folder:

```env
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=dev/docs/documents/sandbox
HERETTO_DENY_OPERATIONS=create_folder
```

### Full control: policy file

Set `HERETTO_POLICY_FILE=/path/to/policy.toml`. It can't be combined with the variables above. See [`examples/policy.toml`](examples/policy.toml) for an annotated example.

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
| `[locking]` | `hold`: release each lock after its change (`"change"`, default) or at `finish_work` (`"work"`). `when_locked` / `when_collaborative`: `"skip"` (default: record it and carry on), `"ask"` (the agent asks its user) or `"wait"` (up to `wait_timeout` seconds). |
| `[work_types.<name>]` | Work types the agent can choose in `begin_work(kind=...)`, each with a `description` and its own `locking` overrides. Only listed types exist. |
| `[metadata.allowed]` | Allowed **stored** values per field; anything else is rejected with the list. Replaces the built-in default for the fields listed. `["*"]` allows anything. |
| `[protect]` | Documents whose metadata has one of these values are never changed, e.g. `status = ["approved", "published"]`. Matched ignoring case and surrounding spaces. If Heretto returns no metadata for a document, it isn't changed. |

Breaking someone else's lock isn't possible through this server.

By default agents may set `status` only to `draft` or `in_review`, so they can't approve or publish their own work. These are the values stored on the document, which can differ from the labels people see. Status values vary between organizations, so set `[metadata.allowed]` to match yours. Field names are matched case-insensitively.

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
3. **Each write is its own commit,** finalized immediately. Writes are live in Heretto as soon as they're sent, but only appear in history once their commit is finalized, so commits are never left open. `begin_change` / `commit_change` group edits that must land together. A group idle for 5 minutes, or with 50 writes, is committed automatically at the next call.
4. **Locks.** Before writing an existing document the server takes an exclusive lock, so no one else can edit it meanwhile. The order is lock → write → finalize the commit → release, so the revision exists before anyone else can edit.
   - If someone else holds the lock, or the document is being edited live (a collaborative lock), the write returns `blocked` or `needs_decision`. This is a normal result, not an error.
   - The lock is re-checked before every write.
5. **`finish_work`** commits anything open, releases every lock and returns a report: commits, documents changed, folders created, and documents skipped with the reason.

### Safeguards

The server checks these before anything reaches Heretto:

- **XML content** must be well-formed UTF-8, without control characters or a non-UTF-8 encoding declaration. External DTDs are never fetched, and entity declarations are refused.
- **File and folder names** may use letters, digits, spaces and `. _ - ( ) [ ]`, and must not already exist in the folder.
- **IDs** must be plain Heretto IDs, so they can't redirect a request to another endpoint.
- **Reasons** can't contain lines that look like the provenance lines. Titles, tickets and the client name must be single lines.
- **Tool arguments** are checked against each tool's schema: unknown arguments are rejected, and every value has a length or size limit.
- **Search** returns at most 100 results per page. Content and bundles over 5 MB aren't returned in a tool result.
- **Scopes** naming a branch or repository that doesn't exist stop startup, so a typo can't leave a restriction unapplied.

**Comments and suggestions are kept.** Heretto anchors each comment and tracked change in the content with `<?ezd-review-start ...?>` and `<?ezd-review-end ...?>` processing instructions. A content write that would remove or alter any of them is refused, naming whose comment or suggestion would be lost, so an agent's rewrite can't silently delete a reviewer's work. The check uses the content as it is after the lock is taken. New anchors an agent adds must be well-formed and in its own account's name. Draft comments by other people are protected the same way: they can't be removed or reworded, only resolved by changing their disposition.

After every write, the server reads back Heretto's validity and broken-link flags. A write that makes a document invalid, or introduces broken links, is reported in the result and in the `finish_work` report under `validation_issues`.

## Files

Agents write text documents (DITA, maps, XML, SVG, Markdown) with `create_document` and `update_document_content`. Images, PDFs and videos are uploaded from the local disk with `upload_file` and `replace_file`, which read only from the folders in `HERETTO_UPLOAD_DIRS`:

```env
HERETTO_UPLOAD_DIRS=/Users/me/docs-assets,/Users/me/screenshots
```

- **Off by default.** Without `HERETTO_UPLOAD_DIRS` the upload tools aren't listed, so an agent can't send arbitrary local files to Heretto.
- **Inside the folders only.** Paths must be absolute. `..` and symlinks can't lead outside the folders, and hidden files and folders (such as `.env` or `.git`) are refused. Files are limited to 50 MB.
- **Types come from names.** The extension sets the type, never the agent, and binary files must match it: a JPEG named `.png` is refused. Supported binary types are PNG, JPEG, GIF, WebP, PDF and MP4. `replace_file` only takes a file of the same type.
- **Uploads are writes,** with the same policy checks, locks, commits and reasons as any other write. Denying `create_document` also denies `upload_file`, and denying `update_document_content` denies `replace_file`.

Reference an uploaded image from a topic by its path, as with any other file, for example `<image href="images/panel.png"/>`.

## Style Guide

Set `HERETTO_STYLE_GUIDE` to a Markdown style guide, and agents can ask for the rules that apply to what they're writing with `get_style_rules`, for example `about: "task"`, `"shortdesc, image"` or a rule ID such as `"TASK-CMD"`. The server tells agents to read the relevant rules before writing or reviewing, and reviewers cite rule IDs in their draft comments.

The guide's format is simple: each `##` section has an `Applies to:` line listing topic types and elements (`all` for every topic), and each rule is a list item starting with an ID, like `- **[TASK-CMD]** Each cmd is one imperative sentence.` See [`examples/style-guide.md`](examples/style-guide.md), whose rules can all be checked by a program. The file is read on each request, so edits take effect at once. The tool only reads that file; it never contacts Heretto.

## Publishing

Agents can publish a map and check the result: `list_publishing_scenarios`, `publish`, `get_publish_job` (with `wait_seconds` to wait for the job) and `download_publish_output`, which unpacks the output (for example the PDF and DITA-OT logs) under `HERETTO_STATE_DIR/publish/<job-id>/` and lists any errors from the logs.

- **Off by default.** Only the scenario IDs in `HERETTO_PUBLISH_SCENARIOS` can be run, and the tools aren't listed without it. Some scenarios deploy content (for example to a help site), so allow them one by one; a DITA-OT PDF scenario is a safe start.
- **Policy:** publishing needs write access where the map is; checking jobs and downloading output need read access there.
- **Parameters** are checked against the scenario's own list and allowed values before the job starts.

## Agent Identity and Local State

Writing requires `HERETTO_AGENT_ID`, a short name for the agent that is recorded on every commit.

**Use one Heretto account per agent.** The server can't tell two sessions on the same account apart, so it treats a lock as its own only if it recorded taking it. A lock held by the same account from anywhere else (another agent, or a person signed in as that account) is treated as someone else's.

The server also refuses to start a second process with the same account on one machine. It can't detect sharing across machines.

The server keeps local state in `HERETTO_STATE_DIR` (default `~/.heretto-ccms-mcp`):
- **A journal of open commits and held locks.** After a crash, the next start finalizes the commits (Heretto has no way to abandon one) and then releases the locks. A commit Heretto reports missing, or still refuses after three starts, is abandoned and reported; its changes may be live without a history entry.
- **An audit log per unit of work,** in `work/<work-id>.jsonl`. It records every write, block and successful read made during the work, with reasons and commit ids. Long values are shortened.

## Usage with Claude Desktop

Add this to your Claude Desktop configuration:

```json
{
  "mcpServers": {
    "heretto-ccms": {
      "command": "heretto-ccms-mcp",
      "env": {
        "HERETTO_ORG": "your-organization",
        "HERETTO_ACCOUNT": "agent-account@example.com",
        "HERETTO_API_TOKEN": "your-api-token",
        "HERETTO_AGENT_ID": "docs-bot",
        "HERETTO_ACCESS": "write",
        "HERETTO_WRITE_PATHS": "branch/repository/documents/agent-sandbox"
      }
    }
  }
}
```

Leave out the last three variables for a read-only connection.

Use the full path to the installed command, e.g. `/path/to/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp`, if your client can't find it on `PATH`. Alternatively set `"command"` to the virtual environment's Python with `"args": ["-m", "heretto_ccms_mcp"]`.

For Claude Code, the equivalent is:
```bash
claude mcp add heretto-ccms -e HERETTO_ORG=your-organization \
  -e HERETTO_ACCOUNT=agent-account@example.com -e HERETTO_API_TOKEN=your-api-token \
  -- /path/to/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
```

## Available Tools

### Units of Work

#### begin_work
```
Arguments:
- title: Short name for the work
- intent: What you are trying to achieve and why
- kind: Optional work type configured in the policy
- ticket: Optional ticket or request this work is for

Returns: work_id and the rules in force (locking, protected documents, allowed metadata values)
```

#### current_work
```
Returns: open change, commits, documents changed, documents skipped, locks held
```

#### finish_work
```
Arguments:
- summary: What was done, and anything a reviewer should know

Returns: report with commits, documents changed, folders created and documents skipped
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
Retrieve document content.
```
Arguments:
- document_id: UUID of the document

Returns: Document content: text, an image (PNG, JPEG, GIF, WebP), or base64 for other binary files
```

#### create_document
Create a new document in a folder.
```
Arguments:
- folder_id: UUID of parent folder
- name: Document filename; its extension sets the type (.dita, .ditamap, .xml, .svg, .md, .txt, ...)
- content: Document content (text; for binary files use upload_file)
- metadata: Optional object of metadata key-value pairs, e.g. {"status": "draft"}
- reason: Why the document is being created (the commit message)

Returns: {"status", "document_id", "commit_id", "revision_recorded"}
```

#### update_document_content
Update content of existing document.
```
Arguments:
- document_id: UUID of document
- content: New content (text documents only; for binary files use replace_file)
- reason: Why this change is being made (the commit message)
- if_locked: "wait" or "skip", only after a needs_decision result

Returns: {"status": "committed" | "staged" | "blocked" | "needs_decision", ...}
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

Returns: {"status", "document_id", "commit_id", "revision_recorded"}
```

#### replace_file
Replace an uploaded file with a local file of the same type. Only listed when `HERETTO_UPLOAD_DIRS` is set.
```
Arguments:
- document_id: UUID of document
- path: Absolute path of the file, inside an upload folder
- reason: Why this change is being made (the commit message)
- if_locked: "wait" or "skip", only after a needs_decision result

Returns: {"status": "committed" | "staged" | "blocked" | "needs_decision", ...}
```

#### update_metadata
Update document metadata fields.
```
Arguments:
- document_id: UUID of document
- metadata: Object of metadata key-value pairs (values must be allowed by the policy)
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
Heretto stores comment text, replies and resolved state outside the content, and the public API doesn't expose them, so this lists *where* comments are, not what they say.

#### suggest_change
Propose a text change as a tracked change. Only the words that differ are marked, and the rest of the document is unchanged, so reviewers accept or reject exactly that change in Heretto's editor.
```
Arguments:
- document_id: UUID of the document
- find: Exact text, within one element and without markup, matching exactly once
- replace_with: New text (plain; empty deletes)
- reason, if_locked: as for other writes

Returns: the write result plus {"id", "deleted", "inserted"}
```

#### resolve_suggestion
Accept or reject one tracked change by its id from `list_reviews`. Accepting keeps inserted (or moved-to) text and drops deleted (or moved-from) text; rejecting does the opposite. Only that suggestion's anchors are removed; every other comment and suggestion is still protected.
```
Arguments: document_id, suggestion_id, action ("accept" or "reject"), reason, if_locked
```

#### add_draft_comment / resolve_draft_comment
Leave a DITA `<draft-comment>` (kept in the content, left out of published output) after exact text, or change one's disposition.
```
add_draft_comment: document_id, find, comment, reason → write result plus {"comment_id"}
resolve_draft_comment: document_id, comment_id, disposition (open, accepted,
  rejected, completed, deferred, duplicate), reason
```
Other people's draft comments can't be removed or reworded by any write; changing the disposition is how one is resolved.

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

### Version Control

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

Returns: Search results with facets and metadata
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
2. checkout_document to lock the topic and read its current content
3. update_document_content with the new content and a specific reason
4. update_metadata to set status "in_review", with a reason
5. finish_work with a summary; the report lists every commit and anything skipped
```

### Find where a document is used
```
Use get_inbound_links with the document's UUID to see all places it's referenced
```

## Roadmap

Planned work is in [`docs/ROADMAP.md`](docs/ROADMAP.md): pausing and resuming work, content quality and preservation checks, and impact analysis.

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

### The server won't start
It stops with a message on stderr, rather than starting with weaker protection, when:
- a `HERETTO_*` variable or env-file key is unknown, or a policy variable is set but empty;
- `HERETTO_BASE_URL` isn't a plain `https://` address, a path setting isn't absolute, or `HERETTO_UPLOAD_DIRS` names a folder that doesn't exist;
- the Heretto instance is older than `2026.xx.xx`;
- the policy is invalid, or a scope names a branch or repository that doesn't exist;
- write access is configured without `HERETTO_AGENT_ID`;
- another server process is already running for the same account on this machine;
- the local journal in `HERETTO_STATE_DIR` is corrupt.

### Authentication Errors
- Verify your organization name is correct
- Ensure your token hasn't expired
- Check that `HERETTO_ACCOUNT` is the account the token belongs to

### Connection Errors
- Verify network connectivity
- Check if using a custom Heretto domain
- Ensure firewall allows HTTPS connections

### API Errors
- Check document/folder UUIDs are valid
- Ensure you have permissions for the operation
- Verify branch names exist

## License

MIT — see [LICENSE](LICENSE).

## Support

For issues with:
- This MCP server: [Create an issue in this repository]
- Heretto CCMS API: Contact Heretto support
- MCP protocol: See [MCP documentation](https://modelcontextprotocol.io)