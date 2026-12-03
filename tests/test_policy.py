"""Tests for the safety policy model and its configuration."""

import pytest

from heretto_ccms_mcp.policy import (
    OPERATIONS,
    Access,
    Policy,
    PolicyError,
    Scope,
    build_policy,
    config_from_env,
    config_from_file,
    normalize_path,
)

ORG = "acme"
SANDBOX = ("dev", "docs", "documents", "sandbox")
LOCKED = SANDBOX + ("locked",)


def P(s: str):
    return normalize_path(s, ORG)


async def no_folders(uuid):  # pragma: no cover - must not be called
    raise AssertionError("unexpected folder lookup")


async def build(config, resolve=no_folders):
    return await build_policy(config, ORG, resolve)


# Paths


def test_normalize_accepts_both_path_forms():
    assert P("dev/docs/documents/a") == ("dev", "docs", "documents", "a")
    assert P("/db/organizations/acme/repositories/dev/docs/documents/a/") == (
        "dev",
        "docs",
        "documents",
        "a",
    )


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "/",
        "dev//docs",
        "dev/../etc",
        "dev/./x",
        "/db/organizations/other/repositories/dev",
    ],
)
def test_normalize_rejects_bad_paths(bad):
    with pytest.raises(PolicyError):
        P(bad)


def test_scope_matching_is_by_whole_segment():
    policy = Policy(
        access=Access.WRITE,
        default_access=Access.READ,
        scopes=(Scope(SANDBOX, Access.WRITE),),
    )
    assert policy.check("update_metadata", SANDBOX + ("a.dita",)).allowed
    sibling = SANDBOX[:-1] + ("sandbox-old", "a.dita")
    assert not policy.check("update_metadata", sibling).allowed


# Defaults


def test_default_policy_is_read_only():
    policy = Policy()
    assert policy.check("get_document").allowed
    assert policy.check("search").allowed
    for op, spec in OPERATIONS.items():
        if spec.level == Access.WRITE:
            assert not policy.possible(op), op
            assert not policy.check(op).allowed


async def test_no_env_settings_means_read_only():
    policy = await build(config_from_env())
    assert policy.access == Access.READ
    assert not policy.possible("update_metadata")


# Precedence


def carve_out_policy():
    return Policy(
        access=Access.WRITE,
        default_access=Access.READ,
        scopes=(
            Scope(SANDBOX, Access.WRITE),
            Scope(LOCKED, Access.READ, frozenset({"get_document_bundle"})),
        ),
    )


def test_most_specific_scope_wins():
    policy = carve_out_policy()
    assert policy.check("update_metadata", SANDBOX + ("a.dita",)).allowed
    assert not policy.check("update_metadata", LOCKED + ("a.dita",)).allowed
    assert policy.check("get_document", LOCKED + ("a.dita",)).allowed
    # Unscoped paths get default_access
    assert not policy.check("update_metadata", ("main", "docs", "x")).allowed
    assert policy.check("get_document", ("main", "docs", "x")).allowed


def test_scope_denies_apply_to_the_subtree():
    policy = carve_out_policy()
    assert not policy.check("get_document_bundle", LOCKED + ("map.ditamap",)).allowed
    assert policy.check("get_document_bundle", SANDBOX + ("map.ditamap",)).allowed


def test_denies_accumulate_from_every_matching_scope():
    policy = Policy(
        access=Access.WRITE,
        default_access=Access.READ,
        scopes=(
            Scope(SANDBOX, Access.WRITE, frozenset({"remove_lock"})),
            Scope(LOCKED, Access.WRITE),
        ),
    )
    assert not policy.check("remove_lock", LOCKED + ("a.dita",)).allowed
    assert policy.check("add_lock", LOCKED + ("a.dita",)).allowed


def test_global_access_is_a_ceiling():
    policy = Policy(
        access=Access.READ,
        default_access=Access.WRITE,
        scopes=(Scope(SANDBOX, Access.WRITE),),
    )
    assert not policy.check("update_metadata", SANDBOX + ("a",)).allowed
    assert not policy.possible("update_metadata")


