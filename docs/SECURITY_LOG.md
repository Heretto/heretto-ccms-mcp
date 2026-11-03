# Security log

A record of each security scan of this server, run by following [`SECURITY_SCAN.md`](SECURITY_SCAN.md), and of what was fixed as a result. An entry is added only once its fixes are merged, and it lists **fixed** issues only. Accepted risks are in the known-limits table of [`SECURITY.md`](SECURITY.md).

To report a vulnerability, see [`SECURITY.md`](SECURITY.md#reporting-a-problem).

## 2026-11-03

- **Scanned:** the pre-release code; all fixes are in release 0.1.0.
- **Areas:** policy enforcement; request construction; content and message integrity; locks, commits and recovery; agent-facing surface; secrets, configuration and dependencies; claims against tests.
- **Method:** seven independent reviewers, one per area. Each finding needed a proof of concept or an exact code path, and each was re-verified before it was fixed. Guarantees were also checked by deliberately breaking the code to confirm a test fails.
- **Found:** no critical, 1 high, 9 medium, about 30 low.
- **Dependencies:** `pip-audit` found no known vulnerabilities in runtime dependencies.

### Fixed

| Severity | Issue |
|---|---|
| High | An env file in the directory the server started from was read, so a file placed in an agent's workspace could change the instance address or the access level |
| Medium | A policy variable set to an empty value, or a misspelled one, left writes unrestricted instead of stopping the server |
| Medium | The API token could appear wherever the settings object was printed |
| Medium | Reading a folder through `get_document` listed children that scoped reads should hide |
| Medium | Content with a NUL after each character passed the XML check |
| Medium | A second write to a document could release its lock while an earlier commit was still unfinalized |
| Medium | A lock request interrupted before it was journaled could leave a lock nobody released |
| Medium | Recovery could treat a temporary server error as a missing commit and release its lock without finalizing |
| Medium | Protected statuses were matched case-sensitively, and documents without metadata weren't protected |
| Medium | Several safety guarantees had no test that would fail if they broke |
| Low | A bundle of a document whose content reads were denied returned that content |
| Low | Dependency links weren't decoded before scope checks; search folders were sent as typed rather than as checked |
| Low | A lock was taken before checking that the content may be read |
| Low | Encoding declarations other than UTF-8 were accepted although content is sent as UTF-8 |
| Low | Commit reasons could imitate provenance lines using markup, blank characters or lookalike punctuation, and could contain control characters |
| Low | Some XML file types skipped the XML check; names had no byte limit |
| Low | A write that failed ambiguously, or was refused inside a change group, could leave a lock in the wrong state |
| Low | A created document could be missing from the report if its commit failed |
| Low | Journal entries weren't validated; state files could be written through symlinks |
| Low | Several arguments had no length or size limit; the audit log could grow without bound; the result size cap missed base64 output |
| Low | Errors returned to the agent included internal URLs |
| Low | Agents weren't told that content returned from Heretto is data, not instructions |
| Low | Configuration accepted plain-http and malformed instance addresses, and relative paths |
| Low | Documentation overstated several guarantees |

### Accepted or deferred
These are listed in the [known limits](SECURITY.md#known-limits) table:
- search paging under scoped reads can show that hidden documents match a query;
- folder scopes given by UUID go stale after a rename;
- XML namespace errors aren't checked;
- a tampered journal is trusted;
- prompt injection can only be mitigated, not prevented.
