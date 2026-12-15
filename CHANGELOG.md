# Changelog

## 1.0.0 (2026-12)

The first release: an MCP server that lets AI agents (Claude Code, Claude
Desktop, and other MCP clients) research and change content in Heretto CCMS,
within limits an administrator sets, with every change attributed, reviewed
and recorded.

### Install
- **Claude Desktop:** the extension (`heretto-ccms-1.0.0.mcpb`). Its form
  only connects (organization, address, account, token). Claude Desktop
  installs Python and the dependencies.
- **The settings page:** a local page in your browser that sets everything
  else, with your branches, folders and statuses read from Heretto: a
  ready-made setup or your own, where Claude works and at what level, and how
  it works. It can also connect your apps (see below). Open it
  with "open Heretto settings" in a chat, or `heretto-ccms-mcp configure`
  (`--env-file` names the settings file, when a client's server reads another
  one; clients without the panel get the exact command from Claude).
- **Claude Code and other apps:** install the package and register the
  server (see the [README](README.md#quick-start)). The settings page
  connects Claude Code, Codex, Cursor, VS Code (GitHub Copilot), Gemini CLI
  and Windsurf, after a backup of the app's file; REFERENCE has each app's
  setup by hand ([Other apps](docs/REFERENCE.md#other-apps)). ChatGPT and
  Claude on the web need an MCP server on the internet, planned after 1.0.
- The API token can be kept in the system keychain (macOS Keychain, Windows
  Credential Manager, Linux Secret Service) instead of a settings file.

### Identity and accountability
- **You are accountable for the agent's work.** You enter your own Heretto
  username (`HERETTO_USER`, always required). By default, your account is
  used for API calls. Optionally, set `HERETTO_AGENT_ACCOUNT` for a
  dedicated agent account. Every commit names the agent (`Agent`) and the
  account; with a dedicated agent account, the commit also names you
  (`User`). Never one account for several agents or people.

### Your content and other people's
- **Levels per place.** Each branch or folder where Claude may change content
  has a level for other people's content (read only, comment, suggest, edit
  after asking, or edit) and says whether Claude may create content there
  (yes, after asking, or no). In settings files and profiles: `place:level`, for example
  `HERETTO_WRITE_BRANCHES=agent-work,staging:suggest`.
- **Claude's own drafts stay clean.** A document that Claude's account owns
  and that is still a draft (`HERETTO_OWN_STATUSES`) is edited directly,
  whatever the level: no tracked changes or comments on its own work. Once
  it is handed on (for example set to In Review), the place's level applies.
- The access picker sets a level and creating for each location it narrows.

### Setups and profiles
- Five documented setups, from the least access to the most: Researcher
  (the default, read-only), Reviewer, Sandbox author, Branch author and
  Trusted maintainer ([docs/SETUPS.md](docs/SETUPS.md)).
- **Profiles:** one TOML file defines a whole setup (`HERETTO_PROFILE`, or
  the settings page's Setup). The five setups are built-in profiles, with
  copies in `examples/profiles/`. Other settings can only narrow a profile.
- **A team's own extension:** `desktop-extension/build.py --profile ...
  --name ...` builds a Claude Desktop extension with a profile built in. The
  profile is always selected, and authors cannot choose another setup in the
  form ([docs/DEPLOYING.md](docs/DEPLOYING.md)).
- **Suggestions-only mode** (`HERETTO_SUGGEST_ONLY`, `suggest_only` in a
  policy file or profile, or in the settings page): every change is a
  tracked change or a comment for a person to accept. Direct edits, new
  documents, uploads, metadata changes, resolving suggestions, publishing and
  localization jobs are refused, unless the settings let Claude ask the
  person for a direct change.

### Reading and research

- **Short search results:** each hit is a summary (id, name, path, title,
  status and so on), not Heretto's 1.3 KB of nested fields.
- **Keys:** `find_key` finds where a key is defined, in a map and its
  submaps (search can't find keys).
- **Share links:** `get_share_links` gives links that open a set of files
  or folders in Heretto CCMS, for summaries, work reports and tickets.
- Search one branch or folder by keywords, metadata and dates; read
  documents by element handle, as an outline, or by XPath or text.
- Trace reuse and impact: dependencies, inbound links, `analyze_impact`,
  and a "used by" note in every edit to shared content.
- Review panel comments and suggestions (as threads, with replies), Heretto's
  quality and insights reports, localization status and jobs, templates, and
  the organization's statuses and content types.

### Changing content
- **Units of work** (`begin_work` … `finish_work`) on a named branch: every
  write is attributed to the work, committed with its reason, and listed in a
  report for the reviewer. Work can be paused and resumed.
- **Granular edits** (`edit_document`): insert, replace, move or remove
  elements, text and attributes by handle, directly or as tracked changes.
  Every edit names its targets (or a `declare_scope` scope), and operations
  outside them are refused; topics and maps are never replaced whole. Attribute changes can be proposed as an
  element replacement that reviewers can resolve in Heretto's editor, also
  on an element that holds Review panel comments (they stay on the old
  element, as in the editor).
- **Review, as in Heretto's editor:** suggestions get Review panel cards;
  agents comment, reply on suggestions, and resolve, reopen or archive
  comments; accepting or rejecting a suggestion closes its card. The review
  tools are on whenever writing is on; each can be turned off.
- **Whole-topic comments** (`add_topic_comment`, beta, experimental): a
  Review panel comment on a whole document, with no anchor in the content.
  It needs no lock, so it works while someone else has the document locked.
  Heretto has no document-level comments, so its Review panel shows these as
  "Not in content"; their text starts with `[Whole topic]`, and
  `list_comments` marks them `whole_topic`.
- New documents (from content or from the organization's templates),
  metadata, folders, and files: images, PDFs and video keep their real type.
- Publishing with allowed scenarios (beta), with the build's error lines when
  a job fails. `publish` can publish a map's translation (`locale`); the
  question to the person names the language, and an answer for one language
  doesn't cover another.
- New Review panel cards show at once in editors that have the document
  open (Heretto's editor otherwise shows them only after a refresh). Each
  card's history starts with "open" twice.
- SVG files are created as Heretto's web app creates them, so the PDF
  generator draws them.

### Safety
- A safety policy: read and write scopes by path and branch, operations
  allowed or denied, protected statuses, and allowed metadata values. Tools
  can be switched off. The beta tools (publishing, translation jobs and
  whole-topic comments) are off by default.
- Heretto's own rules are followed: each status's editing mode (for example,
  if your organization sets In Review to allow only suggestions, the agent can
  only suggest there), and configured statuses only.
- Locks are respected (skip, ask or wait), review markup and others' changes
  can't be dropped, malformed XML and missing DOCTYPEs are refused, and every
  write is read back (validation and broken links).
- The agent's connection (account, settings, where it may write) is shown at
  the start of work and in every refusal. After a refused sign-in, no process
  sends that token again for 40 minutes, so a stale token can't lock the
  account.
- **Repair mode:** settings the MCP server can't use (unknown names, empty
  values, a profile widened, a wrong token, an older Heretto) don't stop it.
  Claude gets only `open_settings` and says what to fix, so Claude Desktop
  users can fix their settings without a terminal.
- **Saved settings apply everywhere.** Every session checks the settings
  file at each call, so a change saved in one Claude Desktop session (chat,
  Cowork or Code) reaches the others. While work is open, what the new
  settings take away applies at once; what they add waits until the work ends.
- **Statuses come from Heretto; none is guessed** (from a beta tester).
  Changes don't start without the organization's configured statuses, and a
  status that the settings name but Heretto doesn't have stops them, with the
  list of real ones. Claude's own statuses default to the first status in
  Heretto's workflow that allows edits, and new documents get it (not
  Heretto's built-in `draft`, which many organizations don't offer). Claude
  may set any of the organization's statuses unless you limit them
  (`HERETTO_ALLOWED_STATUSES`, "Claude may set it" in the Statuses table). The built-in
  setups no longer protect `published`: Heretto's own per-status rules apply,
  and you choose what to protect. A status change is an edit, so it obeys
  the document's current status's rule. A status Heretto doesn't configure
  (other than its built-in `draft`) allows only suggestions and comments.
- **The settings page speaks its own language** (from a beta tester).
  Problems name the page's setups and fields, not profiles and `HERETTO_*`
  settings, and say what to do. When a setup is chosen, "Where Claude works"
  lists what it limits. A chosen status that Heretto doesn't have is marked
  "not in Heretto", with what to choose instead.
- **Allow, ask or deny.** Risky actions have a rule each, and "ask" makes
  the MCP server ask the person, never the model, and wait up to 5 minutes:
  in the app with MCP elicitation (Claude Code), else in a native dialog
  (macOS, Windows, Linux), else on a one-time local browser page, else the
  action is refused, naming the setting (`HERETTO_ASK_WITH` limits the
  ways). Answers: allow once, allow for this unit of work, or deny (final
  for the work). Every question and answer is in the audit log and the work
  report (`approvals`). Defaults (`HERETTO_ASK`, "When Claude asks" on the
  settings page): ask before resolving others' suggestions, archiving
  others' comments, rewriting a whole document, changing another branch
  during work, publishing and translation jobs; deny changes outside the
  places and uploads from outside the images folder (hidden files never).
  Places can be "Edit, ask first" (`place:ask`) and ask before creating
  (`?create`); suggestions-only mode can ask before a direct change; locked
  documents and the branch choice ask the person where possible. Settings
  only narrow a profile (deny, then ask, then allow), and asks never reach
  past a profile or the access picker. See
  [Asking the person](docs/REFERENCE.md#asking-the-person-approvals).
- **Names in the app's own approvals.** Apps that ask before a tool call
  (Claude Desktop) show only its arguments, so every document, map or folder
  ID comes with its file name (`document_name`, `map_name`, `folder_name`
  and so on), listed first. The server checks the name against the ID and
  refuses one that doesn't match; a call without a name still works.
- **Statuses**, on the settings page: one table of the organization's
  statuses, read from Heretto. For each, what Heretto's editor allows, what
  Claude may do (only stricter: ask first, suggest only, comment only or read
  only; `HERETTO_STATUS_RULES`, with read only as `HERETTO_PROTECT_STATUS`),
  whether Claude may set it (allow, ask first or deny;
  `HERETTO_ALLOWED_STATUSES`, `HERETTO_ASK_STATUSES`), and whether it is
  Claude's own. Below it, the content types Claude can create, with their
  templates. Read from Heretto each time the page opens; **Reload from
  Heretto** reads them again.
- Settings with an empty value (including `HERETTO_API_TOKEN`) are refused,
  so an empty token is never sent.
- See [docs/SECURITY.md](docs/SECURITY.md) for the threat model and the known
  limits.

### Hosted mode (beta)
`heretto-ccms-mcp serve --public-url https://…` runs the MCP server over
HTTPS for Claude apps that only take remote connectors, such as Claude in
Chrome's side panel. See [Hosted mode](docs/REFERENCE.md#hosted-mode-beta).
- **Sign-in through Claude** (OAuth with PKCE): the person signs in with
  their own Heretto email and API token, checked with Heretto once and never
  kept, or with Google Workspace. Only Claude's own addresses can register.
- **One person per server:** only `HERETTO_USER` can sign in, and the server
  works through `HERETTO_AGENT_ACCOUNT`. Approvals ask in a dialog on the
  computer that runs the server.
- Wrong tokens stop reaching Heretto after 3 in 40 minutes for an email, so
  nobody can lock the person's Heretto account through the sign-in page.

### Documentation
- [docs/GOVERNANCE.md](docs/GOVERNANCE.md): the principle behind the MCP
  server (autonomy is set by how much of the agent's work you can govern),
  what is checked, controlled and decided by people, the quality gates, and
  what is not possible yet.
- Rewritten in Simplified English and arranged from overview to reference:
  README, [docs/SETUPS.md](docs/SETUPS.md),
  [docs/DEPLOYING.md](docs/DEPLOYING.md),
  [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md),
  [docs/REFERENCE.md](docs/REFERENCE.md) (every setting and tool),
  [docs/TESTING.md](docs/TESTING.md) (a short trial for writers) and
  [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). `docs/QUICKSTART.md` is
  folded into the README.
- Corrected: edits are direct by default (tracked only when asked, when the
  place's level for others' content is Suggest, when a status requires it, or
  in suggestions-only mode); one complete list of
  beta tools; a second session on the same account starts normally (only one
  can have work open); the token belongs in the keychain or the file, never
  an empty line; `open_reviews` includes Review panel comments; `search`
  defaults to the work's branch; begin_work's `connection`; the agent's own
  account (never a person's) as a stated requirement; and argument
  references for the publishing, localization and style tools.

### Claude Code plugin (`dita-plugin/`)
DITA authoring and review skills, a reviewer agent, validation of new DITA
before it's written, and a review gate before work can finish. Works with the
plugin's own server or one you connect.

### Examples
- `examples/infodev-task/`: a kit for having an agent do one documentation
  ticket with its own settings and a headless browser, built from two real
  trials. **For supervised use:** the browser acts outside the MCP server's
  guardrails (see its README).
- `examples/profiles/` (the five built-in profiles), `examples/policy.toml`,
  `examples/style-guide.md`.

### Known limits
- Heretto's editor doesn't create Review panel cards for suggestions written
  through the API; the MCP server creates them itself.
- Identical file bytes keep the type Heretto first stored them with.
- An SVG created by an earlier version keeps its stored type when replaced,
  and the PDF generator may not draw it: upload it again as a new file.
- See [docs/SECURITY.md](docs/SECURITY.md#known-limits) for the full list.