def test_access_none_blocks_everything():
    policy = Policy(access=Access.NONE)
    assert not any(policy.possible(op) for op in OPERATIONS)


def test_global_allow_and_deny_lists():
    policy = Policy(allow=frozenset({"search", "get_document"}))
    assert policy.check("search").allowed
    assert not policy.check("get_folder").allowed

    policy = Policy(deny=frozenset({"search"}))
    assert not policy.check("search").allowed
    assert "disabled" in policy.check("search").reason


# Path sensitivity and read scoping


def test_path_sensitivity():
    policy = carve_out_policy()
    assert policy.path_sensitive("update_metadata")
    assert policy.path_sensitive("get_document_bundle")
    assert not policy.path_sensitive("get_document")
    with pytest.raises(ValueError):
        policy.check("update_metadata")  # needs a path under this policy
    assert policy.check("get_document").allowed


def test_read_scoping():
    policy = Policy(
        access=Access.WRITE,
        default_access=Access.NONE,
        scopes=(Scope(SANDBOX, Access.WRITE), Scope(("main",), Access.READ)),
    )
    assert policy.reads_restricted()
    assert policy.can_read(SANDBOX + ("a",))
    assert policy.can_read(("main", "docs"))
    assert not policy.can_read(("prod", "docs"))
    assert policy.can_read_under(("dev",))
    assert not policy.can_read_under(("prod",))
    assert policy.readable_roots() == [
        ("dev", "docs", "documents", "sandbox"),
        ("main",),
    ]
    # Listing operations are allowed when something is readable; results get filtered.
    assert policy.check("search").allowed
    # Global operations need unrestricted access.
    assert not policy.possible("get_published_document")


def test_readable_roots_none_when_root_readable():
    assert Policy().readable_roots() is None
    assert not Policy().reads_restricted()


# Environment variables


async def test_env_write_everywhere():
    policy = await build(config_from_env(access="write"))
    assert policy.check("update_metadata").allowed


async def test_env_write_paths_and_branches():
    # Both set: changes only in those folders, on those branches.
    policy = await build(
        config_from_env(
            access="write",
            write_paths="/db/organizations/acme/repositories/dev/docs/documents/sandbox",
            write_branches="dev",
        )
    )
    assert policy.check("update_metadata", SANDBOX + ("a",)).allowed
    assert not policy.check("update_metadata", ("dev", "docs", "a")).allowed
    assert not policy.check("update_metadata", ("main", "docs", "a")).allowed
    assert policy.check("get_document", ("main", "docs", "a")).allowed
    # A folder on another branch is a contradiction, refused at startup.
    with pytest.raises(PolicyError, match="isn't on HERETTO_WRITE_BRANCHES"):
        config_from_env(
            access="write",
            write_paths="/db/organizations/acme/repositories/dev/docs/documents/sandbox",
            write_branches="scratch",
        )


async def test_env_read_limits():
    policy = await build(
        config_from_env(read_branches="main", write_paths="dev/docs", access="write")
    )
    assert policy.can_read(("main", "x"))
    assert policy.can_read(("dev", "docs", "x"))  # writable implies readable
    assert not policy.can_read(("prod", "x"))


async def test_env_write_paths_capped_by_read_access(caplog):
    policy = await build(config_from_env(write_paths="dev/docs"))
    assert not policy.possible("update_metadata")
    assert "capping" in caplog.text


def test_env_write_with_read_limits_requires_write_targets():
    with pytest.raises(PolicyError):
        config_from_env(access="write", read_paths="dev/docs")


async def test_env_deny_operations():
    policy = await build(config_from_env(deny_operations="search, get_folder"))
    assert not policy.possible("search")
    assert not policy.possible("get_folder")


async def test_env_rejects_unknown_operations_and_levels():
    with pytest.raises(PolicyError, match="Unknown operation"):
        await build(config_from_env(deny_operations="delete_everything"))
    with pytest.raises(PolicyError):
        config_from_env(access="admin")


# Policy file


def write_policy(tmp_path, text):
    path = tmp_path / "policy.toml"
    path.write_text(text)
    return str(path)


