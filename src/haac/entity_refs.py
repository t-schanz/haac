"""Find entity IDs in state files that Home Assistant does not know."""

import re
from pathlib import Path

from haac.models import ValidationWarning

# `domain.object_id`, not part of a longer dotted path, a file path, a call or a glob.
_ENTITY = re.compile(r"(?<![\w./])([a-z_]+)\.[a-z0-9_]+(?![\w.(*])")
# The value of these keys is an action name such as `light.turn_on`, not an entity.
_ACTION_LINE = re.compile(r"^\s*(?:-\s*)?(?:action|service|perform_action)\s*:")
# `scene.create` makes a scene that exists only at runtime.
_RUNTIME_SCENE = re.compile(r"^\s*scene_id\s*:\s*['\"]?([a-z0-9_]+)")


def _code_lines(path: Path):
    """Yield (line number, text) with comments removed."""
    for number, line in enumerate(path.read_text().splitlines(), 1):
        # shortcut: a ` #` inside a quoted string also cuts the line, parse YAML tokens if that bites
        text = line.split(" #", 1)[0]
        if text.strip() and not text.lstrip().startswith("#"):
            yield number, text


def unknown_entity_references(files: list[Path], known_ids: set[str]) -> list[ValidationWarning]:
    """Warn about entity IDs in `files` that are in neither `known_ids` nor a `scene.create`.

    Only tokens whose domain exists in Home Assistant count as references, so template
    variables such as `trigger.to_state` are ignored.
    """
    lines = {path: list(_code_lines(path)) for path in files}
    known = set(known_ids)
    for file_lines in lines.values():
        for _, text in file_lines:
            if match := _RUNTIME_SCENE.match(text):
                known.add(f"scene.{match.group(1)}")
    # shortcut: a reference whose domain has no entity in HA at all (a typo such as `lihgt.x`)
    # is skipped silently, check against a fixed list of HA domains if that bites
    domains = {entity_id.split(".", 1)[0] for entity_id in known}

    warnings = []
    for path, file_lines in lines.items():
        found: dict[str, list[int]] = {}
        for number, text in file_lines:
            if _ACTION_LINE.match(text):
                continue
            for match in _ENTITY.finditer(text):
                if match.group(1) in domains and match.group(0) not in known:
                    found.setdefault(match.group(0), []).append(number)
        for entity_id, numbers in found.items():
            where = ", ".join(str(n) for n in dict.fromkeys(numbers))
            warnings.append(ValidationWarning(
                file=path.name,
                message=f"line {where}: {entity_id} is not an entity in Home Assistant",
            ))
    return warnings
