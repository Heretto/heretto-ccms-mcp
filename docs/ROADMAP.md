# Roadmap

Planned work for the Heretto CCMS MCP server, beyond what is already built: safety policy, units of work, granular commits, lock handling, provenance, and recovery. Items marked **[needs planning]** have open design questions, listed in their section, to settle before building.

This is the MCP-side plan. Many items stand in for platform capabilities on the agentic governance roadmap: work-ids, quality-check APIs, semantic search and merge requests. Each section says what moves to the platform when that capability lands.

## To-do

### Now: cheap, high value
- [x] **Refuse malformed XML before writing.** Parse every XML write and reject it with the parser error.
- [x] **Validate file names before creating:** safe characters only, and no duplicates in the folder.
- [x] **Read back validation and link signals after every write** (`is-valid`, `validation-err-msg`, `__has_broken_links`). These are set at save time. Report *regressions* (valid → invalid, no broken links → broken links) in the write result and the work report. → [Quality](#2-protecting-content-quality)
- [x] **Protect attribute suggestions and split markers on every write.** Writes now keep, list and validate `ezd-review-change` attribute changes and `ct-split` markers, read with an XML parser.
- [x] **Atomic edits** (`edit_document`): read by handle (`read_document`) or query (`find_in_document`), confine to declared targets, edit with atomic operations, tracked or not, as one commit. Shipped. → [Atomic edits](#5-atomic-edits-and-collaborative-editing)
- [ ] **`analyze_impact` misses maps that include the topic.** In the REST-API-commits trial (2026-12-10) it listed only business/CAE documents for `UpdateDocumentContentMethod`, leaving out the Files submap and the internal Reference Guide map that both include it. Reproduce, then fix. → [Impact](#3-impact-analysis)
- [ ] **Update the findings doc for 2026.12.08.** The create POST now applies metadata in its body (`docs/internal/heretto-api-findings.md` and the comment in `client.py` say it's ignored; the follow-up metadata PUT stays, as it's harmless). Add: lock POST with an empty body → 500; content/metadata PUT without a Content-Type → 500; legacy `/repositories/` paths without a branch → 500. Source: `~/infodev-tasks/REST-API-commits/examples/RESULTS.md`.
- [ ] **Make Review panel cards appear live.** Tested 2026-12-11: content writes appear live in an open editor, but cards from `add_comment` and tracked changes only after a refresh. A status update sent after the anchor is saved (resolved → open) made the card appear live. Find the cleanest nudge (a same-status `open` update, if it emits the event), apply it after every new comment and suggestion card, and test suggestion cards.
- [ ] **Say who holds a collaborative lock.** When a write is skipped for a live-editing lock held by `SYSTEM`, say the document is probably open in the editor and name anyone in the session, if that can be read.
- [ ] **Clearer edit errors:** `add_comment` says when a match stops at inline markup; `insert_element` after an inline element says where it landed; `replace_text` says how many matches it found.
- [ ] **Read document history** (history drawer and activity feed entries, with commit messages), so agents can check what a commit recorded.
- [ ] **Infodev task template:** name target maps by link in the ticket; test plans list error tests for every endpoint and say "repeat the same body" for idempotency tests; `api.py` documents its form-encoded default.
- [ ] **Diff report on every content write:** what changed, what was removed, and changes to text and punctuation, compared with the checked-out copy. Returned to the agent and recorded for the reviewer.
- [x] **Pause and resume work** (`suspend_work`, `list_work`, `resume_work`), including surviving a restart. Shipped; on whenever writing is on. → [Continuity](#1-pausing-and-resuming-work)
- [x] **Impact analysis, step 1:** `analyze_impact`, covering the documents a change affects through reuse, links and maps, and in the `finish_work` report. Shipped; on by default. → [Impact](#3-impact-analysis)

### Next **[needs planning]**
- [ ] **Take over a document someone has open** (from the 2026-12-12 lock tests). A setting that lets the agent take its exclusive lock over a collaborative lock, so the editors go read-only. It applies everywhere, or per branch or folder (for example: always allowed in the person's own branch). Tested 2026-12-13 with the agent account: Heretto refuses both a lock POST over a collaborative lock and a DELETE of it (400 "You cannot add a lock when a lock from another user already exists"), so this needs a Heretto feature, or a role allowed to break locks (untested). Until then the agent can only wait, or ask the person to close the topic; see `docs/internal/editor-stale-copy-report.md`. Open questions: does the person get asked or told first, and is it ever allowed on other people's documents?
- [ ] **Several sessions on one agent account** (from 2026-12-13: a phone session was refused because this machine's session had work open). Today one process per account per machine holds a file lock over the shared journal (locks, open work, pending commits), and Heretto shows every lock as the account's, so sessions can't tell their locks apart. To allow parallel sessions and device switching: a journal per session, a shared record of which session took each lock (Heretto's lock tokens rotate even while held, so they can't identify a session), recovery only of dead sessions' work, and the server's own claim per document so two sessions don't edit the same document at once. Hosted mode needs this most: one server, many devices.
- [ ] **Guidance for smaller models and voice clients** (from 2026-12-13: a phone session by voice called `create_document` before `begin_work`). Options: each write tool's description says it needs `begin_work`; a first write without work starts one itself when the branch is unambiguous (title from the reason); a short getting-started prompt or resource. Measure with the agent e2e scenarios on Haiku and Sonnet before and after.
- [ ] **Hold the lock for the whole document job by default.** When the agent will make more than one edit to a document, keep the lock between edits instead of locking and unlocking each time. `[locking] hold = "work"` does this for the whole unit of work today; decide whether that becomes the default, or whether the agent declares a multi-edit job per document (and how long a lock may be held before people waiting are told).
- [ ] **Content model facade** (`ContentModel`): validation, plus what elements, attributes and values are allowed where, and element templates. One interface, backed by DTDs now and by Heretto's schema system later. → [Content model](#4-content-model-and-validation-facade)
- [x] **Declared change scope:** `edit_document` takes targets inline, or a `declare_scope` id; operations outside the scope are refused.
- [ ] **Content invariants:** IDs, links and reuse references, and protected elements (hazard statements, warnings) must survive unless the change is in scope.
- [ ] **Local DTD validation** with a configurable catalog, including customer specializations. Writes that would be invalid are blocked before they're sent. The [DITA plugin](../dita-plugin/README.md) does this for new documents with the standard DTDs; the server doesn't yet, and edits to existing documents aren't covered.
- [ ] **Automatic revert** (configurable) when a write introduces invalid content or broken links.
- [ ] **Relationships beyond reuse and links:** metadata and taxonomy relationships (subject schemes, shared keywords and classification) and terminology (glossary entries and where each term is used), in `analyze_impact` and as their own reads.
- [ ] **Candidate discovery** (`find_candidates`): from a description of a change (ticket, diff, feedback), rank which documents may need updating.

### Later **[needs planning]**
- [ ] **Anthropic directory listing.** Package the DITA plugin for submission to claude.ai/directory so enterprise customers can find and install it from the catalog. The `dita-plugin/` folder has `.claude-plugin/plugin.json` already; remaining work: add `homepage`/`supportUrl`/`documentationUrl` to the manifest, add `userConfig` for credentials, decide self-contained packaging (bundle source vs. publish to PyPI for `uvx`), validate with `claude plugin validate --strict`, and submit at claude.ai/directory/manage. → [Plugin packaging notes](#6-anthropic-directory-listing)
- [ ] **Schematron rules** configured per customer.
- [ ] **Terminology and style rules** (deterministic subset): banned and preferred terms, punctuation conventions.
- [ ] **Style guide and editorial guidance** as MCP resources or prompts the admin configures.
- [x] **Adversarial reviewer pattern:** a reviewer agent checks each change against its stated intent. Shipped as a subagent and review gate in the [DITA plugin](../dita-plugin/README.md), validated with real agents. MCP sampling remains an option.
- [ ] **Impact analysis with semantic search,** once the platform has it.

---

## 1. Pausing and resuming work

**The problem.** One agent can have only one active unit of work. If it has to switch to something else, it can either `finish_work` (which closes work that isn't really done) or abandon it. And a restart currently marks active work as interrupted and closes it.

**Status: shipped.** `suspend_work`, `list_work` and `resume_work` are on whenever writing is on, so work a restart interrupts can always be resumed and finished. As proposed, with these answers to the open questions: suspended work doesn't expire (up to 20 can be kept); only the agent account that suspended it can resume it; the note is the agent's, and the audit log keeps the full record. Changes by others are detected by content checksum, so metadata-only changes aren't reported.

**Proposal.**
- **`suspend_work(note)`:**
  - commits any open change group;
  - **releases all locks**, because holding them while paused blocks people for an unknown time (configurable);
  - records a resume note (what's done, what's next) and the checksum of every document the work touched.
- **`list_work()`** shows active and suspended work, with titles, notes and age.
- **`resume_work(work_id)`** makes it active again and reports **what changed while it was paused.** For each touched document whose checksum differs, it says someone else changed it, so the agent re-reads before continuing. Locks are taken again lazily, on the next write.
- **`begin_work`** while other work is active fails, suggesting `suspend_work`.
- **On restart,** work that was active becomes *suspended (interrupted)* and resumable, instead of being closed. Commits are still finalized and locks still released.

**Open questions.**
- Should suspended work expire? It's harmless locally, but the work report should flag that it's stale.
- Handoff: can a different agent resume someone else's suspended work? Probably not until there's a platform work-id and agent identity (Milestone 1/2). Until then, local state belongs to one agent.
- The resume note is written by the agent. Should the server also produce a summary from the audit log? The deterministic one is cheap, so probably both.

**Platform later:** a work-id makes suspended work visible and resumable from anywhere, including the hosted MCP.

---

## 2. Protecting content quality

Defense in layers. Each layer catches different failures, and only some are deterministic.

| Layer | Catches | Deterministic | When |
|---|---|---|---|
| Well-formedness | Broken XML | Yes | Before writing |
| DTD validation (local, with catalog) | Invalid structure | Yes | Before writing |
| Platform signals (`is-valid`, `__has_broken_links`) | Invalid structure (first error only), broken links | Yes | Right after writing |
| Precision edits | Accidental changes, by construction | Yes | When editing |
| Declared scope + invariants | Changes outside intent, dropped IDs/links/hazard statements | Yes | Before writing |
| Diff report | Removed or changed text, punctuation changes, for agent and reviewer | Yes (the report) / judgement (whether it's wanted) | Every write |
| Schematron, terminology rules | Customer structural and style rules | Yes | Before writing |
| Adversarial reviewer | Omissions, meaning changes, style | No | After a change or the work |
| Human review | Everything else | No | Before merge (Milestone 4) |

### Dropped and accidentally changed content

This is the hardest problem. The main lesson from research: **don't try to detect omissions after an agent has regenerated a document. Stop it regenerating the document in the first place.**

> **Superseded.** Points 1 to 3 below were the first design. What shipped is the atomic-edit design in [§5](#5-atomic-edits-and-collaborative-editing): `edit_document` with operations on elements by handle, and declared targets. They're kept for the reasoning.

1. **Precision edits by default.** `checkout_document` keeps the server's copy of the content. A new **`edit_document(document_id, edits, reason)`** applies:
   - **exact-text replacements,** where the text must match exactly once, the same pattern coding agents already use reliably;
   - **element operations by `@id`:** replace, insert before or after, delete, set attribute. DITA's IDs make this structure-aware.

   Everything not targeted stays byte-identical, by construction. The cost to agents is low, since they already work this way with code.
2. **Full rewrites are allowed but checked.** `update_document_content` stays available for new content and genuine rewrites, but every rewrite is compared with the checked-out copy:
   - **Normalize before comparing.** Heretto adds `class` attributes and changes whitespace on read, so the comparison has to ignore those, or every write looks like a total change.
   - **Diff report:** elements changed, added and removed; words removed; a word-level diff per changed element, with punctuation-only and whitespace-only changes flagged separately. It's returned in the write result, so the agent can notice and fix its own mistakes before finishing, and summarized in the work report for the reviewer.
3. **Declared change scope** [needs planning]. The agent says which elements it intends to change (IDs or XPaths, or "whole document" for a rewrite). Changes outside the scope are rejected with the diff. This turns "did the agent change something it shouldn't have" into a deterministic check, and it reports exactly what was unexpected.
4. **Invariants** [needs planning]. Some things must survive unless the declared scope includes them:
   - element IDs (other content links to them);
   - links and reuse references (`href`, `conref`, `keyref`);
   - configurable *protected elements*, e.g. `hazardstatement`, `note[@type='warning']`.
5. **Small grammar and punctuation changes** can't be judged automatically: sometimes they're wanted. So they're **surfaced, not blocked.** Outside the declared scope any change is a violation; inside it, the diff report lists punctuation and wording changes explicitly, so the reviewer can see them.

### Validation

- **Well-formedness** is checked on every write, starting now.
- **Platform signals** are read back after every write and only *regressions* are reported, since a document may already have been invalid. A setting will choose `report` (default) or `revert`, which writes the checked-out content back in a new commit with a reason explaining why.
- **Local DTD validation** [needs planning]: one backend of the [content model facade](#4-content-model-and-validation-facade). lxml with an XML catalog. Ship the standard DITA 1.3 DTDs (Apache-licensed via DITA-OT) and let admins add a catalog for specializations. Invalid writes are blocked with *all* errors, which is better than the platform's first error only, so the agent can fix everything in one pass.
- **Schematron** [needs planning]: lxml's ISO Schematron support, with rule files configured per customer. Results are reported as errors or warnings by rule severity.

**Open questions.**
- How did the other Heretto agents and skills do DTD validation: which catalog, and how were specializations distributed? Reuse that.
- Can the CCMS export an organization's DTDs and specializations, so admins don't have to maintain a copy?
- Key and `keyref` resolution needs map context. Is the platform's broken-link flag enough for keys, or do we need the map?
- Is "revert on regression" safe if a person edited between the write and the revert? (Only if the document is still locked by us, which per-change locking now guarantees.)

### Reviewer agent, style guides, guidance

- **Adversarial reviewer:** a second model checks each change, or the whole work, against its stated reason and intent: "Does this change do only what it claims? Is anything missing, or is the meaning different?" It's non-deterministic, so it adds to the deterministic checks rather than replacing them.
  - **Where:** as a pattern in the Claude Code skill (a reviewer subagent fed the MCP's diff report). Possibly also server-side through MCP *sampling*, which asks the client's model, once clients support it widely.
- **Style guides:** the admin configures style guide text and terminology lists. They're exposed as MCP resources and prompts, so every agent gets the same guidance.
  - The deterministic subset (banned and preferred terms, product name casing) runs as checks, like a small built-in Vale.
- **Recording results:** every check result goes into the work's audit log and report, as the verification record a reviewer, and later an auditor, relies on.

**Platform later:** quality-check APIs, controlled values and schema APIs (Milestone 3), the realtime validation API, and merge requests that aggregate check results (Milestone 4). The local checks then become a fast pre-check, and the platform becomes the authority.

---

## 3. Impact analysis

Two different questions:

**A. "Given this information, which documents should I look at?"** (discovery)
- Today: search (plain keywords, metadata and dates) plus links. Semantic search is a platform item.
- **`find_candidates(description, terms, folders)`** runs several searches (terms, synonyms, product and version metadata), merges and ranks the hits, and expands through links (maps containing the hits, topics they reuse). It returns a ranked list with *why* each document matched, so the agent and the user can judge it.
- This is mostly agent-driven today. The tool's value is consistency and one place to improve over time, for example swapping in semantic search when it ships.

**B. "I changed this document; what else might be affected?"** (ripple)

**Status: shipped** as `analyze_impact` and the `impact` section of the `finish_work` report. The inbound-links response gives the targeted element (`link-target`) but not the link type, so each linking document is read and classified (reuse, map, reference). Depth is 1 by default, at most 3, and at most 50 documents are reported. Not built: lock state per impacted document, and protected-status checks (writable reflects the policy's scopes only).

- This is deterministic from the link graph. **`analyze_impact(document_ids, depth)`** returns:
  - **reuse** (where `conref` and keys pull this content into other documents, so the change appears there too);
  - **references** (`xref`s pointing at changed or removed elements);
  - **maps** (which deliverables include it).

  For each impacted document it also gives status, lock state, and whether the policy allows this agent to change it.
- **`finish_work`** adds an *impact* section: documents that reuse or link to what changed but weren't touched, as "consider reviewing".
- **Removed or renamed element IDs** get special attention. If an element that others link to is removed, that's a broken reference waiting to happen, so it's tied in with the ID invariant above.

**Open questions.**
- Does the V1 inbound-links response say *what kind* of link each is (`conref`, `xref`, `topicref`, `keyref`) and which element it targets? The observed responses had `link-target` but no element type.
- How far should ripple go: direct links only, or transitively through maps? Probably configurable depth with a default of 1, since large repositories fan out quickly.
- Published-output impact (which outputs need republishing) needs the publishing APIs.

---

## 4. Content model and validation facade

**Goal.** Agents need to *ask* the content model, not just be told afterwards that they broke it:
- What can go here?
- Which attributes does this element take, and with what values?
- Is this move valid?
- Give me a valid skeleton of a `<task>`.

This becomes essential once agents edit through the collaborative editing integration. **Whatever we expose now must be servable by the CCMS API later,** without changing the tools agents use.

**How the CCMS does it today:**
- DTD, XSD or RNG schemas are compiled into a universal Saxon-based form.
- Heretto's own schema system sits on top. It validates and reports which operations are allowed (insert, append, remove, move and so on).
- The same code runs on the server and, transpiled to JS, in the editor.

The facade should mirror *that* system's vocabulary, since it's the long-term backend, rather than DTD concepts.

### Interface (backend-agnostic)

| Capability | Question it answers |
|---|---|
| `validate(document)` | Every error, with location, not just the first |
| `describe_element(element, context)` | Content model, attributes (type, required, default, enumerated values), documentation |
| `allowed_operations(document, at)` | Which elements can be inserted, appended or wrapped at a position; whether the node can be removed, moved or renamed |
| `check_operation(document, op)` | Would this specific edit (insert, append, remove, move, rename, set attribute) leave the document valid? |
| `element_template(element, context)` | A minimal valid instance to start from |
| `attribute_values(element, attribute)` | Enumerations from the schema, extended later with controlled values and taxonomy from the platform |

**Design rules:**
- **Positions** are addressed the way the Heretto engine addresses them, not with ad-hoc XPath, so edits planned against the facade replay directly against the platform later.
- **Documents** are identified by their doctype (DITA public IDs), so the backend resolves the grammar, including customer specializations.
- **`edit_document`** calls `check_operation` before applying each edit, so precision edits are checked against the content model as they're made, not only after.
- **Metadata rules fold into the same facade:** the current `[metadata.allowed]` lists become one backend of `attribute_values`, and the platform's controlled-values API another.

### MCP tools (thin wrappers)
- `get_content_model(element, doctype?)`
- `get_allowed_operations(document_id | content, at)`
- `get_element_template(element)`
- `validate_content(document_id | content)`

### Backends, in order of preference

1. **The Heretto schema engine itself, run locally.** If the transpiled JS build can be packaged, the MCP could run it in a small Node sidecar. Agents would get *exactly* the editor's behaviour (same validation, same allowed operations, same specialization handling), with nothing reimplemented. This is the strongest option if it's feasible.
2. **Heretto API.** A content-model endpoint backed by the same engine on the server. This is the end state, and also what the hosted MCP and collaborative editing integration would use.
3. **Local DTD (lxml + XML catalog).** The fallback that works today:
   - ships the standard DITA 1.3 DTDs; admins add catalogs for specializations;
   - `validate` comes straight from lxml, and lxml exposes element and attribute declarations for `describe_element` and `attribute_values`;
   - positional questions (`allowed_operations`, `check_operation`) are answered by trying the candidate edit and validating, which is correct but slower than a real content-model engine.

Selection would be by policy setting: `[content_model] backend = "dtd" | "heretto-js" | "heretto-api"`. Every backend must pass one shared conformance test suite, so they can be swapped safely.

**Open questions.**
- What does the Heretto schema system's API look like: operation names, how positions are addressed, response shapes? The facade should copy it.
- Can the JS build of the schema engine be packaged for use outside the editor (licensing, size, dependencies, a stable entry point)?
- Can the CCMS export an organization's compiled schemas, or its source DTDs, XSDs and RNGs plus catalogs, so local backends match the platform exactly?
- Templates: does the CCMS already have element templates (insertion templates in the editor) that we should reuse, rather than generating minimal instances?

---

## 5. Atomic edits and collaborative editing

**Goal.** Agents edit documents the way Heretto's collaborative editor does: through small atomic operations, with tracked changes as an option on the same operations rather than separate tools. The tools must work against today's REST backend and, later, against Heretto's collaborative editing system, so the backend can be swapped without changing what agents see.

**Status: shipped (REST backend).** `read_document`, `find_in_document`, `edit_document` (content and review operations, tracked or direct, with optional inline scope) and element handles are built and live-tested; the tracked-change engine is ported from the editor's own tests. Validated end to end with multi-agent authoring/review/publish scenarios.

**Follow-ups:**
- **Resolution history / `get_document_history`.** Resolving a suggestion removes its markup, so a later reviewer can't see what was done. The commit messages already hold each change's reason; a history tool would surface them without a new store.
- **Editor parity for attribute suggestions.** Heretto's editor shows tracked attribute changes but can't accept or reject them (only `resolve_suggestion` can). Platform work, tracked in the internal notes.
- **Collaborative backend.** An external client can't practically join the live OT session; the clean path is a platform endpoint that applies a batch of operations on the server for an authenticated user. Our operation set is designed to map onto it.
- **Local validation before writing** (the two-titles invalid case is only caught after the commit today) — see [Content model](#4-content-model-and-validation-facade).
- **Stateless handles** (carrying position + fingerprint) so the server needn't hold handle state, for a hosted/multi-instance deployment.

### How agents work

1. **Read narrowly.** `read_document` returns the whole document or one part of it; `find_in_document` takes XPath or plain text (there's no regular-expression option) and returns the matching fragments. Every element in a result carries a **handle**, a short id that the MCP assigns. A handle works whether or not the element has a DITA `@id`, and is never written into the content. Large files (warehouse topics) never have to be read whole, and an agent can re-read just the part it changed.
2. **Declare a scope.** `declare_scope(document, targets, reason)` names what the agent intends to change, such as an element's contents or an attribute on an element, and why. Any operation outside a declared scope is refused. The reason goes into the work's audit log and the commit comment, and, with tracking on, into the change's review record where the backend supports it.
3. **Edit with atomic operations:** insert, remove, move, rename and replace an element; insert and remove text; set and remove an attribute. One call applies a list of operations all or none, with tracking on or off.
4. **Check the result.** Each call returns what changed (the affected fragments with their handles), plus validation and review-markup checks, so the agent re-reads only that part.

**Addressing.** A handle alone can point at the wrong element if the document changed since it was read. So every operation is checked twice: by handle, and by a fingerprint of what the agent last saw (element name, position, and a hash of the content). If they disagree, the operation is refused as stale and the agent re-reads.

**Whole-document writes.** The full-content write stays for creating a document. Rewriting an existing document becomes "replace the root element" with a declared scope and a reason, so it is deliberate and audited.

### Tracked changes

Tracking is a layer over the same operations, producing Heretto's own review markup: insertions, deletions, moves, splits and attribute changes. Its behaviour should match the editor's, checked against a shared set of cases (the tracked result, accept-all equals the untracked result, and reject-all restores the original). Where the editor has known edge cases, we refuse that edit rather than produce markup the editor can't read back. The existing `suggest_change` and `resolve_suggestion` become this layer's tracked text replacement and accept/reject.

### Backends

- **REST (now):** lock, read, apply operations to the checked-out copy, write, check, commit. Content outside the edited parts stays byte-identical.
- **Collaborative editing (later):** the same operations, applied inside Heretto's live editing session, so they reach people editing at the same time. This needs a platform endpoint that applies a batch of operations on the server for an authenticated user, with a message. That's the request for Heretto engineering.

**Open questions.**
- ~~Can the editor's tracked-change test cases be shared as a conformance suite?~~ Done: ported into `tests/test_tracking.py` (accept-all = untracked, reject-all = original).
- Where should the scope reason live on the platform: the commit comment only, or a per-change audit field?
- ~~XPath support without lxml, or add lxml?~~ Done: `lxml` is a dependency, used for `find_in_document` (and available for local DTD validation).

---

## 6. Anthropic directory listing

**Goal.** Enterprise customers can find and install the plugin from Anthropic's catalog at claude.ai/directory, instead of receiving a `.mcpb` file manually.

**Current state.** The `dita-plugin/` folder has a `.claude-plugin/plugin.json`, skills, hooks, agents and a README — structurally ready for submission. The Desktop extension (`.mcpb`) is a separate distribution path and stays as-is.

**Remaining work.**
1. Add `homepage`, `supportUrl`, `documentationUrl` to `dita-plugin/.claude-plugin/plugin.json`.
2. Add `userConfig` with `sensitive: true` for the API token and fields for org, user and env file.
3. Decide self-contained packaging: **Option A** (bundle source, `uv run --frozen`, like the Desktop extension build does), **Option B** (publish to PyPI, `uvx heretto-ccms-mcp==<version>`), or **Option C** (keep the current separate-install prerequisite and document it in the README).
4. Ensure `__pycache__` and other generated files are excluded.
5. Validate: `claude plugin validate --strict ./dita-plugin`.
6. Submit at claude.ai/directory/manage (needs Pro, Max, Ultra, Team or Enterprise Owner account). First listing is human-reviewed; later updates auto-publish from the tracked branch.

**Open questions.**
- Option A vs B vs C: Option B (PyPI) is cleanest for one-click install but adds a release pipeline. Option A works without PyPI but duplicates source at build time. Option C is lowest effort but not one-click.
- Should the Desktop extension and the Claude Code plugin share a build step, or stay independent?
- Icon/branding for the directory listing.