async def test_policy_file_full_example(tmp_path):
    async def resolve(uuid):
        assert uuid == "folder-uuid"
        return "dev/docs/documents/sandbox"

    config = config_from_file(
        write_policy(
            tmp_path,
            """
version = 1
access = "write"
default_access = "none"

[operations]
deny = ["remove_lock"]

[[scope]]
folder = "folder-uuid"
access = "write"

[[scope]]
branch = "dev"
path = "dev/docs/documents/sandbox/locked"
access = "read"
operations.deny = ["get_document_bundle"]

[[scope]]
branch = "main"
access = "read"
""",
        )
    )
    policy = await build(config, resolve)

    assert policy.check("update_metadata", SANDBOX + ("a",)).allowed
    assert not policy.check("remove_lock", SANDBOX + ("a",)).allowed
    assert not policy.check("update_metadata", LOCKED + ("a",)).allowed
    assert not policy.check("get_document_bundle", LOCKED + ("a",)).allowed
    assert policy.check("get_document", ("main", "x")).allowed
    assert not policy.check("get_document", ("prod", "x")).allowed


@pytest.mark.parametrize(
    "body,match",
    [
        ('version = 1\nacess = "write"', "acess"),  # typo'd key
        ("version = 2", "version"),
        ('version = 1\naccess = "admin"', "access"),
        ('version = 1\n[[scope]]\naccess = "read"', "scope needs"),
        (
            'version = 1\n[[scope]]\npath = "a/b"\nfolder = "x"\naccess = "read"',
            "not both",
        ),
        ('version = 1\n[[scope]]\npath = "a/b"\naccess = "read"\nextra = 1', "extra"),
        ('version = 1\n[operations]\nallow = ["nope"]', "Unknown operation"),
        (
            'version = 1\n[[scope]]\nbranch = "x"\npath = "y/z"\naccess = "read"',
            "not in branch",
        ),
        (
            'version = 1\n[[scope]]\nbranch = "x"\naccess = "read"\n'
            '[[scope]]\npath = "x"\naccess = "write"',
            "Duplicate",
        ),
        ("not toml [", "Cannot read"),
    ],
)
async def test_policy_file_errors(tmp_path, body, match):
    with pytest.raises(PolicyError, match=match):
        await build(config_from_file(write_policy(tmp_path, body)))


async def test_unresolvable_folder_is_an_error(tmp_path):
    async def resolve(uuid):
        raise RuntimeError("404")

    config = config_from_file(
        write_policy(tmp_path, 'version = 1\n[[scope]]\nfolder = "x"\naccess = "read"')
    )
    with pytest.raises(PolicyError, match="Cannot resolve scope folder"):
        await build(config, resolve)


async def test_shipped_example_policy_is_valid():
    async def resolve(uuid):
        return "dev/docs/documents/sandbox"

    policy = await build(config_from_file("examples/policy.toml"), resolve)
    assert policy.check("update_metadata", SANDBOX + ("a",)).allowed
    assert not policy.check("update_metadata", SANDBOX + ("approved", "a")).allowed
    assert not policy.check("create_folder", SANDBOX + ("a",)).allowed
    assert policy.check("remove_lock", SANDBOX + ("a",)).allowed
    assert policy.check("get_document", ("master", "x")).allowed
    assert not policy.check("get_document", ("prod", "x")).allowed


# Commits


def test_commit_operations_need_write_somewhere():
    assert not Policy().possible("open_commit")
    assert not Policy().check("finalize_commit").allowed

    scoped = Policy(
        access=Access.WRITE,
        default_access=Access.READ,
        scopes=(Scope(SANDBOX, Access.WRITE),),
    )
    assert scoped.check("open_commit").allowed
    assert scoped.check("finalize_commit").allowed


def test_commit_operations_can_be_denied():
    policy = Policy(
        access=Access.WRITE,
        default_access=Access.WRITE,
        deny=frozenset({"open_commit"}),
    )
    assert not policy.check("open_commit").allowed
    assert policy.check("finalize_commit").allowed


# Levels for other people's content, and creating


