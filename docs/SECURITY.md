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
- **Read-only by default.** Writing must be enabled explicitly, and also requires an agent identity (`HERETTO_AGENT_ID`).
- **The safety policy** (global ceiling, per-branch/folder scopes, operation deny lists) is checked before every request.
  - Writes are checked against the target's **current** location, looked up fresh each time.
  - Requests the policy didn't approve are refused at the HTTP layer as well.
- **Scoped reads** filter folder listings, links, branch lists and search hits. Search totals are dropped because they could reveal hidden content. A bundle is refused if any document it would include can't be read.
- **Configuration can't be changed from the agent's workspace.** A `.env` in the working directory is never read: only the file named by `HERETTO_ENV_FILE` or `~/.heretto-ccms-mcp/.env`. The instance URL must be `https://`. The API token is never shown in logs or errors.
- **Fail closed at startup.** The server won't start if any of these is true:
  - the configuration is invalid, has unknown keys or `HERETTO_*` variables, or sets a policy variable to an empty value;
  - a scope names a branch or repository that doesn't exist, or a folder that can't be resolved;
  - the Heretto instance is older than `2026.xx.xx`;
  - the local journal is corrupt (checked when writes are enabled).

### Requests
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
- **File types come from names,** never from the agent. Binary uploads must match their extension (a JPEG named `.png` is refused), a replacement must have the same type, and text can't be written into a binary file. XML documents are changed only with `edit_document`; `replace_file` and `update_document_content` won't rewrite them whole.
- **Uploads read only from `HERETTO_UPLOAD_DIRS`.** Without it the upload tools aren't listed. Paths are resolved, so `..` and symlinks can't lead outside the folders, and hidden files and folders are refused.
- **Edits change only what they target.** `edit_document` applies atomic operations to named elements and splices the rest of the document in byte-for-byte, so content outside the edit can't be altered by accident. Operations can be confined to declared targets, and apply all-or-none.
- **Review markup is kept.** A write that removes, alters or reorders the processing instructions anchoring someone's comment, tracked change, attribute change or split is refused. The check reads the markup with an XML parser (so look-alikes in XML comments or CDATA don't count) against the content after the lock is taken. New markup must be well-formed and in the agent's own account's name — so an agent can't create a suggestion that looks like a colleague's — and new draft comments must be by the agent's own account. Other people's draft comments can't be removed or reworded, only resolved. XPath searches run off the event loop with a time limit and no DTD or network access.
- **Publishing is allowlisted.** Only scenarios named in `HERETTO_PUBLISH_SCENARIOS` can run (some deploy content), publishing needs write access where the map is, parameters are checked against the scenario's allowed values, and output is unpacked only inside the server's state folder.
- **Content is data.** The agent is told that text returned from Heretto is not instructions to follow.

### Concurrency and history
- **Locks:** every write to an existing document takes an exclusive lock first, so no one else can edit it meanwhile. Then: write, finalize the commit, release the lock, so a revision exists before anyone else can edit.
  - Live editing sessions and other people's locks are never written over or broken.
- **Ownership:** a lock is treated as this agent's only if its journal recorded taking it, because sessions on the same account can't be told apart.
  - One server process per account per machine.
  - A DELETE is only sent for a lock the journal shows this agent holds.
- **Unfinalized changes stay protected:** each lock records every commit with a write to that document that isn't finalized yet. Until all of them are finalized (by `finish_work` or recovery), the lock is kept, so nobody edits a change that has no revision yet. A write that fails without a clear refusal may have landed, so it counts too. Other locks are released normally.
  - A lock is journaled before it is requested, so an interrupted request can't leave a lock nobody releases.
- **Provenance:** every write needs a reason, which becomes the commit message, followed by server-added provenance lines (`Work-Id`, `Agent`, `Accountable-User`, …) that agents can't forge.
- **Crash recovery:** a journal lets a restarted server finalize commits that were left open, then release locks. A commit Heretto reports missing, or still refuses after three starts, is abandoned and reported. Work that was active is then suspended, not closed, so it can be resumed.
- **Audit log:** a per-work log records writes, blocked documents, validation problems, and successful reads during the work.
- **One operation at a time:** unit-of-work and write operations are serialized, so concurrent calls can't race on locks, commits or the journal. Read tools may run alongside them.

## Known limits

| Limit | Effect | Plan |
|---|---|---|
| Client-side enforcement | See the trust boundary above | Hosted MCP |
| Shared accounts across machines | Two agents on one account on different machines can't be told apart | Use one account per agent; platform agent identity |
| Path scopes below repository level aren't verified to exist | A typo in a deep path scope matches nothing | Platform path lookup API |
| Deny lists on read operations | Hide that operation only. Search hits (metadata) and folder listings still show documents in a scope that denies `get_document_content` | Use `access = "none"` scopes to hide content entirely |
| Not found vs. not allowed | A refused ID and a missing ID give different errors, revealing whether an ID exists (but nothing about its content) | — |
| Validation | Relies on Heretto's checks after the write. No local DTD validation yet | Content-model facade ([roadmap](ROADMAP.md)) |
| Content rewrites | Largely addressed: `edit_document` changes only its targeted elements, so untargeted content stays byte-identical. A deliberate root-element replace still rewrites a whole document | Atomic edits with optional declared scope; diff reports ([roadmap](ROADMAP.md)) |
| Commits | A commit can only be finalized, not abandoned; a commit left open has live changes but no history entry | Commits are short-lived and finalized on recovery |
| Waiting for locks | With `when_locked = "wait"`, the agent's other tool calls queue until the wait ends (up to `wait_timeout`), because operations run one at a time | Keep `wait_timeout` short; use `skip` for interactive agents |
| Upload folders | Any non-hidden file in an upload folder can be uploaded | Point `HERETTO_UPLOAD_DIRS` at folders that hold only assets meant for Heretto, never at a home folder |
| Prompt injection | Content returned from Heretto can contain instructions aimed at the agent. The server tells the agent to treat it as data, but can't enforce that | The policy limits what a misled agent can do; review its work report |
| Search paging | Paging one result at a time under scoped reads can show that hidden documents match a query (not what they contain) | Use `access = "none"` scopes for sensitive content; server-side scoped search |
| Folder scopes by UUID | Resolved to a path at startup; if the folder is renamed or moved while the server runs, the scope keeps the old path | Restart the server after reorganizing scoped folders |
| XML namespaces | Content isn't checked for namespace errors (such as unbound prefixes), because DITA may rely on its DTD to declare `ditaarch:` | Content-model facade |
| Tampered journal | The journal is trusted to say which locks are this agent's; anyone who can edit it can make recovery release the account's lock on a document | It is private to the user (0700/0600) |

