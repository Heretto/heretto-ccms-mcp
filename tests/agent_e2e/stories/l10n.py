"""Translated content for localization stories.

Caution (2026-11-25): building translations right after a REST upload is
unreliable. Builds can show CURRENT and then revert until Heretto finishes
processing the upload in the background (more than 90 s). Stories use the
persistent, already translated l10n-fixture folder instead; this helper is
kept for rebuilding that fixture by hand.

Repeats the round trip from docs/internal/heretto-localization-api-2026-11.md
on a run's copy of the corpus: a job for a map, its XLIFF pseudo-translated
("[FR] …"), uploaded, the job completed, and each translation built from the
translation memory. Harness only: agents can't reach the upload or build
routes. Uses the server's client, so every request goes through the 401
guard.
"""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from xml.dom import minidom

TAGS = {"fr-fr": "[FR] ", "de-de": "[DE] "}
BUILD_ATTEMPTS = 6
BUILD_WAIT = 10  # seconds between build attempts


def _rest(client, *parts: str) -> str:
    return "/".join([client.settings.api_url, *parts])


async def translate_map(client, copy, map_name: str, locales=("fr-fr", "de-de")) -> int:
    """Translate a map of ``copy`` into ``locales``; returns the job's id.

    ``client`` must be the account the story's agent uses (the job's
    manager): builds made by another account answer 200 but didn't take
    effect for this one (found 2026-11-25)."""
    job = await client.create_localization_job(
        copy.ids[map_name],
        list(locales),
        "xliffpackage",
        "End-to-end story fixture: pseudo-translation",
    )
    job_id = str(job["id"])
    originals = set()
    for locale in locales:
        response = await client._send(
            "GET",
            _rest(client, "localization-jobs", job_id, "xliff", locale),
            headers={"Accept": "application/xml"},
        )
        response.raise_for_status()
        xliff = response.text
        originals |= set(re.findall(r'<file original="([^"]+)"', xliff))
        translated = xliff.replace("<target>", "<target>" + TAGS[locale])
        minidom.parseString(translated.encode("utf-8"))  # still well-formed
        package = io.BytesIO()
        with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(f"job-{job_id}-{locale}.xlf", translated)
        upload = await client._send(
            "POST",
            _rest(client, "localization-jobs", job_id, "xliff", locale),
            files={
                "file": (
                    f"job-{job_id}-{locale}.xlf.zip",
                    package.getvalue(),
                    "application/zip",
                )
            },
            headers={"Accept": "application/xml"},
        )
        upload.raise_for_status()
    done = await client._send("PATCH", _rest(client, "localization-jobs", job_id))
    done.raise_for_status()
    # The upload only fills the translation memory, and Heretto files the
    # segments in the background: build each translation, and repeat until a
    # translation exists (a build right after the upload finds nothing).
    names = sorted({original.rsplit("/", 1)[-1] for original in originals})
    documents = [copy.ids[n] for n in names if n in copy.ids]
    if not documents:
        raise RuntimeError(f"none of the job's files are in the copy: {names[:5]}")
    pending = {(d, loc) for d in documents for loc in locales}
    for _ in range(BUILD_ATTEMPTS):
        for document, locale in sorted(pending):
            built = await client._send(
                "POST",
                f"{client.settings.l10n_url}/resources/{document}/locales/{locale}"
                ":rebuild-cache-from-tm",
            )
            built.raise_for_status()
        pending = {
            (d, loc) for d, loc in pending if not await _translated(client, d, loc)
        }
        if not pending:
            return int(job_id)
        await asyncio.sleep(BUILD_WAIT)
    raise RuntimeError(
        f"job {job_id}: {len(pending)} translations didn't build after "
        f"{BUILD_ATTEMPTS} tries"
    )


async def _translated(client, document: str, locale: str) -> bool:
    response = await client._send(
        "GET",
        f"{client.settings.l10n_url}/resources/{document}/locales/{locale}/detail",
        headers={"Accept": "application/json"},
    )
    response.raise_for_status()
    return (response.json() or {}).get("status") == "CURRENT"


async def cancel_jobs(client, job_ids) -> None:
    """Cancel jobs a run created (undocumented REST DELETE; 204)."""
    for job_id in job_ids:
        try:
            await client._send(
                "DELETE", _rest(client, "localization-jobs", str(job_id))
            )
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass
