import pytest
from unittest.mock import AsyncMock

from haac.providers.config_helpers import ConfigHelpersProvider, _fill, _suggested

SCHEMA = [
    {"name": "entity_id", "selector": {"entity": {"read_only": True}}, "description": {"suggested_value": "sensor.x"}},
    {"name": "state", "selector": {"template": {}}, "description": {"suggested_value": "{{ 1 }}"}},
    {"name": "cycle", "selector": {"select": {}}, "default": "daily"},
    {"type": "expandable", "name": "additional_options",
     "schema": [{"name": "availability", "selector": {"template": {}}, "description": {"suggested_value": "{{ true }}"}}]},
]


def test_fill_skips_read_only_and_nests_expandables():
    values = {"entity_id": "sensor.y", "state": "{{ 2 }}", "availability": "{{ false }}", "unrelated": 1}
    assert _fill(SCHEMA, values) == {"state": "{{ 2 }}", "additional_options": {"availability": "{{ false }}"}}


def test_fill_keeps_current_value_of_undeclared_fields_ha_would_reset():
    current = {"suggested_value": "kept"}
    schema = [
        {"name": "type", "required": True, "selector": {"select": {}}, "description": current},
        {"name": "ignore_non_numeric", "optional": True, "default": False, "selector": {"boolean": {}}, "description": {"suggested_value": True}},
        {"name": "device_class", "optional": True, "selector": {"select": {}}, "description": current},
    ]
    assert _fill(schema, {}) == {"type": "kept", "ignore_non_numeric": True}


def test_suggested_flattens_writable_current_values():
    assert _suggested(SCHEMA) == {"state": "{{ 1 }}", "cycle": "daily", "availability": "{{ true }}"}


def test_diff_create_update_unmanaged():
    p = ConfigHelpersProvider()
    desired = [
        {"domain": "template", "name": "Neu", "options": {"state": "1"}},
        {"domain": "template", "name": "Alt", "options": {"state": "2", "not_in_options_flow": "x"}},
    ]
    current = [
        {"entry_id": "a", "domain": "template", "title": "alt", "options": {"state": "1"}},
        {"entry_id": "b", "domain": "history_stats", "title": "Fremd", "options": {}},
    ]
    r = p.diff(desired, current)
    assert [(c.action, c.ha_id) for c in r.changes] == [("create", None), ("update", "a")]
    assert r.changes[1].details == ["state: '1' → '2'"]
    assert [u.ha_id for u in r.unmanaged] == ["b"]


@pytest.mark.asyncio
async def test_create_walks_menu_then_form():
    client = AsyncMock()
    client.rest_post.side_effect = [
        {"type": "menu", "flow_id": "f"},
        {"type": "form", "flow_id": "f", "data_schema": [{"name": "name", "selector": {"text": {}}}, {"name": "state", "selector": {"template": {}}}]},
        {"type": "create_entry"},
    ]
    p = ConfigHelpersProvider()
    from haac.models import Change
    await p.apply_change(client, Change(action="create", resource_type="config_helper", name="x",
                                        data={"domain": "template", "menu": "sensor", "name": "X", "options": {"state": "1"}}))
    assert client.rest_post.call_args_list[1].args == ("config/config_entries/flow/f", {"next_step_id": "sensor"})
    assert client.rest_post.call_args_list[2].args == ("config/config_entries/flow/f", {"name": "X", "state": "1"})


@pytest.mark.asyncio
async def test_flow_errors_abort_and_raise():
    client = AsyncMock()
    client.rest_post.return_value = {"type": "form", "flow_id": "f", "step_id": "user", "errors": {"base": "bad"}}
    p = ConfigHelpersProvider()
    from haac.models import Change
    with pytest.raises(RuntimeError, match="bad"):
        await p.apply_change(client, Change(action="create", resource_type="config_helper", name="x",
                                            data={"domain": "template", "name": "X"}))
    client.rest_delete.assert_called_once_with("config/config_entries/flow/f")


