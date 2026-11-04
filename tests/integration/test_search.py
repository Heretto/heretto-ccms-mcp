"""Search. The index is eventually consistent, so results are polled for."""

import os

from .harness import eventually


async def test_search_finds_new_content(sandbox):
    word = f"zq{os.urandom(4).hex()}"
    doc_id = await sandbox.create_topic("findme.dita", f"Find {word}", word)

    async def found():
        result = await sandbox.client.search(word, folder=sandbox.search_uri)
        hits = result.get("hits") or []
        return [h for h in hits if h["fileEntity"].get("ID") == doc_id]

    hits = await eventually(found, what=f"search hit for {word}")
    assert hits[0]["fileEntity"]["name"] == "findme.dita"


async def test_search_metadata_filter_and_sort(sandbox):
    await sandbox.create_topic("b.dita", "B", metadata={"status": "in_review"})
    await sandbox.create_topic("a.dita", "A", metadata={"status": "in_review"})
    await sandbox.create_topic("c.dita", "C", metadata={"status": "approved"})

    async def reviewed():
        result = await sandbox.client.search(
            "",
            folder=sandbox.search_uri,
            metadata_filters={"status": ["in_review"]},
            sort="FILENAME_ASC",
        )
        names = [h["fileEntity"]["name"] for h in result.get("hits") or []]
        return names if len(names) == 2 else None

    assert await eventually(reviewed, what="filtered search") == ["a.dita", "b.dita"]


async def test_search_folders(sandbox):
    await sandbox.subfolder("findable-folder")

    async def found():
        result = await sandbox.client.search(
            "", folder=sandbox.search_uri, search_type="FOLDERS_ONLY"
        )
        return [h["fileEntity"]["name"] for h in result.get("hits") or []]

    names = await eventually(found, what="folder search")
    assert "findable-folder" in names


async def test_search_needs_a_folder_but_a_branch_will_do(sandbox):
    """Heretto returns nothing for an organization-wide search, so the server
    asks for a folder; a whole branch works."""
    import pytest

    with pytest.raises(ValueError, match="needs a folder"):
        await sandbox.client.search("")
    branch = sandbox.path.split("/")[0]
    result = await sandbox.client.search("", folder=branch, end_offset=1)
    assert result["totalResults"] > 0


async def test_search_keywords_are_and_ed_prefixes(sandbox):
    word = f"zq{os.urandom(4).hex()}"
    await sandbox.create_topic("both.dita", f"Install {word}", "configuration guide")
    await sandbox.create_topic("one.dita", f"Install {word}", "other text")

    async def names(query):
        result = await sandbox.client.search(query, folder=sandbox.search_uri)
        return sorted(h["fileEntity"]["name"] for h in result.get("hits") or [])

    async def both_indexed():
        return await names(word) == ["both.dita", "one.dita"] or None

    await eventually(both_indexed, what="both topics indexed")
    assert await names(f"{word} config") == ["both.dita"]  # AND, prefix match