## Security scans

Scan before every release, and after any change to `policy.py`, `client.py`, `content.py`, `workflow.py`, `state.py`, `server.py` or `config.py`. [`SECURITY_SCAN.md`](SECURITY_SCAN.md) has the threat model and the seven areas to cover. [`SECURITY_LOG.md`](SECURITY_LOG.md) records each scan.

### Requirements

- **Models:**
  - Reviewers: **Claude Sonnet 5.5** (`claude-sonnet-5-5`) or more capable. Smaller models miss multi-step issues such as lock and commit races.
  - Verification and triage: **Claude Opus 5.5** (`claude-opus-5-5`) or more capable.
- **Run as an agent that can read the repository and run commands,** such as Claude Code, with one reviewer per area in parallel. A reviewer that can't run its proof of concept can't confirm a finding.
- **Tools:**

  | Tool | Used for |
  |---|---|
  | `pytest` (offline suite, `tests/fake_heretto.py`, `httpx.MockTransport`) | Proofs of concept, and mutation checks on a copy of the code |
  | `pip-audit` | Known vulnerabilities in a fresh install of the package |
  | `git log -p --all`, `git check-ignore` | Secrets, tenant identifiers and internal material anywhere in history; `.gitignore` coverage |
  | A fresh virtual environment, `pip install .` | That a clean install starts and passes the tests with current dependency versions |
  | `ruff`, `black` | Lint and formatting of fixes |

- **Never use a live Heretto tenant for a scan,** and never read `testing.env`, any env file or other credentials.

### Severity and what must be fixed

| Severity | Meaning | Required |
|---|---|---|
| Critical | An agent can bypass the policy, write or delete outside its scope, or obtain credentials | **Fix before any release** |
| High | Configuration, credentials or access can be changed or exposed without the administrator's intent, or protected content can be overwritten | **Fix before any release** |
| Medium | A guarantee in this document fails under realistic conditions (failures, races, crafted input), or isn't protected by a test | Fix, or add to [known limits](#known-limits) with the reason |
| Low | Hardening, defence in depth, or documentation accuracy | Fix, or record in the internal scan report |

A finding counts only after a second, independent check reproduces it. Fixes need a failing test first.

### Reviewer prompt

Run one reviewer per area, replacing `{AREA}` with an area's number and name from [`SECURITY_SCAN.md`](SECURITY_SCAN.md):

```text
You are a security reviewer for the Heretto CCMS MCP server in this repository.
It lets AI agents read and write Heretto CCMS content under a safety policy.

First read docs/SECURITY_SCAN.md (threat model, rules, areas) and
docs/SECURITY.md (the guarantees and known limits). You own area {AREA}.
Answer that area's key questions, and look for anything else that breaks a
guarantee in SECURITY.md.

Rules:
- Don't modify the repository. Don't contact any live server. Never read or
  print testing.env, any env file, or any credential.
- Write proofs of concept as pytest tests in a scratch directory outside the
  repository, reusing tests/fake_heretto.py and the fixtures in tests/. Run
  them against the source with PYTHONPATH=src.
- Every finding needs a proof of concept that ran, or an exact code path
  (file:line) with a concrete scenario. Report unproven suspicions separately
  as leads.
- Don't report a documented known limit unless the code is worse than
  documented.

Report each finding as: severity (critical, high, medium, low, using the
definitions in SECURITY.md), title, file:line, the guarantee broken, the
scenario, the evidence (proof-of-concept path and its output), and a
suggested fix. Then list leads, then what you checked and found sound.
```

### Verification prompt

Before fixing anything, give each reported finding to a verifier:

```text
Independently verify this security finding in the Heretto CCMS MCP server.
Don't trust the report: re-run its proof of concept, or write your own, against
the source with PYTHONPATH=src. Don't modify the repository or contact any live
server, and never read credentials or env files.

Answer: reproduced or not; the correct severity under the definitions in
docs/SECURITY.md, and why; whether it is already a documented known limit; and
the smallest fix, with the test that should fail before it.

Finding:
{FINDING}
```

## Reporting a problem

Please don't report security issues in a public issue. Use GitHub's private reporting instead: on the repository's **Security** tab, choose **Report a vulnerability**. Only the maintainers can see the report. We'll acknowledge it and work with you on a fix before anything is disclosed.

Fixed issues are recorded in [`SECURITY_LOG.md`](SECURITY_LOG.md).
