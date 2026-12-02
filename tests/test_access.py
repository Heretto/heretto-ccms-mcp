"""The access picker's choice: it narrows the policy and never widens it."""

import itertools
import json

import pytest

from heretto_ccms_mcp.access import (
    check_within,
    describe,
    load_picks,
    narrow,
    parse_picks,
    save_picks,
)
from heretto_ccms_mcp.policy import Access, Policy, PolicyError, Scope

ORG = "acme"
SANDBOX = ("dev", "docs", "documents", "sandbox")
GUIDES = ("dev", "docs", "documents", "guides")
OTHER = ("main",)


def picks(read_everywhere=True, **locations):
    return parse_picks(
        {
            "read_everywhere": read_everywhere,
            "locations": [
                {"path": path.replace(".", "/"), "level": level}
                for path, level in locations.items()
            ],
        },
        ORG,
    )


def ceiling_write_sandbox():
    """Read everywhere, change only in the sandbox, and never remove locks in
    the guides."""
    return Policy(
        access=Access.WRITE,
        default_access=Access.READ,
        scopes=(
            Scope(SANDBOX, Access.WRITE),
            Scope(GUIDES, Access.READ, frozenset({"remove_lock"})),
        ),
    )


CEILINGS = [
    ceiling_write_sandbox(),
    Policy(access=Access.WRITE, default_access=Access.WRITE),
    Policy(access=Access.READ, default_access=Access.READ),
    Policy(
        access=Access.WRITE,
        default_access=Access.NONE,
        scopes=(Scope(("dev",), Access.READ), Scope(SANDBOX, Access.WRITE)),
    ),
]
CHOICES = [
    picks(**{"dev.docs.documents.sandbox": "change"}),
    picks(
        False, **{"dev.docs.documents": "read", "dev.docs.documents.sandbox": "change"}
    ),
    picks(False, **{"main": "change"}),
    picks(True),
    picks(
        False,
        **{
            "dev.docs.documents.sandbox": "change",
            "dev.docs.documents.sandbox.x": "read",
        },
    ),
]
PROBES = [
    None,
    ("dev",),
    SANDBOX,
    SANDBOX + ("a.dita",),
    SANDBOX + ("x", "b.dita"),
    GUIDES + ("c.dita",),
    OTHER + ("d.dita",),
]


@pytest.mark.parametrize("ceiling, choice", list(itertools.product(CEILINGS, CHOICES)))
def test_narrowed_level_is_the_lower_of_the_two(ceiling, choice):
    from heretto_ccms_mcp.access import _chosen

    narrowed = narrow(ceiling, choice)
    chosen = _chosen(choice)
    for path in PROBES:
        assert narrowed.level_at(path) == min(
            ceiling.level_at(path), chosen.level_at(path)
        ), path
        assert narrowed.level_at(path) <= ceiling.level_at(path)


def test_narrowing_keeps_the_ceilings_operation_denies():
    narrowed = narrow(ceiling_write_sandbox(), picks(**{"dev": "change"}))
    assert not narrowed.check("remove_lock", GUIDES + ("c.dita",)).allowed
    assert narrowed.check("update_metadata", SANDBOX + ("a.dita",)).allowed


def test_choosing_more_than_the_ceiling_grants_nothing_more():
    narrowed = narrow(ceiling_write_sandbox(), picks(**{"main": "change"}))
    assert not narrowed.check("update_metadata", ("main", "x.dita")).allowed
    assert not narrowed.check("update_metadata", SANDBOX + ("a.dita",)).allowed


def test_read_only_choice_turns_off_unit_of_work_tools():
    narrowed = narrow(ceiling_write_sandbox(), picks(True))
    assert not narrowed.possible("open_commit")
    assert narrowed.possible("get_document")


def test_reading_only_chosen_locations_restricts_reads():
    narrowed = narrow(
        ceiling_write_sandbox(), picks(False, **{"dev.docs.documents.sandbox": "read"})
    )
    assert narrowed.reads_restricted()
    assert narrowed.readable_roots() == [SANDBOX]
    assert not narrowed.can_read(GUIDES + ("c.dita",))


def test_check_within_refuses_changes_the_ceiling_does_not_allow():
    with pytest.raises(PolicyError, match="don't allow changes in main"):
        check_within(ceiling_write_sandbox(), picks(**{"main": "change"}))
    check_within(
        ceiling_write_sandbox(), picks(**{"dev.docs.documents.sandbox": "change"})
    )


