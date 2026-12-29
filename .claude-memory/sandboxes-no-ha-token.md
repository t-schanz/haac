---
type: Decision
title: Sandboxes get no Home Assistant token, plan and apply run on the host
description: Sandboxes do not receive the Home Assistant token; haac plan and haac apply run on the host, the agent only edits YAML and runs tests in the sandbox.
tags: [haac, sbx, decision, secrets]
aliases: [sandbox, sbx, ha token, home assistant token, haac plan, haac apply, host, yaml bearbeiten]
name: sandboxes-no-ha-token
metadata:
  type: project
status: stable
generated: { by: mindpalace-scribe/claude-sonnet-5-5, at: 2026-12-10T06:41:55Z }
verified:
  - { by: human:tobias.schanz, at: 2026-12-09T12:00:00Z }
sources:
  - { id: s1, title: "Session 2026-12-09 iits-sbx and haac sandbox" }
---

# Sandboxes get no Home Assistant token, plan and apply run on the host

Decision of 2026-12-09. The assistant offered "token in the sandbox" or a host split. Tobias: "alright lets go with 2", the host split. The network allow rule for HA in the sandbox was removed afterwards.[^s1]

- `haac plan` and `haac apply` run on the host, where the token lives.
- The agent in the sandbox only edits YAML and runs tests.
- Technical reason found in a probe: Home Assistant's WebSocket auth puts the token in the message body, which an sbx secret cannot fill (assistant test, Tobias ran the probe).[^s1]

## Verwandt

- (Vault home) sbx/sbx-credential-limits.md and sbx/iits-sbx-design-decisions.md, kept in the home bundle.

[^s1]: Session 2026-12-09 iits-sbx and haac sandbox
