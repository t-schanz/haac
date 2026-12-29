"""Scripts provider: CRUD via REST API, discovery via the entity registry."""

import re
from pathlib import Path

import httpx

from haac.client import HAClient
from haac.models import Change, HaacConfigError, ProviderResult, Unmanaged
from haac.providers import Provider, _ensure_haac_id, parse_state_file, register


class ScriptsProvider(Provider):
    name = "scripts"
    state_file = "scripts.yaml"
    depends_on = ["entities"]

    async def read_desired(self, state_dir: Path) -> list[dict]:
        path = state_dir / self.state_file
        if not path.exists():
            return []
        scripts = parse_state_file(path, "scripts", ["id"])
        for script in scripts:
            # HA refuses other keys, which would stop an apply halfway
            if not isinstance(script["id"], str) or not re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)*", script["id"]):
                raise HaacConfigError(
                    path.name,
                    f"script id {script['id']!r} must be a string of lowercase letters and digits, separated by single underscores",
                )
        return scripts

    async def read_current(self, client: HAClient) -> list[dict]:
        # Script states carry no key and an entity ID can be renamed: the registry's unique_id is the key.
        registry = await client.ws_command("config/entity_registry/list")
        result = []
        for entry in registry:
            if entry.get("platform") != "script":
                continue
            key = entry["unique_id"]
            try:
                config = await client.rest_get(f"config/script/config/{key}")
            except httpx.HTTPStatusError as e:
                # Defined in another YAML file, or a leftover registry entry: not editable via the API
                if e.response.status_code == 404:
                    continue
                raise
            result.append({"id": key, **config})
        return result

    def diff(self, desired: list[dict], current: list[dict], context: dict | None = None) -> ProviderResult:
        result = ProviderResult(provider_name=self.name)
        current_by_id = {s["id"]: s for s in current}
        desired_ids = {s["id"] for s in desired}

        for script in desired:
            sid = script["id"]
            ha_script = current_by_id.get(sid)
            if ha_script is None:
                result.changes.append(Change(
                    action="create", resource_type="script",
                    name=script.get("alias", sid), data=script,
                ))
                continue

            details = []
            for key in sorted((script.keys() | ha_script.keys()) - {"id", "haac_id"}):
                old, new = ha_script.get(key), script.get(key)
                if old != new:
                    details.append(f"alias: {old or ''} → {new or ''}" if key == "alias" else f"{key} changed")
            if details:
                result.changes.append(Change(
                    action="update", resource_type="script",
                    name=script.get("alias", sid),
                    details=details, data=script, ha_id=sid,
                ))

        for script in current:
            if script["id"] not in desired_ids:
                result.unmanaged.append(Unmanaged(
                    resource_type="script", ha_id=script["id"],
                    name=script.get("alias", script["id"]),
                ))

        return result

    async def apply_change(self, client: HAClient, change: Change) -> None:
        body = {k: v for k, v in change.data.items() if k not in ("id", "haac_id")}
        await client.rest_post(f"config/script/config/{change.data['id']}", body)

    async def delete(self, client: HAClient, ha_id: str) -> None:
        await client.rest_delete(f"config/script/config/{ha_id}")

    async def pull(self, state_dir: Path, client: HAClient) -> list[str]:
        """Additive merge by id: the default merges by name, which scripts do not have."""
        desired = await self.read_desired(state_dir)
        desired_ids = {s["id"] for s in desired}
        new_items = [s for s in await self.read_current(client) if s["id"] not in desired_ids]

        needs_write = bool(new_items) or any("haac_id" not in s for s in desired)
        merged = desired + new_items
        _ensure_haac_id(merged)
        if needs_write:
            await self.write_desired(state_dir, merged)

        return [s.get("alias", s["id"]) for s in new_items]


register(ScriptsProvider())
