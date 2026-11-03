"""Folders, locks, links, branches and releases."""


def children(folder: dict, kind: str) -> list[dict]:
    items = (folder.get("children") or {}).get(kind) or []
    return items if isinstance(items, list) else [items]


# Folders


async def test_create_and_list_folder(sandbox):
    sub = await sandbox.subfolder("chapter-1")
    await sub.create_topic("a.dita", "A")

    listing = await sandbox.client.get_folder(sandbox.folder_id)
    assert [f["name"] for f in children(listing, "folder")] == ["chapter-1"]

    sub_listing = await sandbox.client.get_folder(sub.folder_id)
    assert sub_listing["xmldb-uri"]["_text"] == sub.path
    assert [r["name"] for r in children(sub_listing, "resource")] == ["a.dita"]


# Locks


async def test_lock_lifecycle(sandbox, live_config):
    client = sandbox.client
    doc_id = await sandbox.create_topic("locked.dita", "Locked")
    assert await client.get_lock(doc_id) is None

    await client.add_lock(doc_id)
    try:
        lock = await client.get_lock(doc_id)
        assert lock["locking-user"] == live_config.account
    finally:
        await client.remove_lock(doc_id)

    assert await client.get_lock(doc_id) is None


# Links


async def test_dependencies_and_inbound_links(sandbox):
    topic_id = await sandbox.create_topic("target.dita", "Target")
    map_id = await sandbox.create_map("links.ditamap", "Links", ["target.dita"])

    deps = await sandbox.client.get_dependencies(map_id)
    assert topic_id in {d["id"] for d in deps}

    inbound = await sandbox.client.get_inbound_links(topic_id)
    assert map_id in {link["source-file-id"] for link in inbound}


# Branches and releases


async def test_branches_include_the_sandbox_branch(sandbox):
    branch, repo = sandbox.path.split("/")[:2]
    branches = {b["name"]: b for b in await sandbox.client.get_branches()}
    assert branch in branches
    repos = branches[branch].get("repository") or []
    repos = repos if isinstance(repos, list) else [repos]
    assert repo in {r["name"] for r in repos}


async def test_releases_for_unreleased_map(sandbox):
    map_id = await sandbox.create_map("unreleased.ditamap", "Unreleased", [])
    releases = await sandbox.client.get_releases(map_id)
    assert releases["releases"] == []
    with_deprecated = await sandbox.client.get_releases(map_id, include_deprecated=True)
    assert with_deprecated["releases"] == []
