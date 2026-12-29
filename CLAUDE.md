# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

`haac` (Home Assistant as Code) — a standalone Python CLI tool published on PyPI. Manages Home Assistant configuration declaratively via the HA WebSocket and REST APIs.

## Commands

```bash
uv sync                        # install deps
uv run pytest tests/ -v        # run all tests
uv run haac --help             # CLI usage
```

## Architecture

Provider-based resource system. Each HA resource type (floors, areas, automations, etc.) is a provider that implements a common interface.

```
src/haac/
  cli.py              # Entry point: haac plan|apply|pull|delete|init
  config.py           # Load haac.yaml + .env
  client.py           # HAClient: async WebSocket + REST
  models.py           # Change, PlanResult, Unmanaged dataclasses
  entity_refs.py      # plan warning: entity IDs in state files that HA does not know
  automation_check.py # plan warning: automation parts that HA's validate_config rejects
  rename_refs.py      # rewrite references across the repo when an HA ID is renamed
  git_ctx.py          # git helpers for rename detection and auto-commit
  output.py           # Rich console output
  init.py             # Interactive project setup
  providers/
    __init__.py        # Provider ABC + registry
    floors.py          # WebSocket: config/floor_registry/*
    labels.py          # WebSocket: config/label_registry/*
    areas.py           # WebSocket: config/area_registry/* (depends on floors)
    devices.py         # WebSocket: config/device_registry/* (glob pattern matching)
    entities.py        # WebSocket: config/entity_registry/* (name/icon customization)
    scripts.py         # REST: /api/config/script/config/* (listed via the entity registry)
    automations.py     # REST: /api/config/automation/config/*
    scenes.py          # REST: /api/config/scene/config/*
    helpers.py         # WebSocket: input_boolean/*
    config_helpers.py  # REST config flows: template, history_stats, utility_meter, group
    dashboard.py       # WebSocket: lovelace/config*
```

### Provider interface

Every provider implements: `read_desired`, `read_current`, `diff`, `apply_change`, `delete`, `pull`, `write_desired`. Providers register themselves at module import via `register()`.

### Resource matching

Resources are matched by **name** (case-insensitive), not by ID. IDs in state files are internal references. HA auto-generates its own IDs. Exception: scripts, automations and scenes match by explicit `id` field.

### Dependency order

Providers apply in the order `cli.py` imports them: floors → labels → areas → devices → entities → scripts → automations → scenes → helpers → config_helpers → dashboard. Earlier providers' current state is passed via `context` dict to dependent providers.

## Conventions

- `src/haac/` layout with hatchling build backend
- Tests in `tests/`, one test file per provider
- Async throughout (websockets + httpx)
- Pydantic for config models, dataclasses for diff results
- Rich for terminal output
- No runtime state — all state comes from YAML files + HA API

## Adding a new provider

1. Create `src/haac/providers/new_thing.py` following any existing provider
2. Implement the Provider interface
3. Call `register(NewThingProvider())` at module level
4. Import in `cli.py` to trigger registration
5. Add tests in `tests/test_new_thing.py`

## Publishing

```bash
uv build
uv publish     # or: twine upload dist/*
```
