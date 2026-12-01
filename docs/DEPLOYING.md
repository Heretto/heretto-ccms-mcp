# Rolling out to a team

This page is for administrators and documentation managers who give the agent to a whole team. You write one profile, build it into a Claude Desktop extension, and send the extension to your authors. Each author installs it and enters only their organization, account and token.

Read [SETUPS.md](SETUPS.md) first, to choose the setup that your team needs.

- [The steps](#the-steps)
- [1. Prepare Heretto](#1-prepare-heretto)
- [2. Write and test the profile](#2-write-and-test-the-profile)
- [3. Build the extension](#3-build-the-extension)
- [4. Send it to your authors](#4-send-it-to-your-authors)
- [5. What authors do](#5-what-authors-do)
- [Updating and rolling back](#updating-and-rolling-back)
- [What authors cannot change](#what-authors-cannot-change)
- [Teams that use Claude Code](#teams-that-use-claude-code)

## The steps

1. Prepare Heretto: accounts, permissions, and the statuses to protect.
2. Write a profile for the team, and test it yourself.
3. Build a Claude Desktop extension with the profile in it.
4. Send the extension file to your authors.
5. Each author installs it and enters their organization, account and token.

## 1. Prepare Heretto

- **One Heretto account for each agent.** Give each author's agent its own account, not the author's own login. Then the agent's changes are clearly the agent's, and its permissions can be small. The server cannot tell two sessions with the same account apart. See [Agent identity](HOW-IT-WORKS.md#agent-identity-sessions-and-local-files).
- **Permissions.** Give each account only the permissions that the setup needs. Heretto's permissions are the outer limit: the profile can only narrow them.
- **API tokens.** Each author creates a token for their agent's account. See [Getting your API token](../README.md#getting-your-api-token).
- **Stored status values.** If the profile protects statuses or allows status values, find your organization's stored values. In a test setup with writing on (for example the [Sandbox author](SETUPS.md#3-sandbox-author) setup), ask the agent to start a unit of work and show the statuses. The result lists each status's stored name.

## 2. Write and test the profile

Start from the built-in profile that is nearest to what you want, in [`examples/profiles/`](../examples/profiles/). See [Your own setup: profiles](SETUPS.md#your-own-setup-profiles) for how to write and test it, and [Profiles](REFERENCE.md#profiles) for the format.

Example: a profile for a review team.

```toml
name = "Acme reviewers"
description = "Acme review team: Claude proposes every change as a suggestion or comment."

[settings]
access = "write"
suggest_only = true
enable_tools = [
  "suggest_change",
  "add_comment",
  "reply_to_comment",
  "set_comment_status",
  "card_suggestions",
  "add_draft_comment",
  "resolve_draft_comment",
]
```

Authors see the `name` and the `description` in Claude Desktop. Write the description for them.

Rules for a team profile:

- **No credentials.** A profile cannot hold an account or a token. Each author enters their own. (It can hold `org` and `base_url`. Then authors do not enter them.)
- **Folders and branches that differ between authors.** List them in `needs`, for example `needs = ["write_paths"]`. The form then asks each author for them.
- **No paths on your computer.** A path in the profile (for example `style_guide`) must exist on each author's computer. If it does not, the server does not start. Leave such settings out. Then the form shows the field, and each author chooses the file.
- **Test it before you build.** Use it yourself for a real task, and check that it refuses what it must refuse.

## 3. Build the extension

You need the repository, [uv](https://docs.astral.sh/uv/) and Node. Run:

```bash
python desktop-extension/build.py --profile acme-reviewers.toml --name "Heretto CCMS (Acme reviewers)"
```

- `--profile` is your profile file. It is built into the extension, and is always selected.
- `--name` is optional: the name that authors see in Claude Desktop. The default is "Heretto CCMS (<the profile's name>)".

The script checks the profile as the server does, then writes one file, `dist/heretto-ccms-<profile-name>-<version>.mcpb`, and prints its path. This file is the extension.

The extension's form is smaller than the standard one. It never shows **Setup**, **Allow changes** or **Turn on beta features**: the profile decides these. It shows the organization, the account and the token; a field for the folders or the branch, if the profile `needs` one; and the other fields that the profile does not set (for example the agent name, the style guide, the images folder, and **Suggestions only** for a profile that allows direct edits).

Without `--profile` and `--name`, the script builds the standard extension, in which each author chooses a setup.

## 4. Send it to your authors

Send the `.mcpb` file by the usual means for internal software, for example a shared drive. Tell authors:

- which Heretto account to use, and how to create its token;
- what the setup lets the agent do, and what it does not (copy the setup's section from [SETUPS.md](SETUPS.md));
- where to report problems.

## 5. What authors do

1. **Install:** double-click the `.mcpb` file, or drag it into **Settings**, then **Extensions**, in Claude Desktop. Click **Install**.
2. **Fill in the form:** organization, account email and API token. If the profile needs folders or a branch, they also enter them.
3. **Enable** the extension and open a new chat.
4. **Check:** ask "Which Heretto tools do you have, and where can you make changes?"

Claude Desktop installs Python and what the server needs. Authors do not need a terminal.

## Updating and rolling back

- **Update:** change the profile, build again, and send the new file. Authors install it over the old one. Their form values stay.
- **Roll back:** keep each `.mcpb` file that you send. To roll back, send the earlier file. Authors install it over the newer one.
- **New server version:** build again from the new release, with the same profile.
- **Changes take effect** when Claude Desktop starts the server again. Tell authors to quit Claude Desktop completely and open it again.

Give each build a clear name or keep a list, so that you know which setup each author has. The `connection` in the agent's `begin_work` result names the profile. Thus an author can check it.

## What authors cannot change

**The profile is the limit.** Other settings can only narrow it:

- An author can limit the agent further, for example to one folder, in the [access picker](HOW-IT-WORKS.md#the-access-picker) or in a settings file.
- An author cannot widen it. For example, with a reviewer profile, nothing can turn off suggestions-only mode, and a settings file cannot turn on a tool that the profile does not turn on.
- A setting that would widen the profile stops the server, with a message that names the setting. The full rules are in [How a profile combines with other settings](REFERENCE.md#how-a-profile-combines-with-other-settings).

**This is a guardrail, not a security boundary.** The server runs on the author's computer, with the token. An author or an agent with shell access could run a different server. The real limit is the account's permissions in Heretto. See [SECURITY.md](SECURITY.md#trust-boundary).

## Teams that use Claude Code

Claude Code does not use the extension. Send the profile file instead:

1. Each author installs the server (see the [quick start](../README.md#claude-code)).
2. They save the profile as `~/.heretto-ccms-mcp/profiles/acme-reviewers.toml`. (The file name, not the `name` inside it, is what `HERETTO_PROFILE` selects.)
3. They set `HERETTO_PROFILE=acme-reviewers` in their settings file, together with their organization and account, and store their token in the system keychain.
