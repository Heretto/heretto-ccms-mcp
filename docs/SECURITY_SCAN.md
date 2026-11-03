# Security scan procedure

A repeatable review of this server, run before each release and after any change to `policy.py`, `client.py`, `content.py`, `workflow.py`, `state.py`, `server.py` or `config.py`. The required models, tools, severity rules and prompts are in [`SECURITY.md`](SECURITY.md#security-scans). It checks the guarantees in [`SECURITY.md`](SECURITY.md) against the code, and looks for ways around them.

## Threat model

The server is a guardrail against a **mistaken or manipulated agent**, not a malicious local user (see the trust boundary in `SECURITY.md`). In scope:

- **Agent input.** Any tool argument, in any combination or order, including values crafted to look harmless.
- **Content the agent reads.** Documents, metadata, search hits and errors returned from Heretto can carry prompt injection, and may hold values that were never checked on the way in.
- **Heretto's responses.** Malformed, unexpected or hostile responses, such as odd status codes, odd lock holders or redirects.
- **Crashes and concurrency.** Interrupted runs, overlapping calls, and two processes on one account.
- **Local configuration and state.** Typos in a policy, and a corrupt or tampered journal.
- **Secrets and the supply chain.** Credentials in logs, errors, git history or results; dependency versions.

Out of scope: an agent that reads the server's environment or makes its own HTTP requests (documented limit).

## Rules for scanners

- **No live tenant.** Use the offline suite and `tests/fake_heretto.py`. Never read or print `testing.env` or any credential.
- **Don't change the repository.** Proof-of-concept tests go in the scratchpad and run with `PYTHONPATH=src`.
- **Prove findings.** Every finding needs a failing proof-of-concept or an exact code path (`file:line`) and a concrete scenario. Unproven suspicions are reported separately as *leads*.
- **Use this format for each finding:** severity (critical / high / medium / low), title, `file:line`, the broken guarantee, the scenario, the evidence (whether a proof-of-concept ran, and its output), and a suggested fix.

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

## Running it

1. Run one reviewer per area, in parallel, using the reviewer prompt and the minimum model in [`SECURITY.md`](SECURITY.md#security-scans).
2. Verify each finding with the verification prompt before fixing it. Discard anything that can't be reproduced.
3. Fix every critical and high finding before release. Fix each medium finding, or add it to the known limits with the reason. Each fix starts with a failing test; then rerun the offline and live suites.
4. Record findings and their outcomes in `docs/internal/` (git-ignored), dated.
5. When the fixes are merged, add an entry to [`SECURITY_LOG.md`](SECURITY_LOG.md). List only fixed issues, describe their effect rather than how to exploit them, and leave out weaknesses in the Heretto platform itself and anything identifying a tenant.
