---
type: Memory Index
title: Memory
description: Kuratierte Karte dieses Bundles, wird von Claude Code bei jedem Start geladen.
generated: { by: process:init-vault, at: 2026-11-19T09:40:23Z }
---

# Memory

OKF-v0.2-Bundle. Ein Konzept, ein Fakt, Markdown-Links zwischen verwandten Konzepten. Konvention: Skill `obsidian-okf-mindpalace`. Vollstaendiges Verzeichnis: [index](index.md).

Home Assistant as code CLI. Its main user is home-assistant-config (https://github.com/t-schanz/home-assistant-config, own vault there).

- [Sandboxes get no HA token](sandboxes-no-ha-token.md): plan and apply run on the host, the sandbox only edits YAML and runs tests.

## Always apply (globaler Vault, feedback/)

- Never use em dashes in any output: (globaler Vault) feedback/no-em-dashes.md
- Python: pathlib over os.path, async httpx over requests: (globaler Vault) feedback/python-modern-stack.md
- Python: load .env via python-dotenv, not shell sourcing: (globaler Vault) feedback/python-dotenv.md
