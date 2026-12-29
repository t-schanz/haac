import subprocess
import sys
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml

import haac.cli as cli
from haac.config import Config
from haac.models import HaacConfigError
from haac.providers.scripts import ScriptsProvider

FADE_OUT = {
    "alias": "Fade out",
    "mode": "parallel",
    "fields": {"lights": {"description": "Lights to fade"}},
    "sequence": [{"action": "light.turn_off", "target": {"entity_id": "{{ lights }}"}}],
}


class FakeClient:
    """Home Assistant with the given scripts. A config of None answers 404, an int that status."""

    def __init__(self, scripts, states=()):
        self.scripts = scripts
        self.states = [{"entity_id": e, "attributes": {}} for e in states]

    async def __aenter__(self): return self
    async def __aexit__(self, *args): pass

    async def ws_command(self, command, **kwargs):
        if command == "validate_config":
            return {part: {"valid": True} for part in kwargs}
        if command != "config/entity_registry/list":
            return []
        return [{"entity_id": "light.kitchen", "platform": "demo", "unique_id": "1"}] + [
            # A renamed entity: only unique_id still holds the key
            {"entity_id": f"script.renamed_{key}", "platform": "script", "unique_id": key}
            for key in self.scripts
        ]

    async def rest_get(self, path):
        if path == "states":
            return self.states
        prefix = "config/script/config/"
        if not path.startswith(prefix):
            return []
        config = self.scripts[path.removeprefix(prefix)]
        if config is None or isinstance(config, int):
            request = httpx.Request("GET", f"http://ha/api/{path}")
            httpx.Response(config or 404, request=request).raise_for_status()
        return config


def test_diff_creates_new():
    result = ScriptsProvider().diff([{"id": "fade_out", **FADE_OUT}], [])
    assert [(c.action, c.resource_type, c.name) for c in result.changes] == [("create", "script", "Fade out")]


def test_diff_ignores_haac_id():
    script = {"id": "fade_out", **FADE_OUT}
    result = ScriptsProvider().diff([{"haac_id": "x", **script}], [script])
    assert result.changes == []
    assert result.unmanaged == []


def test_diff_compares_every_top_level_key():
    desired = [{"id": "a", "alias": "New", "mode": "parallel", "fields": {"x": {}}, "sequence": [1]}]
    current = [{"id": "a", "alias": "Old", "mode": "single", "max": 3, "sequence": [2]}]
    result = ScriptsProvider().diff(desired, current)
    assert len(result.changes) == 1
    assert result.changes[0].action == "update"
    assert result.changes[0].details == [
        "alias: Old → New", "fields changed", "max changed", "mode changed", "sequence changed",
    ]


def test_diff_reports_unmanaged_and_falls_back_to_id():
    result = ScriptsProvider().diff([], [{"id": "orphan", "sequence": []}])
    assert [(u.resource_type, u.ha_id, u.name) for u in result.unmanaged] == [("script", "orphan", "orphan")]


@pytest.mark.asyncio
async def test_read_current_uses_registry_key():
    current = await ScriptsProvider().read_current(FakeClient({"fade_out": FADE_OUT, "not_editable": None}))
    assert current == [{"id": "fade_out", **FADE_OUT}]


@pytest.mark.asyncio
async def test_read_current_does_not_hide_server_errors():
    """A skipped script would be planned as a create."""
    with pytest.raises(httpx.HTTPStatusError):
        await ScriptsProvider().read_current(FakeClient({"fade_out": 500}))


@pytest.mark.asyncio
async def test_read_desired_missing_file(tmp_path):
    assert await ScriptsProvider().read_desired(tmp_path) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["Fade-Out", "a/b", "123", "fade__out"])
async def test_read_desired_rejects_invalid_id(tmp_path, bad_id):
    (tmp_path / "scripts.yaml").write_text(f"scripts:\n  - id: {bad_id}\n    sequence: []\n")
    with pytest.raises(HaacConfigError, match="script id"):
        await ScriptsProvider().read_desired(tmp_path)


@pytest.mark.asyncio
async def test_apply_posts_config_without_ids():
    provider = ScriptsProvider()
    client = AsyncMock()
    desired = [{"haac_id": "x", "id": "fade_out", **FADE_OUT}]
    for current in ([], [{"id": "fade_out", "sequence": []}]):
        client.rest_post.reset_mock()
        await provider.apply_change(client, provider.diff(desired, current).changes[0])
        client.rest_post.assert_awaited_once_with("config/script/config/fade_out", FADE_OUT)


@pytest.mark.asyncio
async def test_cli_delete(tmp_path, monkeypatch):
    client = AsyncMock()
    client.__aenter__.return_value = client
    monkeypatch.setattr(cli, "HAClient", lambda *args: client)
    await cli._run_delete(Config(ha_url="http://x", ha_token="t", state_dir=tmp_path, project_dir=tmp_path), ["script:fade_out"])
    client.rest_delete.assert_awaited_once_with("config/script/config/fade_out")


@pytest.mark.asyncio
async def test_pull_adds_new_scripts_and_backfills_haac_id(tmp_path):
    provider = ScriptsProvider()
    (tmp_path / "scripts.yaml").write_text("scripts:\n  - id: local\n    alias: Local\n    sequence: []\n")
    client = FakeClient({"local": {"alias": "Changed in HA", "sequence": []}, "fade_out": FADE_OUT})

    assert await provider.pull(tmp_path, client) == ["Fade out"]
    local, pulled = yaml.safe_load((tmp_path / "scripts.yaml").read_text())["scripts"]
    assert local["haac_id"] and local["alias"] == "Local"
    assert pulled.pop("haac_id")
    assert pulled == {"id": "fade_out", **FADE_OUT}

    before = (tmp_path / "scripts.yaml").read_text()
    assert await provider.pull(tmp_path, client) == []
    assert (tmp_path / "scripts.yaml").read_text() == before


@pytest.mark.asyncio
async def test_pull_writes_no_file_without_scripts(tmp_path):
    assert await ScriptsProvider().pull(tmp_path, FakeClient({})) == []
    assert not (tmp_path / "scripts.yaml").exists()


def test_scripts_apply_before_automations():
    # A fresh interpreter: other test modules import providers in their own order
    code = "import haac.cli; print(*[p.name for p in haac.cli.get_providers()])"
    names = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    assert names.index("scripts") < names.index("automations")


@pytest.mark.asyncio
@pytest.mark.parametrize("states, warnings", [
    (["script.other"], ["line 7: script.fade_out is not an entity in Home Assistant (a pending create may add it)"]),
    (["script.other", "script.fade_out"], []),
    # The check only looks at domains Home Assistant already has an entity of
    ([], []),
])
async def test_plan_reference_to_declared_script(tmp_path, monkeypatch, states, warnings):
    (tmp_path / "scripts.yaml").write_text(yaml.dump({"scripts": [{"id": "fade_out", **FADE_OUT}]}))
    (tmp_path / "automations.yaml").write_text(
        "automations:\n  - id: a\n    alias: A\n    actions:\n      - action: script.fade_out\n"
        "      - action: script.turn_on\n        target: {entity_id: script.fade_out}\n"
    )
    monkeypatch.setattr(cli, "HAClient", lambda *args: FakeClient({}, states))
    plan = await cli._plan_once(Config(ha_url="http://x", ha_token="t", state_dir=tmp_path, project_dir=tmp_path))
    assert [w.message for w in plan.warnings] == warnings
