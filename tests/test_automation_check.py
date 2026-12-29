import pytest

from haac.automation_check import invalid_automations

VALID = {"valid": True, "error": None}
SUN_ERROR = "expected 'sunset' or 'sunrise' at 'options.after'"
UNKNOWN_COMMAND = RuntimeError("WS command failed: validate_config: Unknown command.")


class FakeClient:
    """Answers `validate_config` with `errors` by part, or raises `fail` for the triggers in `fail_on`."""

    def __init__(self, errors=None, fail=None, fail_on=None):
        self.errors = errors or {}
        self.fail = fail
        self.fail_on = fail_on
        self.sent = []

    async def ws_command(self, command, **parts):
        assert command == "validate_config"
        self.sent.append(parts)
        if self.fail and (self.fail_on is None or parts.get("triggers") == self.fail_on):
            raise self.fail
        return {p: {"valid": False, "error": self.errors[p]} if p in self.errors else VALID for p in parts}


async def _check(client, *automations):
    return [(w.file, w.message) for w in await invalid_automations(client, list(automations), "automations.yaml")]


@pytest.mark.asyncio
async def test_valid_automation_passes_and_only_its_parts_are_sent():
    client = FakeClient()
    parts = {"triggers": [{"trigger": "sun"}], "conditions": [], "actions": [{"action": "light.turn_on"}]}
    assert await _check(client, {"id": "a", "haac_id": "x", "alias": "A", "mode": "single", **parts}) == []
    assert client.sent == [parts]


@pytest.mark.asyncio
async def test_every_invalid_part_is_reported_with_id_and_error():
    client = FakeClient(errors={"conditions": SUN_ERROR, "actions": "not a valid option at '[0].bogus'"})
    assert await _check(client, {"id": "a", "triggers": [], "conditions": [{}], "actions": [{}]}) == [
        ("automations.yaml", f'automation "a" has invalid conditions: {SUN_ERROR}'),
        ("automations.yaml", "automation \"a\" has invalid actions: not a valid option at '[0].bogus'"),
    ]


@pytest.mark.asyncio
async def test_missing_parts_are_not_sent():
    client = FakeClient()
    assert await _check(client, {"id": "a", "triggers": [], "actions": []}, {"id": "b", "use_blueprint": {}}) == []
    assert client.sent == [{"triggers": [], "actions": []}]


@pytest.mark.asyncio
async def test_singular_keys_are_sent_as_plural():
    client = FakeClient(errors={"conditions": SUN_ERROR})
    assert await _check(client, {"id": "a", "trigger": [1], "condition": [2], "action": [3]}) == [
        ("automations.yaml", f'automation "a" has invalid conditions: {SUN_ERROR}'),
    ]
    assert client.sent == [{"triggers": [1], "conditions": [2], "actions": [3]}]


@pytest.mark.asyncio
async def test_unsupported_command_gives_one_warning():
    client = FakeClient(fail=UNKNOWN_COMMAND)
    assert await _check(client, {"id": "a", "triggers": []}, {"id": "b", "triggers": []}) == [
        ("automations.yaml", "Home Assistant could not validate 2 of 2 automations, "
                             f'first failure: "a": {UNKNOWN_COMMAND}'),
    ]


@pytest.mark.asyncio
async def test_one_failure_does_not_stop_the_other_checks():
    client = FakeClient(errors={"conditions": SUN_ERROR}, fail=TypeError("not JSON serializable"), fail_on=["bad"])
    messages = [m for _, m in await _check(
        client, {"id": "a", "triggers": ["bad"]}, {"id": "b", "triggers": [], "conditions": [{}]},
    )]
    assert messages == [
        f'automation "b" has invalid conditions: {SUN_ERROR}',
        'Home Assistant could not validate 1 of 2 automations, first failure: "a": not JSON serializable',
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(("fake", "expected"), [
    (FakeClient(errors={"conditions": SUN_ERROR}), f'automation "a" has invalid conditions: {SUN_ERROR}'),
    (FakeClient(fail=UNKNOWN_COMMAND), "Home Assistant could not validate 1 of 1 automations"),
])
async def test_plan_checks_unchanged_automations_and_survives_a_failing_command(tmp_path, monkeypatch, fake, expected):
    import haac.cli as cli
    from haac.config import Config

    state = tmp_path / "state"
    state.mkdir()
    (state / "automations.yaml").write_text("automations:\n  - id: a\n    conditions:\n      - condition: sun\n")

    class PlanClient:
        def __init__(self, *args): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def ws_command(self, command, **kwargs):
            return await fake.ws_command(command, **kwargs) if command == "validate_config" else []
        async def rest_get(self, path):
            if path == "states":
                return [{"entity_id": "automation.a", "attributes": {"id": "a"}}]
            return {"id": "a", "conditions": [{"condition": "sun"}]} if path.endswith("/a") else []

    monkeypatch.setattr(cli, "HAClient", PlanClient)
    plan = await cli._plan_once(Config(ha_url="http://x", ha_token="t", state_dir=state, project_dir=tmp_path))
    assert not plan.has_changes
    assert len(plan.warnings) == 1
    assert plan.warnings[0].message.startswith(expected)


def test_warnings_print_square_brackets_literally(capsys):
    from haac.models import ValidationWarning
    from haac.output import print_warnings

    print_warnings([ValidationWarning(file="automations.yaml", message="bad [light] and [/local]")])
    assert "bad [light] and [/local]" in capsys.readouterr().out
