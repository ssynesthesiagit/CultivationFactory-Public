"""Printed creature labels shared by Factory, portable rosters, summons and plug-ins.

Only explicit creature_type/creature_types fields supply labels. No race, name,
condition, immunity or ability implies a type. Multiple labels use a list;
punctuation inside a printed label is preserved rather than interpreted.
Explicit physiology mappings also travel in this existing persisted field as
reserved string labels (combat.physiology); types_for exposes only creature kinds.

Creature-kind matching for typed rows lives here too (formerly the
ext creature_kinds module, rider lane C12, 2026-09-30 -- shared helper).
This module is the one place that answers "is this creature of that kind":

  matches(actor, kinds)   True when the creature carries one of the printed labels (case-insensitive, exact label;
                          "undead" also matches "Undead", "constructs" matches "Construct"). Unknown creatures (no label)
                          never match: nothing is inferred from a name, race, condition or immunity.
  "unclean"               the Radiance classification (Aspect Compendium, Radiance, "Unclean Targets": undead; a demon, fiend,
                          corrupted spirit, or possession entity; or applied by stat block). A creature labelled Undead,
                          Demon, Fiend, Corrupted Spirit, Possession Entity or Unclean counts. A creature explicitly
                          labelled Possessed or Possessing also counts. Unlabelled corruption and GM
                          rulings remain the GM's; names, conditions and immunities never imply a label.

Typed effects (same shape as if_marked; they only ever narrow who the nested rows reach):
  if_creature_kind      {"kinds": [...], "effects": [...], "else": [...], "once_per_turn": "<key>"}
                        runs ``effects`` for this activation's own target(s) of a listed kind and ``else`` for the others.
                        ``once_per_turn`` ("once per turn, if ... an Unclean target"): after it has run for a matching target
                        once in the user's turn, later targets take ``else``. The nested rows keep this activation's attack
                        context (critical hits, provenance), so an on-hit damage row inside still doubles on a critical.
Any effect row may carry ``unless_kind``: {"kinds": [...], "except_owner_modifier": "<feature id>"} ("has no effect on
undead or constructs"): an action whose targets are all of a listed kind is not offered against them (candidate_allowed),
and each excluded recipient is skipped through effect_subject_allowed, including mixed-target rows. Extension effects
use typed_executor.effect_subjects to honor the same recipient filter. ``except_owner_modifier``: when the user compiled that modifier talent (Esoteric
Vitality: "Mend the Pulse ... can affect undead, constructs ..."), nothing is held back.
``only_kind`` is the other way round: only creatures of these kinds; with "instinct": true only those that go by instinct
(Intelligence 4 or lower: a modifier of -3).
Damage rows may carry ``bonus_if_kind``: {"kinds": [...], "formula": "pb", "once_per_turn": "<key>"} adds that amount to the
row's damage roll when its single target is of a listed kind -- "add your Proficiency Bonus to one damage roll". A damage
row of its own uses the ``damage_roll_bonus`` hook (added once to the roll, after dice selection and before defenses; area
rolls shared by several targets take no bonus). On an attack's ``on_hit`` damage row the bonus rides that attack's damage
(``attack_damage_bonus``), and ``once_per_turn`` is spent only when the attack hits (``after_hit``; a miss keeps it). Save rows may also carry ``disadvantage_if_kind`` (typed_executor's save block): the listed kinds roll that save with
Disadvantage ("Unclean creatures have Disadvantage on the saving throw").

Inert for creatures without labels and for abilities without these rows. Stored state: one turn flag per
``once_per_turn`` key (a bool), cleared with the user's turn flags. Owned ``unarmed_kind_bonus`` rows instead
store a round/current-actor string: their limit applies separately on each creature's turn, including reactions.
"""
import copy
import dataclasses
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
        if target is None or not any(group and all(matches(target, label, actor) for label in group) for group in groups):
            return False
    return None


UNCLEAN = ("undead", "demon", "fiend", "corrupted spirit", "possession entity", "possessed", "possessing", "unclean")
# Explicit printed vocabulary only. Animated is not automatically a Construct;
# Mindless is not inferred from Intelligence, immunity, or being Undead.
_ALIASES = {"fiendish": "fiend", "demonic": "daemonic", "daemonic-tagged": "daemonic",
            "daemonically corrupted": "daemonic corruption", "possessing entity": "possession entity",
            "possessor": "possession entity", "spirit-beast": "spirit beast"}
