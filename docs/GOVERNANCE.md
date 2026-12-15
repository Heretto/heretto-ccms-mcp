# Governance

Anyone can now use AI to write documentation. The hard problem is trusting it. Our principle for agentic content operations is:

> **The amount of autonomy that you can safely give an agent is set by how much of its work you can govern.**

What you can govern depends on what you can verify and control. Structured content makes much more of it verifiable and controllable: structure can be validated, links checked, reuse traced, and changes confined to single elements. The Heretto CCMS MCP server is built on this principle. The agent works inside rules that Heretto CCMS and the MCP server enforce, every change carries evidence, and people give judgement where the agent lacks context, certainty or authority.

This page tells how the MCP server applies the principle today, what you decide, and what is not possible yet.

- [Verify, control, decide](#verify-control-decide)
- [Who enforces what](#who-enforces-what)
- [Allow, ask or deny](#allow-ask-or-deny)
- [The seven foundations](#the-seven-foundations)
- [Quality gates](#quality-gates)
- [Not yet possible](#not-yet-possible)

## Verify, control, decide

Some things can be checked automatically. Some can be controlled. The rest needs a person's judgement. The MCP server keeps them apart:

| Checked automatically | Controlled | Decided by people |
|---|---|---|
| The XML is well formed and has its DOCTYPE | The account's Heretto permissions | Whether the change is correct and complete for the task |
| Heretto CCMS validates the document and its links after each change | Where the agent may read and change content, and at which [level](HOW-IT-WORKS.md#your-content-and-other-peoples) | Where new content belongs in a map |
| Each edit stays inside the elements it declared ([granular edits](HOW-IT-WORKS.md#granular-edits)) | One branch per unit of work; locks; protected statuses | Merging a branch, and conflicts with other people's work |
| Other people's comments and suggestions are not changed | Tracked changes where a place or a status requires them | Accepting suggestions, approving and publishing |
| What reuses a changed document is reported | Statuses that the agent may set, and which of them it sets only when a person allows it | Questions that the agent asks in comments |
| — | Which actions go ahead, wait for a person's answer, or are refused | The answers to the MCP server's questions ([When Claude asks you](HOW-IT-WORKS.md#when-claude-asks-you)) |

The agent works on its own where its work can be checked, works inside limits where risk can be controlled, and brings in a person for the rest.

## Who enforces what

- **Heretto CCMS enforces** the account's permissions, locks, the history of every change, and each status's editing rule. These hold whatever the agent or its client does.
- **The MCP server enforces**, on your computer, the rules for agents: where the agent may work and at which level, units of work, declared targets, protected statuses, suggestions-only mode, and keeping other people's reviews. These are guardrails against mistakes. They hold for every request that goes through the MCP server, but an agent that can use other tools on your computer could go around them. See [Trust boundary](SECURITY.md#trust-boundary).

Our goal is for Heretto CCMS to enforce all of these rules itself. Until then, the account's permissions are the real limit: give it only what its job needs.

## Allow, ask or deny

Most governance rules for the agent have three answers, not two: **Allow**, **Ask first** or **Deny**.

**Why.** With only allow and deny, a careful setting stops the agent, and the task stops with it. In practice, people do not want an agent that cannot act. They want an agent that stops and asks before the risky step: before it accepts a colleague's suggestion, rewrites a whole document, publishes or changes another branch. A person can then decide with the facts in front of them, in the moment, and the agent goes on.

**How it works.**

- **Ask first** stops the agent before the action. The MCP server asks the person, in the app or in a dialog on their computer. The model never sees the question and cannot answer it.
- The person can allow it once, allow it for the rest of the unit of work, or deny it. A denial is final for the unit of work.
- Each question and answer is recorded in the work report and the audit log.
- **Ask first** is between **Allow** and **Deny**. A profile's **Ask first** can become **Deny** in a person's settings, never **Allow**.

The defaults are strict: the risky actions ask first, and changes outside your places are denied. See [When Claude asks you](HOW-IT-WORKS.md#when-claude-asks-you) for the list.

## The seven foundations

A unit of work is governable when seven questions can be answered. Each is a foundation.

**1. Identity and authority: who acts, for whom, with what authority?**
- The agent has its own Heretto account. It never uses a person's account. See [Agent identity](HOW-IT-WORKS.md#agent-identity).
- The person who sets up the agent enters their own Heretto username. Every commit records it as the person accountable for the agent's work (`User`), together with the agent's account (`Agent-Account`) and the agent's name. Without a dedicated agent account the agent works through the person's own account, recorded as `Account`.
- The agent's authority is the account's permissions, narrowed by the settings that you choose. The settings can only narrow; the agent cannot widen them.

**2. Context and provenance: why is the agent doing this, and from what?**
- Every change belongs to a [unit of work](HOW-IT-WORKS.md#units-of-work) with a title, an intent and, if there is one, a ticket.
- Every change has a reason, which becomes the commit message in Heretto CCMS.
- The audit log on your computer records each read, each write and each refusal.

**3. Change control: what may the agent change, and how is it contained?**
- Places and levels: for each branch or folder, how much the agent may do to other people's content (Read only, Comment, Suggest, Edit, ask first or Edit), and whether it may create content there (yes, ask first or no).
- The agent's own drafts are its own: it edits them directly, without suggestions or comments on its own work.
- One branch per unit of work, a lock on each document while it writes, and [granular edits](HOW-IT-WORKS.md#granular-edits) that change only the elements that the agent names.
- For changes to existing content, a branch for the agent is the strongest isolation. See the [Branch author](SETUPS.md#4-branch-author) setup.

**4. Verification: does the work meet the requirements?**
- Each edit is checked before it is sent, and Heretto CCMS's validity and broken-link flags are read back after it.
- If you set a style guide, the agent is told to read its rules before it writes or reviews, and to cite them in review comments.
- With the [DITA plugin](../dita-plugin/README.md) for Claude Code, a reviewer agent checks the work against the task before the work can finish.

**5. Collaboration: where is a person's judgement needed?**
- The MCP server asks you before risky actions, if your settings say **Ask first**: for example before the agent accepts a colleague's suggestion, rewrites a whole document or publishes. See [Allow, ask or deny](#allow-ask-or-deny).
- You choose which branch to change, and whether to wait for a locked document or skip it.
- It asks questions in Review panel comments on the exact text, one question per comment, and answers your replies.
- It proposes tracked changes where a place's level, a status or you ask for them, so that a person decides.

**6. Incorporation: may this work become trusted content?**
- You choose which statuses the agent may set, and which it sets only after you allow it (**Claude may set it** in the settings page). Deny approval statuses, or set them to **Ask first**, so that the agent cannot approve its own work. Documents in a status that you set to **Read only** cannot change.
- People accept or reject suggestions, approve, merge branches and publish. Publishing by the agent is a beta tool, off unless you turn it on.

**7. Audit and recovery: what happened, and how do we fix it?**
- The [work report](HOW-IT-WORKS.md#the-work-report) lists every commit and its reason, the documents changed and skipped, open reviews, what the agent declared it would change, and what reuses the changed documents.
- Each commit carries the unit of work's ID, so you can find all of its changes in the documents' history and restore earlier revisions. See [Undoing the agent's work](HOW-IT-WORKS.md#undoing-the-agents-work).

## Quality gates

A quality gate is a point where the work can go on only if its evidence is there.

| Gate | Evidence it needs | If the evidence is missing |
|---|---|---|
| Start of work (`begin_work`) | A title, an intent, and a branch that the agent may change | Nothing can change |
| Every change | A reason, a place and level that allow it, a lock, declared targets, and other people's reviews intact | The change is refused, and the agent tells you why |
| Risky actions | A person's answer, where the settings say **Ask first** | The action is refused, and the agent tells you what it did not do |
| After every change | Heretto CCMS's validity and link flags | The problem is in the change's result and in the work report |
| Review gate (DITA plugin) | A reviewer agent's approval of the work against the task | The work cannot finish until the agent fixes the problems |
| Status | The agent sets only the statuses that you allow, and asks first where you say so | Approval stays with people |
| End of work (`finish_work`) | The work report | A person reviews it |
| Merge and publish | A person's decision in Heretto CCMS | The work stays on its branch |

## Not yet possible

These need Heretto CCMS features that do not exist yet. Where a step is missing, a person does it, and often a person should:

- **Revert one unit of work.** You find its commits by the unit of work's ID and restore revisions by hand. There is no one-step revert that keeps other people's later changes. See [Undoing the agent's work](HOW-IT-WORKS.md#undoing-the-agents-work) for what you can do today.
- **Merge requests and assignments.** People merge branches and assign reviews in Heretto CCMS. The agent cannot open a merge request, and it does not know when someone mentions it.
- **Sources in the history.** A commit has the agent's reason, but not a list of the sources that the agent used. The list of what it read stays in the audit log on your computer.
- **Quality scans on each change.** The agent can read Heretto CCMS's quality report, but the report is not run on each change.
- **Rules enforced by Heretto CCMS.** The rules for agents are enforced by the MCP server, not yet by Heretto CCMS itself (see [Who enforces what](#who-enforces-what)).

For what is planned, see [ROADMAP.md](ROADMAP.md). For the known limits of the safety model, see [SECURITY.md](SECURITY.md#known-limits).