SPOTS = ["light.kitchen_spot_1", "light.kitchen_spot_2"]
GROUP = {"domain": "group", "menu": "light", "name": "Kitchen spots",
         "options": {"entities": SPOTS, "hide_members": False}}


def _group_fields(**current):
    fields = [
        {"name": "entities", "required": True, "selector": {"entity": {"domain": ["light"], "multiple": True, "reorder": True}}},
        {"name": "hide_members", "required": True, "default": False, "selector": {"boolean": {}}},
        {"name": "all", "required": True, "default": False, "selector": {"boolean": {}}},
    ]
    for field in fields:
        if field["name"] in current:
            field["description"] = {"suggested_value": current[field["name"]]}
    return fields


def _group_client(**current):
    """Home Assistant with one light group whose options flow starts at the `light` form."""
    client = AsyncMock()
    client.rest_get.return_value = [
        {"entry_id": "g", "domain": "group", "title": "Kitchen spots", "supports_options": True},
        {"entry_id": "o", "domain": "other", "title": "Other", "supports_options": True},
    ]
    client.rest_post.side_effect = [
        {"type": "form", "flow_id": "f", "step_id": "light", "data_schema": _group_fields(**current)},
        {"type": "create_entry"},
    ]
    return client


@pytest.mark.asyncio
async def test_create_group_submits_member_list():
    client = AsyncMock()
    name = {"name": "name", "required": True, "selector": {"text": {"multiple": False}}}
    client.rest_post.side_effect = [
        {"type": "menu", "flow_id": "f", "step_id": "user", "menu_options": ["light", "switch"]},
        {"type": "form", "flow_id": "f", "step_id": "light", "data_schema": [name, *_group_fields()]},
        {"type": "create_entry"},
    ]
    p = ConfigHelpersProvider()
    [change] = p.diff([GROUP], []).changes
    await p.apply_change(client, change)
    assert [c.args for c in client.rest_post.call_args_list] == [
        ("config/config_entries/flow", {"handler": "group"}),
        ("config/config_entries/flow/f", {"next_step_id": "light"}),
        ("config/config_entries/flow/f", {"name": "Kitchen spots", "entities": SPOTS, "hide_members": False}),
    ]


@pytest.mark.asyncio
async def test_read_current_group_matches_desired():
    client = _group_client(entities=list(SPOTS), hide_members=False, all=False)
    p = ConfigHelpersProvider()
    current = await p.read_current(client)
    assert current == [{"entry_id": "g", "domain": "group", "title": "Kitchen spots",
                        "options": {"entities": SPOTS, "hide_members": False, "all": False}}]
    client.rest_post.assert_called_once_with("config/config_entries/options/flow", {"handler": "g"})
    client.rest_delete.assert_called_once_with("config/config_entries/options/flow/f")
    result = p.diff([GROUP], current)
    assert not result.changes and not result.unmanaged


@pytest.mark.asyncio
async def test_update_group_members_keeps_undeclared_required_options():
    current = {"entities": SPOTS[:1], "hide_members": False, "all": True}
    p = ConfigHelpersProvider()
    [change] = p.diff([GROUP], await p.read_current(_group_client(**current))).changes
    assert (change.action, change.ha_id) == ("update", "g")
    assert change.details == [f"entities: {SPOTS[:1]!r} → {SPOTS!r}"]

    client = _group_client(**current)
    await p.apply_change(client, change)
    assert [c.args for c in client.rest_post.call_args_list] == [
        ("config/config_entries/options/flow", {"handler": "g"}),
        ("config/config_entries/options/flow/f", {"entities": SPOTS, "hide_members": False, "all": True}),
    ]


def test_diff_ignores_fields_the_options_flow_cannot_write():
    desired = [{"domain": "history_stats", "name": "Runtime", "options": {"entity_id": "sensor.y", "state": "{{ 1 }}"}}]
    current = [{"entry_id": "h", "domain": "history_stats", "title": "Runtime", "options": _suggested(SCHEMA)}]
    assert not ConfigHelpersProvider().diff(desired, current).changes
