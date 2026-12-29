import pytest

from haac.entity_refs import unknown_entity_references

KNOWN = {"light.kitchen", "scene.evening", "sensor.power", "sun.sun", "switch.plug"}


def _check(tmp_path, content, name="automations.yaml"):
    path = tmp_path / name
    path.write_text(content)
    return [(w.file, w.message) for w in unknown_entity_references([path], KNOWN)]


def test_known_references_pass(tmp_path):
    content = """automations:
  - id: a
    triggers:
      - trigger: state
        entity_id: switch.plug
    conditions:
      - condition: template
        value_template: "{{ states('sensor.power') | float > 5 and state_attr('sun.sun', 'next_rising') }}"
    actions:
      - action: scene.turn_on
        target:
          entity_id: scene.evening
"""
    assert _check(tmp_path, content) == []


def test_unknown_reference_reports_file_and_lines(tmp_path):
    content = """automations:
  - id: a
    actions:
      - action: scene.turn_on
        target:
          entity_id: scene.good_night
      - action: scene.turn_on
        target:
          entity_id: scene.good_night
"""
    assert _check(tmp_path, content) == [
        ("automations.yaml", "line 6, 9: scene.good_night is not an entity in Home Assistant"),
    ]


def test_scene_entity_keys_and_templates_are_checked(tmp_path):
    content = """scenes:
  - id: s
    entities:
      light.kitchen:
        state: 'on'
      light.hallway:
        state: 'off'
    note: "{{ states('sensor.gone') }}"
"""
    assert [m for _, m in _check(tmp_path, content, "scenes.yaml")] == [
        "line 6: light.hallway is not an entity in Home Assistant",
        "line 8: sensor.gone is not an entity in Home Assistant",
    ]


def test_action_names_comments_and_template_variables_are_ignored(tmp_path):
    content = """automations:
  - id: a
    # light.removed was here once
    conditions:
      - condition: template
        value_template: "{{ now() - as_datetime(trigger.to_state.state) < timedelta(seconds=10) }}"
    actions:
      - action: light.turn_on  # not light.gone
        target:
          entity_id: light.kitchen
      - service: switch.turn_off
        data:
          picture: /local/light.png
          pattern: light.kitchen_*
"""
    assert _check(tmp_path, content) == []


def test_runtime_scene_from_scene_create_is_known(tmp_path):
    content = """automations:
  - id: a
    actions:
      - action: scene.create
        data:
          scene_id: before_pause
          snapshot_entities:
            - light.kitchen
      - action: scene.turn_on
        target:
          entity_id: scene.before_pause
"""
    assert _check(tmp_path, content) == []


@pytest.mark.asyncio
async def test_plan_reports_unknown_references(tmp_path, monkeypatch):
    import haac.cli as cli
    from haac.config import Config

    state = tmp_path / "state"
    state.mkdir()
    (state / "automations.yaml").write_text(
        "automations:\n  - id: a\n    alias: A\n    actions:\n      - action: light.turn_on\n"
        "        target:\n          entity_id: [light.known, light.missing]\n"
    )

    class FakeClient:
        def __init__(self, *args): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def ws_command(self, command, **kwargs):
            return {part: {"valid": True} for part in kwargs} if command == "validate_config" else []
        async def rest_get(self, path):
            return [{"entity_id": "light.known", "attributes": {}}] if path == "states" else []

    monkeypatch.setattr(cli, "HAClient", FakeClient)
    plan = await cli._plan_once(Config(ha_url="http://x", ha_token="t", state_dir=state, project_dir=tmp_path))
    # The automation itself is new, hence the hint
    assert [(w.file, w.message) for w in plan.warnings] == [
        ("automations.yaml", "line 7: light.missing is not an entity in Home Assistant (a pending create may add it)"),
    ]


def test_plan_prints_warnings_after_the_changes(capsys):
    from haac.models import Change, PlanResult, ProviderResult, ValidationWarning
    from haac.output import print_plan

    plan = PlanResult(
        results=[ProviderResult(provider_name="scenes", changes=[Change(action="create", resource_type="scene", name="S")])],
        warnings=[ValidationWarning(file="scenes.yaml", message="line 1: light.x is not an entity in Home Assistant")],
    )
    print_plan(plan)
    out = capsys.readouterr().out
    assert out.index("Summary") < out.index("light.x is not an entity")
