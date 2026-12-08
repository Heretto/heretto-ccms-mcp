# Rolling out to a team

This page is for administrators and documentation managers who give the agent to a whole team. You write one profile, build it into a Claude Desktop extension, and send the extension to your authors. The profile is then the setup for every author who installs it. Each author enters their organization, account and token. They cannot choose a different setup.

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

1. Prepare Heretto: accounts, permissions, and the statuses to protect or ask about.
2. Write a profile for the team, and test it yourself.
3. Build a Claude Desktop extension with the profile in it.
4. Send the extension file to your authors.
5. Each author installs it, and enters their organization, account and token.

![The administrator prepares agent accounts, writes and tests a profile, and builds one .mcpb file. Each author installs it with their own agent account. The profile fixes the setup; each author enters the connection details and can still narrow access in the access picker.](images/team-rollout.svg)

## 1. Prepare Heretto

- **Dedicated agent accounts.** For a team rollout, each agent should work as a dedicated Heretto account (`HERETTO_AGENT_ACCOUNT`), not the author's own login. See [Own account or dedicated agent account](SECURITY.md#own-account-or-dedicated-agent-account) for why.
  - **One agent account for each author**, for example "Jane's agent" (`jane-agent@acme.com`). You can then see which author's agent did what, and give each account its own permissions. Each author has their own token, so there is no shared token to replace everywhere.
  - **Never one account for several agents or authors.** The history could not tell whose agent made a change, a token change would hit everyone at once, and every author's failed sign-ins would count toward one account lock.
  - **Each author enters their own Heretto username** (`HERETTO_USER`) in the extension's form. Every commit records it as the person accountable for the agent's work.
