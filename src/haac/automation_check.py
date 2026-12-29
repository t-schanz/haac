"""Ask Home Assistant whether the automations in the state file are valid."""

from haac.client import HAClient
from haac.models import ValidationWarning

_PARTS = ("triggers", "conditions", "actions")


def _parts(automation: dict) -> dict:
    """The parts `automation` has, under the plural keys `validate_config` insists on."""
    parts = {}
    for part in _PARTS:
        for key in (part, part.removesuffix("s")):
            if key in automation:
                parts[part] = automation[key]
                break
    return parts


async def invalid_automations(client: HAClient, automations: list[dict], file: str) -> list[ValidationWarning]:
    """Warn about every trigger, condition and action list that Home Assistant rejects.

    Never raises: automations that could not be checked are summed up in one warning.
    """
    warnings = []
    failures = []
    for automation in automations:
        parts = _parts(automation)
        if not parts:
            continue
        try:
            result = await client.ws_command("validate_config", **parts)
            invalid = [(part, result[part]["error"]) for part in parts if not result[part]["valid"]]
        except Exception as e:
            failures.append(f'"{automation["id"]}": {e}')
            continue
        warnings += [
            ValidationWarning(file=file, message=f'automation "{automation["id"]}" has invalid {part}: {error}')
            for part, error in invalid
        ]
    if failures:
        warnings.append(ValidationWarning(
            file=file,
            message=f"Home Assistant could not validate {len(failures)} of {len(automations)} automations, "
                    f"first failure: {failures[0]}",
        ))
    return warnings
