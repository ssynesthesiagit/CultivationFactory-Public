from __future__ import annotations

from .gate2_runtime_models import ActionDefinition, EconomyKind


def _action(source: str, name: str, kind: str) -> ActionDefinition:
    return ActionDefinition(source_definition_id=source, display_name=name, owner_id="*",
                            economy=EconomyKind.ACTION, resolution_kind=kind, target_kind="SELF")


ACTIONS: dict[str, ActionDefinition] = {
    "system:combat.dodge": _action("system:combat.dodge", "Dodge", "DODGE"),
    "system:combat.dash": _action("system:combat.dash", "Dash", "DASH"),
    "system:combat.disengage": _action("system:combat.disengage", "Disengage", "DISENGAGE"),
}