@pytest.mark.parametrize(
    "entry,expected",
    [
        ("staging", ("staging", "edit", True)),
        ("staging:edit", ("staging", "edit", True)),
        ("staging:suggest", ("staging", "suggest", False)),
        (" staging : Comment ", ("staging", "comment", False)),
        ("master/docs/drafts:view+create", ("master/docs/drafts", "view", True)),
        ("master/docs/drafts:read+create", ("master/docs/drafts", "view", True)),
        ("staging:Read", ("staging", "view", False)),
        ("agent-work:edit-create", ("agent-work", "edit", False)),
        (
            "/db/organizations/acme/repositories/dev/docs",
            ("/db/organizations/acme/repositories/dev/docs", "edit", True),
        ),
    ],
)
def test_parse_place(entry, expected):
    from heretto_ccms_mcp.policy import format_place, parse_place

    assert parse_place(entry) == expected
    assert parse_place(format_place(*expected)) == expected


@pytest.mark.parametrize(
    "entry", ["staging:write", ":suggest", "staging:suggest+maybe"]
)
def test_parse_place_refuses_bad_levels(entry):
    from heretto_ccms_mcp.policy import parse_place

    with pytest.raises(PolicyError, match="place:level"):
        parse_place(entry)


async def test_env_levels_per_branch():
    policy = await build(
        config_from_env(access="write", write_branches="staging:suggest, dev")
    )
    assert policy.others_level_at(("staging", "docs", "a")) == "suggest"
    assert not policy.may_create_at(("staging", "docs"))
    assert policy.check("update_metadata", ("staging", "docs", "a")).allowed
    denied = policy.check("create_document", ("staging", "docs", "a.dita"))
    assert not denied.allowed and "can't be created" in denied.reason
    assert policy.others_level_at(("dev", "x")) == "edit"
    assert policy.check("create_document", ("dev", "x", "a.dita")).allowed
    assert policy.others_level_at(("main", "x")) == "view"
    assert policy.possible("create_document")


async def test_folder_level_is_capped_by_its_branch():
    policy = await build(
        config_from_env(
            access="write",
            write_branches="dev:suggest",
            write_paths="dev/docs/documents/sandbox:edit",
        )
    )
    assert policy.others_level_at(SANDBOX + ("a",)) == "suggest"
    assert not policy.may_create_at(SANDBOX)


async def test_view_plus_create_only_adds_new_content():
    policy = await build(
        config_from_env(
            access="write", write_paths="dev/docs/documents/sandbox:view+create"
        )
    )
    assert policy.may_create_at(SANDBOX)
    assert policy.others_level_at(SANDBOX + ("a",)) == "view"


async def test_intersect_takes_the_lower_level_and_create():
    from heretto_ccms_mcp.policy import intersect

    a = await build(config_from_env(access="write", write_branches="dev"))
    b = await build(config_from_env(access="write", write_paths="dev/docs:comment"))
    both = intersect(a, b)
    assert both.others_level_at(("dev", "docs", "x")) == "comment"
    assert not both.may_create_at(("dev", "docs"))
    assert both.others_level_at(("dev", "other")) == "view"


async def test_policy_file_levels(tmp_path):
    config = config_from_file(
        write_policy(
            tmp_path,
            """
version = 1
access = "write"
default_access = "write"
default_level = "comment"
own_statuses = ["draft", "work_in_progress"]

[[scope]]
branch = "dev"
access = "write"
level = "suggest"
create = true
""",
        )
    )
    policy = await build(config)
    assert policy.others_level_at(("dev", "x")) == "suggest"
    assert policy.may_create_at(("dev", "x"))
    assert policy.others_level_at(("main", "x")) == "comment"
    assert not policy.may_create_at(("main", "x"))
    assert config.own_statuses == ["draft", "work_in_progress"]


async def test_level_needs_write_access(tmp_path):
    with pytest.raises(PolicyError, match="need access"):
        config_from_file(
            write_policy(
                tmp_path,
                'version = 1\n[[scope]]\nbranch = "x"\naccess = "read"\nlevel = "edit"',
            )
        )
