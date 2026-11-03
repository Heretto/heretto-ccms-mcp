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
- **get_document_content** - Retrieve document content
- **create_document** - Create new documents with metadata
- **update_document_content** - Update existing document content
- **update_metadata** - Update document metadata
- **get_document_bundle** - Download document with all dependencies as ZIP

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

### Search
- **search** - Full-text and metadata search with Lucene query syntax

## Requirements

- Python 3.11 or later
- A Heretto instance on the new platform, version `2026.xx.xx` or later. The server checks `/ezdnxtgen/api/version-info` at startup and refuses to run against older (`26.xx.xx`) instances.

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
HERETTO_ACCOUNT=your.email@example.com
HERETTO_API_TOKEN=your-api-token

# Optional
HERETTO_BASE_URL=https://custom.heretto.com  # https only; default: https://{HERETTO_ORG}.heretto.com
TIMEOUT=30                                   # HTTP timeout, seconds
```

### Getting Your API Token

1. Log in to your Heretto CCMS instance
2. Navigate to: `https://{your-org}.heretto.com/tools/token-management/tokens.xql`
3. Create a new token and save the credentials securely
4. Set `HERETTO_ACCOUNT` to the account the token belongs to (its login email) and `HERETTO_API_TOKEN` to the token

## Safety Policy

The server enforces a safety policy on every API call. **By default it is read-only**: write tools are hidden and refused. A refused call returns an error naming the rule that blocked it, and nothing is changed in Heretto. (Checking a scoped write may first read the target's location.)

> See [`docs/SECURITY.md`](docs/SECURITY.md) for the full safety model and its known limits.
>
> **Trust boundary.** The policy is a guardrail against a *mistaken* agent, not a security boundary against a *malicious* one. It runs on the agent's machine, next to the API token. An agent that can read the server's environment, or run its own HTTP requests, can bypass it. Grant the account itself only the permissions it needs in Heretto, and don't give agents with shell access a token they shouldn't have. A hosted MCP server, with credentials that never reach the agent's machine, is planned.

Policy decisions on requests are logged to stderr, for example `policy DENY add_lock main/docs/documents/a.dita`. The server refuses to start if the policy is invalid, a variable is unknown, or a policy variable is set but empty, so a typo or an unset substitution can't silently widen access.

### Paths

Scopes are repository paths in the form `{branch}/{repository}/documents/...`, which is the `xmldb-uri` of a folder. The full search form `/db/organizations/{org}/repositories/{branch}/...` is accepted too. Paths match on whole segments: `docs/sandbox` covers `docs/sandbox/a.dita` but not `docs/sandbox-old`.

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

By default agents may set `status` only to `draft` or `in_review`, so they can't approve or publish their own work. These are stored values, not the labels the UI shows (for example `draft` is shown as "Draft"). Statuses are customizable per Heretto organization, so set `[metadata.allowed]` to match yours. Field names are matched case-insensitively. Without validation, an invalid value is accepted by the API and the document's status then shows as "None" in the UI.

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
4. **Locks.** Before writing an existing document the server takes an exclusive lock, which makes the editor read-only for everyone else. The order is lock → write → finalize the commit → release, so the revision exists before anyone else can edit.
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

After every write, the server reads back Heretto's validity and broken-link flags. A write that makes a document invalid, or introduces broken links, is reported in the result and in the `finish_work` report under `validation_issues`.

## Agent Identity and Local State

Writing requires `HERETTO_AGENT_ID`, a short name for the agent that is recorded on every commit.

**Use one Heretto account per agent.** Heretto keeps different accounts out of each other's locked documents. Within one account it can't tell sessions apart, and lock tokens change over time. So the server treats a lock as its own only if it recorded taking it. A lock held by the same account from anywhere else (another agent, or the account owner in the editor) is treated as someone else's.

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
        "HERETTO_ACCOUNT": "your.email@example.com",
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
  -e HERETTO_ACCOUNT=your.email@example.com -e HERETTO_API_TOKEN=your-api-token \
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

Returns: Document content (text or base64 for binary)
```

#### create_document
Create a new document in a folder.
```
Arguments:
- folder_id: UUID of parent folder
- name: Document filename
- content: Document content
- mime_type: MIME type (default: application/xml)
- metadata: Optional object of metadata key-value pairs, e.g. {"status": "draft"}
- reason: Why the document is being created (the commit message)

Returns: {"status", "document_id", "commit_id", "revision_recorded"}
```

#### update_document_content
Update content of existing document.
```
Arguments:
- document_id: UUID of document
- content: New content
- mime_type: Only used if the document has no stored MIME type; the stored type is always kept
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
Search for content using Lucene query syntax.
```
Arguments:
- query: Lucene query string
- folders: Optional array of folder URIs to search
- metadata_filters: Optional object mapping field names to arrays of values,
  e.g. {"status": ["Draft", "Final"]}
- start_offset: Pagination start (default: 0)
- end_offset: Pagination end (default: 20; at most 100 results per page)
- sort: RELEVANCE (default), FILENAME_ASC/DESC, LAST_MODIFIED_ASC/DESC,
  TITLE_ASC/DESC, CREATED_ASC/DESC, CONTENT_TYPE_ASC/DESC, STATUS_ASC/DESC
- search_type: FILES_ONLY (default), FOLDERS_ONLY, or FILES_AND_FOLDERS

Returns: Search results with facets and metadata
```

## Example Usage

### Search for topics containing "installation"
```
Use the search tool with query "installation" and search_type "FILES_ONLY"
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
- `HERETTO_BASE_URL` isn't a plain `https://` address, or a path setting isn't absolute;
- the Heretto instance is older than `2026.xx.xx`;
- the policy is invalid, or a scope names a branch or repository that doesn't exist;
- write access is configured without `HERETTO_AGENT_ID`;
- another server process is already running for the same account on this machine;
- the local journal in `HERETTO_STATE_DIR` is corrupt.

### Authentication Errors
- Verify your organization name is correct
- Ensure your token hasn't expired
- Check that `HERETTO_ACCOUNT` matches the token owner's email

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