- **Permissions.** Give each agent account a role with only the permissions that the setup needs: read only for a Researcher, and edit permission only where the setup changes content. Heretto's permissions are the outer limit: the profile can only narrow them.
- **API tokens.** Each author creates a token for their agent account. See [Getting your API token](../README.md#getting-your-api-token).
- **Stored status values.** If the profile protects statuses or allows status values, find your organization's stored values. Use a test setup with writing on, for example the [Sandbox author](SETUPS.md#3-sandbox-author) setup. Ask the agent to start a unit of work and show the statuses. The result lists each status's stored name.

## 2. Write and test the profile

Start from the built-in profile that is nearest to what you want, in [`examples/profiles/`](../examples/profiles/). See [Your own setup: profiles](SETUPS.md#your-own-setup-profiles) for how to write and test it, and [Profiles](REFERENCE.md#profiles) for the format.

Example: a profile for a review team.

```toml
name = "Acme reviewers"
description = "Acme review team: Claude proposes every change as a suggestion or comment."

[settings]
access = "write"
suggest_only = true
```

Authors see the `name` and the `description` in Claude Desktop. Write the description for them.

Rules for a team profile:

- **No credentials.** A profile cannot hold an account or a token. Each author enters their own. (It can hold `org` and `base_url`. Then authors do not enter them.)
- **Folders and branches that differ between authors.** List them in `needs`, for example `needs = ["write_paths"]`. The form then asks each author for them.
- **No paths on your computer.** A path in the profile (for example `style_guide`) must exist on each author's computer. If it does not, the MCP server starts in [repair mode](TROUBLESHOOTING.md#heretto-is-not-connected-repair-mode). Leave such settings out. Then each author chooses the file in the settings page.
- **Asks and status rules are ceilings.** The profile can set `ask` (allow, ask or deny for each action), `status_rules` and `ask_statuses` in `[settings]`, or `actions`, `status_rules` and `ask_statuses` in `[policy]`. Authors can only make them stricter: for example, change **Ask first** to **Deny**, never to **Allow**. Where the profile does not name an action, its default is the ceiling. So if your team must be able to allow an action without asking, for example `publish`, the profile must set it to `allow`. See [Asking the person](REFERENCE.md#asking-the-person-approvals).
- **Test it before you build.** Use it yourself for a real task, and check that it refuses what it must refuse. Also check that it asks where it must ask.

## 3. Build the extension

You need the repository, [uv](https://docs.astral.sh/uv/) and Node. Run:

```bash
python desktop-extension/build.py --profile acme-reviewers.toml --name "Heretto CCMS (Acme reviewers)"
```

- `--profile` is your profile file. It is built into the extension, and is always selected.
- `--name` is optional: the name that authors see in Claude Desktop. The default is "Heretto CCMS (<the profile's name>)".

To roll out a built-in setup without changes, give its copy, for example `--profile examples/profiles/reviewer.toml`.

The script checks the profile as the MCP server does, then writes one file, `dist/heretto-ccms-<profile-name>-<version>.mcpb`, and prints its path. This file is the extension.

The extension's form has the connection (**Organization**, **Heretto address**, **Agent account**, **API token** and **Your Heretto username**), and a required field for the folders (`write_paths`) or the branch (`write_branches`) if the profile needs one. Authors can write a level there too, for example `dev:suggest`, if you tell them to. Everything else comes from the profile. Authors can narrow it further in the [settings page](HOW-IT-WORKS.md#the-settings-page) or the [access picker](HOW-IT-WORKS.md#the-access-picker), never widen it.

The profile can also set organization and address (`org`, `base_url`). Then the form does not ask for them.

Without `--profile` and `--name`, the script builds the standard extension, in which each author chooses a setup in the settings page.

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

Claude Desktop installs Python and what the MCP server needs. Authors do not need a terminal.

## Updating and rolling back

**Every build that you send needs a new version.** Claude Desktop does not replace an installed extension with a `.mcpb` file of the same version. So a new build with the same version, for example after a profile change, does not reach your authors.

**To give a build a new version,** pass it to the build script:

```bash
python desktop-extension/build.py --profile acme-reviewers.toml --version 1.0.1
```

This sets only the extension's version: the MCP server inside it keeps the release's version. The version is also in the file name, for example `dist/heretto-ccms-acme-reviewers-1.0.1.mcpb`. Use a plain version (`1.0.1`, not `1.0.1-acme`), higher than every build that you sent before. It can't be lower than the MCP server's release. When you take a new release of the MCP server, continue from the higher of your last build version and the release's version.

- **Update:** change the profile, or take the new release of the MCP server. Set a new version, build, and send the new file. Authors install it as in [5. What authors do](#5-what-authors-do). Claude Desktop replaces the older version.
- **Roll back:** keep each `.mcpb` file that you send. The simplest way back is to build the earlier profile or release again with a new, higher version, and send it as an update. Or tell authors to uninstall the extension in **Settings**, then **Extensions**, and then install the earlier file. After an uninstall, authors may need to fill in the form again.
- **Before they install,** authors ask Claude to finish or pause any open work.
- **Changes take effect** when Claude Desktop starts the MCP server again. Tell authors to quit Claude Desktop completely and open it again.

Keep a list of the versions that you sent, with the profile of each, so that you know which setup each author has. An author can check the profile in the settings page, or in the `connection` that the agent's `begin_work` result shows.

## What authors cannot change

**The profile is the limit.** Other settings can only narrow it:

- An author can limit the agent further, for example to one folder, in the [access picker](HOW-IT-WORKS.md#the-access-picker) or in a settings file.
- An author cannot widen it. For example, with a reviewer profile, nothing can turn off suggestions-only mode. A settings file cannot turn on a tool that the profile does not turn on. An author cannot change an action from **Ask first** to **Allow**, or make a status rule wider than the profile's. In the settings page, these choices are greyed out, with the reason.
- A setting that would widen the profile puts the MCP server in repair mode, with a message that names the setting. The full rules are in [How a profile combines with other settings](REFERENCE.md#how-a-profile-combines-with-other-settings).

![Nested boxes: the Heretto permissions of the agent's account contain the profile, which contains the settings (the settings page or file), which contain the access picker. Each layer can only narrow the one outside it, and Heretto's own rules apply inside every layer.](images/setup-limits.svg)

**This is a guardrail, not a security boundary.** The MCP server runs on the author's computer, with the token. An author or an agent with shell access could run a different MCP server. The real limit is the account's permissions in Heretto. See [SECURITY.md](SECURITY.md#trust-boundary).

## Teams that use Claude Code

Claude Code does not use the extension. Send the profile file instead:

1. Each author installs the MCP server (see [Install in Claude Code](../README.md#install-in-claude-code-and-other-apps)).
2. They save the profile as `~/.heretto-ccms-mcp/profiles/acme-reviewers.toml`. (The file name, not the `name` inside it, is what `HERETTO_PROFILE` selects.)
3. They set `HERETTO_PROFILE=acme-reviewers` in their settings file, together with their organization and account, and store their token in the system keychain.
