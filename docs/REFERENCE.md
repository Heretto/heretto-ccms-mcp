# Reference

This page lists every setting, the policy file format, the profile format, and every tool. It is for administrators and developers. To choose a setup, read [SETUPS.md](SETUPS.md) first. To understand how the MCP server works, read [HOW-IT-WORKS.md](HOW-IT-WORKS.md).

- [Settings](#settings)
  - [Where settings come from](#where-settings-come-from)
  - [All settings](#all-settings)
  - [Places and levels](#places-and-levels)
  - [The settings page and the Claude Desktop form](#the-settings-page-and-the-claude-desktop-form)
  - [Review tools and beta tools](#review-tools-and-beta-tools)
  - [Turning tools on and off](#turning-tools-on-and-off)
- [Profiles](#profiles)
- [Safety policy](#safety-policy)
  - [Paths](#paths)
  - [Finding paths and IDs](#finding-paths-and-ids)
  - [Simple settings](#simple-settings)
  - [Policy file](#policy-file)
  - [Operations](#operations)
  - [Locking, work types, metadata and protection](#locking-work-types-metadata-and-protection)
  - [Asking the person (approvals)](#asking-the-person-approvals)
- [Tools](#tools)
- [Installing by hand](#installing-by-hand)
- [Hosted mode (beta)](#hosted-mode-beta)

## Settings

### Where settings come from

The MCP server reads its settings from these places. A setting in an earlier place wins over the same setting in a later place:

1. **Environment variables.** The Claude Desktop extension turns its form (the connection only) into environment variables.
2. **A settings file** (an "env file"): the file that the [settings page](#the-settings-page-and-the-claude-desktop-form) writes, or that `HERETTO_ENV_FILE` names. If `HERETTO_ENV_FILE` is not set, the MCP server reads `~/.heretto-ccms-mcp/.env`, if that file exists. The MCP server never reads a `.env` file in the folder where it starts. Thus a file in an agent's workspace cannot change the configuration.
3. **A profile**, if `HERETTO_PROFILE` names one. A profile is a limit: other settings can only make it narrower. See [Profiles](#profiles).

Rules for every setting. A setting that breaks one of them puts the MCP server in [repair mode](TROUBLESHOOTING.md#heretto-is-not-connected-repair-mode): Claude gets no Heretto tools, only `open_settings`, and tells you what to fix.

- **Unknown names put the MCP server in [repair mode](TROUBLESHOOTING.md#heretto-is-not-connected-repair-mode).** A `HERETTO_*` environment variable or settings-file key that the MCP server does not know is refused. Thus a spelling mistake cannot leave a limit off. This includes a `HERETTO_*` variable that your shell profile exports for a different program. (`HERETTO_TEST_*` variables are for the integration tests. The MCP server ignores them.) Names are not case-sensitive.
- **Empty values put the MCP server in repair mode.** A setting with nothing after `=` is refused, so that an unset value in a launcher cannot remove a limit. This includes `HERETTO_API_TOKEN`: if the token is in the system keychain, **delete the `HERETTO_API_TOKEN` line**. Do not leave it empty.
- **Paths are checked.** Files and folders must exist and must be absolute paths. A path that starts with `~` is accepted.
- **When changes take effect.** Every session of the MCP server checks the settings file at each tool call. A change saved in the settings page, by `heretto-ccms-mcp configure` or by hand applies at that session's next call. If the session has a unit of work open, what the new settings take away applies at once: places, levels, tools that are turned off, suggestions-only mode, protected statuses, allowed metadata values, and stricter [asks](#asking-the-person-approvals) and status rules. What they add waits until the work finishes or pauses. Environment variables, the Claude Desktop extension's form and profile files apply when the client starts the MCP server again.

In the settings file, each line is `NAME=value`, with no spaces around `=` and no quotes. Lines that start with `#` are comments. [`.env.example`](../.env.example) is a commented example.

### All settings

"Policy file" is the name in a [policy file](#policy-file), or in a profile's `[policy]` table. A profile's `[settings]` table takes the environment variable names in lowercase, without `HERETTO_` (for example `write_paths`).

#### Connection

| Environment variable | Settings page | Default | Effect |
|---|---|---|---|
| `HERETTO_ORG` | Organization | Required | Your organization's name: the first part of your Heretto address (`acme` in `acme.heretto.com`) |
| `HERETTO_USER` | Your Heretto account | Required | Your own Heretto account email. Every commit names you as the person on whose behalf the agent works. A profile cannot set it |
| `HERETTO_AGENT_ACCOUNT` | Agent account | Optional | A dedicated Heretto account for the agent. If set, the agent signs in with this account instead of yours. It cannot be the same as `HERETTO_USER`. When not set, your own account is used |
| `HERETTO_API_TOKEN` | API token | The system keychain | The API token for the account that signs in (`HERETTO_AGENT_ACCOUNT` if set, otherwise `HERETTO_USER`). See [Getting your API token](../README.md#getting-your-api-token). If the variable is not set, the MCP server reads the token from the system keychain |
| `HERETTO_BASE_URL` | Heretto address | `https://{HERETTO_ORG}.heretto.com` | The address of your Heretto instance. It must be `https://` with nothing after the host name |
| `TIMEOUT` | — | `30` | The time limit for each request to Heretto, in seconds. This name has no `HERETTO_` prefix. Thus the MCP server cannot find a spelling mistake in it in your environment (only in the settings file) |
| `HERETTO_ENV_FILE` | — | `~/.heretto-ccms-mcp/.env`, if it exists | The settings file, by absolute path. Empty means the default file |
| `HERETTO_PROFILE` | Setup | None | A [profile](#profiles): a built-in name, a file path, or the name of a file in `~/.heretto-ccms-mcp/profiles/`. You cannot use it together with `HERETTO_POLICY_FILE` |

#### Access and changes

| Environment variable | Policy file | Settings page | Default | Effect |
|---|---|---|---|---|
| `HERETTO_ACCESS` | `access` | Set from the places (a place above Read only allows changes) | `read` | The most the agent may do anywhere: `none`, `read` or `write` |
| `HERETTO_WRITE_PATHS` | `[[scope]]` with `path`, `access = "write"`, and optionally `level` and `create` | Where Claude works (folders) | None | Folders where the agent may change content, each as `place:level` (see [Places and levels](#places-and-levels)). **If you set `HERETTO_ACCESS=write` and no write paths or write branches, the agent can change content anywhere the account can** |
| `HERETTO_WRITE_BRANCHES` | `[[scope]]` with `branch`, `access = "write"`, and optionally `level` and `create` | Where Claude works (branches) | None | Branches where the agent may change content, each as `place:level` |
| `HERETTO_OWN_STATUSES` | `own_statuses` (top level) | Statuses: **Claude's own** | The first status in Heretto's workflow that allows edits | The statuses in which a document that the agent's account owns is its own content: the agent edits it directly, whatever the place's level. A document with no status also counts, and so does one with a status that Heretto doesn't have (Heretto gives new documents the status `draft` even where it has no such status). They must be statuses that Heretto allows edits in. New documents that the agent creates get the first of these statuses, in Heretto's order, even where **Claude may set it** is **Deny** for it. A status that Heretto doesn't have, or doesn't allow edits in, stops `begin_work`. See [Your content and other people's](HOW-IT-WORKS.md#your-content-and-other-peoples) |
| `HERETTO_ALLOWED_STATUSES` | `[metadata.allowed] status` | Statuses: **Claude may set it** (each status that is not **Deny**) | Any of the organization's statuses | The statuses that the agent may give a document. Heretto's own rules still apply: a status change is an edit, so the document's current status must allow edits. A status that Heretto doesn't have is always refused. A status named here that Heretto doesn't have stops `begin_work`. |
| `HERETTO_ASK_STATUSES` | `ask_statuses` (top level) | Statuses: **Claude may set it** = **Ask first** | None | Statuses that the agent may set only after the person approves (see [Asking the person](#asking-the-person-approvals)), for example `approved`. If `HERETTO_ALLOWED_STATUSES` is set, a status here must also be in it. A status here that Heretto doesn't have stops `begin_work` |
| `HERETTO_STATUS_RULES` | `[status_rules]` (top level) | Statuses: **Claude may do** | None: Heretto's rule for each status | What the agent may do in documents with a status, as `status:rule`, for example `in_review:suggest,approved:ask`. Rules, strictest first: `read` (no changes), `comment` (comments only), `suggest` (suggestions and comments), `ask` (any change, after the person approves it), `edit` (as in Heretto). A rule can only make Heretto's own rule for the status stricter, never wider. A status here that Heretto doesn't have stops `begin_work` |
| `HERETTO_ASK` | `[actions]` (top level) | When Claude asks | See [the actions](#asking-the-person-approvals) | `allow`, `ask` or `deny` for actions that need a person's judgement, as `action:rule`, for example `publish:deny,shared_content:ask`. Actions that you do not name keep their defaults. An unknown action or rule puts the MCP server in repair mode |
| `HERETTO_ASK_WITH` | — | — | `app,dialog,browser` | The ways that the MCP server may ask the person, in the order to try: `app` (in the app, with MCP elicitation), `dialog` (a dialog on the computer), `browser` (a one-time page on 127.0.0.1). `none`: no way, so each ask is refused (for example in runs with no person present). An unknown value puts the MCP server in repair mode. A profile can set it (`ask_with`), for example to turn off the browser page for a team; the user's own value replaces the profile's. See [Asking the person](#asking-the-person-approvals) |
| — | `default_level`, `default_create` (top level) | Everything else | `edit`, and create only at `edit` | With `default_access = "write"`: the level and create permission where no scope applies |
| `HERETTO_READ_PATHS`, `HERETTO_READ_BRANCHES` | `[[scope]]` with `access = "read"`, and `default_access = "none"` | Everything else: No access | None: the agent can read everything the account can read | If set, the agent can read only these places (and the write paths and branches). With `HERETTO_ACCESS=write`, you must then also set a write path or write branch |
| `HERETTO_SUGGEST_ONLY` | `suggest_only` (top level) | Suggestions only | `false` | Suggestions-only mode: the agent can propose changes and comment, but cannot change content directly. See [Suggestions-only mode](HOW-IT-WORKS.md#suggestions-only-mode). You can use this variable together with a policy file or a profile: if either one turns the mode on, it is on. The page's **On, but Claude may ask you for a direct change** also writes `HERETTO_ASK=suggest_only_edits:ask` |
| `HERETTO_PROTECT_STATUS` | `[protect]` `status = [...]` | Statuses: **Claude may do** = **Read only** | None | The agent cannot change documents that have one of these status values, for example `approved,published`. Use the stored values; one that Heretto doesn't have stops `begin_work`. Heretto's own editing rule for each status applies anyway |
| `HERETTO_DENY_OPERATIONS` | `[operations]` `deny = [...]` | — | None | [Operations](#operations) that are not allowed anywhere |
| `HERETTO_WHEN_LOCKED` | `[locking]` `when_locked` | — | `skip` | What a write does when another person holds an exclusive lock: `skip`, `ask` or `wait`. With `ask`, the MCP server asks the person to wait or skip (see [Locking](#locking-work-types-metadata-and-protection)) |
| — | `[locking]` `hold`, `when_collaborative`, `wait_timeout` | — | `change`, `skip`, `600` | See [Locking](#locking-work-types-metadata-and-protection) |
| — | `[metadata.allowed]` | — | No limit (a status must be one of the organization's) | The metadata values the agent may set, for each field |
| — | `[work_types.<name>]` | — | None | Work types that the agent can choose when it starts work |
| `HERETTO_POLICY_FILE` | — | — | None | A [policy file](#policy-file), by absolute path. You cannot use it together with the simple policy settings in this table (`HERETTO_ACCESS`, `HERETTO_WRITE_PATHS`, `HERETTO_READ_PATHS`, `HERETTO_DENY_OPERATIONS`, `HERETTO_WHEN_LOCKED`, `HERETTO_PROTECT_STATUS`, `HERETTO_OWN_STATUSES`, `HERETTO_ALLOWED_STATUSES`, `HERETTO_ASK`, `HERETTO_STATUS_RULES`, `HERETTO_ASK_STATUSES` and the branch settings). If you set both, the MCP server starts in repair mode. `HERETTO_SUGGEST_ONLY` is the exception |

#### Agent, files and tools

| Environment variable | Settings page | Default | Effect |
|---|---|---|---|
| `HERETTO_AGENT_ID` | Name recorded on changes | None | A short name for the agent, recorded on every commit. Letters, digits and `. _ @ -`, up to 64 characters. **Writing requires it**: with write access and no agent ID, the MCP server starts in repair mode |
| `HERETTO_STATE_DIR` | — | `~/.heretto-ccms-mcp` | The folder for the MCP server's local files: the journal, the audit logs, the access picker's choice, publishing output and exported reports |
| `HERETTO_UPLOAD_DIRS` | Images folder | None: no uploads | Folders that `upload_file` and `replace_file` may read from, separated by commas. Without this setting, the upload tools are not available. See [Files](HOW-IT-WORKS.md#files-images-and-uploads) |
| `HERETTO_STYLE_GUIDE` | Style guide | None | A Markdown style guide for `get_style_rules`. See [Style guide](HOW-IT-WORKS.md#style-guide) |
| `HERETTO_PUBLISH_SCENARIOS` | Beta features: publishing scenarios | None: no publishing | Publishing scenario IDs that the agent may run, separated by commas. The publishing tools are also [beta tools](#beta-tools). See [Publishing](HOW-IT-WORKS.md#publishing) |
| `HERETTO_ENABLE_TOOLS` | Beta features | None | [Beta tools](#beta-tools) to turn on |
| `HERETTO_DISABLE_TOOLS` | — | None | Tools to turn off. This wins over `HERETTO_ENABLE_TOOLS` |

Values in lists are separated by commas.

### Places and levels

Where the agent may change content, each place has two settings: the **level** for other people's content, and whether the agent **can create** new content there. The agent's own drafts are not limited by the level (see [Your content and other people's](HOW-IT-WORKS.md#your-content-and-other-peoples)).

In a settings file or a profile, write each place in `HERETTO_WRITE_BRANCHES` or `HERETTO_WRITE_PATHS` as `place:level`:

| Write | Other people's content | Can create |
|---|---|---|
| `staging` or `staging:edit` | Edit | Yes |
| `staging:edit-create` | Edit | No |
| `staging:suggest` | Suggest | No |
| `staging:suggest+create` | Suggest | Yes |
| `staging:ask` | Edit, ask first: suggestions and comments freely, a direct change after the person approves it | Yes |
| `staging:suggest?create` | Suggest | Ask first |
| `master/docs/admin-guide:comment` | Comment | No |
| `master/docs/drafts:read+create` | Read only: the agent only adds new content | Yes |

- Levels: `read`, `comment`, `suggest`, `ask`, `edit` (`view`, Heretto's name for **Read only**, also works). Case does not matter. Without a level, a place is `edit`. `ask` is **Edit, ask first** on the settings page.
- Creating is on for `edit` and `ask`, and off for the other levels, unless you add `+create` (yes), `-create` (no) or `?create` (ask the person before the agent creates content there). On the settings page, **New content** is **Can create**, **Ask first** or **Can't create**.
- Separate places with commas: `HERETTO_WRITE_BRANCHES=agent-work,staging:suggest`.
- When you set both folders and branches, a folder's level and creating cannot go beyond its branch's.
- In a policy file, give a write scope `level = "suggest"` and `create = true`. `level = "ask"` and `create = "ask"` also work.
- With a profile, a place that you add can only narrow the profile: a lower level, or less creating (`ask` is less than yes, and no is less than `ask`). **Edit, ask first** is lower than **Edit** and higher than **Suggest**.

The access picker can lower the level and turn off creating during a chat, at any place.

### The settings page and the Claude Desktop form

**The settings page** sets everything in this section, from lists that it reads from Heretto. It writes your settings file. Open it with "open Heretto settings" in a Claude Desktop chat, or `heretto-ccms-mcp configure [--env-file PATH]` in a terminal. `--env-file` names the settings file to edit; without it, `configure` edits the file that `HERETTO_ENV_FILE` names, or else `~/.heretto-ccms-mcp/.env`. `configure` opens the page in your browser and does not print its one-time address, unless you run it in a terminal or add `--print-url`. See [The settings page](HOW-IT-WORKS.md#the-settings-page).

**The Claude Desktop extension's form** has only the connection:

| Field | What it sets |
|---|---|
| Organization, Heretto address, Your account, API token, Agent account | `HERETTO_ORG`, `HERETTO_BASE_URL`, `HERETTO_USER`, `HERETTO_API_TOKEN`, `HERETTO_AGENT_ACCOUNT`. Claude Desktop keeps the token in secure storage, not in a file |

The extension also reads the settings file, `~/.heretto-ccms-mcp/.env`. The form's connection fields win over the same settings in the file. Until the settings file allows changes, Claude only reads.

> **Why so few fields?** A Claude Desktop extension form can have only text, number, on/off, folder and file fields. It cannot list your branches, search your folders or offer a list of choices. These are limits of Claude Desktop, not of the MCP server. So the form only connects, and the settings page does the rest.

An extension that an administrator built for a team (see [DEPLOYING.md](DEPLOYING.md)) has its profile built in. Its form also asks for the folders or the branch that the profile needs, if any.

### Review tools and beta tools

**The review tools are on whenever writing is on.** You do not turn them on. You can turn off any of them with `HERETTO_DISABLE_TOOLS`.

| Tools | What they do | Notes |
|---|---|---|
| `suggest_change`, `add_draft_comment`, `resolve_draft_comment`, `resolve_suggestion` | Propose a small text change; add and resolve DITA draft comments; accept or reject a suggestion | While one of these is off, the matching `edit_document` operation is off too (`comment`, `resolve_comment`, `resolve_suggestion`). `edit_document` with `track_changes` works in all cases |
| `add_comment`, `reply_to_comment`, `set_comment_status`, `card_suggestions` | Review panel comments: add, reply, resolve, reopen and archive; give older suggestions their cards | `list_comments` is always on |
| `suspend_work` | Pause work | `list_work` and `resume_work` are also on |
| `analyze_impact` | Impact analysis | It only reads, so it is on also when the MCP server is read-only |

<a id="beta-tools"></a>**These 6 tools are in beta.** They are off until you turn them on with `HERETTO_ENABLE_TOOLS`. They act outside the document (publishing, translation jobs), or are experimental. This is the complete list. Other pages link here.

| Tools | What they do | Notes |
|---|---|---|
| `add_topic_comment` | Experimental. A Review panel comment on a whole document, with no anchor in the content | Heretto's Review panel shows it as "Not in content". See [Whole-topic comments](HOW-IT-WORKS.md#whole-topic-comments-experimental) |
| `list_publishing_scenarios`, `publish`, `get_publish_job`, `download_publish_output` | Publishing | They also need `HERETTO_PUBLISH_SCENARIOS` |
| `create_localization_job` | Start a translation job | The localization read tools are always on |

To turn on all of them:

```env
HERETTO_ENABLE_TOOLS=add_topic_comment,list_publishing_scenarios,publish,get_publish_job,download_publish_output,create_localization_job
```

### Turning tools on and off

- `HERETTO_ENABLE_TOOLS` turns on beta tools. `HERETTO_DISABLE_TOOLS` turns off any tool, for example `edit_document` or `publish`. Separate names with commas.
- A tool that is off is not listed. A call to it is refused, with the same answer for all arguments.
- If a tool is named in both settings, it stays off.
- The switches cannot give the agent more than the [safety policy](#safety-policy) allows. For example, `analyze_impact` with read-only settings only reads. Turning on a write tool does not turn on writing.
- An unknown tool name, or a switch that is set but empty, puts the MCP server in repair mode. The error lists the valid names.
- **Turning off `add_comment`** with `HERETTO_DISABLE_TOOLS` also stops suggestions from getting Review panel cards.
- To turn off a group of tools that do the same thing, deny the [operation](#operations) with `HERETTO_DENY_OPERATIONS` instead.

## Profiles

A profile is one TOML file that defines a whole setup. You choose a profile with `HERETTO_PROFILE`, or under **Setup** in the settings page (which lists the built-in profiles and the files in `~/.heretto-ccms-mcp/profiles/`). [SETUPS.md](SETUPS.md#your-own-setup-profiles) tells how to write, test and share one. [DEPLOYING.md](DEPLOYING.md) tells how to build one into an extension for your team.

### Choosing a profile

`HERETTO_PROFILE` takes one of these:

- **A built-in name:** `researcher`, `reviewer`, `sandbox`, `branch` or `maintainer`. These are the [five setups](SETUPS.md). Copies are in [`examples/profiles/`](../examples/profiles/), to use as a start for your own.
- **A file,** by absolute path (or a path that starts with `~`), for example `/Users/you/profiles/acme-reviewers.toml`.
- **A name,** for example `acme-reviewers`: lowercase letters, digits, `-` and `_`. The MCP server then reads `profiles/acme-reviewers.toml` in the state folder (by default `~/.heretto-ccms-mcp/profiles/acme-reviewers.toml`).

Without a profile, the settings alone decide. With no settings, that is the Researcher setup: read-only.

### Profile format

```toml
name = "Acme reviewers"
description = "Acme review team: suggestions and comments only."
needs = ["write_paths"]

[settings]
access = "write"
suggest_only = true
```

A profile with a `[policy]` table instead of policy settings:

```toml
name = "Acme maintenance"
description = "Changes in the docs repository of the dev branch; approved and published documents protected."

[policy]
access = "write"
default_access = "read"

[[policy.scope]]
path = "dev/docs"
access = "write"

[policy.protect]
status = ["approved", "published"]
```

| Key | Required | Meaning |
|---|---|---|
| `name` | Yes | The profile's name, as people see it. A built-in profile's file name (such as `reviewer`) is what you select; its `name` (such as `Reviewer`) is what is shown |
| `description` | No | Who the profile is for and what it allows. A team extension shows it |
| `needs` | No | Settings that each person must give, for example `["write_paths"]` or `["write_branches"]`. Without them, the MCP server starts in repair mode |
| `[settings]` | No | Server settings, in lowercase and without `HERETTO_` (see below) |
| `[policy]` | No | A policy in the [policy file](#policy-file) format (without `version`), for rules that the simple settings cannot express. You cannot use it together with the policy settings in `[settings]` (`access`, `write_paths` and the others) |

`[settings]` can have: `org`, `base_url`, `timeout`, `access`, `read_paths`, `read_branches`, `write_paths`, `write_branches`, `deny_operations`, `when_locked`, `protect_status`, `own_statuses`, `allowed_statuses`, `ask`, `status_rules`, `ask_statuses`, `suggest_only`, `agent_id`, `state_dir`, `upload_dirs`, `style_guide`, `publish_scenarios`, `enable_tools` and `disable_tools`. A list can be a TOML list (`["a", "b"]`) or text with commas (`"a,b"`). `suggest_only` is `true` or `false`.

A profile cannot have `account`, `api_token` (these belong to each person), `policy_file` (use `[policy]`), `profile` or `env_file`. Unknown keys put the MCP server in repair mode.

### How a profile combines with other settings

The profile is a limit. Your other settings (environment variables, the settings file, the settings page) can make it narrower. They cannot make it wider. A setting that would make it wider puts the MCP server in repair mode, with a message such as `Profile 'Reviewer': HERETTO_SUGGEST_ONLY=false would turn off suggestions-only mode; your settings can only narrow a profile, never widen it`.

![Nested boxes: the Heretto permissions of the agent's account contain the profile, which contains the settings (the settings page or file), which contain the access picker. Each layer can only narrow the one outside it, and Heretto's own rules apply inside every layer.](images/setup-limits.svg)

| Your setting | With a profile |
|---|---|
| `HERETTO_ACCESS` | Can lower the profile's access (for example `read`), not raise it |
| `HERETTO_WRITE_PATHS`, `HERETTO_WRITE_BRANCHES`, `HERETTO_READ_PATHS`, `HERETTO_READ_BRANCHES`, `HERETTO_DENY_OPERATIONS` | Narrow where the agent may read or change content. A place's level and creating can only be lower than the profile's there. A place outside the profile's access puts the MCP server in repair mode |
| `HERETTO_OWN_STATUSES` | If the profile names its own statuses: can name only those (fewer is stricter). If it doesn't (the built-in profiles don't), can name any |
| `HERETTO_ALLOWED_STATUSES` | If the profile names the statuses the agent may set: can name only those. If it doesn't, can name any |
| `HERETTO_SUGGEST_ONLY` | `true` turns the mode on. `false` puts the MCP server in repair mode if the profile turns the mode on |
| `HERETTO_PROTECT_STATUS` | Adds protected statuses to the profile's |
| `HERETTO_ASK` | Each action can only be as strict as the profile's rule for it, or stricter: `deny` is stricter than `ask`, and `ask` is stricter than `allow`. Where the profile does not name an action, the action's default is the limit. For example, if the profile leaves `publish` at `ask`, you can set `publish:deny` but not `publish:allow` |
| `HERETTO_STATUS_RULES` | Each status's rule can only be as strict as the profile's rule for it, or stricter (strictest first: `read`, `comment`, `suggest`, `ask`, `edit`). Where the profile names no rule for a status, you can set any rule |
| `HERETTO_ASK_STATUSES` | Adds statuses to ask about to the profile's |
| `HERETTO_ENABLE_TOOLS` | Can name only beta tools that the profile turns on. If the profile turns on no beta tools, any value puts the MCP server in repair mode |
| `HERETTO_DISABLE_TOOLS` | Adds to the profile's list |
| `HERETTO_PUBLISH_SCENARIOS` | If the profile lists scenarios, you can only name some of them. If it does not, you give the list |
| `HERETTO_UPLOAD_DIRS` | If the profile sets upload folders, yours must be inside them |
| `HERETTO_POLICY_FILE` | Not allowed with a profile: the MCP server starts in repair mode. Use the profile's `[policy]` table |
| Other settings (`HERETTO_BASE_URL`, `HERETTO_AGENT_ID`, `HERETTO_STATE_DIR`, `HERETTO_STYLE_GUIDE`, `HERETTO_WHEN_LOCKED`, `TIMEOUT`) | These are not permissions. The profile's value is a default, and your setting replaces it |

In the settings page, a profile shows as the selected setup, and the page offers only what narrows it. In an extension that an administrator built with a profile, the profile is always selected. See [DEPLOYING.md](DEPLOYING.md).

The `connection` in the results of `begin_work` and `current_work` names the profile.

## Safety policy

The safety policy says what the agent may read and change. The MCP server checks it before every request to Heretto. A refused call returns an error that names the rule, such as `Policy does not allow '<operation>' on <path>`. Nothing changes in Heretto. (Before it decides on a write, the MCP server can read where the target is.)

You set the policy in one of two ways:

- **[Simple settings](#simple-settings)** (`HERETTO_ACCESS`, `HERETTO_WRITE_PATHS` and others), for most setups.
- **A [policy file](#policy-file)** (`HERETTO_POLICY_FILE`), for full control.

You cannot use both (`HERETTO_SUGGEST_ONLY` is the exception). A [profile](#profiles) can contain either one, in its `[settings]` or its `[policy]` table.

The MCP server logs its decisions about write requests to stderr, for example `policy DENY add_lock main/docs/documents/a.dita`. It does not log read decisions there.

### Paths

A scope is a repository path in the form `{branch}/{repository}/documents/...`, for example `master/docs/documents/guides`. The long form `/db/organizations/{org}/repositories/{branch}/...` is also accepted. A policy file can also name a folder by its UUID.

Paths match whole names, and capital letters are important. `docs/sandbox` includes `docs/sandbox/a.dita`. It does not include `docs/sandbox-old`.

A branch or repository name that does not exist puts the MCP server in repair mode. The MCP server does not find a path below the repository that does not exist: that path matches nothing. Thus check each path before you use it.

### Finding paths and IDs

Heretto does not show a folder's repository path or UUID in an obvious place. Ask the agent. Connect it read-only first (the default), then ask, for example:

> List the Heretto branches. Then find the folder named agent-sandbox (search with search_type FOLDERS_ONLY) and tell me its repository path (xmldb-uri) and UUID.

`search` with `search_type` set to `FOLDERS_ONLY` finds folders by name in a branch. `get_folder` and `get_document` give the repository path as `xmldb-uri`. Copy the path exactly.

### Simple settings

| Setting | Effect |
|---|---|
| `HERETTO_ACCESS` | `read` (default), `write` or `none` |
| `HERETTO_WRITE_PATHS`, `HERETTO_WRITE_BRANCHES` | The agent may change content only here. If you set both, both must match: the agent may change content only in those folders, and each folder must be on one of those branches (a folder on another branch puts the MCP server in repair mode). **If you set neither with `HERETTO_ACCESS=write`, the agent may change content anywhere the account can** |
| `HERETTO_READ_PATHS`, `HERETTO_READ_BRANCHES` | If set, the agent may read only these places and the write places. With `HERETTO_ACCESS=write`, you must also set a write path or branch |
| `HERETTO_SUGGEST_ONLY` | `true`: [suggestions-only mode](HOW-IT-WORKS.md#suggestions-only-mode) |
| `HERETTO_DENY_OPERATIONS` | [Operations](#operations) that are not allowed anywhere |
| `HERETTO_WHEN_LOCKED` | What a write does when another person holds an **exclusive** lock: `skip` (default), `ask` or `wait`. The agent always skips documents that are open in Heretto's editor (collaborative locks), unless a policy file sets `[locking] when_collaborative` |
| `HERETTO_PROTECT_STATUS` | The agent cannot change documents with these `status` values, for example `approved,published` |
| `HERETTO_STATUS_RULES` | A stricter rule than Heretto's for some statuses, for example `in_review:suggest` |
| `HERETTO_ASK_STATUSES` | Statuses that the agent may set only after the person approves, for example `approved` |
| `HERETTO_ASK` | `allow`, `ask` or `deny` for each [action](#asking-the-person-approvals), for example `publish:deny` |

Example: the agent may change content in two sandbox folders, and may not create folders:

```env
HERETTO_ACCESS=write
HERETTO_WRITE_PATHS=dev/docs/documents/sandbox,dev/docs/documents/sandbox-2
HERETTO_DENY_OPERATIONS=create_folder
```

### Policy file

Set `HERETTO_POLICY_FILE` to the absolute path of a TOML file. [`examples/policy.toml`](../examples/policy.toml) is a complete example with comments.

```toml
version = 1               # required, and must be 1
access = "write"          # the ceiling: none | read | write
default_access = "read"   # the level for places that no scope matches
suggest_only = false      # true: suggestions-only mode
own_statuses = ["draft"]  # where the agent's own documents are its own
ask_statuses = ["approved"]  # statuses set only after the person approves

[operations]
deny = ["create_folder"]  # or allow = [...], as an allowlist

[actions]                 # allow | ask | deny; the others keep their defaults
publish = "deny"
shared_content = "ask"

[status_rules]            # stricter than Heretto: read | comment | suggest | ask | edit
in_review = "suggest"

[[scope]]
path = "dev/docs/documents/sandbox"   # or folder = "<uuid>", or branch = "dev"
access = "write"

[[scope]]
branch = "staging"
access = "write"
level = "suggest"   # other people's content: read | comment | suggest | ask | edit
create = false      # true | false | "ask"; default: true only at edit and ask

[[scope]]
path = "dev/docs/documents/sandbox/published"
access = "read"
operations.deny = ["get_document_bundle"]
```

Unknown keys put the MCP server in repair mode. Thus a spelling mistake cannot make access wider.

**How the MCP server decides a request:**

1. The global `[operations]` lists apply first.
2. For the target's path, the most specific (longest) matching scope gives the access level. A path that no scope matches gets `default_access`.
3. Nothing is more than the global `access` ceiling.
4. The `operations.deny` lists of all matching scopes add together.
5. Where changes are allowed, the same scope gives the level for other people's content and whether creating is allowed (`default_level` and `default_create` where no scope matches). See [Places and levels](#places-and-levels).

**When reads are limited** (`default_access` or a scope below `read`):

- Folder lists, dependencies, inbound links and branch lists leave out everything outside the readable places.
- Search runs only in readable folders. The MCP server removes hits outside them, and it removes totals and facets, because they could show hidden content.
- A bundle is refused if one of its dependencies is outside the readable places.
- Reports and publishing output have more limits. See [SECURITY.md](SECURITY.md).

### Operations

The policy works on **operations**, not tool names. `HERETTO_DENY_OPERATIONS`, `[operations]` and `operations.deny` take these names. An unknown name puts the MCP server in repair mode. The error lists the valid names.

| Operation | Tools it covers |
|---|---|
| `get_document` | `get_document`, and every write to an existing document |
| `get_document_content` | `get_document_content`, `read_document`, `find_in_document`, `list_reviews` |
| `get_document_bundle`, `get_folder`, `get_dependencies`, `get_releases`, `search` | The tool with the same name |
| `get_branches` | `get_branches`, and the access picker (`choose_access`, `access_find_folders`, `access_save`) |
| `get_lock` | `get_lock`, and every write to an existing document |
| `get_inbound_links` | `get_inbound_links`, `analyze_impact` |
| `create_document` | `create_document`, `upload_file` |
| `create_folder` | `create_folder` |
| `update_document_content` | `edit_document`, `declare_scope`, `update_document_content`, `replace_file`, the review tools `suggest_change`, `add_draft_comment`, `resolve_draft_comment`, `resolve_suggestion`, and archiving a comment with `set_comment_status` (archiving removes the comment's anchor) |
| `update_metadata` | `update_metadata` |
| `get_comments` | `list_comments` (which also reads the content, and thus needs `get_document_content`), and the checks before `reply_to_comment` and `set_comment_status` |
| `add_comment` | `add_comment` (its anchor also needs `update_document_content`); the Review panel card of each new suggestion (without this operation, suggestions have no card, and the result has a `cards_note`); updates to the text of the agent's own cards; `card_suggestions`; `add_topic_comment`; and `reply_to_comment` when it gives the agent's own suggestion its card |
| `add_comment_reply`, `set_comment_status` | `reply_to_comment`, `set_comment_status`. `set_comment_status` also covers closing a suggestion's card when `resolve_suggestion` resolves it, and archiving the agent's own card when an edit removes its suggestion |
| `delete_comment` | No tool. The MCP server uses it to withdraw a comment whose anchor it could not write |
| `get_quality_report` | `get_quality_report`, `export_quality_report`, `get_content_overview`, `get_insights_report` |
| `add_lock`, `remove_lock` | `checkout_document`, `release_document`, and every write to an existing document |
| `open_commit` | `begin_work`, `current_work`, `finish_work`, `suspend_work`, `list_work`, `resume_work`, `begin_change`, `commit_change`, and every write |
| `finalize_commit` | Every write |
| `list_publishing_scenarios`, `publish`, `get_publish_job`, `download_publish_output` | The tool with the same name |
| `list_locales`, `get_localization_status`, `list_localization_jobs`, `create_localization_job` | The tool with the same name |
| `get_configuration` | `list_templates`. (The MCP server always reads statuses and templates for its own rules.) |
| `get_template` | `get_template`, and `create_document` from a template. It reads only the files that Heretto lists as templates, in any folder |
| `get_published_document` | No tool yet |

Thus, if you deny `update_document_content`, you turn off `edit_document` and all the review tools.

**Writes need these operations:** `get_document`, `get_lock`, `add_lock`, `remove_lock`, `open_commit` and `finalize_commit`. On an MCP server that writes, do not deny them, and include them in an `allow` list. To turn off one tool, use [`HERETTO_DISABLE_TOOLS`](#turning-tools-on-and-off) instead.

**Suggestions-only mode cannot be made with operations.** Direct and tracked edits both use `update_document_content`. Use `HERETTO_SUGGEST_ONLY`.

### Locking, work types, metadata and protection

These sections go in a policy file (or a profile's `[policy]` table). The simple settings `HERETTO_WHEN_LOCKED` and `HERETTO_PROTECT_STATUS` cover the most usual needs.

| Section | Default | Purpose |
|---|---|---|
| `[locking]` | `hold = "change"`, `when_locked = "skip"`, `when_collaborative = "skip"`, `wait_timeout = 600` | `hold`: release each lock after its change (`"change"`), or at `finish_work` (`"work"`). `when_locked` (another person's exclusive lock) and `when_collaborative` (the document is open in Heretto's editor): `"skip"` (record it and continue), `"ask"` (the MCP server asks the person: **Wait for the lock** or **Skip this document**; if it cannot ask them, or gets no answer, the result is `needs_decision` and the agent asks its user) or `"wait"` (up to `wait_timeout` seconds) |
| `[work_types.<name>]` | None | Work types that the agent can choose in `begin_work` (`kind`). Each has a `description` and can change the `locking` values. Only the listed types exist. The agent sees each type and its description, so say when to use it |
| `[metadata.allowed]` | None | The **stored** values the agent may set, for each field, for example `status = ["in_review"]`. The MCP server refuses other values and lists the allowed ones. `["*"]` allows all values. Fields that are not listed have no limit, but a status must always be one of the organization's |
| `[protect]` | None | The agent cannot change documents whose metadata has one of these values, for example `status = ["approved", "published"]`. On the settings page, **Read only** in the **Claude may do** column of the **Statuses** table writes `HERETTO_PROTECT_STATUS` |
| `[status_rules]` | None | For each stored status name, a stricter rule than Heretto's: `read`, `comment`, `suggest`, `ask` or `edit` (see `HERETTO_STATUS_RULES` in [All settings](#access-and-changes)) |
| `[actions]`, `ask_statuses` | The defaults in [Asking the person](#asking-the-person-approvals); none | `allow`, `ask` or `deny` for each action; the statuses that the agent may set only after the person approves |

About these rules:

- **Stored values.** Status values are the values stored on the document. They can be different from the labels that people see in Heretto. Each organization has its own values. `begin_work` lists the organization's statuses with their stored names. It also warns about an allowed status that Heretto does not have.
- **Matching.** Field names do not need the same capital letters. Status values are matched as Heretto matches them. `[protect]` values are matched without capital letters and without spaces at the start or end.
- **Protection is strict.** When protection is set and Heretto gives no metadata for a document, the agent does not change the document. The MCP server checks protection before it takes the lock and again after.
- **No lock breaking.** The agent cannot break another person's lock through the MCP server.
- **Keep approval with people.** By default the agent can set any of the organization's statuses. To stop it approving its own work, allow only the statuses it may hand work on to, for example `status = ["in_review"]`. Or let a person approve each one: `ask_statuses = ["approved"]`. In the settings page, set **Claude may set it** to **Deny** or **Ask first** in the **Statuses** table.
- **Status rules are stricter, never wider.** A status rule applies after Heretto's own rule for the status. `suggest` on a status where Heretto allows edits makes the agent suggest there. `edit` on a status where Heretto allows only comments changes nothing: Heretto's rule still applies.

### Asking the person (approvals)

Most rules for the agent are **allow**, **ask** or **deny**. With **ask**, the MCP server stops before the action and asks the person. The model never sees the question, and it cannot answer it. It sees only the result: the action is done, or it is refused with the reason. See [When Claude asks you](HOW-IT-WORKS.md#when-claude-asks-you) for what the person sees.

**The actions.** Set them with `HERETTO_ASK` (`action:rule`), the `[actions]` table of a policy file or a profile's `[policy]` table, `ask` in a profile's `[settings]`, or **When Claude asks** in the settings page.

| Action | On the settings page | Default | When the rule applies |
|---|---|---|---|
| `resolve_suggestion` | Accept or reject other people's suggestions | `ask` | The `resolve_suggestion` tool or `edit_document`'s `resolve_suggestion` operation, on a suggestion that another account made. The agent's own suggestions are not asked about |
| `archive_comment` | Archive other people's Review panel comments | `ask` | `set_comment_status` `archived`, on a comment that another account wrote. The place's level must also be Edit |
| `rewrite_document` | Rewrite a whole document | `ask` | `edit_document` with an operation that replaces the document's root element |
| `shared_content` | Change content that other documents use | `allow` | An edit, a suggestion or a resolved suggestion in a document that other maps or documents link to (as `used_by` counts them) |
| `cross_branch` | Change a document on another branch during a unit of work | `ask` | A change, comment, lock, publish or translation job outside the unit of work's branch |
| `outside_places` | Change content outside the places listed | `deny` | A change to a document that the agent may read, but not change. It never applies to creating content, to operations that are turned off, or while the [access picker](HOW-IT-WORKS.md#the-access-picker) narrows the settings |
| `publish` | Publish | `ask` | `publish`. A read-only setup cannot ask, so there `publish` is refused unless the rule is `allow` |
| `translation` | Start a translation job | `ask` | `create_localization_job` |
| `upload_outside` | Upload a file from outside the images folder | `deny` | `upload_file` with a file outside `HERETTO_UPLOAD_DIRS`. The question shows the file's full path. A hidden file or folder anywhere in the path is always refused |
| `suggest_only_edits` | Not in the list: **Suggestions only** sets it | `deny` | A direct change in suggestions-only mode. **On, but Claude may ask you for a direct change** sets it to `ask` |

**Other questions.** These settings also make the MCP server ask the person:

| Setting | The MCP server asks before |
|---|---|
| Level `ask` (**Edit, ask first**) at a place | A direct change to other people's content there. Suggestions and comments do not ask |
| `?create` (**New content**: **Ask first**) at a place | Creating a document, folder or upload there |
| Status rule `ask` | Any change in a document with that status |
| `HERETTO_ASK_STATUSES` | Setting that status, with `update_metadata` or `create_document` |
| `when_locked = "ask"` or `when_collaborative = "ask"` | Writing to a locked document: the person chooses **Wait for the lock** or **Skip this document** |
| More than one branch that the agent can change | Starting work without a `branch`: the person chooses the branch |

**How the MCP server asks.** It uses the first way that works on the person's computer, from the ways that `HERETTO_ASK_WITH` allows (by default all three, in this order):

1. **In the app** (`app`), with MCP elicitation, if the app supports it (Claude Code does).
2. **In a dialog** (`dialog`): on macOS with `osascript`, on Windows with PowerShell, on Linux with `zenity` or `kdialog` (only with a display). On macOS and Windows, **Deny** is the default button: pressing Return or Esc never allows anything. The Linux list has no default.
3. **On a one-time page in the browser** (`browser`), on 127.0.0.1. See [Approvals](SECURITY.md#approvals) in SECURITY.md.
4. **Not at all** (also with `HERETTO_ASK_WITH=none`). Then the action is refused, and the message names the setting that allows it without asking. A lock or branch question goes back to the agent instead (`needs_decision`, or `begin_work` asks for `branch`).

The question starts with "The Heretto CCMS MCP server asks you (Claude can't see or answer this)". The rest is one paragraph of plain text, at most 900 characters: line breaks and control characters from document text or the agent's words are removed. In the app, **Deny** is listed first, but no answer is preselected: the person must choose one before submitting. Without a unit of work, **Allow for this unit of work** is not offered.

**The answers.**

| Answer | Effect |
|---|---|
| **Allow once** | The action goes ahead, for the current tool call only. The next call asks again |
| **Allow for this unit of work** | The action goes ahead. The same action on the same subject (for example the same document) is not asked again until the work finishes or is paused |
| **Deny** | The action is refused. The same request is not asked again in this unit of work: it is refused at once. Declining in the app counts as **Deny** |
| No answer in 5 minutes | The action is refused. The message names the setting that allows it without asking |

**What is recorded.** During a unit of work, each question and its answer go in the audit log (event `approval`) and in the `approvals` list of the work report (`finish_work`) and of `current_work`. Each entry is `{"question", "answer", "via"}`:

- `answer`: `allow_once`, `allow_for_work`, `deny`, `no answer` or `couldn't ask`. For a lock question, `wait` or `skip`.
- `via`: `app`, `dialog`, `browser` or `none`.

**Limits.** An approval never gives more than the settings allow:

- With a profile, your settings can only make each rule stricter. See [How a profile combines with other settings](#how-a-profile-combines-with-other-settings).
- While the access picker narrows the settings, changes outside the chosen places are refused, not asked about.
- Heretto's status rules, protected statuses, locks and suggestions-only mode (unless `suggest_only_edits` is `ask`) still apply after an approval.

## Tools

The MCP server has 64 tools. The agent sees only the ones that its settings allow. For the list of all tools, what each does, and which are on by default, see [Tools in the README](../README.md#tools). This section gives each tool's arguments and results.

- **Read-only (the default):** the reading, link, report, localization and review-reading tools, `open_settings` and `choose_access`.
- **With changes on:** also the unit-of-work tools and the write tools.
- **Only when configured:** `get_style_rules` (needs `HERETTO_STYLE_GUIDE`), `upload_file` and `replace_file` (need `HERETTO_UPLOAD_DIRS`), and the publishing tools (need `HERETTO_PUBLISH_SCENARIOS`).
- **Beta tools** are off until you turn them on. See [Beta tools](#beta-tools).
- **Panel tools:** `settings_open`, `access_find_folders` and `access_save` are used only by the settings panel and the access picker. The agent does not see them.

The tool names below are exact. In Claude Code, a tool's full name has a prefix, such as `mcp__heretto-ccms__search`.

**Names next to IDs.** Every `document_id`, `resource_id`, `map_id`, `folder_id` and `parent_folder_id` below comes with a matching `document_name`, `resource_name`, `map_name`, `folder_name` or `parent_folder_name`, listed before it. It is the item's file name as results show it, optionally with parent folders before it: `t-hold.dita`, or `guide/t-hold.dita`. Apps that ask the person to approve a call show its arguments, so the person sees the name and not only a UUID.
- The server checks the name against the ID, ignoring case and outer slashes. A name that doesn't match is refused, and the refusal gives the real name where the agent may read it.
- A call without the name still works; the approval then shows only the ID.
- `get_document` and `get_folder` don't ask for a name: they're how the agent finds one when all it has is an ID.

`export_quality_report` writes a file in the state folder, also on a read-only server.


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
  can change content in more than one branch; with only one, it's chosen.
  Without it, the MCP server first asks the person to choose (see Asking the person)

Returns: work_id, title, kind, branch, and the rules in force (locking, protected
documents, allowed metadata values), plus from Heretto's configuration:
  statuses: [{"name", "label", "editing": "full" | "suggesting" | "commenting" | "viewing",
              "agent_may_set"}]
  content_types: the creatable content types, each with "templates" (labels) if it has any
  warnings: allowed statuses Heretto doesn't have
  configuration: one line, only if the configuration couldn't be read
  connection: {"account", "instance", "settings", "changes", "suggest_only", "profile"}:
    the account, the Heretto address, the settings file (or "environment variables
    only"), where changes are allowed, whether suggestions-only mode is on, and the
    profile's name (null without one).
  mode: only in suggestions-only mode: what the agent may and may not do
    Check it: if it isn't the setup the task expects, the session has the wrong settings
Refused while another unit of work is active: finish it, or suspend it with suspend_work.
While the work is active, changing content, taking locks and publishing outside
its branch are refused, or need the person's approval (cross_branch, by default
ask), and search looks in the branch when no folder is given.
The branch is shown in the report and recorded on every commit ("Branch: ...").
```

#### current_work
```
Returns: {"active": true, "work_id", "title", "kind", "ticket", "branch", "open_change",
  commits, documents changed, documents skipped, "approvals"?, locks held, "mode"?, "connection"}
  (mode and connection as for begin_work). Without active work: {"active": false}, with any paused work listed
```

#### finish_work
```
Arguments:
- summary: What was done, and anything a reviewer should know

Returns: report with work_id, title, branch, summary, commits, documents_changed,
folders_created, skipped (documents skipped because they were locked, with the reason),
validation_issues, approvals (the questions put to the person and their answers;
present only if there were any), and open_reviews: suggestions, unresolved draft comments and open
Review panel comments (neither resolved nor archived, with their text) still in the
changed documents and in the documents that got a whole-topic comment
(documents_commented, present only then). Documents that couldn't be checked are listed in
open_reviews_unchecked. scopes: the targets declared, with reasons. impact: what links
to the changed documents (see analyze_impact; {"unchecked": true} if it failed; left out
while analyze_impact is turned off). localization_jobs: jobs this work started, if any.
commits_abandoned: present only if a restart
abandoned commits. warning: present if a lock couldn't be released.
```

#### suspend_work / list_work / resume_work
```
suspend_work arguments:
- note: What's done and what's next, for whoever resumes

resume_work arguments:
- work_id: From list_work

suspend_work commits anything open and releases every lock, so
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

#### find_key
Find where a key is defined. Search can't find keys, because they are defined in maps. `find_key` reads the map and its submaps, breadth first, for elements whose `keys` attribute names the key (`keydef`, `topicref` and so on). It reads at most 50 maps, and skips maps the agent may not read (listed in `skipped`).
```
Arguments:
- map_id: the map to start from, usually the root map
- key: the key name, as in keyref or conkeyref (the part before any /)

Returns: definitions, in map order: each with its map_id, handle (for read_document), element, keys, and href, keyref, scope, format and text where present; maps_searched; skipped and more_maps where they apply
```
In DITA the first definition in map order is the one used.

#### get_share_links
Links that open files or folders in Heretto CCMS, for people: the same address as the web app's own links (`https://{your-org}.heretto.com/share/{id}`). Each branch copy of a file has its own ID, so a link opens that copy. The agent gets links only for places it may read.
```
Arguments:
- ids: 1 to 50 UUIDs of files or folders
- open_in (optional): app (default) shows the file in the Heretto CCMS web app; editor opens it on its own

Returns: links, in the order given: for each ID, its name, path and url, or an error if it can't be found or read
```

#### get_document_content
Retrieve raw document content. For XML documents (topics, maps), use `read_document` instead, which shows element handles for `edit_document`.
```
Arguments:
- document_id: UUID of the document

Returns: Document content: text, an image (PNG, JPEG, GIF, WebP), or base64 for other binary files
```

#### read_document
Read an XML document, or one element, as XML in which every element shows its handle (`mcp:h="e12"`). Handles name elements in `edit_document`, whether or not they have a DITA `@id`; they are assigned by the MCP server and never written into the stored content. Class attributes Heretto adds are left out. A large document comes back as an outline; read a collapsed part by its handle, or use `find_in_document`.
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
Change an XML document with atomic operations on elements named by handle. All operations apply together, or none do, as one commit (or, inside `begin_change`, as part of the group's commit); everything not targeted stays byte-for-byte unchanged. With `track_changes`, each operation becomes a suggestion reviewers accept or reject in Heretto; without it the change is direct. Every call names what it may change, with `targets` or a `scope_id` from `declare_scope`; a call with neither is refused, and so is any operation outside them (see [Granular edits](HOW-IT-WORKS.md#granular-edits) and [What a target covers](HOW-IT-WORKS.md#what-a-target-covers)). To rewrite a whole document, target its root element. By default the MCP server asks the person first (`rewrite_document`; see [Asking the person](#asking-the-person-approvals)).
```
Arguments:
- document_id: UUID of the document
- operations: list of operations (below), applied in order, all or none
- reason: why (the commit message)
- targets: [{"handle", "attribute"?}], the elements or attributes this edit may change
- scope_id: from declare_scope, instead of targets (one of the two is required)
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
At most 50 operations per call. The review operations are refused while their matching tool is turned off; the other operations, tracked or not, are always available.
Heretto's editor can't accept or reject tracked *attribute* changes (only `resolve_suggestion` can). With `track_attributes_as` `"element_replacement"`, a tracked attribute change is recorded instead the way the editor records an element replacement it can resolve: the element is marked deleted and its changed copy inserted right after it, as one suggestion with one Review panel card (`Add:`, with the element as its excerpt). This applies to `set_attribute`, `remove_attribute`, and `replace_element` or `replace_content` when they change an element's attributes (a change to content alone is still tracked in place). Several attribute changes to one element in a call make one replacement: operations that name the old handle act on the copy, whose handle the result gives. Review panel comments inside the element stay on the old element, as in Heretto's editor: if a reviewer accepts the replacement, they lose their place in the text; if they reject it, they stay where they are. The operation's result has a `note` that says so. An element holding other suggestions, draft comments or attribute changes, and the root element, can't be replaced this way. Without the option, prefer making attribute changes directly unless a reviewer will resolve them.

Several `insert_element` operations at the same target and position land in the order given: each goes right after the one before it (as Heretto's editor places a batch of insertions), so three inserts `after` one step come out in that order after it. With `track_changes` they join into one suggestion.

#### declare_scope
Reserve a change scope spanning several `edit_document` calls that share one intent, and see the current content of each target. For a single call, pass `targets` to `edit_document` instead.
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
- template_values: With template, values for the placeholders the server can't fill,
  keyed by the exact tag, e.g. {"[CURRENT_USER_FIRSTNAME]": "Ada"}; get_template lists
  them under for_you_to_fill
- metadata: Optional object of metadata key-value pairs, e.g. {"status": "draft"}
- reason: Why the document is being created (the commit message)

Returns: {"status", "document_id", "commit_id", "revision_recorded", "validation"}
  validation: Heretto's validity and broken-link flags for the new document
  template: the template given, if any
```

With `template`, the template's content is used with the placeholders the MCP server can fill filled in, and `template_values` (keyed by the exact tag, such as `"[CURRENT_USER_FIRSTNAME]"`) fills the rest (see [Templates](HOW-IT-WORKS.md#templates)); a placeholder left unfilled, or a value for one the template doesn't leave open, is refused. The content then goes through every check below.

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
- path: Absolute path of the file, inside an upload folder (or elsewhere, after the
  person approves it, if upload_outside is ask; never a hidden file or folder)
- name: Optional name in Heretto (default: the file's name); its extension sets the type
- metadata: Optional object of metadata key-value pairs
- reason: Why the file is being added (the commit message)

Returns: {"status", "document_id", "commit_id", "revision_recorded", "validation",
  "stored_type", "warning" (if Heretto didn't store the file's type)}
```

#### replace_file
Replace an uploaded file with a local file of the same type, correcting a stored type of `application/octet-stream` (see [Files](HOW-IT-WORKS.md#files-images-and-uploads)). Only listed when `HERETTO_UPLOAD_DIRS` is set.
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
  a status must also be one Heretto has, and is stored as Heretto spells it; a status
  in HERETTO_ASK_STATUSES is set only after the person approves)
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
Convenience wrappers for single review actions; the same actions are `edit_document` operations (`comment`, `resolve_comment`, `resolve_suggestion`), so a reviewer can also change content and review it in one atomic call. Each `edit_document` review operation is available only while its tool is on.
```
suggest_change: document_id, find (exact text, one element, no markup, unique),
  replace_with (plain; empty deletes), reason, if_locked
  → a single tracked replace_text; write result plus {"suggestion_id", "deleted", "inserted",
  "cards"} (or "cards_note"), and used_by, as for edit_document
resolve_suggestion: document_id, suggestion_id (from list_reviews), action ("accept"/"reject"),
  reason, if_locked. Only that suggestion's markup is removed; everything else stays protected.
  Another account's suggestion is resolved only after the person approves, by default
  (resolve_suggestion in HERETTO_ASK).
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
               whole_topic true: a whole-topic comment (add_topic_comment):
               no anchor and no quote, and its text starts with
               "[Whole topic]". A comment whose anchor was deleted still has
               its quote, so it is not one.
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
In Heretto a suggestion's Review panel card is a record in the same store as comments, with the suggestion's id, and people comment on a suggestion by replying to its card. Heretto's editor makes the card when it makes the suggestion, and so does the MCP server (see [Review panel cards for suggestions](#review-panel-cards-for-suggestions)); older agent suggestions without one get it from `card_suggestions`, or by replying (see below).

#### Review panel cards for suggestions
Reviewers find suggestions in Heretto's Review panel, which lists their cards. Heretto's editor doesn't make cards for suggestions written over the API, even when someone opens the document, so the MCP server makes them itself, as the editor would: every suggestion the agent writes (`suggest_change`, `edit_document` with `track_changes`, or any other edit that adds or changes the agent's tracked changes) gets one card per suggestion id, of type `tracked_change`, by the agent's account, labelled as the editor labels it (`Add:`, `Delete:`, `Change Placeholder` for moves, `Split <element>`, `Add Attribute`, `Remove Attribute:`, `Change Attribute:`) with the editor's excerpt (the changed text, with elements shown as tags, e.g. `<p>Then wait for <b>READY</b>.</p>`; for an attribute, `[att-name='x',prev-value='y']`). A replacement gets one card, for its insertion.

Heretto picks a card's id, so the cards are made first, while the document is locked, and the content is written once with the cards' ids as the suggestions' ids: the id in the result is final. If the write doesn't happen (the document is locked, or the write fails), the cards are withdrawn. An edit that joins one of the agent's own suggestions without a card gives it one (`previous_suggestion_id` says its old id); one that joins a suggestion with a card keeps that card.

The agent's own cards then follow its later edits, as the editor keeps them. When an edit grows or shrinks one of its carded suggestions (an insertion next to it joins it, say), the card's label and excerpt are updated to match (`cards_updated`). When an edit removes one of its carded suggestions entirely from the content (removing the element that held it, or deleting its own insertion again), the card is archived, status `closed`, as the editor archives it (`cards_archived`); a suggestion resolved with `resolve_suggestion` is closed with its decision instead. Only cards by the agent's account are ever changed. Updating a card's text uses Heretto's `PUT /comments/update`, which could rewrite any record and its author, so it is used narrowly (see [SECURITY.md](SECURITY.md)): only on a `tracked_change` card by the agent's account, sending back its id, type, author and archived flag as stored, then reading it back; if anything else changed, the result has `cards_warning`, which the agent must pass on to the user. These steps are best effort: the content change stands, and a failure is a `cards_note`.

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
Each needs an active unit of work and a reason, is recorded in the work's audit log, and is refused on branches other than the work's.
```
add_comment: document_id, find (exact text, one element, no markup, unique),
  within (optional: the handle of the element to look in, when the text also
  occurs elsewhere), comment (plain), reason, if_locked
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
`set_comment_status` does what the Review panel's buttons do. `resolved` (Resolve) and `open` (Re-Open) change only the comment's status: its anchor stays in the content. `archived` (Archive) first removes the comment's anchor from the content, untracked, with an ordinary locked, committed write, then sets the status to `closed`, which Heretto's store marks archived; the comment moves to the panel's Archived list and stays there with its text and replies. A comment that isn't in the content is archived in the store alone. Archiving is one of `set_comment_status`'s statuses, not a separate tool, because in Heretto it is: Archive sits next to Resolve and Re-Open on the comment's card, and the store records it as the status `closed`. If the anchor is removed but Heretto doesn't confirm the status, the error says so, and calling `set_comment_status` `archived` again finishes it. Archiving another account's comment needs the Edit level and, by default, the person's approval (`archive_comment`; see [Asking the person](#asking-the-person-approvals)). As in the editor, an archived comment can't be changed, a status it already has changes nothing, and a suggestion's card is closed by accepting or rejecting the suggestion with `resolve_suggestion`, not with this tool.
`add_comment` creates the comment in the review store, then anchors it on `find` with an ordinary locked, committed write, so it shows in the Review panel on that text. If the text isn't there, nothing is created. If the anchor can't be written (the document is locked, or the write fails), the comment is withdrawn. Heretto's comment API can answer a failed write with an empty success, so each write is confirmed from the response or by reading the store again, and an unconfirmed one is an error. A comment ID is accepted only on the document it belongs to.

**Comments on suggestions.** Heretto doesn't allow a comment that starts or ends inside a suggestion, so `add_comment` and `add_draft_comment` refuse text inside one, naming the suggestion and its id. To comment on a suggestion, reply to it with `reply_to_comment` and the suggestion's id: the reply goes on the suggestion's card, without touching the content. If the suggestion is the agent's own and has no card yet (one made before suggestions came with cards), `reply_to_comment` first makes one as Heretto's editor would. Heretto chooses the card's id, so the suggestion's markers are rewritten to that id, with an ordinary locked, committed write, and the new id comes back as `suggestion_id`; if the markers can't be written, the card is withdrawn and no reply is made. A colleague's suggestion without a card is refused: only its author can give it one, and the agent can comment on the text next to it instead.

#### add_topic_comment
Beta, off by default, and experimental. Adds a Review panel comment on a whole document, with no anchor in the content.
```
add_topic_comment: document_id, text (plain), reason
  → {"status": "done", "comment_id", "text", "whole_topic": true, "note"}
```
Heretto has no comments on a whole document. So its Review panel shows this comment as "Not in content": a greyed card, with the tooltip "This comment has no matching processing instructions in the content. Resolve it to archive the card." The text starts with `[Whole topic] ` (added if it isn't there), so people know that the missing anchor is deliberate.

Use it only when `add_comment` isn't possible, or when the comment is about the whole topic. `add_comment` isn't possible when someone else has the document locked, or when the agent may not change the document's content: its anchor is a content change (the `update_document_content` operation). `add_topic_comment` creates only the comment's record in the review store. It doesn't lock the document, and it doesn't read or change the content. So it works while someone else has the document locked or open in the editor.

Checks, as for `add_comment`: an active unit of work, a reason, the `add_comment` operation on the document's path, and the work's branch. It is allowed in suggestions-only mode and where the document's status allows comments (full, suggesting or commenting). It is refused where the status allows only viewing, on protected documents, and on documents that aren't XML. The record is read back, and the action is recorded in the work's audit log as `topic_comment`. Reply to it, resolve, reopen and archive it like any comment. Archiving it changes only the store, because there is no anchor to remove.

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
What else changing these documents affects. Heretto's where-used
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

Returns: Heretto's page of rows. While reads are limited by path, rows for files the
  agent can't read are removed and "resultsScopedByPolicy": true is added. The reuse
  reports (reuse_*) are refused while reads are limited by path
```

### Branches and releases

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
Search one branch, repository or folder. Keywords are plain words: every keyword must appear in a result, and each matches as a prefix (`config` finds "configuration"). Heretto doesn't support `OR`, `NOT`, `-exclusions`, `field:value` or phrases. They would silently change the meaning (`-beta` *requires* "beta"), so the MCP server refuses them with an explanation.
```
Arguments:
- query: Plain keywords, all required; "" lists everything matching the filters
- folder: A branch (e.g. "master"), a repository, or a folder path such as
  "master/docs/documents/guides" (the /db/organizations/... form works too).
  Default: the active unit of work's branch. Without active work, required unless
  the agent can read only one folder. Heretto searches one folder at a time: a
  search of the whole organization finds nothing
- metadata_filters: Optional object mapping field names to arrays of values,
  e.g. {"status": ["Draft", "Final"]}
- start_offset: Pagination start (default: 0)
- end_offset: Pagination end (default: 20; at most 100 results per page)
- sort: RELEVANCE (default), FILENAME_ASC/DESC, LAST_MODIFIED_ASC/DESC,
  TITLE_ASC/DESC, CREATED_ASC/DESC, CONTENT_TYPE_ASC/DESC, STATUS_ASC/DESC
- search_type: FILES_ONLY (default), FOLDERS_ONLY, or FILES_AND_FOLDERS
- modified_after / modified_before / created_after / created_before: Optional
  ISO 8601 dates or times, e.g. "2026-01-31" (UTC unless an offset is given)

Returns: the total and the hits, each a short summary: id, name, path, title,
  status, content_type, valid, broken_links, owner, modified, locked_by,
  links_in (inbound links) and other metadata, where present. Heretto's facet
  counts, its copy of the request and its bookkeeping fields are left out
```

### Style guide

#### get_style_rules
Only listed when `HERETTO_STYLE_GUIDE` is set. It reads only that local file and never contacts Heretto. See [Style guide](HOW-IT-WORKS.md#style-guide) for the file's format.
```
Arguments:
- about: Optional. Topic types, element names or rule IDs, e.g. "task",
  "shortdesc, image" or "TASK-CMD" (at most 500 characters). Without it, the whole guide

Returns: the matching sections and rules of the guide, as Markdown text
```

### Publishing

Beta. Listed only when the tools are turned on and `HERETTO_PUBLISH_SCENARIOS` is set. See [Publishing](HOW-IT-WORKS.md#publishing).

#### list_publishing_scenarios
```
Returns: [{"id", "name", "parameters": [{"name", "label", "default", "options"}]}],
  only for the scenarios in HERETTO_PUBLISH_SCENARIOS. options is the list of allowed
  values ([] if any text is accepted)
```

#### publish
Needs write access where the map is. By default the MCP server asks the person first (`publish`; see [Asking the person](#asking-the-person-approvals)). In a read-only setup it cannot ask, so `publish` runs only if the rule is `allow`. Recorded in the work's audit log while a unit of work is active.
```
Arguments:
- map_id: UUID of the map
- scenario_id: A scenario ID from list_publishing_scenarios (only allowed scenarios run)
- parameters: Optional object of scenario parameters, e.g. {"transtype": "pdf"}. Each
  name must be one of the scenario's parameters, and each value one of its options
  (any text up to 200 characters if it has none). A parameter that picks a file must
  name a file the agent may read
- description: Optional note for the publishing history (up to 200 characters)
- locale: Optional. Publish the map's translation in this locale, e.g. "de-de"
  (one of list_locales). The question to the person names it, and an answer
  for one language doesn't cover another

Returns: {"job_id", "map_id", "scenario_id"}
```

#### get_publish_job
Needs read access where the map is. The job must be in the map's own publishing history (its last 500 jobs); otherwise the call is refused with "isn't a publishing job of map …".
```
Arguments:
- map_id: UUID of the map
- job_id: The job ID from publish
- wait_seconds: Wait up to this long for the job to finish, 0 to 600 (default 0).
  The server checks every 10 seconds

Returns: {"job_id", "scenario_id", "done", "status", "result", "position_in_queue",
          "started", "finished"}
  For a failed job (result "FAIL"), also "errors": up to 20 distinct error lines from
  the DITA-OT log, each at most 300 characters, with build-machine paths cut to file
  names; and "errors_note" when there are none (for example, the job failed before
  DITA-OT ran, which usually means a wrong scenario or parameter)
```

#### download_publish_output
Needs read access where the map is. Refused, and not listed, while reads are limited by path.
```
Arguments:
- map_id: UUID of the map
- job_id: The job ID from publish

Returns: {"folder", "files": [{"path", "bytes"}], "log_problems", "log_warnings",
          "log_warning_count"}
  The output is unpacked in HERETTO_STATE_DIR/publish/<job-id>/, privately; a new
  download of the same job replaces it. At most 5,000 files and 500 MB. log_problems
  and log_warnings hold up to 50 lines each from the logs
```

### Localization

See [Localization](HOW-IT-WORKS.md#localization).

#### list_locales
```
Returns: [{"locale", "name"}]: the locales Heretto can translate into, e.g. "fr-fr"
```

#### get_localization_status
What needs translating again, for a map or topic.
```
Arguments:
- resource_id: UUID of the map or topic
- locale: Optional locale code from list_locales. Without it: the locales the document
  has translations in. With it: also a locale with no translation yet

Returns: {"resource_id", "path", "locales": [{"locale", "name", "status", "translated",
          "counts", "current", "out_of_date", "untranslated", "invalid"}], "note"?,
          "resultsScopedByPolicy"?}
  Each group lists documents as {"id", "path", "title", "translation_id",
  "translated", "source_modified"}. out_of_date: changed since they were translated.
  invalid: Heretto has a record of a translation but not the translated document
```
While reads are limited by path, it is refused for a document that uses anything the agent can't read.

#### list_localization_jobs
```
Arguments:
- resource_id: Optional UUID of a map or topic: only jobs that cover it
- status: Optional: active, overdue, completed or cancelled
- limit: Most jobs to return, 1 to 200 (default 50)

Returns: {"jobs": [{"id", "type", "status", "resource_id", "path", "locales",
          "created", "completed", "due", "manager", "notes"}], "total",
          "resultsScopedByPolicy"?}, newest first
```
While reads are limited by path, it lists only jobs on documents the agent can read.

#### create_localization_job
Beta. Needs write access where the map is, an active unit of work on the map's branch, and a reason. By default the MCP server asks the person first (`translation`; see [Asking the person](#asking-the-person-approvals)). Recorded in the audit log and in the `finish_work` report (`localization_jobs`).
```
Arguments:
- map_id: UUID of the map
- locales: 1 to 50 locale codes from list_locales, e.g. ["fr-fr"]
- job_type: "xliffpackage" (XLIFF files) or "sourcepackage" (the DITA source)
- notes: Optional notes for the translators, in the package (up to 2,000 characters)
- reason: Why the job is being started (recorded in the work log)

Returns: {"status": "created", "job": {...}} (job fields as in list_localization_jobs).
  The agent's account is the job's manager
```
XTM jobs, which send content to an outside translation service, can't be started. There are no tools to download packages, upload translations, or complete or cancel jobs: people do that in Heretto.

### Access picker

#### choose_access
In clients that show [MCP Apps](https://modelcontextprotocol.io/docs/extensions/apps), it opens the [access picker](HOW-IT-WORKS.md#the-access-picker) in the conversation. In all clients, it returns the current access as text.
```
Arguments: none
```

#### access_find_folders / access_save
Used only by the access picker page. Clients that show MCP Apps hide them from the model, and other clients don't get them. `access_save` can only narrow the settings.

### Settings

#### open_settings
Opens the [settings page](HOW-IT-WORKS.md#the-settings-page). In clients that show MCP Apps, such as Claude Desktop, it shows a panel with an **Open settings** button. In other clients, it returns the exact command to run in a terminal: `heretto-ccms-mcp configure` with its full path, and `--env-file` when the MCP server reads a named settings file. The page's address never goes to the agent. It is on whatever the settings allow, and it is the only tool while the settings can't be used (repair mode).
```
Arguments: none
Returns: {"problem"}: what is wrong with the settings, or null
```

#### settings_open
Used only by the settings panel: it starts the page and opens it in the browser. Clients that show MCP Apps hide it from the model, and other clients don't get it. It follows `open_settings`'s switch.

## Installing by hand

The settings page sets up the connection and connects Claude Code and [other apps](#other-apps) for you (see the [README](../README.md#install-in-claude-code-and-other-apps)). To do it by hand instead, for example on Linux without a desktop:

**No Python 3.11, and you do not want to upgrade?** Install [uv](https://docs.astral.sh/uv/getting-started/installation/). It downloads its own Python for this one folder, and leaves your system Python alone. Then, in step 1, replace the `venv` line with `uv venv --python 3.12 --seed .venv`. The other steps stay the same.

**1. Install the MCP server** into its own folder.

macOS and Linux:

```bash
cd ~
git clone https://github.com/Heretto/heretto-ccms-mcp.git
cd heretto-ccms-mcp
python3 -m venv .venv
.venv/bin/pip install .
```

Windows (PowerShell). Use a Python version that `py --list` shows, for example `py -3.13`:

```powershell
cd ~
git clone https://github.com/Heretto/heretto-ccms-mcp.git
cd heretto-ccms-mcp
py -3.12 -m venv .venv
.venv\Scripts\pip install .
```

Without `git`, download the repository as a ZIP file from GitHub (**Code**, then **Download ZIP**). Unzip it in your home folder, and rename the folder to `heretto-ccms-mcp`.

The MCP server is now at `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp` (Windows: `C:\Users\<you>\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe`).

**2. Create the settings file** `~/.heretto-ccms-mcp/.env`:

macOS and Linux:

```bash
mkdir -p ~/.heretto-ccms-mcp
touch ~/.heretto-ccms-mcp/.env
chmod 600 ~/.heretto-ccms-mcp/.env
open -e ~/.heretto-ccms-mcp/.env     # macOS: opens it in TextEdit
```

Windows (PowerShell). Notepad asks if it must create the file: choose **Yes**. Save it as `.env`, not `.env.txt`:

```powershell
mkdir $HOME\.heretto-ccms-mcp
notepad $HOME\.heretto-ccms-mcp\.env
```

Put these lines in it, with your values:

```env
HERETTO_ORG=acme
HERETTO_USER=you@example.com
```

Each line is `NAME=value`, with no spaces around `=` and no quotes. If your Heretto address is not `https://<organization>.heretto.com`, add `HERETTO_BASE_URL=https://docs.example.com` with your address.

**3. Store the token in the system keychain.** The command asks for the token. Paste it and press Enter. (Nothing shows when you paste. This is correct.)

| macOS and Linux | Windows |
|---|---|
| `~/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp store-token` | `~\heretto-ccms-mcp\.venv\Scripts\heretto-ccms-mcp.exe store-token` |

The token goes in the macOS Keychain, the Windows Credential Manager, or the Linux desktop keyring. On macOS, if you later see "heretto-ccms-mcp wants to use your confidential information stored in your keychain", choose **Always Allow**. To remove the token, run the same command with `forget-token`.

On Linux without a desktop (SSH, containers, WSL) there is usually no keyring. Then add a line `HERETTO_API_TOKEN=` with the token to the settings file instead. Do not leave that line empty: an empty value puts the MCP server in [repair mode](TROUBLESHOOTING.md#heretto-is-not-connected-repair-mode).

**4. Connect Claude Code.** Run this once, with your own paths:

```bash
claude mcp add --scope user heretto-ccms \
  -e HERETTO_ENV_FILE=/Users/<you>/.heretto-ccms-mcp/.env \
  -- /Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
```

On Windows, write it on one line, with `C:\Users\<you>\...` paths and `heretto-ccms-mcp.exe`.

`--scope user` makes the MCP server available in every folder. Start Claude Code and run `/mcp`: `heretto-ccms` must show as connected. `claude mcp add` cannot change an MCP server that you already added. To change it, first run `claude mcp remove heretto-ccms --scope user`, then add it again.

### Claude Desktop without the extension

Install the MCP server as in steps 1 to 3 above. Then open **Settings**, **Developer**, **Edit Config**, and add the MCP server under `mcpServers` in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "heretto-ccms": {
      "command": "/Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp",
      "env": {
        "HERETTO_ENV_FILE": "/Users/<you>/.heretto-ccms-mcp/.env"
      }
    }
  }
}
```

On Windows, write each `\` twice, for example `"C:\\Users\\<you>\\heretto-ccms-mcp\\.venv\\Scripts\\heretto-ccms-mcp.exe"`. If the file already has an `mcpServers` section, add the `"heretto-ccms"` entry inside it, with a comma before it. Then quit Claude Desktop completely (macOS: Cmd+Q; Windows: quit from the system tray) and open it again. Closing the window is not sufficient.

### Other apps

Any app that starts local MCP servers can use the MCP server: it runs the command `heretto-ccms-mcp` by its full path, over stdio, with `HERETTO_ENV_FILE` set to the settings file. Install the MCP server and make the settings file as in steps 1 to 3 above. Then connect the app: the settings page's **Connect apps** section does it for the apps in this table, after a backup of the app's file. Or add the entry by hand, as below.

| App | Where its MCP servers are | Tested |
|---|---|---|
| Codex (OpenAI's CLI) | `~/.codex/config.toml`, through `codex mcp add` | Not yet |
| Cursor | `~/.cursor/mcp.json` | Not yet |
| VS Code (GitHub Copilot, agent mode) | `mcp.json` in your VS Code user folder | Not yet |
| Gemini CLI | `~/.gemini/settings.json` | Not yet |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` | No |

In every example, replace `/Users/<you>` with your home folder. On Windows, use `C:\\Users\\<you>\\...` paths in JSON (each `\` written twice), and `heretto-ccms-mcp.exe`.

**What differs from Claude Desktop.** The settings panel and the access picker are MCP Apps, which Claude Desktop shows in a chat. In apps that can't show them, asking for the settings gives you a command to run in a terminal instead, and the access picker isn't available: narrow access in the settings page.

#### Codex

```bash
codex mcp add heretto-ccms --env HERETTO_ENV_FILE=/Users/<you>/.heretto-ccms-mcp/.env \
  -- /Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp
```

Start Codex and run `/mcp`: `heretto-ccms` is listed.

#### Cursor

In `~/.cursor/mcp.json` (all projects), under `mcpServers`:

```json
{
  "mcpServers": {
    "heretto-ccms": {
      "command": "/Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp",
      "env": { "HERETTO_ENV_FILE": "/Users/<you>/.heretto-ccms-mcp/.env" }
    }
  }
}
```

Restart Cursor, and check that `heretto-ccms` is on in **Cursor Settings**, **MCP**.

#### VS Code

VS Code lists MCP servers under `servers`, and each entry names its transport. Run **MCP: Open User Configuration** from the Command Palette, and add:

```json
{
  "servers": {
    "heretto-ccms": {
      "type": "stdio",
      "command": "/Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp",
      "env": { "HERETTO_ENV_FILE": "/Users/<you>/.heretto-ccms-mcp/.env" }
    }
  }
}
```

The file is in your VS Code user folder: `~/Library/Application Support/Code/User/mcp.json` on macOS, `%APPDATA%\Code\User\mcp.json` on Windows, `~/.config/Code/User/mcp.json` on Linux. If it has comments, the settings page leaves it alone: add the entry by hand. Run **MCP: List Servers**, start `heretto-ccms`, and use it in Copilot Chat's agent mode.

#### Gemini CLI

In `~/.gemini/settings.json`, under `mcpServers` (the rest of the file stays as it is):

```json
{
  "mcpServers": {
    "heretto-ccms": {
      "command": "/Users/<you>/heretto-ccms-mcp/.venv/bin/heretto-ccms-mcp",
      "env": { "HERETTO_ENV_FILE": "/Users/<you>/.heretto-ccms-mcp/.env" }
    }
  }
}
```

Start Gemini CLI and run `/mcp`: `heretto-ccms` is listed with its tools.

#### Windsurf

In `~/.codeium/windsurf/mcp_config.json`, under `mcpServers`, the same entry as for Cursor. Then press refresh in Cascade's MCP servers panel.

#### ChatGPT and Claude on the web

These connect only to MCP servers on the internet (HTTPS), not to servers on your computer, so they can't use this MCP server. A hosted MCP server is planned after 1.0. Until then, use one of the apps above (Codex is OpenAI's).

## Hosted mode (beta)

Some Claude apps take only remote connectors, for example the side panel of Claude in Chrome. For them, the MCP server can run over HTTPS:

```bash
heretto-ccms-mcp serve --public-url https://heretto-mcp.example.com
```

| Option | Meaning |
|---|---|
| `--public-url` | The `https://` address where Claude reaches the server. The server listens only on `127.0.0.1`, so a reverse proxy or tunnel must forward that address to it. Required |
| `--port` | The local port, default `8765` |
| `--google-client-file` | Optional: offer sign-in with Google Workspace. The OAuth client file ("Web application") from Google Cloud, readable only by its owner. Its redirect URI must be `PUBLIC_URL/sign-in/google/callback`. Only accounts in `HERETTO_USER`'s domain can sign in |

It uses the usual settings, and needs both `HERETTO_USER` and `HERETTO_AGENT_ACCOUNT`. Add the connector in Claude with the address `PUBLIC_URL/mcp`.

**Signing in.** Claude registers itself with the server and sends the person to its sign-in page (OAuth with PKCE).
- The person signs in with **their own** Heretto email and API token. The server checks them with Heretto once and doesn't keep the token. With `--google-client-file`, they can sign in with Google instead.
- The server then works as that person, through the agent account (`HERETTO_AGENT_ACCOUNT`), never through the person's own account. A sign-in lasts up to 30 days.
- Only Claude's own addresses (claude.ai and claude.com) can register.
- After 3 wrong tokens in 40 minutes for one email, the page stops checking tokens with Heretto for that email, so nobody can lock the person's Heretto account through it. The person can sign in again after that time, or with Google.

**Limits of the beta.**
- **One person per server:** only `HERETTO_USER` can sign in. All of that person's Claude sessions share one unit of work, as with one local server.
- **Approvals ask in a dialog on the computer that runs the server** (`HERETTO_ASK_WITH` is `dialog`). Run it on the person's own computer, or set the actions that ask (`HERETTO_ASK`) to allow or deny.
- Publishing output and exported reports are saved on the computer that runs the server, as for a local server.

The server keeps its registrations and sign-ins (as hashes of the tokens it issued, never the tokens) in `hosted-clients.json` and `hosted-sessions.json` in the state folder, readable only by its account. Delete them to sign everyone out.