_PLURALS = {"undead", "construct", "demon", "fiend", "beast", "celestial", "elemental", "aberration", "ghost", "spirit",
            "plant", "ooze", "giant", "dragon", "humanoid", "monstrosity", "fey", "intruder", "host",
            "curse source", "spirit asset", "projected soul", "possession entity", "puppet body", "clone",
            "projection", "possession vessel", "temporary body", "haunt", "spirit parasite", "spirit beast", "yokai",
            "undead spirit", "incorporeal undead", "animated construct", "summoned construct"}
_MEMBERS = {"undead spirit": {"undead", "spirit"}, "incorporeal undead": {"undead"},
            "animated construct": {"animated", "construct"}, "summoned construct": {"construct", "summoned"}}
_ONCE = "creature_kind_once:"


def _norm(label: str) -> str:
    text = " ".join(str(label).split()).casefold()
    text = _ALIASES.get(text, text)
    if text.endswith("ies") and text[:-3] + "y" in _PLURALS:
        text = text[:-3] + "y"
    elif text.endswith("ies") and text[:-3] + "y" in _ALIASES:
        text = _ALIASES[text[:-3] + "y"]
    elif text.endswith("s") and text[:-1] in _PLURALS:
        text = text[:-1]
    elif text.endswith("s") and text[:-1] in _ALIASES:
        text = _ALIASES[text[:-1]]
    return _ALIASES.get(text, text)


def labels(actor: Any) -> set[str]:
    try:
        printed = {_norm(label) for label in types_for(actor)}
        return printed | {member for label in printed for member in _MEMBERS.get(label, ())}
    except (AttributeError, TypeError):
        return set()


def matches(actor: Any, kinds: Any, by: Any = None) -> bool:
    """Match explicit printed kinds, their listed compound members, or Radiance's Unclean classification. A creature that counts
    as another kind as well (rule ``also_kind``) counts as whichever is better for it against ``by``."""
    from .typed_executor import condition_rules

    if actor is None:
        return False
    also = [rule["also_kind"] for rule in condition_rules(actor) if rule.get("also_kind")]
    if also and by is not None:
        either = [_matches(labels(actor), actor, kinds), _matches(frozenset(map(_norm, also)), actor, kinds)]
        return any(either) if by.team_id == actor.team_id else all(either)
    return _matches(labels(actor), actor, kinds)


def _matches(have: Any, actor: Any, kinds: Any) -> bool:
    # A summon is a summon whatever its stat block prints (Undead, Construct): "summon" is its kind, not a printed label.
    if actor.summon is not None:
        have = have | {"summon"} | ({"summoned construct"} if "construct" in have else set())
    if "living" in (kinds or ()):  # "a living creature": no undead, ghost or construct
        return not have & {"undead", "ghost", "construct"}
    if not have:
        return False
    wanted: set[str] = set()
    for kind in ([kinds] if isinstance(kinds, str) else list(kinds or [])):
        kind = _norm(kind)
        wanted.update(_norm(member) for member in UNCLEAN) if kind == "unclean" else wanted.add(kind)
    return bool(have & wanted)


def normalize(label: Any) -> str:
    """One printed label in the spelling :func:`matches` compares by (shared by Fate's Hallow category menu).

    Lets a caller that lists categories of its own (the Hallow Mandate Edict menu, which offers the printed
    list plus the categories this fight's creatures carry) drop the ones it already lists.
    """
    return _norm(str(label))


def is_unclean(actor: Any) -> bool:
    return matches(actor, ["unclean"])


def owns_modifier(engine: Any, actor: Any, feature: str) -> bool:
    """Whether the creature's compiled character carries ``feature`` as a modifier talent (its bundle's modifier report)."""
    for bundle in getattr(engine, "typed_bundle_documents", ()) or ():
        if bundle.get("actor_id") == getattr(actor, "entity_id", None):
            return any(row.get("id") == feature for row in bundle.get("modifiers") or [] if isinstance(row, dict))
    return False
def zone_kinds(engine, zone, actor, spec):
    kinds = spec.get('requires_kind')
    return matches(actor, kinds) if kinds else None




def _subjects(ctx: Any, row: dict[str, Any]) -> list[Any]:
    if row.get("applies_to") == "self":
        return [ctx.actor]
    pool = [ctx.target] if ctx.target is not None else list(ctx.targets or [])
    return [subject for subject in pool if subject is not None]


