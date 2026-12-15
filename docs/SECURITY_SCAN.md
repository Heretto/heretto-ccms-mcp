# Security scan procedure

A repeatable review of this server, run before each release and after any change to `policy.py`, `client.py`, `content.py`, `workflow.py`, `state.py`, `server.py` or `config.py`. The required models, tools, severity rules and prompts are below. It checks the guarantees in [`SECURITY.md`](SECURITY.md) against the code, and looks for ways around them.

## Threat model

The server is a guardrail against a **mistaken or manipulated agent**, not a malicious local user (see the trust boundary in `SECURITY.md`). In scope:

- **Agent input.** Any tool argument, in any combination or order, including values crafted to look harmless.
- **Content the agent reads.** Documents, metadata, search hits and errors returned from Heretto can carry prompt injection, and may hold values that were never checked on the way in.
- **Heretto's responses.** Malformed, unexpected or hostile responses, such as odd status codes, odd lock holders or redirects.
- **Crashes and concurrency.** Interrupted runs, overlapping calls, and two processes on one account.
- **Local configuration and state.** Typos in a policy, and a corrupt or tampered journal.
- **Secrets and the supply chain.** Credentials in logs, errors, git history or results; dependency versions.

Out of scope: an agent that reads the server's environment or makes its own HTTP requests (documented limit).

In hosted mode (beta, `heretto-ccms-mcp serve`) the server is on the network, so also in scope: **anyone who can reach its address**, signed in or not, and **another signed-in person**. Area 8 covers them.

## Rules for scanners

- **No live tenant.** Use the offline suite and `tests/fake_heretto.py`. Never read or print `testing.env` or any credential.
- **Don't change the repository.** Proof-of-concept tests go in the scratchpad and run with `PYTHONPATH=src`.
- **Prove findings.** Every finding needs a failing proof-of-concept or an exact code path (`file:line`) and a concrete scenario. Unproven suspicions are reported separately as *leads*.
- **Use this format for each finding:** severity (critical / high / medium / low, as defined [below](#severity-and-what-must-be-fixed)), title, `file:line`, the broken guarantee, the scenario, the evidence (whether a proof-of-concept ran, and its output), and a suggested fix.

## Areas

| # | Area | Main files | Key questions |
|---|---|---|---|
| 1 | Policy enforcement and scope escape | `policy.py`, `client.py`, `server.py` | Can any tool, or any sequence of tools, read or write outside policy? Is every HTTP call authorized against the right target, looked up fresh? Can path normalization, case, Unicode, trailing slashes, moves, renames or `/db/...` forms confuse matching? Do scoped reads leak through search, folder listings, links, branches, bundles, errors or counts? |
| 2 | Request construction and injection | `client.py` | Can IDs, names, query strings, folders, sort values, metadata keys or values change the URL, query, headers or XML body? Are redirects followed, and can credentials go to another host? Is TLS verified? |
| 3 | Content, XML and message integrity | `content.py`, `workflow.py` | Are XXE, entity expansion or DTD tricks possible? Can encodings (UTF-16, BOM, a mismatched declaration) get past the checks? Can a MIME type or extension skip the XML check? Can metadata XML be injected? Can a reason, title, ticket, client name or agent ID forge provenance? |
| 4 | Locks, commits, journal and recovery | `workflow.py`, `locks.py`, `state.py` | Is there a race or check-then-act gap between lock, protection check, write and finalize? Can a lock be released or deleted that isn't ours? Is recovery correct for every journal state? Can a work ID or path cause traversal in the state directory, or be attacked through symlinks? Are permissions and atomic writes right? Is the instance lock reliable? |
| 5 | MCP surface and agent-facing output | `server.py` | Is argument validation complete now that the SDK's own check is off? Are hidden tools truly unreachable? Do errors leak tokens, credentials, hostnames or internal paths? Are size caps enforced? Is the audit log injectable? Can content read from Heretto direct the agent in harmful ways, and is that mitigated or documented? |
| 6 | Secrets, configuration and supply chain | everything plus git history | Do credentials appear in logs, exceptions, reprs or results? Do secrets appear anywhere in the git history? Does `.gitignore` cover everything it should? Does startup fail closed on every bad configuration? Do dependency ranges or known CVEs (`pip-audit`) pose a risk? |
| 7 | Claims coverage | `SECURITY.md`, `README.md`, `tests/` | Is every guarantee in `SECURITY.md` and the README backed by a test that would fail if it broke? Are any claims inaccurate? |
| 8 | Hosted mode (beta) | `hosted.py`, `signin.py`, `server.py` (`Person`) | Can anyone reach `/mcp`, or act as another person, without completing sign-in? Are OAuth steps sound: redirect URIs exactly as registered, PKCE required, codes single-use and short-lived, tokens bound to their client, revocation effective? Can client registration, pending sign-ins or tokens grow without bound? Is the sign-in page safe from CSRF, clickjacking, open redirects and HTML injection? Is the person's Heretto token never stored, logged or returned? Is a Google sign-in checked for issuer, audience, expiry, verified email and the allowed domain? Is each person's state, journal and approvals kept apart from everyone else's? Does the server trust `Host` or forwarded headers it shouldn't? |

## Running it

1. Run one reviewer per area, in parallel, using the [reviewer prompt](#reviewer-prompt) and the [minimum models](#requirements).
2. Verify each finding with the [verification prompt](#verification-prompt) before fixing it. Discard anything that can't be reproduced.
3. Fix every critical and high finding before release. Fix each medium finding, or add it to the known limits with the reason. Each fix starts with a failing test; then rerun the offline and live suites.
4. Record findings and their outcomes in `docs/internal/` (git-ignored), dated.
5. When the fixes are merged, add an entry to [`SECURITY_LOG.md`](SECURITY_LOG.md). List only fixed issues, describe their effect rather than how to exploit them, and leave out weaknesses in the Heretto platform itself and anything identifying a tenant.

## Requirements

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

## Severity and what must be fixed

| Severity | Meaning | Required |
|---|---|---|
| Critical | An agent can bypass the policy, write or delete outside its scope, or obtain credentials | **Fix before any release** |
| High | Configuration, credentials or access can be changed or exposed without the administrator's intent, or protected content can be overwritten | **Fix before any release** |
| Medium | A guarantee in `SECURITY.md` fails under realistic conditions (failures, races, crafted input), or isn't protected by a test | Fix, or add to the [known limits](SECURITY.md#known-limits) with the reason |
| Low | Hardening, defence in depth, or documentation accuracy | Fix, or record in the internal scan report |

A finding counts only after a second, independent check reproduces it. Fixes need a failing test first.

## Reviewer prompt

Run one reviewer per area, replacing `{AREA}` with an area's number and name from [Areas](#areas):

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
definitions in docs/SECURITY_SCAN.md), title, file:line, the guarantee broken, the
scenario, the evidence (proof-of-concept path and its output), and a
suggested fix. Then list leads, then what you checked and found sound.
```

## Verification prompt

Before fixing anything, give each reported finding to a verifier:

```text
Independently verify this security finding in the Heretto CCMS MCP server.
Don't trust the report: re-run its proof of concept, or write your own, against
the source with PYTHONPATH=src. Don't modify the repository or contact any live
server, and never read credentials or env files.

Answer: reproduced or not; the correct severity under the definitions in
docs/SECURITY_SCAN.md, and why; whether it is already a documented known limit; and
the smallest fix, with the test that should fail before it.

Finding:
{FINDING}
```