def test_check_within_refuses_unreadable_locations():
    ceiling = Policy(
        access=Access.READ,
        default_access=Access.NONE,
        scopes=(Scope(("dev",), Access.READ),),
    )
    with pytest.raises(PolicyError, match="reading main"):
        check_within(ceiling, picks(False, main="read"))


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"read_everywhere": "yes", "locations": []},
        {"read_everywhere": False, "locations": []},
        {"read_everywhere": True, "locations": [{"path": "dev/../x", "level": "read"}]},
        {"read_everywhere": True, "locations": [{"path": "dev", "level": "write"}]},
        {"read_everywhere": True, "locations": [{"path": "dev", "level": "read"}] * 51},
        {"read_everywhere": True, "locations": "dev"},
    ],
)
def test_bad_choices_are_refused(data):
    with pytest.raises(PolicyError):
        parse_picks(data, ORG)


def test_duplicate_locations_keep_the_higher_level():
    choice = parse_picks(
        {
            "read_everywhere": True,
            "locations": [
                {"path": "dev", "level": "read"},
                {"path": "/db/organizations/acme/repositories/dev", "level": "change"},
            ],
        },
        ORG,
    )
    assert [(loc.path, loc.access, loc.level) for loc in choice.locations] == [
        (("dev",), Access.WRITE, "edit")
    ]


def test_saved_choice_round_trips(tmp_path):
    path = tmp_path / "state" / "k.access.json"
    choice = picks(False, **{"dev.docs.documents.sandbox": "change"})
    save_picks(path, choice)
    assert load_picks(path, ORG) == choice
    assert path.stat().st_mode & 0o777 == 0o600 or __import__("os").name == "nt"
    save_picks(path, None)
    assert load_picks(path, ORG) is None


def test_unreadable_saved_choice_stops_the_server(tmp_path):
    path = tmp_path / "k.access.json"
    path.write_text(json.dumps({"read_everywhere": False, "locations": []}))
    with pytest.raises(PolicyError, match="Delete the file"):
        load_picks(path, ORG)


def test_describe():
    assert describe(ceiling_write_sandbox()) == {
        "read": {"everywhere": True, "only": [], "except": []},
        "change": {
            "everywhere": False,
            "only": ["dev/docs/documents/sandbox"],
            "except": [],
        },
    }
    narrowed = narrow(
        ceiling_write_sandbox(), picks(False, **{"dev.docs.documents": "read"})
    )
    assert describe(narrowed)["read"] == {
        "everywhere": False,
        "only": ["dev/docs/documents"],
        "except": [],
    }


def test_describe_shows_nested_carve_outs_both_ways():
    locked = SANDBOX + ("locked",)
    open_again = locked + ("open",)
    policy = Policy(
        access=Access.WRITE,
        default_access=Access.READ,
        scopes=(
            Scope(SANDBOX, Access.WRITE),
            Scope(locked, Access.READ),
            Scope(open_again, Access.WRITE),
        ),
    )
    assert describe(policy)["change"] == {
        "everywhere": False,
        "only": ["/".join(SANDBOX), "/".join(open_again)],
        "except": ["/".join(locked)],
    }


# Levels for other people's content


def _ceiling(level="suggest", create=False):
    return Policy(
        access=Access.WRITE,
        default_access=Access.READ,
        scopes=(Scope(("dev",), Access.WRITE, level=level, create=create),),
    )


def test_a_location_can_lower_the_level_and_creating():
    picks = parse_picks(
        {
            "read_everywhere": True,
            "locations": [{"path": "dev/docs", "level": "comment"}],
        },
        "acme",
    )
    check_within(_ceiling(), picks)
    policy = narrow(_ceiling(), picks)
    assert policy.others_level_at(("dev", "docs", "a")) == "comment"
    assert policy.others_level_at(("dev", "other")) == "view"  # not chosen: read
    assert not policy.may_create_at(("dev", "docs"))


@pytest.mark.parametrize(
    "location,message",
    [
        ({"path": "dev", "level": "edit"}, "at most suggest"),
        ({"path": "dev", "level": "comment", "create": True}, "creating"),
    ],
)
def test_a_location_cant_go_beyond_the_settings(location, message):
    picks = parse_picks({"read_everywhere": True, "locations": [location]}, "acme")
    with pytest.raises(PolicyError, match=message):
        check_within(_ceiling(), picks)


def test_places_lists_levels():
    from heretto_ccms_mcp.access import places

    assert places(_ceiling("comment", True)) == {
        "places": [{"place": "dev", "others": "comment", "create": True}],
        "elsewhere": None,
    }
