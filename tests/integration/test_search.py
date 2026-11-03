"""Search. The index is eventually consistent, so results are polled for."""

import os

from .harness import eventually


async def test_search_finds_new_content(sandbox):
    word = f"zq{os.urandom(4).hex()}"
    doc_id = await sandbox.create_topic("findme.dita", f"Find {word}", word)

    async def found():
        result = await sandbox.client.search(word, folders=[sandbox.search_uri])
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
            folders=[sandbox.search_uri],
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
            "", folders=[sandbox.search_uri], search_type="FOLDERS_ONLY"
        )
        return [h["fileEntity"]["name"] for h in result.get("hits") or []]

    names = await eventually(found, what="folder search")
    assert "findable-folder" in names
