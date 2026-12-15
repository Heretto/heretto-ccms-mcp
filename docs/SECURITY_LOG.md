# Security log

A record of each security scan of this server, run by following [`SECURITY_SCAN.md`](SECURITY_SCAN.md), and of what was fixed as a result. An entry is added only once its fixes are merged, and it lists **fixed** issues only. Accepted risks are in the known-limits table of [`SECURITY.md`](SECURITY.md).

To report a vulnerability, see [`SECURITY.md`](SECURITY.md#reporting-a-problem).

## 2026-12-14

- **Scanned:** the changes for release 1.0.0-beta.3 (names next to IDs, publishing translations, per-person state) and, for the first time, hosted mode (`heretto-ccms-mcp serve`).
- **Areas:** the seven areas plus a new one for hosted mode, where anyone who can reach the server and other signed-in people are attackers too; one independent reviewer each, plus a correctness review of the changes.
- **Method:** as before. Hosted-mode findings were reproduced by an independent verifier; the others by a second reviewer or a failing test written before the fix. Guarantees no test protected were proven by breaking the code, and each now has a test.
- **Found:** 1 critical, no high, 3 medium, about 15 low, and about 25 guarantees no test protected.
- **Dependencies:** `pip-audit` found no known vulnerabilities in a fresh install. `python-multipart`, used by hosted sign-in, is now declared.

### Fixed

| Severity | Issue |
|---|---|
| Critical | Hosted mode: a sign-in someone else started could be completed by the person and then used by whoever started it |
| Medium | Hosted mode: the sign-in page could be used to send wrong tokens to Heretto for the person's email without limit, locking their Heretto account |
| Medium | Hosted mode: client registrations and sign-ins in progress had no limit |
| Medium | Undefined entities in attribute values passed the XML check when a DOCTYPE was present |
| Low | Hosted mode: its files weren't private or written atomically; it failed on a fresh machine or with a damaged file; the sign-in page showed which emails may sign in; the settings tools could open a page on the server's computer |
| Low | Refusals named the path of places the agent can't read, and names given with IDs could confirm guesses there |
| Low | The publishing question didn't name the language, and an answer for the source also covered a translation |
| Low | A settings reload could replace work that started while it loaded, leaving its locks; a cancelled `resume_work` kept the account claimed |
| Low | Documentation named a commit line the MCP server no longer writes |

## 2026-11-20

- **Scanned:** the code after release 0.1.0: atomic edits and handles, review operations, uploads, publishing, style rules, backoff, tool switches, pausing and resuming work, and impact analysis.
- **Areas:** the same seven as before, one independent reviewer each, plus an independent documentation review.
- **Method:** as before. Each finding was reproduced again before it was fixed, and each fix started with a failing test. Guarantees the suite didn't protect were proven by breaking the code, and now each has a test that fails if it breaks.
- **Found:** no critical, 2 high, 13 medium, about 20 low, and 12 guarantees no test protected.
- **Dependencies:** `pip-audit` found no known vulnerabilities in a fresh install. The minimum versions of `mcp`, `lxml` and `pydantic` were raised past releases with known vulnerabilities.

### Fixed

| Severity | Issue |
|---|---|
| High | Publish output could include content from outside the readable scope: downloading it is now refused while content reads are limited by path |
| High | A file parameter of a publishing scenario could name a file the agent couldn't read |
| Medium | Review actions turned off as tools were still available through `edit_document`, and `finish_work` ran impact analysis while it was turned off |
| Medium | New documents and uploads could carry review markup and draft comments in someone else's name |
| Medium | The draft-comment check could be misled by CDATA, quoting and nesting, and didn't notice some changes to someone else's comment |
| Medium | Resolving a suggestion or a draft comment wasn't confined to the declared scope |
| Medium | An XPath search kept running after its time limit, and enough of them could stall later searches |
| Medium | Replacing every match in a large document took time that grew with the cube of its size, blocking the server |
| Medium | Resuming paused work could miss a change someone made between our last write and the pause, or while the server was down |
| Medium | Publish output was unpacked with default permissions, without a limit on the number of files, and not all at once |
| Medium | The DITA review gate could be switched off by a file in the agent's working folder, and treated malformed settings as permission |
| Medium | Twelve guarantees, including scope checks on six operations, protection of colleagues' changes from five operations, serialized edits and publishing read checks, had no test that would fail if they broke |
| Low | A restart could grow the list of paused work past its limit; commits recovery finalized or abandoned weren't recorded with the work |
| Low | The journal was read before the single-instance lock was taken |
| Low | A lock request that never reached Heretto was recorded as a lock this agent held |
| Low | A FIFO in an upload folder could hang the server; uploads were read on the event loop |
| Low | XPath results weren't clipped like other reads; `list_reviews` reads weren't in the audit log |
| Low | Text edits could turn a carriage return into a line feed; edits could nest a document too deeply to read again; a moved element identical to another could keep its handle |
| Low | Publishing scenario IDs accepted non-ASCII digits that failed after startup; a switched-off tool's error depended on its arguments |
| Low | The agent test harness left env files holding a live token after each run; a test contained a real person's address |
| Low | Documentation overstated or misstated several behaviours |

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
