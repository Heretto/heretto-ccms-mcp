# Images: shot list

This folder holds the screenshots and diagrams for the user docs. This page lists the images to make, in priority order. Readers are technical writers and documentation managers first, administrators second. An image is on this list only if a reader would otherwise get stuck or misunderstand.

- **Must-have for v1.0:** 7 images (M1 to M7).
- **Nice-to-have:** 12 images (N1 to N12).
- **Considered and left out:** at the end, with the reason.

## Changed on 2026-12-02: the settings page

The Claude Desktop form now has only the connection (Organization, Heretto address, Account email, API token). Everything else moved to the settings page. So:

- **Done (generated, not captured):** `settings-page.png` (the settings page: Connection, Setup, What Claude can do) and `settings-places.png` (Where Claude works, with levels). They were rendered from the real page with sample data. Replace them with captures from a real instance if you prefer.
- **Removed:** `claude-desktop-allow-changes.png`, `claude-desktop-setup-field.png`, `claude-desktop-setup-file.png`, `claude-desktop-branches-field.png`, `claude-desktop-more-settings.png` (those fields are gone).
- **M1** now shows four fields only. Check that the existing `claude-desktop-settings-form.png` shows no other fields; if it does, capture it again.
- **M2** (access picker) now shows a level and **Can create** for each location, and a **More settings…** link.
- **New, must-have: M8. `claude-desktop-settings-panel.png`.** The panel that "open Heretto settings" shows in a chat, with **Open settings**. Goes in [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "The settings page".
- **N4** is no longer needed (no Setup or Allow changes fields).

## Conventions

- **Format.** Screenshots are PNG. Diagrams are SVG, with text as real text (not outlines), so they stay sharp and searchable.
- **Size.** Capture at 2x (Retina). Crop, then scale so the file is at most 1600 px wide. Text must be readable at 800 px display width: if it is not, crop tighter. Most shots are one panel or one dialog, not the whole window.
- **Crop.** Crop to what the step talks about, with about 16 px of margin. Leave out window chrome, the Claude Desktop sidebar (chat history, user name), the Heretto header (signed-in user) and the macOS menu bar. Exception: M4 keeps the browser address bar, because the URL is the point.
- **Theme.** Light theme in Claude Desktop and Heretto. Default zoom and font size. English UI.
- **Annotations.** Few. Use a 2 px outline in one colour (#D92D20) only around a control that the doc text names, for example **Allow changes**. No arrows, no text added to the screenshot: the doc text and the alt text explain. Most shots need no annotation.
- **Dummy data, not blur.** Type dummy values or use a test organization rather than blurring. Blurring can be undone, and it looks broken.
  - Organization: `acme` (or the test organization, cropped out of URLs). Agent account: `docs-agent@acme.com`, display name "Docs Agent". Agent ID: `claude-docs`. Person: "Sam Writer".
  - Tokens: never visible. The API token field masks its value; check that it does. On the token page, show the created token only after it is revoked, or cover it with a solid box.
  - Paths: no `/Users/<real name>/`. Leave file pickers blank, or use `/Users/Shared/...`.
  - Content: sandbox copies with neutral text (for example the calibration topics from [TESTING.md](../TESTING.md)), never customer content.
- **Naming.** Kebab-case. Prefix by where it is captured: `claude-desktop-`, `heretto-`. Diagrams have no prefix and end in `.svg`.
- **Embedding.** From `docs/*.md`: `![alt text](images/<file>)`. From the root `README.md`: `docs/images/<file>`. Put the image right after the step or paragraph it illustrates. Alt text is one sentence that says what the image shows, so the page still works without it.
- **Keep them current.** When you capture, note the Claude Desktop version, the Heretto version and the date in the commit message. Retake an image when its UI changes.

---

## Must-have for v1.0

### M1. `claude-desktop-settings-form.png`

- **Goes in:** [README.md](../../README.md), "Claude Desktop: install the extension", after step 3. Also [REFERENCE.md](../REFERENCE.md), "The Claude Desktop extension form", before the table.
- **Alt text:** "The Heretto CCMS extension's settings form in Claude Desktop, with Organization, Account email and API token filled in, Setup blank and Allow changes off."
- **Why:** step 3 names six fields, and says which to fill and which to leave alone. The form is long and its field labels are the only link between the docs and the UI.
- **Must show:** Claude Desktop, **Settings**, **Extensions**, **Heretto CCMS**, the configuration form. Filled: **Organization** `acme`, **Account email** `docs-agent@acme.com`, **API token** (masked dots). Blank: **Heretto address**, **Setup**, **Setup file**. Off: **Allow changes**, **Suggestions only**, **Turn on beta features**. **Name recorded on changes** at its default `claude-desktop`. Show at least from **Organization** down to **Allow changes**. If the whole form fits at a readable size, show all of it (REFERENCE lists every field); if not, stitch two captures, or crop at **Allow changes** and leave the rest to the REFERENCE table. Outline **Allow changes**.
- **Setup:** the standard (not team-built) extension installed. Type the dummy values; you do not need to save or connect.
- **Privacy:** dummy organization and account. Token masked. Style guide and Images folder blank (they show local paths).

### M2. `claude-desktop-access-picker.png`

- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "The access picker". Also [README.md](../../README.md), "Choosing where Claude works: the access picker", and [TESTING.md](../TESTING.md), "Step 3", after item 2.
- **Alt text:** "The Where Claude can work panel in a Claude Desktop chat, with the agent-sandbox folder chosen as Read and change, and Save."
- **Why:** this panel is new to every reader, it opens inside a chat, and it is the step that stops "Claude can change content anywhere the account can". Several pages tell people to use it, with no picture of what to look for.
- **Must show:** a chat in which you asked "limit where you can work", with the panel **Where Claude can work** open. The allowed-locations line at the top. **Reading:** "Claude can read everything your settings allow" selected. **Chosen locations:** one entry, `master/docs/documents/agent-sandbox`, set to **Read and change**. **Add a location:** a short branch list and the folder search box. The **Save** and **Allow everything my settings allow** buttons. Crop to the panel, with your prompt above it if it fits.
- **Setup:** standard extension, **Allow changes** on, test organization with a sandbox folder. Add the folder but take the shot before **Save** (or after, with the "Saved." status line; either is fine, the status line is a bonus).
- **Privacy:** test organization's branch and folder names only. Crop the chat sidebar.

### M3. `heretto-agent-suggestions.png`

- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "Review panel cards", after the first list. Also [TESTING.md](../TESTING.md), "Task 3", after the list, and [SETUPS.md](../SETUPS.md), "2. Reviewer", "What writers see in Heretto".
- **Alt text:** "Heretto's editor with the agent's tracked changes in the text, and the Review panel showing an Add card, a Delete card and a comment, each by Docs Agent."
- **Why:** the main thing writers need to recognise: what the agent's work looks like where they review it. It shows that the agent's suggestions are ordinary tracked changes with ordinary cards, under the agent's name, which is the point of the agent-identity rule.
- **Must show:** Heretto's editor, a short task topic, with the Review panel open beside it. In the text: one insertion and one deletion as tracked changes, and one highlighted comment anchor. In the panel: an **Add:** card and a **Delete:** card with the editor's excerpts, and a comment card whose text cites a style rule ID (for example "[TASK-CMD] ..."), all authored by "Docs Agent", with the accept and reject controls visible on one card. Crop to the content area and the panel. Select the **Add:** card so the link between card and text is visible.
- **Setup:** I can make this with the server: `begin_work` on a sandbox copy of `t-calibrating.dita`, `edit_document` with `track_changes` for one insert and one delete, `add_comment` with a rule ID, `finish_work`. Close the topic in the editor first, then open it for the shot.
- **Privacy:** test organization, agent account "Docs Agent". Crop the editor header (signed-in user).

### M4. `heretto-token-page.png`

- **Goes in:** [README.md](../../README.md), "Getting your API token", after step 3.
- **Alt text:** "Heretto's token management page, with a token named Claude Desktop and the create token button."
- **Why:** the page is not in Heretto's menus. Readers reach it only by typing the URL, and need to know they are in the right place and signed in as the right account.
- **Must show:** the browser address bar with `.../tools/token-management/tokens.xql`, the name field with "Claude Desktop" typed, and the **create token** button. If the page shows the signed-in account, it must be the agent's account. Do not show a token value.
- **Setup:** signed in as the test agent account. Take the shot before you click **create token**. If you also want the "copy it now" moment, take it on a token that you revoke at once, and cover the value with a solid box.
- **Privacy:** never a live token. Test organization in the URL, or crop the host name and keep the path.

### M5. `whole-topic-comment.png`

- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "Whole-topic comments (experimental)". **The page already links to this file**, so it shows a broken image until the file exists. If the shot is not ready for v1.0, remove the link instead.
- **Alt text** (already in the page): "A whole-topic comment in the Review panel, flagged Not in content".
- **Why:** "Not in content" and a greyed card look like a fault. Readers must see that this is what a deliberate whole-topic comment looks like.
- **Must show:** the Review panel with the greyed **Not in content** card, its text starting `[Whole topic]`, authored by "Docs Agent", and its tooltip open (hover the card) if you can catch it. A normal anchored comment card beside it, for contrast, helps. Crop to the panel.
- **Setup:** with the server, `add_topic_comment` on a sandbox topic (for example "[Whole topic] This concept has steps. Should it be a task?"). Turn on the beta tool `add_topic_comment` for that session.
- **Privacy:** as M3.

### M6. `heretto-history-agent-commit.png`

- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "Commits and reasons", after the example commit message. Also [TESTING.md](../TESTING.md), "Task 2", after "Then open the topic's history in Heretto".
- **Alt text:** "A topic's history in Heretto, showing the agent's commit with its reason and the Work-Id, Agent and Accountable-User lines."
- **Why:** "every change has a reason" is the main promise to reviewers. The docs show the message as text, but not where a reviewer finds it, or how Heretto shows the extra lines.
- **Must show:** the topic's history (versions) view, with the agent's commit selected or expanded: the reason as the first line, then the `Work-Id`, `Work`, `Agent`, `Client`, `Accountable-User`, `Ticket` and `Branch` lines, and "Docs Agent" as the author. One earlier human commit below it, for contrast. Crop to the history panel. **Check first** how Heretto shows a multi-line message: if it shows only the first line, capture the detail view where all lines show, and tell me, because the text in the docs then needs a sentence about it.
- **Setup:** with the server: `begin_work` with ticket `DOC-1432`, one direct `edit_document` on a sandbox copy of `t-installing.dita` with a clear reason, `finish_work`.
- **Privacy:** agent ID `claude-docs`, test account. The `Work-Id` is harmless. Crop the editor header.

### M7. `setup-limits.svg` (diagram)

- **Status: done.** Embedded in all three places. Besides the four boxes, it has a column that says what happens when something goes wider at each layer, and a footer: Heretto's own rules (status editing rules, locks) apply inside every layer.
- **Goes in:** [SETUPS.md](../SETUPS.md), "How to configure a setup", after "A profile is a limit: other settings can only narrow it". Also [REFERENCE.md](../REFERENCE.md), "How a profile combines with other settings", and [DEPLOYING.md](../DEPLOYING.md), "What authors cannot change".
- **Alt text:** "Nested boxes: the agent account's Heretto permissions contain the profile, which contains the settings and extension form, which contain the access picker's choice. Each layer can only narrow the one outside it."
- **Why:** "only narrows" is in six places in the docs, and it is the rule that admins and authors get wrong (for example, expecting the form to widen a reviewer profile, or the picker to add a folder). One picture replaces a lot of repetition.
- **Must show:** four nested rounded boxes, outermost first:
  1. **Heretto permissions of the agent's account** ("the real limit").
  2. **Profile (Setup)** ("the team's setup; optional").
  3. **Settings file and extension form** ("Allow changes off = read-only").
  4. **Access picker** ("chosen in a chat; only narrows").
  A small note on the side: "A setting that would widen a profile stops the server, with a message." Plain labels, no icons.
- **Where to make it:** any vector tool. White background (it must read on GitHub's dark theme too), dark grey text, one accent colour for the innermost box. About 720 x 360.

---

## Nice-to-have

### N1. `claude-desktop-work-report.png`

- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "The work report", after the field table. Also [TESTING.md](../TESTING.md), "Task 2".
- **Alt text:** "Claude's reply in Claude Desktop after finish_work, summarising the commits, the changed documents, a skipped document and the open suggestions."
- **Why:** the field table is abstract; the shot shows what a reviewer actually gets. Caveat: the agent words the report differently each time, so the caption must say "for example".
- **Must show:** the end of a chat in which Claude presents the report: the branch, two commits with reasons, the changed documents, one **skipped** document with `being_edited`, and the open suggestions. Crop to the reply. One screen high at most.
- **Setup:** with the server: a unit of work with two edits and a tracked change; have a second topic open in Heretto's editor as "Sam Writer" so it is skipped; ask Claude to show the `finish_work` report.
- **Privacy:** crop the sidebar; test paths only.

### N2. `heretto-suggestion-card-reply.png`

- **Goes in:** [TESTING.md](../TESTING.md), "Task 4". Also [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "Comments", after "To comment on a suggestion, the agent replies to the suggestion's card."
- **Alt text:** "A suggestion card in Heretto's Review panel with a question from Sam Writer and Docs Agent's answer below it."
- **Why:** Task 4 depends on replying on a card, and on the reader understanding that the agent reads and answers that thread.
- **Must show:** one **Add:** or **Delete:** card by "Docs Agent", a reply from "Sam Writer" asking a question, and the agent's reply. Crop to the card.
- **Setup:** after M3: reply as Sam Writer in the editor, close the topic, ask the agent to address the feedback.
- **Privacy:** test person account "Sam Writer".

### N3. `claude-desktop-refusal.png`

- **Goes in:** [TROUBLESHOOTING.md](../TROUBLESHOOTING.md), "A change was refused", before the table. Also [TESTING.md](../TESTING.md), "Task 2", after the refusal check.
- **Alt text:** "Claude in Claude Desktop explaining that the policy does not allow a change outside the sandbox, with the account and the places where changes are allowed."
- **Why:** shows that a refusal is a calm, normal answer, and where the connection line (account and allowed places) is, so a reader can see if the session has the settings they expect.
- **Must show:** a request to change a topic outside the sandbox, and Claude's reply quoting `Policy does not allow '...' on ...` with the account and the allowed write path. Expand the tool call if the client shows it collapsed, so the message is visible.
- **Setup:** sandbox setup (write path set), then ask for a change to a topic outside it.
- **Privacy:** test account and paths; crop the sidebar.

### N4. `claude-desktop-settings-reviewer.png`

- **Goes in:** [SETUPS.md](../SETUPS.md), "2. Reviewer", "Configuration", after the extension list.
- **Alt text:** "The extension form with Setup set to reviewer and Allow changes on."
- **Why:** the common mistake is setting **Setup** but leaving **Allow changes** off (then the session is read-only). M1 shows the blank form; this shows a working setup.
- **Must show:** the lower part of the form only: **Setup** `reviewer`, **Allow changes** on (outlined), **Suggestions only** off (the profile already turns it on), **Turn on beta features** off (no effect with a profile).
- **Setup / privacy:** as M1.

### N5. `claude-desktop-extension-enabled.png`

- **Goes in:** [README.md](../../README.md), "Claude Desktop: install the extension", after step 4. Also [DEPLOYING.md](../DEPLOYING.md), "5. What authors do", step 3.
- **Alt text:** "Claude Desktop's Extensions settings, with Heretto CCMS installed and enabled."
- **Why:** after filling in the form, people miss the enable switch, then find no tools in the chat.
- **Must show:** **Settings**, **Extensions**, with the Heretto CCMS entry, its version (1.0.0) and the switch on. Crop to the list.
- **Setup / privacy:** standard extension. Hide other extensions that show personal names, or crop to the one entry.

### N6. `heretto-draft-vs-panel-comment.png`

- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "Comments", after the two-item list.
- **Alt text:** "The same topic with a DITA draft comment shown in the content, and a Review panel comment shown as a card beside it."
- **Why:** writers confuse the two. The agent is told to use Review panel comments, and draft comments only when the team asks for notes in the content; a side-by-side shows why (one is in the content and publishes unless filtered; the other is a card).
- **Must show:** one topic in the editor: a `<draft-comment>` block in the body, and a highlighted anchor with its comment card in the Review panel. Both by "Docs Agent".
- **Setup:** with the server: `add_draft_comment` and `add_comment` on a sandbox topic.
- **Privacy:** as M3.

### N7. `unit-of-work.svg` (diagram)

- **Status: done.** Embedded after the numbered list. The review step is a strip under the flow: direct edits in the history, suggestions as Review panel cards.
- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "Units of work", after the numbered list.
- **Alt text:** "A unit of work: begin_work, then for each change lock, write, commit with a reason and release, then finish_work and the report, then a person reviews."
- **Why:** ties together three sections (units of work, commits, locks) into the pull-request picture. The prose is clear on its own, so this is a nice-to-have.
- **Must show:** a left-to-right flow: **begin_work** (title, ticket, branch, rules) → a repeated block **lock → write → commit (reason) → release**, with a side branch **locked by someone else → skipped** → **finish_work** → **work report** → **person reviews** (in Heretto, or before the branch merge). A small "pause / resume" loop under the middle block, marked beta.
- **Where to make it:** as M7. About 900 x 280.

### N8. `claude-desktop-chat-tools.png`

- **Goes in:** [TROUBLESHOOTING.md](../TROUBLESHOOTING.md), "The agent has no Heretto tools, or the server shows as failed", before "See the message". Also [README.md](../../README.md), "Check that it works".
- **Alt text:** "The tools menu in a Claude Desktop chat, with Heretto CCMS turned on."
- **Why:** a disabled connector in the chat looks the same as a failed server. One look at this menu separates them.
- **Must show:** the chat's tools or connectors menu (the control under the message box), with **Heretto CCMS** listed and on, and the number of tools if the client shows it. Crop to the menu.
- **Setup / privacy:** crop other connectors that show personal accounts.

### N9. `claude-desktop-settings-team-build.png`

- **Goes in:** [DEPLOYING.md](../DEPLOYING.md), "3. Build the extension", after the list of what the form shows.
- **Alt text:** "The smaller settings form of a team-built extension, Heretto CCMS (Acme reviewers), with only the connection fields and the fields the profile leaves open."
- **Why:** administrators want to see what their authors will see before they send the file.
- **Must show:** the form of an extension built with `--profile examples/profiles/reviewer.toml --name "Heretto CCMS (Acme reviewers)"`: the name at the top, **Organization**, **Account email**, **API token**, and the optional fields; no **Setup** and no **Allow changes**. A `sandbox` build would also show the required folder field; use it instead if you prefer to show that.
- **Setup:** build the extension locally and install it next to (or instead of) the standard one.
- **Privacy:** as M1.

### N10. `heretto-attribute-change-element-replacement.png`

- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "Review panel cards", after "Attribute changes".
- **Alt text:** "A tracked attribute change recorded as an element replacement: the old element struck through and the new one inserted, with a card the editor can accept."
- **Why:** explains why the agent sometimes "rewrites" a whole element to change one attribute. Only for teams that review attribute changes in the editor.
- **Must show:** the editor with the old element as a deletion and the new element as an insertion, and its Review panel card.
- **Setup:** with the server: `edit_document` with `track_changes` and `track_attributes_as: "element_replacement"` on, for example, an `audience` or `platform` attribute of a sandbox topic.
- **Privacy:** as M3.

### N11. `edits-direct-or-tracked.svg` (diagram)

- **Status: done.**
- **Goes in:** [HOW-IT-WORKS.md](../HOW-IT-WORKS.md), "Direct edits and tracked changes", after the numbered list.
- **Alt text:** "A decision flow. If the session is read-only, nothing changes. If suggestions-only mode is on, the document's status allows only suggestions, or you asked for tracked changes, the edit is a tracked change with a Review panel card. Otherwise it is a direct edit."
- **Why:** "edits are direct by default" surprises people, and the three cases are in three places. The flow also shows what the prose does not: the server refuses a direct edit in two of the cases, and never converts one itself.

### N12. `team-rollout.svg` (diagram)

- **Status: done.**
- **Goes in:** [DEPLOYING.md](../DEPLOYING.md), "The steps", after the numbered list.
- **Alt text:** "The administrator prepares agent accounts, writes and tests a profile, and builds one .mcpb file. Each author installs it with their own agent account. The profile fixes the setup; each author enters the connection details and can still narrow access in the access picker."
- **Why:** the steps are linear, but who decides what is not: the profile fixes the setup, each author enters their own agent account and token, and can still narrow access. The picture shows the one-to-many shape and that split.

---

## Considered and left out

- **Claude Code: `claude mcp add` result and `/mcp` showing connected** (README "Claude Code" step 4; DITA plugin README step 4). This is terminal text. A short code block of the expected output is easier to keep current, can be copied and searched, and works in dark terminals. Add it as text if wanted.
- **Installing the `.mcpb` (the install dialog).** It is Claude Desktop's standard dialog and the step says enough. N5 covers the step people miss.
- **A direct edit in the editor.** It looks like any other content; there is nothing to recognise. M6 (the commit) is how a direct edit shows.
- **Resolved versus archived comments, and statuses that allow only suggestions.** These are Heretto's own UI and configuration; Heretto's documentation covers them. The server's side is the refusal message (N3).
- **A locked document being skipped.** Shown as part of N1 (the report's skipped entry); a separate shot adds nothing.
- **The five setups as a spectrum.** The two tables in SETUPS "Which setup do I need?" already do this well.
- **Agent identity model** (agent account versus person account). The prose list of what goes wrong is clearer than a picture; M3 and M6 show the agent's name in practice.
- **ChatGPT and other clients.** The docs do not describe them, so there is nothing to illustrate.