def _run(ctx: Any, subjects: list[Any], rows: list[dict[str, Any]]) -> None:
    from . import typed_executor

    if not subjects or not rows:
        return
    inner = dataclasses.replace(ctx, targets=list(subjects), target=subjects[0] if len(subjects) == 1 else None)
    typed_executor.run_effects(inner, rows)


def if_creature_kind(ctx: Any, row: dict[str, Any]) -> None:
    from .history_feed import note

    kinds = row.get("kinds") or []
    pool = _subjects(ctx, row)
    key = f"{_ONCE}{row['once_per_turn']}" if row.get("once_per_turn") else None
    used = bool(key and ctx.actor.turn_flags.get(key))
    chosen, others = [], []
    for subject in pool:
        if not used and matches(subject, kinds, ctx.actor):
            chosen.append(subject)
            if key:
                used = True  # once per turn: the first matching target takes it, the rest take ``else``
        else:
            others.append(subject)
    if chosen and key:
        ctx.actor.turn_flags[key] = True
        note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} uses {ctx.action.display_name}'s extra effect. It is available again at the start of their next turn.")
    _run(ctx, chosen, row.get("effects") or [])
    _run(ctx, others, row.get("else") or [])


def kind_damage_bonus(ctx: Any, effect: Any, kinds: Any) -> int | None:
    row = (effect or {}).get("bonus_if_kind") if isinstance(effect, dict) else None
    if not isinstance(row, dict):
        return None
    targets = ctx.damage_cache.get("_area_targets") or list(ctx.targets or []) or ([ctx.target] if ctx.target is not None else [])
    targets = [target for target in targets if target is not None]
    if len(targets) != 1 or not matches(targets[0], row.get("kinds") or []):
        return None
    key = f"{_ONCE}{row['once_per_turn']}" if row.get("once_per_turn") else None
    if key and ctx.actor.turn_flags.get(key):
        return None
    if key:
        ctx.actor.turn_flags[key] = True
    return int(ctx.formula(str(row.get("formula") or "none")) + int(row.get("flat") or 0))


def for_kind(ctx: Any, effect: dict[str, Any], subject: Any, amount: int) -> int:
    """One damage roll against one of those it falls on: ``for_kind`` {"kinds", "times", "dice"} is what these kinds take of it
    ("double damage to Constructs", "+1 die against Constructs"; the extra dice are rolled once for all of them)."""
    from .damage_cache import effect_cache_key
    from .typed_executor import _roll

    row = effect.get("for_kind")
    if not row or not matches(subject, row["kinds"], ctx.actor):
        return amount
    if row.get("dice"):
        key = ("for_kind", effect_cache_key(ctx.damage_cache, effect))
        if key not in ctx.damage_cache:
            ctx.damage_cache[key] = _roll(ctx, ctx.dice(row["dice"]), "DAMAGE")
        amount += ctx.damage_cache[key]
    return amount * row.get("times", 1)


def _fits(engine: Any, subject: Any, wanted: Any) -> bool:
    from .ability_checks import ability_modifier

    kinds, instinct = (wanted["kinds"], wanted.get("instinct")) if isinstance(wanted, dict) else (wanted, False)
    return matches(subject, kinds) and not (instinct and ability_modifier(subject, "INT", engine=engine) > -3)


def _blocked(engine: Any, actor: Any, row: Any, subjects: list[Any]) -> bool:
    if isinstance(row, dict) and row.get("only_kind") and subjects and all(not _fits(engine, subject, row["only_kind"]) for subject in subjects):
        return True
    gate = row.get("unless_kind") if isinstance(row, dict) else None
    if not isinstance(gate, dict) or not subjects:
        return False
    if gate.get("except_owner_modifier") and owns_modifier(engine, actor, str(gate["except_owner_modifier"])):
        return False
    return all(matches(subject, gate.get("kinds") or []) for subject in subjects)


def kind_effect_allowed(ctx: Any, row: Any) -> bool | None:
    if isinstance(row, dict) and row.get("applies_to") == "ally":
        # Ally resolution can select creatures outside ctx.targets (a protected
        # ally or allies near the user). The subject hook filters that real list.
        return None
    subjects = _subjects(ctx, row) if isinstance(row, dict) else []
    return False if _blocked(ctx.engine, ctx.actor, row, subjects) else None


