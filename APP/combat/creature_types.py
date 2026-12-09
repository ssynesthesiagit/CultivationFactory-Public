"""Printed creature labels shared by Factory, portable rosters, summons and plug-ins.

Only explicit creature_type/creature_types fields supply labels. No race, name,
condition, immunity or ability implies a type. Multiple labels use a list;
punctuation inside a printed label is preserved rather than interpreted.
Explicit physiology mappings also travel in this existing persisted field as
reserved string labels (combat.physiology); types_for exposes only creature kinds.
"""
import copy
from collections.abc import Mapping
from typing import Any


def from_record(record: Mapping[str, Any]) -> tuple[str, ...]:
    """Read printed kinds plus validated physiology labels for persisted storage."""
    labels: list[str] = []
    encoded: list[str] = []
    seen: set[str] = set()
    for key in ('creature_type', 'creature_types'):
        value = record.get(key)
        if value is None:
            continue
        values = (value,) if isinstance(value, str) else value
        if not isinstance(values, (list, tuple)):
            raise ValueError('creature types must be text labels or a list of text labels')
        for label in values:
            if not isinstance(label, str):
                raise ValueError('creature type labels must be text')
            label = ' '.join(label.split())
            if label.casefold().startswith('physiology:'):
                encoded.append(label)
                continue
            if label and label.casefold() not in seen:
                labels.append(label)
                seen.add(label.casefold())
    from .physiology import printed_labels
    return tuple(labels) + printed_labels(record, tuple(encoded))


def types_for(actor: Any) -> tuple[str, ...]:
    """Return printed creature kinds, omitting reserved physiology storage labels."""
    return tuple(label for label in actor.creature_types if not label.casefold().startswith('physiology:'))


def has_type(actor: Any, label: str) -> bool:
    """Case-insensitive exact printed-label query; no inferred classifications."""
    wanted = ' '.join(label.split()).casefold()
    return any(value.casefold() == wanted for value in types_for(actor))


def compile_target_types(action: Any, info: dict[str, Any]) -> Any | None:
    typed = (action.parameters or {}).get('typed') or {}
    source = typed.get('source')
    if source not in info['owned_ids']:
        return None
    target = ((info.get('mechanics') or {}).get(source) or {}).get('target') or {}
    if not isinstance(target, dict) or not target.get('creature_types_any'):
        return None
    parameters = copy.deepcopy(action.parameters)
    parameters['typed']['target'] = copy.deepcopy(target)
    return action.model_copy(update={'parameters': parameters})


def candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is None or action.owner_id != actor.entity_id:
        return None
    groups = (((action.parameters or {}).get('typed') or {}).get('target') or {}).get('creature_types_any')
    if not groups:
        return None
    for identity in candidate.target_ids:
        target = engine.state.actors.get(identity)
        if target is None or not any(group and all(has_type(target, label) for label in group) for group in groups):
            return False
    return None