def kind_subject_allowed(ctx: Any, row: Any, subject: Any) -> bool | None:
    return False if _blocked(ctx.engine, ctx.actor, row, [subject]) else None


def kind_candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    rows = [row for row in typed.get("effects") or []
            if isinstance(row, dict) and (row.get("unless_kind") or row.get("only_kind")) and not str(row.get("applies_to")).endswith("_in_area")]
    if not rows or typed.get("area"):  # an area picks out the kinds among whoever stands in it; its user is no target
        return None
    subjects = [engine.state.actors[t] for t in (getattr(candidate, "target_ids", None) or ()) if t in engine.state.actors]
    return False if all(_blocked(engine, actor, row, subjects) for row in rows) else None


def unarmed_kind_bonus(ctx: Any, target: Any, effect: Any) -> int | None:
    """Owned path_passive/unarmed_kind_bonus: flat bonus to the hit's damage roll."""
    if not isinstance(effect, dict) or effect.get("attack_kind") != "unarmed" or target is None:
        return None
    bonus = 0
    stamp = f"{ctx.engine.state.round_number}:{ctx.engine.state.current_actor_id}"
    for row in (getattr(ctx.engine, "typed_passive_rows", {}) or {}).get(ctx.actor.entity_id, []):
        if row.get("block") != "path_rider" or row.get("kind") != "unarmed_kind_bonus" or not matches(target, row.get("kinds")):
            continue
        key = _ONCE + str(row["feature_id"])
        used = ctx.actor.turn_flags.get(key)
        if isinstance(used, int) and used:
            # Prior saves stored 1 without a turn identity. Conservatively
            # count the current turn as spent, then let later turns qualify.
            ctx.actor.turn_flags[key] = stamp
            continue
        if used == stamp:
            continue
        ctx.damage_cache.setdefault("_unarmed_kind_pending", []).append((target.entity_id, key, stamp))
        bonus += int(row["pb"])
    return bonus or None


def unarmed_kind_landed(ctx: Any, target: Any, kind: Any) -> None:
    for target_id, key, stamp in ctx.damage_cache.pop("_unarmed_kind_pending", []):
        if target_id == getattr(target, "entity_id", None):
            ctx.actor.turn_flags[key] = stamp


def unarmed_kind_missed(ctx: Any, target: Any) -> None:
    ctx.damage_cache.pop("_unarmed_kind_pending", None)


def _on_hit_bonus(effect: Any) -> dict[str, Any] | None:
    for row in (effect or {}).get("on_hit") or [] if isinstance(effect, dict) else []:
        if isinstance(row, dict) and row.get("type") in ("damage", "extra_damage") and isinstance(row.get("bonus_if_kind"), dict):
            return row["bonus_if_kind"]
    return None


def kind_attack_bonus(ctx: Any, target: Any, effect: Any) -> int | None:
    row = _on_hit_bonus(effect)
    if row is None or not matches(target, row.get("kinds") or []):
        return None
    key = f"{_ONCE}{row['once_per_turn']}" if row.get("once_per_turn") else None
    if key and ctx.actor.turn_flags.get(key):
        return None
    ctx.damage_cache["_creature_kind_pending"] = (target.entity_id, key or "", ctx.engine.state.event_sequence)
    return int(ctx.formula(str(row.get("formula") or "none")) + int(row.get("flat") or 0))


def kind_bonus_landed(ctx: Any, target: Any, kind: Any) -> None:
    from .history_feed import note

    pending = ctx.damage_cache.pop("_creature_kind_pending", None) if hasattr(ctx, "damage_cache") else None
    dealt = pending and any(e.sequence > pending[2] and e.event_type == 'DAMAGE_COMMITTED'
                            and e.actor_id == ctx.actor.entity_id and e.source_definition_id == ctx.source
                            and target.entity_id in e.target_ids
                            and int(e.payload.get('hp_damage', 0)) + int(e.payload.get('temporary_hp_absorbed', 0)) > 0
                            for e in ctx.engine.events)
    if dealt and pending[0] == getattr(target, "entity_id", None) and pending[1]:
        ctx.actor.turn_flags[pending[1]] = True
        note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} uses {ctx.action.display_name}'s damage bonus. It is available again at the start of their next turn.")


def kind_bonus_missed(ctx: Any, target: Any) -> None:
    if hasattr(ctx, "damage_cache"):
        ctx.damage_cache.pop("_creature_kind_pending", None)
