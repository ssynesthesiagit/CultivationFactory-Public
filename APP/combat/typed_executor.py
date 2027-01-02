"""Run typed abilities (factory_authoring.typed_mechanics) in the Gate 2 engine.

Combat must be modular so rules and abilities are easy to
change and tweak.  Abilities are data: an action whose ``resolution_kind`` is
``TYPED`` carries its typed effects in ``parameters["typed"]``; this module
walks them and hands each effect to the building block registered for its
type in ``BLOCKS``.  A new kind of effect is one new block here.  What a
condition does, how durations map and default targeting live in
``combat/rules/typed_conditions.json``, which is re-read when it changes.

``parameters["typed"]``::

    {"effects": [...], "numbers": {"pb", "save_dc", "attack_bonus", "key_mod", "cl"},
     "weapon": {"damage": {"count", "sides", "modifier"}, "damage_type"} | null,
     "duration": {...}, "area": {...} | null, "range_ft": int | null}
"""

from __future__ import annotations

from path_keys import CP_POOLS, PATHS, CORE_IDS
import collections
import copy
import itertools
import math
import re
from functools import lru_cache
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, NamedTuple

from .relation_models import is_foe, is_friend, opposed
from .effect_rows import walk_effects
from .gate2_runtime_models import ActionDefinition, ActorState, DiceSpec, LegalCandidate, ActionIntent, Position, RollRecord
from rule_files import rule_json
from .read_queries import candidate_engine, invariant_query, shared_query
from .on_hit_data import require_on_hit
from .sheet_fields import published_total
from . import damage_context, effect_cover, links, save_context, zones as areas
from .action_geometry import point, record_for
from .area_recipients import origin_shape_excludes_user, scoped_area, harmful_area_subject_allowed, harmful_effect_scope
from .creature_types import kind_subject_allowed
from .physiology import physiology_subject_allowed
from .spatial_areas import actor_in_area, actor_positions
from .roll_modifiers import eased
from .zones import wall_cells_for
from .sight_lines import answers, walled_off
from .event_filters import _in_state

RULES_PATH = Path(__file__).resolve().parent / "rules" / "typed_conditions.json"
CONDITION_PREFIX = "condition:typed."
MARK_PREFIX = CONDITION_PREFIX + "mark."
_ACTIVE_SAVES: ContextVar[tuple[tuple[int, str, str, dict | None], ...]] = ContextVar("typed_active_saves", default=())


def active_save_pending(engine: Any, source: str, subject_id: str) -> bool:
    """Whether SAVE_ROLLED belongs to an active save awaiting final resolution.

    Event consumers (relations immunity) must defer outcome-dependent effects
    to after_save_resolved. Repeated/legacy saves outside block_save retain their
    own event handling. Context-local nesting is cleared even on preview pauses.
    """
    return any(frame[:3] == (id(engine), source, subject_id) for frame in _ACTIVE_SAVES.get())


def after_save_success(ctx, effects):
    """Attach a follow-up to this save, after its success effects and half damage."""
    saves = _ACTIVE_SAVES.get()
    if saves and saves[-1][2] == ctx.target.entity_id and saves[-1][3] is not None:
        saves[-1][3]["after_success"] = ctx, effects
        return True
    return False


def _literal_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").strip().lower()).strip("_") or "mark"


def _mark_slug(name: str) -> str:
    slug = _literal_slug(name)
    return (rules().get("mark_aliases") or {}).get(slug, slug)


def _mark_lookup_slugs(name: str) -> set[str]:
    """Read equivalent spellings and one-way requirement relationships from rules.

    Queries accept every legacy alias in the requested canonical group. Special
    marks satisfy a broader requirement, but the broader mark does not satisfy
    a special one. This pure lookup never rewrites saved condition instances.
    """
    canonical = _mark_slug(name)
    accepted = {canonical, *(rules().get("mark_counts_as") or {}).get(canonical, ())}
    return accepted | {alias for alias, target in (rules().get("mark_aliases") or {}).items()
                       if target in accepted}


def mark_condition_id(name: str, owner_id: str) -> str:
    """The condition id a mark named ``name`` and placed by ``owner_id`` is stored under:
    ``condition:typed.mark.<slug>.<owner>``, reusing the engine's own condition storage
    (combat/typed_reactions.py's ``bears_mark`` and the ``if_marked``/reaction ``requires_mark``
    checks read the same id)."""
    return f"{MARK_PREFIX}{_mark_slug(name)}.{owner_id}"


def mark_requirement_ids(name: str, owner_id: str) -> set[str]:
    """Stored IDs satisfying this owner's named requirement, including legacy aliases.

    Shared by bears_mark and Miko's purification of individual mark instances.
    Read-only; relationships and spellings come exclusively from rules data.
    """
    return {f"{MARK_PREFIX}{slug}.{owner_id}" for slug in _mark_lookup_slugs(name)}


def bears_mark(actor: ActorState, owner_id: str, mark: str | None = None) -> bool:
    """Whether ``actor`` carries a mark placed by ``owner_id``: a specific named
    mark, or any mark at all when ``mark`` is None/"*" (a "marked creature" subject)."""
    if mark and mark != "*":
        wanted, pool = mark_requirement_ids(mark, owner_id), mark.lower()  # or the name of a pool its marks share
        return any(c.condition_id in wanted or c.data and c.data.get("owner") == owner_id and str(c.data.get("shared")).lower() == pool for c in actor.conditions.values())
    suffix = f".{owner_id}"
    return any(c.condition_id.startswith(MARK_PREFIX) and c.condition_id.endswith(suffix) for c in actor.conditions.values())


def is_active_typed_condition(condition: Any) -> bool:
    """Whether a stored typed condition currently grants its typed rules.

    Temporary suppression preserves condition data for later restoration but
    renames the condition under ``condition:typed.suppressed.``. Readers of
    condition benefits must ignore those stored rules until it is restored.
    """
    condition_id = str(getattr(condition, "condition_id", ""))
    return condition_id.startswith(CONDITION_PREFIX) and not condition_id.startswith(CONDITION_PREFIX + "suppressed.")


def rules() -> dict[str, Any]:
    return rule_json(RULES_PATH)


_walk_rows = effect_rows = walk_effects


def area_damage_rows(ctx: "Context", effects: list[dict[str, Any]], *, owner: ActorState | None = None):
    """Return eligible damage packets delivered to non-creature area recipients.

    Map objects have no saving throw, so a save's failed branch is their
    applicable branch. Successful creature branches and attack hit/miss
    branches are deliberately not merged into that object delivery. Keep the
    shared typed eligibility gates (menu, CL, deferred and once-use) here so
    hooks adding non-creature recipients do not invent a second interpreter.
    Damage uses the shared area recipient policy relative to the asset owner's
    team; a ``target`` child inherits its enclosing save scope. Only a save's
    failed branch is transparent. Other wrappers retain their predicates.
    """
    from .effect_eligibility import eligible
    from .area_recipients import effect_recipient_scope, harmful_area_subject_allowed
    area = (ctx.typed.get("area") or {})

    def visit(rows, inherited_scope=None):
        for row in rows or []:
            if not isinstance(row, dict) or not eligible(ctx, row):
                continue
            kind = row.get("type")
            if kind == "damage":
                # A map asset is a recipient distinct from its owner creature,
                # even when that owner is the area caster. Preserve each row's
                # scope and compare the asset owner by team.
                applies = effect_recipient_scope(row, inherited_scope)
                if applies in {"self", "attacker", "ally", "creatures_in_area", "other_creatures_in_area"}:
                    continue
                if applies not in {None, "target", "allies", "allies_in_area", "enemies_in_area", "chosen_enemies_in_area"}:
                    continue
                if owner is not None and not harmful_area_subject_allowed(
                        ctx.engine, ctx.actor, owner, area, {**row, "applies_to": applies},
                        recipient_is_creature=False):
                    continue
                yield row
            elif kind == "save":
                # An inanimate object cannot make the save; resolve its failed
                # consequence only, retaining its recipient scope for children
                # that say "target". Explicit child scopes still override it.
                scope = effect_recipient_scope(row, inherited_scope)
                yield from visit(row.get("on_fail"), scope)
            elif kind == "attack":
                # An asset is not an attack target. Area delivery must not
                # infer a hit from a creature's separate attack outcome.
                continue
            # Unknown effect wrappers may carry their own predicate. They are
            # not transparent containers, so do not erase that predicate.

    return list(visit(effects))


def cant_hear(actor: ActorState) -> bool:
    """Deafened (2024): the creature can't hear."""
    return any(row.get("cant_hear") for row in condition_rules(actor))


def _delivery_source(ctx: Any) -> str:
    """Which delivery this commit is part of, for the transient record combat/damage_context.py keeps.

    A Context's own ``typed["source"]`` is what the site that is delivering the damage opened its
    frame with -- a trap's ``trap:<zone id>``, an area's own trigger id -- so a commit naming it is
    continuing that delivery and keeps its hazard. Anything else is a different source's damage
    committed while that delivery was resolving, and is delivered as itself."""
    return str((getattr(ctx, "typed", None) or {}).get("source") or "")


@lru_cache(maxsize=None)
def _printed_rule(condition_id: str) -> dict[str, Any] | None:
    """The rule row the table holds for a condition with this id; None: this condition grants no rules now."""
    aliases = rules().get('condition_id_aliases') or {}
    if condition_id not in aliases and (not condition_id.startswith(CONDITION_PREFIX)
                                        or condition_id.startswith(CONDITION_PREFIX + "suppressed.")):
        return None
    name = aliases.get(condition_id, condition_id[len(CONDITION_PREFIX):])
    name = (rules().get('condition_aliases') or {}).get(name, name)
    return rules()["conditions"].get(name, {})


def condition_rules(actor: ActorState, *, engine: Any = None) -> list[dict[str, Any]]:
    """The rule rows of every typed condition on the actor. A condition may carry its own rule in its data (``rule``): what
    an area does to the creatures inside it (Numbing Darkness: Disadvantage on Strength, Dexterity and Constitution saving
    throws; combat/zones.py sync_inside). Optional engine context filters sight-
    qualified roll modes, and drops an ENTIRE instance (all of its rows) when a ``condition_excluded`` subscriber says
    that ability retired it; it never narrows an action or movement restriction by itself. Core Dodge and
    data aliases keep their serialized IDs. The rows are the stored ones: read them, never write to them.

    These rows describe a creature's state, not the moment its condition landed: a printed clause the effect itself
    qualified ("If the target is standing on a solid surface, it also cannot take the Dash action", Alchemy's Binding
    Dregs) is settled when that effect resolves, through the ``condition_state`` seam, so a condition that was applied
    stays applied for its own printed duration.
    """
    return [row for _condition, row in condition_rule_instances(actor, engine=engine)]


def condition_rule_instances(actor: ActorState, *, engine: Any = None) -> list[tuple[Any, dict[str, Any]]]:
    """Each active typed condition paired with the rule row it carries (``condition_rules``' rows).

    A general seam for readers that must name the condition a rule came from -- the
    character sheet's Defences card (``typed_reactions.defense_display``) lists the
    condition that grants a damage Resistance or a condition Immunity.  Same filters,
    same rows, same order as ``condition_rules``; that function keeps its bare rows,
    so no existing reader changes.
    """
    # The same held rules are read for each art, cost and recipient. Sight-qualified
    # answers still use the exact engine and positions supplied by the caller.
    if engine is None and (view := candidate_engine()) is not None:
        return invariant_query(view, ('held_rules', id(actor.conditions)),
                               lambda: _held_rules(actor, None), refs=(actor.conditions,)).copy()
    return _held_rules(actor, engine)


def _held_rules(actor, engine):
    out = []
    for c in actor.conditions.values():
        printed = _printed_rule(c.condition_id)
        if printed is None:
            continue
        data = c.data or {}
        if data.get('suppressed'):
            continue
        own = data.get("rule")
        row = {**printed, **own} if own and printed else own or printed
        if row.get('roll_modes_require_source_visible'):
            from .condition_requirements import source_visible
            if engine is None or not source_visible(engine, actor, data.get("avoid", c.source_actor_id)):
                row = {word: value for word, value in row.items() if word not in ('attacks_have', 'check_mode')}
        out.append((c, row))
    return out


from .typed_amounts import by_cl, effect_flat, formula_value, kept_hp, text_formula


def _condition_rule_amount(actor, field, numbers=None) -> int:
    """Sum one numeric rule field over the actor's active conditions.

    A condition rule is data in typed_conditions.json (or an instance's own rule), read here once for
    every roll or value that needs it -- the same shape as motion.py's speed_delta. An amount may be a
    plain number or a PB/CL/key-mod form; numbers supplies those, defaulting to the actor's PB.
    """
    supplied = numbers if numbers is not None else {"pb": int(getattr(actor, "proficiency_bonus", 0) or 0)}
    total = 0
    counted: set[str] = set()
    for condition, row in condition_rule_instances(actor):
        # A condition is a state, not a stack: two sources of the same condition (two Fencers'
        # Shadow Strike) are still one Shadow Strike, so its rule is read once (Bible 49:110,
        # "max 1 stack from this talent"). Genuinely stacking values live in the condition's own
        # level (Exhaustion), which level() below adds separately.
        # Areas are told apart by name: they all give the same condition.
        value, same = row.get(field), (condition.condition_id, (condition.data or {}).get("name"))
        if value is None or same in counted:
            continue
        counted.add(same)
        total += value if isinstance(value, int) else int(formula_value(str(value), supplied)[0] or 0)
    return total


def condition_attack_penalty(actor, numbers=None) -> int:
    """The signed amount a condition rule adds to the bearer's attack rolls (a penalty is negative)."""
    return _condition_rule_amount(actor, "attack_penalty", numbers)


def condition_check_penalty(actor, numbers=None) -> int:
    """The signed amount a condition rule adds to the bearer's ability checks (a penalty is negative)."""
    return _condition_rule_amount(actor, "check_penalty", numbers)


def condition_save_penalty(actor, numbers=None) -> int:
    """The signed amount a condition rule adds to the bearer's saving throws (a penalty is negative)."""
    return _condition_rule_amount(actor, "save_penalty", numbers)


def condition_exhaustion_level(actor) -> int:
    """Exhaustion levels a condition rule applies on top of the exhaustion condition's own saved level."""
    return _condition_rule_amount(actor, "exhaustion_level")


def static_formula(name: str | None, numbers: dict[str, Any], *,
                   attack_ability_modifier: int | None = None) -> tuple[int | None, str]:
    """Resolve actor-number formulas for execution and combat displays without events.

    Return (value, trailing printed clause), with value None when unresolved or
    contextual; execution owns trigger data, riders and unknown defaults.

    Every formula a display can answer is read from the one shared table
    (``typed_amounts.formula_value``), the same one execution uses, so the printed
    chip can never hide a bonus the engine already knows (a weapon technique's
    ``attack_ability_modifier`` printed as "1d6 + a bonus decided when it hits"
    while combat rolled it). ``attack_ability_modifier`` is the delivered weapon's own
    ability modifier, which is what execution passes; without one the printed
    key-ability fallback stands. The two formulas that depend on a roll's outcome
    stay unresolved here rather than being guessed at.
    """
    if not name or name == "none":
        return 0, ""
    if name.startswith("text:"):
        return text_formula(name[5:], numbers)
    if name.startswith(("half_trigger_damage", "trigger_damage")):
        # Part or all of the damage the triggering roll dealt: only a roll knows it.
        return None, ""
    value, _narration = formula_value(name, numbers, unknown=None,
                                      attack_ability_modifier=attack_ability_modifier)
    return value, ""


def _sound_dampening_zones(engine: Any) -> list[Any]:
    """Live zones whose typed inside rule is ``sound_dampening``.

    The rule key is the data seam (the Dampen Sound zone's inside row in
    abilities); no ability id is consulted. The zone owner must still
    own the action that made the zone, so a stray zone record cannot borrow
    another creature's dampening.
    """
    from .zones import typed_zones

    zones = []
    for zone in typed_zones(engine):
        owner = engine.state.actors.get(zone.owner_id)
        if owner is None or zone.source_definition_id not in owner.action_ids:
            continue
        if any((row.get("rule") or {}).get("sound_dampening")
               for row in zone.trigger_profile.get("inside") or []):
            zones.append(zone)
    return zones


def _sound_dampening_mode(engine: Any, subject: Any, ability: str, skill: str | None,
                          metadata: dict[str, Any]) -> str | None:
    """Check mode from a live sound-dampening zone, read from check metadata.

    Quiet movement made only of sound gains Advantage inside a dampening
    zone. A hearing-only Perception check by an observer outside the zone,
    for a sound whose source is inside it, has Disadvantage. Absent or mixed
    sensory context (sight among the senses, sight among the movement
    issues) is inert, as is every check with no dampening zone live.
    """
    if not metadata:
        return None
    from .spatial_areas import zone_contains, zone_contains_cells

    zones = _sound_dampening_zones(engine)
    if not zones:
        return None
    if metadata.get("purpose") == "quiet_movement" and metadata.get("issues") == ["sound"]:
        if any(zone_contains(engine, subject, zone) for zone in zones):
            return "ADVANTAGE"
    if str(ability or "").upper() != "WIS" or str(skill or "").casefold() != "perception" \
            or metadata.get("senses") != ["hearing"]:
        return None
    if metadata.get("observer_id") != subject.entity_id:
        return None
    source = engine.state.actors.get(metadata.get("source_actor_id"))
    point = metadata.get("source_position")
    if source is not None:
        def source_inside(zone):
            return zone_contains(engine, source, zone)
    elif isinstance(point, dict) and point.get("x") is not None and point.get("y") is not None:
        cell = [(point["x"], point["y"], point.get("z", 0))]

        def source_inside(zone):
            return zone_contains_cells(engine, cell, zone)
    else:
        return None
    if any(not zone_contains(engine, subject, zone) and source_inside(zone) for zone in zones):
        return "DISADVANTAGE"
    return None


def _sound_dampening_reduction(engine: Any, target: Any, amount: int, damage_type: str,
                               source_id: str, source_actor_id: str) -> int:
    """Thunder reduction when the whole delivery happens inside dampening.

    Source, recipient and area cells must all lie inside one live
    sound-dampening zone; a delayed field counts by its own live region,
    not its creator's body. The reduction is the zone caster's Proficiency
    Bonus, capped at the packet. Anything else reduces by 0.
    """
    if str(damage_type or "").upper() != "THUNDER" or amount <= 0:
        return 0
    zones = _sound_dampening_zones(engine)
    if not zones:
        return 0
    from .save_context import damage_geometry
    from .spatial_areas import zone_contains_cells, zone_volume_inside
    from .zones import typed_zones

    geometry = damage_geometry(engine, target.entity_id, source_id, source_actor_id)
    if geometry is None:
        return 0
    cells = geometry["source_cells"] + geometry["recipient_cells"] + geometry["area_cells"]
    source_region = next((zone for zone in typed_zones(engine)
                          if zone.zone_id == geometry.get("source_zone_id")), None)
    reductions = [int(engine.state.actors[zone.owner_id].proficiency_bonus) for zone in zones
                  if cells and all(zone_contains_cells(engine, [cell], zone) for cell in cells)
                  and (not geometry.get("source_zone_id")
                       or (source_region is not None
                           and zone_volume_inside(engine, source_region, zone)))]
    return min(amount, max(reductions)) if reductions else 0


def check_modes(actor: ActorState, ability: str, skill: str | None = None, *,
                engine: Any = None, against_creature: ActorState | None = None,
                hazards: tuple[str, ...] = (), metadata: dict[str, Any] | None = None) -> set[str]:
    """Unresolved check modes, for callers adding other independent sources.

    Callers with a known opposing creature may supply engine
    and against_creature to include source/target-qualified ability_check_mode
    hooks. hazards names the actual check's hazards, never the actor's current
    conditions. Both contexts may contribute to the same check. Omitted or
    mismatched context is inert; suppressed scoped conditions are ignored.
    """
    modes = set()
    if engine is not None and hazards:
        from .lighting import dim_sight_check  # a sight Perception check made from Dim Light

        mode = dim_sight_check(engine, actor, ability, skill, against_creature, hazards)
        if mode in ("ADVANTAGE", "DISADVANTAGE"):
            modes.add(mode)
        # A foundation vessel passive that prints checks (Moon-Mirror Soul Vessel) grants
        # Advantage on a hostile check naming one of its causes (combat/typed_reactions.py).
        if against_creature is not None:
            from . import typed_reactions

            if typed_reactions.vessel_check_advantage(engine, actor, ability, hazards, against_creature):
                modes.add("ADVANTAGE")
    rows = [(None, row) for row in condition_rules(actor)] if engine is None else condition_rule_instances(actor, engine=engine)
    for condition, row in rows:
        table = row.get("check_mode") or {}
        # A "hazards" list on the rule qualifies the whole row: its mode reaches only a
        # check that carries one of those hazards ("Stealth checks relying on sound"),
        # never an unrelated check of the same ability or skill.
        row_hazards = row.get("hazards")
        if isinstance(row_hazards, list) and row_hazards and not set(row_hazards) & set(str(hazard) for hazard in hazards):
            continue
        if row.get("vs") and (against_creature is None or against_creature.entity_id != row["vs"]):
            continue  # "Advantage on checks against it": only a check made against that creature
        for key in (ability, skill, "ALL"):  # "ALL": "Disadvantage on ability checks" names none in particular
            if key and table.get(key) in ("ADVANTAGE", "DISADVANTAGE"):
                modes.add(table[key])
    if engine is not None and (against_creature is not None or metadata):
        from .check_context import checking
        from .lighting import dim_perception_check  # the same Dim Light rule for a check naming no hazard

        with checking(engine, actor, metadata):
            mode = dim_perception_check(engine, actor, ability, skill, against_creature)
        if mode in ("ADVANTAGE", "DISADVANTAGE"):
            modes.add(mode)
        dampened = _sound_dampening_mode(engine, actor, ability, skill, metadata)
        if dampened in ("ADVANTAGE", "DISADVANTAGE"):
            modes.add(dampened)
    # Suppression renames the condition but retains its data. Read scoped modes
    # only from their active condition namespace, not a suppressed copy's rule.
    for condition in getattr(actor, "conditions", {}).values():
        if condition.condition_id != CONDITION_PREFIX + "check_against":
            continue
        scoped = ((condition.data or {}).get("rule") or {}).get("check_against") or {}
        if scoped.get("skills") and skill not in scoped["skills"]:
            continue
        if ability in scoped.get("abilities", ()) and set(hazards).intersection(scoped.get("against", ())):
            if scoped.get("mode") in ("ADVANTAGE", "DISADVANTAGE"):
                modes.add(scoped["mode"])
    return modes


def check_mode(actor: ActorState, ability: str, skill: str | None = None, *,
               engine: Any = None, against_creature: ActorState | None = None,
               hazards: tuple[str, ...] = (), metadata: dict[str, Any] | None = None) -> str:
    """Resolve all supported sources together: any Advantage and Disadvantage cancel."""
    modes = check_modes(actor, ability, skill, engine=engine,
                        against_creature=against_creature, hazards=hazards, metadata=metadata)
    return "NORMAL" if len(modes) != 1 else modes.pop()


# ------------------------------------------------------------------ context
@dataclass
class Context:
    engine: Any
    actor: ActorState
    action: ActionDefinition
    intent: ActionIntent
    typed: dict[str, Any]
    targets: list[ActorState]
    target: ActorState | None = None
    damage_cache: dict[int, tuple[int, str]] = field(default_factory=dict)
    failed_save: bool | None = None
    destination: Any = None  # the square a self-teleport was aimed at (the candidate's destination)
    origin_save: dict[str, Any] | None = None  # the save (ability, DC) selecting either outcome's effects; retained for explicit rechecks (repeat_save)
    save_geometry: dict[str, Any] | None = None  # secondary effects: origin_ids and range_ft, resolution-local only
    check_metadata: dict[str, Any] = field(default_factory=dict)  # explicit source/observer/issues for this check only
    check_ability: str = ""  # the ability a table check rolls (STR, DEX, ...); transient, read by check_bonus hooks only
    save_result: Any = None  # exact current RollRecord at save_final, including opposed saves; transient only
    save_dc: int | None = None  # actual threshold after save modifiers; transient only
    save_effect: dict[str, Any] | None = None  # exact current save packet, when provided by block_save
    save_support_sources: list[dict[str, str]] = field(default_factory=list)  # actual helpful providers for this final save only
    area_harmful_scope: str | None = None  # transient parent permission for nested save/attack payloads
    attack_result: dict[str, Any] | None = None  # transient current attack roll; never saved or shared across attacks
    attack_effect: dict[str, Any] | None = None  # actual current strike, including derived/reaction strikes
    weapon_damage_dice: bool = False  # these attack dice came from the weapon's own damage, not a row the
    # technique printed; resolution-local, set by block_attack before attack_damage hooks run, never saved
    attack_notice: Any = None  # immutable settled legacy attack metadata; never persisted
    attack_damage_context: Any = None  # explicit confirmed hit for this Context's damage only
    # this one strike's transient record (strike_record): shared with this hit's own child contexts, replaced by a
    # nested strike's own, never saved
    strike_record: dict[str, Any] | None = None
    attack_mode_consumption_pending: bool = False  # transient roll-benefit sweep phase; inherited by attached damage
    attack_sequence_id: int | None = None  # native activation-local recipient sequence; never persisted or supplied by an intent
    attack_defense_spec: Any = None  # transient declared benefits for this hit's explicitly attributed damage
    missed_target_ids: tuple[str, ...] = ()  # frozen empty-square aims, never live recipients
    hit_snapshots: dict[str, Any] = field(default_factory=dict)  # hit-time receipts, never persisted
    hop_destination: dict[str, Any] = field(default_factory=dict)  # the answer already given for each teleport hop
    # this one use of an ability represents, keyed by combat/paid_relocation.hop_key; shared by every effect row
    # that spells out the same teleport, resolution-local, never saved
    hop_completed: set[str] = field(default_factory=set)  # completed player-selected attempts, including blocks
    critical_hit: bool = False  # resolved hit only; reset per attack, including converted criticals
    effect_source: str | None = None  # attribution of a named rider; action/targeting ownership stays unchanged
    damage_label: str | None = None
    damage_packet_kind: str = "technique"  # resolution-local selection identity, never saved
    damage_source_flags: tuple[str, ...] = ()  # transient, scoped to this packet
    damage_pressure_kind: str = 'damage'  # explicit producer classification; no source-name inference
    damage_divisor: int = 1  # resolution-local delivery scaling; cached rolls retain their full value
    defer_damage_notifications: bool = False  # attached pre-primary damage is included in the enclosing attack notification; never saved
    continue_after_defeat: bool = False  # finish packets already attached to the same confirmed hit; never saved
    defeat_notification_scope: dict[str, Any] = field(default_factory=lambda: {
        "drop": set(), "own_kill": set(),
    })  # shared by nested hit contexts; bounded to one damage chain
    explicit_self_recipient: bool = False  # parent save/attack explicitly targets its user;
    # child target effects retain that printed scope. Resolution-local, never saved.
    save_area: bool = False  # scope of the actual selecting save; never written into origin_save/conditions
    save_damage_responses: dict[str, Any] = field(default_factory=dict)  # one recipient/save outcome's local response budgets
    technique_event_start: int | None = None  # event window for this typed use; never engine-global or persisted
    effect_resolution: str = "ordinary"  # ordinary action or a previously installed delayed consequence

    def with_source(self, source: str | None) -> Context:
        """Name a rider without changing damage delivery or defense typing.

        Does not replace the triggering action, its costs, numbers or targeting.
        Plug-ins with placed effects still use action.source_definition_id for
        catalog lookup. Damage retains that action ID and records this override
        in event payloads only; saves and conditions retain the rider's identity.
        """
        return replace(self, effect_source=source)

    def on_hit_context(self, target: ActorState, **changes: Any) -> Context:
        """Child for damage belonging to this hit (bonuses, Forms, Exploits).

        Carries the resolved critical through independently cached effects.
        A different catalog action owns its own display attribution; a caller
        may explicitly supply effect_source to name that action's rider.
        Ordinary saves, zones and new attacks construct their own Context.
        """
        action = changes.get("action")
        if action is not None and action.source_definition_id != self.action.source_definition_id:
            changes.setdefault("effect_source", None)
            changes.setdefault("explicit_self_recipient", False)
        child = replace(self, targets=[target], target=target, failed_save=None,
                        origin_save=None, save_area=False, save_damage_responses={}, **changes)
        if child.attack_damage_context is not None:
            # An explicitly attached bonus keeps the hit/roll identity even
            # when a different catalog action supplies its damage and label.
            child.attack_damage_context = replace(child.attack_damage_context,
                                                 source_id=child.damage_source)
        return child

    @property
    def source(self) -> str:
        return self.effect_source or self.action.source_definition_id

    @property
    def damage_source(self) -> str:
        """Catalog delivery identity for defenses; rider attribution is event-only."""
        return self.action.source_definition_id

    def damage_metadata(self) -> dict[str, str]:
        return {"display_source_id": self.effect_source} if self.effect_source else {}

    @property
    def numbers(self) -> dict[str, int]:
        return self.typed.get("numbers") or {}

    def formula(self, name: str | None) -> int:
        """Read the user's own ability modifier with self_mod_str, or the target's with target_mod_str."""
        if "+" in str(name) and formula_value(name, self.numbers, unknown=None)[0] is None:  # "held_in_kinetic_reservoir+pb": one of the amounts below and more
            return sum(map(self.formula, name.split("+")))
        if str(name).startswith("walked_since_"):
            from .event_filters import walked_ft
            return walked_ft(self.engine, self.actor, name.removeprefix("walked_since_"))
        if str(name).startswith("straight_fives_"):  # "straight_fives_16": a die for every 5 feet of its run-up this turn, at most 16
            from .event_filters import straight_ft
            return min(int(name[15:]), straight_ft(self.engine, self.actor) // 5)
        if str(name).startswith("points_"):  # "points_6_corruption": the points the user holds in this pool, at most 6
            from .d20_rewrite import pool_id
            _word, most, pool = name.split("_", 2)
            return min(int(most), self.actor.resources.get(pool_id(self.actor, pool) or "", 0))
        if name == "prevented_damage":
            return self.typed.get("triggering_attack_spec", {}).get("prevented", 0)
        if name == "feet_left":  # the movement the user has left this turn
            return self.actor.movement_remaining_ft
        if name == "last_dealt":  # the damage the user dealt last (its types: ``types_from`` "last")
            return last_dealt(self.engine, self.actor)
        if name == "redirected_damage":
            return self.damage_cache["redirected_damage"]
        if name == "rounds_standing":  # how long ago the area at work was made, or a trap that stays armed last went off
            zone = self.damage_cache["_delayed_zone"]
            return self.engine.state.round_number - zone.trigger_profile.get("went_off_round", zone.created_round)
        if name == "mount_str":  # "+ mount STR"
            from .mounts import mount_of
            mount = mount_of(self.engine, self.actor)
            return ability_modifier(mount, "STR", engine=self.engine) if mount else 0
        if name == "tens_ridden":  # every 10 feet its mount has carried it this turn
            from .mounts import _mount_movement_spent, mount_of
            mount = mount_of(self.engine, self.actor)
            return _mount_movement_spent(self.actor, mount) // 10 if mount else 0
        if name == "newest_concentration":  # which copy it is, for a state to note
            return self.actor.concentration.started_sequence if self.actor.concentration else 0
        if name == "held_harm":  # all the damage a Guardian has stored
            from .deferred_damage import capacity, held

            return held(self.actor, capacity(self.engine, self.actor)[0])
        if name == "last_check":  # what this ability's own check just came to
            return next(event.payload["actor"]["total"] for event in reversed(self.engine.events)
                        if event.event_type == "CHECK_ROLLED" and event.source_definition_id == self.source)
        if name == "excess":  # what the user's own reduction of the damage had left over
            return self.engine._typed_excess
        if name in ("fallen_d20", "opposite_d20", "opposite_replacement"):  # what the last d20 showed before anything replaced it, or 21 minus that
            told = next(event for event in reversed(self.engine.events) if event.event_type in ("D20_REWRITTEN", "ATTACK_ROLLED", "SAVE_ROLLED"))
            if name == "opposite_replacement":
                return 21 - (told.payload["result"]["total"] - told.payload["result"]["modifier"])
            fallen = (told.payload.get("original") or told.payload)["natural_result"]
            return fallen if name == "fallen_d20" else 21 - fallen
        if name == "bodies_each":  # a swarm divided among everybody picked
            from .many_bodies import alive
            return alive(self.actor) // self.damage_cache["_picked"]
        if name == "initiative_d20":  # what the actor's Initiative die showed
            return next(roll.natural_result for roll in reversed(self.engine.rolls)
                        if roll.actor_id == self.actor.entity_id and roll.reason.startswith("INITIATIVE"))
        if name == "half_rolled":
            return self.damage_cache.get("shared_roll", 0) // 2
        if name == "half_dealt":  # half of what the attack in flight has dealt this creature
            from .gate2_engine import dealt_since

            return dealt_since(self.engine, self.actor, self.target, "ATTACK_ROLLED", self.actor) // 2
        if str(name).startswith("ceil_half_held_in_"):
            return (self.formula(str(name)[10:]) + 1) // 2
        if str(name).startswith(("half_held_in_", "half_marks_within_")):
            return self.formula(str(name)[5:]) // 2
        if str(name).startswith("marks_within_"):  # "marks_within_120_thunder seal": all the user's marks of that name so near
            from .mark_limits import _bearers
            feet, _, mark = str(name).removeprefix("marks_within_").partition("_")
            return sum(number for _, number in _bearers(self.engine, self.actor, {"mark": mark, "within_ft": int(feet)}))
        if str(name).startswith("held_there_"):  # what a state of the creature it happened to stores
            return held_in(self.engine, self.engine._event_told["subject"], name.replace("there", "in"))
        if str(name).startswith(("held_in_", "hp_of_")):
            if name in self.damage_cache:
                return self.damage_cache[name]
            return held_in(self.engine, self.actor, name)
        if str(name).startswith(("target_mod_", "self_mod_")):
            from .prefight import numbers
            who, _, ability = name.partition("_mod_")
            actor = self.actor if who == "self" else self.target
            return numbers(self.engine, actor)["key_mod"] if ability == "key" else ability_modifier(actor, ability.upper(), engine=self.engine)
        value, notice = formula_value(name, self.numbers,
            trigger_damage=getattr(self.engine, '_typed_trigger_damage', 0),
            attack_ability_modifier=(self.typed.get('weapon') or {}).get('ability_modifier'))
        if notice:
            self.rider(notice)
            if notice.startswith('Formula not typed:'):
                value = int(rules()['defaults'].get('unknown_formula_value', 0))
        return value

    def dice(self, spec: dict[str, Any] | None, *, flat: int = 0, formula: str | None = None) -> "DiceSpec | FlatAmount":
        from .typed_amounts import dice_terms
        count, sides, modifier = dice_terms(spec, flat=flat, formula=formula, resolve=self.formula)
        if any(rule.get("highest_dice") for rule in condition_rules(self.actor)):
            count, modifier = 0, modifier + count * sides
        if count < 1 or sides < 2:
            return FlatAmount(modifier)
        return DiceSpec(count=count, sides=sides, modifier=modifier)

    def expires_on(self) -> str | None:
        duration = self.typed.get("duration") or {}
        if duration.get("concentration"):
            return "CONCENTRATION_END"
        return duration_expiry(self.engine, duration, source=self.actor, holder=self.target)

    def found_nothing(self, effect: dict[str, Any], text: str) -> None:
        """Said only when this effect is all its ability does; a gift beside the rest may find nothing."""
        if self.typed.get("effects") == [effect]:
            self.rider(text)

    def rider(self, text: str) -> None:
        """One line for the fight's log: what just happened, in words a player reads."""
        self.engine._append_event("GM_RIDER", self.source, actor_id=self.actor.entity_id,
                                  target_ids=tuple(t.entity_id for t in self.targets), payload={"rider": text})




@dataclass(frozen=True)
class FlatAmount:
    """A fixed amount with no dice; rolls to its modifier."""

    modifier: int
    count: int = 0
    sides: int = 0


def _more_dice(ctx: Context, effect: dict[str, Any]) -> int:
    """{"more_dice": {"formula": "rounds_standing", "most": "pb"}}: so many more of the row's own dice."""
    more = effect.get("more_dice")
    return min(ctx.formula(more["most"]) if isinstance(more["most"], str) else more["most"], ctx.formula(more["formula"])) if more else 0


def _effect_dice(ctx: Context, effect: dict[str, Any]) -> dict[str, Any] | None:
    from .typed_amounts import effect_dice
    dice = effect_dice(effect, ctx.numbers)
    if more := _more_dice(ctx, effect):
        dice = {**dice, "count": dice["count"] + more}
    if dice and dice.get("count") and (rule := effect.get("dice_for_kind")):
        from .creature_types import matches
        fits = (not ctx.target or matches(ctx.target, rule["kinds"])) and not matches(ctx.target, rule.get("except", []))
        if fits and rule.get("sides"):
            return {**dice, "sides": rule["sides"]}
        delta = rule.get("add" if fits else "otherwise", 0)
        return {**dice, "count": max(1, dice["count"] + delta)}
    return dice


def _better_roll(ctx, dice, roll):
    better = roll.reason.startswith("DAMAGE") and any(rule.get("roll_twice") and rule["source_kind"] in ctx.action.parameters
                                                        for rule in condition_rules(ctx.actor))
    if not better and not any(p["type"] == "roll_twice" for p in ctx.action.parameters.get("parts", ())):
        return roll
    other = ctx.engine.roller.roll(dice, actor_id=ctx.actor.entity_id, reason=roll.reason, critical=len(roll.dice) > dice.count)
    ctx.engine._record_roll(other)
    return max(roll, other, key=lambda result: result.total)


def _roll(ctx: Context, dice: "DiceSpec | FlatAmount", reason: str, *, critical: bool = False, damage_label: str | None = None,
          preserve_sign: bool = False) -> int:
    """Record a roll; an optional effect-owned label identifies separate damage in history.

    The label is event metadata only and never changes dice, costs or damage delivery.
    """
    if dice.count <= 0 or dice.sides <= 0:
        return int(dice.modifier) if preserve_sign else max(0, dice.modifier)
    roll = ctx.engine.roller.roll(dice, actor_id=ctx.actor.entity_id, reason=f"{reason}:{ctx.damage_source}", critical=critical)
    ctx.engine._record_roll(roll)
    if reason in ("DAMAGE", "HEALING"):
        roll = _better_roll(ctx, dice, roll)
    if reason == "DAMAGE" or 1 in roll.dice:
        roll = _low_dice_again(ctx, dice, roll, reason)
    from .technique_interception import damage_amount
    again = _reroll_low(ctx, roll, dice.sides) if reason == "DAMAGE" else 0
    amount = damage_amount(ctx.engine, ctx.actor.entity_id, ctx.source, roll.roll_id, roll.total) if reason in ('DAMAGE', 'HEALING') else roll.total
    if reason in ("DAMAGE", "HEALING"):
        again += _maximums_add(ctx, roll.dice, dice.sides, reason)
    amount = max(0, amount + again)
    if reason in ('DAMAGE', 'HEALING') and any(rule.get("halved_rolls") for rule in condition_rules(ctx.actor)):
        amount //= 2  # its damage and healing arrive halved
    ctx.engine._append_event("DAMAGE_ROLLED", ctx.damage_source, actor_id=ctx.actor.entity_id,
                             target_ids=tuple(t.entity_id for t in ctx.targets),
                             payload={**roll.model_dump(mode="json"), **ctx.damage_metadata(), **({"critical": True} if critical else {}),
                                      **({"damage_label": damage_label} if damage_label else {}),
                                      **({"adjusted_total": amount} if amount != roll.total else {})})
    return amount


def _maximums_add(ctx: Context, shown: Any, sides: int, reason: str = "DAMAGE") -> int:
    """Rule word ``maximums_add`` {"dice": 2, "one_burns": "FIRE"}: each of the roller's damage and healing dice that shows its highest
    number adds that many of its kind, which do the same; every added die that shows a 1 costs the roller 1d6 of that damage."""
    engine, actor = ctx.engine, ctx.actor
    rule = next((rule["maximums_add"] for rule in condition_rules(actor) if rule.get("maximums_add")), None)
    if rule is None or sides <= rule["dice"]:
        return 0
    total = ones = 0
    while tops := list(shown).count(sides):
        more = engine.roller.roll(DiceSpec(count=tops * rule["dice"], sides=sides), actor_id=actor.entity_id, reason=f"{reason}_MORE:{ctx.damage_source}")
        engine._record_roll(more)
        shown, total, ones = more.dice, total + more.total, ones + more.dice.count(1)
    if ones:
        burn = engine.roller.roll(DiceSpec(count=ones, sides=6), actor_id=actor.entity_id, reason=f"DAMAGE:{ctx.damage_source}")
        engine._record_roll(burn)
        engine._commit_damage(actor, burn.total, rule["one_burns"], ctx.damage_source, actor.entity_id, ctx.intent, reaction_depth=1)
    return total


def _low_dice_again(ctx: Context, dice: DiceSpec, roll: RollRecord, reason="DAMAGE") -> RollRecord:
    """Rule word ``reroll_damage`` {"most": "pb"}: once per turn the holder rolls that many dice of a Qi technique's damage again,
    the lowest ones that fell below the average, and keeps the new results."""
    from . import damage_roll_replacements
    from .activation_settlement import profile

    if reason == "HEALING" and ctx.typed.get("reroll_ones"):
        ones = [i for i, value in enumerate(roll.dice) if value == 1]
        again = ctx.engine.roller.roll(DiceSpec(count=len(ones), sides=dice.sides), actor_id=ctx.actor.entity_id, reason=f"HEALING_AGAIN:{ctx.damage_source}")
        ctx.engine._record_roll(again)
        if ctx.typed.get("rolling_hit_die"):
            ctx.damage_cache["rerolled_hit_dice"] = len(ones)
        return damage_roll_replacements.apply(roll, damage_roll_replacements.DieReplacement(dict(zip(ones, again.dice))))

    rule = next((rule["reroll_damage"] for rule in condition_rules(ctx.actor) if rule.get("reroll_damage")), None)
    flag = "typed_once_turn:reroll_damage"
    medicine = 1 in roll.dice and any(ctx.typed.get("source") in r.get("medicine_reroll", ()) for r in condition_rules(ctx.actor))
    if medicine:
        rule, flag = {"most": "1"}, "once_per_round:scene.medicine_reroll"
    elif reason != "DAMAGE" or rule is None or not profile(ctx.engine, ctx.actor, ctx.action)["qi_powered"]:
        return roll
    if ctx.actor.turn_flags.get(flag):
        return roll
    low = sorted((value, index) for index, value in enumerate(roll.dice) if value * 2 < dice.sides + 1)[:ctx.formula(rule["most"])]
    if not low:
        return roll
    ctx.actor.turn_flags[flag] = True
    again = ctx.engine.roller.roll(DiceSpec(count=len(low), sides=dice.sides), actor_id=ctx.actor.entity_id, reason=f"DAMAGE_AGAIN:{ctx.damage_source}")
    ctx.engine._record_roll(again)
    return damage_roll_replacements.apply(roll, damage_roll_replacements.DieReplacement({index: value for (_, index), value in zip(low, again.dice)}))


_NEVER_TURNED = ("FORCE", "VOID", "UNTYPED")


def _turned(ctx: Context, kind: str, targets: list[ActorState]) -> str:
    """Rule word ``damage_turned``: a Qi technique's own damage (never a weapon's) is dealt as another type. {"into": [...],
    "from": only these types (without it any but Force, Void and none), "first": it turns one damage roll and is over}. Without
    "first" the user may also keep the printed type: the one that lands hardest is taken."""
    from .activation_settlement import profile

    for condition, rule in condition_rule_instances(ctx.actor):
        turn = rule.get("damage_turned")
        if not turn or (kind not in turn["from"] if turn.get("from") else kind in _NEVER_TURNED) \
                or not profile(ctx.engine, ctx.actor, ctx.action)["qi_powered"]:
            continue
        if turn.get("first"):
            ctx.engine._remove_condition_instance(ctx.actor, condition.instance_id, ctx.source, expected=condition)
            kind = choose_damage_type(ctx, list(turn["into"]), targets).upper()
        else:
            kind = choose_damage_type(ctx, [kind, *turn["into"]], targets)
    return kind


def damage_reroll(ctx: Context, effect: dict[str, Any]) -> None:
    """This many low dice of the next damage roll of this activation are rolled again ("pb"), the new number standing; ``add_key``
    adds the key ability modifier (``twice_if``: twice while the roller is in that condition). As a condition's rule of this name it waits
    for a weapon's damage roll, is then spent, and reads the numbers of whoever put it there."""
    ctx.damage_cache["damage_reroll"] = {**effect, "dice": effect.get("dice", 1) if str(effect.get("dice", 1)).isdigit() else ctx.formula(effect["dice"])}


def _reroll_ones(ctx: Context, roll: Any, sides: int) -> int:
    """A weapon whose material rolls its own dice showing 1 again (``reroll_ones``) and keeps the new result; under the rule
    ``highest_dice`` every die of it shows its highest number."""
    if ctx.weapon_damage_dice and any(rule.get("highest_dice") for rule in condition_rules(ctx.actor)):
        return len(roll.dice) * sides - sum(roll.dice)
    ones = list(roll.dice).count(1) if (ctx.typed.get("weapon") or {}).get("reroll_ones") and ctx.weapon_damage_dice else 0
    if not ones:
        return 0
    again = ctx.engine.roller.roll(DiceSpec(count=ones, sides=sides), actor_id=ctx.actor.entity_id, reason=f"DAMAGE_AGAIN:{ctx.damage_source}")
    ctx.engine._record_roll(again)
    return again.total - ones


def _reroll_low(ctx: Context, roll: Any, sides: int) -> int:
    from .condition_requirements import remove_instance
    from .source_expressions import numbers_of

    held, rule = None, ctx.damage_cache.get("damage_reroll")
    if rule is None and ctx.typed.get("weapon"):
        held, rule = next(((held, row["damage_reroll"]) for held, row in condition_rule_instances(ctx.actor, engine=ctx.engine) if row.get("damage_reroll")), (None, None))
    if rule is None:
        return 0
    numbers = numbers_of(ctx.engine, ctx.engine.state.actors[held.source_actor_id]) if held is not None else ctx.numbers
    more = int(numbers["key_mod"]) if rule.get("add_key") else 0
    if rule.get("twice_if") and any(one.condition_id == CONDITION_PREFIX + rule["twice_if"] for one in ctx.actor.conditions.values()):
        more *= 2
    low = sorted(value for value in roll.dice if value * 2 <= sides)[:int(numbers["pb"] if rule.get("dice") == "pb" else rule.get("dice") or 0)]
    if not low and not more:
        return 0
    ctx.damage_cache.pop("damage_reroll", None)
    if held is not None:
        remove_instance(ctx.engine, ctx.actor, held.instance_id, "SPENT")
    from .zones import note

    if not low:
        note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} adds {more} damage.")
        return more
    fresh = ctx.engine.roller.roll(DiceSpec(count=len(low), sides=sides, modifier=0), actor_id=ctx.actor.entity_id, reason=f"DAMAGE_REROLL:{ctx.damage_source}")
    ctx.engine._record_roll(fresh)
    note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} rolls {', '.join(map(str, low))} again: {', '.join(map(str, fresh.dice))}{f' and adds {more}' if more else ''}.")
    return fresh.total - sum(low) + more


# What a row may do to another creature and never to its own user: a "target" row of these kinds
# stays unresolved when nobody was aimed at, rather than landing on the caster (effect_subjects).
_NEVER_ON_THE_CASTER = frozenset({"save", "attack", "damage", "extra_damage", "half_damage", "condition", "forced_movement",
                                  "reaction_denied", "healing_reduction", "spend_resource", "mark"})


def _aimed_at_itself(ctx: Context, effect: dict[str, Any]) -> bool:
    """A single-target benefit cast on its own user.  ``resolve_typed`` leaves ``targets`` empty when the
    target is the actor, so a "the target gains ..." row would find nobody (Coagulate cast
    on itself granted no Temporary HP).  Only a self or ally-or-self ability, never an area, and never a
    row that harms its subject."""
    if ctx.targets or ctx.target is not None or effect.get("harmful") or (effect.get("type") in _NEVER_ON_THE_CASTER and not effect.get("once_per_creature")):
        return False
    return str(ctx.action.target_kind).endswith("SELF") and not (ctx.typed.get("area") or {}).get("size_ft")


def _scoped_area(engine: Any, area: dict[str, Any], effects: Any, typed: dict[str, Any]) -> dict[str, Any]:
    """Compute the joint roster once for every placement in a candidate pass."""
    return shared_query(engine, ("scoped_area", id(area), id(effects), id(typed)),
                        lambda: scoped_area(area, effects), refs=(area, effects, typed))


def _declared_subjects(ctx: Context, effect: dict[str, Any], *, harmful: bool) -> list[ActorState]:
    applies = effect.get("applies_to")
    if applies in {"self"}:
        return [ctx.actor]
    if applies == "event_subject":
        return [ctx.engine._event_told["subject"]]
    if applies == "event_actor":
        return [ctx.engine._event_told["actor"]]
    if applies == "paying_bearer":
        return [ctx.engine.state.actors[ctx.damage_cache["paid_by"]]]
    if applies == "summons":  # all living creatures from the named groups
        from .summons import owned_by
        return [who for group in effect["groups"] for who in owned_by(ctx.engine, ctx.actor.entity_id, group)
                if who.active and who.current_hp > 0]
    if applies == "owner":  # a creature's ability on whoever summoned it, or a bearer's button on whoever gave it
        return [ctx.engine.state.actors[ctx.typed.get("giver") or ctx.actor.summon["owner"]]]
    if applies == "collided_creature" or (applies == "both" and "_collision_creature_id" in ctx.typed):
        # A forced-movement collision's second creature (typed_executor._on_collision): the one the push hit.
        hit = ctx.engine.state.actors.get(ctx.typed.get("_collision_creature_id") or "")
        if applies == "collided_creature":
            return [hit] if hit is not None and hit.active else []
        found = [ctx.target] if ctx.target is not None else []
        return found + [hit] if hit is not None and hit.active and hit not in found else found
    if applies == "ally" and ctx.typed.get("protects") in ctx.engine.state.actors:
        return [ctx.engine.state.actors[ctx.typed["protects"]]]  # a bystander's reaction shields this ally (typed_reactions._run_generic_effects)
    if applies == "attacker" and "triggering_source_id" in ctx.typed:
        source = ctx.engine.state.actors.get(ctx.typed["triggering_source_id"])
        return [source] if source is not None else []
    if applies == "commander":  # who commands the creature this answers, not that creature
        from .event_filters import commander
        master = commander(ctx.engine, ctx.target)
        return [master] if master is not None else []
    if applies in {"target", "enemies_in_area", "chosen_enemies_in_area", "other_creatures_in_area", "creatures_in_area", "allies_in_area", "allies", "attacker"} or harmful:
        found = [ctx.target] if ctx.target is not None else list(ctx.targets)
        area = ctx.typed.get("area") or {}
        if harmful:
            found = [subject for subject in found
                     if harmful_area_subject_allowed(ctx.engine, ctx.actor, subject, area, effect,
                         explicit_self=getattr(ctx, "explicit_self_recipient", False),
                         inherited=getattr(ctx, "area_harmful_scope", None))]
        if effect.get("exclude_self") or applies == "other_creatures_in_area":
            found = [subject for subject in found if subject.entity_id != ctx.actor.entity_id]
        if applies in {"enemies_in_area", "chosen_enemies_in_area"}:
            return [subject for subject in found if is_foe(ctx.engine, ctx.actor, subject)]
        if applies in {"allies_in_area", "allies"}:
            return [subject for subject in found if is_friend(ctx.engine, ctx.actor, subject)]
        if not found and applies == "target" and not harmful and _aimed_at_itself(ctx, effect):
            return [ctx.actor]
        return found
    if applies == "protected":  # the creature this Reaction protects, else its user
        return [ctx.engine.state.actors[ctx.typed.get("protects") or ctx.actor.entity_id]]
    if applies == "ally":
        if ctx.target is not None and ctx.target.team_id == ctx.actor.team_id and \
                (ctx.target is not ctx.actor or str(ctx.action.target_kind).endswith("ALLY_OR_SELF")):
            return [ctx.target]  # the ally (or, for an ally-or-self ability, the user) it was aimed at
        if str(ctx.action.target_kind).endswith("ALLY_OR_SELF") and ctx.target is None and not ctx.targets \
                and not (ctx.typed.get("area") or {}).get("size_ft"):
            return [ctx.actor]  # an ally-or-self ability aimed at its user (Kindle the Rising on yourself)
        return _allies_near(ctx, effect)
    return [ctx.actor]


def _movement_requirement(ctx: Context, effect: dict[str, Any], subject: ActorState) -> bool | None:
    """Whether ``subject`` moved at least ``effect``'s ``if_moved_ft`` this turn (Turn the Foot's Prone clause).

    Called by ``_subject_refused`` alongside the creature-kind, physiology and absence checks. None means the
    row prints no movement requirement, so every other ability is unaffected. A refused subject gets one table
    note naming what was required, unless the engine is listing legal choices (then a fight event would stale
    every offered button).
    """
    needed = effect.get("if_moved_ft")
    if needed is None:
        return None
    from .hold_position import moved_ft

    moved = moved_ft(ctx.engine, subject)
    if moved >= int(needed):
        return None
    from .control_flow import while_listing

    if not while_listing():
        note(ctx.engine, ctx.source, ctx.actor,
             f"{subject.display_name} moved {moved} feet; {needed} feet are required.", (subject,))
    return False


def _subject_refused(ctx: Context, effect: dict[str, Any], subject: ActorState) -> bool:
    """Whether a printed creature-kind limit, a physiology limit, a spatial absence or a movement
    requirement keeps ``subject`` from receiving ``effect`` (combat/creature_types, physiology,
    spatial_absence, _movement_requirement). Every check runs: the physiology and movement ones note the
    creature they refuse."""
    from . import divisions
    absence_allowed = subjects

    answers = (divisions.refused(ctx, effect, subject), kind_subject_allowed(ctx, effect, subject), physiology_subject_allowed(ctx, effect, subject),
               absence_allowed(ctx, effect, subject), _movement_requirement(ctx, effect, subject))
    return any(answer is False for answer in answers)


def _effect_refused(ctx: Context, effect: dict[str, Any]) -> bool:
    """Whether a rule stops ``effect`` before it resolves: an unpaid projectile (combat/equipment_properties), a printed
    creature-kind limit (creature_types), a denied effect type (effect_denial), a suppressed item property
    (item_cultivation), suppressed regeneration (regeneration), a roll modifier already folded into this roll
    (roll_modifiers) or a self HP state the user lacks (self_hp_state). Every check runs."""
    from .equipment_properties import paid_projectile_effect
    from .creature_types import kind_effect_allowed
    from .effect_eligibility import effect_allowed as type_allowed
    from .item_uses import property_effect_allowed
    from .roll_modifiers import suppress_folded_sibling
    from .effect_eligibility import self_hp_state_effect_allowed as self_state_allowed

    answers = (paid_projectile_effect(ctx, effect), kind_effect_allowed(ctx, effect), type_allowed(ctx, effect),
               property_effect_allowed(ctx, effect), regeneration_refused(ctx, effect),
               suppress_folded_sibling(ctx, effect), self_state_allowed(ctx, effect))
    return any(answer is False for answer in answers)


HINDRANCES = frozenset({"condition", "ongoing", "mark", "disadvantage", "reaction_denied", "speed", "vulnerability", "healing_reduction", "roll_modifier"})


def help_barred(engine: Any, helper: ActorState, who: ActorState) -> bool:
    """"Its allies cannot buff, heal or aid it"; a mark's name: only those who bear that mark cannot."""
    if who is helper or who.team_id != helper.team_id or not who.conditions:
        return False
    bars = [rule["no_ally_help"] for rule in condition_rules(who) if rule.get("no_ally_help")]
    return any(bar is True or any(bears_mark(helper, maker, bar) for maker in engine.state.actors) for bar in bars)


def effect_subjects(ctx: Context, effect: dict[str, Any], *, harmful: bool) -> list[ActorState]:
    """Who this effect is for. `applies_to` scopes this effect alone, `exclude_self` keeps "other creatures"; somebody
    `_subject_refused` names is left out. A harmful effect without a target has nobody."""
    subjects = [subject for subject in _declared_subjects(ctx, effect, harmful=harmful)
                if not _subject_refused(ctx, effect, subject)]
    if harmful:
        from .living_sources import harmless
        subjects = [who for who in subjects if not harmless(ctx.engine, ctx.actor, ctx.source, who)]
    if harmful and effect.get("type") in HINDRANCES:  # the act that caused it was swallowed whole
        subjects = [who for who in subjects if not who.conditions or not any(rule.get("unhindered") for rule in condition_rules(who))]
    if harmful:  # Total Cover on every side (a cocoon): nothing from outside reaches it, only its shell
        subjects = [who for who in subjects if who is ctx.actor or not who.conditions or effect_cover.granted(ctx.engine, ctx.actor.entity_id, who) < effect_cover.TOTAL]
    if not harmful:
        subjects = [who for who in subjects if not help_barred(ctx.engine, ctx.actor, who)]
    # The one target selector (combat/target_selection.py): a row's printed
    # filter or count is typed data on the effect itself, never a per-ability
    # effect. Absent target_select, the declared roster above is returned as is.
    if "target_select" in effect:
        from .target_selection import select_targets
        subjects = select_targets(ctx, effect["target_select"], subjects)
    return subjects


def default_subjects(ctx: Context, effect: dict[str, Any]) -> list[ActorState]:
    """Declared subjects of ``effect`` that no creature-kind, physiology or absence rule refuses (_subject_refused).

    Public name for plug-ins that pick an effect's default recipients.
    """
    return effect_subjects(ctx, effect, harmful=False)


def simultaneous(ctx: Context, subjects: list[ActorState]):
    """Resolve one effect for several recipients as a single simultaneous batch.

    Area saves and area damage apply to every recipient at once. While a batch
    of two or more recipients resolves, the engine's victory_deferred hold keeps
    an early defeat (including the user caught in its own area under
    friendly fire) from ending combat before the remaining
    recipients resolve; the ordinary victory check then runs once, so a batch
    that defeats both sides is a simultaneous draw. One recipient keeps the
    immediate check. No saved state.
    """
    from contextlib import nullcontext
    if len(subjects) > 1:
        from .dao_image import priority
        priority(ctx.engine, subjects)
    hold = getattr(ctx.engine, "victory_deferred", None)
    return hold() if hold is not None and len(subjects) > 1 else nullcontext()


def activation_hold(engine: Any, typed: dict[str, Any]):
    """Hold victory until one whole activation has resolved, when its typed row opts in.

    ``hold_victory_until_resolved`` keeps a defeat from ending combat before the
    activation's remaining printed effects (payment, object and zone clauses)
    run. Opt-in, so no other action's resolution changes. No saved state.
    """
    from contextlib import nullcontext
    hold = getattr(engine, "victory_deferred", None)
    return hold() if hold is not None and typed.get("hold_victory_until_resolved") else nullcontext()


def save_subjects(ctx: Context, effect: dict[str, Any]) -> list[ActorState]:
    """Pure save recipients shared by execution and area-risk previews."""
    subjects = effect_subjects(ctx, effect, harmful=True)
    if state := effect.get("requires_state"):
        subjects = [one for one in subjects if in_state_now(ctx, one, state)]
    return subjects


# ---- How long an effect lasts ----------------------------------------------------------------------
# An effect can carry its own duration -- a "duration" ("until_start_of_next_turn", "until_end_of_next_turn", "instant", ...)
# and the printed words ("until the end of its next turn") -- and it was ignored: only effect["expires_on"] and the whole
# ability's duration were read. A Reaction's "cannot take Reactions until the end of its next turn" ended with the turn it was
# used in; its "Speed reduced by 10 feet until the start of its next turn" never ended (a Reaction carries no ability duration).

_APOS = "(?:'|’)s"
_WHOSE = rf"(?P<who>your|its|their|his|her|the \w+{_APOS}|that \w+{_APOS})"
_LEAD = r"(?:until|before|expires at|ends at)"
_TURN_PHRASES = (
    ("end", re.compile(rf"\b{_LEAD} the end of {_WHOSE} (?:next|following) turn\b", re.I)),
    ("start", re.compile(rf"\b{_LEAD} (?:the start of )?{_WHOSE} (?:next|following) turn\b", re.I)),
    ("over", re.compile(r"\b(?:(?:until|before) the end of (?:the current|this|that|the|your|its|their)|(?:for )?the rest of (?:the|this|that)"
                        r"(?: current)?) turn\b", re.I)),
)
_ACTION = object()  # effect_expiry's fallback: the ability's own duration


def _turn_phrases(effect: dict[str, Any]) -> list[tuple[int, str, str]]:
    """Every turn lifetime the effect's own words name, as (where it starts, edge, whose), in the order they are written.
    Edge "start", "end" or "over" ("until the end of the turn"); whose "your" or another owner word ("its", "the target's")."""
    for field_name in ("evidence", "on"):
        text = re.sub(r"\s+", " ", str(effect.get(field_name) or ""))
        found = [(match.start(), edge, (match.groupdict().get("who") or "").lower())
                 for edge, pattern in _TURN_PHRASES for match in pattern.finditer(text)]
        if found:
            return sorted(found)
    return []


def _turn_phrase(effect: dict[str, Any]) -> tuple[str, str] | None:
    """(edge, whose) of the first "until the start / end of <whose> next turn" in the effect's own words: edge "start", "end" or
    "over" ("until the end of the turn"); whose "your" or another owner word ("its", "the target's"). None when it names none."""
    found = _turn_phrases(effect)
    return (found[0][1], found[0][2]) if found else None


def _bounded_to_this_turn(effect: dict[str, Any]) -> bool:
    """Whether the effect's own words bound it to the turn it happens in ("for the rest of the turn", "until the end of the
    current turn"): a shorter statement than any counted or Concentrating lifetime, so it is read even under one."""
    phrase = _turn_phrase(effect)
    return phrase is not None and phrase[0] == "over"


# One effect's own words can describe more than one effect at once, so a turn phrase in them is not necessarily this effect's.
# These read that shape: _STATEMENT_SPLIT separates the sentences (or "; " clauses) of a quote, _A_CLAUSE_PAIR is the boundary
# between two clauses however it is punctuated (", and" or an " and " with no comma), _A_COUNTED_LIFETIME is a length stated in
# the same words, and _adds_a_second_effect says whether a later sentence, or a clause joined to this one, says that
# something else happens besides this effect.
_STATEMENT_SPLIT = re.compile(r"[.;]\s+")
_A_CLAUSE_PAIR = re.compile(r"(?:,\s*|\s+)(?:and|then|but|while)\s+", re.I)
_SPELLED_OUT_NUMBER = (r"\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|twenty"
                       r"|a few|an?|another|several")
_A_COUNTED_LIFETIME = re.compile(rf"\b(?:{_SPELLED_OUT_NUMBER})\s+(?:full\s+|extra\s+)?(?:rounds?|minutes?|hours?|days?)\b"
                                 rf"|\bfor the next (?:round|minute|hour)\b", re.I)

# Words added after the lifetime are a *limit* on the effect already stated, not a further effect, when their predicate states
# a floor or a ceiling ("This cannot reduce Speed below 0.", "... but cannot be reduced below 0", "at least 0 feet"). A floor
# or a ceiling is a bound on a number, so it is the only thing a limit needs to be one: read in either order, a bound before
# the predicate ("below 0 feet") or after it ("cannot reduce Speed below 0"). A predicate that asserts a state before it
# limits something is a new statement about the creature ("It is also Poisoned.", "its Speed is reduced", "gains
# Disadvantage on saves"), and a name written with a capital in the middle of a sentence is one ("Poisoned", "Disadvantage on
# saves"). Nothing here knows an ability, an effect type or a stat -- only what a floor and a ceiling are made of, and that
# one penalty with a floor is still one penalty.
_A_BOUND = re.compile(r"\b(?:below|above|under|minimum|maximum|no\s+more\s+than|no\s+less\s+than|at\s+least|at\s+most"
                      r"|instead\s+of|rather\s+than|only\s+to|down\s+to|up\s+to)\b", re.I)
# The negations a clause can state: "cannot", "is not", "no longer". A negation is not a limit by itself -- one that stops
# the creature doing something instead is a further effect, quoted beside this one: "Speed is reduced by 10 feet for the
# rest of the turn and it cannot take Reactions." carries two effects, so the row's own counted clock must stand.
# What it limits is decided by _names_the_effect_this_speaks_of.
_A_KEEPS = re.compile(r"\b(?:cannot|can\s+not|can't|may\s+not|is\s+not|are\s+not|does\s+not|do\s+not|has\s+not|have\s+not"
                      r"|will\s+not|does\s+never|never|no\s+longer|not)\b", re.I)
# What opens a fresh statement about the creature: a subject of its own ("It", "its Speed", "the target"), a predicate with
# the subject it follows ("and gains Disadvantage on saves"), or a capitalised name in the middle of a sentence. A
# coordination inside one noun phrase opens none of them ("Its walking and flying Speed are reduced by 10 feet"), so it is
# still one effect.
_OPENS_A_STATEMENT = re.compile(r"^(?:this|that|it|they|them|these|those|he|she|you|its|their|his|her|your|the|a|an)\b"
                                r"|^(?:is|are|am|become|becomes|gain|gains|lose|loses|has|have)\b", re.I)
_OPENS_WITH_A_NAME = re.compile(r"^[A-Z][a-z]")
# A predicate can be led by the effect's own name, written with a capital or not ("This reduction cannot reduce Speed below
# 0", "This Speed reduction cannot ..."), so up to two words between a subject and its predicate are read past. A word that
# joins two clauses, or that states something in its own right, stops the scan: that is a further effect, not a limit
# ("It is also Poisoned and cannot be cured").
_STOPS_A_PREDICATE = re.compile(r"^(?:and|or|but|then|while|because|so|which|also|gains?|loses?|becomes?|has|have|does|do"
                                r"|will|can|could|may|might)\b", re.I)
_ORDINARY_WORD = re.compile(r"^[A-Za-z]+$")
_EDGE_OF_A_WORD = str.maketrans("", "", ".,;:!?\"'()")
# A passive verb carries the subject it was built on, so a negated one speaks about the thing that was already said ("cannot
# be reduced"); a plain verb and its object is the creature losing something else.
_A_PASSIVE = re.compile(r"\bbe\s+(?:not\s+)?\w+(?:ed|en)\b", re.I)
# An adverb says how much, how often or how well, never what is done, so the verb behind it is still the verb of the clause.
# Printed rules set one in front of the verb ("cannot be further reduced", "cannot further reduce Speed below 0"); taking
# it for the verb would name the clause after it, and so refuse the floor it states. This is one closed class of English
# adverbs, not a list of ability names, and it is only ever read past -- never treated as the verb itself.
_AN_ADVERB_BEFORE_A_VERB = re.compile(
    r"^(?:further|furthermore|more|less|again|also|even|only|still|ever|already|hereafter|thereafter|instead|otherwise"
    r"|likewise|anymore|thus|hence|well)$", re.I)
# A word short enough to be shared by half the printed rules ("the", "its", "not", "10") names nothing on its own, so it can
# never be what says two passages are about the same thing.
_TOO_SHORT_TO_NAME_SOMETHING = 4
# "-ing" as a present participle drops a silent e and doubles a final consonant, so "reduce"/"reducing", "move"/"moving",
# "take"/"taking" and "dispel"/"dispelling" are one word whose stem is spelled three different ways.
_THE_PRESENT_PARTICIPLE = "ing"


def _the_same_word(one: str, other: str) -> bool:
    """Whether two words are one word written two ways -- a base and its inflection, "reduce"/"reduced", "reduce"/"reducing",
    "move"/"moving", "dispel"/"dispelling": the shorter leads the longer, or the longer is the shorter's present participle,
    and the shorter is long enough to be a word of its own."""
    shorter, longer = sorted((one, other), key=len)
    if len(shorter) < _TOO_SHORT_TO_NAME_SOMETHING:
        return False
    return longer.startswith(shorter) or _is_that_word_a_participle(shorter, longer)


def _is_that_word_a_participle(base: str, word: str) -> bool:
    """Whether ``word`` is ``base`` written as a present participle: "reduce"/"reducing", "move"/"moving", "take"/"taking",
    "dispel"/"dispelling". Adding "-ing" drops a silent e ("reduc" + "ing", "mov" + "ing") or doubles a final consonant
    ("dispell" + "ing"), so the stem is compared against the base with either of those done to it. Nothing here names an
    ability, an effect type or a stat -- only how English spells a participle."""
    if not word.endswith(_THE_PRESENT_PARTICIPLE) or len(word) < _TOO_SHORT_TO_NAME_SOMETHING:
        return False
    stem = word[: -len(_THE_PRESENT_PARTICIPLE)]
    return stem == base[:-1] or stem.startswith(base) or stem == base + base[-1]


def _the_verb_of(predicate: str) -> str:
    """The verb of ``predicate`` -- the words a denial governs -- as the one word that says what it is done to: the word
    after "be" when the predicate is passive ("be reduced"), otherwise the first word ("reduce Speed below 0"), reading
    past an adverb that stands in front of it ("be further reduced", "further reduce"). One word, because the verb is what
    says what a clause is about and the rest of the clause does not."""
    words = _words_of(predicate)
    if len(words) > 1 and words[0] == "be":
        words = words[1:]
    return next((word for word in words if not _AN_ADVERB_BEFORE_A_VERB.match(word)), "")


def _speaks_of_this_effect(predicate: str, said: str) -> bool:
    """Whether the verb of ``predicate`` is a word ``said`` -- the sentence that states the effect -- already uses, written
    as a base or as an inflection of it ("reduce"/"reduced", "reduce"/"reducing", "move"/"moved", "move"/"moving"). A limit
    has to be about the very thing that was stated, and a verb is what says what a clause is about: so a floor on this
    effect ("cannot reduce Speed below 0", "cannot be further reduced below 0") speaks of it, and a restriction on something
    else ("cannot be healed", "cannot be moved above 10 feet from the ground") does not, however much else the two
    passages share.

    The verb is read through the words that do not name what is done to anything -- the adverb in front of it ("cannot be
    further reduced", "cannot further reduce Speed below 0") -- and matched against the participles a sentence may print
    instead of its verb ("This is reducing Speed by 10 feet ... cannot reduce Speed below 0"), because a floor is still the
    same floor whichever of the two ways it is written, and the effect it bounds is still that same Speed.

    The numbers and nouns a restriction quotes are deliberately not evidence. "The target cannot be moved above 10 feet from
    the ground" beside "Speed is reduced by 10 feet" shares every number and every noun it has and is still about the
    target's height rather than this effect. Where the predicate does not name the effect, whether it is a limit on it or a
    second effect beside it is not stated by the words, and the row's own counted kind is kept.
    Nothing here names an ability, an effect type or a stat -- only whether two sentences use the same word."""
    verb = _the_verb_of(predicate)
    return bool(verb) and any(_the_same_word(verb, word) for word in _words_of(said))


def _names_the_effect_this_speaks_of(words: list[str], said: str) -> bool:
    """Whether ``words`` -- what is left of a clause once its negation is read -- is about the effect already stated, rather
    than about something else the creature is forbidden to do. It is about that effect when its own verb says so
    (``_speaks_of_this_effect``) *and* its predicate states a bound on it: a bound is a bound on a number ("cannot reduce
    Speed below 0"), and a passive is that same verb carrying the bound ("cannot be reduced below 0"). A plain verb and its
    object is the creature losing something else, which is a further effect."""
    if not words:
        return True  # a bare negation bounds nothing, but names no other effect either
    predicate = " ".join(words)
    if not _speaks_of_this_effect(predicate, said):
        return False  # its verb is not this effect's verb, so how far it limits that effect is not stated
    return _A_BOUND.search(predicate) is not None or _A_PASSIVE.match(predicate) is not None


def _adds_a_second_effect(clause: str, said: str) -> bool:
    """Whether ``clause`` -- a sentence or an "and" / "then" / "but" / "while" clause following this effect's lifetime --
    says something else happens, rather than limiting the effect already stated in ``said``. One general lexical test, shared
    by every counted row: a later sentence or clause is a further effect when it opens a statement of its own and its
    predicate is not a limit ("It is also Poisoned.", "The court ends.", "it cannot take Reactions."), and part of the same
    effect when it limits that effect ("This cannot reduce Speed below 0.", "This reduction cannot reduce Speed below 0.") or
    joins words inside one phrase ("walking and flying Speed"). A clause with no subject of its own only adds an effect when
    it denies the creature something, which it can only mean besides this one ("... and cannot take Reactions")."""
    opening = _OPENS_A_STATEMENT.match(clause) or _OPENS_WITH_A_NAME.match(clause)
    head = clause if opening is None else clause[opening.end():]
    if _is_a_limit(head, said):
        return False
    if opening is not None:
        return True
    # No subject of its own: a noun phrase or a verb joining words inside this effect's own sentence ("Its walking and
    # flying Speed are reduced by 10 feet") is part of it, and a denial that named this effect was read as a limit above.
    # What is left denies the creature something of its own, and so is a further effect.
    words = _words_of(head)
    denial = _A_KEEPS.match(" ".join(words))
    return denial is not None and not _names_the_effect_this_speaks_of(words[len(denial.group(0).split()):], said)


def _is_a_limit(head: str, said: str) -> bool:
    """Whether the words after a subject state a bound on this effect -- a floor, a ceiling, or a negation that keeps to
    this effect ("cannot reduce Speed below 0", "cannot be reduced below 0"). The effect may be named between the subject
    and its predicate ("This reduction cannot reduce Speed below 0"), so up to two words are read past first; a word that
    joins clauses or states something of its own stops the scan and is not a limit. What it bounds decides the rest: a
    predicate whose verb is not this effect's own bounds nothing here that the words state."""
    text = head.strip()
    words = _words_of(text)
    for index in range(min(3, len(words))):
        denial = _A_KEEPS.match(" ".join(words[index:]))
        if denial is not None:
            return _names_the_effect_this_speaks_of(words[index + len(denial.group(0).split()):], said)
        if _STOPS_A_PREDICATE.match(words[index]) or not _ORDINARY_WORD.match(words[index]):
            return False
    return False


def _words_of(text: str) -> list[str]:
    """The words of ``text``, stripped of the punctuation that ends them, so a participle is read as a participle whether it
    ends the clause ("reduced.") or comes before another word ("reduced by 10 feet")."""
    return [word.translate(_EDGE_OF_A_WORD).lower() for word in text.split() if word.translate(_EDGE_OF_A_WORD)]


def _own_words_state_one_lifetime(effect: dict[str, Any]) -> bool:
    """Whether the effect's own words name a turn lifetime *for this effect and nothing else*, so the words, not a coarser
    counted ``duration`` kind, decide how long it lasts (P20261005-15).

    A counted kind is the row's own reviewed lifetime, and one printed sentence routinely describes several effects: Heaven's
    Roar's Deafened reads "Deafened for 1 minute, and Disadvantage on Concentration saving throws until the end of your next
    turn", so the turn phrase there is a sibling effect's and the minute must stand. That is why this is a test about the
    *shape* of the words, not about whose turn they name: a quote that describes one effect and one lifetime only -- no second
    clause, no second lifetime, no length named beside the turn -- is read as this effect's own words, whether the phrase is
    ownerless ("for the rest of the turn") or owned ("until the start of its next turn"). A printed "for the rest of the turn"
    must not last ten rounds because the typed kind said ``one_minute``.

    Every way the words can carry more than one effect or one lifetime is refused, however it is punctuated:
    two turn lifetimes in one quote ("Disadvantage until the start of its next turn and Speed reduced
    for the rest of the turn") are two effects', a length spelled out rather than written in digits beside the turn ("Poisoned
    for two minutes and its Speed is reduced until the start of its next turn") is a second lifetime, and the lifetime
    itself sitting in a later sentence than the effect it belongs to is the rider's.

    A sentence or a joined clause after the lifetime is part of that one description when it limits this effect, and a
    further effect when it says something else happens: "This cannot reduce Speed below
    0.", "... but cannot be reduced below 0." and "Its walking and flying Speed are reduced by 10 feet" are one penalty --
    with a floor, or one Speed -- and keep the lifetime in the words, while "It is also Poisoned." is a second effect and the
    counted kind is kept. A row whose printed wording really is short is corrected in the typed data (its own ``duration``),
    not guessed from wording here. Every counted row whose words name a turn is such a sibling quote (P20261005-15 census,
    re-read after this change), so the exception changes no shipped ability.

    A limit must also *refer back* to that one effect, which is what its own words have to
    show, not merely that a negation is there, and it must show it with its own verb: the verb of
    the words a denial governs has to be a word this effect's own sentence already uses, written as a base or as an
    inflection of it. So the lifetime stays in the words for "This cannot reduce Speed below 0" and for "Its Speed cannot be
    reduced below 0", however the effect is named before its predicate ("This reduction cannot reduce Speed below 0") and
    whichever subject is put in front of it. A passive carries the subject it was built on and a bound bounds only the number
    it is written beside, so a restriction on the creature beside this effect is a further effect and its counted kind is
    kept -- "The target cannot be healed.", "and its wounds cannot be healed", "It cannot take Reactions.", and even
    "The target cannot be moved above 10 feet from the ground", whose numbers and nouns are this effect's own. Where the
    words do not say whether a clause limits this effect or states another beside it, the row's reviewed counted kind is what
    ends it, which is the conservative reading in both directions.

    Reading that verb means reading through the words in front of it that do not name what is done to anything, and matching
    the participles a sentence may print in place of its verb. "Its Speed cannot be further
    reduced below 0" puts an adverb in front of the passive, "This cannot further reduce Speed below 0" in front of the plain
    verb, and "This is reducing Speed by 10 feet for the rest of the turn. This cannot reduce Speed below 0." writes the
    effect itself as a participle. All three state one Speed penalty with a floor on it, so all three keep the lifetime in
    the words; taking the adverb or the participle for the verb named the clause after the wrong word and read the floor as a
    second effect, which lasted the row's counted ten rounds -- or a whole Concentration -- instead of the stated turn. The
    floor side is unchanged by reading them through: a restriction on the creature beside the effect still names another
    verb and still keeps its counted kind.
    """
    for field_name in ("evidence", "on"):
        text = re.sub(r"\s+", " ", str(effect.get(field_name) or "")).strip()
        phrases = _turn_phrases({field_name: text})
        if not phrases:
            continue
        if len(phrases) > 1 or _A_COUNTED_LIFETIME.search(text):
            return False  # more than one lifetime: the counted kind is the row's reviewed lifetime
        statements = [part.strip() for part in _STATEMENT_SPLIT.split(text) if part.strip()]
        if phrases[0][0] >= len(statements[0]):
            return False  # the lifetime is in a later sentence, so it is the rider's and not this effect's
        said = statements[0]  # the sentence that states the effect; every added clause is read against it
        parts = [part.strip() for part in _A_CLAUSE_PAIR.split(said) if part.strip()]
        # A clause that was joined to this sentence is read against the sentence with itself taken out, so that "its wounds
        # cannot be healed" cannot be the echo of its own "healed" rather than of the Speed penalty's "reduced".
        added = [(part, said) for part in statements[1:]] + [(part, said.replace(part, " ", 1)) for part in parts[1:]]
        return not any(_adds_a_second_effect(part, beside) for part, beside in added)
    return False


def _turn_expiry(ctx: Context, edge: str, anchor: ActorState, *, condition: bool,
                 modifier_source_actor_id: str | None = None) -> str:
    """The expiry name for the start / end of ``anchor``'s next turn. Native source-turn names are valid only when the
    anchor is the actor stored as the effect's source; every other anchor needs the persisted exact-turn token from
    combat/effect_endings.py (the turn counter makes "its next turn" exact even when the actor is already taking it)."""
    # Source-anchored native expiries are swept by source_actor_id. A modifier applied by a zone
    # while its target is taking a turn therefore needs the explicit holder token too; current_actor_id
    # alone does not make START_OF_SOURCE_NEXT_TURN target-anchored.
    # Conditions record the applying actor explicitly. Modifiers normally
    # inherit the initiative actor in gate2_engine._add_modifier; off-turn
    # reactions therefore need a holder token when their turn anchor differs
    # from that stored owner. source_owned modifiers explicitly store ctx.actor.
    # _add_modifier defaults persisted ownership to the initiative actor, which
    # can differ from ctx.actor for an off-turn reaction. Keep expiry anchoring
    # aligned with that saved owner unless the caller explicitly owns it.
    filed_under = modifier_source_actor_id or (
        ctx.actor.entity_id if condition else str(ctx.engine.state.current_actor_id or ctx.actor.entity_id)
    )
    turn = int(anchor.turns_started) + 1
    if anchor.entity_id == filed_under:
        return "START_OF_SOURCE_NEXT_TURN" if edge == "start" else f"END_OF_SOURCE_TURN_AT:{turn}"
    from . import effect_endings

    return effect_endings.token(edge, anchor.entity_id, turn)


_SCENE_TEXT = re.compile(r"\bscene\b", re.I)


def clock_expiry(engine: Any, kind: str, amount: Any = None, numbers: dict[str, Any] | None = None) -> str | None:
    """The expiry name for a duration the round clock covers, from now: a count of rounds ("rounds", "minutes", the effects'
    "one_minute", "hours", "days") -- the round clock of combat/effect_endings.py, at the standard in the rules'
    ``duration_rounds`` table, shared with zones -- or the fight (explicit ``lasts_the_fight`` scene kinds).
    None for any other kind."""
    table = rules().get("duration_rounds") or {}
    rounds = duration_round_count(kind, amount, numbers)
    if rounds is not None:
        from . import effect_endings

        return effect_endings.round_token(engine, rounds)
    return "UNTIL_REMOVED" if kind in (table.get("lasts_the_fight") or ()) else None


def duration_round_count(kind: str, amount: Any = None, numbers: dict[str, Any] | None = None) -> int | None:
    """Shared counted duration for executor effects/marks and zones, from rules data.

    ``amount`` is one amount written as data (a number, or a ``pb``/``cl``/key-mod formula such as
    ``half_pb_up``), resolved by typed_amounts.formula_value; a plain number resolves to itself. Unknown kinds
    have no clock. Explicit scene kinds alone last the fight.
    """
    per_unit = (rules().get("duration_rounds") or {}).get(kind)
    if not (type(per_unit) is int and per_unit >= 1):
        return None
    if amount is None:
        units = 1
    elif isinstance(amount, int):
        units = amount
    else:
        units = formula_value(str(amount), numbers or {})[0]
    return max(1, int(units or 1)) * per_unit


def duration_turn(kind: str) -> tuple[str, str] | None:
    """Shared effect/mark/ability turn vocabulary: (edge, source or holder)."""
    row = (rules().get("duration_turns") or {}).get(kind)
    return (row["edge"], row["anchor"]) if row else None


def duration_expiry(engine: Any, duration: dict[str, Any], *, source: Any = None, holder: Any = None) -> str | None:
    """The expiry name for what an ability's duration (Concentration aside) does not name a turn for: the rules' table first
    (until_removed), then what the round clock covers (rounds, minutes, hours, days; explicit scene kinds last the fight). "special"
    with the text "The scene" lasts the fight too; the rest of the "special" texts (rests, "until destroyed") name no clock."""
    kind = str(duration.get("kind") or "instant").strip().lower()
    # Preserve the legacy short spelling's token. Explicit your/holder kinds
    # need an exact anchor; ability, effect and mark readers share duration_turns.
    turn = duration_turn(kind)
    if turn and kind != "until_start_of_next_turn":
        from . import effect_endings

        edge, whose = turn
        source = source or engine.state.actors[engine.state.current_actor_id]
        anchor = source if whose == "source" else holder or source
        return effect_endings.token(edge, anchor.entity_id, int(anchor.turns_started) + 1)
    named = rules()["durations"].get(kind)
    if named:
        return named
    if kind == "special" and _SCENE_TEXT.search(str(duration.get("text") or "")):
        return "UNTIL_REMOVED"
    return clock_expiry(engine, kind, duration.get("amount"))


# Effect-level duration kinds that name a turn edge and whose turn: "source" is the creature that used the ability. The kind
# "until_end_of_next_turn" says whose turn no more than the printed words do; the effect is on the affected creature.
_KIND_THIS_TURN = {"turn", "end_of_turn", "this_attack", "this_turn", "end_of_current_turn", "until_end_of_current_turn"}
_TRIGGERING = re.compile(r"\btriggering\b", re.I)
TARGET_NEXT_START = "START_OF_TARGET_NEXT_TURN"  # the sealed engine's name for it ends early; stated_expiry names the turn instead
OWNER_NEXT_START = "START_OF_SUMMON_OWNER_NEXT_TURN"  # a summon's row naming its summoner's next turn (its printed "your")


def _turn_edge(effect: dict[str, Any]) -> tuple[str, str] | None:
    """(edge, whose turn) of an effect that lasts until somebody's next turn; None for any other lifetime."""
    words = str(effect.get("expires_on") or "").split("_")
    if words[-2:] == ["NEXT", "TURN"]:
        return words[0].lower(), "source" if "SOURCE" in words else "holder"
    duration = effect.get("duration")
    return duration_turn(str((duration.get("kind") if isinstance(duration, dict) else duration) or ""))


def _later_turn(ctx: Context, effect: dict[str, Any], subject: ActorState | None) -> str:
    """``turns``: the same turn's start or end, that many turns on ("two full rounds instead of one")."""
    from . import effect_endings

    edge, whose = _turn_edge(effect)
    anchor = ctx.actor if whose == "source" else subject or ctx.actor
    return effect_endings.token(edge, anchor.entity_id, int(anchor.turns_started) + effect["turns"])


def stated_expiry(ctx: Context, effect: dict[str, Any], subject: ActorState | None, *, condition: bool = False,
                  modifier_source_actor_id: str | None = None) -> str | None:
    """The expiry an effect states outright: its own ``expires_on``, or the turn it names in words ("until the end of its next
    turn"). None when it states none. ``condition``: the caller applies a condition (filed under the applier) rather than a
    modifier (filed under whoever's turn it is now); see _turn_expiry."""
    if effect.get("turns"):
        return _later_turn(ctx, effect, subject)
    if effect.get("expires_on") == "NEXT_BONUS_ACTION":  # this turn if still available, otherwise through its next turn
        if ctx.engine.state.current_actor_id == subject.entity_id and subject.bonus_action_available:
            return "END_OF_CURRENT_TURN"
        return _turn_expiry(ctx, "end", subject, condition=condition, modifier_source_actor_id=modifier_source_actor_id)
    if effect.get("expires_on") == TARGET_NEXT_START:
        # "Until the start of its next turn", as the reviewed rows write it. The sealed engine ends this name at
        # the start of the applier's next turn *or* the holder's, whichever comes first, so a Smothered from a zone that fires
        # as the holder's own turn starts, or a Reaction on its turn, ended with the applier's turn and not the holder's.
        # The holder's next turn has an exact name.
        return _turn_expiry(ctx, "start", subject or ctx.actor, condition=condition,
                            modifier_source_actor_id=modifier_source_actor_id)
    if effect.get("expires_on") == OWNER_NEXT_START:
        # A commanded summon's printed "your next turn" is its summoner's, not the
        # summon's own: the clone acts right after its owner, so the source name
        # would outlast the printed end by a full round. Any summon row may name
        # this anchor; a non-summon actor falls back to its own next turn.
        anchor = ctx.engine.state.actors.get(ctx.actor.owner_id or "") or ctx.actor
        return _turn_expiry(ctx, "start", anchor, condition=condition,
                            modifier_source_actor_id=modifier_source_actor_id)
    if effect.get("expires_on") in ("END_OF_SOURCE_NEXT_TURN", "END_OF_TARGET_NEXT_TURN"):
        anchor = ctx.actor if effect["expires_on"] == "END_OF_SOURCE_NEXT_TURN" else subject or ctx.actor
        return _turn_expiry(ctx, "end", anchor, condition=condition, modifier_source_actor_id=modifier_source_actor_id)
    if effect.get("expires_on"):
        return effect["expires_on"]
    phrase = _turn_phrase(effect)
    if phrase is None:
        return None
    edge, who = phrase
    if edge == "over":
        return "END_OF_CURRENT_TURN"
    return _turn_expiry(ctx, edge, ctx.actor if who == "your" else subject or ctx.actor, condition=condition,
                        modifier_source_actor_id=modifier_source_actor_id)


def effect_expiry(ctx: Context, effect: dict[str, Any], subject: ActorState | None, *, condition: bool = False,
                  fallback: Any = _ACTION, modifier_source_actor_id: str | None = None) -> str | None:
    """Resolve explicit expiry, the effect's counted duration, then prose/turn kinds and the ability fallback.

    Evidence may quote several effects with different lifetimes, so an effect's own words decide when they state a lifetime
    for this effect alone. Explicit ``expires_on`` still wins, including holder-turn anchoring. A counted ``duration`` kind is
    then authoritative -- that fixes Heaven's Roar's Deafened, whose evidence also quotes a sibling's turn-length penalty --
    except in two documented cases, both narrower than "the kind always wins":

    * the words state one lifetime of this effect and nothing else (``_own_words_state_one_lifetime``), so they are read;
    * the ability is a Concentration and the words do not plainly say "this turn". A counted effect under a Concentrating
      ability shares that ability's end unless its duration says "concentration": false (``_own_clock``); a printed "for the rest of the
      turn" that describes this effect alone is shorter than any Concentration, so it is still the words that decide.

    Everything else reads prose for turn semantics, then the turn/scene/unknown kinds and the ability fallback. Missing and
    instant kinds keep the ability fallback.
    """
    for low, high, duration in effect.get("duration_by_cl") or []:
        if int(low) <= int(ctx.numbers.get("cl") or 1) <= int(high):
            effect = {**effect, "duration": duration}
    if effect.get("expires_on") or effect.get("turns"):
        return stated_expiry(ctx, effect, subject, condition=condition,
                             modifier_source_actor_id=modifier_source_actor_id)
    duration = effect.get("duration")
    kind = str((duration.get("kind") if isinstance(duration, dict) else duration) or "").strip().lower()
    if kind == "concentration":  # as long as the ability is held, also from its area's trigger or a bearer's button
        return "CONCENTRATION_END"
    amount = _clock_amount(ctx, duration, kind)
    if duration_round_count(kind, amount, ctx.numbers) is not None:
        if _own_clock(effect):
            return clock_expiry(ctx.engine, kind, amount, ctx.numbers)
        own_words = _own_words_state_one_lifetime(effect)
        ability = ctx.expires_on()
        if ability == "CONCENTRATION_END" and not (own_words and _bounded_to_this_turn(effect)):
            return ability  # the ability says how long a counted effect of it lasts, whatever its words quote
        if not own_words:
            return clock_expiry(ctx.engine, kind, amount, ctx.numbers)
    stated = stated_expiry(ctx, effect, subject, condition=condition,
                           modifier_source_actor_id=modifier_source_actor_id)
    if stated:
        return stated
    holder = subject or ctx.actor
    turn = duration_turn(kind)
    if turn:
        edge, whose = turn
        return _turn_expiry(ctx, edge, ctx.actor if whose == "source" else holder, condition=condition,
                            modifier_source_actor_id=modifier_source_actor_id)
    if kind in _KIND_THIS_TURN or (kind == "special" and _TRIGGERING.search(f"{effect.get('on') or ''} {effect.get('evidence') or ''}")):
        return "END_OF_CURRENT_TURN"  # "the triggering attack": bounded to the turn it happens in
    if kind == "until_end_of_turn":
        # Mostly the typing's short form of "until the end of your / its next turn": on a creature outside the user's side that
        # is the affected creature's next turn; on the user
        # and its allies it is this turn, the printed reading of a self-buff.
        own = holder is ctx.actor or holder.team_id == ctx.actor.team_id
        if own or ctx.expires_on() == "END_OF_CURRENT_TURN":
            return "END_OF_CURRENT_TURN"
        return _turn_expiry(ctx, "end", holder, condition=condition,
                            modifier_source_actor_id=modifier_source_actor_id)
    named = rules()["durations"].get(kind)  # any other kind the engine's table names means here what it means for an ability
    if named:  # (until_removed; target_next_turn, which only marks carry, and they read their own duration in block_mark)
        return named
    counted = clock_expiry(ctx.engine, kind, amount, ctx.numbers)
    if counted:  # counted units share the round clock, unless the ability is Concentration, whose end it shares
        ability = ctx.expires_on()
        return ability if ability == "CONCENTRATION_END" else counted
    return ctx.expires_on() if fallback is _ACTION else fallback


def _own_clock(effect: dict[str, Any]) -> bool:
    """"Poisoned for 1 minute, also outside the cloud": what the effect does outlasts the Concentration its ability is held with."""
    duration = effect.get("duration")
    return isinstance(duration, dict) and duration.get("concentration") is False


def _clock_amount(ctx: Context, duration: Any, kind: str) -> Any:
    """How many units of a counted kind: the effect's own amount, else the ability's when it counts in the same unit."""
    if isinstance(duration, dict) and duration.get("amount"):
        return duration["amount"]
    own = ctx.typed.get("duration") or {}
    return own.get("amount") if own.get("kind") == kind else None


_WITHIN_FT = re.compile(r"\bwithin (\d+) (?:feet|ft)\b", re.I)
_ONE_ALLY = re.compile(r"\b(?:one|an|a|another|that|the) (?:ally|allied creature|willing creature|friendly creature)\b", re.I)
_YOU_OR = re.compile(r"\byou or (?:an? |one |another )?(?:ally|allies|creature)", re.I)


def _allies_near(ctx: Context, effect: dict[str, Any]) -> list[ActorState]:
    """An ally effect of an ability not aimed at an ally (Battle Cadence's "one ally within 15 feet
    gains +5 feet Speed" and 101 other self-cast allies' lines -- "Allies inside the Domain gain ..." -- all landed on the
    caster): the nearest ally for "one ally", else every ally, within the printed distance or the ability's own area around
    its user (30 feet when neither is printed). "You or an ally" falls back to the user when no ally is there."""
    text = str(effect.get("evidence") or effect.get("on") or "")
    found = _WITHIN_FT.search(text)
    area = ctx.typed.get("area") or {}
    radius = int(found.group(1)) if found else int(area.get("size_ft") or 0) if area.get("centered_on_self") else 30
    near = sorted((a for a in ctx.engine.state.actors.values() if a.active and a is not ctx.actor and a.team_id == ctx.actor.team_id
                   and ctx.engine._distance_actor_to_actor(ctx.actor, a) <= radius),
                  key=lambda a: (ctx.engine._distance_actor_to_actor(ctx.actor, a), a.entity_id))
    if near and _ONE_ALLY.search(text) and not re.search(r"\ballies\b", text, re.I):
        near = near[:1]
    return near or ([ctx.actor] if _YOU_OR.search(text) else [])


# ------------------------------------------------------------------ blocks
_BOTH_TYPES = re.compile(r"\band\b", re.I)
_EITHER_TYPE = re.compile(r"\bor\b", re.I)


def damage_choices(effect: dict[str, Any], weapon: dict[str, Any] | None = None) -> list[str]:
    """The damage types the attacker may pick from: "Fire, Necrotic, or Psychic damage", or a "Piercing or
    Slashing" weapon.  "Force and Psychic damage" is both at once, so it keeps the first listed type."""
    if weapon is not None:
        types = weapon.get("damage_types") or [weapon.get("damage_type") or "UNTYPED"]
    else:
        types = effect.get("damage_types") or ["untyped"]
        evidence = str(effect.get("evidence") or "")
        if len(types) > 1 and _BOTH_TYPES.search(evidence) and not _EITHER_TYPE.search(evidence):
            types = types[:1]
    return [str(kind).upper() for kind in types]


PHYSICAL = {"BLUDGEONING", "PIERCING", "SLASHING"}


def types_from(ctx: Context, effect: dict[str, Any]) -> list[str]:
    """The damage types an effect takes over (``types_from``): "attack": of the attack being answered; "trigger": of the damage being answered; "last": of the damage its
    user dealt last; "weapon": of the weapon the technique is used with; "deals <name>": the one its chosen area or its user's state gives that name (its rule's "deals": {name: type}); "kept <name>": those the units kept under that name stand for (kept_kinds.py, ``as``: unit to types).
    ``physical_or``: this type is open too, and comes first, when they are only Bludgeoning, Piercing or Slashing."""
    if effect["types_from"] == "attack":
        spec = ctx.typed["triggering_attack_spec"]
        kinds = [str(kind).upper() for kind in spec.get("damage_types") or [spec["damage_type"]]]
    elif effect["types_from"].startswith("deals "):
        from .action_geometry import record_for

        name = effect["types_from"][6:]
        area = ctx.engine.state.zones.get((record_for(ctx.engine, ctx.actor) or {}).get("id"))
        rules = [area.trigger_profile] if area and name in area.trigger_profile.get("deals", {}) else condition_rules(ctx.actor)
        kinds = [rule["deals"][name].upper() for rule in rules if name in (rule.get("deals") or {})] or effect["damage_types"]
    elif effect["types_from"] == "weapon":
        from .event_filters import weapons_in_hand

        weapon = ctx.typed.get("weapon") or next((action.parameters["typed"]["weapon"] for action in weapons_in_hand(ctx.engine, ctx.actor)), None)
        kinds = [kind.upper() for kind in [*(damage_choices({}, weapon) if weapon else ()), *effect["damage_types"]]]
    elif effect["types_from"] == "trigger":
        kinds = [ctx.engine._typed_pending_damage_type.upper()]
    elif effect["types_from"].startswith("kept "):
        from .kept_kinds import kept

        kinds = list(dict.fromkeys(kind.upper() for unit in kept(ctx.engine, ctx.actor, effect["types_from"][5:]) for kind in effect["as"][unit.lower()]))
    else:
        kinds = [next(event.payload["damage_type"] for event in reversed(ctx.engine.events)
                      if event.event_type == "DAMAGE_COMMITTED" and event.actor_id == ctx.actor.entity_id)]
    return [effect["physical_or"].upper(), *kinds] if effect.get("physical_or") and PHYSICAL.issuperset(kinds) else kinds


def swapped_types(ctx: Context, kinds: list[str]) -> list[str]:
    """``kinds`` and those the user's states let its techniques of an Aspect, or all that are Qi-powered, deal instead: a state's "swap_types"
    {"aspect" or "qi_powered": true, "type"}."""
    more = [held.data["swap_types"] for held in ctx.actor.conditions.values() if (held.data or {}).get("swap_types")]
    if ctx.typed.get("aspect"):
        from .mythic import dao_types

        kinds = dao_types(ctx, kinds)
    return [*kinds, *(row["type"].upper() for row in more if row["type"].upper() not in kinds and (
        ctx.typed.get("aspect") == row["aspect"] if row.get("aspect") else ctx.typed.get("qi_powered") or ctx.numbers.get("_cp_cost")))]


def translated(ctx: Context) -> str | None:
    """The one type all damage of this creature is dealt as while a rule of its own says so ("damage_becomes")."""
    return next((rule["damage_becomes"].upper() for rule in condition_rules(ctx.actor) if rule.get("damage_becomes")), None)


def choose_damage_type(ctx: Context, kinds: list[str], targets: list[ActorState]) -> str:
    """With a choice of damage types, the attacker picks the one that lands hardest on the
    targets (not a resisted one when another is open; a vulnerable one first); the first listed wins a tie. A type the
    user already declared for this activation (``declare_damage_type``) wins.
    """

    swaps = [rule["damage_retuned"] for rule in condition_rules(ctx.actor) if rule.get("damage_retuned")]  # {"poison": "acid"}
    if swaps:
        kinds = [next((swap[kind.lower()].upper() for swap in swaps if kind.lower() in swap), kind) for kind in kinds]
    declared = translated(ctx) or declared_type(ctx, tuple(kinds), tuple(targets))
    if declared is not None:
        return declared.upper()
    if len(kinds) <= 1:
        return kinds[0] if kinds else "UNTYPED"
    if not targets:
        return kinds[0] if kinds else "UNTYPED"
    from . import typed_reactions

    def landing(kind: str) -> float:
        return sum(typed_reactions.damage_factor(ctx.engine, target, kind, ctx.damage_source, ctx.actor.entity_id) for target in targets)

    return max(kinds, key=lambda kind: (landing(kind), -kinds.index(kind)))


def turned_type(ctx: Context, kind: str) -> str:
    """A condition rule "next_qi_damage": its bearer's next Qi feature deals this type in place of the first type it would
    deal, which uses the condition up."""
    if ctx.damage_cache.get("_bonus"):
        return kind
    if "_turned" not in ctx.damage_cache and ctx.typed.get("aspect"):
        from .treasure_equipment import borne
        from .save_context import pick
        for rule in condition_rules(ctx.actor):
            if rule.get("channel_types") and borne(ctx.engine, ctx.actor, rule["held_item"], rule["part"]):
                kinds = list(dict.fromkeys([kind, *rule["channel_types"]]))
                choice = pick(ctx.engine, ctx.actor, "channel", "Damage type", kinds, subject=ctx.actor,
                              preferred=[choose_damage_type(ctx, kinds, ctx.targets)], optional=False)
                ctx.damage_cache["_turned"] = (kind, choice[0])
                break
    if "_turned" not in ctx.damage_cache:
        held = next((c for c in ctx.actor.conditions.values() if ((c.data or {}).get("rule") or {}).get("next_qi_damage")), None)
        if held is None or not (ctx.typed.get("qi_powered") or ".qi" in ctx.source or ctx.typed.get("aspect")):
            return kind
        ctx.damage_cache["_turned"] = (kind, held.data["rule"]["next_qi_damage"].upper())
        ctx.engine._remove_condition(ctx.actor, held.condition_id, held.source_definition_id)
    replaced, new = ctx.damage_cache["_turned"]
    return new if kind == replaced else kind


def _damage_dice(ctx: Context, dice: "DiceSpec | FlatAmount | None", effect: dict[str, Any] | None = None,
                 kinds: list[str] | None = None) -> "DiceSpec | FlatAmount | None":
    """Shared damage-roll modifiers for attack sequences and cached damage effects.

    Fixed damage is not a roll. With no contribution return the original dice,
    preserving legacy serialization and event bytes.
    """
    if not isinstance(dice, DiceSpec) or dice.count <= 0 or dice.sides <= 0:
        return dice
    if "stock" in ctx.action.parameters and ctx.numbers.get("cl", 0) >= 21 and "_delayed_zone" not in ctx.damage_cache:
        from .inner_land import force
        dice = force(ctx, dice)
    if effect is None or ctx.typed.get("aspect") and "_delayed_zone" not in ctx.damage_cache and effect.get("applies_to") != "self":
        from .mythic import at_least

        dice = at_least(ctx, dice, strike=effect is None)
    from .creature_types import kind_damage_bonus
    from .roll_modifiers import fold_into_damage

    kinds = kinds or []
    bonus = sum(value for value in (kind_damage_bonus(ctx, effect, kinds), fold_into_damage(ctx, effect, kinds),
                                    explicit_ability_bonus(ctx, effect, kinds)) if type(value) is int)
    return dice.model_copy(update={"modifier": dice.modifier + bonus}) if bonus else dice


def _inherited_damage_type(ctx: Context, subject: ActorState | None = None) -> str | None:
    """The settled damage type of the actor's most recent committed damage against this target (or ``subject``).

    General seam: a printed rider whose added damage "follows the attack or
    technique" (Momentum Drive, Dragon-Marrow Drive) takes the type of the hit
    it rides. The hit's damage packet is committed (DAMAGE_COMMITTED, with its
    settled type) before the own-hit reaction that carries the rider runs, so
    the rider reads the type the engine already settled for that hit, an
    ally's hit too. None when no committed packet against this target is in the log.
    What another passive added to that hit is passed over: its type is its own.
    """
    if "adding_to" in ctx.damage_cache:
        return ctx.damage_cache["adding_to"]["damage_type"]
    riders, added = {row["feature_id"] for row in ctx.engine.typed_passive_rows.get(ctx.actor.entity_id, ())}, None
    for event in reversed(ctx.engine.events):
        payload = event.payload or {}
        if event.event_type != "DAMAGE_COMMITTED":
            continue
        hurt = subject or ctx.target
        if hurt is not None and hurt.entity_id not in (event.target_ids or ()):
            continue
        settled = str(payload.get("damage_type") or "").upper() or None
        if payload.get("damage_components"):
            settled = payload["damage_components"][0]["damage_type"]
        if event.source_definition_id not in riders:
            return settled
        added = added or settled
    return added


def _triggering_damage_causes(ctx: Context) -> list[str]:
    """Causes of the incoming packet, including its pre-commit reaction window.

    General seam: a rider whose behaviour names the damage that triggered
    it (Storm-Marrow Guard's 10-foot form) reads the causes the engine
    committed -- the packet's settled damage type and its source, since
    some printed causes (falling) commit under an ordinary type with a
    system source. Lower-cased; empty when no committed packet against
    this actor is in the log. During damage reactions the current immutable
    pending packet takes precedence over history, so an older hit cannot
    determine the response to damage that has not committed yet.
    """
    from .pending_damage import current
    pending = current(ctx.engine)
    if pending is not None:
        if pending.target_id != ctx.actor.entity_id:
            return []
        return [str(cause).strip().lower() for cause in (
            pending.damage_type, pending.source_id, pending.pressure_kind,
            *sorted(pending.source_flags)) if str(cause).strip()]
    for event in reversed(ctx.engine.events):
        if event.event_type != "DAMAGE_COMMITTED" or ctx.actor.entity_id not in (event.target_ids or ()):
            continue
        payload = event.payload or {}
        causes = [str(payload.get("damage_type") or "").strip().lower()]
        source = str(getattr(event, "source_definition_id", "") or "").strip().lower()
        if source:
            causes.append(source)
        return [cause for cause in causes if cause]
    return []


def take_activation_bonus(ctx: Context, name: str) -> int:
    """A flat bonus printed "once per activation" (Qi Technique Potency): its value the first time, 0 after.

    The flag lives in the activation's damage cache, which every strike, packet and on-hit child of one
    activation shares; a stored string key also survives the per-hit cache copies.
    """
    value = int(ctx.numbers.get(name) or 0)
    selected_packet = ctx.damage_cache.get(f"_{name}_packet")
    packet_kind = getattr(ctx, "damage_packet_kind", None)
    if selected_packet and packet_kind and selected_packet != packet_kind:
        return 0
    if not value or ctx.damage_cache.get(f"_{name}_used"):
        return 0
    ctx.damage_cache[f"_{name}_used"] = True
    return value


def _at_most(ctx: Context, effect: dict[str, Any], amount: int) -> int:
    """"Half the triggering damage, up to 4d8 + your key ability modifier": ``most`` is rolled like any other amount."""
    most = effect.get("most")
    return min(amount, _roll(ctx, ctx.dice(most.get("dice"), formula=most.get("formula")), "LIMIT")) if most else amount


def damage_roll(ctx: Context, effect: dict[str, Any]) -> tuple[int, str]:
    """Roll a damage effect once per resolution: every target of an area shares the roll."""
    from .damage_cache import effect_cache_key

    key = effect_cache_key(ctx.damage_cache, effect)
    if effect.get("dice_for_kind"):
        spec = _effect_dice(ctx, effect)
        key = (key, spec["count"], spec["sides"])
    group = effect.get("damage_bonus_group")
    if group:
        # Optional general compiler seam: area recipients reuse one roll, later strikes/stages cannot
        # spend it again. String keys carry across attacks; no state survives this activation.
        from .effect_eligibility import damage_bonus_slot
        ctx.damage_cache[f"damage_bonus_stage:{group}"] = damage_bonus_slot(ctx, effect)
    if key not in ctx.damage_cache:
        pool = effect.get("damage_types_from")
        if pool:
            from . import kept_kinds

            effect = kept_kinds.offered(ctx.engine, ctx.actor, effect)
        if effect.get("types_from"):
            effect = {**effect, "damage_types": types_from(ctx, effect)}
        # Every target of an area shares one choice of damage type, like the roll (block_save's subjects).
        targets = ctx.damage_cache.get("_area_targets") or list(ctx.targets) or ([ctx.target] if ctx.target else [])
        resolved_type = effect.get("resolved_damage_type") or translated(ctx)
        if resolved_type is not None:
            if not isinstance(resolved_type, str) or not resolved_type.strip():
                raise ValueError("resolved_damage_type requires a nonempty named type")
            resolved_type = resolved_type.upper()
        if effect.get("weapon_damage"):
            weapon = ctx.typed.get("weapon")
            if not weapon:
                from .typed_reactions import _typed
                event = getattr(ctx.engine, "_event_told", {})
                weapon = (event.get("strike") or event.get("typed") or _typed(ctx.engine, event.get("source_id"))).get("weapon") or {}
            dice = DiceSpec(**{**weapon["damage"], **({"modifier": 0} if effect.get("dice_only") else {})}) if weapon.get("damage") else DiceSpec(count=1, sides=4, modifier=0)
            if effect.get("attack_kind"):  # the damage such a strike would deal, without one: {"attack_kind": "unarmed"}
                dice = resolve_attack_damage(ctx, {**effect, "on_hit": [{"type": "damage", "weapon_damage": True}]})[0]
            if more := _more_dice(ctx, effect):
                dice = dice.model_copy(update={"count": dice.count + more})
            damage_type = resolved_type or choose_damage_type(ctx, damage_choices(effect, weapon), targets)
        else:
            spec = _effect_dice(ctx, effect)
            formula = effect.get("formula")
            for low, high, scaled in effect.get("formula_by_cl") or []:
                if int(low) <= int(ctx.numbers.get("cl") or 1) <= int(high):
                    formula = scaled
            extra_targets_flat = min(max(0, len(targets) - 1), int(ctx.numbers.get("pb") or 0)) if effect.get("per_extra_target") else 0
            dice = ctx.dice(spec, flat=effect_flat(effect, ctx.numbers) + take_activation_bonus(ctx, "potency") + extra_targets_flat, formula=formula)
            # inherit_damage_type: the added damage takes the triggering hit's settled type
            # (_inherited_damage_type), not a fixed list of its own.
            inherited = _inherited_damage_type(ctx) if effect.get("inherit_damage_type") else None
            # A printed "chosen for that hit" rider: the owner of the feature picks the type (owner_damage_type below;
            # the automatic best-landing pick below is the answer when nobody is asked).
            owner_pick = None
            if effect.get("owner_chooses_type") and not (resolved_type or inherited):
                kind = owner_damage_type(ctx, effect, damage_choices(effect), targets)
                if kind is not None:
                    if str(kind).upper() not in damage_choices(effect):
                        raise ValueError("owner damage type choice is not one of the printed options")
                    owner_pick = str(kind).upper()
            damage_type = resolved_type or inherited or owner_pick or (choose_damage_type(ctx, swapped_types(ctx, damage_choices(effect)), targets) if effect.get("damage_types") else "UNTYPED")
            damage_type = turned_type(ctx, _turned(ctx, damage_type, targets))
        kinds = damage_choices(effect, weapon) if effect.get("weapon_damage") else swapped_types(ctx, damage_choices(effect))
        # The roll's RESOLVED damage type is recorded around the modifier fold, exactly as at the attack fold point
        # below: a printed row may offer a choice ("6d8 Radiant or Necrotic damage, your choice"), and only the
        # chosen type is what the dice will carry.  A subscriber that adds a printed bonus to this roll ("add your
        # Proficiency Bonus to one damage roll" -- Death, Mark for the Grave) therefore reads
        # combat/typed_executor._typed_pending_damage_type instead of guessing from the printed rows, which would
        # refuse every row that offers a choice.  General: the value is restored at once, so nothing outside the hook
        # sees it and no recorded event changes.
        folded_type = getattr(ctx.engine, "_typed_pending_damage_type", None)
        ctx.engine._typed_pending_damage_type = damage_type
        try:
            spec = _damage_dice(ctx, dice, effect, kinds)
            total = _roll(ctx, spec, "DAMAGE", critical=ctx.critical_hit, damage_label=effect.get("damage_label"))
            if effect.get("weapon_damage"):
                from .path_numbers import die_twice

                total += die_twice(ctx, spec)
        finally:
            ctx.engine._typed_pending_damage_type = folded_type
        if effect.get("at_least"):  # "your Cultivation Level or 1d8, whichever is higher"
            total = max(total, ctx.formula(effect["at_least"]))
        total = _at_most(ctx, effect, total)
        if (bonus := effect.get("turn_bonus")) and damage_type.lower() == bonus["kind"]:
            flag = "typed_once_turn:" + bonus["group"]
            if not ctx.actor.turn_flags.get(flag):
                total += ctx.formula(bonus["amount"])
                ctx.actor.turn_flags[flag] = True
        ctx.damage_cache[key] = (total, damage_type)
        if effect.get("remember_roll"):
            ctx.damage_cache["shared_roll"] = total
        if (answer := effect.get("boost_answer")) and (intent := ctx.engine._active_intent):
            # The counter applies only to damage from the creature that set off this roll, during this act.
            intent._boosted_answers = {**getattr(intent, "_boosted_answers", {}),
                                       (ctx.actor.entity_id, answer["of"]): (ctx.target.entity_id, answer["range_ft"], total)}
        if pool:
            record = ctx.damage_cache.setdefault(("paid_kinds", pool), []) if effect.get("record_spent") else None
            kept_kinds.spent(ctx.engine, ctx.actor, pool, damage_type, ctx.source, record=record)
    if effect.get("reuse_as"):
        return ctx.damage_cache[key][0], effect["reuse_as"].upper()
    return ctx.damage_cache[key]


def _deal(ctx: Context, subject: ActorState, amount: int, damage_type: str, *, divisor: int = 1) -> None:
    """Deliver a full roll plus recipient bonuses, then apply its save/Evasion divisor."""
    if subject is ctx.target and (strike := ctx.damage_cache.get("adding_to")) and subject is not ctx.actor:
        strike.setdefault("damage_components", []).append((amount, damage_type))
        strike.setdefault("component_sources", []).append((ctx.source, ctx.damage_cache))
        return
    with _defeat_chain(ctx):
        _deal_in_chain(ctx, subject, amount, damage_type, divisor=divisor)


def _deal_in_chain(ctx: Context, subject: ActorState, amount: int, damage_type: str, *, divisor: int = 1) -> None:
    if ((subject.active or ctx.continue_after_defeat)
            and (ctx.engine.state.terminal_result is None or ctx.continue_after_defeat
                 or getattr(ctx.engine, "_final_rider_active", False))):
        if turned := ctx.typed.get("turned_by_target"):
            damage_type = turned.pop(subject.entity_id, damage_type)
        hp_before = subject.current_hp
        first_event = len(ctx.engine.events)
        # The sealed _commit_damage does
        # not pass its damage_type through to typed_reactions.on_damage, so a "take Fire damage"-style
        # limit can't be checked there unless this non-sealed code records it first. Saved/restored
        # rather than just cleared, so a reaction's own nested damage (fired from inside this same
        # commit) never clobbers the type an outer, still-in-progress commit needs afterward.
        previous = getattr(ctx.engine, "_typed_pending_damage_type", None)
        previous_packet = getattr(ctx.engine, "_typed_damage_packet", None)
        # Standalone damage is not the enclosing attack's projectile packet.
        ctx.engine._typed_damage_packet = None
        ctx.engine._typed_pending_damage_type = damage_type
        # The same seam for the delivery identity, so a printed "damage from a trap / a fall / an
        # area's own hazard" limit is checkable the same way a damage-TYPE limit is
        # (combat/damage_context.py). It names this
        # delivery's identity and the source its own Context carries, which is the string the
        # delivery site opened the frame with, so a trap's own dart and an area's own damage keep
        # that hazard; any other source committing inside that frame (a Reaction's own return) is a
        # delivery of its own and inherits none of it. The frame is put back with the type for the
        # same nested-damage reason.
        previous_source = damage_context.open_frame(ctx.engine, ctx.damage_source, continues=_delivery_source(ctx))
        try:
            # An area rolls its damage ONCE for every creature in it, so a bound rider that names one
            # creature cannot live in that shared roll; it is added to that one subject's amount here,
            # after the roll and before the commit (combat/roll_modifiers.deliver_to_recipient).
            from .roll_modifiers import deliver_to_recipient
            bonus = deliver_to_recipient(ctx, subject, amount)
            if type(bonus) is int:
                amount += bonus
            if amount and not ctx.attack_damage_context:
                from .wheel_moves import heat
                amount += heat(ctx, subject, damage_type)
            # Reduce the combined amount once, preserving rounding and the shared cached roll.
            amount //= divisor
            if ctx.origin_save and ctx.origin_save.get("heal_instead") and not ctx.failed_save:
                ctx.engine._heal(subject, amount, ctx.source, ctx.origin_save["heal_instead"], notify_healed=True)
                return
            provenance = ctx.attack_damage_context
            # Inherited hit metadata belongs only to its original packet.
            # A named bonus can replace the action (Demon Mark, Forms, etc.);
            # that separate damage must not masquerade as the triggering hit.
            if provenance is not None and (
                    provenance.source_id != ctx.damage_source
                    or provenance.attacker_id != ctx.actor.entity_id
                    or provenance.target_id != subject.entity_id):
                provenance = None
            if provenance is not None:
                provenance = replace(provenance, component='rider')
            from .attack_provenance import packet_defenses

            from .save_context import damage_scope

            with packet_defenses(ctx.engine, ctx.attack_defense_spec), damage_scope(ctx, subject):
                ctx.engine._commit_damage(subject, amount, damage_type, ctx.damage_source, ctx.actor.entity_id, ctx.intent,
                    reaction_depth=0, attack_context=provenance, source_flags=ctx.damage_source_flags,
                    pressure_kind=ctx.damage_pressure_kind, damage_label=ctx.damage_label,
                    cover=ctx.damage_cache.pop(("covered", subject.entity_id, damage_type), None))
        finally:
            ctx.engine._typed_pending_damage_type = previous
            ctx.engine._typed_damage_packet = previous_packet
            damage_context.close_frame(ctx.engine, previous_source)
        for event in ctx.engine.events[first_event:]:
            if (event.source_definition_id == ctx.damage_source and event.actor_id == ctx.actor.entity_id
                    and subject.entity_id in event.target_ids):
                event.payload.update(ctx.damage_metadata())
        if not ctx.defer_damage_notifications:
            _notify_damage_dealt(ctx, subject, first_event)
        damaged = any(event.event_type == "DAMAGE_COMMITTED"
                      and event.source_definition_id == ctx.damage_source
                      and event.actor_id == ctx.actor.entity_id and subject.entity_id in event.target_ids
                      and int(event.payload.get("hp_damage") or 0)
                      + int(event.payload.get("temporary_hp_absorbed") or 0) > 0
                      for event in ctx.engine.events[first_event:])
        _after_own_blow(ctx, subject, was_active=True, hp_before=hp_before, damaged=damaged)


def _notify_damage_dealt(ctx: Context, subject: ActorState, first_event: int, last_event: int | None = None) -> None:
    """Report actual damage by this action, including absorbed temporary HP, after reactions, to the judged-wound
    rule of a charm bar its user carries (combat/relations.judged)."""
    last_event = len(ctx.engine.events) if last_event is None else last_event
    amount = sum(int(event.payload.get("hp_damage") or 0) + int(event.payload.get("temporary_hp_absorbed") or 0)
                 for event in ctx.engine.events[first_event:last_event]
                 if event.event_type == "DAMAGE_COMMITTED" and event.source_definition_id == ctx.damage_source
                 and event.actor_id == ctx.actor.entity_id and subject.entity_id in event.target_ids)
    if amount > 0:
        from .relations import judged

        judged(ctx, subject, amount)
        for rule in condition_rules(ctx.actor):
            if rule.get("source_kind") in ctx.action.parameters:
                if divisor := rule.get("drain"):
                    ctx.engine._heal(ctx.actor, amount // divisor, ctx.source, ctx.actor.entity_id, notify_healed=True)
                if effect := rule.get("after_damage"):
                    state(ctx.on_hit_context(subject), effect)
        for secondary, targets in ctx.damage_cache.get("_secondary", ()):
            if ctx.failed_save is not False or secondary["type"] == "damage":
                targets[subject.entity_id] = subject.display_name
        if claimant := ctx.damage_cache.pop(("heal_claimant", subject.entity_id), None):
            ctx.engine._heal(ctx.engine.state.actors[claimant], amount, ctx.source, ctx.actor.entity_id, notify_healed=True)


@contextmanager
def _defeat_chain(ctx: Context):
    """Share notifications across effects, after-hit riders and reaction damage.

    New reaction Contexts join the engine's active chain. Only its outermost
    damage/effect resolver clears it, including when a consent preview raises.
    This is transient resolution state; nothing is stored in a saved fight.
    """
    previous = getattr(ctx.engine, "_typed_defeat_chain", None)
    scope = previous if previous is not None else ctx.defeat_notification_scope
    local_scope = ctx.defeat_notification_scope
    ctx.defeat_notification_scope = scope
    ctx.engine._typed_defeat_chain = scope
    try:
        yield
    finally:
        ctx.defeat_notification_scope = local_scope
        if previous is None:
            ctx.engine.__dict__.pop("_typed_defeat_chain", None)
            scope["drop"].clear()
            scope["own_kill"].clear()


# ----------------------------------------------------------------- one resolution "moment"
# A moment is one player-visible resolution: an action, a save, a zone pulse or a reaction.
# Nested damage, on-hit riders and reaction prompts all resolve inside the same moment, and
# like ``_defeat_chain`` only the outermost ``run_effects`` opens and closes it.
#
# Once-per-turn riders spend their allowance per turn, and the turn is identified by
# ``round:slot:current actor:turns_started`` (see ``_on_hit_bonuses``). That identity is
# mutable while a resolution is still in flight -- a reaction that grants an isolated turn,
# or an advance of the initiative slot between two damage components of one hit -- so the
# turn flag alone let the same rider fire twice on one target inside a single moment
# (Demon Mark's "once per turn when you damage it, add Proficiency Bonus to the damage").
# A rider also records the moment it fired in, keyed by target, so one moment can never
# spend it twice on the same creature while several distinct creatures may each trigger it.
# The record is transient resolution state and is never stored in a saved fight.
@contextmanager
def _moment_scope(ctx: Context):
    engine = ctx.engine
    if getattr(engine, "_typed_moment", None) is not None:
        yield  # a nested resolution shares the moment already in flight
        return
    engine._typed_moment = set()
    try:
        yield
    finally:
        engine.__dict__.pop("_typed_moment", None)


def _moment_already_spent(engine: Any, actor_id: str, key: str, target_id: str) -> bool:
    """True when this rider already fired on this target during the moment in flight.

    False outside a moment (``_on_hit_bonuses`` reached without a resolution scope), where
    the per-turn flag alone governs. Only ever withholds a rider: it can never let one
    fire that the turn flag had already spent.
    """
    moment = getattr(engine, "_typed_moment", None)
    if moment is None:
        return False
    spent = (actor_id, key, target_id)
    if spent in moment:
        return True
    moment.add(spent)
    return False


def _credit_components(ctx, spec, first):
    """Credit the type's defended share to each addition, with the base hit keeping rounding."""
    for event in ctx.engine.events[first:]:
        data = event.payload
        if event.event_type != "DAMAGE_COMMITTED" or data.get("hit_roll_id") != ctx.attack_damage_context.roll_id:
            continue
        parts = data["damage_components"]
        defended = {p["damage_type"]: p["amount"] for p in data["defended_components"]}
        total = sum(defended.values())
        for part, (source, cache) in zip(parts[1:], spec.pop("component_sources")):
            kind = part["damage_type"]
            gross = sum(p["amount"] for p in parts if p["damage_type"] == kind)
            share = data["reduced_to"] * defended.get(kind, 0) * part["amount"] // max(1, total * gross)
            part.update(source_id=source, dealt=share)
            cache["own_dealt"] = share
        return


def _own_hit(ctx, target, ranged, *, adding=False):
    from . import typed_reactions
    spec = ctx.attack_defense_spec
    typed_reactions.on_own_event(ctx.engine, ctx.actor, target, "own_hit", ranged=ranged,
        strike=ctx.typed if ctx.typed.get("weapon_source_id") else None,
        accept=lambda row: row["feature_id"] != ctx.typed.get("included_hit") and
            (not spec or spec.get("damage") is None or adding == any(e.get("type") == "extra_damage" for e in row["effects"])),
        source_id=ctx.source, action_name=ctx.action.display_name, critical=ctx.critical_hit,
        damage_type=spec["damage_type"] if adding else _inherited_damage_type(ctx, target),
        hit=ctx if adding else None)


def _after_own_blow(ctx: Context, subject: ActorState, *, was_active: bool,
                    hit: bool = False, ranged: bool | None = None, hp_before: int = 0,
                    damaged: bool = False) -> None:
    from .hit_settlement import consequence
    def settled():
        with _defeat_chain(ctx):
            _after_own_blow_in_chain(ctx, subject, was_active=was_active, hit=hit, ranged=ranged,
                                     hp_before=hp_before, damaged=damaged)
    consequence(ctx, settled)


def _after_own_blow_in_chain(ctx: Context, subject: ActorState, *, was_active: bool,
                             hit: bool = False, ranged: bool | None = None, hp_before: int = 0,
                             damaged: bool = False) -> None:
    """The actor's own hit or kill, for
    generation triggers such as "after you hit a hostile creature" or "when you reduce a creature to 0 HP".

    ``damaged`` is opt-in from a delivery's positive committed HP/temporary-HP loss.
    A missed attack supplies neither hit nor damaged; damage without an attack supplies only damaged.
    """
    if subject is None or ctx.engine.state.terminal_result is not None:
        return
    fresh_zero = was_active and hp_before > 0 and subject.current_hp == 0
    if fresh_zero:
        # "When it drops to 0 HP" watches the marked creature whoever brings it down
        # (an ally's kill granted Demon Mark's marker no Devoured Essence).
        if subject.entity_id not in ctx.defeat_notification_scope["drop"]:
            ctx.defeat_notification_scope["drop"].add(subject.entity_id)
            run_kill_watches(ctx.engine, subject)
            from . import typed_reactions

            typed_reactions.on_creature_event(ctx.engine, subject, "any_drop_to_zero", by=ctx.actor,
                                              source_id=ctx.source)  # "a creature within 60 feet drops to 0"
    if subject.team_id == ctx.actor.team_id:
        return
    from . import typed_reactions

    if damaged and not hit and was_active and not ctx.damage_cache.get("_bonus"):
        # Damage without an attack (save, zone, etc.) can trigger damage riders too.
        # An attack miss also calls this helper with hit=False, but supplies no damage.
        # Only a positive committed packet, including temporary HP loss, grants this trigger.
        _on_hit_bonuses(ctx, subject, {}, "", damage_only=True)
    if hit:
        from . import effect_endings
        from .condition_requirements import remove_instance

        for held, rule in condition_rule_instances(ctx.actor, engine=ctx.engine):
            if rule.get("until_hit"):
                remove_instance(ctx.engine, ctx.actor, held.instance_id, "SPENT")
        effect_endings.break_cracked(ctx.engine, subject)
        _own_hit(ctx, subject, ranged)
        from .field_pickups import hit as field_hit
        field_hit(ctx, subject)
        typed_reactions.on_creature_event(ctx.engine, subject, "creature_hit", by=ctx.actor, ranged=ranged, source_id=ctx.source, critical=ctx.critical_hit,
                                          roll_id=(ctx.attack_result or {}).get("roll_id"),
                                          amount=max(0, hp_before - subject.current_hp))
    if fresh_zero and subject.entity_id not in ctx.defeat_notification_scope["own_kill"]:
        ctx.defeat_notification_scope["own_kill"].add(subject.entity_id)
        typed_reactions.on_own_event(ctx.engine, ctx.actor, subject, "own_kill", source_id=ctx.source,
                                    action_name=ctx.action.display_name, damage_type=_inherited_damage_type(ctx, subject))


def run_kill_watches(engine: Any, fallen: ActorState) -> None:
    """Every "when it drops to 0 HP" watch bound to ``fallen``, whoever holds it."""
    for watcher in list(engine.state.actors.values()):
        for mid, modifier in list(watcher.modifiers.items()):
            if modifier.target_field != "typed_watch" or mid not in watcher.modifiers:
                continue
            kind, bound, evidence = (str(modifier.value).split("|", 2) + ["", ""])[:3]
            if kind != "own_kill" or bound != fallen.entity_id:
                continue
            del watcher.modifiers[mid]  # nothing left to watch
            engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=watcher.entity_id,
                                 target_ids=(watcher.entity_id,), payload={"modifier_id": mid, "reason": "CONSUMED"})
            _run_watched(engine, watcher, fallen, modifier.source_definition_id, evidence)


def damage_effect_context(ctx: Context, effect: dict[str, Any]) -> Context:
    """Packet metadata shared by full and save-for-half typed damage delivery.

    Explicit producer kinds are preserved, including unknown kinds. Soul Drain
    and Returning Source Guard use the drain contract; ordinary rows are inert.
    """
    ctx = replace(ctx, damage_label=effect.get('damage_label') or ctx.effect_source)
    delivery = replace(ctx, damage_source_flags=(*ctx.damage_source_flags, *(flag for flag in ('bypass_temporary_hp', 'unreducible') if effect.get(flag) is True)))
    if effect.get('pressure_kind') is not None:
        kind = effect['pressure_kind']
        if not isinstance(kind, str) or not kind:
            raise ValueError('Damage pressure_kind must be an explicit nonempty name')
        delivery = replace(delivery, damage_pressure_kind=kind)
    return delivery


def _partner_share(ctx, target, amount, kind, row):
    from .save_context import pick
    from .target_knowledge import can_see
    engine, actor = ctx.engine, ctx.actor
    pairs = [(friend, foe) for friend in engine.state.actors.values()
             if friend.active and friend is not actor and friend.team_id == actor.team_id
             and engine._distance_actor_to_actor(actor, friend) <= row["range_ft"] and can_see(engine, actor, friend)
             for foe in engine.state.actors.values() if foe.active and foe is not target and foe.team_id != actor.team_id
             and engine._distance_actor_to_actor(friend, foe) <= 5]
    if not pairs or amount < 2:
        return amount
    options = {str(i): f"{friend.display_name} → {foe.display_name}" for i, (friend, foe) in enumerate(pairs)}
    chosen = pick(engine, actor, "partner", ctx.action.display_name, list(options), labels=options, subject=target, preferred=["0"])
    if not chosen:
        return amount
    friend, foe = pairs[int(chosen[0])]
    share = int(pick(engine, actor, "share", "Damage for the second target", [str(i) for i in range(1, amount)],
                     subject=foe, preferred=[str(amount // 2)], optional=False)[0])
    _deal(replace(ctx, actor=friend, target=foe, targets=[foe], attack_damage_context=None), foe, share, kind)
    for other in (target, foe):
        run_effects(ctx.on_hit_context(other), row.get("on_split", []))
    run_effects(ctx.on_hit_context(friend), row["partner"])
    return amount - share


def block_damage(ctx: Context, effect: dict[str, Any]) -> None:
    if effect.get("hp_remainder") or effect.get("current_hp"):
        amount = ctx.target.current_hp
        if unit := effect.get("hp_remainder"):
            amount %= unit
        if not amount:
            return
        effect = {**effect, "flat": amount}
    if effect.get("leap_ft"):
        from .save_context import pick_creature
        other = pick_creature(ctx, "leap", effect["leap_ft"], enemy_of=ctx.target, optional=False)
        if not other:
            return
        ctx = replace(ctx, target=other, targets=[other], attack_damage_context=None)
    if effect.get("type") == "extra_damage":
        require_on_hit(effect, ctx.source)
    if name := effect.get("per_mark"):  # so much for each of the user's marks on it, or ("borne_by": "self") on the user itself
        from .mark_limits import count
        number = count(ctx.engine, ctx.actor, ctx.actor if effect.get("borne_by") else ctx.target, name)
        if not number:
            return
        dice, formula = effect.get("dice") and _effect_dice(ctx, effect), effect.get("formula")
        effect = {**effect, "flat": number * int(effect.get("flat") or 0), **({"dice": {**dice, "count": number * dice["count"]}, "dice_by_cl": None} if dice else {}),
                  **({"formula": f"{number}*{formula}"} if formula else {})}
    per_fight = effect.get("once_per_fight")
    if per_fight:  # a turn flag with "_round_" in its key survives turn resets: once per fight (Hidden Method)
        flag = f"typed_round_once:{per_fight}"
        if ctx.actor.turn_flags.get(flag):
            return
        ctx.actor.turn_flags[flag] = True
    once = effect.get("once_per_turn")
    if once:  # Explicit per-turn gates clear at the start of every creature's turn.
        flag = f"typed_once_turn:{once}"
        if ctx.actor.turn_flags.get(flag):
            return
        ctx.actor.turn_flags[flag] = True
    from .creature_types import for_kind

    if effect.get("hit_dice"):
        return _spent_die_damage(ctx, effect)
    shared = None if effect.get("dice_for_kind") else damage_roll(ctx, effect)
    if effect["type"] == "extra_damage" and (strike := ctx.damage_cache.get("turn_hit")):
        amount, damage_type = shared or damage_roll(ctx, effect)
        dice = strike["damage"]
        strike["damage"] = dice.model_copy(update={"modifier": dice.modifier + amount})
        return
    subjects = effect_subjects(ctx, effect, harmful=True)
    with simultaneous(ctx, subjects):
        for subject in subjects:
            delivery = damage_effect_context(ctx, effect)
            amount, damage_type = shared or damage_roll(replace(ctx, target=subject), effect)
            dealt = for_kind(ctx, effect, subject, amount)
            if share := effect.get("partner_share"):
                dealt = _partner_share(delivery, subject, dealt, damage_type, share)
            if other := effect.get("split_with"):
                _deal(delivery, subject, dealt // 2, other.upper(), divisor=ctx.damage_divisor)
                dealt -= dealt // 2
            _deal(delivery, subject, dealt, damage_type, divisor=ctx.damage_divisor)


def _spent_die_damage(ctx: Context, effect: dict[str, Any]) -> None:
    """"Expend one Hit Die and roll it": the target takes "times" the number as more damage; "recoil": the user takes the
    number itself, which nothing reduces or prevents. No Hit Die left: nothing happens."""
    rolled = _spent_hit_dice(ctx, effect, ctx.actor, "HIT_DIE")
    if not rolled:
        return
    targets = effect_subjects(ctx, effect, harmful=True)
    choices = damage_choices(effect)
    kind = str(owner_damage_type(ctx, effect, choices, targets) or choices[0]).upper()
    for subject in targets:
        _deal(damage_effect_context(ctx, effect), subject, rolled * effect.get("times", 1), kind)
    if effect.get("recoil"):
        _deal(damage_effect_context(ctx, {**effect, "unreducible": True}), ctx.actor, rolled, kind)


def _sustainers(ctx: Context, subject: ActorState) -> list[ActorState]:
    """Creatures that sustain ``subject``: the caster whose held effect it carries, and the owner or summoner of a summon.

    Read from existing state only: a held condition's ``source_actor_id`` (combat/concentration) and a summon's
    ``owner_id``. This reads the actor link, not ``summons.owned_by`` (which keys on the summon record's ``owner`` and
    lists a summoner's creatures, the inverse), so a summon is sustained by its owner on the actor it sits on.
    """
    found: dict[str, ActorState] = {}
    for condition in subject.conditions.values():
        caster = ctx.engine.state.actors.get(condition.source_actor_id)
        if caster is not None and caster is not subject:
            found.setdefault(caster.entity_id, caster)
    if subject.summon is not None and subject.owner_id:
        owner = ctx.engine.state.actors.get(subject.owner_id)
        if owner is not None and owner is not subject:
            found.setdefault(owner.entity_id, owner)
    return list(found.values())


def block_sustainer_damage(ctx: Context, effect: dict[str, Any]) -> None:
    """Ruin damage (Proficiency Bonus d10) to each visible sustainer of the failed subject within range.

    "Visible" is ``sight_only`` hidden_from: a sustainer the user cannot see (darkness or a cloud from the user) takes
    nothing, which reads the printed "visible caster" as visible to the one using the technique.

    Runs on a failed save, so ``ctx.targets`` is the failed subject (block_save binds it). Ruin dealt to a creature is
    Force (combat/unmaking.py: "Ruin damage is Force here"), so the sustainer resists it like the rest of the printed
    Ruin; only Ruin self-damage ("RUIN") is unresistable.
    """
    from .zones import hidden_from

    from_ft = int(effect.get("range_ft", 0) or 0)
    for subject in ctx.targets:
        for sustainer in _sustainers(ctx, subject):
            if not sustainer.active or hidden_from(ctx.engine, ctx.actor, sustainer, sight_only=True):
                continue
            if from_ft and ctx.engine._distance_actor_to_actor(subject, sustainer) > from_ft:
                continue
            spec = ctx.dice({"count_formula": "pb", "sides": 10})
            amount = _roll(ctx, spec, "DAMAGE", damage_label="Ruin")
            delivery = damage_effect_context(ctx, effect)
            _deal(delivery, sustainer, amount, "FORCE", divisor=ctx.damage_divisor)


def block_half_damage(ctx: Context, effect: dict[str, Any]) -> None:
    """Handled by block_save and block_attack: a successful save halves the failed branch's damage, a miss the hit's.
    ``effects`` names the damage to halve when the failed branch only deals it later ("half of one tick")."""
    if effect.get("effects"):
        run_effects(replace(ctx, damage_divisor=2), effect["effects"])


def _gated_damage(row: dict[str, Any]) -> dict[str, Any] | None:
    """A gate (an "if_..." row) with only the damage it holds; None when it holds none."""
    kept = []
    for inner in row.get("effects") or []:
        if str(inner.get("type")).startswith("if_"):
            inner = _gated_damage(inner)
        elif inner.get("type") not in ("damage", "extra_damage"):
            continue
        if inner:
            kept.append(inner)
    return {**row, "effects": kept} if kept else None


def _half_save_damage(ctx: Context, effects: list[dict[str, Any]], *, success_effects: list[dict[str, Any]] = ()) -> None:
    """Save-for-half and failed Evasion preserve normal dispatch for relocated bonuses.

    Scale delivery, not the row or cached roll: mixed area outcomes share the full roll.
    Unmarked historical base rows keep their existing direct save resolution.
    """
    from .creature_types import for_kind
    from .effect_eligibility import damage_bonus_available

    explicit_groups = {row.get("damage_bonus_group") for row in success_effects if row.get("damage_bonus_group")}
    # {"type": "half_damage", "minimum": {"count": 4, "sides": 10}}: "half damage (minimum 4d10)"
    least = next((row["minimum"] for row in success_effects if row.get("type") == "half_damage" and row.get("minimum")), None)
    for row in effects:
        # An explicitly delivered success outcome owns that bonus packet; the
        # half-damage marker must not deliver the same grouped roll a second time.
        if row.get("damage_bonus_group") in explicit_groups:
            continue
        # Damage behind a gate ("+4d10 vs Unclean") is part of the same save packet: its damage runs through the gate at
        # half, in fail-branch order, so a gate placed before the base damage reads the target's state before the damage.
        if str(row.get("type")).startswith("if_"):
            gated = _gated_damage(row)
            if gated:
                run_effects(replace(ctx, damage_divisor=2), [gated])
            continue
        # extra_damage is dispatched by the same block_damage as damage, so a
        # successful save owes it half too (forge-design converted saves carry
        # portable extra-damage payloads; no authority row pairs it with
        # half_damage today, so existing records are unaffected).
        if row.get("type") not in ("damage", "extra_damage"):
            continue
        if row.get("damage_bonus_packet") or row.get("bypass_temporary_hp"):
            run_effects(replace(ctx, damage_divisor=2), [row])
        elif damage_bonus_available(ctx, row):
            amount, damage_type = damage_roll(ctx, row)
            if least:
                floor = ctx.formula(least) if isinstance(least, str) else damage_roll(ctx, {**row, "dice": least})[0]
                amount = max(amount, 2 * floor)
            delivery = damage_effect_context(ctx, row)
            _deal(delivery, ctx.target, for_kind(ctx, row, ctx.target, amount), damage_type, divisor=2)


def _without_save_damage(effects: list[dict[str, Any]], kinds: list[str] | None = None) -> list[dict[str, Any]]:
    """A copy of a save branch with its damage rows removed (a save_damage_scale "none"
    outcome): non-damage consequences keep their rows and order, nested branch lists included."""
    kept = []
    for row in effects or []:
        if not isinstance(row, dict) or (row.get("type") in ("damage", "extra_damage") and (
                not kinds or set(str(kind).lower() for kind in row.get("damage_types") or []) & set(kinds))):
            continue
        copied = dict(row)
        for key, value in row.items():
            if isinstance(value, list) and value and all(isinstance(item, dict) and "type" in item for item in value):
                copied[key] = _without_save_damage(value, kinds)
        kept.append(copied)
    return kept


def _size_purposes(effects: list[dict[str, Any]]) -> set[str]:
    from .dynamic_size import purposes_of

    return purposes_of(effects)


def _size_waived(ctx: Context, creature: ActorState, role: str) -> bool:
    from .source_compilation import size_protection_ignored

    return role == "resist" and creature is not ctx.actor and size_protection_ignored(ctx.engine, ctx.actor, creature)


def _size(ctx: Context, actor: ActorState, role: str, purposes: set[str]) -> int:
    """A creature's size in squares for one size limit: its footprint width plus any "count as N sizes larger" that applies
    (the size_steps hook). No purposes, or no step, = the plain footprint width."""
    if not purposes:
        return int(ctx.engine._footprint(actor).width_cells)
    if _size_waived(ctx, actor, role):
        return 1
    from .dynamic_size import cells

    return cells(ctx.engine, actor, role, set(purposes))


def _size_rank(ctx: Context, actor: ActorState, role: str, purposes: set[str]) -> int:
    from .dynamic_size import rank
    return 0 if _size_waived(ctx, actor, role) else rank(ctx.engine, actor, role, set(purposes))


def size_rank(ctx: Context, creature: ActorState, role: str, effect: dict[str, Any]) -> int:
    """Public relative-category comparison, preserving qualified size steps."""
    purposes = _size_purposes([effect]) if effect else {"comparison"}
    return _size_rank(ctx, creature, "act" if role == "actor" else "resist", purposes)


def size_width(ctx: Context, creature: ActorState, role: str, effect: dict[str, Any]) -> int:
    """Public compatibility helper for Sumo/Elephant size comparisons.

    All size steps use the documented engine/role/purposes hook. Empty effect
    comparisons retain physical size grants, without inventing a shove/grapple.
    """
    purposes = _size_purposes([effect]) if effect else {"comparison"}
    return _size(ctx, creature, "act" if role == "actor" else "resist", purposes)


def save_causes(ctx: Context, against: set[str], categories: list[str] | None) -> set[str]:
    """What a save is against besides the conditions it names: the Aspect that forces it ("disease", "poison", "dream"), the
    save's own ``save_categories`` ("curse"), and "poison" or "disease" when failing it poisons or sickens the body."""
    from .typed_reactions import _typed

    aspect = str(_typed(ctx.engine, ctx.source).get("aspect") or "").rsplit(".", 1)[-1]
    return {aspect.removesuffix("s")} - {""} | set(categories or ()) \
        | ({"poison"} if against & {"poisoned", "poison"} else set()) | ({"disease"} if "diseased" in against else set())


def _weakest(engine: Any, subject: ActorState, choice: str) -> tuple[str, ...]:
    """("WEAKEST",) for a save with the creature's lowest ability, while a roll record names it."""
    if not any("WEAKEST" in ((held.data or {}).get("against") or ()) for held in subject.conditions.values()):
        return ()

    marks = {code: ability_modifier(subject, code, engine=engine) or 0 for code in ("STR", "DEX", "CON", "INT", "WIS", "CHA")}
    return ("WEAKEST",) if marks[choice.upper()[:3]] == min(marks.values()) else ()


def typed_save_modifiers(ctx: Context, subject: ActorState, choice: str,
                         fail_effects: list[dict[str, Any]], success_effects: list[dict[str, Any]], *, categories: list[str] | None = None):
    """Shared pending-save modifiers/metadata for block saves and defending contests."""
    from . import typed_reactions

    pending_rows = list(walk_effects(fail_effects))
    named = {row["condition"].lower() for row in pending_rows if row.get("type") in {"condition", "ongoing"}
             and row.get("condition") not in (None, "", "none")}
    spatial = any(r.get("applies_to") == "target" and (r.get("type") == "spatial_absence" or
                  (r.get("type") == "teleport" or r.get("type") == "movement" and r.get("mode") == "teleport")
                  and r.get("unwilling") is not False) for r in pending_rows)
    held_rules = [row.get("rule") or rules()["conditions"].get(str(row.get("condition") or "").lower()) or {}
                  for row in pending_rows if row.get("type") in {"condition", "ongoing"}]
    does = named | {"reaction_denied" for row in pending_rows if row.get("type") == "reaction_denied"} \
        | {"core_suppression" for row in pending_rows if row.get("type") == "suppress_system" and set(row.get("of") or ["all"]) & {"golden_core", "golden_core_form", "all"}} \
        | {"resources_barred" for row in pending_rows if row.get("type") == "suppress_system"} \
        | {"resources_barred" for rule in held_rules if rule.get("no_cp_spend")} \
        | {"speed_reduced" for row in pending_rows if row.get("type") == "speed" and (
            row.get("halved") or row.get("becomes") is not None or int((row.get("amount") if row.get("amount") is not None else row.get("flat")) or 0) < 0)}
    against = named | {"forced_movement" for row in pending_rows if row.get("type") == "forced_movement"} \
        | {str(kind).lower() for row in pending_rows if row.get("type") == "damage" for kind in row.get("damage_types") or []}
    causes = save_causes(ctx, against, categories)
    area = ctx.damage_cache.get("_delayed_zone")
    if not (typed_reactions._counts_as_mundane(ctx.engine, ctx.typed, ctx.actor.entity_id, ctx.source, subject)
            or area is not None and area.owner_id == "map"):
        causes |= {"supernatural"}  # an ability, treasure or enchanted thing forces it
    against |= causes
    typed_reactions.on_creature_event(ctx.engine, ctx.actor, "save_forced", target=subject, source_id=ctx.source,
                                      ability=choice.upper(), against=against)
    shaped = typed_reactions.on_d20_pending(ctx.engine, subject, "save", ability=choice, conditions=does, opponent=ctx.actor)
    from . import pressure
    if pressure.save_advantage(ctx.engine, subject, choice, against | does):
        shaped = {**shaped, "modes": [*shaped["modes"], "ADVANTAGE"]}  # Tempered Flesh, Meridian Reinforcement
    from .relations import fragile_damaging_save
    from .path_numbers import consume_next_save, save_mode as path_save_mode
    from .technique_interception import save_mode as pending_save_mode
    from .effect_eligibility import save_mode as resisted_save_mode
    from .recipient_choices import save_traits
    from .save_adjustments import save_against, save_bonus_rolls

    # A damage row whose type is already fixed ("damage_types" holds one) is named to the plug-ins as "damage:<type>"
    # (Grounding Breath: saves against lightning or thunder damage); a row that still chooses its type is not.
    plug_in_named = does | causes | ({"forced_movement"} if any(row.get("type") == "forced_movement" for row in pending_rows) else set()) \
        | ({"damaging_save"} if has_damage([*fail_effects, *success_effects]) else set()) \
        | ({"technique", "aspect:" + ctx.typed["aspect"].rsplit(".", 1)[-1]} if ctx.typed.get("aspect") else set()) \
        | {f"damage:{str(row['damage_types'][0]).lower()}" for row in pending_rows
           if row.get("type") == "damage" and len({str(kind).lower() for kind in row.get("damage_types") or []}) == 1}
    plug_in_named.update(row["save_category"] for row in pending_rows if row.get("save_category"))
    # Explicit printed save provenance; absent metadata retains legacy semantics.
    if categories is not None:
        if not isinstance(categories, list) or any(not isinstance(tag, str) or not tag for tag in categories):
            raise ValueError("save_categories must be a list of nonempty strings")
        plug_in_named |= {"category:" + tag for tag in categories}
    # Explicit packet producers describe the pressure this save resists. A
    # school, damage type, action name or unrelated owned talent is not proof.
    plug_in_named |= {'pressure:' + row['pressure_kind'] for row in pending_rows
                      if row.get('type') in {'damage', 'extra_damage'}
                      and isinstance(row.get('pressure_kind'), str) and row['pressure_kind']}
    if spatial:
        plug_in_named.add("unwilling_spatial_transport")
    if area is not None or (ctx.typed.get("area") or {}).get("size_ft"):
        plug_in_named.add("area")
    if area is not None and area.owner_id == "map":
        plug_in_named.add("map:" + area.trigger_profile["terrain"][0])  # the map's own burning ground, not somebody's area
    # Foundation vessel passives (Moon-Mirror Soul Vessel, Bitter Heartfire Vessel): Advantage
    # against hostile pressure naming one of the row's causes. The named causes are this save's
    # condition names, its printed categories and its fixed damage type, as plug_in_named names
    # them (combat/typed_reactions.py vessel_save_advantage strips the category:/damage: prefixes).
    if "ADVANTAGE" not in shaped["modes"] and typed_reactions.vessel_save_advantage(
            ctx.engine, subject, choice,
            plug_in_named | named | ({str(tag).lower() for tag in categories} if isinstance(categories, list) else set()),
            ctx.actor):
        shaped = {**shaped, "modes": [*shaped["modes"], "ADVANTAGE"]}
    support_sources = []
    ctx.save_support_sources = support_sources
    # The save's own readers: a charm bar broken by a damaging save, Exhaustion, a path's save Advantage and next-save
    # bonus, a pending technique's save mode, Resist Ability, a rider's save traits, stored save_against grants and
    # save_bonus conditions. Each answers None or {"bonus", "modes"}.
    warning = max((rule["bonus"] for rule in condition_rules(subject) if rule.get("warned") == ctx.source), default=0)
    extras = ({"bonus": warning}, fragile_damaging_save(ctx, subject, choice, plug_in_named),
              _exhaustion_save_penalty(ctx, subject, choice, plug_in_named),
              path_save_mode(ctx, subject, choice, plug_in_named),
              consume_next_save(ctx, subject, choice, plug_in_named),
              pending_save_mode(ctx, subject, choice, plug_in_named),
              resisted_save_mode(ctx, subject, choice, plug_in_named),
              save_traits(ctx, subject, choice, plug_in_named),
              save_against(ctx, subject, choice, plug_in_named),
              save_bonus_rolls(ctx, subject, choice, plug_in_named))
    for extra in extras:
        if extra is None:
            continue
        shaped = {**shaped, "bonus": int(shaped["bonus"]) + int(extra.get("bonus") or 0), "modes": [*shaped["modes"], *(extra.get("modes") or [])]}
    # A condition rule's printed save penalty (typed_conditions.json) is read once here, like the extras above.
    shaped = {**shaped, "bonus": int(shaped["bonus"]) + eased(ctx.engine, subject, condition_save_penalty(subject, ctx.numbers))}
    # Freeze only this save's real reader contributions. Nested/subsequent saves
    # receive their own list, and final outcome subscribers receive no guesses.
    ctx.save_support_sources = support_sources
    return shaped, named, plug_in_named, against


def settle_typed_save(ctx: Context, subject: ActorState, choice: str, roll: RollRecord | None, failed: bool,
                      named: set[str], plug_in_named: set[str], against: set[str], *, after_failure=None) -> tuple[bool, RollRecord | None]:
    """Notify the staged save outcome, then settle any later reaction override.

    Return both the settled outcome and effective roll so downstream consequences
    use the same post-adjustment total that settlement evaluated.

    Native d20 rewrites may already have forced the outcome without changing
    the roll total. Consume that receipt before outcome-dependent listeners;
    listeners may still stage a new override during ordinary save reactions.
    """
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_typed_roll_outcome")
    from . import typed_reactions, pressure
    from .save_adjustments import free_pressure_on_a_failed_save

    override = (getattr(ctx.engine, "_typed_roll_outcome", None) or {}).pop(subject.entity_id, None)
    forced = override in ("success", "failure")
    if forced:
        failed = override == "failure"
    typed_reactions.after_d20(ctx.engine, subject, "save", success=not failed, natural=getattr(roll, "natural_result", None),
                              other=ctx.actor, ability=choice, conditions=plug_in_named, source_id=ctx.source)
    # The save's own source names the cause ("against your Beauty talent"): the on_event seam reads it.
    pending = {"roll": roll, "dc": ctx.save_dc, "after_failure": after_failure} if failed and roll and not forced else None
    typed_reactions.on_creature_event(ctx.engine, subject, "creature_save_failed" if failed else "creature_save_succeeded",
                                      source_id=ctx.source, via=ctx.damage_source, by=ctx.actor, ability=choice, against=against, pending_save=pending)
    if pending and pending.get("escape_area") and ctx.typed.get("area"):
        from .action_geometry import point
        start = point(ctx.engine, ctx.actor)
        aim = ctx.damage_cache.get("_checkpoint_aim") or ctx.intent.destination or start
        if not in_area(ctx.engine, start, aim, subject.position, ctx.typed["area"]):
            return False, None  # left the area: not even the successful save branch
        if pending["escape_area"] == "escape_area":
            pending["roll"] = ctx.engine._roll_save(subject, choice, ctx.save_dc, ctx.source, extra_mode="ADVANTAGE")
    if pending and pending["roll"] is not roll:
        roll = pending["roll"]
        failed = roll.total < ctx.save_dc
    if failed and ctx.typed.get("unarmed_option") and subject.active:
        open_guard(ctx, subject, damaged=False)  # Iron Fist: a failed save against the Grapple or Shove option Opens it
    override = (getattr(ctx.engine, "_typed_roll_outcome", None) or {}).pop(subject.entity_id, None)
    if override == "nothing":
        return False, None  # neither branch of the save: none of it reaches this creature
    forced = forced or override in ("success", "failure")
    if override in ("success", "failure"):
        if failed and override == "success":
            # The original providers did not prevent this failure. An opaque
            # independent rescue cannot inherit their support attribution.
            ctx.save_support_sources = []
        failed = override == "failure"  # R6: Unbroken Brace, Steal the Decisive Moment, Rewrite Fate
    # The final outcome, forced ones included: a failed save's free Spiritual Pressure.
    free_pressure_on_a_failed_save(ctx, subject, choice, plug_in_named, failed)
    return failed, roll


def _prepare_save_operation_choices(ctx: Context, subject: ActorState,
                                    branches: tuple[list[dict[str, Any]], ...]) -> tuple[list[dict[str, Any]], ...]:
    """The save's immediate branches. A printed pre-save movement-mode choice
    (a typed Speed row with movement_mode "choose") is bound through the
    shared Needle choice transport before either outcome runs; any other
    pre-save decision has no option-list provider and cannot resolve (a
    nested save checks its own branches when reached)."""
    choices = {}
    prepared = []
    choice_ctx = replace(ctx, targets=[subject], target=subject, failed_save=None)
    for branch in branches:
        rows = []
        for row in branch:
            marker = row.get("pre_save_choice")
            if marker is None:
                rows.append(row)
                continue
            if (not isinstance(marker, dict) or set(marker) != {"key", "chooser"}
                    or not isinstance(marker["key"], str) or not marker["key"]
                    or marker["chooser"] not in {"actor", "target"}):
                raise ValueError("pre_save_choice requires a nonempty key and actor/target chooser")
            if not (row.get("type") == "speed" and row.get("movement_mode") == "choose"):
                raise ValueError("a pre-save operation requires exactly one option-list provider")
            key = (row.get("type"), marker["key"])
            if key not in choices:
                chooser = ctx.actor if marker["chooser"] == "actor" else subject
                from .movement_speeds import choose_mode
                answers = [choose_mode(choice_ctx, row, chooser)]
                if (len(answers) != 1 or not isinstance(answers[0], list)
                        or any(not isinstance(option, str) or not option for option in answers[0])):
                    raise ValueError("a pre-save operation requires exactly one option-list provider")
                choices[key] = (marker["chooser"], list(answers[0]))
            owner, selected = choices[key]
            if owner != marker["chooser"]:
                raise ValueError("one pre-save choice cannot have different choosers")
            rows.append({**row, "selected_options": list(selected)})
        prepared.append(rows)
    return tuple(prepared)


def block_save(ctx: Context, effect: dict[str, Any]) -> None:
    """``also_linked`` offers this save to the remembered second participant in the same link;
    ``swap_instead`` names a failed-save effect the user may replace with a swap if both fail."""
    subjects = save_subjects(ctx, effect)
    if effect.get("deed"):
        from .dao_image import strike
        return strike(ctx, effect, subjects)
    if group := effect.get('shared_event'):
        # One save for two consequences of this very event; nested and later hits have their own receipt.
        saves = ctx.engine._event_told.setdefault('shared_saves', {})
        key = (ctx.actor.entity_id, ctx.target.entity_id, effect['ability'], group)
        if key in saves:
            failed, roll, dc = saves[key]
            run_effects(replace(ctx, failed_save=failed, save_result=roll, save_dc=dc), effect.get('on_fail' if failed else 'on_success') or [])
            return
    if ctx.actor.conditions and any(subject.team_id != ctx.actor.team_id for subject in subjects):
        from .stealth import break_veil
        break_veil(ctx.engine, ctx.actor, "hostile")
    if effect.get("redirect_to_maker") and subjects:  # the creature causing a held condition saves in the holder's place
        from .save_context import pick
        holder = subjects[0]
        makers = {key: maker for key, held in holder.conditions.items()
                  if held.condition_id.removeprefix("condition:typed.") in effect["redirect_to_maker"]
                  and (maker := ctx.engine.state.actors.get(held.source_actor_id)) and maker.active and maker is not holder}
        if makers and (choice := pick(ctx.engine, ctx.actor, "redirect_to_maker", ctx.action.display_name, list(makers),
                                      labels={key: "Target " + maker.display_name for key, maker in makers.items()}, subject=holder)):
            ctx.damage_cache["redirected"] = holder, choice[0], makers[choice[0]]
            subjects = [makers[choice[0]]]
    if effect.get("also_linked") and subjects:
        from .event_filters import linked
        from .save_context import pick

        other = ctx.engine._event_told.get(effect["also_linked"])
        if other and other.active and linked(ctx.engine, subjects[0], other) and pick(
                ctx.engine, ctx.actor, "also_linked", ctx.action.display_name, ["Include " + other.display_name], subject=other):
            subjects = [*subjects, other]
    from .effect_kinds import SNAPSHOT, snapshot
    if SNAPSHOT not in ctx.damage_cache:  # the attack this save came with has already looked
        snapshot(ctx)
    with simultaneous(ctx, subjects):
        if effect.get("swap_instead") and len(subjects) == 2:
            from .save_context import pick

            later = [row for row in effect["on_fail"] if row["type"] == effect["swap_instead"]]
            failed = []
            _save_each(ctx, {**effect, "on_fail": [row for row in effect["on_fail"] if row not in later]}, subjects, failed)
            if len(failed) == 2 and pick(ctx.engine, ctx.actor, "swap", ctx.action.display_name, ["Swap places"], subject=subjects[0]):
                run_effects(replace(ctx, targets=subjects), [{"type": "swap_places", "with": "second"}])
            else:
                for inner in failed:
                    run_effects(inner, later)
        else:
            _save_each(ctx, effect, subjects)


def _save_each(ctx: Context, effect: dict[str, Any], subjects: list[ActorState], failures: list[Context] | None = None) -> None:
    from .effect_eligibility import eligible

    if effect.get("spare_friends"):
        from .speech import can_hear_from
        friends = {a.entity_id: a.display_name for a in subjects if a.team_id == ctx.actor.team_id}
        if friends:
            spared = save_context.pick(ctx.engine, ctx.actor, "spare", ctx.action.display_name, list(friends), labels=friends,
                                       subject=ctx.actor, maximum=len(friends), choose="Who do you spare?")
            subjects = [a for a in subjects if a.entity_id not in spared]
            for key in spared:
                ally = ctx.engine.state.actors[key]
                if can_hear_from(ctx.engine, ctx.actor, ally, ctx.source):
                    run_effects(replace(ctx, actor=ally, targets=[ally], target=ally), effect["spare_friends"])
    ability = str(effect.get("ability") or "con").upper()
    dc = published_total(ctx.numbers.get("save_dc"), default=10)
    if effect.get("basis"):
        # A printed save DC named by basis ("your Cultivation Save DC"): the general
        # save_dcs seam resolves it from the caster's own sealed numbers, so a typed
        # save never silently falls back to the action's default Save DC.
        from .save_dcs import save_dc as _basis_save_dc

        dc = _basis_save_dc(ctx.engine, ctx.actor, str(effect["basis"]))
    if isinstance(effect.get("dc"), int):  # a printed number
        dc = effect["dc"]
    elif effect.get("dc") == "damage_dealt":  # the higher of 10 or half of what this hit dealt, at most 30
        from .gate2_engine import dealt_since

        dc = min(30, max(10, max((dealt_since(ctx.engine, ctx.actor, one, "ATTACK_ROLLED", ctx.actor) for one in subjects), default=0) // 2))
    from .roll_modifiers import roll_modifiers as held_roll_modifiers

    dc += sum(held["amount"] for held in held_roll_modifiers(ctx.engine, ctx.actor, "save_dc", ctx.source))
    # Keep the declared branches immutable. Marked pre-damage consequences are
    # consumed per recipient below, so an area save cannot consume them for the
    # remaining subjects.
    fail_branch = effect.get("on_fail") or []
    success_branch = [row for row in effect.get("on_success") or [] if row.get("type") != "half_damage" or eligible(ctx, row)]
    fail_effects = fail_branch
    success_effects = success_branch
    halves = any(row.get("type") == "half_damage" for row in success_effects)
    # A rider can owe half on a save even when the ability carrying it owes none.
    half_riders = [row for row in fail_branch if row.get("save_half")]
    ctx.damage_cache.setdefault("_area_targets", list(subjects))
    from .d20_rewrite import grouped_saves
    group = None if ctx.typed.get("weapon") and not ctx.typed.get("delivered_by") else {}
    draws = _draw_saves(ctx, effect, subjects, ability, dc, fail_branch, success_branch, group)
    from .wheel_moves import shared_saves
    results = shared_saves(ctx.engine, grouped_saves(ctx.engine, draws, group))
    _settle_saves(ctx, effect, dc, halves, half_riders, failures, results)


def _draw_saves(ctx, effect, subjects, ability, dc, fail_branch, success_branch, group):
    from .effect_eligibility import unaffected
    from .save_context import target_choice
    from .roll_modifiers import roll_modifiers as held_roll_modifiers
    companion_saves = []
    for subject in subjects:
        if (instead := effect.get("ally_alternative")) and subject.team_id == ctx.actor.team_id and subject is not ctx.actor:
            if _in_state(ctx.engine, ctx.actor, subject, instead["requires"]) and save_context.pick(
                    ctx.engine, subject, "ride", ctx.action.display_name, [instead["label"]], subject=subject, intent=ctx.intent):
                run_effects(replace(ctx, target=subject, targets=[subject]), instead["effects"])
                continue
        fail_effects = fail_branch
        if cut := ctx.typed.get("reaction_damage_cuts", {}).pop(subject.entity_id, 0):
            # Only this recipient's share of the common roll changes, before its save and riders.
            from .damage_cache import effect_cache_key
            packet = next((r for r in fail_branch if r["type"] == "damage"), None)
            if packet:
                amount, kind = damage_roll(ctx, packet)
                if amount <= cut:
                    continue
                reduced = dict(packet)
                ctx.damage_cache[effect_cache_key(ctx.damage_cache, reduced)] = (amount - cut, kind)
                fail_effects = [reduced if r is packet else r for r in fail_branch]
        if effect.get("augment_save"):
            from .pulses import augment
            fail_effects = augment(ctx, subject, fail_branch)
        success_effects = success_branch
        if not subject.active or (ctx.engine.state.terminal_result is not None
                                  and not getattr(ctx.engine, "_final_rider_active", False)):
            continue
        if effect.get("max_size_larger") is not None and size_rank(ctx, subject, "subject", effect) > \
                size_rank(ctx, ctx.actor, "actor", effect) + int(effect["max_size_larger"]):
            continue  # trip, grapple or pull: no more than one size larger than you (2024 grapple and shove)
        if effect.get("max_size_cells") and size_width(ctx, subject, "subject", effect) > int(effect["max_size_cells"]):
            continue  # "One Large or smaller creature" (Weight): a Large creature is 2 squares wide
        if effect.get("min_size_larger") is not None and size_rank(ctx, subject, "subject", effect) <= \
                size_rank(ctx, ctx.actor, "actor", effect) + int(effect["min_size_larger"]) - 1:
            continue  # the other half of a size split: only a creature at least this many sizes larger (Draw the Line's Pull save)
        if _subject_refused(ctx, effect, subject):
            continue
        # "cannot affect creatures immune to the Charmed condition" (Turn the Blade Aside), and a
        # creature that resisted this ability from this user.
        if effect.get("skip_if_immune") and condition_immune(ctx.engine, subject, str(effect["skip_if_immune"])) \
                and not (effect.get("forced_while") and active(ctx.engine, ctx.actor, effect["forced_while"])):  # the caster's state overrules it
            continue
        if unaffected(ctx, subject) is False:
            continue
        # Printed operation choices precede all save decisions/reactions.
        fail_effects, success_effects = _prepare_save_operation_choices(
            ctx, subject, (fail_effects, success_effects))
        # "STR_OR_DEX": the target uses its better one (a 2024 grapple, the rope dart's Grapple); ``worse``: its worse one.
        choice = (min if effect.get("worse") else max)(ability.split("_OR_"), key=lambda option: subject.saving_throws.get(option, 0)) if "_OR_" in ability else ability
        # Opt-in target-owned decisions (a save row's target_choice); unflagged saved actions retain the old selector.
        options = ability.split("_OR_")
        selected = target_choice(ctx, subject, effect, options)
        if selected in options:
            choice = selected
        # "Use Wisdom instead of Strength when resisting forced movement or being knocked Prone": the state's ``save_with``.
        for swap in [rule["save_with"] for rule in condition_rules(subject) if rule.get("save_with")]:
            if choice.upper() in swap["for"] and any(row.get("condition") in swap["against"] or row.get("type") in swap["against"] for row in _walk_rows(fail_branch)):
                choice = swap["use"]
        # Pinning Method: "A creature more than one size larger than you has Advantage on this save."
        bigger = effect.get("advantage_if_larger") is not None and size_rank(ctx, subject, "subject", effect) > \
            size_rank(ctx, ctx.actor, "actor", effect) + int(effect["advantage_if_larger"])
        if effect.get("advantage_if_two_handed"):  # it holds a weapon that takes two hands
            from .carry import weapon_grips
            bigger = bigger or any(int(ctx.engine.action_catalog[key].parameters.get("requires_hands") or 1) == 2
                                   for key in weapon_grips(ctx.engine, subject) if key in ctx.engine.action_catalog)
        # Fists Ring Like Bells: "Creatures already Opened by you have Disadvantage on the saving throw" -- a mark
        # already borne by the subject changes *this* save's mode, the same shape as advantage_if_larger above
        marked_disadvantage = bool(effect.get("disadvantage")) or bool(effect.get("disadvantage_if_marked")) and _bore_mark(ctx, subject, ctx.actor.entity_id, str(effect["disadvantage_if_marked"]))
        if first := effect.get("first_disadvantage"):
            key = f"once_per_round:scene.first_save:{first}"
            marked_disadvantage |= not ctx.actor.turn_flags.get(key)
            ctx.actor.turn_flags[key] = True
        # "Disadvantage on its save if your weapon bears one of your Imbue Mandates": a mark of the user's own on the user.
        marked_disadvantage = marked_disadvantage or (bool(effect.get("disadvantage_if_user_marked"))
                                                      and _bore_mark(ctx, ctx.actor, ctx.actor.entity_id, str(effect["disadvantage_if_user_marked"])))
        # Headsman's Red Line: "Creatures immune to Frightened have Advantage on the saving throw".
        immune_advantage = bool(effect.get("advantage_if_immune")) and condition_immune(ctx.engine, subject, str(effect["advantage_if_immune"]))
        # Dragon-Felling Chop: "If the target is mounted ... it has Disadvantage on the save" (a condition the subject bears, by name).
        marked_disadvantage = marked_disadvantage or (bool(effect.get("disadvantage_if_condition")) and any(
            c.condition_id == f"condition:typed.{effect['disadvantage_if_condition']}" for c in subject.conditions.values()))
        # "Unclean creatures have Disadvantage on the saving throw": a printed creature kind, read by the shared
        # classification in combat/creature_types.py (unlabelled creatures never match). Absent key: unchanged.
        if effect.get("disadvantage_if_lower"):  # "at least 6 CL lower than you has Disadvantage"
            marked_disadvantage = marked_disadvantage or levels_below(ctx, subject) >= effect["disadvantage_if_lower"]
        if effect.get("advantage_if_higher"):
            immune_advantage = immune_advantage or -levels_below(ctx, subject) >= effect["advantage_if_higher"]
        if effect.get("disadvantage_if_kind"):
            from . import creature_types

            marked_disadvantage = marked_disadvantage or creature_types.matches(subject, effect["disadvantage_if_kind"])
        if effect.get("disadvantage_on_critical"):
            hit = ctx.engine.damage_context()
            marked_disadvantage |= ctx.critical_hit or bool(hit and hit.critical and hit.target_id == subject.entity_id)
        if effect.get("disadvantage_if_state"):
            marked_disadvantage = marked_disadvantage or _in_state(ctx.engine, ctx.actor, subject, effect["disadvantage_if_state"])
        if effect.get("advantage_if_state"):
            immune_advantage = immune_advantage or _in_state(ctx.engine, ctx.actor, subject, effect["advantage_if_state"])
        if area := ctx.typed.get("area"):
            from .typed_reactions import on_creature_event
            from .action_geometry import point
            pending = {"dc": dc}
            on_creature_event(ctx.engine, subject, "before_area_save", source_id=ctx.source, by=ctx.actor,
                              ability=choice, pending_save=pending)
            if pending.get("escape_area"):
                start = point(ctx.engine, ctx.actor)
                aim = ctx.damage_cache.get("_checkpoint_aim") or ctx.intent.destination or start
                if not in_area(ctx.engine, start, aim, subject.position, area):
                    continue
                immune_advantage |= pending["escape_area"] == "escape_area"
        shaped, named, plug_in_named, against = typed_save_modifiers(ctx, subject, choice, fail_effects, success_effects, categories=effect.get("save_categories"))
        if effect.get("minus_per_mark"):  # "subtract 1 from the save per Depth Mark"
            from .mark_limits import count as held_marks
            shaped = {**shaped, "bonus": int(shaped["bonus"]) - held_marks(ctx.engine, ctx.actor, subject, effect["minus_per_mark"])}
        # Next-roll records (combat/roll_modifiers.roll_modifiers): a numeric save bonus or penalty
        # and a d20 mode, read at the save's own checkpoint so a menu preview never spends one. A record
        # scoped against another source (or another save category) is left for the save it names.
        for held in held_roll_modifiers(ctx.engine, ctx.actor, "save_dc", ctx.source, target=subject.entity_id, against=plug_in_named):
            shaped = {**shaped, "bonus": int(shaped["bonus"]) - held["amount"]}
        held_modes = []
        for held in held_roll_modifiers(ctx.engine, subject, "save", ctx.source, target=ctx.actor.entity_id,
                                        against={*plug_in_named, choice.upper(), *_weakest(ctx.engine, subject, choice)}):  # "your next Strength or Dexterity save"
            shaped = {**shaped, "bonus": int(shaped["bonus"]) + int(held["amount"])}
            if held.get("on_success"):
                shaped.setdefault("on_success", []).append(held)
            if held["mode"]:
                held_modes.append(held["mode"])
        # A reaction that answered this same technique can grant its printed Advantage/Disadvantage "on the
        # triggering saving throw" (combat/typed_reactions._technique_rows). That grant sits on this
        # activation's typed data for this recipient, so it changes this save only -- not a later save, and not
        # another creature's save from the same technique.
        if (refined := subject.turn_flags.get("once_per_round:refinement")) and refined[0] == "First save":
            held_modes.append("ADVANTAGE")
            subject.turn_flags.pop("once_per_round:refinement")
        granted = (ctx.typed.get("reaction_save_modes") or {}).get(subject.entity_id)
        from .event_filters import _names

        from .attack_modes import next_attack_marks
        for key, mark in next_attack_marks(subject, ctx.actor):
            if mark.get("or_save"):
                from .condition_requirements import remove_instance
                immune_advantage = True
                remove_instance(ctx.engine, ctx.actor, key, ctx.source)
        modes = {*shaped["modes"], *held_modes, *(["ADVANTAGE"] if bigger or immune_advantage else []),
                 *(["DISADVANTAGE"] if marked_disadvantage or subject.entity_id in ctx.typed.get("overlap", ()) else []),
                 *(row["saves_against_it"] for row in condition_rules(ctx.actor) if row.get("saves_against_it")
                   and (not row.get("saves_against_of") or _names(ctx.typed) & set(row["saves_against_of"]))),  # only these of its acts ("grapple", "shove")
                 *([granted] if granted in ("ADVANTAGE", "DISADVANTAGE") else [])}
        if "ADVANTAGE" in modes and any(str(choice).upper() in (row.get("no_save_advantage") or []) for row in condition_rules(subject)):
            modes.discard("ADVANTAGE")  # Meridian Snare's Breath Line: "cannot benefit from Advantage on Constitution saving throws"
        mode = None if len(modes) != 1 else next(iter(modes))
        area = ctx.typed.get("area") or {}
        aim = ctx.damage_cache.get("_checkpoint_aim")
        from .action_geometry import valid, record_for
        origin = record_for(ctx.engine, ctx.actor, ctx.source)
        from .save_context import spatial_context
        outcome_receipt = {}
        save_token = _ACTIVE_SAVES.set((*_ACTIVE_SAVES.get(), (id(ctx.engine), ctx.source, subject.entity_id, outcome_receipt)))
        try:
            roll = ctx.engine._roll_save(subject, choice, dc - int(shaped["bonus"]), ctx.source, extra_mode=mode,
                                        outcome_receipt=outcome_receipt,
                                        checkpoint_context={"actor_id": ctx.actor.entity_id, "effect": effect, "area": area,
                                                            "center": aim.model_dump(mode="json") if aim else None,
                                                            **({"effect_origin": origin} if origin else {}),
                                                            **({"save_geometry": ctx.save_geometry} if ctx.save_geometry is not None else {})},
                                        roll_context={**spatial_context(ctx), "save_group": group, "companion_saves": companion_saves, "source_actor_id": ctx.actor.entity_id, "named": sorted(str(n) for n in plug_in_named), "save_modes": sorted(modes),
                                                      "save_damage_at_stake": any(row.get("type") in ("damage", "extra_damage")
                                                                              for row in _walk_rows([*fail_effects, *success_effects]))},
                                        defer_save_settlement=True)
        finally:
            _ACTIVE_SAVES.reset(save_token)
        if roll is None:
            continue
        companion_saves.append((subject.entity_id, roll.natural_result))
        yield subject, choice, shaped, named, plug_in_named, against, area, outcome_receipt, fail_effects, success_effects, roll, ctx.save_support_sources


def _settle_saves(ctx, effect, dc, halves, half_riders, failures, results):
    from . import typed_reactions
    for subject, choice, shaped, named, plug_in_named, against, area, outcome_receipt, fail_effects, success_effects, roll, support in results:
        ctx.save_support_sources = support
        failed = roll.total < dc - int(shaped["bonus"])
        # Native forced success can raise the returned total to the DC.
        # Credit support only if it helped the original numeric save,
        # just as for later typed overrides and Concentration settlement.
        if not failed and outcome_receipt.get("total_before_outcome", roll.total) < dc - int(shaped["bonus"]):
            ctx.save_support_sources = []
        after_failure = []
        failed, roll = settle_typed_save(replace(ctx, save_effect=effect, save_dc=dc - int(shaped["bonus"])), subject, choice, roll, failed, named, plug_in_named, against, after_failure=after_failure)
        if roll is None:
            continue
        if not failed:
            for grant in shaped.get("on_success", ()):
                typed_reactions.save_relay(ctx.engine, ctx.engine.state.actors[grant["giver"]], subject, grant["source_id"], grant["on_success"])
        if "grappled" in named:
            typed_reactions.on_grapple_outcome(ctx.engine, ctx.actor, subject, grabbed=failed)

        inner = Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, [subject], subject, ctx.damage_cache, failed,
                        effect_resolution=ctx.effect_resolution, area_harmful_scope=ctx.area_harmful_scope,
                        origin_save={"ability": choice, "dc": dc, "heal_instead": outcome_receipt.get("heal_instead"),
                                     **({"held_save": roll.total} if "held_save" in outcome_receipt else {}),
                                     **({"named": sorted("category:" + tag for tag in effect["save_categories"])}
                                        if effect.get("save_categories") else {})},
                        save_area=effect.get("applies_to") in {
                                         "creatures_in_area", "enemies_in_area", "allies_in_area"}
                                     or (not effect.get("applies_to") and bool(area.get("size_ft"))),
                        save_geometry=ctx.save_geometry,
                        save_result=roll, save_dc=dc - int(shaped["bonus"]),
                        effect_source=ctx.effect_source,
                        attack_damage_context=ctx.attack_damage_context,
                        explicit_self_recipient=getattr(ctx, "explicit_self_recipient", False) or effect.get("applies_to") == "self")
        if group := effect.get('shared_event'):
            ctx.engine._event_told['shared_saves'][ctx.actor.entity_id, subject.entity_id, effect['ability'], group] = failed, roll, inner.save_dc
        # Some save consequences must resolve before a successful save's
        # half-damage packet. This data marker is generic and leaves ordinary
        # save branch ordering untouched.
        if not failed and roll.total >= inner.save_dc + 5:
            success_effects = [*success_effects, *(effect.get("on_success_by_5") or [])]
        if failed and roll.total <= inner.save_dc - 5:  # "if it fails by 5 or more, it is also ..."
            fail_effects = [*fail_effects, *(effect.get("on_fail_by_5") or [])]
        # A save_damage_scale reaction the defender paid for at
        # SAVE_RESULT_BEFORE_DECLARED scales only this effect's damage; the
        # branch's other consequences run as printed for the settled outcome.
        scale = typed_reactions.pop_save_damage_scale(ctx.engine, subject.entity_id, ctx.source)
        if not failed and any(grant.get("spare") for grant in support or ()):
            scale = {"on_success": "none", "feature_id": ctx.source}
        if scale and scale.get("for_half") and not halves:
            scale = None
        subject_halves = halves  # per subject: one subject's scale never lifts another's half damage
        if scale and scale.get("damage_types"):  # only those damage types are spared; the rest halves or lands as printed
            fail_effects = _without_save_damage(fail_effects, scale["damage_types"])
            success_effects = _without_save_damage(success_effects, scale["damage_types"])
        elif scale:
            if (name := scale.get("catch")) and not failed and (ctx.typed.get("range_ft") or 0) > 5:
                owner = ctx.engine.state.actors[scale["owner"]]
                for packet in fail_effects:
                    if packet.get("type") == "damage" and save_context.pick(ctx.engine, owner, "catch", name, [name], subject=subject):
                        amount, kind = damage_roll(ctx, packet)
                        ctx.engine._apply_condition(owner, PREFIX + slug(name), scale["feature_id"], owner.entity_id,
                            expires_on="START_OF_SOURCE_NEXT_TURN", data={"label": name, "technique": ctx.source,
                            "amount": amount, "damage_type": kind})
                        break
            mode = scale["on_failure"] if failed else scale["on_success"]
            if mode == "half":
                inner = replace(inner, damage_divisor=2)
                subject_halves = False
            elif mode == "none":
                subject_halves = False
                if failed:
                    fail_effects = _without_save_damage(fail_effects)
                else:
                    success_effects = _without_save_damage(success_effects)
        if failed:
            if opposed(subject, ctx.actor):
                typed_reactions.on_own_event(ctx.engine, ctx.actor, subject, "own_save_failed", source_id=ctx.source, via=ctx.damage_source)
            if inner.typed.get("on_failed_save"):
                from . import furnace
                fail_effects = furnace.failed(inner, fail_effects)
            run_effects(inner, fail_effects)
            if mark := effect.get("bonus_mark"):
                key = f"typed_once_turn:{mark}"
                if not ctx.actor.turn_flags.get(key):
                    ctx.actor.turn_flags[key] = True
                    block_mark(inner, {"mark": mark, "stacking": "PB", "applies_to": "target", "duration": "one_minute"})
            for watcher, row, riders in after_failure:
                typed_reactions._run_generic_effects(ctx.engine, watcher, subject, row, riders, ctx.intent)
            if failures is not None:
                failures.append(inner)
            continue
        if scale and scale.get("then"):
            typed_reactions._run_generic_effects(ctx.engine, subject, ctx.actor, scale["row"], scale["then"])
        if subject_halves:
            _half_save_damage(inner, fail_effects, success_effects=success_effects)
        elif half_riders and not halves and not scale:
            _half_save_damage(inner, half_riders, success_effects=success_effects)
        run_effects(inner, [row for row in success_effects if row.get("type") != "half_damage" or row.get("effects")])
        if follow := outcome_receipt.get("after_success"):
            run_effects(*follow)


def _still_in_reach(ctx: Context, target: ActorState, effect: dict[str, Any]) -> bool:
    """Whether the target is still within the action's reach or range (its long range for a ranged weapon), or this strike's own ``reach_ft``: the menu
    checked it when the action was chosen, not at each attack. An area says itself who is reached."""
    reach = effect["reach_ft"] if "reach_ft" in effect else ctx.action.range_ft if ctx.action.range_ft is not None else getattr(ctx.action, "reach_ft", None)
    if ctx.damage_cache.get("_signature") == target.entity_id or reach is None or ctx.typed.get("area") or "_delayed_zone" in ctx.damage_cache or target.entity_id in ctx.damage_cache.get("_struck_in_passing", ()):  # ... and so does a foe struck on the way (combat/motion.py)
        return True
    limit = max(int(reach), int(ctx.typed.get("range_ft") or 0), int(ctx.typed.get("long_range_ft") or 0))
    from .attack_reach import maximum
    limit = maximum(ctx.engine, ctx.actor, ctx.action, base=limit,
                    opportunity=bool(ctx.typed.get('opportunity_of')))
    from .action_geometry import valid
    from .dao_image import attack_distance
    return valid(ctx.engine, ctx.actor, ctx.action) and attack_distance(ctx.engine, ctx.actor, target) <= limit


def _attack_refused(ctx: Context, target: ActorState, effect: dict[str, Any]) -> bool:
    """Whether this strike cannot be made now: no ammunition left (combat/equipment_properties), too few free hands for the
    weapon (equipment_hands), beyond a reach variant's current reach (reach_bonus) or a thrown weapon no longer held
    (thrown_equipment). Every check runs: the ammunition one says why the weapon does not fire."""
    from .equipment_properties import ammunition_strike
    from .carry import require_attack_hands
    from .attack_reach import attack_in_current_reach
    from .loadout import held

    return False in (ammunition_strike(ctx, target, effect), require_attack_hands(ctx, target, effect),
                     attack_in_current_reach(ctx, target, effect), held(ctx, target, effect))


def _effect_scopes(ctx: Context, effect: dict[str, Any]) -> list[Any]:
    """The context managers one effect resolves inside, in this order: a granted movement's reaction budget
    (combat/granted_movement.py), an attack's resource provenance (prior_event_resources), a timed Temporary HP grant lifetime (temp_hp_terms) and a damage row that bypasses
    Temporary HP (temporary_hp_bypass). Each is None when its effect or state is absent."""
    from .granted_movement import reaction_budget
    from .activation_payments import resource_scope
    from .temp_hp_terms import capture_timed_grant
    from .damage_allocation import allocation_scope

    scopes = (reaction_budget(ctx, effect), resource_scope(ctx, effect),
              capture_timed_grant(ctx, effect), allocation_scope(ctx, effect))
    return [scope for scope in scopes if scope is not None]


def block_attack(ctx: Context, effect: dict[str, Any]) -> None:
    if pair := effect.get("pair_marks"):
        from .mark_limits import paired, count
        from .save_context import pick
        first = ctx.target or ctx.targets[0]
        choices = {other.entity_id: other.display_name for other in paired(ctx.engine, ctx.actor, first, pair)}
        single = count(ctx.engine, ctx.actor, first, pair["mark"]) >= pair["single"]
        second = pick(ctx.engine, ctx.actor, "extend", ctx.action.display_name, list(choices), labels=choices,
                      preferred=list(choices)[:1], subject=first, optional=single) if choices else []
        strike = {k: v for k, v in effect.items() if k != "pair_marks"}
        if single or second:
            block_attack(ctx.on_hit_context(first), strike)
        if second:
            block_attack(ctx.on_hit_context(ctx.engine.state.actors[second[0]]), {**strike, "reach_ft": pair["range_ft"]})
        return
    from .action_geometry import attack
    from .shot_geometry import attack_scope
    from .dao_image import standing
    if standing(ctx.actor):
        return
    subjects = effect_subjects(ctx, effect, harmful=effect.get("stance") != "helpful")
    ctx = replace(ctx, targets=subjects, target=subjects[0] if len(subjects) == 1 else None)
    from .hit_settlement import scope as hit_scope
    with ExitStack() as scopes, hit_scope(ctx.engine), _defeat_chain(ctx), attack(ctx.engine, ctx.actor, ctx.source), attack_scope(ctx.engine, ctx.actor, ctx.source):
        for scope in _effect_scopes(ctx, effect):
            scopes.enter_context(scope)
        _block_attack_in_chain(ctx, effect)


def _strike_again(ctx: Context, effect: dict[str, Any], turned: dict[str, Any], roll: dict[str, Any]) -> None:
    """The attack strikes the creature it was turned on, with the roll it was made with if it had been made (attack_declaration.redirect_miss)."""
    foe = ctx.engine.state.actors[turned["foes"][0]]
    block_attack(replace(ctx, targets=[foe], target=foe), {
        **effect, "count": 1, "count_by_cl": None, "continues_hit": True,
        "turned": {**roll, **({"penalty": 100} if turned.get("sure") else {}), "foes": turned["foes"][1:]},
        "on_hit": [*(effect.get("on_hit") or []), *(turned.get("on_hit") or [])],
        "on_miss": [*(effect.get("on_miss") or []), *(turned.get("on_miss") or [])]})


def resolve_attack_damage(ctx: Context, effect: dict[str, Any]) -> tuple[Any, list[str], str, Any, dict[str, Any]]:
    """Resolve the sealed primary attack damage for creature or object delivery.

    Sets weapon_damage_dice and resizes a Versatile weapon's die to the hands actually free
    (combat/carry.versatile_grip_die). Call only when
    resolving damage: bonus providers may consume evented next-use state.
    Returns dice, resolved type choices, initial type, primary damage row and
    weapon profile. The caller owns rolling/maximizing, critical dice and defenses.
    """
    on_hit = effect.get("on_hit") or []
    # Optional compiler metadata keeps relocated bonuses in run_effects, where their
    # eligibility and activation-local roll slot are applied. Unmarked saved rows are unchanged.
    damage = next((row for row in on_hit if isinstance(row, dict) and row.get("type") == "damage"
                   and not row.get("damage_bonus_packet")), None)
    row = damage  # callers tell the primary row from the other hit effects by identity
    if damage and damage.get("types_from"):
        damage = {**damage, "damage_types": types_from(ctx, damage)}
    weapon = ctx.typed.get("weapon") or {}
    for held in weapon.get("in_state") or ():
        if _in_state(ctx.engine, ctx.actor, ctx.actor, held["name"]):
            weapon = {**weapon, **held, "damage": {**weapon["damage"], **held["damage"]}}
    ctx.weapon_damage_dice = False
    if damage is None and (str(effect.get("attack_kind") or "").startswith("cultivation") or effect.get("no_damage")):
        # A Cultivation Attack whose hit only moves or conditions the target rolls no damage
        # (these used to hit without any attack roll); so does a rope dart's Trip.
        dice, damage_type = None, "UNTYPED"
    elif damage is None or damage.get("weapon_damage"):
        dice = DiceSpec(**weapon["damage"]) if weapon.get("damage") else DiceSpec(count=1, sides=4, modifier=0)
        ctx.weapon_damage_dice = True
        # A strike that prints its own type keeps the weapon's dice (a palm wave's Force or Bludgeoning).
        printed = damage and damage.get("damage_types")
        kinds = damage_choices(damage) if printed else damage_choices({}, weapon)
        damage_type = kinds[0] if printed else weapon.get("damage_type") or "UNTYPED"
    else:
        spec = _effect_dice(ctx, damage)
        dice = ctx.dice(spec, flat=effect_flat(damage, ctx.numbers), formula=damage.get("formula"))
        if isinstance(dice, FlatAmount) and damage.get("more_dice"):  # none have gathered yet
            dice = None
        elif isinstance(dice, FlatAmount):  # an attack always rolls: weapon dice plus the fixed bonus
            base = DiceSpec(**weapon["damage"]) if weapon.get("damage") else DiceSpec(count=1, sides=4, modifier=0)
            dice = DiceSpec(count=base.count, sides=base.sides, modifier=base.modifier + dice.modifier)
            ctx.weapon_damage_dice = True
        damage_type = (damage.get("damage_types") or ["untyped"])[0].upper()
        kinds = swapped_types(ctx, damage_choices(damage))
    if dice is None:
        kinds = [damage_type]
    # The branch above is the only reliable answer to "is this the weapon's own damage?": a technique's
    # printed die can coincide with the weapon's (both 1d8), so numbers alone cannot tell them apart.
    # The Versatile grip reads it to resize weapon damage only.
    from .carry import versatile_grip_die

    replacement = versatile_grip_die(ctx, dice)
    if isinstance(replacement, DiceSpec):
        dice = replacement
    if ctx.weapon_damage_dice:  # a state whose "attack_types" stand in for the weapon's own
        for held in ctx.actor.conditions.values():
            if (held.data or {}).get("attack_types"):
                if held.data.get("weapon") and _attack_weapon(ctx, effect) != held.data["weapon"]:
                    continue
                kinds = [kind.upper() for kind in held.data["attack_types"]]
                damage_type = kinds[0]
    if ctx.weapon_damage_dice and effect.get("attack_kind") == "unarmed":  # a state that enlarges the unarmed die or adds types
        for grant in [*((held.data or {}) for held in ctx.actor.conditions.values()), effect]:
            kinds = [*kinds, *(kind.upper() for kind in grant.get("unarmed_types") or [])]
            die = grant.get("unarmed_die")
            if die and die["count"] * (die["sides"] + 1) > dice.count * (dice.sides + 1):
                dice = DiceSpec(count=die["count"], sides=die["sides"], modifier=dice.modifier)
            if dice.sides < grant.get("unarmed_step_to", 0):  # one step larger, up to this (a flat 1 becomes 1d4)
                dice = DiceSpec(count=dice.count, sides=dice.sides + 2, modifier=dice.modifier)
        if weapon.get("fixed_damage") is not None and dice.sides > 2:  # the plain strike's flat 1 + Strength now rolls that die
            dice = DiceSpec(count=dice.count, sides=dice.sides, modifier=dice.modifier + int(weapon["fixed_damage"]) - 1)
            weapon = {key: value for key, value in weapon.items() if key != "fixed_damage"}
    elif ctx.weapon_damage_dice:  # a state that lets a kind of weapon deal more types: {"blade": ["force"]}
        from .event_filters import suits

        kinds = [*kinds, *(kind.upper() for held in ctx.actor.conditions.values()
                           for word, more in ((held.data or {}).get("weapon_types") or {}).items() if suits(ctx.typed, {word}) for kind in more)]
    if ctx.weapon_damage_dice:
        from .mythic import dao_types

        kinds = dao_types(ctx, kinds)
    if effect.get("family_hit") or (ctx.actor.summon or {}).get("form"):
        from .summon_forms import strike
        dice, kinds = strike(ctx, effect, dice, kinds)
        damage_type = kinds[0]
    return dice, kinds, damage_type, row, weapon


def _attack_weapon(ctx: Context, effect: dict[str, Any]) -> str | None:
    """The weapon or Unarmed Strike this attack is made with (its base id); None when it is neither."""
    from .weapon_delivery import is_weapon_hit, weapon_identity
    return weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None)) if effect.get("attack_kind") == "unarmed" or is_weapon_hit(ctx, effect) else None


def _block_attack_in_chain(ctx: Context, effect: dict[str, Any]) -> None:
    # Critical outcome belongs to this attack and its on-hit children. Keep the
    # caller's context clean for separate effects later in the same activation.
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_typed_pending_attack")
    preserve_pending(ctx.engine, "_typed_roll_outcome")
    preserve_pending(ctx.engine, "_typed_negated")
    from .attack_completion import can_continue
    if not can_continue(ctx.engine, ctx.actor):
        return
    # Trap and zone strikes may arrive without a typed block; every step below reads ctx.typed.
    ctx = replace(ctx, critical_hit=False, attack_result=None, attack_effect=None, typed=ctx.typed or {})
    own_strike = effect.get("strike_with") or ("unarmed" if effect.get("attack_kind") == "unarmed" else None)
    if own_strike == "armament":  # the floating Domain Armament makes it: its attack roll and damage, then the row's own effects
        from .event_filters import CARRIERS
        swing = next(ctx.engine.action_catalog[key].parameters["typed"] for key in ctx.actor.action_ids
                     if (ctx.engine.action_catalog[key].parameters.get("typed") or {}).get("source") == CARRIERS["armament"])
        blow = next(row for row in swing["effects"] if row["type"] == "attack")
        ctx = replace(ctx, typed={**ctx.typed, "carried_by": "armament", "numbers": {**(ctx.typed.get("numbers") or {}), **swing["numbers"]}})
        effect = {**effect, "attack_kind": blow["attack_kind"], "on_hit": [*blow["on_hit"], *(effect.get("on_hit") or [])]}
    elif own_strike and not ctx.typed.get("weapon"):
        from .weapon_delivery import with_own_strike
        carried = ctx.action.range_ft if (ctx.action.parameters or {}).get("state_range_rule") else None  # as far as a state lets this power reach now
        ctx = with_own_strike(ctx, own_strike, effect.get("range_ft") or effect.get("reach_ft") or carried,
                              alternate=effect.get("alternate"))
    elif ctx.typed.get("unarmed_option"):
        from .carry import weapon_allowed
        from .weapon_delivery import with_own_strike
        if weapon_allowed(ctx.engine, ctx.actor, ctx.action, effect=effect) is False:
            # The weapon cannot be used now (a hand holds a creature, or it lies on the ground): the attacks left are made with what is ready.
            ctx = with_own_strike(ctx, "weapon")
            effect = {**ctx.engine.action_catalog[ctx.typed["weapon_source_id"]].parameters["typed"]["effects"][0], "count": effect["count"]}
    if "mundane" in effect:
        ctx = replace(ctx, typed={**ctx.typed, "mundane": effect["mundane"]})
    from .carry import floating_blow
    ctx, effect = floating_blow(ctx, effect)
    if ctx.typed.get("weapon_source_id"):  # read by event_filters: which weapon a power struck with
        ctx.engine._struck_with = {**getattr(ctx.engine, "_struck_with", {}), ctx.source: ctx.typed["weapon_source_id"]}
    from .weapon_delivery import weapon_identity
    swung = ctx.engine.action_catalog.get(weapon_identity(ctx.engine, ctx.source, ctx.typed, ctx.action.parameters))
    if swung is not None and swung.parameters.get("drawn"):  # the weapon is back in its holder's hand, and not drawn again this round
        ctx.actor.turn_flags["drawn:" + swung.parameters["drawn"]["weapon"]] = True
    # Each target's hit points before the sequence's first roll, for "if the attack drops it" rows
    # (effect_kinds.if_dropped).
    from .effect_kinds import snapshot
    snapshot(ctx)
    on_hit = effect.get("on_hit") or []
    on_miss = effect.get("on_miss") or []
    if any(row.get("damage_types_from") for row in on_hit):
        from .kept_kinds import offered

        on_hit = [offered(ctx.engine, ctx.actor, row) if row.get("damage_types_from") else row for row in on_hit]
        effect = {**effect, "on_hit": on_hit}
    dice, kinds, damage_type, damage, weapon = resolve_attack_damage(ctx, effect)

    def _strike_damage_type(strike_target: Any) -> str:
        # A printed "choose the damage type when attacking" row (owner_damage_type):
        # the owner picks before the roll, an AI owner or an unanswered question
        # keeps the automatic best-landing type. Inert without that data flag.
        if damage is not None:
            picked = owner_damage_type(ctx, damage, kinds, [strike_target])
            if damage.get("damage_types_from"):
                from .kept_kinds import spent

                picked = picked or kinds[0]
                spent(ctx.engine, ctx.actor, damage["damage_types_from"], picked, ctx.source)
            if picked is not None:
                return str(picked).upper()
        return turned_type(ctx, _turned(ctx, choose_damage_type(ctx, kinds, [strike_target]), [strike_target]))

    # Roll-only contributions depend on live state at each confirmed strike,
    # after attack-roll choices/reactions. Never cache them in sequence dice.
    for flag in ctx.typed.get("opens") or []:  # an Attack action with a Light or Paired weapon readies the off-hand one
        ctx.actor.turn_flags[flag] = True
    for flag in ctx.typed.get("uses") or []:  # the off-hand attack is made once
        ctx.actor.turn_flags[flag] = False
    for flag in ctx.typed.get("marks_used") or []:  # a once-per-turn Pair talent (Synchronous Accuracy, Following Strike)
        ctx.actor.turn_flags[flag] = True
    for target_id in ctx.missed_target_ids:
        _pair_turn(ctx, target_id, False)
    count = int(effect.get("count") or 1)
    for low, high, scaled_count in effect.get("count_by_cl") or []:
        if int(low) <= int(ctx.numbers.get("cl") or 1) <= int(high):
            count = int(scaled_count)
            break
    # A summoned creature can gain more strikes for its next natural Attack action.
    if ctx.actor.summon and effect.get("attack_kind") == "natural" and ctx.engine.state.current_actor_id == ctx.actor.entity_id:
        for held in ctx.actor.conditions.values():
            if strikes := ((held.data or {}).get("rule") or {}).get("next_attack_count"):
                count = strikes
                ctx.engine._remove_condition_instance(ctx.actor, held.instance_id, ctx.source)
                break
    if any(rule.get("one_attack") for rule in condition_rules(ctx.actor)):
        count = 1
    for target in list(ctx.targets):
        if _subject_refused(ctx, effect, target):
            continue
        if ctx.typed.get("reaction_attack"):
            from .typed_reactions import attack_reaches

            if not attack_reaches(ctx.engine, ctx.actor, target, effect, ctx.typed.get("reaction_range_ft"), action=ctx.action):
                ctx.rider(f"{ctx.action.display_name}: the attack cannot reach its target (no attack made).")
                continue
        damage_type = _strike_damage_type(target)  # owner-chosen or whichever lands on this target
        hits = 0
        # A native attack sequence is one activation-local ordering of strikes, never persisted.
        serial=int(ctx.damage_cache.get('_native_attack_sequence_serial',0))+1
        ctx.damage_cache['_native_attack_sequence_serial']=serial
        ctx=replace(ctx,attack_sequence_id=serial)
        declared_target = target
        attack_context, declared_damage_type = ctx, damage_type
        base_strike_dice = dice
        from . import victory
        from .action_variants import keep_unmade, of_the_attack_action
        forgone: dict[str, Any] = {}
        for index in range(count):
            if victory.decided(ctx.engine) or forgone.get("attacks"):
                break
            if index and of_the_attack_action(ctx):
                from .wheel_moves import between_attacks
                between_attacks(ctx)
            forgone["left"] = count - index - 1
            ctx.damage_cache["_forgo_attacks"] = forgone
            target = declared_target
            ctx, damage_type, dice = attack_context, declared_damage_type, base_strike_dice
            if index and (ctx.actor.summon or {}).get("form"):
                dice, kinds, damage_type, damage, weapon = resolve_attack_damage(ctx, effect)
            if swap := effect.get("replace_first"):  # first strike, whether or not its summoner takes the exchange
                from .borrowed_abilities import _pick, _start, go_off, techniques
                from .zones import _turn_key

                turn = _turn_key(ctx.engine)
                if ctx.actor.turn_flags.get("first_strike") != turn:
                    ctx.actor.turn_flags["first_strike"] = turn
                    owner = ctx.engine.state.actors[ctx.actor.owner_id]
                    if bears_mark(target, owner.entity_id, swap["mark"]):
                        origin = ctx.on_hit_context(target, actor=owner)
                        action = _pick(origin, techniques(ctx.engine, owner, swap), ctx.action.display_name)
                        if action:
                            go_off(origin, action, _start(ctx.actor.position), [target], target.position)
                            continue
            ctx.attack_effect = effect
            ctx.attack_damage_context = None
            ctx.attack_mode_consumption_pending = False
            from .target_knowledge import location_missed
            if location_missed(ctx.engine, ctx.actor, target, ctx.source, index + 1):
                continue
            from .attack_notifications import can_strike
            forgone["unmade"] = count - max(index, 1)  # until this attack is made; the first is spent in any case
            if not can_strike(ctx.actor) or not target.active:
                break
            if _attack_refused(ctx, target, effect):
                break
            if not ctx.typed.get("reaction_attack") and not effect.get("continues_hit") and not _still_in_reach(ctx, target, effect):
                # The target was chosen in reach, but a push, a pull or a reaction's step moved one of them since
                # (a Cha's second attack after Pressing at 15 feet, reach 10).
                # ``continues_hit`` marks an attack that is part of the hit that moved the target (Perpetual Motion's "immediately
                # make one additional shove against the same target"): the first shove has already pushed it out of reach.
                ctx.rider(f"{ctx.action.display_name}: {target.display_name} is out of reach now (no attack made).")
                break
                break
            if ctx.typed.get("through_after_move") and ctx.engine._distance_actor_to_actor(ctx.actor, target) > 5:
                if ctx.actor.turn_flags.get("through_strike"):
                    break
                ctx.actor.turn_flags["through_strike"] = True
            weapon = ctx.typed.get("weapon") or {}
            from .attack_declaration import declare
            spec = {}
            from .attack_reach import maximum
            target, declaration_cover = declare(ctx.engine, ctx.actor, target, ctx.source, ctx.intent, index + 1,
                range_ft=maximum(ctx.engine, ctx.actor, ctx.action,
                    base=int(ctx.typed.get("long_range_ft") or ctx.action.range_ft or ctx.action.reach_ft or 5),
                    opportunity=bool(ctx.typed.get('opportunity_of'))),
                context={"effect": effect, "attack_spec": spec})
            with strike_scope(ctx.engine, ctx.actor, target):
                if target is not declared_target:
                    ctx = Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, [target], target, ctx.damage_cache,
                                  area_harmful_scope=ctx.area_harmful_scope,
                                  attack_sequence_id=ctx.attack_sequence_id,
                                  explicit_self_recipient=getattr(ctx, "explicit_self_recipient", False) or effect.get("applies_to") == "self")
                    ctx.attack_effect = effect
                    damage_type = _strike_damage_type(target)
                from . import typed_reactions
                typed_reactions.on_event(ctx.engine, {"kind": "aimed", "actor": ctx.actor, "subject": target, "source_id": ctx.source,
                                                      "ranged": typed_reactions._spec_ranged({"typed": ctx.typed, "range_ft": ctx.typed.get("range_ft")})})

                # Past a bow's normal range out to its long range, or a Heavy weapon without Strength 13 (2024 rules).
                strike_mode_ids = set()
                mode_provenance = {}

                def add_strike_mode(mode, why="", *, reason=None):
                    """Record this attempt's modifiers and their native provenance."""
                    mid = ctx.engine._add_modifier(ctx.actor, ctx.source, "attack_mode", "SET", mode, "NEXT_ATTACK", expires_on="CONSUMED")
                    strike_mode_ids.add(mid)
                    if reason is not None:
                        # (effect, owner, why) as a tuple of strings: provenance values meet the removal
                        # tokens (strings) in a frozenset, so a dict here raised TypeError.
                        mode_provenance[mid] = tuple(reason)
                    elif why:
                        mode_provenance[mid] = f"{mode}:{why}"

                from .attack_modes import next_attack_marks
                marks = next_attack_marks(ctx.actor, target)
                from .senses import exposed
                if any(shot.get("advantage") for _, shot in marks) or exposed(ctx.engine, ctx.actor, target):
                    add_strike_mode("ADVANTAGE")
                from .shot_geometry import long_range_shot
                beyond = long_range_shot(ctx.engine, ctx.actor, target, ctx.typed)
                # A reaction's printed Disadvantage belongs to the attack roll that targeted that reactor only
                # (typed_reactions._technique_rows), not to the other targets of this technique.
                reacted_disadvantage = (ctx.typed.get("reaction_attack_modes") or {}).get(target.entity_id) == "DISADVANTAGE"
                if beyond:
                    add_strike_mode("DISADVANTAGE", "long_range")
                if ctx.typed.get("disadvantage") or reacted_disadvantage or _enemy_adjacent_to_ranged(ctx):
                    add_strike_mode("DISADVANTAGE")
                for word in ("advantage", "disadvantage"):  # "make one attack with Advantage"
                    if effect.get(word):
                        add_strike_mode(word.upper())
                for row in effect.get("modes") or ():  # {"mode", "self": a state the attacker is in, "subject": one the target is in}
                    if all(_in_state(ctx.engine, ctx.actor, who, row[key]) for key, who in (("self", ctx.actor), ("subject", target)) if row.get(key)):
                        if group := row.get("first_against"):
                            flag = f"typed_round_once:{group}:{target.entity_id}"
                            if ctx.actor.turn_flags.get(flag):
                                continue
                            ctx.actor.turn_flags[flag] = True
                        add_strike_mode(row["mode"])
                from . import zones

                obscuration = zones.attack_modes(ctx.engine, ctx.actor, target)
                from .attack_modes import typed_contribution
                from .native_reactions import opportunity_mode
                from .relations import penalty as charm_penalty
                from .native_reactions import opportunity_attack_mode, opportunity_attack_mode_against_target
                from .path_numbers import consume_unarmed_advantage
                from .technique_interception import attack_mode as pending_attack_mode
                from .on_hit_data import remember_target

                # This strike's own modes: a held Bearded Hook on an Opportunity Attack, a charm bar's penalty, the
                # attacker's and the target's Opportunity Attack conditions, a path's next unarmed Advantage, a pending
                # technique's attack mode, the remembered target for Exposed, and a sight-dependent defense.
                replies = (opportunity_mode(ctx, target), charm_penalty(ctx, target), opportunity_attack_mode(ctx, target),
                           opportunity_attack_mode_against_target(ctx, target), consume_unarmed_advantage(ctx, target),
                           pending_attack_mode(ctx, target), remember_target(ctx, target), sight_defense(ctx, target))
                if ctx.typed.get("weapon"):  # "Disadvantage on weapon attacks" (Joint-Locking Scripture)
                    replies += tuple(rule["weapon_attacks_have"] for rule in condition_rules(ctx.actor) if rule.get("weapon_attacks_have"))
                for reply in replies:
                    contribution = typed_contribution(reply)
                    if contribution:
                        # An attributed contribution without a cause keeps its (effect, owner, why) receipt;
                        # a cause still records its removal token exactly as before.
                        if not contribution[1] and isinstance(reply, dict) and isinstance(reply.get('effect'), str) \
                                and isinstance(reply.get('why'), str):
                            from .roll_reasons import owner_name
                            add_strike_mode(contribution[0], reason=(reply['effect'], owner_name(reply.get('owner')), reply['why']))
                        else:
                            add_strike_mode(*contribution)
                # Keep delivery profile separate from target distance: melee talents
                # may carry numeric range for target selection.
                attack_kind = str(effect.get("attack_kind") or "")
                from .attack_delivery import is_ranged
                ranged_try = is_ranged(attack_kind, ctx.typed.get("range_ft"), ctx.typed.get("weapon"),
                                       ctx.engine._distance_actor_to_actor(ctx.actor, target))
                spec["attack_is_ranged"] = ranged_try
                from .creature_passage import return_strike
                if return_strike(ctx, target, ranged_try, spec):
                    add_strike_mode("ADVANTAGE")

                if any(row.get("type") == "if_target_state" for row in effect.get("on_hit") or ()):
                    from .event_filters import kindled
                    ctx.damage_cache["_was_kindled"] = (target.entity_id, kindled(ctx.engine, ctx.actor, target))  # as this strike finds it
                if "chosen_attack_modes" in effect:
                    spec["chosen_attack_modes"] = effect["chosen_attack_modes"]
                # Recipient transfers must use the same reach semantics as the
                # declared typed attack, including area/triggered deliveries
                # without a separate action reach and reaction-specific reach.
                def recipient_reaches(subject):
                    if effect.get("turned"):
                        return True  # attack_declaration.turn_targets chose who it can reach
                    return (typed_reactions.attack_reaches(ctx.engine, ctx.actor, subject, effect,
                            ctx.typed.get("reaction_range_ft"), action=ctx.action)
                            if ctx.typed.get("reaction_attack") else _still_in_reach(ctx, subject, effect))
                spec.update({"source_definition_id": ctx.source, "action_name": ctx.action.display_name,
                        "attack_bonus": int(effect.get("to_hit") or ctx.numbers.get("attack_bonus") or 0) + effect.get("more_to_hit", 0), "range_ft": ctx.typed.get("range_ft"),
                        "declaration_done": True, "declaration_cover": declaration_cover,
                        "reach_ft": ctx.action.reach_ft or ctx.action.range_ft or 5, "reach_action": ctx.action,
                        "attack_profile": attack_kind,
                        "typed": ctx.typed,
                        "damage": dice, "damage_type": damage_type, "parameters": {"attack_kind": "unarmed" if effect.get("attack_kind") == "unarmed"
                                       else "weapon" if ctx.typed.get("weapon") is not None else "other"},
                        "checkpoint_context": {"effect": effect, "range_ft": ctx.action.range_ft,
                                               "action": ctx.action, "typed": ctx.typed},
                        "recipient_reach_check": recipient_reaches,
                        "target_check": lambda: (not _attack_refused(ctx, target, effect)
                                                 and (effect.get("continues_hit") or recipient_reaches(target)))})
                if effect.get("turned"):
                    spec["turned"] = effect["turned"]
                if attack_kind == "unarmed" or ctx.typed.get("weapon"):
                    from .event_filters import weapon_form
                    ctx.actor.turn_flags["weapon_form"] = "unarmed" if attack_kind == "unarmed" else weapon_form(ctx.typed)
                if effect.get("ignores_ac_reactions"):
                    spec["ignores_ac_reactions"] = True
                if index == 0 and effect.get("first_roll_bonus"):
                    # A talent's own penalty or bonus to the maneuver's attack roll ("take a -5 penalty to the attack roll": Deadly
                    # Shot), on that one attack of the Attack action.
                    spec["attack_bonus"] += int(effect["first_roll_bonus"])
                first_hit_damage = int(effect.get("first_hit_damage") or 0) if index == 0 else 0
                if first_hit_damage:
                    # The damage half of the same printed rule ("Hit: Deal +10 damage"). It joins the first hit's own
                    # damage roll, so it keeps that roll's damage type and appears in its DAMAGE_ROLLED event instead
                    # of a second unlabelled packet.
                    held = spec.get("damage")
                    if isinstance(held, DiceSpec):
                        spec["damage"] = held.model_copy(update={"modifier": held.modifier + first_hit_damage})
                    elif isinstance(held, FlatAmount):
                        spec["damage"] = FlatAmount(held.modifier + first_hit_damage)
                if ctx.typed.get("weapon"):
                    for held in _states(ctx.actor):
                        hand = held.data["spec"]
                        if hand.get("lend_hand"):
                            numbers = held.data["numbers"]
                            spec["attack_bonus"] = numbers["attack_bonus"]
                            change = numbers["key_mod"] - ctx.typed["weapon"]["ability_modifier"]
                            dice = spec["damage"]
                            if isinstance(dice, DiceSpec):
                                spec["damage"] = dice = dice.model_copy(update={"modifier": dice.modifier + change})
                            elif isinstance(dice, FlatAmount):
                                spec["damage"] = FlatAmount(dice.modifier + change)
                            ctx.engine._remove_condition_instance(ctx.actor, held.instance_id, ctx.source)
                            break
                from .attack_modes import other_ability
                lent = _tandem_bonus(ctx) + other_ability(ctx, target)
                if lent and isinstance(dice, DiceSpec):
                    spec["attack_bonus"] += lent
                    spec["damage"] = DiceSpec(count=dice.count, sides=dice.sides, modifier=dice.modifier + lent)
                from . import typed_reactions

                # Run paid d20 decisions at the resolver's final targeting checkpoint,
                # after declaration/movement rechecks and a passing concealment roll.
                delivers = {e["condition"] for e in effect.get("on_hit") or [] if e.get("type") == "condition"}

                def before_attack_d20(engine, attacker, defender, resolved_spec):
                    from .roll_modifiers import roll_modifiers as held_roll_modifiers

                    shaped = typed_reactions.on_d20_pending(engine, attacker, "attack", source_id=ctx.source,
                                                            opponent=defender, conditions=delivers, picks=resolved_spec.get("picks"))
                    resolved_spec["attack_bonus"] += int(shaped["bonus"])
                    if len(set(shaped["modes"])) == 1:
                        add_strike_mode(shaped["modes"][0])
                    # Next-roll records (combat/roll_modifiers.roll_modifiers): an amount and/or a
                    # d20 mode held for this creature's next attack roll, read at the final checkpoint
                    # so a negated or out-of-reach attack never spends it.
                    for held in held_roll_modifiers(engine, attacker, "attack", ctx.source, target=defender.entity_id,
                                                    weapon=_attack_weapon(ctx, effect)):
                        resolved_spec["attack_bonus"] += int(held["amount"])
                        if held["mode"]:
                            add_strike_mode(held["mode"], "roll_modifier")
                    for held in held_roll_modifiers(engine, defender, "attacked", ctx.source, target=attacker.entity_id):
                        resolved_spec["attack_bonus"] -= int(held["amount"])
                if "roll" not in (effect.get("turned") or {}):  # otherwise that roll is already made
                    spec["before_attack_d20"] = before_attack_d20
                primary_kind = "weapon" if weapon and ctx.weapon_damage_dice else "technique"
                def before_attack_damage(engine, attacker, defender, resolved_spec, provenance):
                    from .hit_settlement import begin
                    child = ctx.on_hit_context(defender, attack_damage_context=provenance,
                        attack_defense_spec=resolved_spec, critical_hit=provenance.critical,
                        damage_packet_kind=primary_kind)
                    run_effects(child, effect.get("before_damage") or [])  # before the hit starts gathering its results
                    begin(engine, provenance)
                    # Recipient-dependent bonuses and reservations belong to the
                    # confirmed recipient, after redirection and hit reactions: a creature-kind bonus
                    # (combat/creature_types), a suppressed refinement (item_cultivation) and the
                    # activation's folded roll modifiers (roll_modifiers).
                    if resolved_spec.get("damage") is not None:
                        from .creature_types import kind_attack_bonus, unarmed_kind_bonus
                        from .item_uses import refinement_damage
                        from .roll_modifiers import fold_into_attack, roll_modifiers as held_roll_modifiers

                        if attacker.team_id != defender.team_id:
                            _own_hit(child, defender, provenance.kind == "ranged", adding=True)
                        from .wheel_moves import heat
                        from .weapon_delivery import is_weapon_hit
                        if attack_kind == "unarmed" and ctx.typed.get("forged_from") and (kind := attacker.turn_flags.pop("next_forged_type", None)):
                            if save_context.pick(engine, attacker, "forged_type", ctx.action.display_name, [kind.title()],
                                                 subject=defender, prompt=f"Change this hit to {kind.title()}?"):
                                resolved_spec["damage_type"] = resolved_spec["hit_type"] = kind
                        heat(child, defender, resolved_spec["damage_type"], strike=resolved_spec,
                             melee=provenance.kind == "melee" and is_weapon_hit(child, effect))
                        held_damage = sum(int(held["amount"]) for held in held_roll_modifiers(
                            engine, attacker, "damage", ctx.source, target=defender.entity_id,
                            damage_type=resolved_spec.get("damage_type"), weapon=_attack_weapon(ctx, effect)))
                        bonuses = (unarmed_kind_bonus(child, defender, effect), kind_attack_bonus(child, defender, effect),
                                   refinement_damage(child, defender, effect), fold_into_attack(child, defender, effect),
                                   held_damage)
                        extra = sum(value for value in bonuses if type(value) is int)
                        held = resolved_spec["damage"]
                        resolved_spec["damage"] = held.model_copy(update={"modifier": held.modifier + extra})
                spec["before_attack_damage"] = before_attack_damage
                spec["damage_types"] = kinds

                def prepare_damage_roll(engine, attacker, defender, resolved_spec):
                    # Use the final packet, retaining confirmed-hit contributions.
                    # The resolver invokes this only for real damage rolls.
                    damage_ctx = replace(ctx, targets=[defender], target=defender,
                                         damage_packet_kind=primary_kind)
                    if (fixed := resolved_spec.get("fixed_damage")) is not None:  # no roll, so nothing changes one: only the Dao Body can stand behind it
                        from .mythic import at_least
                        dice = at_least(damage_ctx, resolved_spec["damage"], strike=True)
                        if dice.sides > 2:  # rolled now
                            dice = dice.model_copy(update={"modifier": dice.modifier + fixed - 1})
                            resolved_spec["fixed_damage"] = None
                        resolved_spec["damage"] = dice
                        return
                    from .path_numbers import before_damage, die_twice
                    dice = resolved_spec["damage"] = before_damage(damage_ctx, defender, _damage_dice(damage_ctx, resolved_spec["damage"]))
                    resolved_spec["reroll_damage"] = lambda roll, sides: (_better_roll(damage_ctx, dice, roll).total - roll.total
                        + die_twice(damage_ctx, dice)
                        + _reroll_ones(ctx, roll, sides) + _reroll_low(ctx, roll, sides) + _maximums_add(ctx, roll.dice, sides))
                if damage and damage.get("for_kind"):
                    from .creature_types import for_kind

                    spec["for_kind"] = lambda who, amount: for_kind(ctx, damage, who, amount)
                spec["prepare_damage_roll"] = prepare_damage_roll
                if damage and (name := damage.get("stored_hit")):
                    held = active(ctx.engine, ctx.actor, name)
                    spec.update(fixed_damage=held.data["amount"], damage_type=held.data["damage_type"])
                if weapon.get("fixed_damage") is not None and (damage is None or damage.get("weapon_damage")):
                    spec["fixed_damage"] = int(weapon["fixed_damage"]) + (first_hit_damage if spec.get("damage") is None else 0)
                # Flat bonuses and penalties: Exhaustion (_exhaustion_attack_penalty), a suppressed refinement
                # (item_cultivation) and Exposed on the remembered target (on_hit_data).
                from .item_uses import refinement_attack
                from .on_hit_data import exposed_bonus

                for extra in (_exhaustion_attack_penalty(ctx, ctx.actor), condition_attack_penalty(ctx.actor, ctx.numbers),
                              refinement_attack(ctx, ctx.actor), exposed_bonus(ctx, ctx.actor)):
                    if extra is not None:
                        spec["attack_bonus"] += eased(ctx.engine, ctx.actor, int(extra))
                if effect.get("bonus_if_target"):  # {"state": "in_metal", "bonus": 1}: a bonus against a creature in that state

                    if _in_state(ctx.engine, ctx.actor, target, effect["bonus_if_target"]["state"]):
                        spec["attack_bonus"] += effect["bonus_if_target"]["bonus"]
                # A Factory attacker's typed attack is the only place a generic "attacked"/"missed"
                # reaction (combat/reaction_triggers.py) can hook in: the sealed engine only opens a
                # window once a hit is provisional.
                outer_attack = ctx.engine._typed_pending_attack
                ctx.engine._typed_pending_attack = {"attacker": ctx.actor.entity_id, "target": target.entity_id,
                                                    "action_name": ctx.action.display_name,
                                                    "source_id": ctx.source, "damage": spec.get("damage"), "damage_type": spec.get("damage_type"), "bonus": int(spec.get("attack_bonus") or 0), "reach": max(int(ctx.action.range_ft or 5), int(ctx.typed.get("long_range_ft") or 0))}
                position_before_reaction = (ctx.actor.position, target.position)
                if target.entity_id in getattr(ctx.engine, "typed_actor_ids", set()):
                    from . import typed_reactions
                    typed_reactions.on_attacked(ctx.engine, ctx.actor, target, spec, ctx.intent, delivers=delivers)
                ctx.engine._typed_pending_attack = outer_attack
                negated = getattr(ctx.engine, "_typed_negated", set())
                decided = (getattr(ctx.engine, "_typed_roll_outcome", None) or {}).pop(ctx.actor.entity_id, None)
                if spec.get("turned_on"):  # an answer turned the attack before it was rolled
                    from .attack_outcomes import discard_attempt_modes
                    discard_attempt_modes(ctx.engine, ctx.actor, sorted(strike_mode_ids))
                    ctx.engine._typed_negated = negated - {(ctx.actor.entity_id, target.entity_id)}
                    _strike_again(ctx, effect, spec["turned_on"], {})
                    continue
                if (ctx.actor.entity_id, target.entity_id) in negated or decided == "failure":
                    # R6: a reaction negated this attack, or decided it misses (Rewrite Fate on an enemy's roll)
                    ctx.engine._typed_negated = negated - {(ctx.actor.entity_id, target.entity_id)}
                    from .attack_outcomes import discard_attempt_modes
                    discard_attempt_modes(ctx.engine, ctx.actor, sorted(strike_mode_ids))
                    continue
                if decided == "success":
                    spec["attack_bonus"] = int(spec.get("attack_bonus") or 0) + 100  # Rewrite Fate: "the attack hits"
                # A declared-attack reaction may move either of them before the sealed
                # resolver begins. Recheck the target only when one actually moved.
                if (ctx.actor.position, target.position) != position_before_reaction and (not _still_in_reach(ctx, target, effect) or
                        not ctx.engine._line_of_sight_actor_to_actor(ctx.actor, target)):
                    from .action_geometry import valid_for_source
                    from .shot_geometry import valid_for_attack
                    if not valid_for_source(ctx.engine, ctx.actor, ctx.source):
                        ctx.rider("The chosen origin moved or is no longer available; the attack misses.")
                    elif not valid_for_attack(ctx.engine, ctx.actor, target):
                        ctx.engine._append_event('PASSIVE_TRIGGERED', ctx.source, actor_id=ctx.actor.entity_id,
                            target_ids=(target.entity_id,), payload={'log':
                            'The chosen projectile path is no longer clear or no longer reaches the defender; the attack misses.'})
                    else:
                        ctx.rider("The defender moved out of the declared attack's reach or sight; the attack misses.")
                        typed_reactions.on_attack_missed(ctx.engine, ctx.actor, target, {**spec, "unrolled": True}, ctx.intent)
                    continue
                # Same stash as _deal above -- the sealed _resolve_attack_spec commits its
                # own damage internally (spec["damage_type"]) without ever calling _deal, so a damage-type
                # limit on a "damaged" reaction fired from inside it needs the type recorded here instead.
                previous_damage_type = getattr(ctx.engine, "_typed_pending_damage_type", None)
                previous_packet = getattr(ctx.engine, "_typed_damage_packet", None)
                # General delivery provenance for interception hooks. Scoped to the
                # actual attack resolution; separate on-hit damage uses _deal above.
                ctx.engine._typed_damage_packet = {
                    "source": ctx.source, "actor": ctx.actor.entity_id, "target": target.entity_id,
                    "kind": effect.get("attack_kind"), "weapon": bool(ctx.typed.get("weapon")),
                    "ranged": ranged_attack_now(ctx), "interceptable": effect.get("interceptable", True),
                }
                ctx.engine._typed_pending_damage_type = damage_type
                # The delivery identity for the same transient seam _deal_in_chain opens: a printed
                # "damage from a trap / a fall" limit read by a reaction row.
                # The Context's own source says which delivery this strike is part of, so the frame's
                # hazard follows that delivery and not whatever happened to be resolving around it.
                previous_damage_source = damage_context.open_frame(ctx.engine, ctx.damage_source, continues=_delivery_source(ctx))
                aimed_target, aimed_ctx = target, ctx
                # Declarations and cover can settle on another creature. Snapshot
                # potential recipients before damage for kill and temporal riders.
                before_attack = {who: (actor.active, actor.current_hp)
                                 for who, actor in ctx.engine.state.actors.items()}
                # Opt-in temporal mark gates observe the victim before this attack's damage/reactions/riders.
                # Refresh per attack, rather than once per sequence (Extra Attack can change marks).
                hit_marks = {name for row in _walk_rows(on_hit)
                             if row.get("type") in ("if_marked", "if_not_marked") and row.get("at") == "hit" for name in _mark_names(row)}
                if hit_marks:
                    ctx.damage_cache["_marks_at_hit"] = {who: {
                        name: bears_mark(actor, ctx.actor.entity_id, name) for name in hit_marks}
                        for who, actor in ctx.engine.state.actors.items()}
                attack_event_start = len(ctx.engine.events)
                ctx.attack_result = None
                ctx.critical_hit = False
                first_damage_event = len(ctx.engine.events)
                _begin_strike(ctx)  # what a Weapon Method runs on this hit, and nothing from the previous one
                try:
                    from .attack_provenance import resolving
                    from .attack_provenance import resolving_defenses
                    from .attack_modes import strike
                    from .critical_attacks import typed_scope

                    with resolving_defenses(ctx.engine, spec), resolving(ctx, target, effect), strike(ctx.engine, ctx.actor, target, ctx.source, mode_provenance, obscuration=obscuration), typed_scope(ctx, target, spec, effect):
                        allowed = not _attack_refused(ctx, target, effect)
                        if not allowed or not spec["target_check"]():
                            from .attack_outcomes import discard_attempt_modes
                            discard_attempt_modes(ctx.engine, ctx.actor, sorted(strike_mode_ids))
                            if allowed:
                                ctx.rider(f"{ctx.action.display_name}: {target.display_name} is out of reach now (no attack made).")
                            break
                        forgone["unmade"] = 0
                        hit = ctx.engine._resolve_attack_spec(ctx.actor, target, spec, ctx.intent, source_definition_id=ctx.source, attack_index=index + 1, notify=False)
                        if beyond:
                            from .attack_modes import used
                            used(ctx.engine, ctx.actor, target, True, "DISADVANTAGE:long_range")
                        if spec.get('attack_redirected_from'):
                            target = ctx.engine.state.actors[spec['resolved_target_id']]
                            ctx = replace(ctx, target=target, targets=[target])
                            hp_before = spec['resolved_target_hp_before']
                            was_active = spec['resolved_target_was_active']
                finally:
                    ctx.engine._typed_pending_damage_type = previous_damage_type
                    ctx.engine._typed_damage_packet = previous_packet
                    damage_context.close_frame(ctx.engine, previous_damage_source)
                if not spec.get("attack_roll_occurred"):
                    from .attack_outcomes import discard_attempt_modes
                    discard_attempt_modes(ctx.engine, ctx.actor, sorted(strike_mode_ids))
                    if not spec.get('concealment_missed'):
                        continue  # Canceled/empty aims are not actual creature misses.
                # All aftermath uses the settled recipient, including misses and
                # Context-based riders. Keep the declaration for roll provenance
                # and the next strike in a sequence, never as the rider recipient.
                target = ctx.engine.state.actors.get(spec.get("resolved_target_id"), aimed_target)
                if target is not aimed_target:
                    ctx = replace(ctx, target=target, targets=[target])
                was_active, hp_before = before_attack[target.entity_id]
                ctx.attack_damage_context = spec.get("resolved_attack_context") if hit else None
                ctx.attack_defense_spec = spec
                if hit and spec.get("component_sources"):
                    _credit_components(ctx, spec, first_damage_event)
                ctx.attack_result = next((dict(event.payload) for event in reversed(ctx.engine.events[attack_event_start:])
                    if event.event_type == "ATTACK_ROLLED" and event.actor_id == ctx.actor.entity_id
                    and event.source_definition_id == ctx.source
                    and event.payload.get("reason") == f"ATTACK:{ctx.source}:{index + 1}"), None)
                attack_event = next((event for event in ctx.engine.events[first_damage_event:]
                                     if event.event_type == "ATTACK_ROLLED" and event.actor_id == ctx.actor.entity_id
                                     and event.source_definition_id == ctx.source
                                     and event.payload.get("reason") == f"ATTACK:{ctx.source}:{index + 1}"), None)
                if attack_event is not None and index > 0:
                    attack_event.payload["attack_sequence_index"] = index + 1
                ctx.critical_hit = bool(hit and ctx.attack_damage_context and ctx.attack_damage_context.critical)
                ctx.attack_mode_consumption_pending = True
                if hit and not target.active:
                    from .hit_settlement import drain, finish as finish_hit
                    drain(ctx.engine, ctx.attack_damage_context)
                    finish_hit(ctx.engine, ctx.attack_damage_context)
                # The roll's result, before later hit consumers make their own damage rolls:
                # spent roll-modifier reservations, a choose-hit-target list and a weapon hit chain's capture.
                from .roll_modifiers import commit_reservation
                from .attack_completion import chain_result

                commit_reservation(ctx, target, hit, ctx.critical_hit)
                for key, shot in marks:
                    from .condition_requirements import remove_instance
                    if shot.get("shared") and shot["shooter"] != ctx.actor.entity_id:
                        continue
                    if not shot.get("shared") and not shot.get("persistent"):
                        remove_instance(ctx.engine, target, key, ctx.source)
                    bonus = shot.pop("damage", None)
                    if shot.get("persistent"):
                        shot.pop("advantage", None)
                    if hit and bonus:
                        run_effects(ctx.on_hit_context(target), [bonus])
                remember_choice_hits(ctx, target, hit, ctx.critical_hit)
                chain_result(ctx, target, hit, ctx.critical_hit)
                _notify_damage_dealt(ctx, target, first_damage_event)
                from .hit_settlement import consequence
                settled_ctx = ctx
                def attack_benefits(settled_ctx=settled_ctx, target=target):
                    _use_vex(settled_ctx.engine, settled_ctx.actor, target)
                consequence(settled_ctx, attack_benefits)
                ctx.attack_mode_consumption_pending = False
                kind = "unarmed" if effect.get("attack_kind") == "unarmed" or ".natural." in ctx.source else "weapon" if ctx.typed.get("weapon") is not None else "other"
                if hit:
                    from .living_sources import after_strike
                    after_strike(ctx, target, kind, first_damage_event)
                    hits += 1
                    if target.active and hits == int(effect.get("after_hits") or 0):
                        run_effects(ctx.on_hit_context(target), effect.get("after_hits_effects") or [])
                    from functools import partial
                    from .creature_types import kind_bonus_landed, unarmed_kind_landed
                    from .loadout import paid_hit
                    from .path_numbers import paid_hit as paid_unarmed_hit
                    from .granted_movement import step_after_a_finishing_hit

                    paid_hit(ctx, target, kind)  # a paid weapon-hit option, asked now
                    # The hit's own consequences, each queued behind the hit's damage: creature-kind bonuses spent, a
                    # path's paid unarmed hit, a melee rider state and a step after a finishing hit.
                    consequence(ctx, partial(unarmed_kind_landed, ctx, target, kind))
                    consequence(ctx, partial(kind_bonus_landed, ctx, target, kind))
                    consequence(ctx, partial(paid_unarmed_hit, ctx, target, kind))
                    consequence(ctx, partial(melee_hit, ctx, target, kind))
                    consequence(ctx, partial(step_after_a_finishing_hit, ctx, target, kind))
                    from .attack_notifications import finish
                    finish(ctx, target, kind, spec)
                else:
                    from .creature_types import kind_bonus_missed, unarmed_kind_missed
                    from .zones import field_step
                    from .roll_modifiers import release_reservation

                    unarmed_kind_missed(ctx, target)
                    kind_bonus_missed(ctx, target)
                    field_step(ctx, target)
                    release_reservation(ctx, target)
                ctx.damage_cache["last_hit"] = hit
                if hit and target.active:
                    from . import stances

                    stances.after_hit(ctx, target, kind="unarmed" if effect.get("attack_kind") == "unarmed" or ".natural." in ctx.source
                                      else "weapon" if ctx.typed.get("weapon") is not None else "other")  # the Ruin Forms
                if hit and effect.get("attack_kind") == "unarmed" and any(
                        event.event_type == "DAMAGE_COMMITTED" and target.entity_id in (event.target_ids or ()) and int((event.payload or {}).get("hp_damage") or 0)
                        + int((event.payload or {}).get("temporary_hp_absorbed") or 0) > 0 for event in ctx.engine.events[-12:]):
                    open_guard(ctx, target, damaged=True)  # Iron Fist: an Unarmed Strike that deals damage Opens the target
                from . import stealth

                # The attack reveals a hidden attacker once the hit has settled.
                reveal_ctx = ctx
                def reveal(reveal_ctx=reveal_ctx, target=target, hit=hit):
                    stealth.after_attack(reveal_ctx.engine, reveal_ctx.actor, target, bool(hit), reveal_ctx.source)
                consequence(reveal_ctx, reveal)
                ranged_attack = spec.get("range_ft") is not None and int(spec.get("range_ft") or 0) > 5
                _after_own_blow(ctx, target, was_active=was_active, hit=bool(hit), ranged=ranged_attack, hp_before=hp_before)
                resolved_ctx = ctx
                def resolved(resolved_ctx=resolved_ctx, target=target, hit=hit, effect=effect):
                    from .path_numbers import consume_unarmed_damage
                    consume_unarmed_damage(resolved_ctx, target, bool(hit), effect)  # a path's next-unarmed-damage bonus is spent
                consequence(resolved_ctx, resolved)
                if not hit and ctx.actor.modifiers:
                    from .weapon_delivery import weapon_identity
                    weapon_riders(ctx, weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, ctx.action.parameters))
                if not hit and target.active and target.entity_id in getattr(ctx.engine, "typed_actor_ids", set()):
                    from . import typed_reactions
                    typed_reactions.on_attack_missed(ctx.engine, ctx.actor, target, spec, ctx.intent)
                    turned = spec.get("turned_on") or effect.get("turned") or {}
                    if not turned and target.conditions:
                        from .creature_attachment import receipt, carrier
                        sharing = receipt(target)
                        if sharing and (host := carrier(ctx.engine, target)) and (
                                sharing.data.get("host_struck") or sharing.data.get("share_space") and not ranged_attack and host is not ctx.actor):
                            turned = {"foes": [host.entity_id]}
                    if turned.get("foes"):  # an answer turned it on another creature, or it bounces on
                        _strike_again(attack_context, effect, turned, spec["settled_roll"])
                if not hit and spec.get("attack_roll_occurred"):
                    ctx.damage_cache.setdefault("missed_foes", []).append(target)
                    if (hold := effect.get("hold_missed")) and ctx.damage_cache.get("delivery") and ctx.typed.get("weapon_source_id"):
                        from .effect_kinds import held_deliveries
                        weapon = ctx.typed["weapon_source_id"]
                        if not any(c.data["weapon"] == weapon for c in held_deliveries(ctx.actor)):
                            for part in on_hit:
                                if part["type"] == "if_state" and active(ctx.engine, ctx.actor, *part["names"]):
                                    run_effects(ctx.on_hit_context(target), [hold])
                if not hit and on_miss and target.active:
                    from .effect_eligibility import attack_damage_occurrence
                    with attack_damage_occurrence(ctx):
                        missed_ctx = Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, [target], target, ctx.damage_cache,
                                             area_harmful_scope=ctx.area_harmful_scope,
                                             explicit_self_recipient=getattr(ctx, "explicit_self_recipient", False))
                        if any(row.get("type") == "half_damage" and not row.get("effects") for row in on_miss):  # with ``effects`` only those, halved
                            _half_save_damage(missed_ctx, on_hit if damage is not None else [{"type": "damage", "weapon_damage": True}, *on_hit])
                        run_effects(missed_ctx, on_miss)
                aftermath_ctx = ctx
                def aftermath(aftermath_ctx=aftermath_ctx, target=target, hit=hit, spec=spec, ranged_attack=ranged_attack):
                    if hit and aftermath_ctx.typed.get("pair_role"):
                        _paired_rhythm(aftermath_ctx)
                    _pair_turn(aftermath_ctx, target.entity_id, bool(hit))
                    from . import typed_reactions

                    if spec.get('attack_roll_occurred'):
                        typed_reactions.after_d20(aftermath_ctx.engine, aftermath_ctx.actor, "attack", success=bool(hit), other=target, melee=not ranged_attack,
                                                  natural=spec.get('attack_natural_result'), source_id=aftermath_ctx.source)
                    elif spec.get('concealment_missed'):
                        typed_reactions.after_attack_miss(aftermath_ctx.engine, aftermath_ctx.actor, melee=not ranged_attack, source_id=aftermath_ctx.source)
                    # An outcome set after this attack resolved ("turn the success into a failure") came too late for it; it must not
                    # carry over to the attacker's next roll.
                    (getattr(aftermath_ctx.engine, "_typed_roll_outcome", None) or {}).pop(aftermath_ctx.actor.entity_id, None)
                    if aftermath_ctx.typed.get("pair_role") == "answer":  # "you make your Paired Strike while wielding a third weapon"
                        typed_reactions.on_own_event(aftermath_ctx.engine, aftermath_ctx.actor, target, "own_action", action="paired_strike")
                consequence(aftermath_ctx, aftermath)
                hit_cache = None
                if hit and target.active:
                    # Each hit rolls its own on-hit dice (Extra Attack); per-activation flags such as potency carry over.
                    hit_cache = {key: value for key, value in ctx.damage_cache.items() if isinstance(key, str)}
                    inner = ctx.on_hit_context(target, damage_cache=hit_cache,
                                               attack_damage_context=spec.get('resolved_attack_context'),
                                               attack_defense_spec=spec)
                    # A weapon maneuver (Trip, Grapple, ...) rides one hit of the Attack action.
                    riders = on_hit
                    if converted := spec.get("hit_type"):
                        riders = [{**r, "damage_types": [converted]} if r is not damage and r["type"] in ("damage", "extra_damage") else r for r in on_hit]
                    first = [row for row in riders if row is not damage and row.get("first_hit_only")]
                    from .effect_eligibility import attack_damage_occurrence
                    with attack_damage_occurrence(inner):
                        run_effects(inner, [row for row in riders if row is not damage and not row.get("first_hit_only")
                                            and (not row.get("later_hits_only") or hit_cache.get("_maneuver_used"))]
                                    + ([] if hit_cache.get("_maneuver_used") else first))
                    if first:
                        hit_cache["_maneuver_used"] = True
                    merged = {key: value for key, value in hit_cache.items() if isinstance(key, str)}
                    ctx.damage_cache.update(merged)
                    if target.active:
                        _on_hit_bonuses(inner, target, effect, damage_type)
                    # This hit's own on-hit effects have now executed: the selected attack modifiers apply, collected
                    # with the hit's damage (combat/critical_attacks.apply_selected).
                    from .critical_attacks import apply_selected
                    apply_selected(ctx, target, kind)
                from .hit_settlement import drain, finish as finish_hit
                if hit:
                    drain(ctx.engine, ctx.attack_damage_context)
                    if hit_cache is not None:
                        ctx.damage_cache.update({key: value for key, value in hit_cache.items()
                                                 if isinstance(key, str) and (key not in merged or merged[key] is not value)})
                # A post-attack rider must run after every explicitly attached packet,
                # including late bonuses, and before this sequence's next attack.
                if hit and spec.get('resolved_attack_context') is not None:
                    ctx.engine._run_final_riders('attack_damage_final', ctx.engine, ctx.actor, target,
                                                spec['resolved_attack_context'], ctx.intent)
                    from .attack_notifications import finish
                    finish(ctx, target, kind, spec, point='hit_settled')
                    # Only the packets attached to this roll count, including late on-hit damage.
                    if target.active and not spec.get("turned") and any(
                            ev.event_type == "DAMAGE_COMMITTED" and target.entity_id in ev.target_ids
                            and ev.payload.get("hit_roll_id") == ctx.attack_damage_context.roll_id
                            and ev.payload["reduced_to"] < ev.payload["rolled_or_pending_damage"]
                            for ev in ctx.engine.events[first_damage_event:]):
                        from .typed_reactions import answer_attack
                        answer_attack(ctx.engine, ctx.actor, target, spec, ctx.intent, ranged_attack, ("attack_reduced",))
                        if spec.get("turned_on"):
                            _strike_again(attack_context, effect, spec["turned_on"], spec["settled_roll"])
                finish_hit(ctx.engine, ctx.attack_damage_context)
                ctx.attack_damage_context = None
                from .loadout import return_inscription
                return_inscription(ctx, target, hit, effect)  # a returning weapon is back once its throw is settled
                from .attack_completion import notify as complete_attack
                reacted = complete_attack(ctx.engine, ctx.actor, target, spec, ctx.intent, ctx.source, bool(hit), index + 1, kind=kind)
                if ctx.engine.state.terminal_result is None:
                    from .typed_reactions import on_event
                    on_event(ctx.engine, {"kind": "strike_settled", "actor": ctx.actor, "subject": target,
                                          "source_id": ctx.source, "attack_spec": spec, "ranged": False,
                                          "new_hold": ctx.damage_cache.pop("_new_hold", None)})
                target, ctx = aimed_target, aimed_ctx
                if reacted and not can_continue(ctx.engine, ctx.actor):
                    return
        if forgone.get("unmade"):
            keep_unmade(ctx, forgone["unmade"])


# ------------------------------------------------------------------ later hits
# "Once per turn when you hit with an unarmed strike, deal an additional 2d6" (Oni Form, Lightning-God Body,
# Gather Charge's "the next time you hit", Demon Mark's "when you damage it"): using the ability registers a
# bonus on its holder for the ability's duration; each later hit by that holder that meets the printed
# limits deals it. The holder is the caster, except an ally-applies row (Weapon Hymn tunes an ally's
# weapon), whose subject carries the bonus and spends it on that subject's own hits.
_DAMAGE_WORDS = ("acid", "cold", "fire", "force", "lightning", "necrotic", "poison", "psychic", "radiant", "thunder")


def _on_hit_holder(ctx: Context, effect: dict[str, Any]) -> ActorState | None:
    """Who carries a deferred on-hit bonus: the effect's subject when its data names that subject
    (``applies_to: ally`` -- an ally's tuned weapon spends the bonus on the ally's hits), otherwise
    the caster. None when an ally row was used with no ally named: nobody carries it, never the caster.
    A Reaction's ally is the creature it protects. Pure: reads only the effect row and the use's chosen target."""
    if effect.get("applies_to") == "ally":
        return ctx.engine.state.actors.get(ctx.typed.get("protects") or "") or ctx.target
    return ctx.actor


def _register_on_hit(ctx: Context, effect: dict[str, Any]) -> None:
    on_hit = require_on_hit(effect, ctx.source)
    own = effect.get("expires_on") or effect.get("duration") not in (None, "instant")
    instant = ((ctx.typed.get("duration") or {}).get("kind") or "instant") == "instant"
    if on_hit is None or instant and not own and on_hit["limit"] != "next":
        return  # nothing lasts to carry the bonus; one for the next hit waits for that hit
    holder = _on_hit_holder(ctx, effect)
    if holder is None:
        return  # an ally row with no ally named: there is nobody to carry the bonus
    evidence = " ".join(str(effect.get("evidence") or "").split())
    bound = ctx.target.entity_id if ctx.target is not None and on_hit["bound"] else ""
    weapon = str(ctx.damage_cache.get("_on_hit_weapon_id") or "")
    value = f"{bound}|{evidence}" + (f"|{weapon}" if weapon else "")
    for mid, modifier in list(holder.modifiers.items()):  # using it again refreshes the bonus
        if (modifier.target_field == "typed_on_hit" and modifier.source_definition_id == ctx.source
                and (str(modifier.value).split("|") + [""])[:3] == (value.split("|") + [""])[:3]):
            del holder.modifiers[mid]  # logged, so the Gate 3 replay removes it too
            ctx.engine._append_event("MODIFIER_REMOVED", ctx.source, actor_id=holder.entity_id, target_ids=(holder.entity_id,),
                                     payload={"modifier_id": mid, "reason": "REFRESHED"})
    if on_hit.get("hits"):  # "it ends after three hits": the hits still left
        value = f"{bound}|{evidence}|{weapon}|{on_hit['hits']}"
    ctx.engine._add_modifier(holder, ctx.source, "typed_on_hit", "ADD", value, "SELF",
                             expires_on=effect_expiry(ctx, effect, holder) if own else None if instant else ctx.expires_on())


# ------------------------------------------------------------------ later resource gains
# "When it drops to 0 HP, gain 1 Devoured Essence" (Demon Mark), "the first time you hit ..., gain 1 X": using the
# ability registers a watch on the actor for its duration (bound to this target when the text says "it"); the
# actor's own hit, kill or an enemy's failed save (typed_reactions.on_own_event) runs the effect then.
_WATCH_BOUND = re.compile(r"\b(?:it|the target|that creature|the marked creature)\b", re.I)


def _register_watch(ctx: Context, effect: dict[str, Any]) -> None:
    from .reaction_triggers import classify_trigger

    evidence = " ".join(str(effect.get("evidence") or "").split())
    kind = classify_trigger(evidence).kind
    if not kind.startswith("own_"):
        return
    bound = ctx.target.entity_id if ctx.target is not None and _WATCH_BOUND.search(evidence) else ""
    if kind == "own_kill" and ctx.target is not None and bound and not ctx.target.active:
        _run_watched(ctx.engine, ctx.actor, ctx.target, ctx.source, evidence)  # this very use already brought it down
        return
    value = f"{kind}|{bound}|{evidence}"
    for mid, modifier in list(ctx.actor.modifiers.items()):  # using it again refreshes the watch
        if modifier.target_field == "typed_watch" and modifier.source_definition_id == ctx.source and modifier.value == value:
            del ctx.actor.modifiers[mid]
            ctx.engine._append_event("MODIFIER_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                                     payload={"modifier_id": mid, "reason": "REFRESHED"})
    ctx.engine._add_modifier(ctx.actor, ctx.source, "typed_watch", "ADD", value, "SELF",
                             expires_on=ctx.expires_on() or "END_OF_CURRENT_TURN")


def _run_watched(engine: Any, actor: ActorState, other: ActorState | None, source: str, evidence: str) -> None:
    action = engine.action_catalog.get(source)
    typed = ((action.parameters or {}).get("typed") or {}) if action is not None else {}

    def walk(rows: list[Any]):
        for row in rows or []:
            if isinstance(row, dict):
                yield row
                for branch in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
                    yield from walk(row.get(branch))

    effect = next((row for row in walk(typed.get("effects")) if row.get("deferred") and " ".join(str(row.get("evidence") or "").split()) == evidence), None)
    if effect is None or action is None:
        return
    run_effects(Context(engine, actor, action, None, typed, [other] if other is not None else [], other, {"_potency_used": True}),
                [{**effect, "deferred": False}])


def run_watches(engine: Any, actor: ActorState, other: ActorState | None, kind: str) -> None:
    """The watches this own event answers (called from typed_reactions.on_own_event)."""
    for mid, modifier in list(actor.modifiers.items()):
        if modifier.target_field != "typed_watch" or mid not in actor.modifiers:
            continue
        watched, bound, evidence = (str(modifier.value).split("|", 2) + ["", ""])[:3]
        if watched != kind or (bound and (other is None or bound != other.entity_id)) or (kind == "own_kill" and bound):
            continue  # a bound kill watch is run by run_kill_watches, whoever the killer
        if re.search(r"\bonce (?:per|each) (?:turn|round)\b", evidence, re.I):
            key = f"typed_watch_once:{mid}"
            if actor.turn_flags.get(key) == engine.state.round_number:
                continue
            actor.turn_flags[key] = engine.state.round_number
        elif re.search(r"\bthe (?:first|next) time\b", evidence, re.I) or (kind == "own_kill" and bound):
            del actor.modifiers[mid]  # used up (a bound kill watch has nothing left to watch)
            engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=actor.entity_id,
                                 target_ids=(actor.entity_id,), payload={"modifier_id": mid, "reason": "CONSUMED"})
        _run_watched(engine, actor, other, modifier.source_definition_id, evidence)


def _registered_effect(engine: Any, source: str, evidence: str) -> dict[str, Any] | None:
    """The deferred damage row a held bonus names, in the Action's effects, a Reaction's or those of a lasting rule."""
    action = engine.action_catalog.get(source)
    rows = list(((action.parameters or {}).get("typed") or {}).get("effects") or []) if action is not None else [
        effect for table in (engine.typed_reaction_rows, engine.typed_passive_rows) for held in table.values()
        for row in held if row.get("feature_id") == source for effect in row.get("effects") or []]

    def walk(rows: list[Any]):
        for row in rows or []:
            if isinstance(row, dict):
                yield row
                for branch in ("on_hit", "on_miss", "on_fail", "on_success", "effects", "options"):
                    yield from walk(row.get(branch))

    return next((row for row in walk(rows) if row.get("deferred") and row.get("type") == "extra_damage"
                 and " ".join(str(row.get("evidence") or "").split()) == evidence), None)


def _hit_qualifies(ctx: Context, target: ActorState, attack: dict[str, Any], damage_type: str, clause: str, method_name: str = "") -> bool:
    """The printed limit on which hits count ("with an unarmed strike, melee weapon attack, or Lightning Lash",
    "a creature bearing your Spear Intent"); a limit combat cannot check keeps the bonus off."""
    mark = re.search(r"bearing your ([A-Z][\w' -]*)", clause)
    if mark:
        return bears_mark(target, ctx.actor.entity_id, mark.group(1).strip())
    kind = str(attack.get("attack_kind") or "")
    ranged = ctx.typed.get("range_ft") is not None and int(ctx.typed.get("range_ft") or 0) > 5 or kind.endswith("ranged")
    name = ctx.action.display_name.lower()
    alternatives = [part.strip() for part in re.split(r",|\bor\b", re.sub(r"^\s*(?:with|using)\s+", "", clause.strip(), flags=re.I)) if part.strip()]
    if not alternatives or all(re.fullmatch(r"(?:during each of your turns|each turn|it)", part, re.I) for part in alternatives):
        return True
    for part in alternatives:
        text = part.lower()
        if method_name and text == method_name.lower():
            return True
        if "unarmed" in text:
            if kind == "unarmed" or "unarmed" in name:
                return True
            continue
        checks = []
        if "melee" in text:
            checks.append(not ranged)
        if "ranged" in text:
            checks.append(ranged)
        if "weapon" in text:
            from .weapon_delivery import is_weapon_hit

            checks.append(is_weapon_hit(ctx, attack))
        if "cultivation" in text:
            checks.append(kind.startswith("cultivation"))
        words = [word for word in _DAMAGE_WORDS if word in text]
        if words:
            checks.append(damage_type.lower() in words or any(word in name for word in words))
        if checks:
            if all(checks):
                return True
        elif re.sub(r"^(?:a|an|the)\s+", "", text) in name:
            return True  # a named ability ("Source Pulse")
    return False


def on_hit_turn_key(engine: Any, actor: ActorState, source: str, evidence: str) -> tuple[str, str]:
    """The transient per-turn gate a "once per turn" later-hit rider is keyed to.

    Both this module's ``_on_hit_bonuses`` and a plug-in that folds such a rider into the
    printed damage roll (combat/roll_modifiers.py) resolve the same ``(key, turn)`` pair
    here, so a rider consumed by the roll is not also fired as its own packet afterwards.
    A turn belongs to the current actor, not the rider's owner; the flag is transient.
    """
    current = engine.state.actors[engine.state.current_actor_id]
    turn = f"{engine.state.round_number}:{engine.state.current_slot_index}:{current.entity_id}:{current.turns_started}"
    return f"_round_typed_on_hit:{source}:{evidence}", turn


def on_hit_rider_available(engine: Any, actor: ActorState, key: str, turn: str, target_id: str) -> bool:
    """Read the shared turn/moment gate without reserving or spending a rider.

    Used by the executor and roll_modifiers' candidate/reservation path. A
    nested hit cannot reopen a spent rider by changing the turn counter.
    Characters without a qualifying rider never call this presentation-free seam.
    """
    moment = getattr(engine, "_typed_moment", None)
    return actor.turn_flags.get(key) != turn and (moment is None or (actor.entity_id, key, target_id) not in moment)


def spend_on_hit_rider(engine: Any, actor: ActorState, key: str, turn: str, target_id: str) -> bool:
    """Atomically claim a landed rider for its turn and resolution moment.

    Shared by ordinary on-hit packets and roll_modifiers' landed damage rolls.
    Return False when already spent. Missed attack reservations do not call it;
    the existing string turn flag persists, while the moment set is never saved.
    """
    if not on_hit_rider_available(engine, actor, key, turn, target_id):
        return False
    _moment_already_spent(engine, actor.entity_id, key, target_id)
    actor.turn_flags[key] = turn
    return True


def named_hit_method(ctx: Context, target: ActorState, name: str) -> None:
    """Notify deferred named-hit riders after a method actually executes.

    Used by inline methods and source_feature hit packets. No persisted state
    or catalog edits: the ordinary per-turn rider gate owns deduplication.
    Broad hit/damage riders stay with their normal delivery checkpoint.
    """
    notice = getattr(ctx, "attack_notice", None)
    landed = bool(ctx.attack_damage_context is not None or (notice is not None and notice.hit))
    if landed and target is not None and target.active:
        _on_hit_bonuses(ctx, target, ctx.attack_effect or {}, "", method_name=name)


def _spend_hit(ctx, mid, modifier):
    bound, evidence, weapon_id, left = (str(modifier.value).split("|") + ["", ""])[:4]
    del ctx.actor.modifiers[mid]
    ctx.engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=ctx.actor.entity_id,
                             payload={"modifier_id": mid, "reason": "CONSUMED"})
    if left and int(left) > 1:
        ctx.engine._add_modifier(ctx.actor, modifier.source_definition_id, "typed_on_hit", "ADD", f"{bound}|{evidence}|{weapon_id}|{int(left) - 1}",
                                 "SELF", expires_on=modifier.expires_on)


def weapon_riders(ctx, weapon, obj=None):
    """A miss spends ammunition. An object hit also spends the weapon's coatings."""
    from .objects import allows
    rows = []
    for mid, modifier in list(ctx.actor.modifiers.items()):
        if modifier.target_field != "typed_on_hit":
            continue
        bound, evidence, key, left = (str(modifier.value).split("|") + ["", ""])[:4]
        if not key or key != weapon or bound:
            continue
        effect = _registered_effect(ctx.engine, modifier.source_definition_id, evidence)
        if effect.get("ammunition") or obj is not None and left:
            _spend_hit(ctx, mid, modifier)
            if obj is not None:
                rows.extend(dict(row, feature_id=modifier.source_definition_id, cl=ctx.numbers["cl"])
                            for row in effect.get("object_hit", ()) if allows(obj, row))
    return rows


def _on_hit_bonuses(ctx: Context, target: ActorState, attack: dict[str, Any], damage_type: str, *, damage_only: bool = False,
                    method_name: str = "") -> None:
    """``damage_only``: damage dealt without an attack roll -- only a "when you damage it"/"deal damage" bonus counts."""
    for mid, modifier in list(ctx.actor.modifiers.items()):
        if modifier.target_field != "typed_on_hit" or mid not in ctx.actor.modifiers:
            continue
        bound, evidence, weapon_id, left = (str(modifier.value).split("|") + ["", ""])[:4]
        if weapon_id:
            from .weapon_delivery import available_weapons, is_weapon_hit, weapon_identity

            if (not is_weapon_hit(ctx, attack) or weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None)) != weapon_id
                    or weapon_id not in available_weapons(ctx.engine, ctx.actor)):
                continue
        if bound and bound != target.entity_id:
            continue
        effect = _registered_effect(ctx.engine, modifier.source_definition_id, evidence)
        if effect is None:
            continue
        on_hit = require_on_hit(effect, modifier.source_definition_id)
        if on_hit is None or (damage_only and on_hit["trigger"] != "damage"):
            continue
        if method_name and not on_hit["named"]:
            continue
        if not _hit_qualifies(ctx, target, attack, damage_type, on_hit["clause"], method_name):
            continue
        if on_hit["limit"] in ("once_per_turn", "once_per_own_turn"):
            # A turn belongs to the current actor, not the bonus owner. Persist
            # the ability/effect gate across owner's turn resets and refreshes.
            if on_hit["limit"] == "once_per_own_turn" and ctx.engine.state.current_actor_id != ctx.actor.entity_id:
                continue
            key, turn = on_hit_turn_key(ctx.engine, ctx.actor, modifier.source_definition_id, evidence)
            # One moment spends the rider once per target, whatever the turn identity does
            # while this resolution is still running (_moment_scope).
            if not spend_on_hit_rider(ctx.engine, ctx.actor, key, turn, target.entity_id):
                continue
        elif on_hit["limit"] == "next" or left:
            _spend_hit(ctx, mid, modifier)
        source_action = ctx.engine.action_catalog.get(modifier.source_definition_id)
        typed = ((source_action.parameters or {}).get("typed") or ctx.typed) if source_action is not None else ctx.typed
        if effect.get("weapon_damage"):  # "damage of the weapon's type": the weapon that hit
            typed = {**typed, "weapon": ctx.typed.get("weapon")}
        # A hit-triggered bonus belongs to this attack's shared defense budget.
        # A damage-triggered mark can also fire on a save/zone, so it remains
        # an independent packet even when this triggering damage was a hit.
        attached = ctx.attack_damage_context if on_hit["attach_to_attack"] else None
        bonus = ctx.on_hit_context(target, action=source_action or ctx.action, typed=typed,
                                   attack_damage_context=attached,
                                   damage_cache={"_potency_used": True, "_bonus": True})
        row = {**effect, "deferred": False, "applies_to": "target"}

        def land(bonus=bonus, row=row, effect=effect):
            """The bonus's own damage, then the nested rows it carries (an extra_damage row may state a
            further consequence of the same hit, e.g. Bitter Edge's Fracture Mark on a target standing
            in the user's Lattice). The nested rows run in the bonus context, so they see the creature
            actually hit and the same per-hit scopes; without an ``effects`` list nothing changes."""
            block_damage(bonus, row)
            nested = effect.get("effects") or []
            if nested:
                run_effects(bonus, copy.deepcopy(nested))

        if attached is None:
            from .hit_settlement import consequence
            consequence(ctx, land)
        else:
            land()


def levels_below(ctx: Context, subject: Any) -> int:
    """How many Cultivation Levels the creature is below the ability's user (negative: above)."""
    from .source_authority import effective_level

    return int(ctx.numbers.get("cl") or 1) - effective_level(ctx.engine, subject)


def condition_save_data(ctx: Context, effect: dict[str, Any], subject: Any = None) -> dict[str, Any]:
    """Snapshot explicit condition data and save provenance for direct or delayed application.

    A delay must retain the original ability/DC, not reconstruct them from the caster when it ends. Rule-specific
    defaults and condition-state hooks remain the caller's responsibility. ``origin_save`` alone never schedules
    a repeat and may come from either initial save outcome.
    """
    from .cost_reductions import seal_cap

    data = copy.deepcopy(effect.get("condition_data") or {})
    if choice := data.pop("on_roll", None):
        from .d20_rewrite import held_offer
        data["rewrite"] = held_offer(ctx, data["label"], choice)
    seal_cap(data.get("rule"), ctx.numbers)
    if (plus := (data.get("rule") or {}).get("cost_plus")) and isinstance(plus["amount"], str):  # "-pb", "-double_pb": it costs less
        plus["amount"] = -int(ctx.numbers["pb"]) * (2 if "double" in plus["amount"] else 1)
    if (cut := (data.get("rule") or {}).get("cost_cut")) and isinstance(cut["amount"], str):
        cut["amount"] = ctx.formula(cut["amount"])
    if data.get("tether_here"):
        data["tether_at"] = ctx.target.position.model_dump(mode="json")
    if effect.get("repeat_save"):
        data["repeat_save"] = {"dc": (ctx.origin_save or {}).get("dc") or published_total(ctx.numbers.get("save_dc"), default=10),  # the save being repeated
                               **copy.deepcopy(effect["repeat_save"])}
        if data["repeat_save"].get("ability") == "original":
            data["repeat_save"]["ability"] = ctx.origin_save["ability"]
        inherited = (ctx.origin_save or {}).get("named") or []
        if inherited:
            data["repeat_save"]["named"] = list(dict.fromkeys([
                *(data["repeat_save"].get("named") or []), *inherited]))
        if data["repeat_save"].get("by_gap"):  # [[3, 2], [6, 0]]: from 3 CL below the user every second turn, from 6 never
            repeat = data["repeat_save"]
            repeat["every"] = next((every for lower, every in reversed(repeat.pop("by_gap")) if levels_below(ctx, subject) >= lower), 1)
            repeat["since"] = subject.turns_started
            if not repeat["every"]:
                del data["repeat_save"]
                data["anchor"] = 1  # a rider_repeat_group still ends with it
        if data.get("repeat_save", {}).get("waits_by_gap"):  # [5, 2]: from 5 CL below the user, not during its first 2 turns
            gap, turns = data["repeat_save"].pop("waits_by_gap")
            if levels_below(ctx, subject) >= gap:
                data["repeat_save"]["from_turn"] = subject.turns_started + turns + 1
    elif ctx.origin_save:
        data["origin_save"] = copy.deepcopy(ctx.origin_save)
    return data


def renew(ctx: Context, subject: ActorState, condition_id: str, giver: str, expires: str, *, any_ability: bool = False) -> None:
    """The same timed condition from the same ability and user starts again instead of being there twice, each with its own save."""
    clock = str(expires).split(":")[0]
    for iid, old in list(subject.conditions.items()):
        if (old.condition_id, old.source_actor_id) == (condition_id, giver) and (
                any_ability or old.source_definition_id == ctx.source and clock != "UNTIL_REMOVED" and str(old.expires_on).split(":")[0] == clock):
            del subject.conditions[iid]
            ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(subject.entity_id,),
                                     payload={"condition_id": condition_id, "instance_id": iid, "reason": "REFRESHED"})


def deeper(ctx: Context, subject: ActorState, condition_id: str, giver: str, least: int, steps: list[Any]) -> int:
    """How deep a condition with ``deepens`` (combat/rules/typed_conditions.json: [[2, data], [3, data]]) now is: one step more than
    this user has already brought it on the creature, at most once a turn. ``least``: the effect's own ``deep``, "three times at once"."""
    stood = max((int((old.data or {}).get("count") or 1) for old in subject.conditions.values()
                 if old.condition_id == condition_id and old.source_actor_id == giver), default=0)
    flag = f"typed_once_turn:deeper:{condition_id}:{subject.entity_id}"
    once, ctx.actor.turn_flags[flag] = ctx.actor.turn_flags.get(flag), True
    return min(steps[-1][0], max(least, stood + (not once or not stood)))


def block_condition(ctx: Context, effect: dict[str, Any]) -> None:
    if str(effect.get("condition") or "").lower() == "invisible" and any(
            row.get("no_invisible") for subject in effect_subjects(ctx, effect, harmful=False) for row in condition_rules(subject)):
        return  # Unsettle Invisibility
    from . import typed_reactions

    name = str(effect.get("condition") or "").lower()
    if name in ("grappled", "pinned"):
        from .creature_passage import come_back
        come_back(ctx.engine, ctx.actor, ctx.source)
    if name == "the ended one":  # in answer to an effect that ends: it holds on
        name = ctx.engine._event_told["condition"]
    if not name or name == "none":
        return
    stands_up = bool(rules()["conditions"].get(name, {}).get("ends_on_stand_up"))
    for subject in effect_subjects(ctx, effect, harmful=True):
        data: dict[str, Any] = {}
        # Never permanent: without a stated duration it ends with the affected creature's next turn (not the user's own
        # turn); Prone lasts until the creature stands up (combat/rules/typed_conditions.json); a grapple
        # lasts until the creature escapes or the grappler lets go. The effect's own duration comes first.
        giver = ctx.typed["from_holder"] if name == effect.get("from_holder") else ctx.actor.entity_id
        stated = effect_expiry(ctx, effect, subject, condition=True, modifier_source_actor_id=giver)
        expires = "UNTIL_REMOVED" if effect.get("until_escape") else "STAND_UP" if stands_up else stated or "END_OF_HOLDER_NEXT_TURN"
        if name == "disarmed":
            # Disarming a creature that holds your taken weapon knocks yours loose (the attacker picks what drops);
            # it lands at the creature's feet for you to pick up.
            yours, weapon = resolve_disarm_weapon(ctx.engine, ctx.actor, subject)
            if yours is not None:
                data = {key: value for key, value in ctx.actor.conditions[yours].data.items() if key != "held_by"}
                _reapply_weapon_state(ctx, ctx.actor, yours, {**data, "dropped_at": subject.position.model_dump(mode="json")})
                continue
            # Otherwise the target drops its best weapon; it attacks with it again once it spends the pick-up.
            if weapon is None:
                continue  # nothing in hand to knock away
            # It lands in the creature's space and stays there until picked up (within 5 ft).
            data, expires = {"disables_action": weapon, "dropped_at": subject.position.model_dump(mode="json")}, "UNTIL_REMOVED"
            if effect.get("lands_inside"):  # "relocate it inside the Darkness": as far from the creature as the area allows
                from . import zones

                cells = [cell for zone in zones.owned(ctx.engine, ctx.actor, effect["lands_inside"]) if zones._inside(ctx.engine, subject, zone)
                         for cell in zone.affected_cells]
                far = max(cells, key=lambda cell: (max(abs(cell.x - subject.position.x), abs(cell.y - subject.position.y)), cell.x, cell.y))
                data["dropped_at"] = far.model_dump(mode="json")
        elif name == "burning":
            # Tianxia Burn: Fire damage equal to the burner's Proficiency Bonus at the start of the creature's turn,
            # until the start of the burner's next turn unless stated; burns from one cultivator do not stack.
            # A talent's own dice (``burn_dice`` {"count", "sides"}) or the burner's condition rule ``burn`` {"dice", "pb"} makes them stronger.
            from .gate2_engine import burn_data, burn_worth

            data = burn_data(ctx, effect)
            if not stated:
                expires = "START_OF_SOURCE_NEXT_TURN"
            burns = [(iid, old) for iid, old in subject.conditions.items()
                     if old.condition_id == CONDITION_PREFIX + "burning" and old.source_actor_id == ctx.actor.entity_id]
            if any(burn_worth(old.data) > burn_worth(data) for _iid, old in burns):
                continue  # "keep the highest value"
            for iid, old in burns:
                del subject.conditions[iid]
                ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(subject.entity_id,),
                                         payload={"condition_id": old.condition_id, "instance_id": iid})
        elif name in ("grappled", "pinned"):
            # Escape: an Action, Athletics or Acrobatics against the grapple's DC; it ends past the grappler's reach.
            # A pin is a deeper hold on a grappled creature: the first escape breaks the pin, a second the grapple.
            data = {"escape_dc": published_total(ctx.numbers.get("save_dc"), default=10), "reach_ft": int(ctx.action.range_ft or 5)}
            from .action_geometry import record_for

            holder = ctx.engine.state.actors.get((record_for(ctx.engine, ctx.actor, ctx.source) or {}).get("id"))
            if holder is not None and holder.summon:  # the puppet whose hands these are, not its owner
                giver = holder.entity_id
            # General typed hold seam for effects whose printed escape is a repeated save.
            # Source-specific producers may continue writing the same retained condition data directly.
            if str(effect.get("escape_save") or "").upper() in {"STR", "DEX", "CON", "INT", "WIS", "CHA"}:
                data["escape_save"] = str(effect["escape_save"]).upper()
        data = {**data, **condition_save_data(ctx, effect, subject)}
        for mode, feet in data.items():  # "a Climb Speed equal to your Speed"
            if feet == "walk":
                data[mode] = ctx.engine._effective_speed(subject)
            elif feet == "half_walk":
                data[mode] = ctx.engine._effective_speed(subject) // 10 * 5
        if name == "no_opportunity_attacks" and "against" not in data and _AGAINST_YOU.search(
                f"{effect.get('on') or ''} {effect.get('evidence') or ''}"):
            # "cannot make opportunity attacks against you" bars only attacks on the user
            # (opportunity_permitted_against reads data["against"]); global wordings leave
            # the key off so they bar every mover. Same reading as block_reaction_denied.
            data["against"] = ctx.actor.entity_id
        if condition_immune(ctx.engine, subject, name, int(ctx.numbers.get("cl") or 0) or None) \
                or name == "prone" and subject is not ctx.actor and typed_reactions.anchor_holds(ctx.engine, subject, ctx.actor, "prone"):
            continue
        # condition_gained: offered before the condition actually lands, so a
        # resist/end reaction can prevent it outright rather than merely reacting after the fact.
        def transfer(recipient):
            block_condition(replace(ctx, target=recipient, targets=[recipient]), {**effect, "applies_to": "target"})

        if typed_reactions.offer_condition_gained(ctx.engine, subject, ctx.actor, name, transfer=transfer):
            continue
        # Condition state the row's own data asks for, attached without replacing condition save, immunity or
        # reaction handling: a charm bar's declaration DC and judged wound (combat/relations), a physical
        # grapple's part (posture) and a source restraint's escape. No answer, or more than one, keeps the
        # defaults; a lone False means the condition does not land.
        from .relations import captivate, declare_dc, judged_wound
        from .posture import record_grappling_part

        answers = (declare_dc(ctx, subject, effect), judged_wound(ctx, subject, effect),
                   record_grappling_part(ctx, subject, effect), action_escape_state(ctx, subject, effect))
        states = [state for state in answers if state is not None]
        if len(states) == 1:
            if states[0] is False:
                continue
            if isinstance(states[0], dict):
                data = {**data, **states[0].get("data", {})}
                expires = states[0].get("expires_on", expires)
        data.update(captivate(ctx, effect))
        if isinstance(effect.get('condition_label'), str):
            data['label'] = effect['condition_label']
        if effect.get('parent_condition'):  # one clause of that condition's effect: it ends with it
            data['ends_with_instance'] = parent_instance_id(subject, effect['parent_condition'], ctx.source, ctx.actor.entity_id)
        known, effects = rules()["conditions"].get(name, {}), ()
        of = typed_reactions._aspect(str(((ctx.action.parameters or {}).get("typed") or {}).get("source")))
        steps = known.get("deepens") if known.get("deepens_in") in (None, of) else None  # one Aspect's own way with a shared condition
        if steps:
            from .mark_limits import grown

            depth = deeper(ctx, subject, CONDITION_PREFIX + name, giver, int(effect.get("deep") or 1), steps)
            more = grown(steps, depth)
            effects = more.pop("effects", ())
            data.update(more, count=depth, label=f"{name.replace('_', ' ').title()}{' x' + str(depth) if depth > 1 else ''}")
        renew(ctx, subject, CONDITION_PREFIX + name, giver, expires, any_ability=bool(steps))
        ctx.engine._apply_condition(subject, CONDITION_PREFIX + name, ctx.source, giver, expires_on=expires, data=data)
        # A condition that is several rules at once (Hollowed: no Temporary HP, no ordinary Invisible) puts on the conditions
        # the engine already checks, for exactly as long (Hollowed showed no effect).
        for companion in rules()["conditions"].get(name, {}).get("companions") or []:
            ctx.engine._apply_condition(subject, CONDITION_PREFIX + companion, ctx.source, giver, expires_on=expires,
                                        data={"label": f"{name.replace('_', ' ').title()}: {companion.replace('_', ' ')}", "companion_of": name})
        from .typed_reactions import after_condition
        after_condition(ctx, name, subject)  # reaction rows that answer a condition once it has landed
        # The Reaction is lost only now: one that answers this very condition was still there to use.
        if (rules()["conditions"].get(name, {}).get("no_reactions") or (data.get("rule") or {}).get("no_reactions")) \
                and ctx.engine._has_condition(subject, CONDITION_PREFIX + name):
            from .reaction_spent import take
            take(ctx.engine, subject, ctx.source, lost=True)
        if effects:
            run_effects(replace(ctx, target=subject, targets=[subject]), copy.deepcopy(effects))
    if name == "disarmed":
        _reweigh(ctx)  # a weapon knocked away no longer weighs on its owner


def removal_refused(ctx: Context) -> bool:
    """A creature under the condition rule ``removal_denied`` ends no condition the next time it tries; that uses the rule up."""
    iid = next((iid for iid, held in ctx.actor.conditions.items() if ((held.data or {}).get("rule") or {}).get("removal_denied")), None)
    if iid is not None:
        ctx.engine._remove_condition_instance(ctx.actor, iid, ctx.source)
    return iid is not None


def block_remove_condition(ctx: Context, effect: dict[str, Any]) -> None:
    """End a typed condition on the subject ("end the Poisoned condition", Purify the Pulse's "Remove Blinded");
    ``return_inside``: choose an open square of this area when ending an absence.
    ``return_beside`` "first": it comes out beside the creature the ability was aimed at.
    ``conditions``: one of these, the user's choice,
    or every one of them with ``count`` "all" or their number (effect_endings.end_effect)."""
    if effect.get("conditions"):
        from .effect_endings import end_effect

        every = effect.get("count") in ("all", len(effect["conditions"]))
        end_effect(ctx, {**effect, "select": "any", "count": "all" if every else 1, "choose_instance": not every})
        return
    name = str(effect.get("condition") or "").strip().lower().removeprefix(CONDITION_PREFIX)
    if name == "$ended":
        name = ctx.damage_cache["ended_condition"]
    if not name or name == "none":
        return
    if name.startswith("state."):  # a state is named as printed, as ``state`` writes it
        name = "state." + slug(name[6:])
    subjects = ([ctx.target] if ctx.target is not None else [ctx.actor]) if effect.get("applies_to") == "target_or_self" \
        else effect_subjects(ctx, effect, harmful=False)  # Extinguish: yourself or an adjacent creature
    for subject in subjects:
        if subject is not None and subject.active:
            for iid, held in list(subject.conditions.items()):
                if held.condition_id == f"{CONDITION_PREFIX}{name}":
                    from .effect_endings import may_change
                    if not may_change(ctx, subject, held):
                        continue
                    if not name.startswith("state.") and removal_refused(ctx):
                        return
                    if effect.get("return_inside") or effect.get("return_beside"):
                        record = next(c for c in subject.conditions.values() if c.condition_id == RETURN and c.data["absence_id"] == iid)
                        record.data["return_inside"] = effect.get("return_inside")
                        if effect.get("return_beside"):
                            record.data["host"] = ctx.damage_cache["_first_target"]
                    ctx.engine._remove_condition_instance(subject, iid, ctx.source, expected=held, actor_id=ctx.actor.entity_id)


# Existing marker tokens remain readable for saved fights. New turn vocabulary
# comes from duration_turns, shared with effects rather than a second literal map.
def marker_expiry(kind: str) -> str | None:
    turn = duration_turn(kind)
    if turn and turn[1] == "source":
        return "START_OF_MARKER_NEXT_TURN" if turn[0] == "start" else "END_OF_MARKER_NEXT_TURN"
    return None


def expire_marks(engine: Any) -> None:
    """Remove every mark whose marker's deadline has passed (called as typed code runs, inside the engine's own
    transaction, so each removal is an ordinary CONDITION_REMOVED event and replays)."""
    from .effect_endings import skipped_expiry_slots
    current = engine.state.current_actor_id
    for holder in list(engine.state.actors.values()):
        for condition in list(holder.conditions.values()):
            if condition.expires_on not in ("END_OF_MARKER_NEXT_TURN", "START_OF_MARKER_NEXT_TURN"):
                continue
            marker = engine.state.actors.get(condition.source_actor_id)
            placed = int((condition.data or {}).get("marker_turn") or 0)
            turns = int(marker.turns_started) + skipped_expiry_slots(holder, condition) if marker is not None else placed + 2
            if condition.expires_on == "START_OF_MARKER_NEXT_TURN":
                over = turns > placed
            else:
                over = turns > placed + 1 or (turns == placed + 1 and current != condition.source_actor_id)
            if over and not mark_held(engine, holder, condition):
                engine._remove_condition_instance(holder, condition.instance_id, "system:typed.mark_expiry",
                                                  expected=condition, expiring=True)


def mark_held(engine: Any, holder: Any, condition: Any) -> bool:
    """Whether an area of the marker's that keeps this mark ("holds_marks", Domain Manifestation) covers the holder."""
    from .zones import _inside, typed_zones

    marker = condition.source_actor_id
    return any(zone.owner_id == marker and any(condition.condition_id == mark_condition_id(name, marker)
                                               for name in zone.trigger_profile.get("holds_marks") or ()) and _inside(engine, holder, zone)
               for zone in typed_zones(engine))


def mark_capacity(ctx: Context, name: str, subject: Any) -> int | None:
    """Effective owned mark limit, shared by placement and optional replacement menus.

    No limit is imposed when the actor has no configured cap for this mark.
    """
    from . import typed_reactions
    from .mark_limits import raised

    caps: dict[str, Any] = {}
    rows = typed_reactions._rows(ctx.engine, ctx.actor.entity_id, "mark_caps")
    for row in rows:
        caps.update(row.get("caps") or {})  # every feature's limits (a Glass + Smoke character has two mark_caps rows)
    cap = caps.get(name.lower())
    if not cap:
        return None
    cap = int(cap) + raised(ctx.engine, ctx.actor, subject, name)
    held = [rule["mark_limit"] for rule in condition_rules(ctx.actor) if name.lower() in (rule.get("mark_limit") or {}).get("marks", ())]
    more = sum(max(1, ctx.formula(row["plus"])) for row in held if row.get("plus"))  # "increases by +key mod (min 1)"
    return (cap + more) * (2 if any(row.get("double") for row in held) else 1)


def block_mark(ctx: Context, effect: dict[str, Any]) -> None:
    """Place a named mark on the subject: a condition-like tag other reactions and
    effects key off (typed_reactions.bears_mark/``if_marked`` below). Re-marking the same creature with
    the same name refreshes it (the sealed engine's ``_apply_condition`` does not dedupe by id itself)
    rather than stacking a duplicate instance. ``by_stand_in``: a bearer who stands in for these marks owns them instead.
    ``resist_attacker`` resists damage from the attack's source only while the mark lasts.
    A zone rule ``blocks_mark_from_outside`` (e.g. "Trace") keeps that mark from crossing into it.

    ``limit_with`` counts those other names toward the same limit.
    ``by_triggering_source: true``: the hostile creature that forced the roll marks the user.
    ``effect["move_from"]`` (an actor id, or "first": the creature an extra_targets row measures from) makes this a *move* of the mark that actor already carries
    (The Ground Keeps Score: "you may move your Burden Mark ... to another creature you can see within 30
    feet"). A moving mark is one mark that changes creature, so it takes back the slot it frees: the
    limit never ends another creature's mark to make room, the moved instance keeps the time the original
    had left, and nothing is removed unless the new creature takes the mark -- a mark defense
    (mark_apply) or a refused application leaves it exactly where it was. With no such mark on that
    actor there is nothing to move, so nothing is placed. While the moved mark is placed the engine
    carries ``_mark_move_in_flight``, so a limit sweep that answers the placement itself
    (earth_responses._mark_cap) leaves the other marks alone too."""
    from .hit_settlement import defer
    from .zones import _inside
    if defer(ctx.engine, ctx.attack_damage_context, lambda: block_mark(ctx, effect)):
        return
    name = str(effect.get("mark") or "").strip()
    if not name:
        return
    if effect.get("by_triggering_source"):
        source = ctx.engine.state.actors.get(ctx.engine.d20_context().get("source_actor_id"))
        if source is None or source.team_id == ctx.actor.team_id:
            return
        ctx = replace(ctx, actor=source, target=ctx.actor, targets=[ctx.actor])
    if effect.get("by_stand_in"):
        ctx = replace(ctx, actor=next((ally for ally in ctx.engine.state.actors.values() for held in ally.conditions.values()
                                      if held.source_actor_id == ctx.actor.entity_id and name in held.data.get("rule", {}).get("stands_in_for", ())), ctx.actor))
    if ctx.actor.summon:  # a clone's or attendant's hit places its owner's mark
        ctx = replace(ctx, actor=ctx.engine.state.actors[ctx.actor.summon["owner"]])
    owner = ctx.actor.entity_id
    condition_id = mark_condition_id(name, owner)
    duration = effect.get("duration")
    duration_kind = (duration.get("kind") if isinstance(duration, dict) else duration) or "until_removed"
    if duration_kind == "until_removed":
        # A mark whose own rule gives it a deadline (rules/typed_conditions.json "mark_durations": the Tension Mark "lasts until the
        # end of your next turn", Puppetry core rules); its talents' typed rows only say "gains a Tension Mark".
        duration_kind = (rules().get("mark_durations") or {}).get(name.lower(), duration_kind)
    if duration_kind in ("until_start_of_your_next_turn", "until_end_of_your_next_turn"):  # a state's rule "mark_lasts": {<mark>: duration}
        duration_kind = next((longer for rule in condition_rules(ctx.actor) if (longer := (rule.get("mark_lasts") or {}).get(name))), duration_kind)
    data = None
    marker = marker_expiry(duration_kind)
    if marker:
        # "Until the end of your next turn", counted in the marker's own turns (Yin's and
        # Yang's marks never expired); expire_marks removes it, through the engine, once that turn is over.
        expires, data = marker, {"marker_turn": int(ctx.actor.turns_started)}
    elif duration_kind == "concentration":
        # "While the bond lasts... you lose Concentration" (Qi Bond, Qiweaving): a mark tied to the marker's own
        # Concentration ends with it, same as a condition (gate2_engine._end_concentration).
        # Made without Concentration, it lasts as long as the ability.
        expires = "CONCENTRATION_END" if (ctx.typed.get("duration") or {}).get("concentration") is not False else ctx.expires_on()
    elif duration_kind in ("until_start_of_its_next_turn", "until_end_of_its_next_turn"):
        expires = _turn_expiry(ctx, duration_turn(duration_kind)[0], ctx.target or ctx.actor, condition=True)
    else:
        expires = rules()["durations"].get(duration_kind)
        if not expires:
            # "for 1 minute": ten rounds (combat/effect_endings.py), or as long as the ability's Concentration when it has one
            counted = clock_expiry(ctx.engine, duration_kind, _clock_amount(ctx, effect.get("duration"), duration_kind), ctx.numbers)
            expires = ("CONCENTRATION_END" if counted and ctx.expires_on() == "CONCENTRATION_END" and not _own_clock(effect) else counted) or "UNTIL_REMOVED"
    if effect.get("turns"):
        expires, data = _later_turn(ctx, effect, ctx.target), None
    if effect.get("stages"):
        data = {**(data or {}), "placement": effect, "opened": [],
                "gap": ctx.engine._distance_actor_to_actor(ctx.actor, ctx.target)}
    if shot := effect.get("next_attack"):
        from .condition_requirements import remove_instance
        from .save_context import pick_creature
        shooter = pick_creature(ctx, "shooter", shot["shooter_ft"], include_self=True, optional=False) if shot.get("shooter_ft") else ctx.actor
        if shooter is None:
            return  # nobody is left to use the opening
        for bearer in ctx.engine.state.actors.values():
            for key, previous in list(bearer.conditions.items()):
                if previous.condition_id == condition_id:
                    remove_instance(ctx.engine, bearer, key, ctx.source)
        data = {**(data or {}), "next_attack": {**shot, "shooter": shooter.entity_id, **({"shared": True} if effect.get("shared_aim") else {})}}
    if effect.get("pattern"):
        data = {**(data or {}), "pattern": effect["pattern"], "bonus": effect["bonus"]}
    if effect.get("entry"):
        data = {**(data or {}), "entry": effect["entry"]}
    if effect.get("lodge") and "thrown_copy" in ctx.damage_cache:
        data = {**(data or {}), "lodged": ctx.damage_cache["thrown_copy"][1]}
    if effect.get("bar"):
        data = {**(data or {}), "bar": effect["bar"]}  # what the marked creature may not do freely (combat/relations.py)
    # What the mark does to its bearer for as long as it stays: a condition rule row and a Speed change.
    held = {key: effect[key] for key in ("rule", "speed_delta", "outside_limit", "lasts_while") if effect.get(key)}
    if held:
        data = {**(data or {}), **held}
    if effect.get("keep_origin"):
        from .action_geometry import record_for
        origin = record_for(ctx.engine, ctx.actor)
        data = {**(data or {}), "origin_zone": origin["id"]}
    if effect.get("resist_attacker"):
        data = {**(data or {}), "rule": {**(effect.get("rule") or {}), "resist_from": ctx.typed["triggering_source_id"]}}
    if effect.get("repeat_save"):  # its bearer may shake it off
        data = {**(data or {}), **condition_save_data(ctx, effect)}
    moving_source = str(effect.get("move_from") or "")
    if effect.get("move_to") == "first":  # the other way round: from the chosen creature to that one
        moving_source = ctx.target.entity_id
        ctx = replace(ctx, target=ctx.engine.state.actors[ctx.damage_cache["_first_target"]])
        ctx = replace(ctx, targets=[ctx.target])
    if moving_source == "first":
        moving_source = ctx.damage_cache["_first_target"]
    from .effect_endings import may_change
    moving = None
    if moving_source:
        holder = ctx.engine.state.actors.get(moving_source)
        moving = next((condition for condition in (holder.conditions.values() if holder is not None else ())
                       if condition.condition_id == condition_id), None)
        if moving is None or not may_change(ctx, holder, moving):
            return
        if "count" in (moving.data or {}):  # a pile of them goes over whole, on top of what the new bearer has
            effect = {**effect, "count": moving.data["count"]}
    # Marks that count as one kind (Yang: Kindled and Overkindled are both Rising Marks; rules/typed_conditions.json "mark_families"): a
    # subject carries one of them from the same marker, and the limit counts them together.
    family = next((names for key, names in (rules().get("mark_families") or {}).items() if not key.startswith("_") and name.lower() in names), [name.lower()])
    family_ids = {mark_condition_id(member.title(), owner) for member in family}
    moved = False
    from .mark_limits import choose_replacement, deepens
    from .mark_limits import placed as stacked

    def applied(subject: Any) -> None:
        # A newly placed mark (not a moved one: that is the same mark changing creature).
        from .typed_reactions import on_event
        from .zones import sync_inside
        for rule in condition_rules(ctx.actor):
            if (pair := rule.get("pair")) and ctx.typed.get("aspect") in pair and not ctx.actor.turn_flags.get("paired_marks"):
                ctx.actor.turn_flags["paired_marks"] = True
                names = next(names for aspect, names in pair.items() if aspect != ctx.typed["aspect"])
                state(ctx.on_hit_context(subject), {"name": "touched", "applies_to": "target", "duration": "one_minute",
                                                    "rule": {"touched": names}})
        sync_inside(ctx.engine, ctx.source)  # an area's "is": "marked" row
        on_event(ctx.engine, {"kind": "mark_applied", "actor": ctx.actor, "subject": subject,
                              "mark": name, "again": again, "source_id": ctx.source})
        if effect.get("stages"):
            from .mark_limits import advance_mark
            advance_mark(ctx, effect)
            run_effects(ctx, effect.get("on_name", []))

    for subject in effect_subjects(ctx, effect, harmful=False):
        if not subject.active:
            continue
        if any(held.data.get("rule", {}).get("blocks_mark_from_outside") == name
               and not _inside(ctx.engine, ctx.actor, ctx.engine.state.zones[held.data["zone_id"]]) for held in subject.conditions.values()):
            continue
        if any(not may_change(ctx, subject, c) for c in list(subject.conditions.values()) if c.condition_id in family_ids):
            continue
        if most := deepens(ctx.engine, ctx.actor, subject, name):  # at most one more on any one turn, unless it names the number itself
            effect = {**effect, "stacking": most, "once_per_turn_per_target": not effect.get("count")}
        if effect.get("once_per_turn_per_target"):
            flag = f"typed_once_turn:mark:{name}:{subject.entity_id}"
            if ctx.actor.turn_flags.get(flag):
                continue
            ctx.actor.turn_flags[flag] = True
        again = any(held.condition_id == condition_id for held in subject.conditions.values())
        # A mark placed with its own number ("challenge up to PB enemies at once") may stand on that many.
        cap = ctx.formula(effect["limit"]) if effect.get("limit") else mark_capacity(ctx, name, subject)
        # An owner's choice of which mark a full limit replaces and a counted stacking mark
        # (combat/mark_limits.py) place the mark themselves: True from either means it is placed.
        placed = choose_replacement(ctx, effect, subject, expires, data)
        if placed is not None:
            if placed:
                applied(subject)
            continue
        if stacked(ctx, effect, subject, expires, data):
            if moving is not None:
                ctx.engine._remove_condition_instance(holder, moving.instance_id, ctx.source, expected=moving)
            applied(subject)
            continue
        if expires != "UNTIL_REMOVED" and moving is None and any(
                c.condition_id == condition_id and c.expires_on == "UNTIL_REMOVED" for c in subject.conditions.values()):
            applied(subject)  # a re-mark never shortens a standing one (a Soul Vessel imprint outlasts a later Mind Spike)
            continue
        if not effect.get("separate"):
            for old in [held for held in subject.conditions.values() if held.condition_id == condition_id]:
                ctx.engine._remove_condition_instance(subject, old.instance_id, ctx.source, expected=old, payload={"reason": "REFRESHED"})
        for other_id in family_ids - {condition_id}:
            ctx.engine._remove_condition(subject, other_id, ctx.source)  # "only one Rising Mark from you at a time"
        if cap and moving is None and not effect.get("outside_limit"):
            # "Maintain up to N": a new one past the limit ends the oldest. Shared with
            # object mark placement (combat/mark_limits.py): one slot is one condition instance, including when
            # several connected objects store marks on one bearer. A moving mark takes back the slot it frees.
            from .mark_limits import reserve_mark_slot
            shared = {mark_condition_id(other, owner) for other in effect.get("limit_with", ())}
            if not reserve_mark_slot(ctx, family_ids | shared, cap):
                continue
        sequence = int(ctx.engine.state.event_sequence)
        if moving is not None:
            # The slot this placement takes is freed below, so a sweep that runs on CONDITION_APPLIED must not
            # end another creature's mark for it (earth_responses._mark_cap asks this same flag).
            ctx.engine.__dict__["_mark_move_in_flight"] = True
        try:
            ctx.engine._apply_condition(subject, condition_id, ctx.source, owner, expires_on=expires, data=data)
        finally:
            if moving is not None:
                ctx.engine.__dict__.pop("_mark_move_in_flight", None)
        if moving is None and any(condition.condition_id == condition_id and int(condition.applied_sequence) > sequence
                                  for condition in subject.conditions.values()):
            applied(subject)
        if moving is not None:
            placed = next((condition for condition in subject.conditions.values()
                           if condition.condition_id == condition_id and int(condition.applied_sequence) > sequence), None)
            if placed is None:
                continue  # refused: the mark stays on the creature that had it
            ctx.engine._update_condition_data(subject, placed, dict(moving.data or {}), ctx.source,
                                              expires_on=moving.expires_on)
            holder = ctx.engine.state.actors.get(moving_source)
            if holder is None or not ctx.engine._remove_condition_instance(holder, moving.instance_id, ctx.source,
                                                                           expected=moving):
                # the old instance could not be ended: undo the placement, so the mark is still one mark
                ctx.engine._remove_condition_instance(subject, placed.instance_id, ctx.source, expected=placed)
                return
            moved = True
        if moved:
            break


def block_spend_mark(ctx: Context, effect: dict[str, Any]) -> None:
    """A counted mark can keep a ``rider`` or ``$picked`` from a ``keep_rider`` menu; ``remember`` on spending
    lets ``if_state`` match the ``spent_rider`` in this use.
    Remove a named mark the actor placed (spend or consume the mark). The spend event gives the amount (e.g. 3 marks). Tries the
    ability's own subject(s) first (the common "spend the mark on the target" shape); when none of
    them carry it (a self-triggered spend with no clear bearer), removes it from the first creature
    that does. "budget": 4 (or "any") spends up to four across the subjects and scales the effects once; they read the number as ``pool_spent``.
    ``heal_claimant``: if the intended claimant triggered this spend, heal it for the following damage to this bearer.
    ``party``: the target and enough willing bearers of the same grant to reach ``count`` each pay one before ``effects``.
    "or_wall": a ring enclosing the bearer can pay instead (e.g. "2*cl" Hit Points)."""
    name = effect["mark"]
    if effect.get("crossed"):
        ctx = ctx.on_hit_context(ctx.engine._event_told["line_bearer"])
    if effect.get("consume_origin"):
        from .zones import remove
        mark = next(c for c in ctx.target.conditions.values() if c.condition_id == mark_condition_id(name, ctx.actor.entity_id))
        remove(ctx.engine, ctx.engine.state.zones[mark.data["origin_zone"]], "USED")
    if party := effect.get("party"):
        from .mark_limits import contributors
        from .targeting import asks_consent

        others = contributors(ctx.engine, ctx.actor, ctx.target, party, name)
        number = effect["count"] - 1
        ids = [who.entity_id for who in others]
        if len(ids) > number:
            ids = save_context.pick(ctx.engine, ctx.actor, "contributors", name, ids, subject=ctx.target,
                                    labels={who.entity_id: who.display_name for who in others}, minimum=number, maximum=number)
        payers = [ctx.target, *(ctx.engine.state.actors[key] for key in ids)]
        if len(ids) == number and all(who is ctx.actor or asks_consent(ctx.engine, ctx.intent, who, ctx.action.display_name,
                f"Give one {name} for {ctx.target.display_name}?", prefer_accept=who.team_id == ctx.actor.team_id, asker=ctx.actor) for who in payers):
            for who in payers:
                block_spend_mark(ctx.on_hit_context(who), {"type": "spend_mark", "mark": name, "applies_to": "target"})
            run_effects(ctx, effect["effects"])
        return
    if effect.get("anyone"):  # an antidote draws a mark out whoever placed it
        from .mark_limits import lift

        return lift(ctx, effect, effect_subjects(ctx, effect, harmful=False))
    owner = ctx.actor.entity_id
    condition_id = mark_condition_id(name, owner)
    from .granted_movement import consumed
    from .mark_limits import count as held_marks, pay_from_anywhere, spent as spend_stacked

    anywhere = bool(effect.get("within_ft"))
    subjects = pay_from_anywhere(ctx, effect) if anywhere else [
        subject for subject in effect_subjects(ctx, effect, harmful=False) if subject is not None and bears_mark(subject, owner, name)]
    budget, total = effect.get("budget"), 0
    if not subjects and not anywhere and not budget:
        subjects = [actor for actor in ctx.engine.state.actors.values() if bears_mark(actor, owner, name)][:1]
    for subject in subjects:
        every = held_marks(ctx.engine, ctx.actor, subject, name) if budget or effect.get("all") else 0
        if budget:
            options = [str(n) for n in range(every if budget == "any" else min(budget - total, every), 0, -1)]
            paid = save_context.pick(ctx.engine, ctx.actor, "spend_mark", name, options, subject=subject, preferred=options[:1])
            if not paid:
                continue
            every = int(paid[0])
        elif every and effect["all"] is not True:
            every = min(every, effect["all"])
        held = effect.get("whole") and next((row for row in subject.conditions.values() if row.condition_id == condition_id), None)  # "sacrifice the Aegis": all its technique put there ends
        if held:
            from .concentration import end_recipient

            if price := effect.get("or_wall"):
                cost = ctx.formula(price["formula"])
                for wall in areas.owned(ctx.engine, ctx.actor, price["name"]):
                    inside = [a for a in ctx.engine.state.actors.values() if a.active and ctx.engine._distance_actor_to_cell(a, wall.center) < wall.trigger_profile["size_ft"]]
                    left = effect_cover.hit_points_left(wall, wall.center)
                    if subject in inside and left >= cost and save_context.pick(ctx.engine, ctx.actor, "or_wall", price["name"], [f"{cost} HP"], subject=subject):
                        if left == cost:
                            run_effects(replace(ctx, targets=inside, target=None), price["on_empty"])
                            return areas.remove(ctx.engine, wall, "USED")
                        return effect_cover.mend(ctx.engine, wall, -cost)
            end_recipient(ctx.engine, ctx.actor, held.source_definition_id, subject, "SACRIFICED", applied_sequence=held.applied_sequence)
        if effect.get("heal_claimant"):
            claimant = next((c.data.get("claimant") for c in subject.conditions.values() if c.condition_id == condition_id), None)
            if claimant and claimant == ctx.typed.get("triggering_source_id"):
                ctx.damage_cache["heal_claimant", subject.entity_id] = claimant
        result = anywhere or spend_stacked(ctx, {**effect, "count": every} if every else effect, subject)  # a counted stacking mark spends its own count
        if result is False:
            continue  # a counted mark cannot pay this cost; nothing was spent
        if effect.get("separate"):
            entries = {c.instance_id: c for c in subject.conditions.values() if c.condition_id == condition_id}
            entry = next(iter(entries.values()))
            if effect.get("recast") and len(entries) > 1:
                labels = {key: ctx.engine.action_catalog[c.data["entry"]].display_name for key, c in entries.items()}
                choice, = save_context.pick(ctx.engine, ctx.actor, "entry", name, list(entries), subject=subject, labels=labels, optional=False)
                entry = entries[choice]
            ctx.engine._remove_condition_instance(subject, entry.instance_id, ctx.source)
            if effect.get("recast"):
                from .borrowed_abilities import cast_technique
                cast_technique(ctx.on_hit_context(subject, actor=subject), {"readied": entry.data["entry"], "again": True, "paid": True})
            if effect.get("reroll"):
                saved = next(e for e in reversed(ctx.engine.events) if e.sequence == entry.data["entry"])
                ability = saved.payload["reason"].rsplit(":", 1)[-1]
                ctx.engine._roll_save(subject, ability, saved.payload["dc"], saved.source_definition_id, extra_mode="ADVANTAGE")
        with areas.settling_after(ctx.engine, ctx.source):  # what hangs on the mark still counts while it is spent
            if result is not True and not effect.get("separate"):
                ctx.engine._remove_condition(subject, condition_id, ctx.source)
            consumed(ctx, name, subject)
            # The one event a spent mark emits, after it is gone. An on_event rider reads it
            # ("when you spend a Burden Mark"); with no such row this changes nothing.
            from .typed_reactions import on_event

            on_event(ctx.engine, {"kind": "spend_mark", "actor": ctx.actor, "subject": subject,
                                  "mark": name, "amount": every or effect.get("count", 1), "source_id": ctx.source})
        total += every
        if total == budget:
            break
    if total and "per_unit" in effect:
        from .resource_costs import scaled

        scaled(ctx, effect, total)


def _mark_names(effect: dict[str, Any]) -> list[str]:
    """"mark" on if_marked/if_not_marked is usually one name, but some checks are
    really "bearing X or Y" (Lightning's Conductive is implied by already being Charged: "a creature ... is
    Conductive if ... it is currently Charged"). Accepts a single string or a list, either way."""
    raw = effect.get("mark")
    names = raw if isinstance(raw, list) else [raw]
    return [str(name).strip() for name in names if str(name or "").strip()]


def _marked_subjects(ctx: Context, effect: dict[str, Any]) -> list[ActorState]:
    """The subjects an if_marked/if_not_marked check considers: the actor itself for a self-check
    ("If you are Charged..."), otherwise this activation's own target(s) -- never every creature bearing
    the mark, so the check never widens who else the ability can affect."""
    if effect.get("applies_to") == "self":
        return [ctx.actor]
    return [ctx.target] if ctx.target is not None else list(ctx.targets)


def opened_before(engine: Any, actor_id: str, target_id: str) -> bool | None:
    """Whether the target was already Opened before the strike ``open_guard`` last handled (None: no such strike right now).
    Opened is placed by the very strike that "hits an Opened creature" / whose target "was already Opened", and ``open_guard`` runs
    before the strike's on-hit effects, so those read this instead of the mark.  It stands until the
    same fighter rolls another attack or starts another typed action."""
    snap = getattr(engine, "_typed_opened_before", None)
    if not snap or snap[0] != actor_id or snap[1] != target_id:
        return None
    if any(event.event_type == "ATTACK_ROLLED" and event.actor_id == actor_id for event in engine.events[snap[3]:]):
        return None
    return bool(snap[2])


def _bore_mark(ctx: Context, subject: ActorState, owner: str, name: str, at: str | None = None) -> bool:
    """Whether ``subject`` bears the mark for this check: Opened inside a strike reads the pre-strike state (``opened_before``);
    every other mark, and Opened outside a strike, is read live. ``at`` "hit" reads the marks it bore when it was hit."""
    if at == "hit":
        return bool(ctx.damage_cache.get("_marks_at_hit", {}).get(subject.entity_id, {}).get(name))
    was = opened_before(ctx.engine, owner, subject.entity_id) if _mark_slug(name) == "opened" else None
    return was if was is not None else bears_mark(subject, owner, name) or any(
        c.source_actor_id == owner and name in c.data.get("rule", {}).get("touched", ()) for c in subject.conditions.values())


def block_if_at_least(ctx: Context, effect: dict[str, Any]) -> None:
    """The nested ``effects`` only when an amount comes to at least this much ("on a hit after spending 2 or more"), else what
    stands under ``otherwise``."""
    run_effects(ctx, effect["effects"] if ctx.formula(effect["formula"]) >= ctx.formula(effect["least"]) else effect.get("otherwise") or [])


def block_if_marked(ctx: Context, effect: dict[str, Any]) -> None:
    """Gate nested effects on the subject already bearing the actor's named mark
    (e.g. "against a creature bearing your Stellar Mark, deal an extra..."): runs ``effects`` only for
    whichever of this activation's own targets qualify -- never widens who else the ability affects."""
    from .mark_limits import count as held_marks

    names = _mark_names(effect)
    nested = effect.get("effects") or []
    if not names or not nested:
        return
    owner = ctx.actor.entity_id
    pool = _marked_subjects(ctx, effect)

    def marked(subject: ActorState, name: str) -> bool:
        if effect.get("least"):  # "bearing two or more of your ..."
            return held_marks(ctx.engine, ctx.actor, subject, name) >= int(effect["least"])
        return _bore_mark(ctx, subject, owner, name, effect.get("at"))

    subjects = [subject for subject in pool if subject is not None and any(marked(subject, name) for name in names)]
    if not subjects:
        return
    inner = replace(ctx, targets=subjects, target=subjects[0] if len(subjects) == 1 else None)
    run_effects(inner, nested)


def block_if_not_marked(ctx: Context, effect: dict[str, Any]) -> None:
    """The complement of if_marked (Earthbind Line's "the first time a hostile
    creature crosses the line, it gains one Burden Mark. If it already has your Burden Mark, [save]
    instead" -- an either/or that if_marked alone cannot express): runs ``effects`` only for subjects
    that do NOT already bear any of the named marks."""
    from .mark_limits import count as held_marks

    names = _mark_names(effect)
    nested = effect.get("effects") or []
    if not names or not nested:
        return
    owner = ctx.actor.entity_id
    pool = _marked_subjects(ctx, effect)
    subjects = [subject for subject in pool if subject is not None and not any(
        held_marks(ctx.engine, ctx.actor, subject, name) >= int(effect["least"]) if effect.get("least") else
        _bore_mark(ctx, subject, owner, name, effect.get("at")) for name in names)]
    if not subjects:
        return
    inner = replace(ctx, targets=subjects, target=subjects[0] if len(subjects) == 1 else None)
    run_effects(inner, nested)


def block_forced_movement(ctx: Context, effect: dict[str, Any]) -> None:
    """A push or a pull. ``direction``:
    "toward" / "away" the caster, "toward_mark" / "away_mark" the nearest of the caster's own ``mark`` (within ``mark_within_ft`` of the creature), "toward_start" where its turn began, "toward_first" the creature this power struck first (or where it fell), "toward_area" the middle of the caster's own ``area`` ("here": the active origin; ``far_end``: the end of that area farthest from the caster),
    "toward_center" / "away_center" the centre of the area the effect fills, "onward" / "away_ally" (_set_step), "aside" to the nearest free space out of its user's way, "outside" to the nearest one outside the user's own ``area``, "up" and "down" straight up and down
    ``follow``: the user rises or dives with it; ``before_fall``: effects after a lift, before either lands.
    A condition rule ``ignore_forced_from`` prevents displacement by the listed Aspects.
    "to_radius_ft": push only as far as this distance from the user ("reach": its melee reach).
    "trail_end": choose either end of a trail instead of the push (movement with ``opposite_end`` goes to its other end); "unless_state": "marked Debt" spares that subject.
    (Collapsing Gap, Cyclone Prison and Gate of the Inner Sea pull toward the centre of their area), none = away from the caster."""
    scaled_distance = by_cl(effect.get("distance_by_cl"), ctx.numbers, None)
    base_distance = int(scaled_distance) if scaled_distance is not None else \
        movement_distance_ft(ctx.engine, ctx.actor, effect.get("distance_ft"), ctx.numbers)
    direction = effect.get("direction")
    pull, centred = direction in ("toward", "toward_center", "toward_mark", "toward_start", "toward_area", "toward_first", "rotate"), direction in ("toward_center", "away_center")
    perpendicular = direction == "perpendicular"  # perpendicular to the line (combat/forced_movement_rules)
    on_collision = effect.get("on_collision") or []
    for subject in effect_subjects(ctx, effect, harmful=True):
        if effect.get("unless_state") and in_state_now(ctx, subject, effect["unless_state"]):
            continue
        distance = base_distance
        if effect.get("distance_ft") == "its_half_speed":
            distance = ctx.engine._effective_speed(subject) // 2
        if effect.get("distance_ft") == "rest_of_move":  # what is left of the walk it is on
            from .movement_steps import context as walk
            distance = int(walk(ctx.engine, subject).get("remaining_ft") or 0)
            subject.movement_remaining_ft = max(0, subject.movement_remaining_ft - distance)
        if ctx.engine.labyrinth:
            distance *= ctx.engine.ruin(subject, "forced_multiplier") or 1
        if subject is not ctx.actor and condition_immune(ctx.engine, subject, "forced_movement", int(ctx.numbers.get("cl") or 0) or None, ctx.actor):
            continue
        if subject is not ctx.actor and any(ctx.typed.get("aspect") in rule.get("ignore_forced_from", ()) for rule in condition_rules(subject)):
            continue
        if direction == "through":
            from .creature_passage import pull_through
            from .movement_costs import optional_displacement_distance
            if effect.get("optional"):
                distance = optional_displacement_distance(ctx, subject, effect, distance)
            pull_through(ctx, subject, distance)
            continue
        if direction == "aside":
            _step_aside(ctx, subject, effect["heading"])
            continue
        if direction == "outside":
            from .movement_paths import to_nearest_space
            inside = [zone for zone in areas.owned(ctx.engine, ctx.actor, effect["area"]) if areas.actor_inside_zone(ctx.engine, subject, zone)]
            to_nearest_space(ctx.engine, subject, ctx.source, by=ctx.actor, avoid={(cell.x, cell.y) for zone in inside for cell in zone.affected_cells})
            continue
        if effect.get("trail_end"):
            from .movement_paths import to_nearest_space
            ends = {f"{p.x},{p.y}": (p, trail.affected_cells[other])
                    for trail in areas.owned(ctx.engine, ctx.actor, effect["trail_end"]) if areas.actor_inside_zone(ctx.engine, subject, trail)
                    for p, other in ((trail.affected_cells[0], -1), (trail.affected_cells[-1], 0))}
            if ends and (chosen := save_context.pick(ctx.engine, ctx.actor, "trail_end", effect["trail_end"], list(ends), subject=subject, preferred=list(ends)[:1])):
                end, ctx.damage_cache["opposite_end"] = ends[chosen[0]]
                to_nearest_space(ctx.engine, subject, ctx.source, by=ctx.actor, near=end, avoid={(end.x, end.y)})
                continue
        spot = ctx.engine.state.actors[ctx.typed["from_holder"]].position if ctx.typed.get("from_holder") else None
        if direction == "rotate":
            centre, start = ctx.actor.position, subject.position
            dx, dy = start.x - centre.x, start.y - centre.y
            turns = {name: start.model_copy(update={"x": centre.x - sign * dy, "y": centre.y + sign * dx})
                     for name, sign in (("Clockwise", 1), ("Counterclockwise", -1))}
            turn = save_context.pick(ctx.engine, ctx.actor, "rotation", "Rotate", list(turns), subject=subject,
                                     optional=False, intent=ctx.intent, prompt="Which way do you rotate the target?")
            spot = turns[turn[0]]
        if direction in ("toward_mark", "away_mark"):
            from .action_geometry import mark_cells

            cells = mark_cells(ctx.engine, ctx.actor, effect["mark"]) + [ctx.actor.position] * bears_mark(ctx.actor, ctx.actor.entity_id, effect["mark"])
            spot = min((cell for cell in cells if cell != subject.position),
                       key=lambda cell: ctx.engine.grid.distance_ft(subject.position, cell), default=None)
            if spot is None or "mark_within_ft" in effect and ctx.engine.grid.distance_ft(subject.position, spot) > effect["mark_within_ft"]:
                continue
        if direction == "toward_area":
            spot = point(ctx.engine, ctx.actor) if effect["area"] == "here" else next((zone.center for zone in areas.owned(ctx.engine, ctx.actor, effect["area"])), None)
            if effect.get("other"):
                ends = areas.owned(ctx.engine, ctx.actor, effect["area"], linked_from=None)
                if len(ends) > 1:
                    spot = max(ends, key=lambda z: ctx.engine._distance_actor_to_cell(subject, z.center)).center
            if effect.get("far_end"):
                cells = areas.owned(ctx.engine, ctx.actor, effect["area"])[0].affected_cells
                far = max(ctx.engine._distance_actor_to_cell(ctx.actor, cell) for cell in cells)
                last = sorted((cell for cell in cells if ctx.engine._distance_actor_to_cell(ctx.actor, cell) == far), key=lambda cell: (cell.x, cell.y))
                spot = last[len(last) // 2]
            if spot in (None, subject.position):
                continue
        if direction == "toward_first":  # where the creature this power struck first stands, or fell
            spot = ctx.engine.state.actors[ctx.damage_cache["_first_target"]].position
        if direction == "toward_start":
            from .deeds import began_turn_at

            spot = began_turn_at(ctx.engine, subject)
            if spot == subject.position:
                continue
        if effect.get("in_area"):  # it falls that way as far as the area it is in goes
            distance = _to_edge(ctx, subject, effect["heading"])
        if radius := effect.get("to_radius_ft"):
            from .attack_reach import melee_reach
            distance = (melee_reach(ctx.engine, ctx.actor) if radius == "reach" else radius) - ctx.engine._distance_actor_to_actor(ctx.actor, subject)
        if effect.get("to_within_ft"):  # drawn in no nearer than this
            distance = min(distance, ctx.engine.grid.distance_ft(ctx.actor.position, subject.position) - int(effect["to_within_ft"]))
        if effect.get("max_size_cells") and _size(ctx, subject, "resist", {"forced"}) > int(effect["max_size_cells"]):
            continue  # Push: "if it is Large or smaller" (a Large creature is 2 squares wide)
        if effect.get("force_limit") is True and "cl" in ctx.numbers:
            # Force Limit (Bible 02_aspects_of_the_dao/28_force.md:21): the largest creature size a Force talent moves.
            from .forced_movement_rules import force_limit_cells
            limit = force_limit_cells(int(ctx.numbers["cl"]))
            if limit is not None and _size(ctx, subject, "resist", {"forced"}) > limit:
                continue
        if effect.get("max_size_larger") is not None and _size_rank(ctx, subject, "resist", {"forced"}) > \
                _size_rank(ctx, ctx.actor, "act", {"forced"}) + int(effect["max_size_larger"]):
            continue  # Draw the Line's Pull: "if it is your size or smaller"
        if subject.active and (spot or subject is not ctx.actor or effect.get("heading") or direction in ("up", "down", "random")) and distance > 0:
            from .movement_costs import optional_displacement_distance
            from .forced_movement_rules import bonus as lengthening

            # A push or pull lengthened by a talent or an area (combat/forced_movement_rules.py); no answer
            # leaves the printed distance.
            extra = lengthening(ctx, subject, effect)
            longest = distance + (int(extra) if type(extra) is int and extra > 0 else 0)
            # An opted-in optional distance (optional_distance_ft) is chosen in map squares, up to the longest; the
            # ordinary forced-movement row still applies, including save defenses and the moved creature's reactions.
            picked = optional_displacement_distance(ctx, subject, effect, longest)
            if direction == "either":
                pull, picked = picked < 0, abs(picked)
            chosen = picked if type(picked) is int and 0 <= picked <= longest else longest
            if chosen > 0 and direction in ("up", "down"):
                from .falling import displace, settle, supported

                steps = chosen // ctx.engine.grid.square_size_ft * (1 if direction == "up" else -1)
                moved = displace(ctx.engine, subject, steps, ctx.source, intent=ctx.intent, settle_after=False, trigger_entry=steps < 0)
                if moved and effect.get("follow"):
                    displace(ctx.engine, ctx.actor, subject.position.z - ctx.actor.position.z, ctx.source, intent=ctx.intent,
                             settle_after=False, willing=True)
                if moved and steps > 0 and effect.get("before_fall") and ctx.actor.position.z == subject.position.z:
                    run_effects(replace(ctx, target=subject, targets=[subject]), effect["before_fall"])
                settle(ctx.engine, ctx.source, ctx.intent)
                if moved and steps < 0 and supported(ctx.engine, subject):
                    run_effects(replace(ctx, target=subject, targets=[subject]), copy.deepcopy(on_collision))
            elif chosen > 0:
                start = subject.position
                if effect.get("origin") == "doer":
                    spot = ctx.engine.state.actors[ctx.engine._event_doer].position
                stopped, short_ft = _push(ctx, subject, chosen, pull=pull, centred=centred, perpendicular=perpendicular, heading=effect.get("heading") or _set_step(ctx, subject, direction),
                                          end_supported=effect.get("end_supported") is True, report_contact=bool(on_collision), spot=spot,
                                          to_wall=effect.get("to_wall"), within_user_ft=effect.get("within_user_ft"))
                if subject.position != start and (follow := effect.get("follow_step")):
                    from .granted_movement import step
                    step(ctx, {**follow, "distance_ft": ctx.engine.grid.distance_ft(start, subject.position)})
                if effect.get("smashes") and stopped is not None:  # what it is thrown against gives way, and it flies on
                    from .terrain_materials import break_through

                    onward = stopped
                    while onward is not None and short_ft and _collided_creature(ctx.engine, subject, onward) is None and break_through(ctx, onward):
                        onward, short_ft = _push(ctx, subject, short_ft, pull=False, report_contact=True, heading=(
                            (onward.x > subject.position.x) - (onward.x < subject.position.x), (onward.y > subject.position.y) - (onward.y < subject.position.y)))
                if stopped is not None:
                    if on_collision:
                        if effect.get("in_area"):
                            ctx.engine._typed_trigger_damage = ctx.engine.grid.distance_ft(start, subject.position)  # the feet it fell
                        _on_collision(ctx, subject, stopped, on_collision)
                    if f"collided:{subject.entity_id}" not in ctx.damage_cache:  # one Impact Collision per shove
                        from .typed_reactions import on_event

                        ctx.damage_cache[f"collided:{subject.entity_id}"] = True
                        on_event(ctx.engine, {"kind": "collided", "actor": ctx.actor, "subject": subject, "source_id": ctx.source,
                                              "struck": _collided_creature(ctx.engine, subject, stopped), "amount": short_ft})
                if subject.position != start and effect.get("after_displacement"):
                    cache = {**ctx.damage_cache, ("teleport_departure", ctx.source): start}
                    run_effects(replace(ctx, target=subject, targets=[subject], damage_cache=cache), effect["after_displacement"])
                if effect.get("track_push") and subject.position != start:
                    ctx.damage_cache.setdefault("pushed", {})[subject.entity_id] = ctx.engine.grid.distance_ft(start, subject.position)
                if effect.get("follow_into") and subject.position != start:
                    from .granted_movement import step
                    step(ctx, {"distance_ft": ctx.engine.grid.square_size_ft, "now": True, "no_oa": True, "exact_cell": start})
                if effect.get("follow") and subject.position != start and not (on_collision and stopped):
                    from .granted_movement import follow
                    follow(ctx, start, subject.position)
                if effect.get("along"):  # every other enemy whose space, or one beside it, the moved creature crossed
                    crossed = ctx.engine.grid.ray_cells(start, subject.position)
                    caught = [other for other in ctx.engine.state.actors.values() if other.active and other is not subject
                              and opposed(other, ctx.actor) and any(ctx.engine._distance_actor_to_cell(other, Position(x=x, y=y)) <= 5 for x, y in crossed)]
                    for other in caught:
                        run_effects(replace(ctx, target=other, targets=[other]), copy.deepcopy(effect["along"]))


def _to_edge(ctx: Context, subject: ActorState, heading: tuple[int, int]) -> int:
    """How many feet lie between the creature and the edge of this ability's area, that way."""
    from .zones import typed_zones

    inside = {(cell.x, cell.y) for zone in typed_zones(ctx.engine)
              if zone.source_definition_id == ctx.source and zone.owner_id == ctx.actor.entity_id for cell in zone.affected_cells}
    steps = 0
    while (subject.position.x + heading[0] * steps, subject.position.y + heading[1] * steps) in inside:
        steps += 1
    return steps * ctx.engine.grid.square_size_ft


def _step_aside(ctx: Context, subject: ActorState, heading: tuple[int, int]) -> None:
    """Out of the way of a user walking along ``heading``: to the nearest space clear of the squares it fills and those ahead of it."""
    from .movement_paths import to_nearest_space

    engine, actor = ctx.engine, ctx.actor
    way = {(x + heading[0] * step, y + heading[1] * step)
           for x, y in engine._actor_cells(actor) for step in range(max(engine.grid.width, engine.grid.height))}
    to_nearest_space(engine, subject, ctx.source, by=actor, avoid=way)


def _chosen_direction(ctx: Context, target: ActorState, distance_ft: int) -> tuple[int, int] | None:
    """The one-square step chosen for this forced movement, or None for the printed aim.

    For a printed line that leaves the direction of a push to its user rather than deriving it from
    the caster ("up to 10 feet in one legal direction other than directly upward": Hard Whip), a
    directed forced movement (combat/movement_costs.choose_direction) answers one (dx, dy)
    unit step; anything that is not exactly two integers in -1..1 is ignored, so no answer leaves the
    ordinary away/toward/centre routing untouched. The explicit step ``(0, 0)`` suppresses movement
    when a constrained policy has no legal heading. Called once per push, before any step, so the
    whole route is straight and legal.
    """
    from .movement_costs import choose_direction

    answer = choose_direction(ctx, target, distance_ft)
    if answer is None:
        return None
    try:
        step_x, step_y = answer  # one two-item step
    except (TypeError, ValueError):
        return None
    if (type(step_x) is int and type(step_y) is int
            and -1 <= step_x <= 1 and -1 <= step_y <= 1):
        return step_x, step_y
    return None


def _set_step(ctx: Context, subject: ActorState, direction: str | None) -> tuple[int, int] | None:
    """The step of a push that does not run from its user: "onward" the way the creature last moved, "away_ally" away from the
    ally whose act this answers, "random" one of the eight by a d8."""
    if direction == "random":
        roll = ctx.engine.roller.roll(DiceSpec(count=1, sides=8), actor_id=ctx.actor.entity_id, reason=f"DIRECTION:{ctx.source}")
        ctx.engine._record_roll(roll)
        return ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))[roll.total - 1]
    if direction == "onward":
        from .movement_history import willing_route

        path = next((willing_route(event.payload or {}) for event in reversed(ctx.engine.events)
                     if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == subject.entity_id), ())
        start, end = [(square.x, square.y) for square in path[-2:]] if len(path) > 1 else ((0, 0), (0, 0))
    elif direction == "away_ally":
        ally = ctx.engine.state.actors[ctx.typed.get("protects") or ctx.actor.entity_id].position
        start, end = (ally.x, ally.y), (subject.position.x, subject.position.y)
    else:
        return None
    return (end[0] > start[0]) - (end[0] < start[0]), (end[1] > start[1]) - (end[1] < start[1])


def _push(ctx: Context, target: ActorState, distance_ft: int, *, pull: bool, centred: bool = False, perpendicular: bool = False,
          end_supported: bool = False, report_contact: bool = False, to_wall: bool = False, willing: bool = False, within_user_ft: int | None = None,
          heading: tuple[int, int] | None = None, spot: Position | None = None) -> tuple[Position | None, int]:
    """Move target distance_ft by the row's direction; returns the square that stopped it, or None, and how many feet were left.

    ``to_wall``: only push along a route that reaches a surviving barrier.
    A stopped move is a collision: the next square was blocked by a solid surface or a creature
    (movement_paths.forced_steps reports it). block_forced_movement runs the row's on_collision effects
    for it.
    """
    engine, actor = ctx.engine, ctx.actor
    # A reaction to being pushed or pulled (R2): the moved creature's own, then an ally's; "reduce
    # the movement by 10 feet" shortens it, down to none.
    from . import typed_reactions

    if not pull and target.team_id != actor.team_id:
        from .source_compilation import push_farther

        distance_ft += push_farther(engine, actor, ctx.source)
    # Away from, or toward, the caster -- or the centre of the area, when the row is centred and the effect has one (a line or a
    # cone has none: it runs out from its caster, who is the point a blast from it pushes away from). A centred row with no
    # area centre (a targeted attack) runs out from the activation's effect origin when one is active (combat/action_geometry),
    # so a push printed as "away from the origin" keeps that direction from a remote origin.
    anchor = spot or actor.position
    if centred and ctx.typed.get("_area_centre"):
        anchor = Position(x=ctx.typed["_area_centre"][0], y=ctx.typed["_area_centre"][1])
    elif centred:
        from .action_geometry import point as _effect_point

        anchor = _effect_point(engine, actor)
    chosen = heading or (_chosen_direction(ctx, target, distance_ft) if not pull else None)
    engine._push_direction = "toward" if pull else "away"
    if not willing:
        from .tempers import active
        if "Stubborn" in active(target):
            distance_ft = max(0, distance_ft + (5 if pull else -5))
        distance_ft = typed_reactions.on_forced_movement(engine, target, actor, distance_ft, pushed=not pull, heading=chosen, anchor=anchor)
    from .effect_cover import slowed_ft

    distance_ft = max(0, distance_ft - slowed_ft(engine, actor.position, target.position))
    if distance_ft < engine.grid.square_size_ft:
        return None, 0
    requested_cells = max(1, distance_ft // engine.grid.square_size_ft)
    from .space import point
    caster_cells = engine._actor_volume(actor)
    def route():
        current = target.position
        for _ in range(requested_cells):
            if chosen is not None:
                # A printed line that leaves the direction to its user ("up to 10 feet in one legal
                # direction other than directly upward": Hard Whip) asked here once, for every step.
                # It is already the step to take, so no pull/away re-aim follows.
                step_x, step_y = chosen
            elif perpendicular:
                # Perpendicular to the line (Bible 01_body_refining_subpaths.md:1971, 01_air.md:196): the line
                # runs from its user toward the square it was pointed at (typed["_area_aim"], set by resolve_typed for a line
                # or cone); the creature steps further to the side it is already on.
                aim = ctx.typed.get("_area_aim")
                if aim is None:
                    step_x = (anchor.x > current.x) - (anchor.x < current.x)
                    step_y = (anchor.y > current.y) - (anchor.y < current.y)
                    step_x, step_y = -step_x, -step_y
                else:
                    from .forced_movement_rules import perpendicular_step
                    step_x, step_y = perpendicular_step((actor.position.x, actor.position.y), tuple(aim), (current.x, current.y))
            else:
                # Re-aim pulls each square so they stop at the anchor.
                step_x = (anchor.x > current.x) - (anchor.x < current.x)
                step_y = (anchor.y > current.y) - (anchor.y < current.y)
                if not pull:
                    step_x, step_y = -step_x, -step_y
            if not (step_x or step_y):
                break
            current = Position(x=max(0, current.x + step_x), y=max(0, current.y + step_y), z=current.z)
            # A pull ends against its own caster: the caster's square ends the route and is not an obstruction, so it
            # reports no collision (forced_movement_collision hook: "A pull's own caster is not an obstruction").
            if within_user_ft and engine._distance_actor_to_cell(actor, current) > within_user_ft:
                return
            if pull and point(current) in caster_cells:
                return
            yield current
    from .movement_paths import forced_steps
    steps = list(route()) if to_wall else route()
    if to_wall and not any(engine.grid.terrain_at(cell, "BLOCKED") for cell in steps):
        return None, distance_ft
    path, blocked_at = forced_steps(engine, target, steps, ctx.source, ctx.intent, requested_cells,
                                    report_contact=report_contact, source_actor_id=actor.entity_id, end_supported=end_supported, pushed=not pull)
    return blocked_at, (requested_cells - len(path) + 1) * engine.grid.square_size_ft


def _collided_creature(engine: Any, pushed: ActorState, blocked: Position) -> ActorState | None:
    """The creature whose space stopped the push, or None when a solid surface did."""
    from .space import point

    cell = point(blocked)
    for other in engine.state.actors.values():
        if other is pushed or not other.active:
            continue
        if cell in engine._actor_volume(other):
            return other
    return None


def _on_collision(ctx: Context, pushed: ActorState, blocked: Position, rows: list[dict[str, Any]]) -> None:
    """Run a forced-movement row's on_collision effects after its move stopped early.

    Bible 02_aspects_of_the_dao/12_brute.md:21, "Impact Collision: Occurs when forced movement slams a
    creature into a wall, solid object, Barrier, or another creature." Each row names whom it hits with
    applies_to: "target" (the pushed creature, the ordinary meaning), "collided_creature" (the
    creature it hit) or "both". A row for the creature hit resolves nothing against a wall.

    Each row may also name ``collision``: "surface" runs only when a solid surface stopped the move,
    "any" (the default, for rows that do not name it) also when a creature did. The printed text says
    which: Gale Push (01_air.md:62) knocks Prone only "colliding with a solid obstacle", while Pressure
    Break (01_air.md:132) gives its damage and Prone "if it hits a wall or creature".
    """
    hit = _collided_creature(ctx.engine, pushed, blocked)
    if hit is not None:
        rows = [row for row in rows if row.get("collision") != "surface"]
    from .falling import cushion

    less = cushion(ctx.engine, pushed, 0, "slam_damage_less")[1]
    rows = [{**row, "flat": int(row.get("flat") or 0) - less} if less and row["type"] == "damage" else row for row in rows]
    inner = replace(ctx, target=pushed, targets=[pushed],
                    typed={**ctx.typed, "_collision_creature_id": hit.entity_id if hit is not None else None})
    if surface := next((row for row in rows if row.get("applies_to") == "collided_surface"), None):
        from .objects import impact
        impact(inner, blocked, surface)
        rows = [row for row in rows if row is not surface]
    run_effects(inner, rows)


def movement_distance_ft(engine: Any, actor: ActorState, token: Any, numbers: dict[str, Any] | None = None) -> int:
    """Resolve a movement effect's ``distance_ft`` for execution and destination menus.

    The tokens "speed", "half_speed", "half_fly_speed" and "dash_reach" and plain numbers keep their printed meaning; "any": as far as the map goes.
    Any other string is an amount formula read by the one amount evaluator damage uses
    (typed_amounts.formula_value over the row's numbers, plus "speed" for the actor's effective
    Speed), so a spend-scaled step can move "pool_spent*10" feet. This is a pure distance query; a
    replacement teleport grants no Dash movement allowance or typed Dash count.
    """
    if token == "dash_reach":
        from .flight import dash_reach
        return dash_reach(engine, actor)
    if token == "any":
        return (engine.grid.width + engine.grid.height) * engine.grid.square_size_ft
    if token == "speed":
        return engine._effective_speed(actor)
    if token == "half_speed":
        return engine._effective_speed(actor) // 2
    if token == "half_fly_speed":
        from .movement_speeds import speed
        return speed(engine, actor, "fly") // 2
    if isinstance(token, (int, float)):
        return int(token)
    if not token:
        return 0
    value, _notice = formula_value(str(token), {**(numbers or {}), "speed": engine._effective_speed(actor)},
                                   trigger_damage=getattr(engine, "_typed_trigger_damage", 0), unknown=None)
    return int(value or 0)


def block_movement(ctx: Context, effect: dict[str, Any]) -> None:
    """An area with ``landing: true`` sends its user to the aimed square before resolving the burst."""
    from .granted_movement import reposition
    if effect.get("opposite_end") and (end := ctx.damage_cache.get("opposite_end")):
        from .movement_paths import to_nearest_space
        to_nearest_space(ctx.engine, ctx.target, ctx.source, by=ctx.actor, near=end, avoid={(end.x, end.y)})
        return
    if effect.get("keep_passed") and effect.get("applies_to") == "self":
        from .granted_movement import step
        step(ctx, {**effect, "now": True, "no_oa": effect.get("no_opportunity_attacks")})
        return
    if reposition(ctx, effect) is True:
        return
    # "speed": a Dash (e.g. Stomping Step) grants movement equal to the actor's current Speed; "half_speed": Shadow
    # Step and the like (mind) -- teleport_reach already reads both for the action's own range_ft.
    token = effect.get("distance_ft")
    if token in ("speed", "dash_reach") and effect.get("applies_to") in (None, "self") and any(row.get("no_dash") for row in condition_rules(ctx.actor)):
        ctx.rider("Blocked: it cannot benefit from the Dash action right now.")
        return  # Clinging Seal (no_dash in combat/rules/typed_conditions.json)
    distance = movement_distance_ft(ctx.engine, ctx.actor, token, ctx.numbers)
    # A printed step whose length names the damage that triggered it
    # (Storm-Marrow Guard: 5 ft, or 10 ft for thunder, lightning or
    # falling damage) carries distance_ft_by_cause beside its base
    # distance. The cause is the triggering hit's committed damage
    # type, or the committed source when the type alone cannot name it
    # (falling damage commits as Bludgeoning from system:combat.falling,
    # so the source names it). General seam: any movement effect may
    # scale its distance by the damage that triggered it.
    scaled = effect.get("distance_ft_by_cause")
    if isinstance(scaled, dict) and effect.get("applies_to") in (None, "self") \
            and token not in ("speed", "half_speed", "dash_reach", None):
        for cause in _triggering_damage_causes(ctx):
            if cause in scaled:
                distance = int(scaled[cause])
                break
    if distance > 0 and effect.get("applies_to") in (None, "self"):
        distance = shortened(ctx.actor, distance, moves=True)
        if not distance:
            ctx.rider(f"{ctx.action.display_name}: this movement is suppressed.")
            return
    if effect.get("mode") == "teleport" or effect.get("type") == "teleport":
        # A sealing effect (Dimensional Seal, Space) can deny a creature's own self-teleport (rule key
        # no_teleport in combat/rules/typed_conditions.json).
        if effect.get("applies_to") in (None, "self") and teleport_blocked(ctx.actor):
            ctx.rider("Blocked: sealed against teleportation right now.")
            return
        if effect.get("cell"):  # one named place, where an event began ("$event:from")
            if ctx.engine.grid.distance_ft(ctx.actor.position, effect["cell"]) <= distance:
                _teleport(ctx, effect["cell"])
            return
        if (ctx.typed.get("area") or {}).get("landing"):
            _teleport(ctx, ctx.damage_cache["_checkpoint_aim"])
            return
        if effect.get("to") == "far_end":  # the last free square of the line this technique drew
            here, aim = ctx.actor.position, ctx.damage_cache["_checkpoint_aim"]
            line = sorted(area_cells(ctx.engine, here, aim, ctx.typed["area"]), key=lambda cell: -ctx.engine.grid.distance_ft(here, cell))
            taken = ctx.engine._occupied_volumes_except(ctx.actor.entity_id)
            _teleport(ctx, next((cell for cell in line if ctx.engine.grid.volume_legal(
                cell, footprint=ctx.engine._footprint(ctx.actor), occupied_cells=taken)), here))
            return
        if effect.get("to") == "past_target":  # on along the line to the target, as far as its feet beyond it or the last free square before a wall
            here, spot, grid = ctx.actor.position, ctx.target.position, ctx.engine.grid
            dx, dy, body = spot.x - here.x, spot.y - here.y, ctx.engine._footprint(ctx.actor)
            way = (here.model_copy(update={"x": spot.x + round(dx * n / max(abs(dx), abs(dy))), "y": spot.y + round(dy * n / max(abs(dx), abs(dy)))})
                   for n in range(1, distance // 5 + 1))
            taken = ctx.engine._occupied_volumes_except(ctx.actor.entity_id)
            free = [cell for cell in itertools.takewhile(lambda cell: grid.volume_legal(cell, footprint=body, occupied_cells=()), way)
                    if grid.volume_legal(cell, footprint=body, occupied_cells=taken)]
            _teleport(ctx, free[-1] if free else here)
            return
        if ctx.destination is not None and effect.get("applies_to") in (None, "self"):
            # A candidate may bind a place before its player has chosen one (for
            # example a menu shortcut): a player is asked for the square
            # (combat/paid_relocation.bound_destination); an AI keeps the bound square.
            from .paid_relocation import bound_destination, hop_key, hop_reach

            represented_reach = hop_reach(ctx, effect, distance)
            key = hop_key(ctx, represented_reach)
            if key in ctx.hop_completed:
                return
            answer = bound_destination(ctx, effect, represented_reach)
            if answer is not None:
                ctx.destination = answer.square
                if answer.square is not None:
                    _teleport(ctx, answer.square)
                else:
                    from .paid_relocation import payment_text
                    ctx.rider(f"{ctx.action.display_name}: {ctx.actor.display_name} stays where it is; {payment_text(ctx)}.")
                ctx.hop_completed.add(key)
                return
            _teleport(ctx, ctx.destination)
            return
        if effect.get("applies_to") in (None, "self"):
            # No square is bound to this action: the printed rule is "Teleport to an unoccupied space you can see
            # within range", so the user picks it. A human is asked through the bounded choice transport
            # (combat/paid_relocation.ask_destination, shared by every self-teleport, asked once per hop so the
            # parser's second spelling of the same teleport lands on the same square, and carried on the intent so
            # a reaction interrupting between paying the cost and choosing does not drop it). Only a self row asks:
            # a row that teleports someone else has no owner of that square here, so it keeps the GM instruction
            # below. Nothing answering (an AI combatant, no transport) and a decline both stay put, and the line
            # says which of the two happened.
            from .paid_relocation import ask_destination, hop_key, hop_reach, payment_text, player_controls, reaction_teleport

            near, only = effect.get("within_ft_of_target"), None  # "a space within 15 feet of that creature", wherever that is
            if near and ctx.target is not None:
                spot, feet_to = ctx.target.position, ctx.engine.grid.distance_ft
                distance, only = feet_to(ctx.actor.position, spot) + near, lambda cell: feet_to(cell, spot) <= near
                effect = {**effect, "destination_filter": only}
            represented_reach = hop_reach(ctx, effect, distance)
            key = hop_key(ctx, represented_reach)
            if key in ctx.hop_completed:
                return
            if not player_controls(ctx.engine, ctx.actor):
                # The computer picks the square of an action's own teleport with the action; any other one it picks here.
                reaction_teleport(ctx, {**effect, "distance_ft": represented_reach})
                ctx.hop_completed.add(key)
                return
            answer = ask_destination(ctx, represented_reach, name=str(ctx.action.display_name), where=effect.get("where"), destination_filter=only)
            if answer.square is not None:
                _teleport(ctx, answer.square)
            elif answer.asked:
                ctx.rider(f"{ctx.action.display_name}: {ctx.actor.display_name} stays where it is; {payment_text(ctx)}.")
            elif not effect.get("where"):  # a named place that is nowhere in reach: nobody goes
                ctx.rider(f"Teleport up to {distance or 'range'} feet: place the creature on the map.")
            if answer.asked:
                # Mark only after the gate returns: ChoicePause must replay the attempt, not suppress it.
                ctx.hop_completed.add(key)
            return
        ctx.rider(f"Teleport up to {distance or 'range'} feet: place the creature on the map.")
        return
    # Only a literal zero-distance effect denotes Disengage. A Speed-based grant
    # at Speed 0 does not.
    explicit_disengage = token in (None, 0)
    away = ctx.engine.state.current_actor_id != ctx.actor.entity_id
    if distance > 0 and (away or effect.get("mode") == "fly" or effect.get("now")):
        # In a Reaction there is no turn to spend the feet in, only this movement goes through the air, or what follows
        # it starts from where it ends ("now"): it moves now.
        from .granted_movement import step
        from .paid_relocation import player_controls

        if player_controls(ctx.engine, ctx.actor):
            step(ctx, {"distance_ft": distance, "no_oa": bool(effect.get("no_opportunity_attacks")), "mode": effect.get("mode"),
                       "now": effect.get("now"), "ignore_difficult_terrain": effect.get("ignore_difficult_terrain"),
                       "visible_destination": effect.get("visible_destination")})
            return
        if away:
            block_reaction_move(ctx, {"distance_ft": distance, "direction": effect.get("direction", "away")})
            return
    if "after_step" in ctx.damage_cache:
        from .granted_movement import step
        step(ctx, {"distance_ft": distance, "now": True, "no_oa": True})
        return
    if effect.get("safe_finish"):
        ctx.actor.turn_flags["oa_free_ft"] = distance
    ctx.actor.movement_remaining_ft += distance
    if token == "speed":
        from .flight import dash
        dash(ctx.engine, ctx.actor, typed=True)
    if effect.get("no_opportunity_attacks"):
        # Only this movement is free of opportunity attacks (after a "move without provoking"
        # step, nothing provoked for the rest of the turn); gate2_engine._resolve_leave_reach spends it step by step.
        if distance > 0:
            ctx.actor.turn_flags["oa_free_ft"] = int(ctx.actor.turn_flags.get("oa_free_ft") or 0) + distance
        elif explicit_disengage:
            ctx.actor.turn_flags["disengaged"] = True
    if effect.get("ignore_difficult_terrain") and distance > 0:
        # A movement row naming this benefit ("this glide ignores Difficult Terrain") ignores difficult
        # ground only for the feet it grants; combat/movement_steps.py spends the balance step by step,
        # so ordinary movement and Dash later in the turn pay for difficult ground again
        # (combat/motion.py terrain_free_ft / ignores_area_difficult).
        ctx.actor.turn_flags["ignore_difficult_ft"] = int(ctx.actor.turn_flags.get("ignore_difficult_ft") or 0) + distance
    ctx.engine._append_event("MOVEMENT_GRANTED", ctx.source, actor_id=ctx.actor.entity_id, payload={"distance_ft": distance})


def block_remaining_movement(ctx: Context, effect: dict[str, Any]) -> None:
    """Change movement left this turn, not Speed (Restraining Hook's two save outcomes)."""
    for subject in effect_subjects(ctx, effect, harmful=True):
        before = subject.movement_remaining_ft
        remaining = before // 2 if effect.get("half") else int(effect["becomes"]) if effect.get("becomes") is not None else before + int(effect.get("flat") or 0)
        subject.movement_remaining_ft = max(0, remaining)
        ctx.engine._append_event("MOVEMENT_GRANTED", ctx.source, actor_id=subject.entity_id,
                                 payload={"distance_ft": subject.movement_remaining_ft - before})


def block_another_action(ctx: Context, effect: dict[str, Any]) -> None:
    """An Action more this turn, and as much movement as the creature's Speed ("an immediate extra Move + Action").
    ``economy`` "bonus_action": a Bonus Action more instead, and no movement."""
    for subject in effect_subjects(ctx, effect, harmful=False):
        if effect.get("economy") == "bonus_action":
            subject.bonus_action_available = True
            continue
        if effect.get("only"):
            subject.turn_flags["once_per_turn:extra_action"] = effect["only"]
            continue
        subject.action_available = True
        block_remaining_movement(replace(ctx, target=subject, targets=[subject]), {"applies_to": "target", "flat": ctx.engine._effective_speed(subject)})


def sightless(typed: dict[str, Any]) -> list[dict[str, Any]]:
    """The teleport rows whose user "need not see the destination": the square is picked after the button, not from the menu."""
    return [row for row in typed.get("effects") or [] if isinstance(row, dict) and row.get("type") == "teleport" and row.get("sight") is False]


def teleport_reach(engine: Any, actor: ActorState, action: ActionDefinition) -> int | None:
    """How far a self-teleport ability (compiled SELF with its reach in range_ft: combat/factory_compiler.py _target_kind)
    takes its user, in feet; None when the ability is not one. "Speed" distances follow the user's current Speed."""
    typed = (action.parameters or {}).get("typed") or {}
    # "picks_destination": a plug-in's own self row that needs the square too (Black Current's River-Cut route).
    rows = [effect for effect in typed.get("effects") or [] if isinstance(effect, dict) and effect.get("applies_to") in (None, "self")
            and (effect.get("type") == "teleport" or (effect.get("type") == "movement" and effect.get("mode") == "teleport")
                 or effect.get("picks_destination"))]
    if not rows or typed.get("area") or action.target_kind != "SELF" or sightless(typed):
        return None
    reach = int(action.range_ft or 0)
    for effect in rows:
        distance = effect.get("distance_ft")
        if distance is not None:
            reach = max(reach, movement_distance_ft(engine, actor, distance, typed.get("numbers")))
    return shortened(actor, reach) or None


def aim_at(ctx: Context, square: Any) -> None:
    """The square this use was aimed at; an ability that only takes its user somewhere takes it there."""
    ctx.damage_cache["_checkpoint_aim"] = square
    if teleport_reach(ctx.engine, ctx.actor, ctx.action) is not None:
        ctx.destination = square


def _teleport(ctx: Context, destination: Any) -> None:
    """Move the user to the chosen square: no path, no opportunity attacks, no moving-through saves; entering an area
    there counts (combat/zones.py on_moved)."""
    # Record the departure square for a later row of this same activation that places an area where
    # the user stood before the hop (zones.zone_center "departure": an abandoned decoy shadow).
    ctx.damage_cache[("teleport_departure", ctx.source)] = ctx.actor.position
    teleport_subject(ctx, ctx.actor, destination)


def shortened(actor: ActorState, feet: int, *, moves: bool = False) -> int:
    """Rule ``technique_movement_ft`` (-15): the first movement a technique gives it each turn is that much shorter; ``moves``: this is it."""
    less = 0 if actor.turn_flags.get("technique_moved") else sum(row.get("technique_movement_ft") or 0 for row in condition_rules(actor))
    if less and moves:
        actor.turn_flags["technique_moved"] = True
    return max(0, feet + less)


def teleport_blocked(actor: ActorState, *, unwilling: bool = False) -> bool:
    """Apply absolute seals to all teleports, ``no_willing_teleport`` to its own and ``no_unwilling_teleport`` to those others force on it."""
    return any(row.get("no_teleport") or row.get("no_unwilling_teleport" if unwilling else "no_willing_teleport")
               for row in condition_rules(actor))


def teleport_warded(ctx: Any, actor: ActorState, destination: Any) -> bool:
    """A warded place (inside rule ``teleport_check``) answers the first teleport by such a creature that leaves, reaches or
    crosses it: whoever teleports must beat its owner's Save DC with a Cultivation Check. The ward is then spent, unless the rule
    says ``keep``. ``edge``: only a teleport over the area's edge, not one inside it or one past it."""
    from . import zones
    from .on_hit_data import roll_aspect
    from .terrain_occlusion import crossed_cells

    engine, way = ctx.engine, set(crossed_cells(actor.position, destination))
    for area in list(zones.typed_zones(engine)):
        ward = next((row["rule"]["teleport_check"] for row in area.trigger_profile.get("inside") or []
                     if (row.get("rule") or {}).get("teleport_check") and zones.continuous_rule_applies(engine, area, ctx.actor, row)), None)
        cells = {(c.x, c.y) for c in area.affected_cells}
        if ward is None or not way & cells:
            continue
        kept = ward if isinstance(ward, dict) else {}
        if kept.get("edge") and ((actor.position.x, actor.position.y) in cells) == ((destination.x, destination.y) in cells):
            continue
        dc = area.trigger_profile["numbers"]["save_dc"]
        if not kept.get("keep"):
            zones.remove(engine, area, "TRIGGERED")
        if roll_aspect(ctx, "Cultivation Check", dc, foe=area).total < dc:
            zones.note(engine, area.source_definition_id, ctx.actor, f"{ctx.actor.display_name}'s teleport fails at the ward.")
            return True
    return False


def teleport_save_held(engine: Any, actor: ActorState, source: str, destination: Any) -> bool:
    """"Cannot teleport without passing a Charisma save" (rule key ``teleport_save``, on a condition or an area's inside
    row): each holder's save is rolled as the teleport happens; the first failure keeps the creature where it is.
    The rule's ``on_fail`` / ``on_success`` rows are what that save does besides; ``out``: a jump inside the same area needs none;
    ``across``: that, and a jump into the area from outside needs the save too;
    ``beyond_ft``: nor does one that ends this near the holder's master; ``check``: a Cultivation Check instead of a save."""
    from . import zones
    from .source_expressions import numbers_of

    if any((row.get("rule") or {}).get("no_arrival") and zones._inside(engine, actor, area, destination) and zones.continuous_rule_applies(engine, area, actor, row)
           for area in zones.typed_zones(engine) for row in area.trigger_profile.get("inside") or []):
        zones.note(engine, source, actor, f"{actor.display_name} cannot teleport there.")
        return True
    if zones.edge_save(engine, actor, actor.position, destination, teleport=True):
        return True
    # ``on_grappled``: what a creature's own state does to those it holds
    held_by = [(row["teleport_save"], held.source_actor_id, held.source_definition_id, engine.state.zones.get(str(held.data.get("zone_id"))))
               for held, row in (*condition_rule_instances(actor, engine=engine), *(
                   (held, rule["on_grappled"]) for held in actor.conditions.values() if held.condition_id == "condition:typed.grappled"
                   for rule in condition_rules(engine.state.actors[held.source_actor_id]) if rule.get("on_grappled"))) if row.get("teleport_save")]
    held_by += [(row["rule"]["teleport_save"], area.owner_id, area.source_definition_id, None)
                for area in zones.typed_zones(engine) for row in area.trigger_profile.get("inside") or []
                if ((row.get("rule") or {}).get("teleport_save") or {}).get("across") and not zones._inside(engine, actor, area, actor.position)
                and zones._inside(engine, actor, area, destination) and zones.continuous_rule_applies(engine, area, actor, row)]
    for rule, owner_id, by, area in held_by:
        owner = engine.state.actors.get(owner_id)
        if owner is None or (rule.get("out") or rule.get("across")) and area is not None and zones._inside(engine, actor, area, destination):
            continue
        if rule.get("beyond_ft") and engine.grid.distance_ft(owner.position, destination) <= rule["beyond_ft"]:
            continue
        if rule.get("per_round"):
            key = f"transport_round_save:{owner_id}:{by}"
            if actor.turn_flags.get(key) == engine.state.round_number:
                continue
            actor.turn_flags[key] = engine.state.round_number
        numbers = numbers_of(engine, owner)
        if rule.get("check"):
            from .source_expressions import cultivation_check

            passed = cultivation_check(engine, actor, numbers_of(engine, actor), numbers["save_dc"], by, foe=area or numbers)
        else:
            dc = rule.get("dc") or numbers["save_dc"]  # a printed DC, else its holder's own
            ability = max(rule["ability"].upper().split("_OR_"), key=lambda one: actor.saving_throws.get(one, 0))
            roll = engine._roll_save(actor, ability, dc, by)
            passed = bool(roll and roll.total >= dc)
            if rule.get("retry_cp") and roll and roll.total <= dc - 5:
                plus = {"amount": rule["retry_cp"], "only": "next", "source": source}
                engine._apply_condition(actor, CONDITION_PREFIX + "transport_retry", by, owner_id,
                                        expires_on=clock_expiry(engine, "minutes", 1, numbers),
                                        data={"label": f"Retry costs {plus['amount']} more CP", "rule": {"cost_plus": plus}})
        if rows := rule.get("on_success" if passed else "on_fail"):  # an area of a worn part has no action to run them as
            run_effects(zones.context(engine, owner, by, numbers, [actor]), rows)
        if not passed:
            zones.note(engine, source, actor, f"{actor.display_name} fails its {'check' if rule.get('check') else 'save'} and cannot teleport.")
            return True
        if not actor.active:
            return True
    return _sealed_way_holds(engine, actor, source, destination)


def _sealed_way_holds(engine: Any, actor: ActorState, source: str, destination: Any) -> bool:
    """A door sealed with ``teleport_save``: a teleport whose straight way leads through it needs that save. An enemy's Barrier
    under the rule ``unbreakable_barriers: "teleport_check"`` takes a Cultivation Check against its Save DC."""
    from . import divisions, zones
    from .on_hit_data import roll_aspect
    from .source_expressions import numbers_of

    if divisions.holds(engine, actor, destination):
        zones.note(engine, source, actor, f"{actor.display_name} cannot teleport across the division.")
        return True
    start, steps = actor.position, max(abs(destination.x - actor.position.x), abs(destination.y - actor.position.y))
    way = {(round(start.x + (destination.x - start.x) * n / steps), round(start.y + (destination.y - start.y) * n / steps))
           for n in range(1, steps + 1)}
    for zone in list(engine.state.zones.values()):
        seal, owner = zone.trigger_profile.get("seal") or {}, engine.state.actors.get(zone.owner_id)
        if zone.active and (zone.trigger_profile.get("wall") or {}).get("object") and owner is not None and opposed(owner, actor) \
                and way & {(c.x, c.y) for c in zone.affected_cells} and any(rule.get("unbreakable_barriers") == "teleport_check" for rule in condition_rules(owner)):
            dc = zone.trigger_profile["numbers"]["save_dc"]
            if roll_aspect(zones.context(engine, actor, source, numbers_of(engine, actor), []), "Cultivation Check", dc, foe=zone).total < dc:
                zones.note(engine, source, actor, f"{actor.display_name} cannot teleport past the unbreakable Barrier.")
                return True
            continue
        if not zone.active or not seal.get("teleport_save") or zone.owner_id == actor.entity_id or not way & {(c.x, c.y) for c in zone.affected_cells}:
            continue
        roll = engine._roll_save(actor, seal["teleport_save"], seal["dc"], zone.source_definition_id)
        if not roll or roll.total < seal["dc"]:
            zones.note(engine, source, actor, f"{actor.display_name} fails its save and cannot teleport past the sealed way.")
            return True
    return False


def cp_locked(actor: ActorState, resource_id: str) -> bool:
    """Whether a condition keeps it from spending this pool: rule no_cp_spend, true for all CP, a list of pools, or "all" for every pool and charge."""
    return any(locked == "all" and not resource_id.startswith("resource:uses.") or resource_id in CP_POOLS and (locked is True or resource_id in locked)
               for locked in (row.get("no_cp_spend") or () for row in condition_rules(actor)))


def teleport_subject(ctx: Context, actor: ActorState, destination: Any, *, unwilling: bool = False, forced: bool | None = None) -> None:
    """Shared self/subject landing; ctx.actor owns payment, actor owns footprint and gates.

    Destination providers validate reach and the controller's sight. This commits
    the moved subject through the same teleport gates, movement ledger and zones.
    """
    if not teleport_refused(ctx, actor, destination, unwilling=unwilling):
        land(ctx, actor, destination, forced=forced)


def teleport_refused(ctx: Context, actor: ActorState, destination: Any, *, unwilling: bool = False, past: tuple[str, ...] = ()) -> bool:
    """Whether something keeps this creature from landing there. ``past``: creatures whose space it may land in (they change places with it)."""
    engine = ctx.engine
    from .keyed_fields import fields, confined
    from .spatial_areas import zone_contains
    if any(confined(z, actor) and zone_contains(engine, actor, z) and not zone_contains(engine, actor, z, at=destination)
           for z, _ in fields(engine)):
        return True
    # Every teleport adapter, including direct extension calls, observes the
    # same subject-level seal. Keep the action's existing payment semantics.
    if teleport_blocked(actor, unwilling=unwilling) or actor is not ctx.actor and condition_immune(engine, actor, "teleport", source=ctx.actor):
        ctx.rider(f'{actor.display_name} cannot teleport right now.')
        return True
    start = actor.position
    if destination == start or not engine.grid.volume_legal(destination, footprint=engine._footprint(actor),
                                                             occupied_cells=engine._occupied_volumes_except(actor.entity_id, ignore_actor_ids=past)):
        return True  # the chosen destination is now occupied or illegal: the user stays put
    if actor is ctx.actor:
        gate_ctx = ctx
    else:
        from .source_expressions import numbers_of
        gate_ctx = replace(ctx, actor=actor, typed={**ctx.typed, "numbers": numbers_of(engine, actor)})
    from .voluntary_movement import approach_restriction
    from .granted_movement import gate as teleport_denied

    if teleport_denied(gate_ctx, start, destination) is False:
        return True  # a deny_teleport condition holds the creature in place
    if approach_restriction(engine, actor, start, destination) is False:
        return True  # a no_approach source keeps it at distance: the CP and action are spent
    from .typed_reactions import anchor_holds

    if unwilling and actor is not ctx.actor and anchor_holds(engine, actor, ctx.actor, "teleported"):
        ctx.rider(f"{actor.display_name} is anchored and stays.")
        return True
    return bool(teleport_warded(ctx, actor, destination) or not unwilling and teleport_save_held(engine, actor, ctx.source, destination))


def land(ctx: Context, actor: ActorState, destination: Any, *, forced: bool | None = None) -> None:
    """The creature stands there now: its teleport as an event, with what it lands in and who answers it."""
    from .movement_sequences import sequence, receipt
    from . import typed_reactions, zones

    engine, start = ctx.engine, actor.position
    distance = engine.grid.distance_ft(start, destination)
    if not forced and actor is ctx.actor:
        def leaves(row, watcher):
            limit = (row.get("where") or {}).get("leaving_range")
            return limit and engine._distance_actor_to_actor(watcher, actor) <= limit < engine._distance_actor_to_cell(watcher, destination)

        before = actor.turn_flags.get("movement_interrupted_sequence")
        typed_reactions.dispatch_creature_reactions(engine, actor, "leaves_space", accept=leaves)
        if not actor.active or before != actor.turn_flags.get("movement_interrupted_sequence"):
            return
    # ``teleported`` at_step: answer leaving the field while the traveler is still in reach.
    def leaving(row, watcher):
        return any(zones._inside(engine, actor, zone) and (zones.rides(engine, zone, actor) or not zones._inside(engine, actor, zone, destination))
                   for zone in zones.owned(engine, watcher, row["crosses"]))

    typed_reactions.dispatch_creature_reactions(engine, actor, "teleported", at_step=True, accept=leaving, moved_ft=distance, source_id=ctx.source)
    if not actor.active:
        return
    with sequence(engine, actor):
        actor.position = destination
        consent_forced = False if actor.entity_id == ctx.actor.entity_id else forced
        selection = receipt(engine, actor)
        movement_event = engine._append_event("MOVEMENT_COMMITTED", ctx.source, actor_id=actor.entity_id,
                         payload={"destination": destination.model_dump(mode="json"),
                                  "path": [start.model_dump(mode="json"), destination.model_dump(mode="json")],
                                  "cost_ft": 0, "teleport": True,
                                  # Actor identity does not establish consent.
                                  # Subject movement rows may provide an explicit
                                  # `forced` rule; otherwise a moved ally's consent
                                  # remains unknown in passive receipts.
                                  "forced": consent_forced,
                                  **({"movement_selections": selection} if selection else {})})

        zones.on_moved(engine, actor, start, destination, forced=True)

    outer, engine._teleporting = getattr(engine, "_teleporting", None), (actor.entity_id, start)
    try:
        typed_reactions.on_creature_event(engine, actor, "teleported", moved_ft=distance, source_id=ctx.source)
    finally:
        engine._teleporting = outer
    if actor is not ctx.actor:
        typed_reactions.on_event(engine, {"kind": "teleported_another", "actor": ctx.actor, "subject": actor, "amount": distance, "source_id": ctx.source, "from": start})


def ranged_attack_now(ctx: Context) -> bool:
    return ctx.typed.get("range_ft") is not None and int(ctx.typed.get("range_ft") or 0) > 5


OPEN_THE_GATE = CONDITION_PREFIX + "open_the_gate"
GATE_CHOICES = {"centerline": "Centerline Impact", "hooking": "Hooking Step", "shift": "Hooking Step: shift it", "breath": "Breath-Checking Strike"}
GATE_WORDS = {"centerline": "Your Opening deals extra damage equal to your proficiency bonus.",
              "hooking": "Your Opening gives you 5 feet of movement that does not provoke from the Opened creature.",
              "shift": "Your Opening shifts the creature 5 feet, if it is no more than one size larger than you.",
              "breath": "The creature you Open cannot make opportunity attacks until the start of your next turn."}
NO_OPPORTUNITY = CONDITION_PREFIX + "no_opportunity_attacks"


def open_guard(ctx: Context, target: ActorState, *, damaged: bool) -> None:
    """Iron Fist's Opening: the target is Opened by the striker for a minute
    (a mark, so Form talents' "if the target was already Opened" can read it), and once a turn
    Open the Gate: Centerline Impact (+PB damage, when the strike dealt damage), Hooking Step (5 feet of movement that does
    not provoke from it, or the creature shifted 5 feet if it is up to one size larger) or Breath-Checking Strike (it cannot make opportunity attacks until the start of its next turn).
    A talent's ``opening`` row with ``instead`` is one more pick: its effects run in place of all of this, Opened included.
    The striker's pick stays until changed (the table's Open the Gate toggles); without one, Centerline Impact when the
    strike dealt damage, else Breath-Checking Strike."""
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_typed_opened_before")
    from . import typed_reactions

    rows = [row for row in typed_reactions._rows(ctx.engine, ctx.actor.entity_id, "opening") if row.get("block") == "opening"]
    if not rows:
        return
    picked = next((str((c.data or {}).get("choice")) for c in ctx.actor.conditions.values() if c.condition_id == OPEN_THE_GATE), None)
    instead = next((row for row in rows if row["feature_id"] == picked), None)
    if instead and not ctx.actor.turn_flags.get("open_the_gate"):
        ctx.actor.turn_flags["open_the_gate"] = True
        from .hit_settlement import consequence
        consequence(ctx, lambda: run_effects(ctx.on_hit_context(target), copy.deepcopy(instead["instead"])))
        return
    ctx.engine._typed_opened_before = (ctx.actor.entity_id, target.entity_id, bears_mark(target, ctx.actor.entity_id, "Opened"), len(ctx.engine.events))
    block_mark(ctx.on_hit_context(target),
               {"mark": "Opened", "applies_to": "target", "duration": {"kind": "one_minute"}})
    if ctx.actor.turn_flags.get("open_the_gate"):
        return
    ctx.actor.turn_flags["open_the_gate"] = True
    choice = picked if picked in GATE_CHOICES and (picked != "centerline" or damaged) else ("centerline" if damaged else "breath")
    source = f"{ctx.source}.open_the_gate"
    if choice == "centerline":
        amount = published_total(ctx.numbers.get("pb"), default=2)
        from dataclasses import replace as replace_packet
        provenance = ctx.attack_damage_context
        if provenance is not None:
            provenance = replace_packet(provenance, component="rider")
        # Part of the strike itself: whatever answers the strike's damage answers this too.
        ctx.engine._commit_damage(target, amount, "BLUDGEONING", ctx.source, ctx.actor.entity_id, None,
                                  reaction_depth=0, attack_context=provenance, damage_label=GATE_CHOICES[choice])
        return
    def settled():
        if choice == "hooking":
            ctx.actor.movement_remaining_ft += 5
            ctx.actor.turn_flags["oa_free_ft"] = int(ctx.actor.turn_flags.get("oa_free_ft") or 0) + 5
            ctx.engine._append_event("MOVEMENT_GRANTED", source, actor_id=ctx.actor.entity_id, payload={"distance_ft": 5})
        elif choice == "shift":
            run_effects(ctx.on_hit_context(target), [{"type": "directed_forced_movement", "applies_to": "target", "distance_ft": 5, "max_size_larger": 1}])
        else:
            ctx.engine._apply_condition(target, NO_OPPORTUNITY, source, ctx.actor.entity_id, expires_on="START_OF_SOURCE_NEXT_TURN",
                                        data={"label": "No opportunity attacks (Breath-Checking Strike)"})

    from .hit_settlement import consequence
    consequence(ctx, settled)


def block_open_the_gate(ctx: Context, effect: dict[str, Any]) -> None:
    """The table's toggle: which Open the Gate effect this Iron Fist fighter uses (kept until changed)."""
    for iid, condition in list(ctx.actor.conditions.items()):
        if condition.condition_id == OPEN_THE_GATE:
            del ctx.actor.conditions[iid]
            ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                                     payload={"condition_id": condition.condition_id, "instance_id": iid})
    ctx.engine._apply_condition(ctx.actor, OPEN_THE_GATE, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                                data={"choice": effect.get("choice"), "label": ctx.action.display_name})


def block_clear_held_harm(ctx: Context, effect: dict[str, Any]) -> None:
    """Half of the damage a Guardian has stored is gone, or as much as ``formula`` says.
    ``on_clear`` (e.g. healing) follows when the subject has no more waiting damage. ``dealt_by: "target"``: instead all
    the waiting damage of the user that the target dealt. ``lands``: all of it falls due at once instead, or that
    many ``times`` over; with ``of`` "target" only what the user keeps waiting on the target, and 0 times is none of it."""
    from .deferred_damage import _waiting, land, reduce, strike_out

    if effect.get("dealt_by") == "target":
        return strike_out(ctx.engine, ctx.actor, ctx.target, ctx.source)
    if effect.get("lands"):
        bearer = ctx.target if effect.get("of") == "target" else ctx.actor
        for row in _waiting(bearer):
            if bearer is ctx.actor or row.data.get("only") == ctx.actor.entity_id:
                land(ctx.engine, bearer, row, effect.get("times", 1))
        return
    amount = ctx.formula(effect["formula"]) if effect.get("formula") else ctx.formula("held_harm") // 2
    for subject in effect_subjects(ctx, effect, harmful=False):
        if reduce(ctx.engine, subject, amount, ctx.source, excess=False) and effect.get("on_clear") and not _waiting(subject):
            run_effects(ctx.on_hit_context(subject), effect["on_clear"])


NO_TEMP_HP = CONDITION_PREFIX + "no_temp_hp"
NO_INVISIBLE = CONDITION_PREFIX + "no_invisible"


def block_stance(ctx: Context, effect: dict[str, Any]) -> None:
    from . import stances

    stances.start(ctx, effect)


def block_strip_temp_hp(ctx: Context, effect: dict[str, Any]) -> None:
    """Take Temporary Hit Points away: ``formula`` of them, or all."""
    for subject in effect_subjects(ctx, effect, harmful=True):
        before = subject.temporary_hp
        if before > 0:
            subject.temporary_hp = max(0, before - ctx.formula(effect["formula"])) if effect.get("formula") else 0
            ctx.engine._append_event("TEMP_HP_GRANTED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(subject.entity_id,),
                                     payload={"offered": 0, "before": before, "after": subject.temporary_hp, "removed_by": ctx.action.display_name})


def block_deny_temp_hp(ctx: Context, effect: dict[str, Any]) -> None:
    """"Cannot gain Temporary HP until the start of your next turn" (Void Needle's Empty Vitality, Nullifying Strike)."""
    from . import temp_hp_terms

    for subject in effect_subjects(ctx, effect, harmful=True):
        if subject.active:
            if effect.get("strip"):  # "strip all Temporary HP"
                temp_hp_terms.lose(ctx.engine, subject, ctx.source, ctx.actor.entity_id, ctx.action.display_name)
            ctx.engine._apply_condition(subject, NO_TEMP_HP, ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, effect, subject, condition=True, fallback=None) or "START_OF_SOURCE_NEXT_TURN",
                                        data={"label": "Cannot gain temporary hit points"})


def parent_instance_id(subject: ActorState, parent_condition: Any, source: str, source_actor_id: str) -> str | None:
    """Instance id of the live ``parent_condition`` instance a stop row ends with, or None.

    General seam for a deny/stop row that is one clause of a parent condition's effect: the row names
    ``parent_condition`` (Black-Seal Edict's deny rows name ``ink_edict``), its block stamps the stop
    condition with ``ends_with_instance``, and reconcile() removes the stop when the parent instance
    ends -- at Concentration end or on a repeat-save success -- instead of the stop running on a clock
    of its own. Used by block_deny_invisible here and deny_teleport in combat/granted_movement.py.
    "mark:Debt" links to the caster’s mark. The parent this source applied comes first, then any the same creature applied (a rider on "a creature you grapple").
    """
    wanted = mark_condition_id(parent_condition[5:], source_actor_id) if parent_condition.startswith("mark:") else CONDITION_PREFIX + parent_condition.lower()
    own = [iid for iid, held in subject.conditions.items() if held.condition_id.lower() == wanted and held.source_actor_id == source_actor_id]
    return next((iid for iid in own if subject.conditions[iid].source_definition_id == source), next(iter(own), None))


def _laid(ctx: Context) -> dict[str, Any]:
    return {key: item for who in ctx.engine.state.actors.values() for held in (who.conditions, who.modifiers) for key, item in held.items()}


def _ends_together(ctx: Context, effect: dict[str, Any], before: dict[str, Any]) -> None:
    """What a row has just laid on a creature ends with its ``parent_condition``, or with the save at the end of the bearer's turns
    (``repeat_save``): one save for everything this use of the ability laid on it. Rows that see to it themselves are left alone."""
    for who in ctx.engine.state.actors.values():
        new = [item for held in (who.conditions, who.modifiers) for key, item in held.items() if before.get(key) is not item and item.source_definition_id == ctx.source]
        use = ("one save", ctx.source, who.entity_id, (effect.get("repeat_save") or {}).get("ability"))
        if own := next((item for item in new if (getattr(item, "data", None) or {}).get("repeat_save")), None):
            ctx.damage_cache.setdefault(use, own.instance_id)  # the rows after it end with this save
            continue
        if not new or any("ends_with_instance" in (getattr(item, "data", None) or ()) for item in new):
            continue
        if effect.get("parent_condition"):
            anchor = parent_instance_id(who, effect["parent_condition"], ctx.source, ctx.actor.entity_id)
        else:
            if ctx.damage_cache.get(use) not in who.conditions:
                block_condition(replace(ctx, target=who, targets=[who]), {
                    "type": "condition", "condition": "clings", "applies_to": "target", "condition_data": {"label": ctx.action.display_name},
                    **{key: effect[key] for key in ("duration", "expires_on", "repeat_save") if key in effect}})
                ctx.damage_cache[use] = parent_instance_id(who, "clings", ctx.source, ctx.actor.entity_id)
            anchor = ctx.damage_cache[use]
        for item in new:
            if hasattr(item, "data"):
                item.data["ends_with_instance"] = anchor
            else:
                item.ends_with_instance = anchor


def block_deny_invisible(ctx: Context, effect: dict[str, Any]) -> None:
    """"Cannot gain the Invisible condition from an ordinary temporary supernatural effect" (Unsettle Invisibility)."""
    for subject in effect_subjects(ctx, effect, harmful=True):
        if subject.active:
            # effect_expiry reads the row's typed duration too: the printed sentence must not
            # silently replace "until the end of your next turn" with this default (F10 batch, Demon-Subduing Tag).
            data = {"label": "Cannot turn Invisible"}
            if effect.get("parent_condition"):
                parent = parent_instance_id(subject, effect["parent_condition"], ctx.source, ctx.actor.entity_id)
                if parent is not None:
                    data["ends_with_instance"] = parent
            ctx.engine._apply_condition(subject, NO_INVISIBLE, ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, effect, subject, condition=True, fallback=None)
                                        or "START_OF_SOURCE_NEXT_TURN",
                                        data=data)


def block_crack(ctx: Context, effect: dict[str, Any]) -> None:
    """``on_break``: what follows when the weapon breaks from this Crack."""
    from . import item_uses

    for holder in effect_subjects(ctx, effect, harmful=effect.get("applies_to") != "self"):
        if item_uses.crack(ctx.engine, holder, source=ctx.source, other=ctx.target if holder is ctx.actor else ctx.actor,
                           shield_first=effect.get("applies_to") != "self"):
            run_effects(ctx, effect.get("on_break") or [])


def block_prevent_crack(ctx: Context, effect: dict[str, Any]) -> None:
    """Answers a "would_crack" event; "at_least": only on that d6 roll."""
    need = int(effect.get("at_least") or 0)
    if need:
        roll = ctx.engine.roller.roll(DiceSpec(count=1, sides=6), actor_id=ctx.actor.entity_id, reason=f"CRACK:{ctx.source}")
        ctx.engine._record_roll(roll)
        if roll.total < need:
            return
    ctx.actor.turn_flags["crack_prevented"] = True
    ctx.rider("The Crack is prevented.")


def block_prevent_condition(ctx: Context, effect: dict[str, Any]) -> None:
    """Inside an answer to a condition about to land, once something else settled that it holds (a check): it does not land."""
    ctx.actor.turn_flags["condition_prevented"] = True


def block_deny_reactions_against(ctx: Context, effect: dict[str, Any]) -> None:
    """"Cannot take Reactions against you until the start of your next turn" (Sting, Heavy-Gold Rebuke)."""
    from . import unmaking

    for subject in effect_subjects(ctx, effect, harmful=True):
        if subject.active:
            ctx.engine._apply_condition(subject, unmaking.NO_REACTIONS_AGAINST, ctx.source, ctx.actor.entity_id,
                                        expires_on=stated_expiry(ctx, effect, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN",
                                        data={"against": ctx.actor.entity_id, "label": f"No Reactions against {ctx.actor.display_name}"})


def block_toggle_overdraw(ctx: Context, effect: dict[str, Any]) -> None:
    from . import unmaking

    ctx.engine._remove_condition(ctx.actor, unmaking.OVERDRAW, ctx.source)
    if effect.get("on"):
        ctx.engine._apply_condition(ctx.actor, unmaking.OVERDRAW, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                                    data={"label": "Overdraw ready"})


def _fold_temp_hp(ctx: Context, effects: list[dict[str, Any]], anchor: dict[str, Any], folded: set[int]) -> dict[str, Any]:
    from .effect_eligibility import eligible
    from .temp_hp_terms import fold_temp_hp
    return fold_temp_hp(effects, anchor, folded, eligible=lambda row: eligible(ctx, row))


def block_temp_hp(ctx: Context, effect: dict[str, Any]) -> None:
    amount = _spent_hit_dice(ctx, effect, ctx.actor) if effect.get("hit_dice") else 0  # the user's own Hit Dice, for another
    for part in [] if effect.get("hit_dice") else effect.get("parts") or [effect]:
        flat = effect_flat(part, ctx.numbers)
        amount += _roll(ctx, ctx.dice(_effect_dice(ctx, part), flat=flat, formula=part.get("formula")), "TEMP_HP", preserve_sign=True)
    amount = _at_most(ctx, effect, amount)
    from . import temp_hp_terms

    for subject in effect_subjects(ctx, effect, harmful=False):
        if effect.get("self_bonus") and subject is not ctx.actor:
            ctx.engine._grant_temp_hp(ctx.actor, effect["self_bonus"], ctx.source, ctx.actor.entity_id)
        if effect.get("heal_dice"):
            ctx.engine._heal(subject, amount - ctx.numbers["key_mod"], ctx.source, ctx.actor.entity_id, notify_healed=True)
        grant = min(amount, max(0, subject.maximum_hp - subject.current_hp)) if effect.get("cap_at_missing_hp") else amount
        if subject is ctx.actor:
            grant += effect.get("self_bonus", 0)
        from .typed_reactions import reaction_defense_amount
        if effect.get("shift"):
            grant = max(1, grant + ctx.numbers["pb"] * (-1 if subject is ctx.actor else 1))
        grant = reaction_defense_amount(ctx.engine, ctx.actor, {"feature_id": ctx.source}, grant)
        # A "next healing or Temp HP" reduction (Weak Pulse Point) also cuts the next Temp HP grant and is
        # spent by it; healing-only rows (standing, next-healing-only, denial, halving, field rules) stay healing-only.
        if grant > 0:
            grant = _next_temp_hp_reduction(ctx.engine, subject, grant)
        # An ordinary instant grant lasts until depleted; only an effect that
        # prints an end (a duration or expires_on) records one on the receipt.
        # A suppressed pool is restored only while that end has not passed
        # (combat/temp_hp_terms.py).
        expires = temp_hp_terms.deadline_name(
            ctx.engine, effect_expiry(ctx, effect, subject, fallback="UNTIL_REMOVED"),
            source_actor_id=ctx.actor.entity_id, holder_id=subject.entity_id)
        # The native grant owns the single interception query for every caller.
        # ``adds``: more of the Temporary Hit Points it has just been given, not a second pool beside them.
        ctx.engine._grant_temp_hp(subject, grant + (subject.temporary_hp if effect.get("adds") else 0), ctx.source, ctx.actor.entity_id,
            original_amount=amount,
            offer_cap=max(0, subject.maximum_hp - subject.current_hp) if effect.get('cap_at_missing_hp') else None,
            expires=expires)


def block_healing(ctx: Context, effect: dict[str, Any]) -> None:
    """``share_half`` selects extra targets to receive half the same roll, before individual healing limits."""
    if effect.get("reroll_ones_if") == "bloodied" and ctx.target.current_hp * 2 <= ctx.target.maximum_hp:
        ctx = replace(ctx, typed={**ctx.typed, "reroll_ones": True, "rolling_hit_die": False,
                                  "recover_rerolled_hit_die": effect.get("recover_rerolled_hit_die")})
    if effect.get("donation") or effect.get("give_die"):
        from .giving import treat
        return treat(ctx, effect)
    apply_healing(ctx, effect, healing_roll(ctx, effect))


def _own_portion(ctx, effect, dice):
    """``full_healing``: every die that heals somebody else shows its highest number and costs the healer this many Hit Points, which nothing lessens."""
    each = next((rule["full_healing"] for rule in condition_rules(ctx.actor) if "full_healing" in rule), 0)
    if not each or isinstance(dice, FlatAmount) or ctx.actor.current_hp <= dice.count * each or all(
            subject is ctx.actor for subject in effect_subjects(ctx, effect, harmful=False)):
        return dice
    from .gate2_engine import lose_hp
    lose_hp(ctx.engine, ctx.actor, dice.count * each, ctx.source)
    return FlatAmount(dice.modifier + dice.count * dice.sides)


def healing_roll(ctx, effect):
    pool = effect.get("from_resource")
    shared = "shared_roll" if effect.get("from_roll") else ("shared_healing", ctx.source) if effect.get("share_roll") else None
    if shared in ctx.damage_cache:
        rolled = ctx.damage_cache[shared]
    else:
        dice = ctx.dice(_effect_dice(ctx, effect), flat=effect_flat(effect, ctx.numbers), formula=effect.get("formula"))
        rolled = 0 if pool else _roll(ctx, _own_portion(ctx, effect, dice), "HEALING", preserve_sign=True)
        if effect.get("share_roll"):
            ctx.damage_cache[shared] = rolled
    from .roll_modifiers import roll_modifiers as held_roll_modifiers

    rolled += effect.get("purify", 0)
    rolled += sum(held["amount"] for held in held_roll_modifiers(ctx.engine, ctx.actor, "healing", ctx.source))
    return _at_most(ctx, effect, rolled)


def apply_healing(ctx, effect, rolled):
    pool = effect.get("from_resource")
    restored = 0
    if effect.get("into_resource"):
        # "The result becomes stored healing": the pool's own maximum caps it.
        ctx.engine._gain_resource(ctx.actor, str(effect["into_resource"]), max(0, rolled), ctx.source)
        return
    from . import life_state

    # The roster is the creatures this heal can actually reach: the dead (only a soul-return talent does) and
    # any creature whose prohibition names this recovery's source are not offered, chosen, or counted as
    # recipients. A prohibition scoped to sleep/rest leaves an ability's or potion's healing here.
    sources = healing_source_tags(effect)
    reached = [] if mends_nobody(ctx.actor, ctx.source) else [subject for subject in effect_subjects(ctx, effect, harmful=False) if not life_state.is_dead(subject)]
    if share := effect.get("share_half"):
        from .extra_targets import _pick

        others = [who for who in _pick(ctx, share, reached) if not life_state.is_dead(who)]
        half = rolled // 2
        reached.extend(others)
    ctx.engine._typed_excess = 0  # nothing is left over where nobody is healed
    for subject in reached:
        if share and subject in others:
            rolled = half
        if held := healing_denied(subject, sources | {"own"} if subject is ctx.actor else sources, source=ctx.source):
            from .typed_reactions import on_event
            on_event(ctx.engine, {"kind": "healing_denied", "actor": ctx.actor, "subject": subject, "amount": rolled, "source_id": ctx.source})
            heal_prevented(ctx.engine, held, subject, min(rolled, subject.maximum_hp - subject.current_hp))
            continue
        if effect.get("max_hp_divisor"):  # "regains Hit Points equal to half its maximum"
            rolled = subject.maximum_hp // int(effect["max_hp_divisor"]) + effect_flat(effect, ctx.numbers)
        if effect.get("hit_dice"):
            payer = subject
            if effect.get("revive_ally"):
                from .save_context import pick
                if subject is ctx.actor or subject.current_hp or not pick(ctx.engine, ctx.actor, "revive", ctx.action.display_name,
                                                                         ["Spend one Hit Die"], subject=subject):
                    continue
                payer = ctx.actor
            rolled = _spent_hit_dice(ctx, effect, payer) if subject.current_hp < subject.maximum_hp else 0
        if effect.get("higher_if_bloodied") and subject.current_hp * 2 <= subject.maximum_hp:
            rolled = max(rolled, _roll(ctx, ctx.dice(effect["higher_if_bloodied"]), "HEALING"))
        if effect.get("to_half"):  # "cannot heal it past half its maximum"
            rolled = min(rolled, subject.maximum_hp // 2 - subject.current_hp)
            if rolled <= 0:
                continue
        if pool:
            # "Release stored healing": what the creature is missing, never more than is stored.
            rolled = min(int(ctx.actor.resources.get(pool) or 0), subject.maximum_hp - subject.current_hp)
            if rolled <= 0:
                continue
            ctx.engine._spend_resource(ctx.actor, pool, rolled, ctx.source)
        if effect.get("shield_owner"):
            ctx.engine._grant_temp_hp(ctx.actor, rolled, ctx.source, ctx.actor.entity_id)
        amount = stored_healing_reductions(ctx.engine, subject, rolled, healer=ctx.actor, source=ctx.source,
                                           source_tags=sources)
        with healing_activation(ctx.engine, f"{id(getattr(ctx, 'intent', None))}:{ctx.source}"):
            restored = ctx.engine._heal(subject, amount, ctx.source, ctx.actor.entity_id, notify_healed=True)
            if restored and "purify" in effect and ctx.engine._has_condition(subject, "poisoned"):
                from .save_context import pick
                if pick(ctx.engine, subject, "cleanse", ctx.action.display_name, ["End Poisoned"], subject=subject):
                    block_remove_condition(ctx.on_hit_context(subject), {"condition": "poisoned", "applies_to": "target"})
            if restored and effect.get("until_dash"):
                ctx.engine._apply_condition(subject, "condition:typed.temporary_healing", ctx.source, ctx.actor.entity_id,
                    expires_on=effect_expiry(ctx, {"duration": effect["until_dash"]}, subject, condition=True),
                    data={"lost_on_dash": restored, "label": "Wound reopens on a Dash"})
    return restored


def _spent_hit_dice(ctx: Context, effect: dict[str, Any], subject: ActorState, label: str = "HEALING") -> int:
    """"A willing ally spends up to N Hit Dice": N of its own dice (one for each Cultivation Level; a d12 for Body Refining,
    else a d8) and the row's own bonus. Nothing is rolled once they are gone."""
    from .giving import hit_dice_left

    key, pool = "_round_hit_dice_spent", "resource:named.hit_dice"  # turn flags with "_round_" in them last the whole fight; the pool: of whoever has a Core
    spent = subject.turn_flags.get(key, 0)
    count = min(effect["hit_dice"], hit_dice_left(ctx.engine, subject))
    if effect.get("free_while") and active(ctx.engine, ctx.actor, effect["free_while"]):
        count = effect["hit_dice"]
    elif count <= 0:
        return 0
    elif pool in subject.resources:
        ctx.engine._spend_resource(subject, pool, count, ctx.source)
    else:
        subject.turn_flags[key] = spent + count
    sides = max((row["hit_die"] for row in PATHS.values() if CORE_IDS[row["pool"]] in subject.resource_maximums), default=8)
    dice = ctx.dice({"count": count, "sides": sides}, formula=effect.get("formula"))
    if ctx.typed.get("recover_rerolled_hit_die"):
        ctx = replace(ctx, typed={**ctx.typed, "rolling_hit_die": True})
    healed = count * sides + dice.modifier if effect.get("maximum") or any(c.data.get("rule", {}).get("max_healing_die") for c in subject.conditions.values()) else _roll(ctx, dice, label, preserve_sign=True)
    if recovered := ctx.damage_cache.pop("rerolled_hit_dice", 0):
        from .giving import restore_dice
        restore_dice(ctx, subject, recovered)
    if effect.get("reroll_ones") and healed == count + dice.modifier:  # every die shows a 1
        healed = _roll(ctx, dice, label, preserve_sign=True)
    if effect.get("share_die"):
        run_effects(ctx.on_hit_context(subject), [{**effect["share_die"], "effects": [
            {**e, "flat": healed - dice.modifier} if e["type"] == "healing" else e for e in effect["share_die"]["effects"]]}])
    if effect.get("add_con"):
        healed += ability_modifier(subject, "CON", engine=ctx.engine)
    return max(healed, effect["minimum"]) if "minimum" in effect else healed


@contextmanager
def healing_activation(engine: Any, activation_id: str):
    """Expose the exact active healing activation to its synchronous aftermath hooks."""
    previous = getattr(engine, "_healing_activation_id", None)
    engine._healing_activation_id = str(activation_id)
    try:
        yield
    finally:
        if previous is None:
            engine.__dict__.pop("_healing_activation_id", None)
        else:
            engine._healing_activation_id = previous


def _restored(engine: Any, subject: ActorState, healer: Any, source: str) -> bool:
    """A state's ``healing_check`` rule: Hit Points reach the fallen creature only if the healer's Cultivation Check meets the Save
    DC of whoever made the state. ``once_below``: a state of a higher Cultivation Level than the healer's allows one try."""
    from .on_hit_data import roll_aspect
    from .source_expressions import numbers_of

    for held in list(subject.conditions.values()):
        check = ((held.data or {}).get("rule") or {}).get("healing_check")
        if not check:
            continue
        maker, numbers = numbers_of(engine, engine.state.actors[held.source_actor_id]), numbers_of(engine, healer)
        action = engine.action_catalog.get(source) or engine.action_catalog[held.source_definition_id]
        if check == "failed" or roll_aspect(Context(engine, healer, action, None, {"numbers": numbers, "source": source}, [subject], subject), "Cultivation Check", int(maker["save_dc"]), foe=held).total < int(maker["save_dc"]):
            if check == "once_below" and maker["cl"] > numbers["cl"]:
                engine._apply_condition(subject, PREFIX + "restoration_failed", held.source_definition_id, held.source_actor_id,
                                        expires_on="UNTIL_REMOVED", data={"label": "Cannot be restored", "rule": {"healing_check": "failed"}})
            return False
    return True


def healing_pending(engine: Any, subject: ActorState, amount: int, healer: Any, source: str, kind: str) -> int:
    """Interception reductions after stored modifiers, before HP or Temporary HP: an intercept_healing record on the
    subject (records), then the recovery-reduction reaction rows."""
    if kind not in {"hp", "temp_hp"} or type(amount) is not int:
        raise ValueError("healing_pending requires integer healing and a supported kind")
    if amount <= 0:
        return max(0, amount)

    from .typed_reactions import on_healing_pending, support_added
    from .tempers import active
    if kind == "hp" and "Greedy" in active(subject):
        amount += 1 if subject.current_hp * 2 < subject.maximum_hp else -1
    if kind == "temp_hp" and healer is subject:
        from .wheel_moves import unsheltered
        if unsheltered(engine, subject, source, healer.entity_id):
            return 0
    if kind == "hp" and subject.current_hp == 0 and not _restored(engine, subject, healer or subject, source):
        return 0
    if healer is not None and (subject.current_hp < subject.maximum_hp if kind == "hp" else amount > subject.temporary_hp):
        amount += support_added(engine, healer, subject, source, "healing" if kind == "hp" else kind, amount)
    amount = max(0, amount - (records(engine, subject, amount, healer, source, kind) or 0))
    return on_healing_pending(engine, subject, amount, healer, source, kind)


def _reduced_healing(engine: Any, subject: ActorState, amount: int, *, healer: Any = None, source: str = "") -> int:
    """C15 compatibility entry for callers that commit HP themselves; do not intercept twice."""
    return healing_pending(engine, subject, stored_healing_reductions(engine, subject, amount, healer=healer, source=source),
                           healer, source, "hp")


#: Provenance keys a healing row carries to name the recovery it is, the same contract
#: this module documents for ``regeneration``. A rest recovery is
#: ``"rest": true`` and a sleep recovery ``"sleep": true``; a row without a key is ordinary
#: healing. A condition may refuse every source (``"healing_denied": true``) or only the
#: sources it names (``"healing_denied": ["sleep", "rest"]``).
HEALING_SOURCE_KEYS = ("regeneration", "sleep", "rest")


def healing_source_tags(effect: dict[str, Any] | None) -> frozenset[str]:
    """The recovery sources one healing row belongs to (empty for ordinary healing)."""
    return frozenset(key for key in HEALING_SOURCE_KEYS if isinstance(effect, dict) and effect.get(key))


def _healing_reduction_parts(value: Any) -> tuple[bool, bool, str]:
    """(once, includes_temp_hp, kind) for a stored healing_reduction value.

    ``block_healing_reduction`` stores a printed scope that reaches Temp HP as a ``:temp_hp``
    suffix (``next:minus:7:temp_hp`` for Weak Pulse Point); a plain ``next:minus:4`` is a
    next-healing-only row. The suffix survives commit + reload with the value."""
    text = str(value)
    includes_temp_hp = text.endswith(":temp_hp")
    if includes_temp_hp:
        text = text.removesuffix(":temp_hp")
    once = text.startswith("next:")
    return once, includes_temp_hp, text.removeprefix("next:")


def _apply_healing_reduction_kind(amount: int, kind: str) -> int:
    """One stored healing_reduction kind (``none``/``half``/``minus:N``) applied to an amount."""
    if kind.startswith("plus:"):
        return amount + int(kind.split(":")[1]) if amount > 0 else amount
    return 0 if kind == "none" else amount // 2 if kind == "half" else max(0, amount - int(kind.split(":")[1]) if kind.startswith("minus:") else amount)


def heal_prevented(engine: Any, held: Any, subject: ActorState, amount: int) -> None:
    """Tell the fight how much healing the modifier or condition ``held`` kept from ``subject``."""
    if amount > 0:
        from .typed_reactions import on_amount

        on_amount(engine, {"kind": "heal_prevented", "actor": engine.state.actors.get(held.source_actor_id), "subject": subject,
                           "amount": amount, "source_id": held.source_definition_id})


def mends_nobody(healer: ActorState, source: str) -> bool:
    """Whether a rule it stands under lets it give Hit Points with one thing only (``mends_only_with``: part of its id), and this is another."""
    return any(rule.get("mends_only_with", source) not in source for rule in condition_rules(healer))


def healing_denied(subject: ActorState, sources: frozenset[str] = frozenset(), *, source="") -> Any:
    """The modifier or condition on ``subject`` that forbids this ordinary healing, or None.

    ``healing_denied`` is ``True`` for every ordinary source, or a list of healing-source
    tags (``healing_source_tags``) that refuses only those recoveries. A scoped rule with no
    matching tag leaves the healing untouched, so "cannot regain Hit Points from sleep or
    rest" still allows an ability's or potion's healing in the same window.

    A standing "cannot regain Hit Points" modifier (`healing_reduction` = `none`) is the same prohibition stored as a
    modifier, so it refuses every healing commit too: the commit boundary (gate2 HEALING_APPLIED, `_heal`) reads this
    predicate, not only the typed callers that apply stored reductions beforehand (which already zero all healing under it).
    A one-shot `next:none` only zeroes the next healing and stays with stored_healing_reductions.
    """
    for modifier in subject.modifiers.values():
        if modifier.target_field != "healing_reduction":
            continue
        once, _includes_temp_hp, kind = _healing_reduction_parts(modifier.value)
        if not once and kind == "none":
            return modifier
    for condition, row in condition_rule_instances(subject):
        if row.get("healing_only_from") and row["healing_only_from"] not in source:
            return condition
        denied = row.get("healing_denied")
        if denied is True or denied and sources.intersection(denied):
            return condition
    return None


def stored_healing_reductions(engine: Any, subject: ActorState, amount: int, *, consume: bool = True,
                              healer: Any = None, source: str = "",
                              source_tags: frozenset[str] = frozenset()) -> int:
    """Healing reductions on the creature (block_healing_reduction): none, halved, minus a number; a "next healing"
    one is spent. A condition that halves healing (Sickened) counts too, and one that takes its source's
    Proficiency Bonus off healing received (Smothered). consume=False queries stored
    penalties without spending them. ``healer``/``source`` name who heals, for a support offer's own value.

    ``source_tags`` is the recovery provenance of the healing row itself (``healing_source_tags``) so a prohibition
    that names its sources refuses only those; a caller that cannot state its source is refused only by an unscoped
    ``healing_denied`` rule."""
    if healing_denied(subject, source_tags, source=source):
        return 0
    if any(row.get("healing_halved") for row in condition_rules(subject)):
        amount //= 2
    for top in (row["healing_to"] for row in condition_rules(subject) if "healing_to" in row):  # no healing above "half" its maximum, or this many
        amount = min(amount, max(0, (subject.maximum_hp // 2 if top == "half" else top) - subject.current_hp))
    amount = max(0, amount - sum(int(row.get("healing_minus") or 0) for row in condition_rules(subject)))  # Rot, Centipede (combat/condition_text.py)
    # "reduces healing by twice your PB": that many times the Proficiency Bonus of whoever put it there, once for each of them
    taken: dict[str, int] = {}
    for condition, row in condition_rule_instances(subject):
        if row.get("healing_minus_source_pb"):
            taken[condition.source_actor_id] = max(row["healing_minus_source_pb"], taken.get(condition.source_actor_id, 0))
    amount = max(0, amount - sum(times * engine.state.actors[who].proficiency_bonus for who, times in taken.items()))
    if healer is not None and healer is not subject and amount > 0:
        from .path_numbers import less_healing
        amount = max(1, amount - less_healing(engine, subject, consume=consume))
    prevented = []
    for mid, modifier in list(subject.modifiers.items()):
        if modifier.target_field != "healing_reduction":
            continue
        once, _includes_temp_hp, kind = _healing_reduction_parts(modifier.value)
        before, amount = amount, _apply_healing_reduction_kind(amount, kind)
        if consume and amount < before:
            prevented.append((before - amount, modifier))
        if once and consume:
            del subject.modifiers[mid]
            engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=subject.entity_id,
                                 target_ids=(subject.entity_id,), payload={"modifier_id": mid, "reason": "CONSUMED"})
    for less, modifier in prevented:
        heal_prevented(engine, modifier, subject, less)
    return amount


def _next_temp_hp_reduction(engine: Any, subject: ActorState, amount: int) -> int:
    """A Temp HP grant: apply only the healing reductions whose printed scope includes Temp HP
    (the ``:temp_hp`` suffix ``block_healing_reduction`` stores), and spend the one-shot ones. The rest are healing-only;
    ``stored_healing_reductions`` owns those on the healing path."""
    for mid, modifier in list(subject.modifiers.items()):
        if modifier.target_field != "healing_reduction":
            continue
        once, includes_temp_hp, kind = _healing_reduction_parts(modifier.value)
        if not includes_temp_hp:
            continue
        amount = _apply_healing_reduction_kind(amount, kind)
        if not once:
            continue
        del subject.modifiers[mid]
        engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=subject.entity_id,
                             target_ids=(subject.entity_id,), payload={"modifier_id": mid, "reason": "CONSUMED"})
    return amount


def block_healing_reduction(ctx: Context, effect: dict[str, Any]) -> None:
    """A modifier checked when healing lands. ``amount`` is "none" (no Hit Points regained) or "half"; without one the
    healing drops by ``formula``. ``next`` limits it to the next healing, and ``includes_temp_hp`` lets a Temporary Hit
    Point grant meet (and spend) it as well. ``pending_gain`` cuts the recovery about to land; ``give_to`` transfers it to chosen recipients instead,
    with ``then`` for what else befalls them, or to whoever stands ``behind`` its subject on the healer's line (nobody: it is lost)."""
    if effect.get("pending_gain") and getattr(ctx.engine, "_pending_healing", None):
        from .typed_reactions import reduce_pending_healing

        pending = ctx.engine._pending_healing
        coming = pending["amount"]
        if recipients := effect.get("give_to"):
            from .extra_targets import _pick
            grant = {"type": "healing" if pending["kind"] == "hp" else "temp_hp", "flat": coming, "applies_to": "target"}
            if recipients.get("as_healing"):
                share = coming // 2 if effect["amount"] == "half" else coming
                grant.update(type="healing", flat=min(share, recipients["cap_cl"] * ctx.numbers["cl"]))
            if feet := recipients.get("behind"):  # it goes on through the one it was meant for
                from .extra_targets import next_behind
                healer = ctx.engine.state.actors.get(pending["healer"])
                after = next_behind(ctx, healer, ctx.target, feet) if healer not in (None, ctx.target) else None
                if after is not None:
                    run_effects(ctx.on_hit_context(after), [grant])
            elif not _pick(ctx, {**recipients, "effects": [grant, *(recipients.get("then") or [])]}):
                return
        reduce_pending_healing(ctx.engine, ctx.actor, ctx.source, ctx.action.display_name, ctx.target,
                               coming if effect.get("amount") == "none" else coming - coming // 2 if effect.get("amount") == "half" else
                               _roll(ctx, ctx.dice(_effect_dice(ctx, effect), formula=effect.get("formula")), "HEALING_REDUCTION"))
        return
    expires = effect_expiry(ctx, effect, ctx.target, fallback="UNTIL_REMOVED") if effect.get("next") else None
    applied = {**effect, **({"expires_on": expires} if expires else {}), "applies_to": effect.get("applies_to") or "target"}
    for subject in effect_subjects(ctx, applied, harmful=True):
        value = effect.get("amount")
        if str(value).startswith("plus:"):  # "the next healing adds +PB": a number or a formula
            value = f"plus:{ctx.formula(str(value)[5:])}"
        if not value:
            reduction = ctx.formula(effect.get("formula"))
            if not reduction:
                continue
            value = f"minus:{reduction}"
        value = f"{'next:' if effect.get('next') else ''}{value}{':temp_hp' if effect.get('includes_temp_hp') else ''}"
        _modifier(replace(ctx, targets=[subject], target=subject), {**applied, "applies_to": "target"},
                  "healing_reduction", value, harmful=True, fallback="START_OF_SOURCE_NEXT_TURN")


def application_identity(ctx: Context) -> str:
    """The identity of one activation's owned modifier rows: the enclosing intent plus its applier.

    One activation's rows share this identity and are added together, which is what
    lets a single use of an ability apply several Speed rows that combine. Two
    activations that merely share a table intent must not: a delivery can dispatch
    for more than one owner inside one intent (each arriving area runs its own save
    under the movement intent that brought the creature in), so the intent alone
    would merge independently owned applications into one and hand the creature a
    penalty neither owner earned on its own.

    The applier is part of the identity rather than a separate grouping key so the
    name survives persistence: the row is stored once, and both this identity and
    its owner are restored by a cold reload.
    """
    applier = getattr(getattr(ctx, "actor", None), "entity_id", None) or "no-applier"
    intent = getattr(getattr(ctx, "intent", None), "intent_id", None) or "no-intent"
    return f"{intent}@{applier}"


def _modifier(ctx: Context, effect: dict[str, Any], field_name: str, value: Any, *, harmful: bool = False, fallback: Any = _ACTION) -> None:
    """Apply a modifier, independently declaring ownership and refresh scope.

    source_owned retains the applier for expiry. Refresh scope is independent of
    the expiry anchor and defaults to applier for source-owned rows, any otherwise.
    """
    for subject in effect_subjects(ctx, effect, harmful=harmful):
        if effect.get("no_disengage") and value > 0 and subject.turn_flags.get("disengaged"):
            continue
        speed = ctx.engine._effective_speed(subject) if field_name == "speed_ft" else 0
        if harmful and (field_name == "speed_halved" or (field_name == "speed_ft" and value < 0)) and effect.get("becomes") != 0:
            from . import motion

            if motion.floors_speed(ctx.engine, subject):  # Juggernaut: ordinary effects cannot cut its Speed (a Speed of 0 still works)
                ctx.rider(f"{subject.display_name}: Speed is not reduced (its Speed cannot drop below normal from ordinary effects).")
                continue
        # Using the same ability again refreshes its bonus rather than stacking it
        # (Domain Armament's +2 AC stacked every turn, 18 -> 42 AC, and fights ran out the round limit).
        # Effects of one activation still combine (the first one clears the previous use's modifiers).
        mode = effect.get("movement_mode") if field_name in {"speed_ft", "speed_halved"} else None
        owned_slow = field_name == "speed_ft" and isinstance(value, int) and value < 0
        owner = (ctx.actor.entity_id if (effect.get("source_owned") or owned_slow)
                 else str(ctx.engine.state.current_actor_id or ctx.actor.entity_id))
        applier = ctx.actor.entity_id
        refresh_scope = effect.get("refresh_scope", "applier" if effect.get("source_owned") else "any")
        key = ("refreshed", ctx.source, subject.entity_id, field_name, mode, refresh_scope, applier)
        if not ctx.damage_cache.get(key):
            ctx.damage_cache[key] = True
            for mid, modifier in list(subject.modifiers.items()):
                if modifier.source_definition_id == ctx.source and modifier.target_field == field_name and modifier.operation == "ADD" \
                        and modifier.movement_mode == mode \
                        and (refresh_scope == "any" or
                             (modifier.application_id.rpartition("@")[2] if modifier.application_id
                              else modifier.source_actor_id) == applier) \
                        and (field_name == 'healing_reduction' or effect.get("only_one")  # "you may maintain one at a time"
                             or isinstance(modifier.value, int) or modifier.value == value):
                    del subject.modifiers[mid]
                    ctx.engine._append_event("MODIFIER_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(subject.entity_id,),
                                             payload={"modifier_id": mid, "reason": "REFRESHED"})
        # A negative Speed row is one independently owned application. Several
        # owners can resolve inside one shared table intent (each arriving area
        # dispatches its own save under the movement intent that brought the
        # creature in, combat/zones.py), so the intent alone does not say who
        # applied a row: two owners' slows would share one identity and be
        # added as a single activation. Naming the applier keeps independently
        # owned activations distinct while one activation's own rows still
        # share an identity and combine (motion.speed_adjustment).
        # The identity is persisted, so it must be stable across a reload.
        ctx.engine._add_modifier(subject, ctx.source, field_name, "ADD", value,
                                 "NEXT_ATTACK" if effect.get("shared_next_attack") else "ALWAYS",
                                 expires_on=effect_expiry(ctx, effect, subject, fallback=fallback,
                                     modifier_source_actor_id=owner),
                                 application_id=application_identity(ctx),
                                 **({"movement_mode": mode} if mode is not None else {}),
                                 # An owned Speed row is filed under the actor that applied it, not
                                 # whoever the engine thinks is acting: an off-turn delivery (an
                                 # area resolving inside another creature's turn) must keep its own
                                 # owner, so its nonstacking grouping and its source-anchored expiry
                                 # stay independent. effect_expiry resolves START_OF_SOURCE_NEXT_TURN
                                 # against that same applier (modifier_source_actor_id above), so
                                 # stored ownership matches what the row states.
                                 source_actor_id=owner)
        if field_name == "speed_ft":  # on its own turn it can walk the feet gained, or loses them, at once
            from .movement_budget import speed_changed

            speed_changed(ctx.engine, subject, ctx.engine._effective_speed(subject) - speed, ctx.source)
        if harmful and field_name in ("speed_ft", "speed_halved"):
            from .typed_reactions import on_event

            on_event(ctx.engine, {"kind": "condition_gained", "actor": ctx.actor, "subject": subject, "condition": "speed_reduced", "source_id": ctx.source})


_AC_AGAINST = re.compile(r"\bAC\b[^.;]*?\bagainst\b[^.;]*", re.I)


def ac_field(effect: dict[str, Any]) -> str:
    """Which AC an ``ac_bonus`` raises: "+2 AC against ranged attack rolls" (Domain Armament's Guard Mode) is no
    armour against a sword.  combat/typed_reactions.py's on_attack_hit counts the
    qualified fields; the sealed engine sums plain ``armor_class`` only."""
    match = _AC_AGAINST.search(str(effect.get("evidence") or ""))
    qualifier = f"{effect.get('on') or ''} {match.group(0) if match else ''}".lower()
    ranged, melee = bool(re.search(r"\branged\b", qualifier)), bool(re.search(r"\bmelee\b", qualifier))
    if re.search(r"\bweapon attacks\b", qualifier):
        return "armor_class_vs_weapons"
    return "armor_class_vs_ranged" if ranged and not melee else "armor_class_vs_melee" if melee and not ranged else "armor_class"


def block_ac_bonus(ctx: Context, effect: dict[str, Any]) -> None:
    from .typed_reactions import reaction_defense_amount
    from .carry import floating
    value = int(effect.get("floats") and floating(ctx, effect["floats"]).get("ac")  # a real Shield released as the Armament gives its own bonus
                or effect.get("amount") or effect_flat(effect, ctx.numbers) + ctx.formula(effect.get("formula")))
    effect = {**effect, "amount": reaction_defense_amount(ctx.engine, ctx.actor, {"feature_id": ctx.source}, value), "flat": 0}
    if effect.get("duration") == "triggering_attack":
        from .attack_provenance import grant
        spec = ctx.typed.get("triggering_attack_spec")
        if spec is None:  # a technique forged from such an answer answers nothing itself: it guards against the next attack
            from .penalty_instances import next_attack_ac_apply
            next_attack_ac_apply(ctx, {"applies_to": effect.get("applies_to"), "amount": effect["amount"],
                                       "duration": "until_start_of_your_next_turn", "expires_on": "START_OF_SOURCE_NEXT_TURN"})
            return
        if spec.get("ignores_ac_reactions"):  # the attack says so itself
            return
        for subject in effect_subjects(ctx, effect, harmful=False):
            grant(spec, subject, ctx.source, int(effect.get("amount") or effect.get("flat") or 0))
        return
    if effect.get("minimum_ac"):  # "+2 AC (minimum AC 13 + key mod)"
        from .gate2_engine import ac_now
        effect["amount"] = max(int(effect["amount"]), int(ctx.formula(effect["minimum_ac"])) - ac_now(ctx.engine, ctx.actor))
    if effect.get("lowest_ac"):  # lowers nobody's AC below this
        from .gate2_engine import ac_now
        effect["amount"] = max(int(effect["amount"]), min(0, int(effect["lowest_ac"]) - ac_now(ctx.engine, ctx.target)))
        if not effect["amount"]:
            return
    _modifier(ctx, effect, ac_field(effect), int(effect.get("amount") or effect.get("flat") or 0))


def block_attack_modifier(ctx: Context, effect: dict[str, Any]) -> None:
    """A penalty on the attack roll being answered, taken from a choice or a failed save inside the reaction."""
    spec = ctx.typed.get("triggering_attack_spec")
    if spec is None or effect.get("applies_to") != "attacker":
        return
    penalty = ctx.dice(_effect_dice(ctx, effect), flat=effect_flat(effect, ctx.numbers), formula=effect.get("formula"))
    spec["attack_bonus"] = int(spec.get("attack_bonus") or 0) - _roll(ctx, penalty, "ATTACK_PENALTY", preserve_sign=True)


def _speed_becomes(ctx: Context, effect: dict[str, Any], goal: int) -> None:
    """"Its Speed becomes 10 feet" (Gravity Domain's failed save): a set, not an add -- typed as ``flat: 10`` it sped every
    enemy up.  The engine reads only ADD ``speed_ft`` modifiers (gate2_engine._effective_speed), so
    the modifier is the gap between the goal and the Speed the creature would otherwise have.  That is worked out from its
    unconditioned Speed (a grapple or a Speed-zero condition that zeroes it now must not turn the set into a boost once it
    ends) and leaves out this ability's own earlier use, which ``_modifier`` is about to replace, not stack."""
    from .motion import speed_adjustment

    for subject in effect_subjects(ctx, effect, harmful=True):
        refreshing = not ctx.damage_cache.get(("refreshed", subject.entity_id, "speed_ft"))  # the first Speed effect of this use
        # Share motion.speed_adjustment's nonstacking/application arithmetic
        # so set-Speed conversions agree with the effective Speed the
        # creature has now. Refreshing this source excludes all of its old
        # rows, then replaces them with the gap to the requested goal.
        current = subject.speed_ft + speed_adjustment(ctx.engine, subject,
                                                    replacing_source=ctx.source if refreshing else None)
        # Keep an explicit self benefit explicit. Recasting it as a target
        # effect would let a self-centered area's harmful-recipient filter
        # exclude its user (e.g. a historical speed row beside a presence aura).
        applies = "self" if effect.get("applies_to") == "self" else "target"
        before = ctx.engine._effective_speed(subject)
        if effect.get("raises") and current >= goal:
            continue  # it is as fast already
        _modifier(replace(ctx, target=subject), {**effect, "applies_to": applies}, "speed_ft", goal - current, harmful=True)
        lost = before - ctx.engine._effective_speed(subject)
        if lost > 0 and ctx.engine.state.current_actor_id == subject.entity_id:  # a move under way is cut short with it
            block_remaining_movement(replace(ctx, target=subject), {"applies_to": "target", "flat": -lost})


def block_speed(ctx: Context, effect: dict[str, Any]) -> None:
    if effect.get("after_attack"):
        current_strike(ctx.engine)["scratch"].setdefault("after_attack", []).append(lambda: _apply_speed(ctx, effect))
    else:
        _apply_speed(ctx, effect)


def _apply_speed(ctx: Context, effect: dict[str, Any]) -> None:
    from .movement_speeds import MODES
    if save := effect.get("repeat_save"):  # it ends with a condition that carries the save
        from .save_context import group
        own = {key: value for key, value in effect.items() if key != "repeat_save"}
        name = ctx.action.display_name
        group(ctx, {"name": name, "duration": effect["duration"], "effects": [own, {
            "type": "condition", "condition": "slowed", "applies_to": effect.get("applies_to"), "duration": effect["duration"],
            "condition_data": {"label": f"{name}: lower Speed"}, "repeat_save": save}]})
        return
    mode = effect.get("movement_mode")
    if mode == "choose":
        selected = effect.get("selected_options")
        if selected == []:
            return  # the save recipient has no movement mode to reduce
        if not isinstance(selected, list) or len(selected) != 1:
            raise ValueError("A chosen Speed mode requires a bound pre-save choice")
        mode = selected[0]
    if mode is not None and mode not in MODES:
        raise ValueError("A Speed modifier requires a native movement mode")
    effect = {**effect, "movement_mode": mode}
    if effect.get("doubled"):  # as much more as each of them has now
        for who in effect_subjects(ctx, effect, harmful=False):
            _modifier(replace(ctx, target=who), {**effect, "applies_to": "target"}, "speed_ft", ctx.engine._effective_speed(who))
        return
    amount = effect.get("amount") if effect.get("amount") is not None else \
        ctx.formula(effect["formula"]) if effect.get("formula") not in (None, "none") else effect_flat(effect, ctx.numbers)
    if effect.get("most") is not None:
        amount = min(amount, effect["most"])
    if effect.get("halved") and any(ctx.engine._effective_speed(who) < 2 * effect.get("at_least", 0) for who in effect_subjects(ctx, effect, harmful=True)):
        amount = -effect["at_least"]  # "halved or reduced by 15 feet, whichever is greater"
    elif effect.get("halved"):
        _modifier(ctx, effect, "speed_halved", 1, harmful=True)
        return
    if effect.get("becomes") is not None:  # "Its Speed becomes 10 feet"
        if mode is not None:
            raise ValueError("Mode-specific Speed modifiers support flat changes or halving")
        _speed_becomes(ctx, effect, int(effect["becomes"]))
        return
    if effect.get("stack_to"):  # "... stack to a maximum reduction of 15 feet": one running total for this item property
        _stacked_slow(ctx, effect, int(amount))
        return
    _modifier(ctx, effect, "speed_ft", int(amount or 0), harmful=int(amount or 0) < 0)


def _stacked_slow(ctx: Context, effect: dict[str, Any], amount: int) -> None:
    held_source, ctx.effect_source = ctx.effect_source, effect["item_property"]
    try:
        for subject in effect_subjects(ctx, effect, harmful=True):
            total = amount
            for mid, held in list(subject.modifiers.items()):
                if held.source_definition_id == ctx.source and held.target_field == "speed_ft":
                    total += held.value
                    del subject.modifiers[mid]
                    ctx.engine._append_event("MODIFIER_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(subject.entity_id,),
                                             payload={"modifier_id": mid, "reason": "REFRESHED"})
            _modifier(ctx, {**effect, "applies_to": "target"}, "speed_ft", max(-int(effect["stack_to"]), total), harmful=True)
    finally:
        ctx.effect_source = held_source


def block_add_support(ctx: Context, effect: dict[str, Any]) -> None:
    """More healing, Temporary HP or damage reduction than was about to land (typed_reactions.support_added)."""
    ctx.engine._support_added += _roll(ctx, ctx.dice(_effect_dice(ctx, effect), formula=effect.get("formula")), "SUPPORT")


def block_cost_reduction(ctx: Context, effect: dict[str, Any]) -> None:
    """A temporary cost reduction (combat/cost_reductions.py): one listed resource costs less.

    Typed row shape: ``{"type": "cost_reduction", "resource": "resource:core.qi",
    "amount": 1, "duration": "until_start_of_next_turn"}``. The reduction is an
    ordinary modifier on its owner, so it expires and is suppressed like any other
    temporary benefit, and the cost quote (``technique_costs.effective``) reads it.
    Absent or nonpositive amounts do nothing; a printed "to a minimum of 1" floor is
    the ability's own row arithmetic, not this block's.
    """
    from .cost_reductions import field as cost_field

    resource, amount = str(effect.get("resource") or ""), effect.get("amount")
    amount = amount if amount is not None else effect.get("flat")
    if not resource or type(amount) is not int or amount <= 0:
        return
    _modifier(ctx, effect, cost_field(resource), amount)


def block_resistance(ctx: Context, effect: dict[str, Any]) -> None:
    if effect.get("duration") == "triggering_attack":
        from .attack_provenance import grant_resistance
        spec = ctx.typed.get("triggering_attack_spec")
        if spec is None:  # an answer to the damage itself: the hit this protects from deals none (typed_reactions reads it)
            ctx.typed["damage_undone"] = True
            return
        for subject in effect_subjects(ctx, effect, harmful=False):
            grant_resistance(spec, subject, ctx.source, effect.get("damage_types") or ())
        return
    if effect.get("types_from"):
        effect = {**effect, "damage_types": types_from(ctx, effect)}
    field_name = "damage_immunity" if effect.get("type") == "immunity" else "damage_resistance"
    for kind in effect.get("damage_types") or []:
        _modifier(ctx, effect, field_name, str(kind).upper())
    if effect.get("type") == "immunity":
        for name in effect.get("conditions") or []:
            _modifier(ctx, effect, "condition_immunity", str(name).lower())


def block_cleave(ctx: Context, effect: dict[str, Any]) -> None:
    """2024 Cleave: after a melee hit, one attack against a second creature within 5 feet of the first and within
    reach; its damage adds no ability modifier unless negative. Once per turn."""
    first = ctx.target
    if first is None or ctx.actor.turn_flags.get("typed_once_turn:cleave"):
        return
    reach = int(ctx.action.range_ft or 5)
    others = [actor for actor in ctx.engine.state.actors.values() if actor.active and opposed(actor, ctx.actor)
              and actor.entity_id != first.entity_id and ctx.engine._distance_actor_to_actor(first, actor) <= 5
              and ctx.engine._distance_actor_to_actor(ctx.actor, actor) <= reach]
    if not others:
        return
    ordered = sorted(others, key=lambda actor: (actor.current_hp, actor.entity_id))
    from .turn_uses import choose_cleave_target

    picked = choose_cleave_target(ctx, effect, ordered, ordered[0].entity_id)  # the owner is asked; "" declines
    second_id = str(picked) if picked is not None else ordered[0].entity_id
    if not second_id:
        return  # declined: the once-per-turn use stays available for a later hit this turn
    if second_id not in {actor.entity_id for actor in ordered}:
        raise ValueError("optional follow-up target is not eligible")
    ctx.actor.turn_flags["typed_once_turn:cleave"] = True
    second = ctx.engine.state.actors[second_id]
    weapon = ctx.typed.get("weapon") or {}
    base = DiceSpec(**weapon["damage"]) if weapon.get("damage") else DiceSpec(count=1, sides=4, modifier=0)
    dice = DiceSpec(count=base.count, sides=base.sides, modifier=base.modifier - max(0, int(effect.get("ability_mod") or 0)))
    damage_type = choose_damage_type(ctx, damage_choices({}, weapon), [second])
    spec = {"attack_bonus": int(ctx.numbers.get("attack_bonus") or 0), "range_ft": None, "damage": dice, "damage_type": damage_type, "parameters": {}}
    was_active = second.active
    hp_before = second.current_hp
    previous = getattr(ctx.engine, "_typed_pending_damage_type", None)
    ctx.engine._typed_pending_damage_type = damage_type
    first_event = len(ctx.engine.events)
    from .attack_provenance import resolving_defenses
    try:
        with resolving_defenses(ctx.engine, spec):  # what the second creature holds against this attack ends with it
            hit = ctx.engine._resolve_attack_spec(ctx.actor, second, spec, ctx.intent, source_definition_id=ctx.source, attack_index=99)
    finally:
        ctx.engine._typed_pending_damage_type = previous
    for event in ctx.engine.events[first_event:]:
        if (event.event_type == "ATTACK_ROLLED" and event.actor_id == ctx.actor.entity_id
                and event.source_definition_id == ctx.source and event.target_ids == (second.entity_id,)):
            event.payload["attack_label"] = "Cleave follow-up"
    _use_vex(ctx.engine, ctx.actor, second)
    _after_own_blow(ctx, second, was_active=was_active, hit=bool(hit), ranged=False, hp_before=hp_before)


def _enemy_adjacent_to_ranged(ctx: Context) -> bool:
    return ranged_attack_crowded(ctx)


def ranged_attack_crowded(ctx: Context) -> bool:
    """Pure nearby-hostile rule shared by strike resolution and target previews.

    A ranged attack has Disadvantage while a nearby hostile can see the attacker
    and is not Incapacitated (the existing 2024 rule). What an area shoots is not shot by its owner.
    """
    if ctx.damage_cache.get("_delayed_zone") is not None:
        return False
    from .typed_reactions import _source_attack_kinds

    from .attack_delivery import is_ranged

    distance = None if ctx.target is None else ctx.engine._distance_actor_to_actor(ctx.actor, ctx.target)
    if not any(is_ranged(kind, ctx.typed.get("range_ft"), ctx.typed.get("weapon"), distance) for kind in _source_attack_kinds(ctx.typed)):
        return False
    if any("DISADVANTAGE:close" in (row.get("remove") or ()) for row in ctx.engine.typed_passive_rows.get(ctx.actor.entity_id, ())):
        return False
    from .target_knowledge import can_see

    return any(other.active and opposed(other, ctx.actor)
               and ctx.engine._distance_actor_to_actor(ctx.actor, other) <= 5
               and can_see(ctx.engine, other, ctx.actor)
               and not any(row.get("no_actions") for row in condition_rules(other))
               for other in ctx.engine.state.actors.values())


def _use_vex(engine: Any, actor: ActorState, target: ActorState) -> None:
    """Spend target-specific next-roll modes at the existing typed result phase."""
    from .attack_modes import consume_targeted_next_attack

    consume_targeted_next_attack(engine, actor, target)


def block_vex(ctx: Context, effect: dict[str, Any]) -> None:
    """2024 Vex: Advantage on your next attack roll against that creature before the end of your next turn."""
    if ctx.target is None:
        return
    _use_vex(ctx.engine, ctx.actor, ctx.target)  # a fresh Vex replaces an unspent one
    ctx.engine._add_modifier(ctx.actor, ctx.source, "attack_mode_vs", "SET", f"ADVANTAGE:{ctx.target.entity_id}", "NEXT_ATTACK",
                             expires_on=f"END_OF_SOURCE_TURN_AT:{int(ctx.actor.turns_started) + 1}")


def resolve_disarm_weapon(engine: Any, attacker: ActorState, subject: ActorState) -> tuple[str | None, str | None]:
    """Shared Disarm target for execution and equipment-protection providers.

    Return (attacker condition instance, weapon action). A weapon taken from the
    attacker has priority over the subject's own best weapon. The instance is
    None for the latter; the weapon is None when nothing can be knocked away.
    This is read-only so pre-effect protection uses the same selection as execution.
    """
    for iid, condition in attacker.conditions.items():
        if condition.data.get("held_by") == subject.entity_id and not condition.data.get("stuck_in"):
            return iid, condition.data.get("disables_action")
    return None, _best_weapon_action(engine, subject)


def _best_weapon_action(engine: Any, actor: ActorState) -> str | None:
    """The weapon a Disarm knocks away: the creature's hardest-hitting weapon attack still in hand."""
    dropped = {c.data.get("disables_action") for c in actor.conditions.values()}
    options = [(int((engine.action_catalog[action_id].parameters or {}).get("expected_damage") or 0), action_id)
               for action_id in actor.action_ids if ".weapon." in action_id and "#" not in action_id
               and not action_id.endswith(".pickup") and action_id in engine.action_catalog and action_id not in dropped
               and not (engine.action_catalog[action_id].parameters or {}).get("requires_held_weapon")]  # its own weapons only
    return max(options)[1] if options else None


def _restore_recovered_grip(ctx: Context, weapon: str | None) -> None:
    """A thrown weapon comes back into the hand that picks it up.

    Only a weapon already recorded as stowed in actor.equipment_readiness is
    restored: legacy catalogs without managed readiness stay inert, and
    Draw/Stow remains the only way to move a carried spare.
    """
    from .carry import set_weapon_readiness
    from .carry import supports_grips

    if not weapon or not supports_grips(ctx.engine, ctx.actor):
        return
    if ctx.actor.equipment_readiness.get(str(weapon)) != 0:
        return  # no stowed grip to restore: drawn, or never managed
    set_weapon_readiness(ctx.engine, ctx.actor, str(weapon), True,
                         source=ctx.source, source_actor_id=ctx.actor.entity_id)


def block_recover_weapon(ctx: Context, effect: dict[str, Any]) -> None:
    from . import carry
    from .item_uses import weapon_destroyed
    if effect.get("within_ft"):  # every weapon of its own ("with": of these words) that lies this close to it
        from .event_filters import suits
        reach = min(effect["within_ft"], carry.calls_within_ft(ctx.actor))
        here = ctx.actor.position
        for held in list(ctx.actor.conditions.values()):
            spot = held.data.get("dropped_at")
            if spot and held.data.get("disables_action") and max(abs(spot["x"] - here.x), abs(spot["y"] - here.y)) * ctx.engine.grid.square_size_ft <= reach \
                    and (not effect.get("with") or suits(ctx.engine.action_catalog[held.data["disables_action"]].parameters["typed"], set(effect["with"]))):
                block_recover_weapon(ctx, {"weapon": held.data["disables_action"]})
        return
    if weapon_destroyed(ctx.engine, ctx.actor, str(effect.get("weapon") or "")):
        return  # Recovery moves existing equipment; it cannot recreate an item.
    for iid, condition in list(ctx.actor.conditions.items()):
        if condition.data.get("disables_action") == effect.get("weapon"):
            del ctx.actor.conditions[iid]
            ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                                     payload={"condition_id": condition.condition_id, "instance_id": iid})
    _restore_recovered_grip(ctx, effect.get("weapon"))
    _reweigh(ctx)


def _reweigh(ctx: Context) -> None:
    """Every Factory fighter's load after a weapon or item changes hands (combat/carry.py)."""
    from . import carry

    for actor in ctx.engine.state.actors.values():
        if actor.entity_id in getattr(ctx.engine, "typed_actor_ids", set()):
            carry.refresh(ctx.engine, actor, ctx.source)


def block_drop_item(ctx: Context, effect: dict[str, Any]) -> None:
    """Drop something it carries (free, 2024): it lies at its feet until picked up; a weapon can't attack meanwhile.
    A row naming no item makes its subject let go of one thing it holds, the user's pick, or of everything ("all")."""
    from . import carry

    if "item" not in effect:
        for subject in effect_subjects(ctx, effect, harmful=True):
            held = {row["object"]: row for row in carry.held_possessions(ctx.engine, subject) if carry.can_drop_held_object(ctx.engine, subject, row)}
            if len(held) > 1 and not effect.get("all"):
                from .needle import CHOICE, ask, checkpoint_id

                picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "drop_item", ctx.source, subject.entity_id), ctx.actor, CHOICE + "drop_item", list(held),
                             labels={key: str(row.get("name")) for key, row in held.items()}, prompt=f"{ctx.action.display_name}: choose what {subject.display_name} drops.")
                held = {key: held[key] for key in picked[:1]}
            for row in held.values():
                carry.drop_held_object(ctx.engine, subject, row, source=ctx.source, by=ctx.actor)
        return

    key = str(effect.get("item") or "")
    item = carry.item_of(carry.carrying_of(ctx.engine, ctx.actor.entity_id), key=key)
    if item is None or not carry.can_drop(ctx.engine, ctx.actor, key):
        return
    carry.lay_down(ctx.engine, ctx.actor, item, ctx.source)
    _reweigh(ctx)


def block_pickup_item(ctx: Context, effect: dict[str, Any]) -> None:
    from . import carry

    key = str(effect.get("item") or "")
    iid = carry.dropped(ctx.actor, key)
    if iid is None or not carry.can_pick_up(ctx.engine, ctx.actor, key):
        return
    item = carry.item_of(carry.carrying_of(ctx.engine, ctx.actor.entity_id), key=key)
    if item is None:
        return
    carry.clear_owned_item_location(ctx.engine, ctx.actor, key, ctx.source)
    condition = ctx.actor.conditions.pop(iid)
    ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                             payload={"condition_id": condition.condition_id, "instance_id": iid})
    if item.get("worn"):
        # Recovery returns a loose item to the inventory; it does not put it back on.
        ctx.engine._apply_condition(ctx.actor, "condition:typed.held_object", ctx.source, ctx.actor.entity_id,
                                    expires_on="UNTIL_REMOVED", unavoidable=True, data={
                                        **{field: condition.data[field] for field in ("owner", "object_id") if field in condition.data},
                                        "item_key": key, "item_name": item["name"], "held_by": ctx.actor.entity_id,
                                        "object_location": "carried", "label": item["name"] + " carried",
                                    })
    _restore_recovered_grip(ctx, item.get("weapon_action"))
    if item.get("weapon_action"):
        from .item_charges import picked_up
        picked_up(ctx, item["weapon_action"])
    _reweigh(ctx)


def block_shape_zone(ctx: Context, effect: dict[str, Any]) -> None:
    """Choose the talents its next areas of one kind carry ("Shape Darkness: Pure Darkness + Numbing Darkness"):
    a free choice that stays until changed (combat/zones.py _shaped)."""
    from . import zones

    family = str(effect.get("zone") or "")
    for iid, condition in list(ctx.actor.conditions.items()):
        if condition.condition_id == zones.SHAPING and (condition.data or {}).get("zone") == family:
            del ctx.actor.conditions[iid]
            ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                                     payload={"condition_id": condition.condition_id, "instance_id": iid})
    ctx.engine._apply_condition(ctx.actor, zones.SHAPING, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                                data={"zone": family, "zone_name": effect.get("zone_name"), "talents": list(effect.get("talents") or []),
                                      "label": effect.get("label")})


def block_toggle_augment(ctx: Context, effect: dict[str, Any]) -> None:
    from . import loadout

    loadout.toggle(ctx.engine, ctx.actor, str(effect.get("family") or ""), effect.get("augment"), ctx.source)


def _ordinary(ctx: Context, effect: dict[str, Any]) -> dict[str, Any]:
    """A Hide or Search an ability grants is the creature's ordinary one: its bonus, its mode, where it may Hide."""
    return {**next(action.parameters["typed"]["effects"][0] for action in ctx.engine.action_catalog.values()
                   if action.owner_id == ctx.actor.entity_id and (action.parameters or {}).get("stealth") == effect["type"]
                   and action.parameters.get("basic")), **effect}


def block_hide(ctx: Context, effect: dict[str, Any]) -> None:
    from . import stealth

    if effect.get("applies_to") == "ally":  # "one ally takes the Hide action"
        ctx = replace(ctx, actor=ctx.target)
    if effect.get("spends") == "bonus_action":
        from .save_context import pick
        if not ctx.actor.bonus_action_available or not stealth.can_hide(ctx.engine, ctx.actor, effect.get("inside")):
            return
        if not pick(ctx.engine, ctx.actor, "hide", ctx.action.display_name, ["Hide as a Bonus Action"], subject=ctx.actor):
            return
        ctx.actor.bonus_action_available = False
    effect = _ordinary(ctx, effect)
    stealth.hide(ctx.engine, ctx.actor, int(effect["bonus"]), ctx.source, str(effect.get("mode") or "NORMAL"), effect.get("inside"))


def block_search(ctx: Context, effect: dict[str, Any]) -> None:
    from . import stealth

    stealth.search(ctx.engine, ctx.actor, int(_ordinary(ctx, effect)["bonus"]), ctx.source)


def _reapply_weapon_state(ctx: Context, owner: ActorState, iid: str, data: dict[str, Any]) -> None:
    """A dropped/taken weapon's state lives in the owner's Disarmed condition; a change removes and re-applies it, so
    the change is in the event log (a saved fight reloads by replaying events, and in-place edits would not replay)."""
    condition = owner.conditions.pop(iid)
    ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(owner.entity_id,),
                             payload={"condition_id": condition.condition_id, "instance_id": iid})
    ctx.engine._apply_condition(owner, condition.condition_id, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED", data=data)


def block_grab_improvised(ctx: Context, effect: dict[str, Any]) -> None:
    """A stick, a table leg, a brass vase: held until thrown (the turn's free object interaction)."""
    if not effect.get("free"):
        from .object_interaction import claim
        claim(ctx.engine, ctx.actor, ctx.source)
    ctx.engine._apply_condition(ctx.actor, CONDITION_PREFIX + "improvised", ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED")


def block_take_weapon(ctx: Context, effect: dict[str, Any]) -> None:
    """Pick up another creature's dropped weapon within 5 ft (2024: an unattended object). Its owner has lost it until
    it disarms the taker, who can fight with it meanwhile."""
    if effect.get("kick_ft"):  # knocked on over the ground instead
        from .object_placement import kick_weapon
        return kick_weapon(ctx, effect)
    for owner, iid in ctx.engine._dropped_weapons_near(ctx.actor)[:1]:
        data = {key: value for key, value in owner.conditions[iid].data.items() if key != "dropped_at"}
        _reapply_weapon_state(ctx, owner, iid, {**data, "held_by": ctx.actor.entity_id})
        from .item_charges import picked_up
        picked_up(ctx, data["disables_action"])
    _reweigh(ctx)


def block_release_grapple(ctx: Context, effect: dict[str, Any]) -> None:
    """A grappler may let go whenever it likes (2024), e.g. to move without dragging; another creature lets go when it is made to."""
    holders = [ctx.actor.entity_id] if effect.get("applies_to") in (None, "self") else [one.entity_id for one in effect_subjects(ctx, effect, harmful=True)]
    for other in ctx.engine.state.actors.values():
        for iid, condition in list(other.conditions.items()):
            if condition.condition_id in (CONDITION_PREFIX + "grappled", CONDITION_PREFIX + "pinned") and condition.source_actor_id in holders:
                del other.conditions[iid]
                ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(other.entity_id,),
                                         payload={"condition_id": condition.condition_id, "instance_id": iid})


def block_escape_grapple(ctx: Context, effect: dict[str, Any]) -> None:
    """2024: a Grappled creature uses its Action for Athletics or Acrobatics against the escape DC."""
    held = lambda name: [(iid, condition) for iid, condition in ctx.actor.conditions.items() if condition.condition_id == CONDITION_PREFIX + name]  # noqa: E731
    from .posture import escape_stage
    grips = escape_stage(held("pinned") + held("grappled"))
    if not grips:
        return
    dc = max(int(condition.data.get("escape_dc") or 10) for _, condition in grips)

    if any(condition.data.get("escape_save") for _, condition in grips):
        # A grip whose rules say "may use its Action to repeat the saving throw" (the Living Painting Serpent's Coiling Stroke).
        ability = str(next(condition.data["escape_save"] for _, condition in grips if condition.data.get("escape_save"))).upper()
        from .ability_checks import resolve_escape_save
        if resolve_escape_save(ctx.engine, ctx.actor, ability, dc, ctx.source,
                               [condition for _, condition in grips]):
            for iid, condition in grips:
                del ctx.actor.conditions[iid]
                ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                                         payload={"condition_id": condition.condition_id, "instance_id": iid})
            _escaped(ctx, [condition for _, condition in grips], ability, "save")
        return
    from .ability_checks import resolve_escape_check

    from .tempers import active
    dc += int("Clingy" in active(ctx.actor)) + int(any("Clingy" in active(ctx.engine.state.actors[c.source_actor_id]) for _, c in grips))
    if resolve_escape_check(ctx, effect, dc, [condition for _, condition in grips],
                            ("grappled", "restrained") if held("pinned") else ("grappled",)):
        for iid, condition in grips:
            del ctx.actor.conditions[iid]
            ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                                     payload={"condition_id": condition.condition_id, "instance_id": iid})
        _escaped(ctx, [condition for _, condition in grips], "STR", "check")  # Athletics or Acrobatics: physical


def _escaped(ctx: Context, grips: list[Any], ability: str, way: str) -> None:
    """Report the escape to the shared "a hold was escaped" seam (combat/posture.py; inert without a listener)."""
    from .posture import escaped, how_for

    escaped(ctx.engine, ctx.actor, grips, how_for(ability, ctx.actor), by=ctx.actor, source=ctx.source, way=way)


def _pair_turn(ctx: Context, target_id: str, hit: bool) -> None:
    """Dual Wielding Pair/Rhythm talents: what this turn's Lead and Answering Weapon attacks leave for
    Synchronous Accuracy, Following Strike and Tandem Offensive -- whether a Lead attack missed or hit, who the Paired
    Strike went at, and the Lead's numeric bonus."""
    role, flags = ctx.typed.get("pair_role"), ctx.actor.turn_flags
    if role == "lead":
        flags["pair:lead_hit" if hit else "pair:lead_missed"] = True
        if hit and ctx.typed.get("tandem") and ctx.actor.resources.get("resource:core.martial_focus", 0) >= 1:
            flags["pair:tandem_magic"] = max(int(flags.get("pair:tandem_magic") or 0), int(ctx.typed.get("magic_bonus") or 0))
    elif role == "answer":
        flags["pair:paired_target"] = target_id


def _tandem_bonus(ctx: Context) -> int:
    """Tandem Offensive: the Answering Weapon uses the higher of the two numeric bonuses (only the number)."""
    if ctx.typed.get("pair_role") != "answer":
        return 0
    return max(0, int(ctx.actor.turn_flags.get("pair:tandem_magic") or 0) - int(ctx.typed.get("magic_bonus") or 0))


def _paired_rhythm(ctx: Context) -> None:
    """Dual Wielding's Paired Rhythm: once per turn, hitting with both weapons of the pair regains Martial Focus."""
    ctx.actor.turn_flags[f"pair_hit:{ctx.typed['pair_role']}"] = True
    if ctx.typed.get("paired_rhythm") and ctx.actor.turn_flags.get("pair_hit:lead") and ctx.actor.turn_flags.get("pair_hit:answer") \
            and not ctx.actor.turn_flags.get("paired_rhythm_used"):
        ctx.actor.turn_flags["paired_rhythm_used"] = True
        resource = "resource:core.martial_focus"
        if resource in ctx.actor.resources and ctx.actor.resources[resource] < ctx.actor.resource_maximums.get(resource, 0):
            ctx.engine._gain_resource(ctx.actor, resource, 1, ctx.source)
            from .typed_reactions import on_own_event

            on_own_event(ctx.engine, ctx.actor, ctx.target, "own_action", action="paired_rhythm")


WEAPON_METHOD_LOG = "_typed_weapon_methods"
WEAPON_METHODS_KEY = "weapon_methods"


def strike_record(ctx: Any) -> dict[str, Any] | None:
    """This one strike's transient record, the live dictionary every row of that strike may read and write, or None
    when no strike is being resolved.

    The general seam a printed trigger needs when the printed wording is about the hit itself ("if the hit deals
    damage", "when you use Breaking Method") rather than about the action's selected rows: an action's rows cannot
    say what the resolution actually did, and a rider that runs late must not be read as the hit's own damage.

    One record belongs to one strike (see ``_begin_strike``), so a second hit of an Extra Attack cannot inherit the
    first one's record. The record lives on the Context, not on the engine: the child Context of this hit's own
    riders and bonuses inherits it (they are part of the same strike), while a reaction attack that builds its own
    Context begins its own empty record and so cannot clear or overwrite the enclosing strike's. Nothing here is
    saved: it is resolution state that a commit never keeps.
    """
    record = getattr(ctx, "strike_record", None)
    return record if isinstance(record, dict) else None


def _note_weapon_method(ctx: Context, effect: dict[str, Any]) -> None:
    """General seam: remember the Weapon Method this hit actually executed.

    A printed trigger like "when you use Breaking Method" needs proof the method ran on this very hit, which
    an action's selected rows cannot give: block_weapon_method refuses a second one, and an on-hit row may be
    first_hit_only, so with Extra Attack a later hit would otherwise answer as though the method were its own.
    Recorded in this strike's own record (see ``strike_record``), so a nested reaction attack resolving in the
    middle of this hit cannot erase it; a method applied outside any strike keeps the engine-level fallback.
    Readable through ``executed_weapon_methods``.
    """
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, WEAPON_METHOD_LOG)
    entry = {"actor_id": ctx.actor.entity_id, "target_id": getattr(getattr(ctx, "target", None), "entity_id", None),
             "source": ctx.source,
             "effects": [dict(row) for row in effect.get("effects") or [] if isinstance(row, dict)]}
    record = strike_record(ctx)
    if record is None:
        ctx.engine.__dict__.setdefault(WEAPON_METHOD_LOG, []).append(entry)
    else:
        record.setdefault(WEAPON_METHODS_KEY, []).append(entry)


def _begin_strike(ctx: Context) -> None:
    """Start this strike's own record, so what ran or committed on this hit cannot be read as the last hit's.

    A new empty record replaces the previous one on this Context only. Anything this strike's riders and reactions
    record afterwards, and anything a nested attack records in its own Context, therefore lands in the right place
    and the enclosing strike's record is still whole when the engine reads it again after them.
    """
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, WEAPON_METHOD_LOG)
    ctx.strike_record = {}
    ctx.engine.__dict__.pop(WEAPON_METHOD_LOG, None)


def block_weapon_method(ctx: Context, effect: dict[str, Any]) -> None:
    """Way of Weapons, Apply Weapon Method: once per turn when you hit, one method fitting the weapon's
    tags; a major one expends Martial Focus."""
    if not effect.get("free"):
        if ctx.actor.turn_flags.get("weapon_method"):
            return
        ctx.actor.turn_flags["weapon_method"] = True
    _note_weapon_method(ctx, effect)
    run_effects(ctx, effect.get("effects") or [])
    method_landed(ctx, effect, "weapon_method")


def method_landed(ctx: Context, effect: dict[str, Any], kind: str = "method_landed") -> None:
    """Tell what answers a Weapon Method that it was used, or that its target failed the saving throw."""
    from .typed_reactions import on_event

    on_event(ctx.engine, {"kind": kind, "actor": ctx.actor, "subject": ctx.target, "source_id": effect["with"], "method": effect["method"]})


def block_forgo_attacks(ctx: Context, effect: dict[str, Any]) -> None:
    """Give up the attacks this action still has: ``effects`` run once for each of them, on the hit that asks."""
    sequence = ctx.damage_cache.get("_forgo_attacks") or {}
    left = 0 if sequence.get("attacks") else int(sequence.get("left") or 0)
    if not left:
        return
    sequence["attacks"] = left
    ctx.rider(f"{ctx.actor.display_name} gives up {left} more {'attack' if left == 1 else 'attacks'} for this one.")
    for _ in range(left):
        run_effects(ctx, effect.get("effects") or [])


def block_choose_method(ctx: Context, effect: dict[str, Any]) -> None:
    """One more Weapon Method on this hit at no cost: one of these ``kinds`` ("minor", "major") the weapon allows,
    or ``only`` those named; ``any_weapon``: whether or not its tags allow it; ``paid``: it is the turn's own method, and a major
    one expends Martial Focus; ``landed``: one more result of a save already failed; ``of_last``: what the weapon it struck with before this
    one allows, without damage of its own, a major one for Martial Focus; ``remember`` on an exchange keeps a matching Method
    of the weapon put away for a minute. With of_last set to "exchange", offer either weapon’s methods this turn.
    ``remembered`` offers that pick on a hit with the new weapon."""
    from .effect_choose_from import choose_from
    from .factory_compiler import _method_rider, _weapon_rules, weapon_item

    from .typed_reactions import _typed

    rules = _weapon_rules()["weapon_methods"]
    if keep := effect.get("remember"):
        old, new = ctx.damage_cache["exchange"]
        flag = f"method_round_{keep}"
        if ctx.actor.turn_flags.get(flag) == ctx.engine.state.round_number:
            return
        from .save_context import pick

        matches = [name for name in _typed(ctx.engine, old).get("weapon_methods") or () if rules[name]["kind"] in effect["kinds"]]
        if matches and (chosen := pick(ctx.engine, ctx.actor, "method", effect["name"], matches, subject=ctx.actor, optional=True)):
            state(ctx, {"name": keep, "applies_to": "self", "label": chosen[0], "menu": new, "option": chosen[0],
                        "duration": "one_minute"})
            ctx.actor.turn_flags[flag] = ctx.engine.state.round_number
        return
    # The strike's own weapon: this attack's, or the one of the hit an on_event row answers.
    source = ctx.source if ctx.typed.get("weapon") else ctx.engine._event_told["source_id"]
    source = getattr(ctx.engine, "_struck_with", {}).get(source) or source
    strike = ctx.typed if ctx.typed.get("weapon") else _typed(ctx.engine, source)
    weapon = strike["weapon"]
    consume = []
    if kept := effect.get("remembered"):
        from .weapon_delivery import physical_weapon_id

        item = physical_weapon_id(source, ctx.engine.action_catalog[source].parameters)
        held = active(ctx.engine, ctx.actor, kept, payload={"menu_id": item})
        if not held:
            return
        strike = {"weapon_methods": [held.data["payload"]["pick"]]}
        consume = [{"type": "remove_condition", "condition": "state." + kept, "applies_to": "self"}]
    ctx = replace(ctx, typed={**ctx.typed, "weapon": weapon, "numbers": {
        **ctx.numbers, "save_dc": 8 + ctx.numbers["pb"] + weapon.get("ability_modifier", ctx.numbers["key_mod"])}})
    free = not effect.get("paid")
    if not free and ctx.actor.turn_flags.get("weapon_method"):
        return
    focused = free or ctx.actor.resources.get("resource:core.martial_focus", 0)
    if effect.get("of_last") == "exchange":
        if previous := ctx.actor.turn_flags.get("drawn", {}).get(weapon["key"]):
            old = _typed(ctx.engine, previous)
            strike = {"weapon_methods": dict.fromkeys([*strike.get("weapon_methods", ()), *old.get("weapon_methods", ())])}
    elif effect.get("of_last"):
        strike = next(typed for event in reversed(ctx.engine.events) if event.event_type == "ATTACK_ROLLED" and event.actor_id == ctx.actor.entity_id
                      for typed in [_typed(ctx.engine, event.source_definition_id)] if typed.get("weapon") and weapon_item(typed) != weapon_item(strike))
        rules = {name: {**rule, "effects": [row for row in rule.get("effects") or () if row["type"] != "damage"]} for name, rule in rules.items() if isinstance(rule, dict)}
    names = [name for name in (rules if effect.get("any_weapon") else strike.get("weapon_methods") or ()) if isinstance(rules[name], dict) and (focused or rules[name]["kind"] == "minor") and rules[name]["kind"] in effect["kinds"] and name in effect.get("only", rules)]
    if names:
        choose_from(ctx, {"type": "choose_effects", "name": effect["name"], "count": 1, "allow_decline": True, "options": [
            {"label": name, **({"costs": [["resource:core.martial_focus", 1]]} if effect.get("of_last") and rules[name]["kind"] == "major" else {}),
             "effects": [*consume, _method_rider(name, rules[name], damage_type=weapon["damage_type"], key=ctx.typed.get("weapon_source_id") or source, free=free,
                                                        landed=bool(effect.get("landed")))]} for name in names]})


def block_ignore_oa_from_target(ctx: Context, effect: dict[str, Any]) -> None:
    """Pressing Method: this turn's next 5 ft does not provoke the target's opportunity attack."""
    if ctx.target is not None:
        ctx.actor.turn_flags["spark_step_ignore_oa_from"] = ctx.target.entity_id


def block_sweep(ctx: Context, effect: dict[str, Any]) -> None:
    """Sweeping Method: a second creature within your reach and within 5 ft of the target takes damage equal to your PB
    of the weapon's type (no riders)."""
    first = ctx.target
    if first is None:
        return
    reach = int(ctx.action.range_ft or 5)
    others = [actor for actor in ctx.engine.state.actors.values() if actor.active and opposed(actor, ctx.actor)
              and actor.entity_id != first.entity_id and ctx.engine._distance_actor_to_actor(first, actor) <= 5
              and ctx.engine._distance_actor_to_actor(ctx.actor, actor) <= reach]
    if others:
        second = min(others, key=lambda actor: (actor.current_hp, actor.entity_id))
        _deal(ctx, second, published_total(ctx.numbers.get("pb"), default=2), str((ctx.typed.get("weapon") or {}).get("damage_type") or "UNTYPED"))


def block_vulnerability(ctx: Context, effect: dict[str, Any]) -> None:
    """Doubles that damage type after Resistance (combat/typed_reactions.py defend); ``next_only`` for
    "Vulnerability to the next Fire damage it takes"."""
    field_name = "damage_vulnerability_next" if effect.get("next_only") else "damage_vulnerability"
    for kind in effect.get("damage_types") or []:
        _modifier(ctx, effect, field_name, str(kind).upper(), harmful=True)


def block_suppress_resistance(ctx: Context, effect: dict[str, Any]) -> None:
    """"The target loses Resistance to Bludgeoning, Piercing, and Slashing damage" (To the Hilt)."""
    for kind in effect.get("damage_types") or []:
        _modifier(ctx, effect, "resistance_suppressed", str(kind).upper(), harmful=True)


def save_provenance(ctx: Context) -> dict[str, Any]:
    """The save whose failure is running these effects, as the ``origin_save`` a condition stores to remember it.

    ``block_condition`` has always stored this, so "repeat one saving throw against that effect" (repeat_save) and the
    read-the-printed-DC features can tell how a condition got there. The three roll-mode rows below store it too, for the
    same reason and with no behaviour of their own: a "Disadvantage on ability checks / saving throws" imposed by a
    failed save is as save-imposed as a Poisoned row, and any plug-in reading a printed DC needs to be able to see it.
    Absent outside a failed save (a standing benefit), so nothing else changes.
    """
    return dict(ctx.origin_save) if ctx.origin_save else {}


def block_advantage(ctx: Context, effect: dict[str, Any]) -> None:
    """A save selector with ``checks`` (e.g. ["Athletics"]) shares its next use with those checks."""
    from .roll_mode_semantics import require_roll_target, roll_words
    roll = require_roll_target(effect, ctx.source)
    kind = roll["kind"] if roll is not None else None
    mode = "ADVANTAGE" if effect.get("type") == "advantage" else "DISADVANTAGE"
    # A mode imposed by a failed save remembers that save (see save_provenance), so a later "against that effect's
    # printed DC" reading (Meridian Regulation's "Effect without Repeat Saves") can find it here as well as on a
    # condition row. Only strings and integers are stored.
    origin = save_provenance(ctx)
    if kind == "death_save":
        from . import life_state  # "Advantage on death saving throws" (auto/H3: combat/life_state.py rolls them for a Dying creature)

        return life_state.give_death_save_mode(ctx, effect, mode, bool(roll.get("first")))
    if kind == "incoming_attack":
        _modifier(ctx, effect, "incoming_attack_mode", mode, harmful=mode == "ADVANTAGE")
    elif kind == "opportunity_attack" and roll.get("side") == "target":
        # "Opportunity Attacks made against you have Disadvantage" (Shadow Mantle): a standing condition on the
        # bearer, read by combat/native_reactions.opportunity_attack_mode_against_target at each OA against them.
        # It lasts the row's own duration, or with "next" until the first such attack.
        for subject in effect_subjects(ctx, effect, harmful=False):
            ctx.engine._apply_condition(subject, CONDITION_PREFIX + "opportunity_attack_mode", ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, effect, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN",
                                        data={"rule": {"opportunity_attack_mode": {"mode": mode, "next": bool(roll.get("next")),
                                                                                   "side": "target", "after_moving_ft": roll.get("after_moving_ft", 0),
                                                                                   "source_ability": "Opportunity Attack"}},
                                              "label": f"{mode.title()} on {roll_words(effect)}", **({"origin_save": origin} if origin else {})})
    elif kind == "opportunity_attack":
        # "Disadvantage on the next Opportunity Attack it makes" (Turn the Foot's failed-save choice): one condition on the
        # creature that makes the attack, read at each Opportunity Attack it makes.
        # A "next" one is used up by the first such attack.
        for subject in effect_subjects(ctx, effect, harmful=mode == "DISADVANTAGE"):
            ctx.engine._apply_condition(subject, CONDITION_PREFIX + "opportunity_attack_mode", ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, effect, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN",
                                        data={"rule": {"opportunity_attack_mode": {"mode": mode,
                                                                                   "next": bool(roll.get("next"))}},
                                              "label": f"{mode.title()} on {roll_words(effect)}", **({"origin_save": origin} if origin else {})})
    elif kind == "attack":
        subjects = effect_subjects(ctx, effect, harmful=mode == "DISADVANTAGE")
        for subject in subjects:
            # The engine reads the mode from the value (gate2 _attack_mode); stored as the operation, it did nothing.
            # "vs": only between these two, "attack rolls against you": a target's attacks on the owner, or the owner's on it.
            # "vs": "first": against the creature the ability was aimed at, given to another one beside it (extra_targets).
            other = ctx.engine.state.actors[ctx.damage_cache["_first_target"]] if roll.get("vs") == "first" else ctx.target if subject is ctx.actor or roll.get("vs") == "target" else ctx.actor
            if roll.get("reverse"):
                subject, other = other, subject
            field_name, value = ("attack_mode_vs", f"{mode}:{other.entity_id}") if roll.get("vs") else ("attack_mode", mode)
            ctx.engine._add_modifier(subject, ctx.source, field_name, "SET", value,
                                     "ALWAYS" if roll.get("vs") and not roll.get("next") else "NEXT_ATTACK",
                                     expires_on=effect_expiry(ctx, effect, subject, modifier_source_actor_id=ctx.actor.entity_id),
                                     source_actor_id=ctx.actor.entity_id,
                                     origin_save=({"ability": str(origin["ability"]), "dc": int(origin["dc"])}
                                                  if origin.get("ability") and origin.get("dc") else None))
    elif kind == "check":
        checked = roll["checks"]
        # "Disadvantage on Wisdom (Perception) checks until the end of your next turn": a condition carrying
        # the check mode, read by every check the table rolls (check_mode: stealth, Scoundrel Checks, escapes, skill checks).
        # A "hazards" list on the row qualifies it: the mode reaches only a check that carries one of those hazards
        # ("Advantage on Stealth checks relying on sound" -- Sound aspect), never an unrelated check of the same name.
        for subject in effect_subjects(ctx, effect, harmful=mode == "DISADVANTAGE"):
            ctx.engine._apply_condition(subject, CONDITION_PREFIX + "check_mode", ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, effect, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN",
                                        data={"rule": {"check_mode": {key: mode for key in checked},
                                                      **({"vs": ctx.target.entity_id} if roll.get("vs") else {}),
                                                      # "on the next check": used up after that many of them (penalty_instances)
                                                      **({"next": int(effect.get("uses") or 1)} if roll.get("next") else {}),
                                                      **({"hazards": [str(hazard) for hazard in effect["hazards"]]}
                                                         if isinstance(effect.get("hazards"), list) else {})},
                                              "label": f"{mode.title()} on {roll_words(effect)}", **({"origin_save": origin} if origin else {})})
    elif kind == "concentration":
        # "Disadvantage on Concentration saving throws", "... on its next Concentration saving throw" (Breath Seal, Locked
        # Breath Method, Staggering Break): read by the engine's own Concentration save
        # (combat/concentration.py save_mode); a "next" one is used up by that save.
        for subject in effect_subjects(ctx, effect, harmful=mode == "DISADVANTAGE"):
            ctx.engine._apply_condition(subject, CONDITION_PREFIX + "concentration_mode", ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, effect, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN",
                                        data={"rule": {"concentration_mode": mode, "next": bool(roll.get("next"))},
                                              "label": f"{mode.title()} on {roll_words(effect)}", **({"origin_save": origin} if origin else {})})
    elif kind == "save":
        # "Advantage on saving throws against Charmed, Frightened ..." (Consecrated Boundary), "Advantage on resisting Shove,
        # Grapple, forced movement, and effects that would knock you Prone" (Weight Shift's Body Heavying), "Advantage on the
        # next Dexterity saving throw ..." (these were GM lines). A condition read at each typed
        # save by combat/save_adjustments.py; a "next" one is used up by the first save it changes.
        # "vs": "saving throws against it" -- only a save the targeted creature's own effect calls for.
        opponent = ctx.damage_cache["_first_target"] if roll.get("vs") == "first" else ctx.target.entity_id if roll.get("vs") else None
        grant = {"against": [f"from:{opponent}"] if opponent else list(roll.get("against") or []),
                 "abilities": list(roll.get("abilities") or []), "next": bool(roll.get("next")),
                 **{key: roll[key] for key in ("spare", "share_die") if key in roll}}
        for subject in effect_subjects(ctx, effect, harmful=mode == "DISADVANTAGE"):
            ctx.engine._apply_condition(subject, CONDITION_PREFIX + "save_against", ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, effect, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN",
                                        data={"rule": {"save_against": {"mode": mode, **grant},
                                                       **({"check_mode": {key: mode for key in roll["checks"]}, "next": roll["next"]}
                                                          if roll.get("checks") else {})},
                                              "label": f"{mode.title()} on {roll_words(effect)}", **({"origin_save": origin} if origin else {})})
    elif effect.get("distance_ft") and effect.get("applies_to") == "attacker":
        pass  # the standing area's own rule about shots that cross it (attack_modes.crossing_modes)
    elif effect.get("on"):
        ctx.rider(f"{mode.title()} on {effect['on']}")


def _resource_amount(ctx: Context, effect: dict[str, Any]) -> int:
    if sources := effect.get("dealt_by"):  # the named attack and its riders only, within this action
        amount = 0
        for event in reversed(ctx.engine.events):
            if event.event_type == "INTENT_ACCEPTED":
                break
            if event.actor_id != ctx.actor.entity_id:
                continue
            if event.event_type == "ATTACK_ROLLED":
                return amount if event.source_definition_id.endswith(sources[0]) else 0
            if event.event_type == "DAMAGE_COMMITTED" and ctx.target.entity_id in event.target_ids and event.source_definition_id.split("#")[0].endswith(tuple(sources)):
                amount += event.payload["hp_damage"] + event.payload.get("temporary_hp_absorbed", 0)
        return 0
    spec = _effect_dice(ctx, effect)
    dice = ctx.dice(spec, flat=effect_flat(effect, ctx.numbers), formula=effect.get("formula"))
    amount = max(0, dice.modifier) if isinstance(dice, FlatAmount) else _roll(ctx, dice, "RESOURCE")
    if effect.get("most") == "target_cl":
        from .unmaking import cultivation_level
        return min(amount, max(1, cultivation_level(ctx.engine, ctx.target)))
    return min(amount, int(effect.get("most") or amount))


# The CP pools a "cannot regain CP" condition stops (no_cp_regain in combat/rules/typed_conditions.json).


def pool_emptied(engine: Any, actor: Any, resource_id: str, source: str) -> None:
    """A CP pool was just spent to 0: one level of Exhaustion, unless a state spares it once ("spares_empty_pool")."""
    from .typed_reactions import _rows
    if _rows(engine, actor.entity_id, "spares_empty_pool"):
        return
    for held, rule in condition_rule_instances(actor):
        if rule.get("spares_empty_pool"):
            engine._remove_condition_instance(actor, held.instance_id, held.source_definition_id)
            return
    if actor.active:
        from .resource_labels import resource_name

        engine._append_event("PASSIVE_TRIGGERED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                             payload={"log": f"{actor.display_name} has no {resource_name(resource_id)} left: 1 level of Exhaustion."})
        set_level(engine, actor, level(actor) + 1, source, emptied=1)


def empties_pool(resource_id: str, before: int, after: int) -> bool:
    """The 0 CP Exhaustion rule: a CP pool going from above 0 to exactly 0 gives one level, each pool by itself."""
    return resource_id in CP_POOLS and before > 0 and after == 0


def pool_of(subject: ActorState, resource_id: str, *, gain: bool = False) -> str:
    """"cp" names whichever CP pool this creature has. Of two pools the first; ``gain``: the one that misses more."""
    pools = [pool for pool in CP_POOLS if pool in subject.resources] if resource_id == "cp" else []
    if gain:
        pools.sort(key=lambda pool: subject.resources[pool] - subject.resource_maximums[pool])
    return next(iter(pools), resource_id)


def block_gain_resource(ctx: Context, effect: dict[str, Any]) -> None:
    """``resource_id`` names the pool ("cp": whichever Cultivation Point pool the creature has).
    With divide: true the user splits one amount between the selected recipients ("hp": heal and run "then" per share)."""
    resource_id = effect["resource_id"]
    from .motion import active_traits
    if (motion := active_traits(ctx.engine, ctx.actor)) and motion[2].get("without_gain") == resource_id:
        return
    amount = _resource_amount(ctx, effect)
    from . import unmaking

    subjects = effect_subjects(ctx, effect, harmful=False)
    left = amount
    for index, subject in enumerate(subjects):
        if effect.get("divide"):
            from .save_context import pick
            amount = left
            if left and index + 1 < len(subjects):
                options = [str(n) for n in range(left + 1)]
                amount = int(pick(ctx.engine, ctx.actor, "divide_resource", ctx.action.display_name, options, subject=subject,
                                  labels={n: f"{n} to {subject.display_name}" for n in options}, optional=False,
                                  preferred=[str(left // (len(subjects) - index))])[0])
            left -= amount
        if resource_id == "hp":
            if amount:
                run_effects(replace(ctx, target=subject, targets=[subject]), [{"type": "healing", "applies_to": "target", "flat": amount}, *effect["then"]])
            continue
        resource_id = pool_of(subject, effect["resource_id"], gain=not effect.get("refund"))
        if resource_id == unmaking.STRAIN and subject is ctx.actor:
            unmaking.gain_strain_checked(ctx, amount, ctx.source)  # Last Inch Control answers every gain of Strain
            continue
        if resource_id in subject.resources:
            before = int(subject.resources[resource_id])
            if effect.get("maximum_divisor"):  # "regains up to half its maximum Cultivation Points"
                amount = int(subject.resource_maximums[resource_id]) // int(effect["maximum_divisor"])
            if effect.get("refill"):  # "refill it to N": only what is missing
                amount = max(0, amount - before)
            if effect.get("refund"):  # "costs 1 less, minimum 1": back from what this activation cost
                from .paid_relocation import give_back
                give_back(ctx.engine, subject, resource_id, amount, ctx.source)
                continue
            ctx.engine._gain_resource(subject, resource_id, amount, ctx.source, by=ctx.actor.entity_id)
            if effect.get("remember"):  # the damage type each point is made of
                from .kept_kinds import kept, store
                from .typed_reactions import _typed

                kind = effect["remember"]
                if isinstance(kind, list):  # one the technique being answered deals, else the last of the list
                    dealt = {str(t).lower() for row in walk_effects(_typed(ctx.engine, ctx.engine._active_action_source_id).get("effects"))
                             for t in row.get("damage_types") or ()}
                    kinds = [t.upper() for t in kind if t in dealt] or [kind[-1].upper()]
                    kind = owner_damage_type(ctx, {**effect, "owner_chooses_type": True}, kinds, []) or kinds[0]
                store(ctx.engine, subject, resource_id, kept(ctx.engine, subject, resource_id)
                      + [kind.upper()] * (int(subject.resources[resource_id]) - before), ctx.source)
            if int(subject.resources[resource_id]) > before:
                from .pressure import schedule_expiry
                schedule_expiry(ctx.engine, subject, resource_id, effect.get("resource_expires") or effect.get("expires"),
                                temporary=(before, int(subject.resources[resource_id]) - before) if resource_id in CP_POOLS else None)


def block_spend_resource(ctx: Context, effect: dict[str, Any]) -> None:
    """Clamped to what the subject actually holds: the sealed engine's ``_spend_resource`` raises on
    an overspend, and a bad typed row must never end a fight."""
    amount = _resource_amount(ctx, effect)
    for subject in effect_subjects(ctx, effect, harmful=False):
        resource_id = pool_of(subject, effect["resource_id"])
        if effect.get("before_payment") and subject.resources[resource_id] < amount:
            paid = ctx.engine._typed_pending_technique["context"].numbers["_cp_cost"]
            block_counter_technique(ctx, {"against": "nothing"})
            ctx.engine._gain_resource(subject, resource_id, paid, ctx.source)
        from .source_expressions import numbers_of
        left = effect.get("down_to")  # "becomes no higher than": what is above this many is lost
        spend = max(0, subject.resources.get(resource_id, 0) - formula_value(left, numbers_of(ctx.engine, subject))[0]) if left is not None else min(amount, subject.resources.get(resource_id, 0))
        if spend and subject.team_id != ctx.actor.team_id:
            from .path_numbers import drain_reduction

            spend -= drain_reduction(ctx.engine, subject, resource_id, spend)
        if spend:
            ctx.engine._spend_resource(subject, resource_id, spend, ctx.source)
            if subject.team_id != ctx.actor.team_id:
                from .typed_reactions import on_event
                on_event(ctx.engine, {"kind": "drained", "actor": ctx.actor, "subject": subject, "source_id": ctx.source, "amount": spend})
            if effect.get("regained_as"):  # "which you regain as Qi up to your maximum" ("cp": as its own CP); "half": half of it, rounded up
                recipient = ctx.actor
                if effect.get("give_to"):
                    allies = {a.entity_id: a.display_name for a in ctx.engine.state.actors.values()
                              if a.active and a.team_id == ctx.actor.team_id and effect["regained_as"] in a.resources}
                    chosen = save_context.pick(ctx.engine, ctx.actor, "beneficiary", effect["give_to"], list(allies),
                                               subject=subject, labels=allies, optional=False, preferred=[ctx.actor.entity_id])
                    recipient = ctx.engine.state.actors[chosen[0]]
                ctx.engine._gain_resource(recipient, pool_of(recipient, effect["regained_as"], gain=True), (spend + 1) // 2 if effect.get("half") else spend, ctx.source)
            run_effects(replace(ctx, typed={**ctx.typed, "numbers": {**ctx.numbers, "pool_spent": spend}}), effect.get("then") or [])  # what becomes of it
        if effect.get("without") and (amount > subject.resources.get(resource_id, 0) if effect.get("whole") else not subject.resource_maximums.get(resource_id)):
            # a creature that has no such pool ("whole": that cannot pay it all) suffers this instead
            run_effects(replace(ctx, targets=[subject], target=subject), effect["without"])


# ------------------------------------------------------------------ R6 reaction effects
@dataclass(frozen=True)
class OpposedCheckResult:
    """Resolution-local opposed rolls; between two dice a tie preserves the defended situation.

    No natural die automatically wins an ability check. Margin is the signed
    difference between final totals, for data-driven success-by-N riders. A printed
    DC (``kind: "dc"``) has no defending die, so ``target`` is None and ``resistance``
    is the DC itself. Margin still reads the same either way, but how it is read
    differs: two rolled checks need the actor strictly ahead (a tie holds), while a
    printed DC is a fixed difficulty that a total reaching it meets, exactly as the
    wall-breach check below compares ``roll.total >= dc``.
    This object is never stored in MatchState; events serialize its rolls.
    """

    actor: RollRecord
    target: RollRecord | None
    outcome_override: bool | None = None
    dc: int | None = None

    @property
    def resistance(self) -> int:
        """What the actor's total had to beat: the defender's total, or the printed DC."""
        return int(self.dc) if self.target is None else int(self.target.total)

    @property
    def margin(self) -> int:
        return self.actor.total - self.resistance

    @property
    def tied(self) -> bool:
        """Two defending dice drew level. Meeting a printed DC exactly is a success, not a tie."""
        return self.target is not None and self.margin == 0

    @property
    def success(self) -> bool:
        if self.outcome_override is not None:
            return self.outcome_override
        return self.margin >= 0 if self.target is None else self.margin > 0


def dc_of(ctx: Context, target: ActorState, spec: dict[str, Any]) -> int:
    """The Difficulty Class an opposed check is measured against.

    A printed number, or a named basis (combat/save_dcs.py); otherwise -- an absent ``of``,
    the printed default ``cultivation_save_dc`` or any other name -- the target's own
    Cultivation Save DC, the printed DC every cultivation talent uses. Always an integer,
    never a silent flat 10.
    """
    from .effect_endings import cultivation_dc

    if spec.get("dc") is not None:
        return int(spec["dc"])
    if spec.get("basis"):
        from .save_dcs import save_dc
        return save_dc(ctx.engine, target, str(spec["basis"]))
    return cultivation_dc(ctx.engine, target)


def _at_stake(effects: Any) -> set[str]:
    """What losing an opposed check brings its target, by the names a save's effects go by; a menu brings any of its options."""
    names: set[str] = set()
    for row in _walk_rows(effects):
        if row.get("type") == "rider_menu":
            names.update(*(_at_stake(option.get("effects")) for option in row["options"]))
        elif row.get("applies_to") == "target" and row.get("type") in ("condition", "forced_movement"):
            names.add(row.get("condition") if row["type"] == "condition" else "forced_movement")
    return names


def resolve_opposed_check(ctx: Context, target: ActorState, actor_check: dict[str, Any],
                          target_check: dict[str, Any], *, save_fail_effects: list[dict[str, Any]] | None = None,
                          save_success_effects: list[dict[str, Any]] | None = None) -> OpposedCheckResult:
    """General actor check against a target check/save/printed DC, with normal d20 hooks.

    Specs are already selected: kind=check (ability/skill), cultivation, key_ability, dc (printed Save DC), or save
    (defender only). A check spec may carry ``hazards`` -- what the check relies on
    (e.g. ``["visual_concealment"]`` for a Stealth check to slip past on sight alone), read
    by ``check_modes`` so a scoped ``check_against`` condition applies only to a check that
    names it; absent the key the check is unscoped, as every spec was before. Choices
    come before either die is drawn.
    Check modifiers/modes/floors use the same public seams as other checks;
    Both raw totals exist before outcome-dependent adjustments. The first
    check is adjusted against the opposing total, then the second against the
    adjusted first total. A defending save retains native save resolution and
    shares typed pending modifiers/final settlement with block_save. A printed DC
    draws no defending die at all: the actor's own check is compared with the number
    the sheet names, and CHECK_ROLLED records that number. Forced outcomes stay
    separate from the real totals, even when those totals agree with the outcome.
    Only opting-in callers roll or emit events. No engine methods are patched.
    """
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_typed_roll_outcome")
    from . import typed_reactions
    from .ability_checks import printed_modifier
    from .roll_checkpoints import floored
    from .needle import numbers_of
    from .roll_checkpoints import rewrite_d20
    from .check_context import metadata_document
    actor_check = {**actor_check, 'metadata': metadata_document(actor_check.get('metadata'))}
    target_check = {**target_check, 'metadata': metadata_document(target_check.get('metadata'))}

    if actor_check.get("kind") == target_check.get("kind") == "cultivation":
        from .source_expressions import opposed_modes
        from .event_filters import in_flight
        incoming = in_flight(ctx.engine)
        rival = incoming.numbers if incoming and incoming.actor is target else numbers_of(ctx.engine, target)
        actor_check["contest"], target_check["contest"] = opposed_modes(ctx.numbers, rival)

    def check(subject: ActorState, opponent: ActorState, spec: dict[str, Any]) -> RollRecord:
        numbers = ctx.numbers if subject is ctx.actor else numbers_of(ctx.engine, subject)
        sub = replace(ctx, actor=subject, targets=[opponent], target=opponent,
                      typed={**ctx.typed, "numbers": numbers}, check_metadata=dict(spec.get("metadata") or {}))
        ability, skill = str(spec.get("ability") or "").upper(), spec.get("skill")
        bonus = printed_modifier(ctx.engine, subject, spec, numbers=numbers)
        penalty = _exhaustion_check_penalty(sub, subject)  # Exhaustion
        if isinstance(penalty, int):
            bonus += eased(ctx.engine, subject, int(penalty))
        bonus += eased(ctx.engine, subject, condition_check_penalty(subject, numbers))  # a condition rule's printed check penalty
        modes = check_modes(subject, ability, skill, engine=ctx.engine, against_creature=opponent,
                            hazards=tuple(str(h) for h in (spec.get("hazards") or ())), metadata=sub.check_metadata)
        modes.update(m for m in (spec.get("mode"), spec.get("contest")) if m in ("ADVANTAGE", "DISADVANTAGE"))
        ctx.engine._check_pending = subject.entity_id
        try:
            shaped = typed_reactions.on_d20_pending(ctx.engine, subject, "check", ability=spec.get("ability"), source_id=ctx.source,
                                                    opponent=opponent, conditions=set(spec.get("hazards") or ()))
        finally:
            ctx.engine._check_pending = None
        bonus += shaped["bonus"]
        modes.update(shaped["modes"])
        reason = f"CHECK:{ctx.source}"
        # Pre-draw choices precede both opposed totals. Post-roll adjustments
        # stay deferred until both rolls exist.
        with ctx.engine.d20_scope({"kind": "check", "actor_id": subject.entity_id,
                                   "target_id": opponent.entity_id, "source_id": ctx.source,
                                   "source_actor_id": ctx.actor.entity_id, "ability": spec.get("ability"),
                                   "skill": spec.get("skill") or ("Cultivation Check" if spec.get("kind") == "cultivation" else None),
                                   "hazards": [str(h) for h in (spec.get("hazards") or ())]}):
            request = dict(modifier=bonus, actor_id=subject.entity_id, reason=reason,
                           mode=next(iter(modes)) if len(modes) == 1 else "NORMAL")
            # The engine's pre-draw seam (Roller.before_d20): Wheel-style bonuses, then fixed-natural
            # consent. Post-draw rewrites stay deferred to adjust(), so this stops before the rewrite.
            prepared = ctx.engine.roller.before_d20(request) if ctx.engine.roller.before_d20 is not None else None
            return prepared if prepared is not None else ctx.engine.roller.raw_d20(**request)

    def adjust(subject: ActorState, opponent: ActorState, spec: dict[str, Any],
               roll: RollRecord, dc: int) -> RollRecord:
        with ctx.engine.d20_scope({"kind": "check", "actor_id": subject.entity_id,
                                   "target_id": opponent.entity_id, "source_id": ctx.source,
                                   "source_actor_id": ctx.actor.entity_id, "ability": spec.get("ability"),
                                   "skill": spec.get("skill"), "check_kind": spec.get("kind", "check"), "dc": dc,
                                   "named": sorted(_at_stake(save_fail_effects)) if subject is target else [],
                                   "hazards": [str(h) for h in (spec.get("hazards") or ())]}):
            roll = rewrite_d20(ctx.engine, roll)
            if reasons := getattr(spec.get("contest"), "mode_sources", None):
                roll = roll.model_copy(update={"mode_sources": reasons})
            roll = floored(ctx.engine, subject, roll, dc)
        ctx.engine._record_roll(roll)
        return roll

    if target_check.get("kind") == "dc":
        # "Make a Cultivation Check against the binder's Cultivation Save DC" (Break the Cruel Seal,
        # Exorcist's Mercy): the opponent is a printed Difficulty Class, not a die, so nothing is
        # rolled for it and its side of OpposedCheckResult carries the DC itself (expression "DC n",
        # no dice). dc_of reads it; a name it does not know falls back to the target's own Cultivation Save DC.
        rolled = actor_check.get("rolled")  # "make one check and apply it to every creature": the roll the first one met
        mine = rolled or check(ctx.actor, target, actor_check)
        dc = dc_of(ctx, target, target_check)
        # Named-provider histories retain their original non-rolled DC record;
        # save-DC alternatives use the no-defending-roll result and event shape.
        theirs = (RollRecord(roll_id=f"DC:{ctx.source}:{target.entity_id}", counter_start=0, counter_end=0,
                             expression=f"DC {dc}", actor_id=target.entity_id, reason=f"DC:{ctx.source}",
                             dice=(), modifier=0, total=dc) if target_check.get("of") else None)
        mine = rolled or adjust(ctx.actor, target, actor_check, mine, dc)
    elif target_check.get("kind") == "save":
        mine = check(ctx.actor, target, actor_check)
        choice = str(target_check["ability"]).upper()
        shaped, named, plug_in_named, against = typed_save_modifiers(
            ctx, target, choice, save_fail_effects or [], save_success_effects or [])
        modes = set(shaped["modes"])
        if any(choice in (row.get("no_save_advantage") or []) for row in condition_rules(target)):
            modes.discard("ADVANTAGE")
        token = _ACTIVE_SAVES.set((*_ACTIVE_SAVES.get(), (id(ctx.engine), ctx.source, target.entity_id, None)))
        try:
            # The whole mode set travels, not the collapsed single mode. An opposed save is the
            # same wrapper as block_save: the typed `save` hook (save_against's next-save grants,
            # a pressure advantage, a no-advantage strip) has already settled this creature's modes
            # and consumed its one-use grants before _roll_save is called. Passing only `extra_mode`
            # loses that settlement, and the native save_mode bridge then re-reads the persistent
            # half on its own and hands back one surviving mode -- turning an intended NORMAL
            # cancellation into ADVANTAGE/DISADVANTAGE on contested saves for unrelated creatures.
            # save_modes seeds _roll_save's contributed set exactly as block_save's does, so the
            # bridge's re-read is a no-op union and Advantage/Disadvantage still cancel here.
            theirs = ctx.engine._roll_save(target, choice, mine.total - int(shaped["bonus"]), ctx.source,
                                          extra_mode=next(iter(modes)) if len(modes) == 1 else None,
                                          roll_context={"source_actor_id": ctx.actor.entity_id, "named": sorted(plug_in_named),
                                                        "save_modes": sorted(modes)},
                                          defer_save_settlement=True)
        finally:
            _ACTIVE_SAVES.reset(token)
        # Pending typed bonuses normally shift the DC. Opposed totals need the
        # equivalent effective modifier so history/margin compare like units.
        theirs = theirs.model_copy(update={"modifier": theirs.modifier + int(shaped["bonus"]),
                                          "total": theirs.total + int(shaped["bonus"])})
        mine = adjust(ctx.actor, target, actor_check, mine, theirs.total + 1)
        dc = None
    else:
        theirs = check(target, ctx.actor, target_check)
        mine = check(ctx.actor, target, actor_check)
        theirs = adjust(target, ctx.actor, target_check, theirs, mine.total)
        mine = adjust(ctx.actor, target, actor_check, mine, theirs.total + 1)
        dc = None
    result = OpposedCheckResult(mine, theirs, dc=dc)
    if target_check.get("kind") == "dc" and theirs is not None:
        result = replace(result, outcome_override=mine.total >= dc)
    if target_check.get("kind") == "save":
        # Both sides must hear the already-forced save outcome, not a numeric
        # comparison that a native rewrite has explicitly superseded. Leave the
        # receipt for settle_typed_save, which also handles later save reactions.
        forced = (getattr(ctx.engine, "_typed_roll_outcome", None) or {}).get(target.entity_id)
        if forced in ("success", "failure"):
            result = replace(result, outcome_override=forced == "failure")
    sides = [(ctx.actor, target, actor_check, mine, result.success)]
    if theirs is not None and target_check.get("kind") != "dc":
        sides.append((target, ctx.actor, target_check, theirs, not result.success))
    for subject, opponent, spec, roll, succeeded in sides:
        if spec.get("kind") == "save":
            forced = (getattr(ctx.engine, "_typed_roll_outcome", None) or {}).get(subject.entity_id)
            failed, roll = settle_typed_save(ctx, subject, choice, roll, not succeeded, named, plug_in_named, against)
            if failed != (not succeeded) or forced in ("success", "failure"):
                result = replace(result, outcome_override=failed)
        else:
            typed_reactions.after_d20(ctx.engine, subject, "check", success=succeeded, other=opponent,
                                      ability=spec.get("ability"), natural=roll.natural_result, short_by=abs(result.margin))
    overrides = getattr(ctx.engine, "_typed_roll_outcome", {})
    actor_override = overrides.pop(ctx.actor.entity_id, None)
    target_override = overrides.pop(target.entity_id, None)
    if target_override in ("success", "failure"):
        result = replace(result, outcome_override=target_override == "failure")
    elif actor_override in ("success", "failure") and result.outcome_override is None:
        result = replace(result, outcome_override=actor_override == "success")
    named_against = target_check.get("label") or target_check.get("skill")
    payload = {
        "actor": mine.model_dump(mode="json"),
        "skill": actor_check.get("skill"),
        "target_skill": target_check.get("skill") if target_check.get("kind") != "save" else None,
        "against": named_against,
        **({"check_metadata": dict(actor_check["metadata"])} if actor_check.get("metadata") else {}),
        **({"target_check_metadata": dict(target_check["metadata"])} if target_check.get("metadata") else {}),
        "success": result.success, "tied": result.tied, "margin": result.margin,
        **({"outcome_override": result.outcome_override} if result.outcome_override is not None else {}),
    }
    if target_check.get("kind") == "dc":
        # A printed DC: one die, and the number it was compared with (combat/history_feed.py).
        payload |= {"roll_kind": "dc_check", "dc": result.dc,
                    "check": actor_check.get("label") or actor_check.get("skill") or
                             ("Cultivation Check" if actor_check.get("kind") == "cultivation" else "Check")}
        if theirs is not None:
            # Keep the historical named-provider DC sidecar, which is not a
            # defending die and must never trigger defending d20 reactions.
            payload["target"] = theirs.model_dump(mode="json")
    else:
        payload |= {"target": theirs.model_dump(mode="json"), "roll_kind": "opposed_check",
                    "check": "Cultivation Check contest" if actor_check.get("kind") == target_check.get("kind") == "cultivation"
                             else "Opposed check"}
    ctx.engine._append_event("CHECK_ROLLED", ctx.source, actor_id=ctx.actor.entity_id,
                             target_ids=(target.entity_id,), payload=payload)
    typed_reactions.on_event(ctx.engine, {"kind": "check_won" if result.success else "check_lost", "actor": ctx.actor,
                                          "subject": target, "source_id": ctx.source, "amount": abs(result.margin)})
    return result


def _contest_margin(ctx: Context, against: int, reason: str, description: str, mode: str = "NORMAL") -> int:
    """By how much the reactor's d20 + its attack bonus, less Exhaustion, beats ``against`` (an attack total rolled for the
    other side, or a DC); below 0: it lost."""
    from .roll_reasons import described_d20

    modifier = int(ctx.numbers.get("attack_bonus") or 0) + (_exhaustion_check_penalty(ctx, ctx.actor) or 0) \
        + condition_check_penalty(ctx.actor, ctx.numbers)
    roll = described_d20(ctx.engine, description=description, modifier=modifier,
                         actor_id=ctx.actor.entity_id, reason=reason, mode=mode)
    ctx.engine._record_roll(roll)
    return roll.total - against


def block_negate_attack(ctx: Context, effect: dict[str, Any]) -> None:
    """Negate the triggering attack: outright, on a d20 of ``chance_d20`` or better, on winning a contest against the
    attack roll, or because the target now counts as ``farther_ft`` farther away than the attack reaches. ``on_success`` is
    what then happens to the attacker, ``otherwise`` what happens when the attack goes on. ``by``: 5 -- only a contest won by
    that much negates it; one won by less runs ``on_less`` for whoever the attack is aimed at. ``technique``: the same against
    an attack that is an ability and no plain weapon attack, which a won contest does not negate.
    ``turned_back``: the attack strikes its own maker instead. block_attack skips a negated attack, and one whose target left its reach."""
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_typed_negated")
    pending = getattr(ctx.engine, "_typed_pending_attack", None)
    if not pending:
        ctx.rider(str(effect.get("evidence") or "Negate the triggering attack (GM)."))
        return
    engine = ctx.engine
    attacker, protected = engine.state.actors.get(pending["attacker"]), engine.state.actors.get(pending["target"])
    if attacker is None or protected is None:
        return
    success = True
    if effect.get("chance_d20"):
        roll = engine.roller.d20(modifier=0, actor_id=ctx.actor.entity_id, reason="REACTION_CHANCE", mode="NORMAL")
        engine._record_roll(roll)
        success = roll.total >= int(effect["chance_d20"])
    elif effect.get("farther_ft"):
        success = engine._effect_distance(attacker, protected) + int(effect["farther_ft"]) > pending["reach"]
    elif effect.get("contest"):
        from .roll_reasons import described_d20

        attack_name = pending.get("action_name") or "attack"
        theirs = described_d20(engine, description=f"attack roll for {attack_name} against {protected.display_name}, opposed by {ctx.action.display_name}",
                               modifier=int(pending.get("bonus") or 0), actor_id=attacker.entity_id, reason="REACTION_CONTEST")
        engine._record_roll(theirs)
        roll_kind = "attack roll" if effect.get("contest") == "attack" else "ability check"
        margin = _contest_margin(ctx, theirs.total, "REACTION_CONTEST",
                                 f"{roll_kind} for {ctx.action.display_name} to stop {attacker.display_name}'s {attack_name} against {protected.display_name}")
        success = margin >= int(effect.get("by") or 0)
        if effect.get("technique") and not (getattr(engine.action_catalog.get(pending["source_id"]), "parameters", {}).get("typed") or {}).get("weapon"):
            effect, success = {**effect, "on_less": effect["technique"]}, False
        if margin >= 0 and not success:
            run_effects(replace(ctx, target=protected, targets=[protected]), copy.deepcopy(effect.get("on_less") or []))
    if success and effect.get("turned_back"):
        ctx.typed["triggering_attack_spec"]["turned_on"] = {"foes": [attacker.entity_id]}
    elif success:
        engine._typed_negated = {*getattr(engine, "_typed_negated", set()), (attacker.entity_id, protected.entity_id)}
    if success and effect.get("decoy_ac"):  # the attack is spent either way; the rider needs a hit on the decoy
        ac = published_total(ctx.numbers[effect["decoy_ac"]])
        roll = engine.roller.d20(modifier=pending["bonus"], actor_id=attacker.entity_id,
                                 reason=f"ATTACK:{pending['source_id']}:decoy", mode=engine.direct_attack_mode(attacker))
        engine._record_roll(roll)
        if roll.natural_result == 1 or roll.natural_result != 20 and roll.total < ac:
            return
    run_effects(replace(ctx, target=attacker, targets=[attacker]), copy.deepcopy(effect.get("on_success" if success else "otherwise") or []))
    ctx.rider(f"{ctx.action.display_name}: the attack on {protected.display_name} is {'' if success else 'not '}{'turned back' if effect.get('turned_back') else 'negated'}.")


def block_reaction_move(ctx: Context, effect: dict[str, Any]) -> None:
    """Move the reactor toward or away from the triggering creature as its reaction (Unbroken Pursuit, Follow Footwork,
    Peach-Thief Escape): up to half its Speed or its Speed, square by square, without opportunity attacks. The row may name
    a ``toward_position`` (a sealed {"x","y","z"} square) instead of a creature when the thing moved toward is an object,
    wall or section rather than an actor (The One Opening Beneath Heaven at an object). ``applies_to`` "target": that
    creature must use its own Reaction, if it has one, to move from the user or the user's ``area`` of this name."""
    from . import typed_reactions, zones

    engine, actor, other = ctx.engine, ctx.actor, ctx.target
    if effect.get("applies_to") == "target":
        actor, other = ctx.target, ctx.actor
        if not actor.reaction_available or typed_reactions.reaction_denied(actor):
            return
        from .reaction_spent import take
        take(engine, actor, ctx.source)
    elif other is actor:  # a reaction protecting the reactor is aimed at itself: the attacker is who it moves from
        other = engine.state.actors.get(ctx.typed.get("triggering_source_id"))
    if other is None:
        return
    aim = None
    if effect.get("area"):
        aim = next((zone.center for zone in zones.owned(engine, ctx.actor, effect["area"])), aim)
    aim = aim or other.position
    feet = movement_distance_ft(engine, actor, effect.get("distance_ft"), ctx.numbers)
    toward = effect.get("direction") == "toward"
    # The square nearest to (or farthest from) the triggering creature; ties keep the shorter path.
    if effect.get("drag"):
        from .granted_movement import resolve_path, routes
        budget = feet * engine._drag_multiplier(actor)
        walks = {actor.position: (actor.position,), **{cell: route for cell, (route, _, _) in routes(engine, actor, budget).items()}}
    else:
        walks = reaction_walks(engine, actor, feet)
    gap = lambda square: engine.grid.distance_ft(square, aim)  # noqa: E731
    best = min(walks, key=lambda square: (gap(square) if toward else -gap(square), len(walks[square]), square.x, square.y))
    if gap(best) < gap(actor.position) if toward else gap(best) > gap(actor.position):
        if effect.get("keep_departure"):
            ctx.damage_cache["teleport_departure", ctx.source] = actor.position
        if effect.get("drag"):  # a held creature moves with the reactor on each step
            resolve_path(engine, actor, walks[best], ctx.source, feet=budget, intent=ctx.intent, provokes=False)
        else:
            commit_reaction_walk(engine, actor, ctx.source, walks[best], reaction=bool(effect.get("as_reaction", True)))


def block_save_damage_scale(ctx: Context, effect: dict[str, Any]) -> None:
    """What a save's damage then does ("none", "half" or "full" of it): of the owner's own save as it is rolled, or
    (``applies_to`` "ally") of the save the target just failed."""
    if effect.get("applies_to") == "ally":
        subject, source = ctx.target, None
    elif context := ctx.engine.d20_context():
        subject, source = ctx.actor, context["source_id"]
    else:
        return
    ctx.engine.__dict__.setdefault("_save_damage_scale", {})[(subject.entity_id, source)] = {**effect, "feature_id": ctx.source, "owner": ctx.actor.entity_id}


def block_opportunity_attack(ctx: Context, effect: dict[str, Any]) -> None:
    """Make an opportunity attack against the triggering creature, walking up to ``move_ft`` to reach it. ``by`` "ally": one of the
    user's side whose reach it is in makes it instead, whom the user picks, without its Reaction."""
    from . import typed_reactions

    if effect.get("by") == "ally":
        from .needle import CHOICE, ask, checkpoint_id

        near = {ally.entity_id: ally for ally in ctx.engine.state.actors.values() if ally.active and ally.team_id == ctx.actor.team_id and ally is not ctx.actor
                and ctx.engine._distance_actor_to_actor(ally, ctx.target) <= int(typed_reactions.opportunity_reach(ctx.engine, ally) or 0)}
        for key in near and ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "ally_strikes", ctx.source, ctx.target.entity_id), ctx.actor, CHOICE + "ally_strikes",
                                list(near), labels={key: ally.display_name for key, ally in near.items()}, prompt=f"{ctx.action.display_name}: who strikes {ctx.target.display_name}?") or ():
            typed_reactions.opportunity_attack(ctx.engine, near[key], ctx.target, ctx.intent, uses_reaction=False)
        return
    path = typed_reactions.opportunity_step(ctx.engine, ctx.actor, ctx.target, effect)
    if path is None:
        return
    flags = ctx.actor.turn_flags
    flags[typed_reactions.OPPORTUNITY_FEET] = int(flags.get(typed_reactions.OPPORTUNITY_FEET) or 0) + (len(path) - 1) * ctx.engine.grid.square_size_ft
    commit_reaction_walk(ctx.engine, ctx.actor, ctx.source, path)
    typed_reactions.opportunity_attack(ctx.engine, ctx.actor, ctx.target, ctx.intent, reaction_opened=True, uses_reaction=False, trigger="movement")


def step_rule(engine: Any, actor: Any) -> tuple[Any, bool]:
    """(whether one step from a square to the next is legal for it at the height it stands or flies at, whether it is in the air)"""
    from .falling import supported

    grid, footprint, aloft = engine.grid, engine._footprint(actor), not supported(engine, actor)
    if aloft or actor.position.z:
        legal, occupied = grid.volume_step_legal, engine._occupied_volumes_except(actor.entity_id)
    else:
        legal, occupied = grid.step_legal, engine._occupied_cells_except(actor.entity_id)
    return lambda here, there: legal(here, there, occupied_cells=occupied, footprint=footprint) and (aloft or supported(engine, actor, there)), aloft


def reaction_walks(engine: Any, actor: Any, feet: int) -> dict[Any, tuple[Any, ...]]:
    """Every square a step taken as a reaction can reach within ``feet`` (around creatures and walls), nearest first, with
    the path to it. The square it stands on comes first. On the ground or a roof it stays there; in the air it also goes up and down."""
    grid, (legal, aloft) = engine.grid, step_rule(engine, actor)
    ways = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in ((0, -1, 1) if aloft else (0,))]
    walks = {actor.position: (actor.position,)}
    frontier = [actor.position]
    for _ in range(feet // grid.square_size_ft):
        reached = []
        for cell in frontier:
            for dx, dy, dz in ways:
                x, y, z = cell.x + dx, cell.y + dy, cell.z + dz
                if not (0 <= x < grid.width and 0 <= y < grid.height and z >= 0):
                    continue
                step = Position(x=x, y=y, z=z)
                if step not in walks and legal(cell, step):
                    walks[step] = (*walks[cell], step)
                    reached.append(step)
        frontier = reached
    return walks


def commit_reaction_walk(engine: Any, actor: Any, source: str, path: tuple[Any, ...], *, reaction: bool = True) -> None:
    """Walk a path from ``reaction_walks``: no opportunity attacks and no movement spent."""
    if len(path) < 2:
        return
    actor.position = path[-1]
    engine._append_event("MOVEMENT_COMMITTED", source, actor_id=actor.entity_id,
                         payload={"destination": path[-1].model_dump(mode="json"), "path": [row.model_dump(mode="json") for row in path],
                                  "cost_ft": 0, "forced": False, "reaction": reaction})


def block_set_outcome(ctx: Context, effect: dict[str, Any]) -> None:
    """The triggering roll's outcome (Unbroken Brace: "the target succeeds instead"; Steal the Decisive Moment: "turn the
    success into a failure"; Rewrite Fate: the reactor's choice -- success for an ally, failure for an enemy; "nothing":
    passed or failed, nothing of it reaches the creature, not even the half). A saving throw or an attack roll still to be resolved reads it (block_save, block_attack)."""
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_typed_roll_outcome")
    target = ctx.actor if effect.get("applies_to") == "self" else ctx.target
    if target is None:
        return
    outcome = str(effect.get("outcome") or "")
    if outcome == "favourable":
        outcome = "success" if target.team_id == ctx.actor.team_id else "failure"
    ctx.engine._typed_roll_outcome = {**(getattr(ctx.engine, "_typed_roll_outcome", None) or {}), target.entity_id: outcome}


def block_counter_technique(ctx: Context, effect: dict[str, Any]) -> None:
    """The triggering technique fails if the reactor wins the contest against its save DC, or its ``check`` against the
    technique's Pattern Rank. ``turned_back``: instead of failing, it lands on its user or another foe the reactor picks;
    ``on_win``: it still happens, and these effects follow; ``seized``: a technique the reactor has just countered becomes its own.
    ``onto``: it lands on another creature instead, chosen as in attack_declaration.another.
    ``against``: "cost": the DC is 10 + the CP paid + the caster's Proficiency Bonus; "caster": the caster rolls a
    Cultivation Check of its own; "nothing": no contest. ``on_success`` / ``on_fail``: what else the contest does to the caster."""
    from . import effect_endings
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_typed_countered")
    pending = getattr(ctx.engine, "_typed_pending_technique", None)
    if not pending:
        return
    caster, used = ctx.engine.state.actors.get(pending.get("actor")), pending.get("context")
    if effect.get("seized"):
        ctx.engine._typed_countered = False
        _turn_back(ctx, used, seized=True)
        return
    dc, check = published_total(pending.get("save_dc"), default=10), effect.get("check")
    hard = bool(used.numbers.get("counter_disadvantage"))
    if check:
        dc = effect_endings.pattern_dc(ctx.engine, used.action, int(used.numbers.get("cl") or 1), dc)
        success = effect_endings._margin(ctx, {**check, "disadvantage": True} if hard else check, dc, caster, used) >= 0
    else:
        theirs = used.numbers
        if effect.get("against") == "cost":
            dc = 10 + int(theirs.get("_cp_cost") or 0) + int(theirs.get("pb") or 2)
        elif effect.get("against") == "caster":
            roll = ctx.engine.roll_check(modifier=int(theirs.get("attack_bonus") or 0), actor_id=caster.entity_id, reason="REACTION_COUNTER")
            ctx.engine._record_roll(roll)
            dc = roll.total
        from .on_hit_data import roll_aspect
        counter = {"fixed": ctx.numbers["attack_bonus"] + condition_check_penalty(ctx.actor, ctx.numbers), "disadvantage": hard}
        success = effect.get("against") == "nothing" or roll_aspect(ctx, "Cultivation Check", dc, counter, foe=used).total >= dc
    if success and effect.get("on_win"):
        run_effects(ctx, effect["on_win"])
        return
    if effect.get("onto"):
        from .attack_declaration import another
        if taker := another(ctx.engine, ctx.actor, used.target or ctx.actor, caster, effect["onto"], ctx.action.display_name):
            used.target, used.targets = taker, [taker]
        return
    if success and effect.get("return_only"):
        from .typed_reactions import target_immune
        hits = list(walk_effects(used.typed["effects"]))
        damage = [kind for row in hits if row["type"] == "damage" for kind in row.get("damage_types") or ()]
        conditions = [row["condition"] for row in hits if row["type"] == "condition"]
        if (damage and all(target_immune(ctx.engine, caster, kind, used.typed) for kind in damage)
                or not damage and conditions and all(condition_immune(ctx.engine, caster, kind) for kind in conditions)):
            ctx.engine._typed_countered = True
            run_effects(ctx, [effect["return_only"]])
        else:
            used.target, used.targets = caster, [caster]
    elif success and effect.get("turned_back"):
        _turn_back(ctx, used)
    elif success:
        ctx.engine._typed_countered = True
        effect_endings.unwoven(ctx, None, caster, int(used.numbers.get("_cp_cost") or 0), "technique_countered")
    done = "turned back" if effect.get("turned_back") else "countered"
    ctx.rider(f"{ctx.action.display_name}: the technique is {done if success else 'not ' + done}.")
    run_effects(ctx, effect.get("on_success" if success else "on_fail") or [])


def _turn_back(ctx: Context, technique: Context, seized: bool = False) -> None:
    """The technique lands on its user or another foe within its range of the reactor, at the reactor's Save DC and attack
    bonus. ``seized``: the reactor is its user from here on, aims an area anew and holds its Concentration."""
    from .needle import CHOICE, ask, checkpoint_id

    engine, reach = ctx.engine, int(technique.typed.get("range_ft") or 5)
    foes = {other.entity_id: other for other in engine.state.actors.values() if other.active and opposed(other, ctx.actor)
            and engine._distance_actor_to_actor(ctx.actor, other) <= reach}
    foes[technique.actor.entity_id] = technique.actor
    order = sorted(foes, key=lambda key: key != technique.actor.entity_id)
    picked = ask(engine, ctx.intent, checkpoint_id(engine, "TURN_BACK", ctx.source, technique.actor.entity_id), ctx.actor, CHOICE + "turn_back",
                 order, labels={key: foes[key].display_name for key in order}, name=ctx.action.display_name, preferred=order[:1],
                 prompt=f"{ctx.action.display_name}: choose who {technique.action.display_name} lands on.")
    technique.target = foes[picked[0]]
    technique.targets = [technique.target]
    technique.typed = {**technique.typed, "numbers": {**technique.numbers, **{key: ctx.numbers[key] for key in ("save_dc", "attack_bonus") if key in ctx.numbers}}}
    if seized:
        technique.actor, area = ctx.actor, technique.typed.get("area") or {}
        if area.get("size_ft"):
            aim = technique.target.position
            technique.intent = technique.intent.model_copy(update={"destination": aim})
            technique.targets = _area_targets(engine, ctx.actor, aim, area, typed=technique.typed)
            technique.typed["_area_centre"] = (aim.x, aim.y)


def block_summon(ctx: Context, effect: dict[str, Any]) -> None:
    """Bring the summoner's creatures of ``group`` onto the map (combat/summons.py), beside it toward the nearest foe; with
    ``within_ft_of_target`` in a free space that close to the creature it answers (0: its vacated square); with ``where_it_was`` in the space it
    last stood in, if gone.
    ``placed_at`` "left": in the square the summoner just left (``nearest``: as close as the footprint allows).
    ``per_ally`` calls the target's own slot of a per_ally summon; ``restore`` only if destroyed.
    ``held_by``: what keeps Concentration. ``effects`` on each arrival, e.g. a choice of Speed."""
    from . import summons

    if effect.get("per_spent"):  # one free slot per unit paid; never recall an existing creature
        slots = summons.owned_by(ctx.engine, ctx.actor.entity_id, effect["group"])
        for _ in range(min(ctx.numbers["pool_spent"], sum(not body.active for body in slots))):
            block_summon(ctx, {**effect, "per_spent": False})
        return
    foes = [other for other in ctx.engine.state.actors.values() if other.active and opposed(other, ctx.actor)]
    near = min(foes, key=lambda other: ctx.engine._distance_actor_to_actor(ctx.actor, other)).position if foes else None
    chosen = ctx.intent.destination if 'cell_placement' in ctx.action.parameters else None
    beside = (ctx.target.position, int(effect["within_ft_of_target"])) if "within_ft_of_target" in effect else None
    if effect.get("placed_at") == "breach":
        beside = (ctx.engine._broken_at, 0)
    if effect.get("placed_at") == "left":
        from .movement_history import latest_start
        beside = (latest_start(ctx.engine, ctx.actor), None if effect.get("nearest") else 0)
    if effect.get("where_it_was"):
        gone = summons.owned_by(ctx.engine, ctx.actor.entity_id, str(effect["group"]))[0]
        if gone.active:
            return
        beside = (gone.position, 0)
    lasts = effect.get("duration") or {}  # a Reaction's own; a button's stands on its card
    if lasts.get("concentration"):
        from .concentration import timed_copy

        ctx.engine._start_concentration(ctx.actor, ctx.source)
        timed_copy(replace(ctx, typed={**ctx.typed, "duration": lasts}))
    for key in summons.summon(ctx.engine, ctx.actor, str(effect["group"]), ctx.source, near=near, destination=chosen,
                              action=ctx.action if chosen is not None else None, beside=beside, duration=lasts, held_by=effect.get("held_by"),
                              for_ally=ctx.target.entity_id if effect.get("per_ally") else None, restore=effect.get("restore", False)):
        if effect.get("effects"):
            run_effects(ctx.on_hit_context(ctx.engine.state.actors[key]), effect["effects"])


def block_command_summons(ctx: Context, effect: dict[str, Any]) -> None:
    from . import summons

    summons.command(ctx.engine, ctx.actor, str(effect["group"]), ctx.source)


def block_zone(ctx: Context, effect: dict[str, Any]) -> None:
    """Create an area's compiled profile when the effect's outcome actually runs.

    A detached effect (such as a hit-time modifier) brings its own profile;
    an ordinary zone effect uses the action's compiled zone profile.
    ``choose_trigger`` picks the effects of the area's trigger once at creation, using a choose_effects menu.
    """
    spec = effect.get("zone_spec") or ctx.typed.get("zone_spec")
    if not spec:
        return
    if effect.get("only_if_attack_misses"):
        # The area is left behind only when the step carries the defender out of the triggering
        # attack's reach or sight -- the same recheck the attack itself gets after this reaction
        # (block_attack's moved-defender miss). Still in reach: the attack lands and no area appears.
        pending = getattr(ctx.engine, "_typed_pending_attack", None)
        attacker = ctx.engine.state.actors.get(pending["attacker"]) if pending else None
        protected = ctx.engine.state.actors.get(pending["target"]) if pending else None
        misses = (attacker is not None and protected is not None
                  and (ctx.engine._distance_actor_to_actor(attacker, protected) > int(pending.get("reach") or 5)
                       or not ctx.engine._line_of_sight_actor_to_actor(attacker, protected)))
        if not misses:
            ctx.rider(f"{ctx.action.display_name}: {protected.display_name if protected else ctx.actor.display_name} "
                      "stays within the triggering attack's reach, so no abandoned area is left behind.")
            return
    from . import zones

    if effect.get("placed_at") == "departure":
        spec = {**spec, "center": "departure"}
    if menu := effect.get("choose_inside"):
        from .effect_choose_from import picked_options
        spec = {**spec, "inside": [choice["inside"] for choice in picked_options(ctx, menu)]}
    if menu := effect.get("choose_trigger"):
        from .effect_choose_from import picked_options

        picked = picked_options(ctx, menu)
        if not picked:
            return
        spec = {**spec, "triggers": [{**trigger, "effects": picked[0]["effects"]} for trigger in spec["triggers"]]}
    if effect.get("underfoot"):
        spec = {**spec, "cells": [ctx.actor.position]}
    zones.create(ctx, spec)


_AGAINST_YOU = re.compile(r"\bagainst (?:you|the user)\b", re.I)
_OPPORTUNITY = re.compile(r"\bopportunity attacks?\b", re.I)


def block_reaction_denied(ctx: Context, effect: dict[str, Any]) -> None:
    """"Cannot take Reactions" is reaction_denied; "... against you" only denies Reactions against the user
    (Lightning Lash's Jolt and 25 other "against you" lines took every Reaction away), and "cannot make
    Opportunity Attacks" is no_opportunity_attacks (combat/typed_reactions.wants_opportunity_attack)."""
    if effect.get("against") == "ally":  # "from taking Reactions against one chosen ally"
        from . import unmaking
        from .needle import ask, checkpoint_id

        for subject in effect_subjects(ctx, effect, harmful=True):
            allies = sorted((other for other in ctx.engine.state.actors.values() if other.active and other.team_id == ctx.actor.team_id),
                            key=lambda other: (other is ctx.actor, ctx.engine._distance_actor_to_actor(other, subject), other.entity_id))
            names = {other.entity_id: other.display_name for other in allies}
            for chosen in ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "spared", ctx.source), ctx.actor, "choice:needle.spared_ally", list(names), labels=names,
                              prompt="Which ally can it take no Reactions against?", name=ctx.action.display_name):
                ctx.engine._apply_condition(subject, unmaking.NO_REACTIONS_AGAINST, ctx.source, ctx.actor.entity_id,
                                            expires_on=effect_expiry(ctx, effect, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN",
                                            data={"against": chosen, "label": f"No Reactions against {names[chosen]}"})
        return
    text = f"{effect.get('on') or ''} {effect.get('evidence') or ''}"
    against = ctx.actor.entity_id if _AGAINST_YOU.search(text) else None
    if not against and not _OPPORTUNITY.search(text):
        block_condition(ctx, {**effect, "condition": "reaction_denied"})
        return
    from . import unmaking

    condition = NO_OPPORTUNITY if _OPPORTUNITY.search(text) else unmaking.NO_REACTIONS_AGAINST
    label = ("No opportunity attacks" if condition == NO_OPPORTUNITY else "No Reactions") + (f" against {ctx.actor.display_name}" if against else "")
    for subject in effect_subjects(ctx, effect, harmful=True):
        if subject is None or subject.team_id == ctx.actor.team_id:
            continue
        ctx.engine._apply_condition(subject, condition, ctx.source, ctx.actor.entity_id,
                                    expires_on=effect_expiry(ctx, effect, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN",
                                    data={"against": against, "label": label})


def block_on_success(ctx: Context, effect: dict[str, Any]) -> None:
    """A talent that rides a reaction's success (combat/factory_compiler.py _attach_reaction_modifiers, success_deferred):
    nothing when the reaction fires; the reaction's own plug-in runs ``effects`` once it has succeeded."""


def _source_level(engine: Any, condition: Any) -> int:
    from .source_expressions import numbers_of

    return int(numbers_of(engine, engine.state.actors[condition.source_actor_id]).get("cl") or 0)


def condition_immune(engine: Any, actor: ActorState, name: str, source_cl: int | None = None, source: Any = None) -> bool:
    """A creature immune to the condition, through a standing or temporary benefit (a Corpse Servant is never Frightened;
    combat/summons.py; a reviewed "Immunity to Poisoned" modifier; a path's condition immunity rider), or that ``source``
    cannot do this to: whoever set the condition on it with the rule ``cannot_on_you`` [names] is safe from it unless it is of a higher Realm.
    "immune_from" limits condition immunities to the named source actor."""
    from . import typed_reactions
    from .path_numbers import immune
    from .source_authority import effective_level

    brace = actor.turn_flags.get("brace")
    if brace and engine._active_intent and engine._active_intent.intent_id == brace[0] and name in brace[2] and (source is None or source.entity_id == brace[1]):
        return True
    if any(name in rule.get("ground_immunity", ()) and engine.grid.distance_ft(actor.position, type(actor.position)(**rule["center"])) <= rule["radius_ft"]
           for rule in condition_rules(actor)):
        return True
    if source is not None and any(name in rule.get("cannot_on_you", ()) and held.source_actor_id == actor.entity_id
                                  for held, rule in condition_rule_instances(source)):
        from .realm_bands import higher
        from .unmaking import cultivation_level

        if not higher(cultivation_level(engine, source), cultivation_level(engine, actor)):
            return True

    if name == "forced_movement" and typed_reactions.unmoored(actor) or any(name in rule.get("condition_immunity_lost", ()) for rule in condition_rules(actor)):
        return False
    if source_cl is not None and any(name in row["condition_immunities_by_cl"]["conditions"]
                                     and source_cl < _source_level(engine, condition) + bool(row["condition_immunities_by_cl"].get("equal"))
                                     for condition, row in condition_rule_instances(actor) if row.get("condition_immunities_by_cl")):
        return True  # against a creature of a lower Cultivation Level than whoever gave this ("equal": or the same)
    if any(name in row.get("condition_immunities", ()) and ("immune_from" not in row or source is not None and row["immune_from"] == source.entity_id)
           and not (row.get("immune_up_to_own_cl") and source_cl and source_cl > effective_level(engine, actor))
           for row in condition_rules(actor)) or source_cl is not None and any(
            name in row.get("condition_immunities_below", ()) and source_cl < int((held.data.get("numbers") or {}).get("cl") or 0)
            for held, row in condition_rule_instances(actor)) or any(
            m.target_field == "condition_immunity" and str(m.value).lower() == name.lower() for m in actor.modifiers.values()) or any(
            (name in row.get("conditions", ()) or "all" in row.get("conditions", ())) and (not row.get("while") or active(engine, actor, row["while"])) and (not row.get("below_cl") or (source_cl is not None and source_cl < row["below_cl"]))
            and (not row.get("self") or _in_state(engine, actor, actor, row["self"]))
            for row in typed_reactions._rows(engine, actor.entity_id, "condition_immunity")):
        return True
    return bool(immune(engine, actor, name))


def block_wall_breach(ctx: Context, effect: dict[str, Any]) -> None:
    """An Action beside a wall (combat/rules/terrain.json "breach"): a Large or larger creature forces
    through Dune Wall with Strength (Athletics), and any creature works the Puzzle Wall with Intelligence (Investigation),
    against the wall's creator's save DC. Success collapses the section, or opens it until the start of its next turn."""
    from . import zones

    found = zones.breachable(ctx.engine, ctx.actor, str(effect.get("result") or ""))
    if found is None:
        ctx.rider("No wall section to get through here.")
        return
    zone, cell = found
    rule = zone.trigger_profile["wall"]["breach"]
    if rule.get("effects"):  # the wall says itself what the attempt is, with its creator's numbers
        run_effects(replace(ctx, target=ctx.actor, targets=[ctx.actor], typed={**ctx.typed, "source": zone.source_definition_id, "giver": zone.owner_id, "numbers": zone.trigger_profile["numbers"]}), copy.deepcopy(rule["effects"]))
        return
    if not rule.get("skill"):  # a gate: nobody has to roll for it
        zones.breach(ctx.engine, ctx.actor, zone, cell)
        return
    dc = published_total((zone.trigger_profile.get("numbers") or {}).get("save_dc"), default=10)
    from .roll_checkpoints import floored

    modifier = int(ctx.numbers.get("check_bonus") or 0) + (_exhaustion_check_penalty(ctx, ctx.actor) or 0) \
        + condition_check_penalty(ctx.actor, ctx.numbers)
    # Resolve native condition modes before drawing: the post-draw checkpoint
    # may consume a next-check allowance even when opposing modes cancel.
    mode = check_mode(ctx.actor, str(rule.get("ability") or "").upper(), rule.get("skill"), engine=ctx.engine)
    with ctx.engine.d20_scope({"kind": "check", "actor_id": ctx.actor.entity_id, "target_id": ctx.actor.entity_id,
                               "source_id": ctx.source, "source_actor_id": ctx.actor.entity_id,
                               "skill": rule.get("skill"), "ability": rule.get("ability"), "dc": dc}):
        roll = ctx.engine.roller.d20(modifier=modifier, actor_id=ctx.actor.entity_id, reason=f"CHECK:{ctx.source}", mode=mode)
    ctx.engine._record_roll(roll)
    roll = floored(ctx.engine, ctx.actor, roll, dc)  # Complete Mandala Auspice (combat/roll_checkpoints.py)
    success = roll.total >= dc
    ctx.engine._append_event("CHECK_ROLLED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                             payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": success,
                                      "skill": rule.get("skill"), "wall": zone.trigger_profile.get("name")})
    if success:
        zones.breach(ctx.engine, ctx.actor, zone, cell)
    elif rule.get("result") == "opening":
        ctx.rider("The Puzzle Wall rearranges; its creator may move the creature 5 feet (GM).")


def block_open_wall(ctx: Context, effect: dict[str, Any]) -> None:
    """The section beside the user of a wall that opens: until the start of its next turn, or with ``lasts`` for good."""
    from . import zones

    found = zones.breachable(ctx.engine, ctx.actor, "opening")
    if found:
        zones.breach(ctx.engine, ctx.actor, *found, lasts=effect.get("lasts"))


def _hold_above_current(ctx, effect):
    """"Drop to 50 Hit Points instead of 0" leaves the creature at 50 even when it stood below that before the blow.
    The reaction engine has already held the blow itself (typed_reactions._generic_damage_reduction)."""
    who = ctx.engine.state.actors.get(ctx.typed.get("protects")) or ctx.actor
    who.current_hp = max(who.current_hp, min(who.maximum_hp, kept_hp(effect, ctx.numbers, who)))


BLOCKS: dict[str, Callable[[Context, dict[str, Any]], None]] = {
    "save": block_save,
    "open_wall": block_open_wall,
    "attack": block_attack,
    "damage": block_damage,
    "extra_damage": block_damage,
    "half_damage": block_half_damage,
    "sustainer_damage": block_sustainer_damage,
    "condition": block_condition,
    "remove_condition": block_remove_condition,
    "reaction_denied": lambda ctx, e: block_reaction_denied(ctx, e),
    "on_success": block_on_success,
    "mark": block_mark,
    "spend_mark": block_spend_mark,
    "if_marked": block_if_marked,
    "if_at_least": block_if_at_least,
    "if_not_marked": block_if_not_marked,
    "forced_movement": block_forced_movement,
    "movement": block_movement,
    "remaining_movement": block_remaining_movement,
    "another_action": block_another_action,
    "teleport": block_movement,
    "temp_hp": block_temp_hp,
    "healing": block_healing,
    "ac_bonus": block_ac_bonus,
    "attack_modifier": block_attack_modifier,
    "speed": block_speed,
    # A temporary reduction of one resource's listed cost (combat/cost_reductions.py).
    "cost_reduction": block_cost_reduction,
    "add_support": block_add_support,
    "resistance": block_resistance,
    "immunity": block_resistance,
    "vulnerability": block_vulnerability,
    "cleave": block_cleave,
    "vex": block_vex,
    "recover_weapon": block_recover_weapon,
    "escape_grapple": block_escape_grapple,
    "release_grapple": block_release_grapple,
    "weapon_method": block_weapon_method,
    "method_landed": method_landed,
    "choose_method": block_choose_method,
    "forgo_attacks": block_forgo_attacks,
    "ignore_oa_from_target": block_ignore_oa_from_target,
    "sweep": block_sweep,
    "take_weapon": block_take_weapon,
    "grab_improvised": block_grab_improvised,
    "healing_reduction": block_healing_reduction,
    "suppress_resistance": block_suppress_resistance,
    # Read from the action itself when its damage lands (combat/typed_reactions.py _resistance_ignored).
    "ignore_resistance": lambda ctx, effect: None,
    # A passive "when X happens" declaration, compiled into a passive row and read by
    # combat/typed_reactions.on_event. Using the ability that carries it is not using the rider.
    "on_event": lambda ctx, effect: None,
    # A passive "0 damage on a success, half on a failure" answer to your own
    # saving throw, compiled into a generic save row and read by
    # combat/typed_reactions._offer_save_damage_scale; block_save applies its receipt. As an effect
    # it is the same answer for one's own save as it is rolled, or for another creature whose save failed.
    "save_damage_scale": block_save_damage_scale,
    "advantage": block_advantage,
    "disadvantage": block_advantage,
    "gain_resource": block_gain_resource,
    "spend_resource": block_spend_resource,
    # R6: reaction effects; hold_at_1hp and redirect_damage_to_self are read by the reaction
    # hook that runs them (combat/typed_reactions.py) and do nothing on their own.
    "negate_attack": block_negate_attack,
    "reaction_move": block_reaction_move,
    "opportunity_attack": block_opportunity_attack,
    "set_outcome": block_set_outcome,
    "summon": block_summon,
    "zone": block_zone,
    "wall_breach": block_wall_breach,
    "drop_item": block_drop_item,
    "shape_zone": block_shape_zone,
    "toggle_augment": block_toggle_augment,
    "open_the_gate": block_open_the_gate,
    # One Crack on a held weapon, and the answer that stops one (combat/item_uses.py).
    "crack": lambda ctx, effect: block_crack(ctx, effect),
    "prevent_condition": block_prevent_condition,
    "prevent_crack": lambda ctx, effect: block_prevent_crack(ctx, effect),
    "stance": block_stance,
    "deny_temp_hp": block_deny_temp_hp,
    "strip_temp_hp": block_strip_temp_hp,
    "deny_invisible": block_deny_invisible,
    "deny_reactions_against": block_deny_reactions_against,
    "toggle_overdraw": block_toggle_overdraw,
    "hide": block_hide,
    "search": block_search,
    "pickup_item": block_pickup_item,
    "command_summons": block_command_summons,
    "counter_technique": block_counter_technique,
    "hold_at_1hp": _hold_above_current,
    "redirect_damage_to_self": lambda ctx, effect: None,
    "defer_damage": lambda ctx, effect: None,  # combat/deferred_damage.py
    "clear_held_harm": block_clear_held_harm,
    "critical_becomes_normal": lambda ctx, effect: None,  # typed_reactions.offer_critical_hit
    "redirect_attack": lambda ctx, effect: None,  # combat/attack_declaration.py take_the_attack
    "damage_reroll": damage_reroll,
}


# Effect types that still run when every aimed creature was missed (the square is empty): the attack's own
# accounting, and a movement grant (move_then_attack) that moves the user toward the remembered square.
EMPTY_AIM_EFFECTS = frozenset({'attack', 'move_then_attack'})


def run_effects(ctx: Context, effects: list[dict[str, Any]]) -> None:
    from .action_geometry import attack
    from .shot_geometry import attack_scope
    # Delayed consequences retain their original attribution while resolving
    # without treating the absent source as taking a new action.
    previous = getattr(ctx.engine, "_effect_resolution_mode", "ordinary")
    ctx.engine._effect_resolution_mode = ctx.effect_resolution
    try:
        with (_defeat_chain(ctx), _moment_scope(ctx), attack(ctx.engine, ctx.actor, ctx.source),
              attack_scope(ctx.engine, ctx.actor, ctx.source)):
            _collect_effects_in_chain(ctx, effects)
    finally:
        ctx.engine._effect_resolution_mode = previous


def _collect_effects_in_chain(ctx: Context, effects: list[dict[str, Any]]) -> None:
    from .hit_settlement import collect_effects
    collect_effects(ctx, effects, lambda rows: _run_effects_in_chain(ctx, rows),
                    lambda rows: run_effects(ctx, rows))


def _run_effects_in_chain(ctx: Context, effects: list[dict[str, Any]]) -> None:
    """Resolve in order; before_recovery precedes a recovery such as regeneration."""
    from .paid_relocation import causal_scope, take_effect

    expire_marks(ctx.engine)
    folded: set[int] = set()  # Temporary HP rows already granted as a term of an earlier row's sum (_fold_temp_hp)
    for effect in effects:
        with ExitStack() as ownership:
            receipt = take_effect(ctx.engine, effect)
            if receipt is not None:
                ownership.enter_context(causal_scope(ctx.engine, receipt))
            if ctx.engine.state.terminal_result is not None and not getattr(ctx.engine, "_final_rider_active", False):
                return
            if not isinstance(effect, dict):
                ctx.rider(str(effect))
                continue
            if ctx.missed_target_ids and not ctx.targets and effect.get('type') not in EMPTY_AIM_EFFECTS and effect.get('applies_to') != 'self':
                continue  # an empty aim has no recipient; explicit user effects and attack-use accounting remain
            if id(effect) in folded:
                continue
            from .effect_eligibility import eligible, modifier_gate
            if not eligible(ctx, effect, include_deferred=True):
                continue
            if isinstance(effect.get("bypass_temporary_hp"), str):
                effect = {**effect, "bypass_temporary_hp": bool(active(ctx.engine, ctx.actor, effect["bypass_temporary_hp"]))}
            if effect.get("deferred"):
                # A later trigger is not an effect of using the ability.
                if effect.get("type") == "extra_damage" and require_on_hit(effect, ctx.source) is not None:
                    _register_on_hit(ctx, effect)
                elif effect.get("type") in ("gain_resource", "mark", "spend_resource", "spend_mark"):
                    _register_watch(ctx, effect)
                continue
            # A modifier limited to once per turn (or round) adds its effects the first time only; every
            # effect of one activation shares the gate (combat/factory_compiler.py sets modifier_once).
            gate = effect.get("modifier_once")
            if effect.get(MARK) and effect["type"] == "healing":
                from .typed_reactions import on_event
                for subject in effect_subjects(ctx, effect, harmful=False):
                    on_event(ctx.engine, {"kind": "before_recovery", "actor": ctx.actor, "subject": subject, "source_id": ctx.source})
            if _effect_refused(ctx, effect):
                continue
            if gate:
                # The turn flag stops later uses this turn; the tuple key (not copied between hits) lets the
                # rest of this one application through.
                modifier_gate(ctx.engine, ctx.actor, effect, spend=True)
                ctx.damage_cache[("modifier_once", gate)] = True
            if effect.get("type") == "extra_damage" and not effect.get("kept"):
                effect = _extra_or_else(ctx, effect)
            if effect.get("deed") and effect["type"] == "object_damage" and "_object" in ctx.damage_cache:
                from .dao_image import strike
                strike(ctx, effect, [])
                continue
            block = BLOCKS.get(effect.get("type"))
            if block is None:
                from .effect_kinds import EFFECTS

                block = EFFECTS.get(effect.get("type"))
                if block is None:
                    continue  # a row that says something about its ability: another module reads it (a puppet's own Reactions, talents that work in an area)
            if effect.get("type") == "temp_hp":
                effect = _fold_temp_hp(ctx, effects, effect, folded)
            # Named modifier packets retain their attribution through save branches.
            # Do not change a plug-in's action source: placement/menu handlers may
            # need the actual catalog action to look up their triggering attack.
            packet = ctx.with_source(f"passive:{effect['source_modifier']}") if effect.get("source_modifier") and effect.get("type") in {
                "damage", "extra_damage", "save"} else ctx
            with ExitStack() as scopes:
                # Attack blocks also have direct callers (granted attacks). They own
                # the same general scope inside block_attack, exactly once.
                for scope in ([] if effect.get("type") == "attack" else _effect_scopes(packet, effect)):
                    scopes.enter_context(scope)
                from .typed_reactions import dispatch
                previous_scope = getattr(packet, "area_harmful_scope", None)
                packet.area_harmful_scope = harmful_effect_scope(
                    packet.typed.get("area") or {}, effect, inherited=previous_scope)
                before = _laid(packet) if effect.get("repeat_save") or effect.get("parent_condition") else None
                try:
                    dispatch(block, packet, effect)  # an interrupted Reaction's block contributes nothing
                finally:
                    packet.area_harmful_scope = previous_scope
                if before is not None:
                    _ends_together(packet, effect, before)
            if effect.get("source_feature") and ctx.target is not None:
                from .typed_numbers import authority_mechanics
                feature = authority_mechanics().get(effect["source_feature"]) or {}
                if feature.get("name"):
                    named_hit_method(ctx, ctx.target, feature["name"])
            from .falling import settle
            settle(ctx.engine, ctx.source, ctx.intent)


def placed_at_aim(area: dict[str, Any] | None) -> bool:
    """Whether a line or cone is laid down at the point its user aims at rather than running out from them.

    A printed Range longer than the shape's own length is a placement range, not a length: Earthbind Line is
    "Range: 60 feet ... Area: 20-foot line", so the 20-foot line starts at the chosen point and runs on away from
    its user. combat/factory_compiler.py ``_aimed_area`` marks such a row's area ``placed``; the flag is absent on
    every other area (an aura, an emanation, and a line whose own length is its range), which keeps running from
    its user exactly as before."""
    return bool(area) and area.get("shape") in ("line", "cone") and bool(area.get("placed"))


def aim_gives_direction(area: dict[str, Any] | None, vertex: Any, aim: Any) -> bool:
    """Whether an area aimed from ``vertex`` at ``aim`` can be drawn at all.

    This is the one place that decides what a line or cone does when the aim point sits on
    its user's own square. A line and a cone are paths, so they need a direction to run in,
    and a point on the caster's own square gives none -- there is no printed rule that says
    which way a 20-foot line laid down under your own feet should run. So that aim is not a
    placement the shape can make: ``combat/zones.py`` leaves the choice out of what
    the fighter is offered, and the action is refused before any Stamina, CP, action or turn
    is spent (``Gate2Engine.execute_intent`` rejects a candidate that is not legal before it
    reaches ``_spend_costs``). Preview, the AI's scoring and persistent zones agree because
    they all read the same geometry, which returns no squares for such an aim.

    Every other aim is unaffected: another square than the user's own -- for a ``placed``
    shape (``placed_at_aim``) or one that runs out from its user -- and every shape that is
    not a line or a cone (a sphere, a cube, an emanation, an aura) is drawable as before.
    """
    if not area or area.get("shape") not in ("line", "cone") or vertex is None or aim is None:
        return True
    return (int(vertex.x), int(vertex.y), int(vertex.z)) != (int(aim.x), int(aim.y), int(aim.z))


def _line_ray(engine: Any, vertex, aim, area: dict[str, Any] | None) -> tuple[Any, tuple[float, float, float]] | None:
    """The point a line or cone starts at and the unit direction it runs in, in feet, or None when the caster and
    the aim point coincide (no facing to project onto; ``aim_gives_direction`` is the one policy that says such an
    aim is not a legal choice). A ``placed`` shape starts at the aim point and runs on away
    from the user; every other line and cone starts at its user and runs through the aim point."""
    square = engine.grid.square_size_ft
    direction = tuple((b-a) * square for a, b in zip((vertex.x, vertex.y, vertex.z), (aim.x, aim.y, aim.z)))
    length = math.sqrt(sum(value * value for value in direction))
    if length <= 0:
        return None
    start = aim if placed_at_aim(area) else vertex
    return start, tuple(value / length for value in direction)


def _area_targets(engine: Any, actor: ActorState, center, area: dict[str, Any], *, include_self: bool = False, typed: dict[str, Any] | None = None, actors=None) -> list[ActorState]:
    """Shape-aware area membership: sphere/cylinder/emanation are a radius
    around the aim point; cube/square is a block with the printed side length (see in_area);
    line and cone project onto the caster -> aim-point ray (a 120-foot line no longer catches
    everyone within 120 feet in every direction).

    ``typed`` supplies the effects whose recipient sets make up the roster. Cones/lines never
    take in their user or the friend they start from; a foe whose space they start from is hit. Other geometry-only queries keep the
    full roster; explicit self effects use their separate path.
    ``actors`` is an explicit query-only roster used by AI placement estimates.
    Execution omits it and always resolves against the real fight roster.
    """
    if typed is not None:
        area = _scoped_area(engine, area, typed.get("effects"), typed)
    include_self = include_self or bool(area.get("include_self"))
    emitter = engine.state.actors.get((record_for(engine, actor) or {}).get("id"))
    emitters = {one.entity_id for one in (actor, emitter) if one and one.team_id == actor.team_id} if origin_shape_excludes_user(area) else ()
    origin = point(engine, actor)
    size = int(area.get("size_ft") or 0)
    shape = area.get("shape") or "sphere"
    aim = center if center is not None else origin
    roster = engine.state.actors.values() if actors is None else actors
    from .dao_image import covered
    roster = (other for other in roster if not covered(engine, actor, other))
    # Geometry-only queries use the full roster. Harmful action queries carry a
    # scoped area from compilation or the typed argument above.
    recipients = area.get("recipients", rules()["defaults"].get("area_targets", "all"))

    if shape == "wall":  # a wall raised across the user's line through the aim point (combat/zones.py)

        cells = set(wall_cells_for(engine, actor, aim, size, int(area.get("thick_ft") or 5)))  # the points its user laid out (docket)
        return [other for other in roster
                if other.active and (other.entity_id != actor.entity_id or include_self or (recipients == "all" and not area.get("exclude_self"))) and _area_recipient_matches(engine, actor, other, recipients, include_self=include_self)
                and engine._footprint_intersects(other, cells)]

    # One direction and obstruction test for the whole roster at this aim.
    if area.get("spreads"):
        def covers(other):
            return actor_in_area(engine, other, origin, aim, area)
    else:
        inside = _area_test(engine, origin, aim, area)

        def covers(other):
            return any(map(inside, actor_positions(engine, other)))

    return [
        other for other in roster
        if other.active and other.entity_id not in emitters and (
            other.entity_id != actor.entity_id or include_self or (recipients == "all" and not area.get("exclude_self")))
        and _area_recipient_matches(engine, actor, other, recipients, include_self=include_self)
        and covers(other)
        and (aim == origin or not _left_out(engine, actor, other))
    ]


def _left_out(engine: Any, actor: ActorState, other: ActorState) -> bool:
    """A rule's ``closed_areas``: whoever it is ``closed_to`` cannot place an area so that it takes in this creature either."""
    rules = invariant_query(engine, ('closed_areas', id(other.conditions)),
                            lambda: [rule for rule in condition_rules(other) if rule.get("closed_areas")],
                            refs=(other.conditions,))
    return any(_in_state(engine, other, actor, rule["closed_to"]) for rule in rules)


def _area_recipient_matches(engine: Any, actor: ActorState, other: ActorState, recipients: str, *, include_self: bool = False) -> bool:
    """Apply reviewed recipient scopes; unknown values fail closed to enemies."""
    if recipients in ("hostile", "enemies_in_area"):
        return is_foe(engine, actor, other)
    if recipients in ("allies", "allies_in_area"):
        return is_friend(engine, actor, other) and (include_self or other.entity_id != actor.entity_id)
    if recipients in ("all", "creatures_in_area"):
        return True
    return is_foe(engine, actor, other)


def _clear_line(engine: Any, origin, position) -> bool:
    """Areas stop at walls ("The darkness ... cannot extend through walls"): a square is in an area only
    if the straight line from the area's point of origin to it crosses no square that blocks movement -- a wall drawn on
    the map or a solid wall raised in the fight (combat/zones.py sync_walls lays those on the grid). The wall's own
    squares are not in it."""
    roof_blocked = getattr(engine.grid, "roof_ray_blocked", None)
    if roof_blocked is not None and roof_blocked(origin, position):
        return False
    blocked = getattr(engine.grid, "blocked", None)
    if not blocked:
        return True
    known = answers(engine.grid)
    key = ("clear", origin.x, origin.y, origin.z, position.x, position.y, position.z)
    if key not in known:
        known[key] = not (engine.grid.terrain_at(position, "BLOCKED") and key[1:4] != key[4:]) and not any(
            engine.grid.terrain_at(cell, "BLOCKED") for cell in engine.grid.effect_ray_cells(origin, position)[1:-1])
    return known[key]


def _spread(engine: Any, origin, cells: tuple, *, grid=None) -> tuple:
    """An area that "spreads around corners" (Darkness): the squares of its shape it can reach from its center square by
    square without crossing a wall (a diagonal step does not squeeze between two walls)."""
    grid=engine.grid if grid is None else grid
    blocked = getattr(grid, "blocked", None)
    if blocked and (origin.z or grid.finite_heights):
        blocked = {cell for cell in blocked if grid.terrain_at((*cell, origin.z), "BLOCKED")}
    if not blocked:
        return cells
    allowed = {(cell.x, cell.y) for cell in cells} - blocked
    start = (origin.x, origin.y)
    if start not in allowed:
        return tuple(cell for cell in cells if (cell.x, cell.y) in allowed and _clear_line(engine, origin, cell))
    seen, queue = {start}, [start]
    while queue:
        x, y = queue.pop()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nxt = (x + dx, y + dy)
                if nxt in seen or nxt not in allowed or (dx and dy and (x + dx, y) in blocked and (x, y + dy) in blocked):
                    continue
                seen.add(nxt)
                queue.append(nxt)
    return tuple(cell for cell in cells if (cell.x, cell.y) in seen)


def in_area(engine: Any, vertex, aim, position, area: dict[str, Any]) -> bool:
    """Whether a square is in an area aimed from ``vertex`` at ``aim``. A sphere, cylinder or emanation is round:
    a square is in it
    when its centre lies within the three-dimensional radius of the aim point's centre (feet). A cube or square is the square block around the aim
    point; a line or cone runs from the user through the aim point, or starts at
    the aim point when the reviewed area is marked placed. Cube/square bounds include
    the negative edge and exclude the positive edge: even square counts have no centre square,
    so the aim selects the positive-side middle square (the same tie-break as wall_cells).
    Odd square counts retain their symmetric footprint. This shared membership feeds targets,
    area_cells previews and persisted zones; radius and ray shapes keep their own geometry."""
    # Not through a wall (_clear_line); an area that spreads around corners is walked square by square in area_cells.
    return _area_test(engine, vertex, aim, area)(position)


def _area_test(engine, vertex, aim, area):
    inside = _in_shape(engine, vertex, aim, area)
    if area.get("spreads"):
        return inside
    origin = _shape_origin(vertex, aim, area)
    return lambda cell: inside(cell) and _clear_line(engine, origin, cell)


class _Cell(NamedTuple):
    """A map cell as plain numbers, for shape tests over a whole block of cells."""
    x: int
    y: int
    z: int


def _shape_origin(vertex, aim, area: dict[str, Any]):
    """A line or cone runs out from its user, and a ``placed`` one from the point it was laid down at; every other
    shape stands around its aim point."""
    return vertex if area.get("shape") in ("line", "cone") and not placed_at_aim(area) else aim


def _in_shape(engine: Any, vertex, aim, area: dict[str, Any]) -> Callable[[Any], bool]:
    """The test whether a square's centre lies in this shape (walls aside; see in_area)."""
    size = int(area.get("size_ft") or 0)
    shape = area.get("shape") or "sphere"
    square = engine.grid.square_size_ft
    ax, ay, az = aim.x, aim.y, aim.z
    if shape in ("cube", "square"):
        return lambda p: all(-size / 2 <= offset * square < size / 2 for offset in (p.x - ax, p.y - ay, p.z - az))
    if shape == "cylinder" and area.get("height_ft") is not None:
        # Explicit cylinders use a radius on the ground plane and a height
        # above the aim plane. Missing height retains sealed legacy geometry.
        height = int(area["height_ft"])
        return lambda p: math.hypot(p.x - ax, p.y - ay) * square <= size + 1e-9 and 0 <= (p.z - az) * square < height
    if shape not in ("line", "cone"):
        return lambda p: math.hypot(p.x - ax, p.y - ay, p.z - az) * square <= size + 1e-9
    ray = _line_ray(engine, vertex, aim, area)
    if ray is None:
        return lambda p: False  # user and aim point coincide: no direction
    start, (dx, dy, dz) = ray
    sx, sy, sz = start.x, start.y, start.z
    half_width = float(area.get("width_ft") or 5.0) / 2 if shape == "line" else None
    if area.get("to_aim") or area.get("end_at_aim"):  # stop at the aim or include its surrounding squares
        size = min(size, math.dist((sx, sy, sz), (ax, ay, az)) * square + (0 if area.get("end_at_aim") else 5))
    # A cone begins beyond its point of origin; creature-wide recipient
    # wording cannot put its caster into the emitted cone. Placed cones
    # use the same rule at their actual vertex. An explicit include_origin
    # geometry choice can include it; broad include_self recipient metadata
    # is not that choice. Lines retain their existing origin behavior.
    from_start = shape == "line" or bool(area.get("include_origin"))

    def inside(p) -> bool:
        x, y, z = (p.x - sx) * square, (p.y - sy) * square, (p.z - sz) * square
        along = x * dx + y * dy + z * dz
        if along < 0 or (along == 0 and not from_start):
            return False
        across = math.sqrt(max(0.0, x * x + y * y + z * z - along * along))
        return across <= (along * 0.5 if half_width is None else half_width) and engine.grid.distance_ft(start, p) <= size
    return inside


@lru_cache(maxsize=20_000)
def _square(x: int, y: int, z: int) -> Position:
    return Position(x=x, y=y, z=z)


def _squares_around(engine: Any, vertex, aim, area: dict[str, Any]) -> tuple[range, range]:
    """The columns and rows of the map a shape can touch."""
    size = int(area.get("size_ft") or 0)
    reach = size // engine.grid.square_size_ft + 1
    origin = _shape_origin(vertex, aim, area)
    west = east = origin.x
    north = south = origin.y
    ray = _line_ray(engine, vertex, aim, area) if area.get("shape") in ("line", "cone") else None
    if ray is None:
        west, east, north, south = west - reach, east + reach, north - reach, south + reach
    else:  # only the squares along its way: from its start to its far end, and its width around both
        (dx, dy, dz), beside = ray[1], (size if area["shape"] == "cone" else float(area.get("width_ft") or 5.0) / 2) / engine.grid.square_size_ft + 1
        far = reach / max(abs(dx), abs(dy), abs(dz))
        west, east = (math.floor(min(0, dx * far) - beside) + west, math.ceil(max(0, dx * far) + beside) + east)
        north, south = (math.floor(min(0, dy * far) - beside) + north, math.ceil(max(0, dy * far) + beside) + south)
    return range(max(0, west), min(engine.grid.width, east + 1)), range(max(0, north), min(engine.grid.height, south + 1))


def area_cells(engine: Any, vertex, aim, area: dict[str, Any], *, include_altitude: bool = False) -> tuple[Position, ...]:
    """Cells in the area; opt into altitude layers for three-dimensional placement.

    The default retains the sealed aim-plane projection used by existing zones.
    """
    reach = int(area.get("size_ft") or 0) // engine.grid.square_size_ft + 1
    origin, in_shape = _shape_origin(vertex, aim, area), _in_shape(engine, vertex, aim, area)
    xs, ys = _squares_around(engine, vertex, aim, area)
    zs = range(max(0, origin.z - reach), origin.z + reach + 1) if include_altitude else (aim.z,)
    # A diagonal line touches only a narrow band in each row of its bounding box.
    # The horizontal cross product cannot exceed the full perpendicular distance.
    ray = _line_ray(engine, vertex, aim, area) if area.get("shape") == "line" else None
    if ray and ray[1][1]:
        dx, dy, _ = ray[1]
        half = float(area.get("width_ft") or 5.0) / (2 * engine.grid.square_size_ft * abs(dy))

        def columns(y):
            middle = origin.x + (y - origin.y) * dx / dy
            return range(max(xs.start, math.floor(middle - half)), min(xs.stop, math.ceil(middle + half) + 1))
    else:
        def columns(y):
            return xs
    inside = (cell for z in zs for y in ys for x in columns(y) if in_shape(cell := _Cell(x, y, z)))
    if not area.get("spreads") and not area.get("levels"):
        hidden = walled_off(engine.grid, origin) if getattr(engine.grid, "blocked", None) else lambda cell: False
        roof = getattr(engine.grid, "roof_ray_blocked", None)
        inside = (cell for cell in inside if (_clear_line(engine, origin, cell) if cell.z != origin.z else
                  not hidden(cell) and not (roof and roof(origin, cell))))
    cells = tuple(_square(*cell) for cell in inside)
    if area.get('spreads'):
        grid=engine.grid
        if area.get('opening_width_milliinch') is not None:
            from .opening_passage import grid_with_minimum
            grid=grid_with_minimum(engine,area['opening_width_milliinch'])
        return _spread(engine,origin,cells,grid=grid)
    return cells


ACTIVE_ABILITY = CONDITION_PREFIX + "active_ability"
_CHANGES = {"CONDITION_APPLIED", "MODIFIER_APPLIED", "ZONE_CREATED", "SUMMON_CREATED", "CONCENTRATION_STARTED"}


def _mark_lasting_ability(ctx: Context, first_event: int) -> None:
    """An ability that lasts but does nothing in a fight leaves a marker on its user for as long as it lasts."""
    duration = ctx.typed.get("duration") or {}
    if ctx.typed.get("effects") or str(duration.get("kind") or "instant") in ("instant", "") or not ctx.actor.active:
        return  # only an ability the fight runs nothing for
    if any(event.event_type in _CHANGES and event.source_definition_id == ctx.source for event in ctx.engine.events[first_event:]):
        return  # it put something on the board of its own
    expires = ctx.expires_on()
    if not expires:
        return
    amount, kind = duration.get("amount"), str(duration.get("kind"))
    span = f"{amount} {kind.rstrip('s')}{'s' if amount not in (None, 1) else ''}" if amount else kind.replace("_", " ")
    ctx.engine._apply_condition(ctx.actor, ACTIVE_ABILITY, ctx.source, ctx.actor.entity_id, expires_on=expires,
                                data={"label": f"{ctx.action.display_name} ({span})"})


def activation_reactions(ctx: Context) -> bool:
    """Offer non-weapon activation reactions; return False if countered.

    Both creature and opted-in object deliveries use this before effects.
    ctx.targets contains only creature recipients (empty for an object), so
    bystanders can answer technique_used without inventing creature targets.
    Costs/preparations are already spent by the caller and are not refunded.
    Pending metadata is activation-local and cleared even if a player choice
    pauses resolution; the table replays the activation with their answer.
    """
    from . import typed_reactions
    from .relations import declare_technique

    engine, actor, action, typed = ctx.engine, ctx.actor, ctx.action, ctx.typed
    if not typed_reactions._source_attack_kinds(typed) and not declare_technique(ctx):
        return False
    numbers = typed.setdefault("numbers", {})
    from .technique_interception import frame
    if typed.get("move") and frame(engine, actor.entity_id, action.source_definition_id).get("paid_hp"):
        action = action.model_copy(update={"costs": ()})
    numbers["_cost"] = sum(int(amount) for _resource, amount in action.costs)
    numbers["_cp_cost"] = sum(int(amount) for resource, amount in action.costs
                              if resource in CP_POOLS)
    engine._typed_pending_technique = {"actor": actor.entity_id, "context": ctx,
        "save_dc": published_total(numbers.get("save_dc"), default=10), "action_name": action.display_name,
        "technique": typed.get("option_of") or typed.get("source")}
    engine._typed_countered = False
    try:
        # Capture the original recipients before dispatch: a redirect inside the
        # window replaces ctx.targets, and the replaced creature was the one asked.
        asked = {t.entity_id for t in ctx.targets if t is not None} | {actor.entity_id}
        stood = {t.entity_id: t.position for t in ctx.targets if t is not None}
        typed_reactions.on_technique_start(engine, actor, ctx.targets, typed, ctx.intent)
        # A redirect inside that window may replace ctx.targets with creatures dispatch has not
        # visited yet (a redirected recipient). Every such
        # recipient gets the same declaration window the original target just had; the visited set
        # terminates a redirect cycle (each creature is asked at most once per activation).
        for _ in range(2 * (len(engine.state.actors) + 1)):
            fresh = [t for t in ctx.targets
                     if t is not None and t.entity_id not in asked
                     and t.entity_id in getattr(engine, "typed_actor_ids", set())]
            if not fresh:
                break
            asked.update(t.entity_id for t in fresh)
            for recipient in fresh:
                typed_reactions.on_technique_redirect(engine, actor, recipient, typed, ctx.intent)
        area = typed.get("area") or {}
        if area.get("size_ft"):  # a creature its own Reaction carried out of the area is not struck by it
            start = point(engine, actor)
            aim = ctx.damage_cache.get("_checkpoint_aim") or start
            ctx.targets = [t for t in ctx.targets if t is None or t.position == stood.get(t.entity_id, t.position)
                           or in_area(engine, start, aim, t.position, area)]
        return not getattr(engine, "_typed_countered", False)
    finally:
        engine._typed_pending_technique = None
        engine._typed_countered = False


def _technique_used(ctx: Context) -> None:
    """What follows a use once its effects have resolved, in this order: effects deferred until after the technique
    (effect_kinds.after_technique), a Concentration copy's own clock (concentration_duration), a sense or aura that lasts
    the ability's duration (senses, terrain_materials), a spent free use (free_uses), a rider's changed mounted
    Speed (mounts), a move-then-attack's remainder (move_attack), objects in the area taking its damage (objects), a
    pending technique's roll policies ending (pending_technique), riders after the use (rider_step), a recovered shield
    carried again (shield_training), uses counted against these creatures (factory_compiler's per-target limits), and last, spirit bodies in a
    damaging area (spirit_assets)."""
    from .effect_kinds import finish as after_technique_finish
    from . import motion as move_attack
    from . import technique_interception
    from .concentration import timed_copy
    from .senses import sense_while_active
    from .terrain_materials import aura_switched_on
    from .turn_uses import _spend_the_free_use
    from .mounts import mounted_speed_changed
    from .objects import technique_used as objects_in_area
    from .granted_movement import after_riders
    from .armour import recovered_shield_is_carried
    from .asset_anchor_runtime import areas_damage_assets
    from .factory_compiler import spent_on_these_creatures

    for secondary, targets in ctx.damage_cache.pop("_secondary", ()):
        choices = {key: label for key, label in targets.items() if ctx.engine.state.actors[key].active}
        if choices:
            target, = save_context.pick(ctx.engine, ctx.actor, "secondary", ctx.action.display_name, list(choices), labels=choices,
                                        subject=ctx.actor, optional=False, choose="Choose one damaged target.",
                                        preferred=[key for key in choices if opposed(ctx.engine.state.actors[key], ctx.actor)][:1])
            run_effects(ctx.on_hit_context(ctx.engine.state.actors[target]), [secondary])
    after_technique_finish(ctx)
    timed_copy(ctx)
    sense_while_active(ctx)
    aura_switched_on(ctx)
    _spend_the_free_use(ctx)
    mounted_speed_changed(ctx)
    move_attack.finish(ctx)
    if "attacked:ranged" in ctx.typed.get("opens", ()):
        ctx.actor.turn_flags["opening_misses"] = len(ctx.damage_cache.get("missed_foes", ()))
    if ctx.action.parameters.get("requires_turn_flag") == "attacked:ranged":
        misses = ctx.actor.turn_flags.pop("opening_misses", 0) + len(ctx.damage_cache.get("missed_foes", ()))
        if misses:
            from .typed_reactions import on_event
            on_event(ctx.engine, dict(kind="follow_up_misses", actor=ctx.actor, subject=ctx.actor, amount=misses, source_id=ctx.source))
    if not ctx.damage_cache.get("_objects_struck"):
        objects_in_area(ctx)
    technique_interception.finished(ctx)
    after_riders(ctx)
    recovered_shield_is_carried(ctx)
    spent_on_these_creatures(ctx)
    areas_damage_assets(ctx)


def choose_use_modifier(engine, actor, action, intent, typed):
    """The base price is already paid. Offer only affordable additions, before reactions."""
    from .critical_attacks import price
    from .effect_eligibility import modifier_gate
    from .factory_compiler import _attach
    from .needle import ask, checkpoint_id

    for key, menu in typed["use_modifiers"].items():
        offered = {f"{i}:{j}": (option, payment) for i, option in enumerate(menu["options"])
                   if not modifier_gate(engine, actor, option["effects"][0])
                   for j, payment in enumerate(menu["payments"]) if engine._can_pay(actor, payment)}
        if not offered:
            continue
        labels = {k: f"{o['label']} ({price(p, name_pool=True)})" for k, (o, p) in offered.items()}
        pick = ask(engine, intent, checkpoint_id(engine, "use_modifier", key), actor, "choice:needle.attack_modifier",
                   list(offered), labels=labels, name=menu["name"], feature_id=key, allow_decline=True,
                   prompt=f"Choose an addition to {action.display_name}, or pass to use it alone.")
        if pick:
            option, payment = offered[pick[0]]
            for resource, amount in payment:
                engine._spend_resource(actor, resource, amount, key)
            typed["effects"] = _attach(typed["effects"], copy.deepcopy(option["effects"]), "use")


def resolve_typed(engine: Any, actor: ActorState, target: ActorState | None, action: ActionDefinition,
                  candidate: LegalCandidate, intent: ActionIntent) -> None:
    """An area can override its reach for the user's current size, e.g. ``size_ft_by_size: {"Huge": 40}``.
    ``throw_hand: true`` throws one hand's occupants at the aim before the burst, with Disadvantage on its save."""
    # A local shallow copy: action.parameters["typed"] is the character's persistent,
    # compiled action data, its "numbers" dict often shared by every one of that character's actions
    # (combat/factory_compiler.py). on_technique_start below may adjust attack_bonus/save_dc for this
    # activation only; mutating the shared dicts in place would leak that adjustment into every later
    # use of this (or any other) action.
    from .paid_relocation import preserve_pending
    preserve_pending(engine, "_typed_opened_before")
    preserve_pending(engine, "_typed_pending_technique")
    preserve_pending(engine, "_typed_countered")
    typed = dict(action.parameters.get("typed") or {})
    typed["numbers"] = dict(typed.get("numbers") or {})
    if (loan := typed.get("owner_numbers")) and active(engine, actor, loan["while"]):
        for field in ("attack_bonus", "save_dc"):
            typed["numbers"][field] = max(typed["numbers"][field], loan[field])
    from .alternative_payments import legacy_option_start
    from .settings_service import is_setting_action
    from .prefight import note_activation_start
    from .turn_uses import spend_nick_extra_attack

    if is_setting_action(action):
        # A standing selector only stores its setting. It is not an activation:
        # no technique start, reaction windows, concentration or use accounting.
        run_effects(Context(engine, actor, action, intent, typed, [], None), typed.get("effects") or [])
        return

    # As it starts: an option's cost is rechecked after payment (combat/alternative_payments, True refuses it), the
    # activation's first event is recorded (prefight) and a Nick extra attack spends its shared use
    # (weapon_mastery).
    started = (legacy_option_start(engine, actor, action), note_activation_start(engine, actor, action),
               spend_nick_extra_attack(engine, actor, action))
    if any(started):
        return
    if effects := typed.get("on_payment"):
        run_effects(Context(engine, actor, action, intent, typed, [actor], actor), effects)
    if typed.get("use_modifiers") and not typed.get("variant_of"):
        choose_use_modifier(engine, actor, action, intent, typed)
    area = typed.get("area")
    if area and area.get("size_ft_by_size"):
        from .dynamic_size import current_category
        from .factory_compiler import _grow_area

        size = current_category(engine, actor)
        if size in area["size_ft_by_size"]:
            _grow_area(typed, {"add_area_ft": area["size_ft_by_size"][size] - area["size_ft"]})
            area = typed["area"]
    # A creature-targeted area (Clinging Darkness: "Center an area of Darkness on one
    # creature or object") is centered on the chosen recipient, not on the caster's
    # square. An object recipient arrives with its cell as the destination and keeps
    # the area path below; a creature recipient has no destination, so the chosen
    # target is the area's center.
    creature_centered = action.target_kind == "ANY_CREATURE" and candidate.destination is None
    if area and area.get("size_ft") and not creature_centered:
        from .action_geometry import activate

        if area.get("throw_hand"):
            from .posture import _holds
            from .movement_paths import to_nearest_space
            typed["reaction_save_modes"] = {}
            for who, grip in _holds(engine, actor, one_hand=action.display_name):
                engine._remove_condition_instance(who, grip.instance_id, action.source_definition_id)
                to_nearest_space(engine, who, action.source_definition_id, by=actor, near=candidate.destination)
                typed["reaction_save_modes"][who.entity_id] = "DISADVANTAGE"
        targets = _area_targets(engine, actor, candidate.destination, area, typed=typed)
        if second := (candidate.metadata.get("effect_origin") or {}).get("second"):
            with activate(engine, actor, action.source_definition_id, second):
                others = _area_targets(engine, actor, candidate.destination, area, typed=typed)
            covering = {target.entity_id: [candidate.metadata["effect_origin"]["id"]] for target in targets}
            for other in others:
                if other.entity_id not in covering:
                    targets.append(other)
                covering.setdefault(other.entity_id, []).append(second["id"])
            typed["covering"] = covering
            typed["overlap"] = [key for key, origins in covering.items() if len(origins) > 1]
        if (area.get("shape") or "sphere") not in ("line", "cone", "wall"):
            # What a "toward the center" pull (or an "away from the center" push) is measured from: the point the area is aimed at.
            aim = candidate.destination if candidate.destination is not None else point(engine, actor)
            typed["_area_centre"] = (aim.x, aim.y)
        elif candidate.destination is not None:
            typed["_area_aim"] = (candidate.destination.x, candidate.destination.y)  # where a cone or line is pointed
    else:
        # SELF supplies an implicit actor fallback. A selected creature target,
        # including the user of ANY_CREATURE/ALLY_OR_SELF, is an actual recipient.
        explicit_self = action.target_kind != 'SELF' and actor.entity_id in candidate.target_ids
        targets = [target] if target is not None and (target is not actor or explicit_self) else []
    from .target_knowledge import location_missed
    missed_target_ids = tuple(subject.entity_id for subject in targets
                              if location_missed(engine, actor, subject, action.source_definition_id))
    targets = [subject for subject in targets if subject.entity_id not in missed_target_ids]
    if typed.get("requires_hearing"):
        # "Creatures that can hear you" (Iron Voice, Heaven-Silencing Word): a Deafened one is not reached.
        from .speech import can_hear_from
        targets = [row for row in targets if can_hear_from(engine, actor, row, action.source_definition_id)]
    engine._typed_opened_before = None  # action-local guard bookkeeping
    ctx = Context(engine, actor, action, intent, typed, targets, targets[0] if len(targets) == 1 else None,
                  missed_target_ids=missed_target_ids)
    aim_at(ctx, candidate.destination)
    # Plug-ins may resolve an opted-in recipient decision here. The final
    # action-local roster must be known before target reactions are offered.
    from .recipient_choices import apply as choose_recipients
    choose_recipients(ctx)
    targets = ctx.targets
    if (typed.get("weapon") is None or typed.get("delivered_by")) and not (missed_target_ids and not targets) and (typed.get("prepared_by") or not action.source_definition_id.startswith("system:")):
        # Not a table action (Break free is no technique), nor a plain weapon/unarmed attack (those open ATTACK_DECLARED/ATTACK_MISSED windows of their own
        # via block_attack below): offer technique_targets/technique_used reactions first.
        if not activation_reactions(ctx):
            return
        if ctx.actor is not actor:  # seized mid-cast: whoever seized it uses it from here on
            actor, intent, typed = ctx.actor, ctx.intent, ctx.typed
            candidate = candidate.model_copy(update={"destination": intent.destination})
    targets = ctx.targets
    ctx.target = targets[0] if len(targets) == 1 else None
    if 'cell_placement' in action.parameters:
        from . import cell_placement
        if not cell_placement.legal(engine, actor, action, candidate.destination):
            engine._append_event('PASSIVE_TRIGGERED', action.source_definition_id, actor_id=actor.entity_id,
                payload={'log': f'{action.display_name} fails: the chosen space is unavailable. Any action and resources already spent are not refunded.'})
            return
        cell_placement.record(engine, actor, action, candidate.destination)
        ctx.destination = candidate.destination
    aim_at(ctx, candidate.destination)
    if delay := action.parameters.get("delay"):
        from .technique_interception import defer
        return defer(ctx, delay)
    deliver(ctx)


def deliver(ctx: Context) -> None:
    """Resolve the paid, aimed technique, immediately or when its held moment arrives."""
    engine, actor, action, typed = ctx.engine, ctx.actor, ctx.action, ctx.typed
    missed_target_ids = ctx.missed_target_ids
    if action.parameters.get("routes"):
        from .attack_reach import maximum
        from .targeting import through_mark
        limit = maximum(engine, actor, action)
        for recipient in ctx.targets:
            if limit is not None and engine._effect_distance(actor, recipient) > limit and (mark := through_mark(actor, recipient, action)):
                engine._remove_condition_instance(recipient, mark.instance_id, ctx.source)
                ctx.damage_cache["_signature"] = recipient.entity_id
    if (typed.get("duration") or {}).get("concentration"):
        engine._start_concentration(actor, action.source_definition_id)
    if source := action.parameters.get("field_release"):
        from .keyed_fields import charged
        from .state_events import record_zone_update
        field = charged(engine, source)
        field.trigger_profile["released"] = True
        record_zone_update(engine, field)
    first_event = len(engine.events)
    if typed.get("zone_spec") and not missed_target_ids and not any(
            effect.get("type") == "zone" for effect in walk_effects(typed.get("effects"))):
        from . import zones

        zones.create(ctx, typed["zone_spec"])  # e.g. Ashfall, whose text is all area: "The area becomes Ash Terrain"
    # The journal index where this use's own effects begin, so a rule whose printed trigger names
    # something the effect did to several creatures at once (a cone hurting more than one recipient)
    # reads this window instead of guessing which packet came first. It is set for the whole
    # of this use, including nested hit and save rows, and is resolution-local.
    ctx.technique_event_start = first_event
    before, engine._typed_running = getattr(engine, "_typed_running", None), ctx  # event_filters.in_flight
    try:
        with activation_hold(engine, typed):
            effects = typed.get("effects") or []
            if typed.get("unwilling_save") and ctx.target is not None:
                effects = [{"type": "choose_willing", "target_only": True, "range_ft": action.range_ft,
                            "unwilling_save": typed["unwilling_save"], "effects": effects}]
            if typed.get("move"):
                from . import wheel_moves
                move = wheel_moves.begin(ctx, typed["move_source"])
            run_effects(ctx, effects)
            if loan := action.parameters.get("lent_stock"):
                from .living_sources import called
                from .gate2_runtime_models import EconomyKind
                owner, slot = loan
                borrowed = action.model_copy(update={"parameters": {**action.parameters, "stock": slot}, "economy": EconomyKind.NONE})
                called(replace(ctx, actor=engine.state.actors[owner], action=borrowed), first_event)
            if "stock" in action.parameters:
                from .living_sources import called
                called(ctx, first_event)
            if typed.get("move"):
                wheel_moves.finish(ctx, move)
    finally:
        engine._typed_running = before
    _technique_used(ctx)
    from . import unmaking

    unmaking.after_use(ctx, first_event)
    if typed.get("weapon") is None:
        from . import typed_reactions

        typed_reactions.after_technique(engine, actor, {target_id for event in engine.events[first_event:]
                                                          if event.event_type == "DAMAGE_COMMITTED" and event.source_definition_id == action.source_definition_id
                                                          for target_id in event.target_ids})
    if typed.get("seated"):
        typed_reactions.on_own_event(engine, actor, ctx.target, "seated_move", source_id=action.source_definition_id)
    _mark_lasting_ability(ctx, first_event)
    if typed["numbers"].get("_cp_cost"):
        from .cost_reductions import paid

        paid(engine, actor, typed["numbers"]["_cp_cost"], action.source_definition_id)
    if typed.get("weapon") is None:
        from .typed_reactions import on_event

        harm = collections.Counter()
        for event in engine.events[first_event:]:
            if event.event_type == "DAMAGE_COMMITTED" and event.source_definition_id == action.source_definition_id and event.target_ids[0] != actor.entity_id:
                harm[event.target_ids[0], event.payload["damage_type"]] += event.payload["hp_damage"] + event.payload["temporary_hp_absorbed"]
        if harm.total():
            [((struck, kind), most)] = harm.most_common(1)
            on_event(engine, {"kind": "technique_harmed", "actor": actor, "subject": engine.state.actors[struck], "source_id": action.source_definition_id,
                              "damage_type": kind, "amount": most, "reached": {one for one, _kind in harm}, "typed": typed})
        on_event(engine, {"kind": "technique_paid" if typed["numbers"].get("_cp_cost") else "technique_free", "actor": actor,
                          "subject": ctx.target or actor, "source_id": action.source_definition_id,
                          "amount": typed["numbers"].get("_cp_cost"), "resolved": ctx.damage_cache})
    from .paid_relocation import technique_completed
    technique_completed(ctx)




CONDITION_ID = CONDITION_PREFIX + "exhaustion"
MAX_LEVEL = 6


def exhaustion_description(engine: Any, holder: Any, row: dict[str, Any], data: dict[str, Any]) -> dict[str, str] | None:
    if row.get("condition_id") != CONDITION_ID:
        return None
    lvl = int(data.get("level") or 0)
    action = engine.action_catalog.get(row.get("source_definition_id"))
    source_actor = engine.state.actors.get(getattr(action, "owner_id", None))
    return {**({"applied_by": source_actor.display_name} if source_actor is not None else {}),
            "text": (f"Exhaustion{f' level {lvl}' if lvl else ''}: each level reduces d20 Tests (attacks, ability checks and saves) by 2 "
                     "and Speed by 5 feet. At level 6 the creature dies."
                     + (f" {int(data['scene_locked_levels'])} level cannot be prevented, transferred or removed before the scene ends."
                        if int(data.get("scene_locked_levels") or 0) else "")),
            "handling": "The table applies the penalties and defeat at level 6."}


def level(actor: Any) -> int:
    """This actor's current Exhaustion level (0 if none)."""
    for condition in actor.conditions.values():
        if condition.condition_id == CONDITION_ID:
            return int((condition.data or {}).get("level") or 0)
    return 0


def counted_level(actor: Any) -> int:
    """The Exhaustion level its rolls and Speed suffer from: its own, with what holds it higher or lower ("exhaustion_level")."""
    return max(0, level(actor) + condition_exhaustion_level(actor))


def locked_level(engine: Any, actor: Any) -> int:
    """Scene-protected levels shared by mandatory recovery costs and ordinary cures."""
    if engine.state.terminal_result is not None:
        return 0
    return max((int((c.data or {}).get("scene_locked_levels") or 0)
                for c in actor.conditions.values() if c.condition_id == CONDITION_ID), default=0)


def protected_exhaustion(engine: Any, holder: Any, kind: str, row: Any, source: str) -> bool | None:
    """A whole-condition cure removes ordinary levels, retaining the protected cost."""
    if kind == "condition" and row.condition_id == CONDITION_ID and locked_level(engine, holder):
        if level(holder) > locked_level(engine, holder):
            set_level(engine, holder, locked_level(engine, holder), source)
        return False
    return None


def empty_pool_levels(actor: Any) -> int:
    """How many of its levels came from spending a CP pool to 0: ordinary levels leave first."""
    return max((int((c.data or {}).get("empty_pool_levels") or 0) for c in actor.conditions.values() if c.condition_id == CONDITION_ID), default=0)


def set_level(engine: Any, actor: Any, new_level: int, source: str, *, emptied: int = 0) -> None:
    """Replace the Exhaustion condition with a fresh one carrying the new level (a condition's data is never edited in
    place); -5 ft Speed per level rides in "speed_delta" the same as carry.py's
    Encumbered, so _effective_speed picks it up with no engine change. Mid-turn, the bearer's movement left this
    turn moves by the same amount at once (carry.py's own pattern for a Speed change during the actor's own turn)."""
    protected = max(0, min(MAX_LEVEL, locked_level(engine, actor)))
    new_level = max(protected, min(MAX_LEVEL, int(new_level)))
    before = level(actor)
    if new_level == before:
        return
    speed_before = engine._effective_speed(actor)
    old_conditions = list(actor.conditions.items())
    condition_data = {"level": new_level, "speed_delta": -5 * new_level,
                      **({"scene_locked_levels": protected} if protected else {})}
    if emptied := min(new_level, empty_pool_levels(actor) + emptied):
        condition_data["empty_pool_levels"] = emptied
    if protected:
        # Apply before replacing the old row: ordinary prevention of a later,
        # unrelated Exhaustion increase must not erase the protected cost.
        old_ids = set(actor.conditions)
        engine._apply_condition(actor, CONDITION_ID, source, actor.entity_id, expires_on="UNTIL_REMOVED",
                                data=condition_data, unavoidable=bool(new_level < before))
        if set(actor.conditions) <= old_ids:
            return
    for iid, condition in old_conditions:
        if condition.condition_id == CONDITION_ID:
            del actor.conditions[iid]
            engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": CONDITION_ID, "instance_id": iid})
    if new_level and not protected:
        engine._apply_condition(actor, CONDITION_ID, source, actor.entity_id, expires_on="UNTIL_REMOVED",
                                data=condition_data)
    from .movement_budget import speed_changed
    speed_changed(engine, actor, engine._effective_speed(actor) - speed_before, source)
    if new_level >= MAX_LEVEL and actor.active:
        engine._defeat(actor, source)  # 2024: a creature that reaches its 6th level of Exhaustion dies
        engine._check_victory()


def add(engine: Any, actor: Any, amount: int, source: str) -> None:
    """Give ``actor`` ``amount`` more levels of Exhaustion (never below 0, never above 6); other Aspects' plug-ins
    (Wrestling's Choke Hold, currently a GM-only rider) can call this once their owner wants it automated too."""
    if actor.active and amount:
        set_level(engine, actor, level(actor) + int(amount), source)


def _apply_exhaustion_effect(ctx: Any, effect_row: dict[str, Any]) -> None:
    """A typed effect ``{"type": "exhaustion", "amount": 1, "applies_to": "self"}`` (a Forged Technique's Exhausting
    Drawback, combat/forged.py mechanic_for) or "target" for a talent that inflicts it directly on a hit or a failed
    save (none yet; the shape is here for whoever needs it)."""
    harmful = effect_row.get("applies_to", "self") != "self"
    for subject in effect_subjects(ctx, effect_row, harmful=harmful):
        if subject is not None:
            before = level(subject)
            amount = int(effect_row.get("amount") or 1)
            if effect_row.get("spares_empty_pool"):  # "1 level of non-0-CP Exhaustion"
                amount = max(amount, empty_pool_levels(subject) - before)
            add(ctx.engine, subject, amount, ctx.source)
            if level(subject) > before:
                from .typed_reactions import after_condition
                after_condition(ctx, "exhaustion", subject)


def _exhaustion_save_penalty(ctx: Any, subject: Any, ability: str, named: set[str]) -> dict[str, Any] | None:
    lvl = counted_level(subject)
    return {"bonus": -2 * lvl} if lvl else None


def _exhaustion_attack_penalty(ctx: Any, actor: Any) -> int | None:
    lvl = counted_level(actor)
    return -2 * lvl if lvl else None


def _exhaustion_check_penalty(ctx: Any, actor: Any) -> int | None:
    lvl = counted_level(actor)
    return -2 * lvl if lvl else None


def release_dependents(engine, event_type, kwargs):
    reconcile(engine)


def reconcile_turn(engine, actor):
    # Duration sweeps precede this hook. Their nested removals suppress event
    # hooks, so reconcile again before the next actor can act.
    reconcile(engine)


def reconcile(engine):
    """Release orphan links and descendants using persisted condition IDs only.

    Event checkpoints also recover parents removed inside another event hook;
    turn checkpoints cover the duration sweep inside the turn event guard.
    Unlinked conditions (including legacy holds) are never changed. A stop
    condition stamped ``ends_with_instance`` by parent_instance_id ends with
    its parent instance the same way a linked hold ends with its parent hold.
    A benefit held down with a condition comes back when that ends.
    """
    from . import effect_endings

    while True:
        live = {iid for actor in engine.state.actors.values() for iid in actor.conditions}
        children = [(actor, iid, c) for actor in engine.state.actors.values()
                    for iid, c in actor.conditions.items()
                    if c.data.get("ends_with_instance") and c.data["ends_with_instance"] not in live]
        for actor in engine.state.actors.values():
            for mid, modifier in list(actor.modifiers.items()):
                # a nested reconcile (the removal event's own hook) may have released it already
                if modifier.ends_with_instance and modifier.ends_with_instance not in live and actor.modifiers.pop(mid, None):
                    engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=modifier.source_actor_id, target_ids=(actor.entity_id,),
                                         payload={"modifier_id": mid, "reason": "PARENT_CONDITION_ENDED"})
            for row in actor.turn_flags.get(effect_endings.SUPPRESSED_FLAG) or []:
                if row.get("ends_with_instance") and row["ends_with_instance"] not in live:
                    effect_endings.restore_suppressed(engine, actor, row)
        if not children:
            break
        for actor, iid, condition in children:
            if actor.conditions.pop(iid, None) is None:
                continue  # a nested reconcile (the removal event's own hook) already released it: a parent with several holds
            engine._append_event("CONDITION_REMOVED", condition.source_definition_id,
                                 actor_id=condition.source_actor_id, target_ids=(actor.entity_id,),
                                 payload={"instance_id": iid, "condition_id": condition.condition_id,
                                          "reason": "PARENT_CONDITION_ENDED"})



def if_near_protected(ctx: Any, effect: dict[str, Any]) -> None:

    protected = ctx.engine.state.actors.get(ctx.typed.get("protects")) or ctx.actor
    if ctx.target is not None and ctx.engine._distance_actor_to_actor(protected, ctx.target) <= int(effect["distance_ft"]):
        run_effects(ctx, effect.get("effects") or [])


# The ``damage_recipient_effects`` typed effect: nested rows run on the actual protected self/ally.
#



def damage_recipient_effects(ctx: Any, row: dict[str, Any]) -> None:
    """Opt-in defensive follow-ups for the actual protected self/ally.

    Generic bystander reactions snapshot ``protects``; the self-damage path
    protects the reactor. Nested rows use ordinary explicit target semantics,
    rather than searching for another ally. No unstamped saved row changes.
    """
    if row.get("paid_with") and not ctx.typed["payment"].get(row["paid_with"]):
        return
    subject = ctx.engine.state.actors.get(ctx.typed.get("protects") or ctx.actor.entity_id)
    if subject is None:
        return
    inner = replace(ctx, target=subject, targets=[subject], typed={**ctx.typed, "protects": subject.entity_id})
    run_effects(inner, row.get("effects") or [])


# General explicit damage declaration before a save or another consequence.
#
# Typed actions place declare_damage_type before their save. The declaration is
# activation-local, shared by full/half damage, and never consults hidden target
# defenses. Manual/Ask owners use the normal transactional choice checkpoint;
# automatic actors use the source's first legal type. Used by Last-Inch Palm.
KEY = "declared_damage_type"


def declare(ctx, row):
    from . import needle
    kinds = list(dict.fromkeys(str(k).upper() for k in row["damage_types"]))
    if not kinds:
        raise ValueError("A damage declaration needs legal types")
    target = ctx.target or next(iter(ctx.targets or []), None)
    target_name = target.display_name if target is not None else "the declared targets"
    selected = needle.ask(ctx.engine, ctx.intent,
        needle.checkpoint_id(ctx.engine, "DAMAGE_DECLARATION", ctx.source), ctx.actor,
        "choice:needle.damage_declaration", kinds, labels={k: k.title() + " damage" for k in kinds},
        prompt=f"{ctx.action.display_name}: choose the damage type for {target_name} before its saving throw.",
        name=ctx.action.display_name, target_id=getattr(target, "entity_id", None))
    ctx.damage_cache[(KEY, ctx.source)] = selected[0] if selected else kinds[0]


def declared_type(ctx, kinds, targets):
    selected = ctx.damage_cache.get((KEY, ctx.source))
    return selected if selected in kinds else None


# Shared source-restraint escape resolution and grapple-qualified riders, without controller changes.
#
# ``action_restraint`` applies ordinary Restrained with an ``action_escape``
# record carrying the printed ability and DC. Every affected character has an
# Action to attempt each represented escape; candidate filtering keeps it off
# the menu otherwise. A success removes only the chosen source's instance.
# ``unless_grappling_user`` runs its nested effects only when the subject is not
# currently the user's grappler. These are opt-in effect types; old typings and
# ordinary restraints are unaffected.
from .ability_checks import ability_modifier

RESTRAINED = "condition:typed.restrained"
ESCAPE = "system:combat.source_restraint_escape"
_ABILITY_NAME = {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution",
                 "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}


def _held(actor):
    return [(key, condition) for key, condition in actor.conditions.items()
            if (condition.data or {}).get("action_escape") and is_active_typed_condition(condition)]


def action_escape_state(ctx, subject, row):
    """Opt-in escape metadata, preserving ordinary defenses and repeat saves."""
    escape = row.get("action_escape")
    if escape and escape.get("skills"):
        return {"data": {"action_escape": {**escape, "dc": ctx.numbers["save_dc"]}}}
    if escape and (escape.get("skill") or escape.get("check")):
        return {"data": {"action_escape": {**escape, "dc": ctx.numbers["save_dc"]}}}
    if row.get("condition") != "restrained" or not isinstance(escape, dict):
        return None
    ability = str(escape.get("ability") or "str").lower()
    name = str(escape.get("name") or "Source restraint")
    ability_name = _ABILITY_NAME.get(ability.upper(), ability.upper())
    way = {"ability": ability, "dc": int(escape.get("dc") or ctx.numbers["save_dc"])}  # a printed "DC 18", else the maker's
    if other := escape.get("or"):  # a second printed way out ({"ability", "dc"}: burst the chain)
        way["or"] = dict(other)
        ability_name = f"{ability_name} or {_ABILITY_NAME[str(other['ability']).upper()]}"
    return {"data": {"action_escape": {**way, "name": name},
                     "label": f"{name}: Restrained; use an Action for a {ability_name} check to escape"}}


def restrain(ctx, row):

    for subject in effect_subjects(ctx, row, harmful=True):
        if not subject.active or condition_immune(ctx.engine, subject, "restrained"):
            continue
        ability = str(row.get("ability") or "str").lower()  # compiled rows carry the lowercase ability
        ability_name = _ABILITY_NAME.get(ability.upper(), ability.upper())
        ctx.engine._apply_condition(subject, RESTRAINED, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, subject, condition=True),
            data={"action_escape": {"ability": ability, "dc": int(ctx.numbers["save_dc"])},
                  "label": f"Restrained (Action: {ability_name} ability check to escape)"})


def escape_action(engine):
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    engine.action_catalog[ESCAPE] = ActionDefinition(source_definition_id=ESCAPE,
        display_name="Escape source restraint", owner_id="*", economy=EconomyKind.ACTION,
        resolution_kind="TYPED", target_kind="SELF", parameters={"typed": {
            "effects": [{"type": "escape_source_restraint"}], "numbers": {},
            "duration": {"kind": "instant"}}, "expected_damage": 0,
            "source_restraint_escape": True})


def affected_actions(engine, actor):
    # Old Factory bundles already contain the compiler-provided escape.
    if not _held(actor) or any((engine.action_catalog[a].parameters or {}).get("source_restraint_escape")
                              for a in actor.action_ids if a in engine.action_catalog):
        return []
    return [ESCAPE]


def escape_allowed(engine, actor, candidate, action):
    if action is not None and (action.parameters or {}).get("source_restraint_escape"):
        return bool(_held(actor))
    return None


def escape(ctx, row):
    from .needle import ask, checkpoint_id

    held = _held(ctx.actor)
    chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "restraint_escape", ctx.actor.entity_id), ctx.actor,
                 "choice:needle.restraint_escape", [key for key, _c in held],
                 labels={key: f"{c.data['action_escape'].get('name', 'Impaling Garden')} restraint from {ctx.engine.state.actors[c.source_actor_id].display_name}"
                         for key, c in held},
                 prompt=f"{ctx.action.display_name}: {ctx.actor.display_name} uses an Action to attempt a check against the selected restraint's save DC.")
    selected = next(((key, c) for key, c in held if key in chosen), None)
    if selected is None:
        return
    key, condition = selected
    resolve_action_escape(ctx, key, condition)


def resolve_action_escape(ctx, key, condition):
    """Apply the source restraint's stored check and remove only that exact instance on success.

    Used by both its ordinary Action and Bonus Action features that change only the action economy.
    The source rule still owns ability, DC, check modes and success scope.
    """
    from .ability_checks import resolve_escape_check
    from .condition_requirements import remove_instance
    from .posture import escaped, how_for

    from .effect_endings import may_change
    if not may_change(ctx, ctx.actor, condition):
        return False
    rule = (condition.data or {}).get("action_escape") or {}
    if skills := rule.get("skills"):
        from .ability_checks import skill_bonus
        bonus = max(skill_bonus(ctx.engine, ctx.actor, skill, ability_modifier(ctx.actor, stat, engine=ctx.engine))
                    for skill, stat in zip(skills, ("STR", "DEX")))
        if not resolve_escape_check(ctx, {"bonus": bonus}, rule["dc"], [condition], ("bound",)):
            return False
        remove_instance(ctx.engine, ctx.actor, key, ctx.source)
        escaped(ctx.engine, ctx.actor, [condition], "physical", by=ctx.actor, source=ctx.source, way="check")
        return True
    if check := rule.get("check"):
        from .on_hit_data import roll_aspect
        if roll_aspect(ctx, check, rule["dc"], foe=condition).total < rule["dc"]:
            return False
        remove_instance(ctx.engine, ctx.actor, key, ctx.source)
        return True
    ways = [(str(way.get("ability") or "STR").upper(), int(way.get("dc") or 10)) for way in (rule, rule.get("or")) if way]
    ability, dc = max(ways, key=lambda way: ability_modifier(ctx.actor, way[0], numbers=ctx.numbers) - way[1])  # its better way out
    bonus = ability_modifier(ctx.actor, ability, numbers=ctx.numbers)
    name = str(rule.get("name") or "Source restraint")
    skill = rule.get("skill")
    if skill:
        from .ability_checks import skill_bonus
        bonus = skill_bonus(ctx.engine, ctx.actor, skill, bonus)
    success = resolve_escape_check(ctx, {"bonus": bonus, "break_attempt": rule if skill else None}, dc, [condition],
        (condition.condition_id.rsplit(".", 1)[-1],), check_ability=ability, check_skill=skill,
        check_name=f"{name}: {skill or ability}")
    if success:
        remove_instance(ctx.engine, ctx.actor, key, ctx.source)
        escaped(ctx.engine, ctx.actor, [condition], how_for(ability, ctx.actor),
                by=ctx.actor, source=ctx.source, way="check")
    return success


def unless_grappling(ctx, row):

    if ctx.target is not None and any(c.condition_id == "condition:typed.grappled" and c.source_actor_id == ctx.target.entity_id
                                      for c in ctx.actor.conditions.values()):
        return
    run_effects(ctx, row.get("effects") or [])


# General temporary absence with native timers, repeat saves and return effects.
#
# The creature remains alive/in initiative; only its battlefield presence changes.
# Return records contain JSON primitives and own the exact absence instance. Native
# expiry, repeat saves, dispels and concentration release all use one return path.
from .history_feed import note

ABSENT = 'condition:typed.spatial_absence'
RETURN = 'condition:typed.spatial_return'


def absent(actor):
    def check():
        return any(c.condition_id in (ABSENT, RETURN) for c in actor.conditions.values())
    if (view := candidate_engine()) is None:
        return check()
    return invariant_query(view, ('absent', id(actor.conditions)), check, refs=(actor.conditions,))


def host_of(actor):
    """The creature it has gone inside of ("spatial_absence" with "inside"), or None."""
    return next((c.data["host"] for c in actor.conditions.values() if c.condition_id == RETURN and c.data.get("host")), None)


def refuge(engine, actor):
    """The area ("inside": "<area name>") or the servant of its own it has gone inside of, while that stands, or None."""
    zone = engine.state.zones.get(next((c.data["area"] for c in actor.conditions.values() if c.condition_id == RETURN and c.data.get("area")), None))
    host = engine.state.actors.get(host_of(actor))
    return zone if zone is not None and zone.active else host if host is not None and host.active and (host.summon or {}).get("owner") == actor.entity_id else None


def prison(actor):
    return next((c.data.get("prison") for c in actor.conditions.values() if c.condition_id == RETURN), None)


def away(engine, actor, by=None):
    """Off the battlefield, and not looking out from an area of its own."""
    return absent(actor) and refuge(engine, actor) is None and not (by and prison(actor) and prison(actor) == prison(by))


def cut_off(engine, actor):
    """Shut off, and not acting from inside an area of its own."""
    return shut_off(actor) and refuge(engine, actor) is None


def ride_inside(engine, zone):
    """Whoever is inside this area goes where it goes, and is turned out where it stood when it is gone."""
    from .zones import follow

    for actor in engine.state.actors.values():
        for record in [c for c in actor.conditions.values() if c.condition_id == RETURN and c.data.get("area") == zone.zone_id]:
            if not zone.active:
                _remove_absence_instance(engine, actor, actor.conditions[record.data["absence_id"]], record.source_definition_id, "AREA_ENDED")
            else:
                actor.position = zone.center
                follow(engine, actor)


def shut_off(actor):
    """Away, or shut in where it stands (rule ``sealed``): nothing passes between it and anyone else."""
    return absent(actor) or any(rule.get('sealed') for rule in condition_rules(actor))


def held_away(actor, holder_id, source=None):
    """Whether it is away in a space of the holder's own ("spatial_absence" with "held"): the ability that took it there
    still reaches it, and so does an "extra_targets" row with "held"."""
    return any(c.condition_id == ABSENT and c.source_actor_id == holder_id and (c.data or {}).get("held")
               and source in (None, c.source_definition_id) for c in actor.conditions.values())


def disappear(ctx, row):
    """``on_departure`` runs upon disappearance, e.g. to leave a creature in the vacated space; ``ends_with``: it is back once this
    condition of the target's ends."""
    from .typed_reactions import anchor_holds, offer_condition_gained
    from .zones import owned

    for subject in effect_subjects(ctx, row, harmful=True):
        if absent(subject) or subject is not ctx.actor and (anchor_holds(ctx.engine, subject, ctx.actor, "banished")
                                                            or offer_condition_gained(ctx.engine, subject, ctx.actor, "spatial_absence")):
            continue
        rule = {'no_teleport': True}
        area = owned(ctx.engine, ctx.actor, row['inside'].lower())[0] if isinstance(row.get('inside'), str) else None
        place = area.center if area else ctx.target.position if row.get('inside') and (ctx.target.summon or {}).get('owner') == subject.entity_id else None
        if place:
            rule.update(speed_zero=True, no_attacks='weapon')
        if row.get('incapacitated'):
            rule.update(counts_as_incapacitated=True, no_actions=True, no_reactions=True, speed_zero=True)
        engine = ctx.engine
        # Capture the owning activation before applying incapacitation: for a
        # self-target, lifecycle callbacks can synchronously end it.
        from .concentration import copies
        starts = copies(ctx.actor, ctx.source)
        expiry = effect_expiry(ctx, row, subject, condition=True) or 'UNTIL_REMOVED'
        if row.get('duration') == 'minutes':
            expiry = clock_expiry(engine, 'minutes', int(row.get('amount') or 1))
        label_row = {**row, 'duration': row.get('duration') or ctx.typed.get('duration')}
        data = {'rule': rule, 'label': row.get('label') or
                _absence_label(ctx.action.display_name, label_row, expiry,
                    concentration=bool(ctx.typed.get('duration', {}).get('concentration')))}
        if row.get('held'):
            data['held'] = 1
        if row.get('ends_with'):
            data['ends_with_instance'] = parent_instance_id(ctx.target, row['ends_with'], ctx.source, ctx.actor.entity_id)
        if row.get('repeat_save'):
            data['repeat_save'] = {**row['repeat_save'], 'dc': int(ctx.numbers.get('save_dc') or 10)}
            # This repeat resists this absence, not every consequence in its action.
            if row.get('applies_to') == 'target' and ctx.actor.entity_id != subject.entity_id:
                tags = data['repeat_save'].get('named') or []
                data['repeat_save']['named'] = sorted(set(tags) | {'unwilling_spatial_transport'})
        engine._apply_condition(subject, ABSENT, ctx.source, ctx.actor.entity_id,
            expires_on=expiry, data=data)
        held = next((c for c in subject.conditions.values() if c.condition_id == ABSENT), None)
        if held is None:
            continue
        if row.get("drop_with_host"):
            engine._apply_condition(ctx.target, CONDITION_PREFIX + "sheltering", ctx.source, subject.entity_id,
                                    expires_on=expiry, data={"passenger": held.instance_id})
        visit = {}
        if prison_name := row.get("return_at"):
            from .object_interaction import set_up
            container = next(iter(set_up(engine, ctx.actor, prison_name)), ctx.actor)  # with no such object the user is the prison
            vessel = container.entity_id if container is ctx.actor else container.object_id
            visit.update(container=vessel, prison=vessel, origin=container.position.model_dump(mode="json"))  # those inside reach each other
            place = container.position
        if gate := row.get("join_prison"):
            from .object_interaction import set_up, bound
            door = set_up(engine, ctx.actor, gate, within_ft=5, choose="one")[0]
            exile = engine.state.actors[bound(door)["holder"]]
            record = next(c for c in exile.conditions.values() if c.condition_id == RETURN)
            record.data["prison"] = record.data["absence_id"]
            visit = {"prison": prison(exile), "return_mark": row["return_mark"], "gate": door.position.model_dump()}
        engine._apply_condition(subject, RETURN, ctx.source, ctx.actor.entity_id,
            expires_on='UNTIL_REMOVED', data={
                'absence_id': held.instance_id, 'origin': subject.position.model_dump(mode='json'), **visit, 'rule':dict(rule),
                'area': area.zone_id if area else None,
                'host': ctx.target.entity_id if row.get('inside') and not area else None, 'crowded': row.get('on_crowded') or [],
                'name': ctx.action.display_name, 'effects': row.get('on_return') or [], 'numbers': dict(ctx.numbers),
                'concentration': bool(ctx.typed.get('duration', {}).get('concentration')),
                'end_concentration_start': max(starts) if starts and row.get('end_concentration_on_return') else None,
                'label': _return_label(ctx.action.display_name, label_row, expiry,
                    concentration=bool(ctx.typed.get('duration', {}).get('concentration')))})
        if place:
            subject.position = place
        # Applying incapacitation can synchronously end the newly cast spell's
        # concentration before its return record exists (self-targeting casts).
        # Reconcile after installing the record so that this path uses the same
        # exact-instance removal and return lifecycle as later concentration loss.
        if row.get('incapacitated') and row.get('end_concentration_on_return'):
            from .concentration import copies
            if starts and not copies(ctx.actor, ctx.source):
                _remove_absence_instance(engine, subject, held, ctx.source)
        if row.get('incapacitated') and subject.concentration is not None:
            engine._end_concentration(subject, 'INCAPACITATED')
        from .zones import sync_inside
        sync_inside(engine, ctx.source)
        if row.get("on_departure") and absent(subject):
            run_effects(ctx.on_hit_context(subject), row["on_departure"])
        note(engine, ctx.source, ctx.actor, f'{subject.display_name} disappears from the battlefield.', targets=(subject,))


def _remove_absence_instance(engine, subject, held, source, reason='CONCENTRATION_ENDED_DURING_APPLICATION'):
    """Remove this exact absence through the journaled lifecycle event path."""
    current = subject.conditions.get(held.instance_id)
    if current is None or current.condition_id != ABSENT:
        return False
    del subject.conditions[held.instance_id]
    engine._append_event('CONDITION_REMOVED', source, actor_id=current.source_actor_id,
        target_ids=(subject.entity_id,), payload={
            'condition_id': ABSENT, 'instance_id': current.instance_id,
            'reason': reason})
    return True


def _timing(row, expiry, concentration=False):
    duration = row.get('duration')
    minutes = None
    if isinstance(duration, dict) and duration.get('kind') == 'minutes':
        minutes = int(duration.get('amount') or 1)
    elif duration == 'minutes':
        minutes = int(row.get('amount') or 1)
    repeat = row.get('repeat_save')
    if repeat:
        ability = str(repeat.get('ability') or 'saving throw').upper()
        timing = f"until you succeed on the {ability} save repeated at the end of each of your turns"
        if concentration or row.get('concentration') or (isinstance(duration, dict) and duration.get('concentration')):
            timing += " or the caster's concentration ends"
        if minutes:
            timing += f" (up to {minutes} minute{'s' if minutes != 1 else ''})"
        return timing
    labels = {
        'START_OF_TARGET_NEXT_TURN': 'until the start of your next turn',
        'END_OF_TARGET_NEXT_TURN': 'until the end of your next turn',
        'START_OF_SOURCE_NEXT_TURN': "until the start of the caster's next turn",
        'END_OF_SOURCE_NEXT_TURN': "until the end of the caster's next turn",
        'END_OF_TARGET_TURN': 'until the end of your turn',
        'UNTIL_REMOVED': 'until the effect is ended',
    }
    if expiry.startswith('START_OF_TURN_AT:'):
        return 'until the start of your next turn'
    if expiry.startswith('END_OF_TURN_AT:'):
        return 'until the end of your next turn'
    if expiry.startswith('END_OF_SOURCE_TURN_AT:'):
        return "until the end of the caster's next turn"
    if expiry.startswith('START_OF_SLOT_AT:'):
        return f"for {minutes} minute{'s' if minutes != 1 else ''}" if minutes else 'until its stated duration ends'
    timing = labels.get(expiry, 'until the effect ends')
    if minutes and (concentration or (isinstance(duration, dict) and duration.get('concentration'))):
        return f"while the caster concentrates, up to {minutes} minute{'s' if minutes != 1 else ''}"
    return timing


def _absence_label(name, row, expiry, concentration=False):
    return f"{name}: absent from the battlefield {_timing(row, expiry, concentration)}."


def _return_label(name, row, expiry, concentration=False):
    return f"{name}: returns to the nearest open space when the absence ends ({_timing(row, expiry, concentration)})."


def presence(engine, actor):
    if absent(actor):
        return False if not prison(actor) or away(engine, actor, engine.state.actors.get(engine.state.current_actor_id)) else None


def recipients(engine, actor, target, action):
    """A cage the caster made can admit a direct effect ("admit": "Ward")."""
    if absent(target) and prison(target) and not away(engine, target, actor):
        return None
    if actor.entity_id != target.entity_id and (cut_off(engine, actor) or shut_off(target)):
        return False
    if absent(target) and action.owner_id != target.entity_id and not (actor is target and action.parameters.get("escape_option") == "self"):
        return False
    if actor.team_id != target.team_id and not (action.parameters.get("typed") or {}).get("area") \
            and any(rule.get("caged") for creature in (actor, target) for rule in condition_rules(creature)):
        from .object_interaction import set_up
        if not any(row.get("admit") and set_up(engine, actor, row["admit"], holder=target.entity_id)
                   for row in (action.parameters.get("typed") or {}).get("effects") or ()):
            return False
    return None


def subjects(ctx, row, subject):
    if absent(subject) and prison(subject) and not away(ctx.engine, subject, ctx.actor):
        return None
    if row.get('from_inside'):  # what the prisoner itself does to its prison
        return None
    if subject.entity_id == host_of(ctx.actor):
        return None
    stored = getattr(ctx, 'effect_resolution', 'ordinary') == 'stored_consequence'
    if held_away(subject, ctx.actor.entity_id, None if ctx.damage_cache.get('_reaches_held') else ctx.source):
        return None
    if subject.entity_id != ctx.actor.entity_id and (absent(subject) or not stored and (shut_off(subject) or cut_off(ctx.engine, ctx.actor))):
        return False
    return None


def zones(engine, zone, subject):
    owner = engine.state.actors.get(zone.owner_id)
    return False if shut_off(subject) or (owner is not None and away(engine, owner) and not host_of(owner)) else None


def command_reachable(engine, owner, group, creature):
    # SELF is the command button's recipient, not the creature it affects.
    return False if away(engine, owner) or absent(creature) else None


def summon_check(engine, owner, creature, spot, was_active, source_id):
    # All summon/restore callers share this boundary, including non-typed ones.
    return False if away(engine, owner) or absent(creature) else None


def candidates(engine, actor, candidate, action):
    if absent(actor) and prison(actor) and not away(engine, actor, engine.state.actors.get(next(iter(candidate.target_ids or ()), None))):
        return None
    if not absent(actor) and not any(rule.get('shut_in') for rule in condition_rules(actor)):  # shut in a world of its own, its body stays
        return None
    if any(c.data.get("prison_zone") for c in actor.conditions.values()):
        return None if str(candidate.kind) == "END_TURN" else False
    if refuge(engine, actor) is not None:  # it acts from there, and only its area moves
        return False if str(candidate.kind) == 'MOVE' else None
    if str(candidate.kind) in {'END_TURN', 'HOLD_POSITION', 'DECLINE_REACTION'}:
        return None
    if (str(candidate.kind) == 'MOVE' or action is None or action.target_kind != 'SELF'
            or action.parameters.get('summon_group')):
        from .object_interaction import bound

        obj = engine.state.objects.get(next(iter(candidate.target_ids or ()), None))  # it can still strike what holds it away
        return None if obj is not None and ((bound(obj) or {}).get('holder') == actor.entity_id
            or any(c.data.get('container') == obj.object_id for c in actor.conditions.values())) else False
    return None


def reactions(engine, actor, row):
    return False if away(engine, actor) else None


def opportunity(engine, reactor, mover):
    if shut_off(reactor) or shut_off(mover):
        return False
    if any(rule.get("shares_opportunity") for rule in condition_rules(mover)):  # one Opportunity Attack a round at all who carry it together
        from .gate2_engine import SYSTEM_OPPORTUNITY

        for event in reversed(engine.events):
            if event.event_type == "ROUND_STARTED":
                break
            if event.event_type == "REACTION_RESOLVED" and event.source_definition_id == SYSTEM_OPPORTUNITY and event.actor_id == reactor.entity_id \
                    and any(rule.get("shares_opportunity") for tid in event.target_ids if tid != mover.entity_id
                            for rule in condition_rules(engine.state.actors[tid])):
                return False
    return None


def damage(engine, target, amount, damage_type, source_id, source_actor_id, intent):
    from .souls import soul
    if soul(target):
        return {"amount": 0}
    origin = engine.state.actors.get(source_actor_id)
    if absent(target) and prison(target) and not away(engine, target, origin):
        return None
    stored = getattr(engine, '_effect_resolution_mode', 'ordinary') == 'stored_consequence' or origin is not None and host_of(origin) == target.entity_id
    if (absent(target) and source_actor_id != target.entity_id and not held_away(target, source_actor_id)) or (not stored and origin is not None and origin is not target
                                                                    and not held_away(target, source_actor_id) and (cut_off(engine, origin) or shut_off(target))):
        return {'amount': 0}
    reduction = _sound_dampening_reduction(engine, target, amount, damage_type, source_id, source_actor_id)
    if reduction:
        return {'amount': amount - reduction}
    return None


def return_creature(engine, subject, record):
    host = engine.state.actors.get(record.data.get('host') or record.data.get('container'))  # it was inside a creature, and comes out beside it
    origin = host.position if host is not None else subject.position if record.data.get('area') else Position.model_validate(record.data['origin'])
    # While it is away it shares its square with anybody; where it comes out it does not.
    occupied = {spot for other in engine.state.actors.values() if other is not subject and other.active and engine._on_battlefield(other)
                for spot in engine._actor_volume(other)}
    cells = [Position(x=x, y=y, z=origin.z) for y in range(engine.grid.height) for x in range(engine.grid.width)]
    # Returns preserve altitude. Validate the complete occupied volume at that
    # altitude, just as the engine's commit invariant does.
    legal = [p for p in cells if engine.grid.volume_legal(p, footprint=engine._footprint(subject), occupied_cells=occupied)]
    owner = engine.state.actors.get(record.source_actor_id)
    if mark := record.data.get("return_mark"):
        from .action_geometry import marked_places
        from .needle import cell_id
        gates = [Position.model_validate(record.data["gate"]), *(Position.model_validate(p["position"]) for p in marked_places(engine, subject, {"mark": mark, "reach_ft": 90}))]
        spots = {cell_id(p): p for p in legal if any(engine.grid.distance_ft(p, g) == 5 for g in gates)}
        if spots:
            legal = [spots[k] for k in save_context.pick(engine, subject, "object", "Return beside the gate", list(spots), subject=subject, optional=False)]
    elif record.data.get("prison"):
        for visitor in engine.state.actors.values():
            for trip in list(visitor.conditions.values()):
                if trip.condition_id == RETURN and trip.data.get("return_mark") and trip.data.get("prison") == record.data["absence_id"]:
                    engine._remove_condition_instance(visitor, trip.data["absence_id"], record.source_definition_id)
    if area := record.data.get("return_inside"):
        from .gate2_engine import MOVE_QUESTION
        from .needle import cell_id
        from .zones import owned

        cells = {(p.x, p.y) for zone in owned(engine, owner, area) for p in zone.affected_cells}
        places = {cell_id(p): p for p in legal if (p.x, p.y) in cells}
        legal = [places[key] for key in save_context.pick(engine, owner, MOVE_QUESTION + "return", area, list(places),
                 subject=subject, optional=False, labels={key: f"Release {subject.display_name} at {p.x},{p.y}" for key, p in places.items()})]
    if not legal:
        # A full map has no printed legal return yet. Retain the exact record and
        # retry on later turn starts; never occupy another creature's body.
        return False
    destination = min(legal, key=lambda p: (engine.grid.distance_ft(origin, p), p.y, p.x))
    start, subject.position = subject.position, destination  # before anybody hears that it is back: whoever outgrows its square then grows around it
    subject.conditions.pop(record.instance_id, None)
    engine._append_event('CONDITION_REMOVED', record.source_definition_id,
        actor_id=record.source_actor_id, target_ids=(subject.entity_id,),
        payload={'condition_id': RETURN, 'instance_id': record.instance_id})
    engine._append_event('MOVEMENT_COMMITTED', record.source_definition_id, actor_id=subject.entity_id,
        payload={'destination': destination.model_dump(mode='json'),
                 'path': [start.model_dump(mode='json'), destination.model_dump(mode='json')],
                 'cost_ft': 0, 'teleport': True})
    from .zones import sync_inside, on_moved
    sync_inside(engine, record.source_definition_id)
    on_moved(engine, subject, start, destination, forced=True, reappeared=True)
    if owner is not None:
        action = engine.action_catalog.get(record.source_definition_id)
        if action is None:  # a Reaction sent it away
            from .typed_reactions import generic_reaction_context
            action = generic_reaction_context(engine, owner, subject, {'feature_id': record.source_definition_id, **record.data}).action
        ctx = Context(engine, owner, action, getattr(engine, '_active_intent', None),
            {'source': record.source_definition_id, 'numbers': record.data['numbers'], 'duration': {'kind': 'instant'}, 'host': record.data.get('host')}, [subject], subject,
            effect_resolution='stored_consequence')
        run_effects(ctx, record.data['effects'])
        if host is not None and engine._distance_actor_to_actor(subject, host) > 5:
            run_effects(ctx, record.data['crowded'])
    if owner is not None and record.data.get('end_concentration_start') is not None:
        from .concentration import end_copy
        end_copy(engine, owner, record.data['end_concentration_start'], 'SPATIAL_RETURN')
    note(engine, record.source_definition_id, subject, f'{subject.display_name} returns to the battlefield.')
    return True


def ending(engine, event_type, kwargs):
    payload = kwargs.get('payload') or {}
    if event_type == 'CONDITION_REMOVED' and payload.get('condition_id') == ABSENT:
        for aid in kwargs.get('target_ids') or ():
            subject = engine.state.actors.get(aid)
            if subject is not None:
                for record in list(subject.conditions.values()):
                    if record.condition_id == RETURN and record.data['absence_id'] == payload.get('instance_id'):
                        return_creature(engine, subject, record)
    elif event_type == 'CONCENTRATION_ENDED':
        from .concentration import copies, owner_copy
        owner_id = kwargs.get('actor_id')
        owner = engine.state.actors.get(owner_id)
        source = kwargs.get('source_definition_id')
        started = payload.get('started_sequence')
        starts = copies(owner, source, started) if owner is not None else []
        for subject in engine.state.actors.values():
            for record in list(subject.conditions.values()):
                if record.condition_id != RETURN or not record.data['concentration'] or record.source_actor_id != owner_id or record.source_definition_id != source:
                    continue
                if len(starts) > 1 and owner_copy(record.applied_sequence, starts) != started:
                    continue
                held = subject.conditions.pop(record.data['absence_id'], None)
                if held is not None:
                    engine._append_event('CONDITION_REMOVED', source, actor_id=owner_id, target_ids=(subject.entity_id,),
                        payload={'condition_id': ABSENT, 'instance_id': held.instance_id})


def retry_return(engine, actor):
    for subject in engine.state.actors.values():
        if any(c.condition_id == ABSENT for c in subject.conditions.values()):
            continue
        for record in list(subject.conditions.values()):
            if record.condition_id == RETURN:
                return_creature(engine, subject, record)



PROFILE = "condition:typed.essence_profile"
EXCLUDED = {"construct", "illusion", "projected_clone", "disposable_body", "refund_body"}


def profile(actor):
    """Authoritative represented essence facts, never guessed from names."""
    recorded = next((c.data for c in actor.conditions.values() if c.condition_id == PROFILE), {})
    types = {str(t).lower().rsplit(":", 1)[-1] for t in actor.creature_types}
    # Being summoned alone is not being a disposable body: a real companion
    # may possess ordinary independent life-force. Require represented facts.
    summon = actor.summon or {}
    excluded = (bool(types & EXCLUDED) or recorded.get("kind") in EXCLUDED
                or summon.get("disposable") == 1 or summon.get("essence_kind") in EXCLUDED)
    genuine = recorded.get("genuine", 1) == 1 and (not excluded or recorded.get("independent", 0) == 1)
    return {**recorded, "genuine": int(genuine)}


def moved_out_of_reach(engine, event_type, kwargs):
    if event_type != "MOVEMENT_COMMITTED":
        return
    links.follow(engine, kwargs)
    moved = kwargs.get("actor_id")
    for target in engine.state.actors.values():
        for iid, held in list(target.conditions.items()):
            rule = (held.data or {}).get("rule") or {}
            if rule.get("ends_on_move") and moved in (target.entity_id, rule["ends_on_move"]) or (
                    rule.get("ends_beyond_ft") and moved in (target.entity_id, held.source_actor_id)
                    and engine._distance_actor_to_actor(engine.state.actors[held.source_actor_id], target) > rule["ends_beyond_ft"]):
                engine._remove_condition_instance(target, iid, held.source_definition_id)
                continue
            if held.condition_id not in ("condition:typed.grappled", "condition:typed.pinned"):
                continue
            reach = (held.data or {}).get("reach_ft")
            if type(reach) is not int or reach < 0 or moved not in (target.entity_id, held.source_actor_id):
                continue
            source = engine.state.actors.get(held.source_actor_id)
            if source is None or engine._distance_actor_to_actor(source, target) <= reach:
                continue
            del target.conditions[iid]
            engine._append_event("CONDITION_REMOVED", held.source_definition_id,
                                 actor_id=held.source_actor_id, target_ids=(target.entity_id,),
                                 payload={"instance_id": iid, "condition_id": held.condition_id,
                                          "reason": "OUT_OF_REACH"})
            if moved == target.entity_id:  # the held creature was moved out: an escape (combat/posture.py)
                from .posture import escaped, movement_how

                escaped(engine, target, [held], movement_how(kwargs.get("payload")), source=held.source_definition_id,
                        way="movement")




HEALING_RECORD = "condition:typed.healing_intercept"
WORDS = {"hp": "healing", "temp_hp": "Temporary Hit Points"}


def intercept_healing(ctx: Any, row: dict[str, Any]) -> None:

    for subject in effect_subjects(ctx, row, harmful=True):
        if subject.active:
            place(ctx, subject, row)


def place(ctx: Any, subject: Any, row: dict[str, Any]) -> None:
    """Put one interception record (the ``intercept_healing`` row's shape) on ``subject``, from ``ctx.actor``."""

    reduce = int(ctx.numbers.get("pb") or 2) if row.get("reduce") == "pb" else int(row.get("reduce") or 0)
    if dice := row.get("dice"):
        reduce = f"{dice['count']}d{dice['sides']}"
    elif reduce <= 0 and not row.get("divide"):
        return
    each = int(ctx.numbers.get("cl") or 1) >= int(row.get("each_from_cl") or 99)
    kinds = [str(kind) for kind in row.get("kinds") or ["hp"]]
    name = str(row.get("name") or ctx.action.display_name)
    what = " or ".join(WORDS.get(kind, kind) for kind in kinds)
    label = (f"{name}: {'each' if each else 'the first'} {what} it receives is {reduce} less "
             f"(until the start of {ctx.actor.display_name}'s next turn).")
    if row.get("per_round"):
        label = f"{name}: the first {what} each round is {reduce} less."
    if row.get("save") or row.get("check") or row.get("divide"):
        label = name
    terms = {key: row[key] for key in ("divide", "per_round", "contest", "dice", "check", "save", "collapse", "clock_only", "delay_collapse", "on_zero", "failures", "ends_with_instance") if key in row}
    ctx.engine._apply_condition(subject, HEALING_RECORD, ctx.source, ctx.actor.entity_id,
                                expires_on=effect_expiry(ctx, row, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN",
                                data={**terms, "reduce": reduce, "kinds": kinds, "each": int(each), "name": name, "label": label})


def records(engine: Any, target: Any, amount: int, healer: Any, source: str, kind: str) -> int | None:
    held = sorted((c for c in target.conditions.values() if c.condition_id == HEALING_RECORD and kind in ((c.data or {}).get("kinds") or [])),
                  key=lambda c: (int(c.applied_sequence or 0), c.instance_id))
    if not held or amount <= 0:
        return None
    from .condition_requirements import remove_instance
    from .effect_endings import cultivation_dc
    from .source_expressions import numbers_of
    from .on_hit_data import roll_aspect
    from .zones import context

    total = 0
    for record in held:
        data = record.data
        if total == amount:
            break
        stamp = f"once_per_round:healing:{record.instance_id}"
        if data.get("collapse") and data.get("failures", 0) >= data["collapse"]:
            if data.get("delay_collapse") and target.turn_flags.get(stamp) == engine.state.round_number:
                continue
            return amount
        if data.get("per_round"):
            if target.turn_flags.get(stamp) == engine.state.round_number:
                continue
            target.turn_flags[stamp] = engine.state.round_number
        owner = engine.state.actors[record.source_actor_id]
        if share := data.get("divide"):
            from .effect_eligibility import is_bloodied
            from .save_context import pick
            # The remainder is the original recipient’s. A distributed share cannot circulate through another split.
            if source == record.source_definition_id:
                continue
            ctx = context(engine, owner, record.source_definition_id, numbers_of(engine, owner))
            for ally in engine.state.actors.values():
                if not ally.active or ally is target or ally.team_id != owner.team_id or not bears_mark(ally, owner.entity_id, share["mark"]):
                    continue
                if engine._distance_actor_to_actor(owner, ally) > share["range_ft"] or total == amount:
                    continue
                left = amount - total
                want = min(left, ally.maximum_hp - ally.current_hp)
                choice = pick(engine, owner, "divide_hp", data["name"], [str(n) for n in range(1, left + 1)], subject=ally,
                              preferred=[str(want)] if want else [], automatic=bool(want),
                              prompt=f"Give how many of {left} HP to {ally.display_name}? Decline to keep them.")
                if choice:
                    given = int(choice[0])
                    total += given
                    before = ally.current_hp
                    sub = ctx.on_hit_context(ally)
                    run_effects(sub, [{"type": "healing", "applies_to": "target", "flat": given}])
                    if is_bloodied(ally, before) and min(given, ally.current_hp - before) >= share["minimum"]:
                        run_effects(sub, share["effects"])
            continue
        if data.get("contest") and healer and source in engine.action_catalog:
            dc = numbers_of(engine, owner)["save_dc"]
            check = context(engine, healer, source, numbers_of(engine, healer), [target])
            if roll_aspect(check, data["contest"], dc, foe=record).total >= dc:
                continue
        cut = data["reduce"]
        if dice := data.get("dice"):
            ctx = context(engine, owner, record.source_definition_id, numbers_of(engine, owner), [target])
            if data.get("check"):
                action = engine.action_catalog.get(source)
                numbers = (action.parameters.get("typed") or {}).get("numbers", {}) if action else {}
                dc = numbers.get("save_dc") or cultivation_dc(engine, healer or target)
                if roll_aspect(ctx, data["check"], dc, foe=action).total < dc:
                    continue
            if data.get("save"):
                dc = ctx.numbers["save_dc"]
                roll = engine._roll_save(target, data["save"], dc, ctx.source)
                if roll and roll.total >= dc:
                    continue
                failures = data.get("failures", 0) + 1 + int(bool(data.get("clock_only") and roll and roll.total <= dc - 5))
                engine._update_condition_data(target, record, {**data, "failures": failures}, ctx.source)
                if failures >= data["collapse"] and not data.get("delay_collapse"):
                    return amount
                if data.get("clock_only"):
                    continue
            cut = _roll(ctx, ctx.dice(dice), "REDUCTION")
            if cut >= amount - total and data.get("on_zero"):
                run_effects(ctx, data["on_zero"])
        cut = min(cut, amount - total)
        total += cut
        note(engine, record.source_definition_id, target, f"{data.get('name') or 'A wound'}: {target.display_name}'s "
             f"{WORDS.get(kind, kind)} is {cut} less.", targets=[target])
        if not data.get("per_round") and not data.get("each"):
            remove_instance(engine, target, record.instance_id, record.source_definition_id)
    return total or None


def _status(engine: Any, holder: Any, row: Any, data: Any) -> dict[str, Any] | None:
    if (row or {}).get("condition_id") != HEALING_RECORD:
        return None
    text = str((data or {}).get("label") or "")
    return {"text": text} if text else None


import copy

def remove_conditions(engine: Any, holder: Any, source: str | None, owner: str,
                      condition_id: str | None = None, *, reason: str = "REPLACED") -> None:
    """Remove the owner's conditions on ``holder``; ``source=None`` matches any source (one ability's state, from any of its options).

    The removal event carries each removed condition's own source id, so it stays attributable when ``source`` is None.
    """
    for iid, condition in list(holder.conditions.items()):
        if (source is not None and condition.source_definition_id != source) or condition.source_actor_id != owner:
            continue
        if condition_id is not None and condition.condition_id != condition_id:
            continue
        if holder.conditions.pop(iid, None) is None:  # one removed before it took this one along (a return from elsewhere)
            continue
        engine._append_event("CONDITION_REMOVED", condition.source_definition_id, actor_id=owner,
                             target_ids=(holder.entity_id,), payload={"condition_id": condition.condition_id,
                                                                     "instance_id": iid, "reason": reason})




MARK = "regeneration"
RECORD = "condition:typed.regeneration_suppressed"


def _regeneration_held(subject: Any) -> list[Any]:
    """The suppression records on one creature, oldest first."""
    return sorted((row for row in (getattr(subject, "conditions", None) or {}).values() if row.condition_id == RECORD),
                  key=lambda row: int(row.applied_sequence or 0))


def suppress_regeneration(ctx: Any, row: dict[str, Any]) -> None:
    """"it cannot benefit from ordinary regeneration until the start of your next turn": one condition on the creature,
    lasting as long as this row says. It records no numbers, so a table commit and reload keep it."""

    name = str(row.get("name") or getattr(ctx.action, "display_name", "") or "This effect")
    for subject in effect_subjects(ctx, row, harmful=False):
        expires = effect_expiry(ctx, row, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN"
        from .status_text import until_words
        until = until_words(ctx.engine, expires, actor=ctx.actor, holder=subject)
        ctx.engine._apply_condition(subject, RECORD, ctx.source, ctx.actor.entity_id, expires_on=expires,
                                    data={"name": name, "label": f"{name}: {subject.display_name} cannot regain Hit "
                                                                 f"Points from regeneration {until}."})


def regeneration_refused(ctx: Any, row: dict[str, Any]) -> bool | None:
    """Refuse a regeneration healing row whose recipient is under a printed suppression of regeneration, before the
    healing is rolled. Without such a record (and on every other row) this answers nothing.

    This hook is called by ``combat/typed_executor.run_effects`` as a pure permission query, so it deliberately writes
    nothing: no event, no log line, no state. Asking twice gives the same answer and asking when nothing is suppressed
    leaves the fight untouched. The explanation belongs to the condition the creature carries, which ``suppressed_text``
    below reads back in the words of the printed ability that placed it."""
    if not isinstance(row, dict) or row.get("type") != "healing" or not row.get(MARK):
        return None

    for subject in effect_subjects(ctx, row, harmful=False):
        if _regeneration_held(subject) or any(rule.get("no_regeneration") for rule in condition_rules(subject)):
            return False
    return None


def _extra_or_else(ctx: Any, effect: dict[str, Any]) -> dict[str, Any]:
    """``extra_damage_or``: [{"of": "unmaking", "states": [...], "name", "label", "effects"}], a held rule: the extra damage an ability of
    that Aspect would deal a creature in one of these states may do this instead."""
    for row in (row for rule in condition_rules(ctx.actor, engine=ctx.engine) for row in rule.get("extra_damage_or") or ()):
        if row["of"] in str(ctx.source).lower() and ctx.target is not None and any(_in_state(ctx.engine, ctx.actor, ctx.target, state) for state in row["states"]):
            return {"type": "choose_effects", "name": row["name"], "options": [
                {"label": "Deal the extra damage", "effects": [{**effect, "kept": True}]}, {"label": row["label"], "effects": row["effects"]}]}
    return effect


def suppressed_text(engine: Any, holder: Any, row: Any, data: Any) -> dict[str, Any] | None:
    """The condition pill, in the words the printed ability used."""
    if (row or {}).get("condition_id") != RECORD:
        return None
    text = str((data or {}).get("label") or "")
    return {"text": text} if text else None




import copy


RIDER_DAMAGE_PREFIX = "condition:typed.rider_damage_state."


def activate(ctx: Any, spec: dict[str, Any]) -> None:

    numbers = dict(ctx.numbers)
    if spec.get("borrow_strength"):
        from .ability_checks import ability_modifier
        strength = ability_modifier(ctx.target, "str", engine=ctx.engine)
        numbers.update(key_mod=strength, attack_bonus=strength + ctx.target.proficiency_bonus)
    if spec.get("to_chosen_target"):
        spec = {**spec, "recipient": ctx.target.entity_id}
    for holder in effect_subjects(ctx, spec, harmful=False):
        name = RIDER_DAMAGE_PREFIX + _mark_slug(spec["name"])
        remove_conditions(ctx.engine, holder, ctx.source, ctx.actor.entity_id, name)
        ctx.engine._apply_condition(holder, name, ctx.source, ctx.actor.entity_id,
                                    expires_on=effect_expiry(ctx, spec, holder, condition=True),
                                    data={"spec": copy.deepcopy(spec), "numbers": numbers, "label": spec["name"],
                                          **({"rule": copy.deepcopy(spec["rule"])} if spec.get("rule") else {})})


def _states(holder: Any):
    return [condition for condition in holder.conditions.values() if condition.condition_id.startswith(RIDER_DAMAGE_PREFIX)]


def hit_states(engine: Any, attacker: Any, target: Any, spec: Any, total: int, natural: int, effective_ac: int) -> None:
    # Damage can end Concentration before the typed after_hit hook. Preserve
    # the states present when this hit was declared; a subsequently cancelled
    # hit has no after_hit and therefore pays no retaliation.
    from .paid_relocation import preserve_pending
    preserve_pending(engine, "_rider_hit_states")
    own = _states(attacker)
    received = [held for held in _states(target) if not held.data["spec"].get("while_temp_hp") or target.temporary_hp > 0]
    if not own and not received:
        # A prior cancelled hit may have left a snapshot; never revive an
        # expired rider on this pair's next unrelated hit.
        engine.__dict__.get("_rider_hit_states", {}).pop((attacker.entity_id, target.entity_id), None)
        return
    engine.__dict__.setdefault("_rider_hit_states", {})[(attacker.entity_id, target.entity_id)] = (own, received)


def _melee(ctx: Any, kind: str) -> bool:

    if kind == "unarmed":
        return True
    if kind == "weapon":
        return not ctx.typed.get("range_ft") and not ctx.source.endswith("#thrown")
    attacks = [row.get("attack_kind") for row in _walk_rows(ctx.typed.get("effects") or []) if row.get("type") == "attack"]
    return bool(attacks) and all(name in {"cultivation_melee", "melee", "unarmed"} for name in attacks)


def _fire(engine: Any, holder: Any, subject: Any, condition: Any, rows: list[dict[str, Any]], *, round_only: bool = False) -> None:

    if not rows or not subject.active:
        return
    spec = condition.data["spec"]
    source = holder if spec.get("bearer_acts") else engine.state.actors.get(condition.source_actor_id)
    if spec.get("requires_mark") and not bears_mark(holder, condition.source_actor_id, spec["requires_mark"]):
        return
    if spec.get("requires_condition") and not any(
            c.condition_id == CONDITION_PREFIX + spec["requires_condition"]
            and c.source_definition_id == condition.source_definition_id and c.source_actor_id == condition.source_actor_id
            for c in holder.conditions.values()):
        return
    flag = f"rider_damage:{condition.condition_id}_round_{engine.state.round_number}"
    if not round_only:
        flag += f"_turn_{engine.state.current_slot_index}_{subject.entity_id}"
    limited = round_only or spec.get("once_per_turn")
    if limited and holder.turn_flags.get(flag):
        return
    if limited:
        holder.turn_flags[flag] = True
    action = engine.action_catalog.get(condition.source_definition_id)
    if source is not None and action is not None:
        intent = getattr(engine, "_active_intent", None) or ActionIntent(
            intent_id=f"rider-trigger:{engine.state.event_sequence}", actor_id=source.entity_id,
            decision_id="rider-trigger", candidate_id=action.source_definition_id,
            state_version=engine.state.state_version, target_ids=(subject.entity_id,))
        ctx = Context(engine, source, action, intent, {"numbers": condition.data["numbers"]}, [subject], subject, {})
        if spec.get("recipient"):
            recipient = engine.state.actors[spec["recipient"]]
            ctx = ctx.on_hit_context(recipient)
        from .damage_context import lasting

        with lasting(engine, condition.source_definition_id):
            run_effects(ctx, rows)
        if spec.get("once"):
            engine._remove_condition_instance(holder, condition.instance_id, condition.source_definition_id)


def received_miss(engine, target, attacker):
    for held in _states(target):
        _fire(engine, target, attacker, held, held.data["spec"].get("received_miss", ()))


def melee_hit(ctx: Any, target: Any, kind: str) -> None:
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_rider_hit_states")
    captured = ctx.engine.__dict__.get("_rider_hit_states", {}).pop((ctx.actor.entity_id, target.entity_id), None)
    melee = _melee(ctx, kind)
    own, received = captured or (_states(ctx.actor), _states(target))
    for condition in own:
        spec = condition.data["spec"]
        if kind == "weapon" and spec.get("dealt_weapon_hit"):
            _fire(ctx.engine, ctx.actor, target, condition, spec["dealt_weapon_hit"])
        if spec.get("dealt_hit") and ctx.engine.state.current_actor_id == ctx.actor.entity_id:
            _fire(ctx.engine, ctx.actor, ctx.actor, condition, spec["dealt_hit"])
    for condition in own if melee else ():
        allowed = condition.data["spec"].get("dealt_kinds")
        if not allowed or kind in allowed:
            _fire(ctx.engine, ctx.actor, target, condition, condition.data["spec"].get("dealt_melee_hit") or [])
    for condition in received:
        spec = condition.data["spec"]
        if spec.get("against") and spec["against"] != ctx.actor.entity_id:
            continue
        if not spec.get("received_hostile_only") or ctx.actor.team_id != target.team_id:
            # "received_hit": any hit on the holder; "received_melee_hit": only a melee one.
            rows = [*(spec.get("received_hit") or []), *spec.get("received_melee_hit" if melee else "received_ranged_hit", [])]
            if spec.get("remember_attack"):
                _fire(ctx.engine, target, target, condition, [{**row, "against_attack": ctx.source} for row in rows])
            else:
                _fire(ctx.engine, target, ctx.actor, condition, rows)


def start(engine: Any, actor: Any) -> None:
    from . import furnace
    furnace.start(engine, actor)

    for holder in engine.state.actors.values():
        if not holder.active:
            continue
        for condition in _states(holder):
            spec = condition.data["spec"]
            if actor.entity_id == holder.entity_id:
                _fire(engine, holder, holder, condition, spec.get("own_turn_start") or [])
            if any(c.condition_id == CONDITION_PREFIX + "grappled" and c.source_actor_id == actor.entity_id
                   for c in holder.conditions.values()):
                _fire(engine, holder, actor, condition, spec.get("grappler_turn_start") or [])
            near = spec.get("near_hostile_turn_start") or {}
            if near and opposed(actor, holder) and engine._distance_actor_to_actor(holder, actor) <= int(near["radius_ft"]):
                _fire(engine, holder, actor, condition, near.get("effects") or [], round_only=bool(near.get("once_per_round")))


from collections.abc import Mapping



def apply(ctx, row):
    from .effect_endings import round_token

    target = ctx.target
    if target is None or not target.active:
        return
    # One duration roll per activation, shared by all failed-save recipients.
    key = ('rolled_condition_rounds', row['condition'], ctx.source)
    if key not in ctx.damage_cache:
        roll = ctx.engine.roller.roll(DiceSpec.model_validate(row['duration_dice']),
            actor_id=ctx.actor.entity_id, reason='CONDITION_DURATION')
        ctx.engine._record_roll(roll)
        ctx.damage_cache[key] = max(1, int(roll.total))
    run_effects(ctx, [{'type': 'condition', 'condition': row['condition'], 'applies_to': 'target',
        'expires_on': round_token(ctx.engine, ctx.damage_cache[key]), 'evidence': row.get('evidence', '')}])


def explicit_ability_bonus(ctx, row, kinds):
    # The contract passes None for the one dice an ordinary attack sequence shares
    # ("effect is None for attack-sequence dice"); a character
    # without this row is inert. Only a caller-supplied damage row opts in.
    if not isinstance(row, Mapping) or not row.get('damage_ability'):
        return None
    # Prefer an actual score; never borrow saving-throw proficiency.
    ability = str(row['damage_ability']).upper()
    score = getattr(ctx.actor, {'STR': 'strength_score', 'DEX': 'dexterity_score'}.get(ability, ''), None)
    return ((int(score) - 10) // 2 if score is not None else
            ability_modifier(ctx.actor, ability, engine=ctx.engine, numbers=ctx.numbers, fallback=0))




import copy


PASSAGE = "condition:typed.cone_passage"


def in_own_zone(engine: Any, owner: Any, creature: Any, terrain: Any = True) -> bool:
    """"A creature inside your <zone>": any active zone the owner made; ``terrain``: only of one of these terrains, or
    "ended <area name>": where that area lay when it ended ("when the field ends, each creature in it")."""
    if isinstance(terrain, dict):
        from . import zones

        if any(zones._inside(engine, creature, field) for field in zones.owned(engine, owner, terrain['area'])):
            return True
        return any(zone.active and zone.trigger_profile.get('name') in terrain['also_given']
                   and engine.action_catalog[zone.source_definition_id].parameters['typed'].get('giver') == owner.entity_id
                   and zones._inside(engine, creature, zone) for zone in engine.state.zones.values())
    if isinstance(terrain, str):
        from . import zones

        if terrain == "here":
            from .action_geometry import here
            return any(zones._inside(engine, creature, zone) for zone in here(engine, owner))
        if not terrain.startswith('ended '):
            return any(zones._inside(engine, creature, zone) for zone in zones.owned(engine, owner, terrain))
        return any(not zone.active and zone.owner_id == owner.entity_id and terrain.removeprefix("ended ") in zones.ground_names(zone)
                   and zones._inside(engine, creature, zone) for zone in engine.state.zones.values())
    return any(zone.active and zone.owner_id == owner.entity_id and engine._in_zone(creature, zone)
               and (terrain is True or set(terrain) & set((zone.trigger_profile or {}).get("terrain") or ()))
               for zone in engine.state.zones.values())


def in_state_now(ctx: Any, target: Any, state: str) -> bool:
    """The target's state ("at center": on the aim square; "beyond attack": the user is out of this attack's reach); for ``kindled`` in a strike, as the strike found it: its own fire does not count."""
    if state == "beyond attack":
        from .typed_reactions import _spec_reach
        return ctx.engine._distance_actor_to_actor(ctx.actor, target) > _spec_reach(ctx.typed["triggering_attack_spec"])
    if state == "at center":
        return (target.position.x, target.position.y) == ctx.typed.get("_area_centre")
    found = ctx.damage_cache.get("_was_kindled")
    return found[1] if state == "kindled" and found and found[0] == target.entity_id else _in_state(ctx.engine, ctx.actor, target, state)


def if_target_state(ctx: Any, eff: dict[str, Any]) -> None:
    """Run ``effects`` against the target, or in an area against each creature caught, that meets one of the row's states;
    ``of`` "self": when the user does; "owner": when whoever gave it this button does."""
    wanted = {f"condition:typed.{name}" for name in eff.get("conditions") or []}
    wanted |= {mark_condition_id(name, ctx.actor.entity_id) for name in eff.get("marks") or []}
    if eff.get("after_trade") and getattr(ctx.engine, "_event_told", {}).get("new_hold") != eff["after_trade"]:
        return
    own = eff.get("of")
    for target in effect_subjects(ctx, {"applies_to": own}, harmful=False) if own else [ctx.target] if ctx.target is not None else list(ctx.targets):
        meets = target.active and (
                bool(eff.get("bloodied")) and target.current_hp * 2 <= target.maximum_hp
                or bool(eff.get("immune_to")) and condition_immune(ctx.engine, target, str(eff["immune_to"]))
                or bool(eff.get("in_my_zone")) and in_own_zone(ctx.engine, ctx.actor, target, eff["in_my_zone"])
                or any(c.condition_id in wanted for c in target.conditions.values())
                or any(in_state_now(ctx, target, state) for state in eff.get("states") or ()))
        run_effects(ctx if own or target is ctx.target else replace(ctx, target=target, targets=[target]),
                    copy.deepcopy(eff.get("effects" if meets else "otherwise") or []))


def if_adjacent(ctx: Any, eff: dict[str, Any]) -> None:

    target = effect_subjects(ctx, eff, harmful=True)[0] if eff.get("applies_to") == "attacker" else ctx.target
    if target is not None and target.active and ctx.engine._distance_actor_to_actor(ctx.actor, target) <= 5:
        run_effects(replace(ctx, target=target, targets=[target]), copy.deepcopy(eff.get("effects") or []))


def cone_passage(ctx: Any, eff: dict[str, Any]) -> None:

    target = ctx.target
    area = ctx.typed.get("area") or {}
    aim = ctx.damage_cache.get("_checkpoint_aim")
    if target is None or not target.active or aim is None or not area.get("size_ft"):
        return
    cells = area_cells(ctx.engine, ctx.actor.position, aim, area) or ()
    extra = {}
    if eff.get("choose_allies"):
        from .needle import CHOICE, ask, checkpoint_id
        key = "_sabers_passage_allies"
        if key not in ctx.damage_cache:
            allies = sorted((a for a in ctx.engine.state.actors.values() if a.active
                             and a.entity_id != ctx.actor.entity_id and a.team_id == ctx.actor.team_id),
                            key=lambda a: a.entity_id)
            ids = [a.entity_id for a in allies]
            ctx.damage_cache[key] = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, key, ctx.source),
                ctx.actor, CHOICE + "sabers_passage_allies", ids, minimum=0, maximum=len(ids),
                labels={a.entity_id: a.display_name for a in allies}, allow_decline=True, preferred=ids,
                name=ctx.action.display_name,
                prompt=f"{ctx.action.display_name}: choose allies who can move through the line without "
                       f"Opportunity Attacks from creatures that failed the save until your next turn starts. No extra cost.") if ids else []
        extra["allies"] = list(ctx.damage_cache[key] or [])
    ctx.engine._apply_condition(target, PASSAGE, ctx.source, ctx.actor.entity_id, expires_on="START_OF_SOURCE_NEXT_TURN",
                                data={"team": ctx.actor.team_id, **extra, "cells": ";".join(f"{cell.x},{cell.y}" for cell in cells),
                                      "label": f"Makes no Opportunity Attacks against {ctx.actor.display_name}'s allies moving through the cut"})


def choose_hit_target(ctx: Any, eff: dict[str, Any]) -> None:
    from .choice_presentation import action_context
    from .needle import CHOICE, ask, checkpoint_id

    hit = []
    for target_id in ctx.damage_cache.get("_choose_hit_targets", ()):
        creature = ctx.engine.state.actors.get(target_id)
        if creature is not None and creature.active and creature.entity_id != ctx.actor.entity_id:
            hit.append(creature)
    if not hit:
        return
    ids = [creature.entity_id for creature in hit]
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "CHOOSE_HIT", ctx.source), ctx.actor, CHOICE + "choose_hit_target", ids,
                 labels={creature.entity_id: creature.display_name for creature in hit}, name=ctx.action.display_name,
                 prompt=f"{ctx.action.display_name}: {eff.get('prompt') or 'choose one creature you hit'}.",
                 prompt_context=action_context(ctx.engine, ctx.actor, ctx.source, hit[0]))
    chosen = next((creature for creature in hit if creature.entity_id == (picked or ids)[0]), hit[0])
    run_effects(replace(ctx, targets=[chosen], target=chosen), copy.deepcopy(eff.get("effects") or []))


def remember_choice_hits(ctx: Any, target: Any, hit: bool, critical: bool) -> None:
    """Resolution-local successful attacks for the opt-in choose_hit_target effect; no fight-history lookup."""
    if not hit or not any(row.get("type") == "choose_hit_target" for row in ctx.typed.get("effects") or []):
        return
    targets = ctx.damage_cache.setdefault("_choose_hit_targets", [])
    if target.entity_id not in targets:
        targets.append(target.entity_id)


def _unprovoking(engine: Any, reactor: Any, mover: Any, feet: Any) -> bool:
    """A rule's ``unprovoking``: true, the feet it may move in a turn before it provokes, or "first": the first enemy whose reach it leaves in a turn.
    Any other word is the state the enemy must be in ("hit this turn")."""
    if feet is True:
        return True
    if feet == "first":
        return mover.turn_flags.get("first_reach_left", reactor.entity_id) == reactor.entity_id
    if isinstance(feet, str):
        return _in_state(engine, mover, reactor, feet)
    from .hold_position import moved_ft
    from .movement_steps import context

    route = context(engine, mover)
    return moved_ft(engine, mover) + int(route.get("travelled_ft") or 0) + int(route.get("remaining_ft") or 0) <= feet


def passage_no_opportunity(engine: Any, reactor: Any, mover: Any) -> bool | None:
    if any(_unprovoking(engine, reactor, mover, rule["unprovoking"]) for rule in condition_rules(mover) if rule.get("unprovoking")):
        return False  # Clear Path: allies inside the area provoke none
    for condition in reactor.conditions.values():
        if condition.condition_id != PASSAGE or (condition.data or {}).get("team") != mover.team_id:
            continue
        if "allies" in condition.data and mover.entity_id not in condition.data["allies"]:
            continue
        if f"{mover.position.x},{mover.position.y}" in str((condition.data or {}).get("cells") or "").split(";"):
            return False
    return None




def sight_defense(ctx, target):
    from . import senses

    if senses.perceives_without_sight(ctx.engine, ctx.actor, target):
        return None
    return next((rule["attacked_with_if_sight"] for rule in condition_rules(target)
                 if rule.get("attacked_with_if_sight")), None)




import re


PREFIX = "condition:typed.state."


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")


def active(engine: Any, actor: Any, *names: str, payload: Any = None) -> Any:
    """The named state on ``actor`` (the condition instance or None); ``payload`` also requires the stored choice to match."""
    wanted = {PREFIX + slug(name) for name in names} | ({"condition:typed.hidden"} if "hidden" in names else set())
    return next((condition for condition in actor.conditions.values()
                 if condition.condition_id in wanted
                 and (payload is None or payload_matches((condition.data or {}).get("payload"), payload))), None)


def payload_matches(stored: Any, wanted: Any) -> bool:
    """Whether a state's stored payload has every field an if_state asks for (absent field: any)."""
    stored = stored if isinstance(stored, dict) else {}
    wanted = wanted if isinstance(wanted, dict) else {"pick": wanted}
    return all(stored.get(key) == value for key, value in wanted.items())


def state_payload(ctx: Any, eff: dict[str, Any]) -> dict[str, str] | None:
    """The choice a state carries: {menu_id, pick}, read from the existing menu / menu_pick.

    One function for every choose-one that starts a state (a Mantle benefit, a seat, a
    manifestation).  It only reads the pick the action already resolved, never a new menu mechanism:
    a menu_pick effect in this action (its menu and option), an effect tagged menu/option
    (menus.picked runs only the picked option's effects), or a compiled ability option
    (option_of / option_label, factory_compiler "Choose one").  None when the action makes no
    pick, or when it has more than one menu and so cannot say which one this state belongs to.
    """
    menu_id, pick = str(eff.get("menu") or ""), str(eff.get("option") or "")
    if not (menu_id and pick):
        row = next((row for row in (ctx.typed or {}).get("effects") or []
                    if isinstance(row, dict) and row.get("type") == "menu_pick"), None)
        if row:
            menu_id, pick = str(row.get("menu") or ""), str(row.get("option") or "")
    if not (menu_id and pick):
        menu_id, pick = str((ctx.typed or {}).get("option_of") or ""), str((ctx.typed or {}).get("option_label") or "")
    if not (menu_id and pick):
        rows = [row for row in (ctx.typed or {}).get("effects") or []
                if isinstance(row, dict) and row.get("type") == "menu" and row.get("id")]
        if len(rows) == 1:
            from .effect_eligibility import picks
            chosen = picks(ctx.engine, ctx.actor, str(rows[0]["id"]))
            menu_id, pick = str(rows[0]["id"]), str(chosen[0]) if chosen else ""
    return {"menu_id": menu_id, "pick": pick} if menu_id and pick else None


def context(engine: Any, actor: Any, source_id: str, targets: list[Any], numbers: dict[str, Any] | None = None) -> Any:
    """A typed_executor.Context for ``actor`` outside an action of its own (an event hook): the action whose source is ``source_id``
    (any of the actor's own actions when none), the given targets, and ``numbers`` (Proficiency Bonus, Cultivation Level)."""

    action = next((row for row in engine.action_catalog.values() if row.source_definition_id == source_id), None) \
        or next(iter(engine.action_catalog.values()))
    return Context(engine, actor, action, None, {"numbers": dict(numbers or {})}, list(targets), targets[0] if targets else None, {})


def state_subject(ctx: Any, eff: dict[str, Any]) -> list[Any]:
    """The creature(s) a state or if_state row names: its applies_to subjects, resolved by the engine's ordinary
    targeting (the same reader block_mark and block_condition use), or the user when the row names none.

    One resolver shared by state() and if_state().
    """
    return default_subjects(ctx, eff)


def last_dealt(engine: Any, actor: Any) -> int:
    return next((event.payload["rolled_or_pending_damage"] for event in reversed(engine.events)
                 if event.event_type == "DAMAGE_COMMITTED" and event.actor_id == actor.entity_id and event.payload["damage_type"] != "SELF"), 0)


def held_in(engine: Any, actor: Any, name: str) -> int:
    """The amount stored in a state ("held_in_<state>") or HP left to the nearest summon ("hp_of_<group>")."""
    if name.startswith("hp_of_"):
        from .summons import nearest
        creature = nearest(engine, actor, name.removeprefix("hp_of_"), actor)
        return creature.current_hp if creature else 0
    held = active(engine, actor, name.removeprefix("held_in_"))
    return held.data["holds"] if held else 0


def state(ctx: Any, eff: dict[str, Any]) -> None:
    """`holds`: a formula, {"dice", "formula"}: a roll to store, or {"options_of": [...]}: how many live benefits of those buttons, variants
    after a colon counted once.
    ``records`` keeps up to ``most`` distinct techniques behind the target's matching effects (end_effect selectors), newest last."""
    from .movement_budget import speed_changed
    from .movement_speeds import as_fast_as_it_walks

    if eff.get("declares_only"):
        return  # a declaration only: another ability owns this state (see the module docstring).
    engine, actor = ctx.engine, ctx.actor
    if isinstance(landing := eff.get("rule", {}).get("fall_damage_less"), dict):
        less = _roll(ctx, ctx.dice(landing["dice"], formula=landing["formula"]), "REDUCTION")
        eff = {**eff, "rule": {**eff["rule"], "fall_damage_less": less}}
    if (guard := eff.get("rule", {}).get("ac_against")) and guard.get("marked"):
        eff = {**eff, "rule": {**eff["rule"], "ac_against": {**guard, "owner": actor.entity_id}}}
    kind = eff.get('effect_kind')
    if kind is not None and kind not in {'ward', 'barrier', 'transformation', 'aura', 'stance', 'damage_reduction'}:
        raise ValueError('A state effect_kind must explicitly name a supported temporary effect category')
    name = str(eff.get("name") or ctx.action.display_name)
    condition_id = PREFIX + slug(name)
    payload = state_payload(ctx, eff)
    if ties := eff.get("tie"):
        payload = {"tie": save_context.pick(ctx.engine, ctx.actor, "tie", name, ties, subject=ctx.target, optional=False)[0]}
    if (eff.get("rule") or {}).get("untouched_by") == "in_flight":  # the technique it was just struck with, whoever uses it next
        from .event_filters import in_flight
        eff = {**eff, "rule": {**eff["rule"], "untouched_by": in_flight(engine).typed["source"].split("#")[0]}}
    if (cut := (eff.get("rule") or {}).get("cost_cut")) and cut.get("same_target"):
        eff = {**eff, "rule": {**eff["rule"], "cost_cut": {**cut, "same_target": ctx.target.entity_id if cut["same_target"] == "subject" else ctx.intent.target_ids[0]}}}
    if eff.get("veil_target"):
        eff = {**eff, "rule": {**eff["rule"], "viewers": [ctx.target.entity_id]}}
    if eff.get("veil_pair"):  # only the original target and the one chosen after it
        eff = {**eff, "rule": {**eff["rule"], "viewers": [ctx.damage_cache["_first_target"], ctx.target.entity_id]}}
    if eff.get("weapon") == "triggering":
        from .weapon_delivery import triggering_weapon

        if not (weapon := triggering_weapon(ctx)):
            return
        eff = {**eff, "weapon": weapon}
    if records := eff.get("records"):
        from .concentration import technique_of
        from .effect_endings import found

        old = active(engine, actor, name)
        sources = list(old.data["rule"]["records"]) if old else []
        for _, _, item in found(engine, ctx.target, records):
            source = technique_of(engine, item.source_definition_id)
            if source in sources:
                sources.remove(source)
            sources.append(source)
        if not sources:
            return
        eff = {**eff, "rule": {"records": sources[-ctx.formula(eff["most"]):]}}
    if place := (eff.get("lends_origin") or {}).get("saved_cell"):
        from .zones import zone_center
        if place == "trigger":
            at = engine.state.zones[engine._event_told["zone_id"]].center
        elif place == "aim":
            at = ctx.damage_cache.get("_checkpoint_aim") or ctx.intent.destination
        else:
            at = zone_center(ctx, {"center": place}, None)
        eff = {**eff, "lends_origin": {**eff["lends_origin"], "position": at.model_dump(), "label": eff["label"]}}
    if isinstance(eff.get("holds"), dict) and "dice" in eff["holds"]:
        eff = {**eff, "holds": _roll(ctx, ctx.dice(_effect_dice(ctx, eff["holds"]), formula=eff["holds"].get("formula")), "STORED")}
    elif isinstance(eff.get("holds"), dict):
        from .typed_reactions import _typed

        sources = {held.source_definition_id for held in actor.conditions.values()}
        benefits = {str(row.get("suboption") or row.get("option_label") or row.get("source")).partition(":")[0]
                    for source in sources for row in [_typed(engine, source)]
                    if (row.get("option_of") or row.get("source")) in eff["holds"]["options_of"]}
        eff = {**eff, "holds": len(benefits)}
    if eff.get("holds"):  # a store: this much joins what it already holds, up to ``most`` ("keeps": only the "new" amount, or the "best" of both)
        old, new = ctx.formula("held_in_" + slug(name)), ctx.formula(eff["holds"])
        stored = min({"new": new, "best": max(old, new)}.get(eff.get("keeps"), old + new), ctx.formula(eff["most"]) if "most" in eff else 999)
        eff = {**eff, "holds": stored, "label": f"{eff.get('label') or name}: {stored}" if eff["holds"] != "newest_concentration" else eff["label"]}
    if eff.get("maximum_hp"):  # {dice, formula, flat}: that many Hit Points more, or with "lose" its maximum is that much lower
        from . import maximum_hp  # "dealt": by what this use just dealt it (a list: only of these damage types)
        from .gate2_engine import dealt_since

        spec = eff["maximum_hp"]
        points = dealt_since(engine, actor, ctx.target, "INTENT_ACCEPTED", actor, kinds=spec["dealt"] if isinstance(spec["dealt"], list) else None) if spec.get("dealt") else _roll(ctx, ctx.dice(spec.get("dice"), flat=int(spec.get("flat") or 0), formula=spec.get("formula")), "MAXIMUM_HP")
    for subject in state_subject(ctx, eff):
        parent = active(ctx.engine, subject, eff["ends_with"]).instance_id if eff.get("ends_with") else None
        if eff.get("rule", {}).get("mask") == "prepared":
            from .information_results import waiting
            from .effect_endings import may_change
            if pending := next(waiting(engine, subject), None):
                if not may_change(ctx, subject, pending[0]):
                    continue
                parent = getattr(pending[0], "instance_id", None)
        if eff.get("maximum_hp") and spec.get("lose") and points <= maximum_hp.lost(subject, condition_id):
            continue  # it already bears as much: only a higher amount replaces it
        for other in eff.get("ends") or ():  # modes of which only one holds
            remove_conditions(engine, subject, None, actor.entity_id, PREFIX + slug(other))
        if eff.get("absorbs"):  # a reserve that takes its bearer's damage first: this much joins what it has left, up to ``most``
            left = sum(held.data["absorbs"] for held in subject.conditions.values() if held.condition_id == condition_id and held.source_actor_id == actor.entity_id)
            reserve = min(left + ctx.formula(eff["absorbs"]), ctx.formula(eff["most"]))
        if group := eff.get("suspended_from"):  # held aloft beneath this summon until either moves
            from .summons import owned_by

            pos = subject.position
            support = next((a for a in owned_by(engine, actor.entity_id, group) if a.position.x == pos.x and a.position.y == pos.y and a.position.z > pos.z > 0), None)
            if not support:
                continue
            eff = {**eff, "rule": {"flight_suspended": 1, "ends_on_move": support.entity_id}}
        # Replace the state whichever of the ability's options started it: a choose-one has one action per option.
        remove_conditions(engine, subject, None, actor.entity_id, condition_id, reason="REFRESHED")
        if eff.get("holds") == 0:
            continue  # nothing came in: nothing is stored
        if eff.get("kept"):  # only so many states of this family (the name before its last "_"): the oldest gives way
            family = [held for held in subject.conditions.values() if held.condition_id.startswith(condition_id.rsplit("_", 1)[0] + "_")]
            for oldest in family[:max(0, len(family) + 1 - eff["kept"])]:
                remove_conditions(engine, subject, None, actor.entity_id, oldest.condition_id)
        speed = engine._effective_speed(subject)
        engine._apply_condition(subject, condition_id, ctx.source, actor.entity_id,
                                expires_on=effect_expiry(ctx, eff, subject, condition=True) or "UNTIL_REMOVED",
                                data={"label": str(eff.get("label") or name.replace("_", " ").title()) + (f": {reserve}" if eff.get("absorbs") else ""),
                                      **({"ends_with_instance": parent} if parent else {}),
                                      **({"attacker": ctx.typed.get("triggering_source_id")} if eff.get("keep_attacker") else {}),
                                      **({"lasts_inside": eff["lasts_inside"], "voice": eff.get("voice")} if eff.get("lasts_inside") else {}),
                                      **({"place": subject.position.model_dump(mode="json") if eff["keep_place"] == "bearer" else eff["keep_place"]} if eff.get("keep_place") else {}),
                                      **({"absorbs": reserve} if eff.get("absorbs") else {}),
                                      **({"other_end": ctx.target.entity_id} if eff.get("other_end") == "target" else {}),
                                      **({"other_end": ctx.typed["protects"]} if eff.get("other_end") == "protected" else {}),
                                      **({"rule": {**({"effect_kind": kind} if kind is not None else {}), **(eff.get("rule") or {})}} if kind is not None or eff.get("rule") else {}),
                                      "ends_if_incapacitated": bool(eff.get("ends_if_incapacitated")),
                                      **({"ends_if_unconscious": True} if eff.get("ends_if_unconscious") else {}),
                                      **({"lends_origin": dict(eff["lends_origin"])} if eff.get("lends_origin") else {}),
                                      "range_for": dict(eff.get("range_for") or {}),
                                      **({"payload": payload} if payload else {}),
                                      # What the state itself grants: a condition rule (save_against), a larger
                                      # damage_soak die (or its dice better), immunity to being moved by lower CL, its Speeds and traits,
                                      # a larger unarmed damage die or more unarmed damage types, less falling damage,
                                      # and the one weapon it is about (chosen_weapon).
                                      **{key: eff[key] for key in ("weapon", "weapons", "soak_die", "soak_twice", "soak_top", "anchored", "on_expire", "also_on_removal", "ends_with_scene", "leap_ft", "jump_times", "passive_traits", "unarmed_die", "unarmed_types", "unarmed_step_to", "attack_types", "swap_types", "area_for", "weapon_types", "speed_delta", "fly_speed_ft", "flight_hover", "climb_speed_ft", "climb_ceiling", "swim_speed_ft", "burrow_speed_ft", "holds", "trail") if eff.get(key)},
                                      **{key: eff[key] if isinstance(eff[key], int) else ctx.formula(eff[key]) for key in ("fall_damage_less", "soak_least") if eff.get(key)},
                                      **as_fast_as_it_walks(ctx.engine, subject, eff),
                                      **({"on_failed_save": ctx.typed["on_failed_save"]} if eff.get("on_expire") and "on_failed_save" in ctx.typed else {}),
                                      **(condition_save_data(ctx, eff, subject) if eff.get("repeat_save") else {}),
                                      "numbers": {"pb": int(ctx.numbers.get("pb") or 0), "cl": int(ctx.numbers.get("cl") or 1),
                                                  **({k: ctx.numbers[k] for k in ("save_dc", "key_mod") if k in ctx.numbers} if eff.get("on_expire") else {}),
                                                  # what the event that put the state there measured: a delayed gain keeps its amount
                                                  **({"trigger_damage": ctx.numbers["trigger_damage"]} if "trigger_damage" in ctx.numbers else {})}})
        if eff.get("rule", {}).get("return_strike"):
            from .creature_passage import begin_passage
            begin_passage(ctx, subject, name)
        if eff.get("speed_delta"):  # on its own turn it can walk the feet gained at once
            speed_changed(engine, subject, engine._effective_speed(subject) - speed, ctx.source)
        held = next((held for held in subject.conditions.values() if held.condition_id == condition_id), None)
        if eff.get("next_save") and held:
            subject.turn_flags.setdefault("_round_next_save", []).append(held.instance_id)
        if held and (factor := eff.get("rule", {}).get("maximum_multiplier")):
            from . import maximum_hp
            maximum_hp.bind(engine, subject, held, subject.maximum_hp * (factor - 1),
                            label=name, current_delta=subject.maximum_hp * factor - subject.current_hp)
        if held and eff.get("rule", {}).get("extra_actions") and not subject.action_available:
            subject.action_available = True
            subject.turn_flags["extra_actions_spent"] = 1
        if eff.get("maximum_hp") and held:
            maximum_hp.bind(engine, subject, held, -points if spec.get("lose") else points, label=held.data["label"],
                            current_delta=0 if spec.get("lose") else points)
    from .zones import sync_inside
    sync_inside(engine, ctx.source)  # what an area does only to creatures in this state, or while its owner is in it


def expired(engine: Any, holder: Any, condition: Any) -> None:
    """A state whose time ran out does what its data says then ("on_expire"): spending or ending it early does not."""
    from .typed_reactions import generic_reaction_context

    if condition.data.get("technique"):
        from .technique_interception import resume
        return resume(engine, holder, condition)
    row = {"feature_id": condition.source_definition_id, "effects": condition.data["on_expire"], "numbers": condition.data.get("numbers")}
    ctx = generic_reaction_context(engine, engine.state.actors[condition.source_actor_id], holder, row)
    ctx.typed["triggering_source_id"] = condition.data.get("attacker")
    ctx.typed["on_failed_save"] = condition.data.get("on_failed_save")
    run_effects(ctx, row["effects"])


def state_holds(engine: Any, actor: Any, eff: dict[str, Any], subjects: list[Any], target: Any) -> bool:
    """Whether an if_state row holds: ``names`` on any of its subjects, ``states`` on its user, or ``target_states`` on the target (its user, when it has no other)."""
    return any(active(engine, subject, *map(str, eff.get("names") or ()), payload=eff.get("payload")) for subject in subjects) or any(
        _in_state(engine, actor, actor, state) for state in eff.get("states") or ()) or any(
        _in_state(engine, actor, target or actor, state) for state in eff.get("target_states") or ())


def if_state(ctx: Any, eff: dict[str, Any]) -> None:

    if eff.get("on_redirect") and (redirected := ctx.damage_cache.get("redirected")):
        holder, key, _ = redirected
        run_effects(ctx.on_hit_context(holder, typed={**ctx.typed, "tried": key}), eff["on_redirect"])
        return
    if eff.get("kept"):  # while this technique stands without Concentration
        from .concentration import technique_of
        from .effect_kinds import persisted
        if persisted(ctx.engine, ctx.actor, technique_of(ctx.engine, ctx.source)):
            run_effects(ctx, eff.get("effects") or [])
        return
    held = (ctx.damage_cache.get("spent_rider") == eff["spent_rider"] if eff.get("spent_rider")
            else state_holds(ctx.engine, ctx.actor, eff, state_subject(ctx, eff), ctx.target))
    run_effects(ctx, eff.get("effects" if held else "otherwise") or [])


def _range_for(state: dict[str, Any], typed: dict[str, Any]) -> Any:
    """What a state's ``range_for`` makes of an action's range: by the action's source, or ``"thrown": {"times": 2}`` for every
    thrown weapon, both ranges, the far one then without Disadvantage."""
    ranges = state.get("range_for") or {}
    if "thrown" in ranges and "Thrown" in str((typed.get("weapon") or {}).get("properties") or "") and typed.get("long_range_ft"):
        return int(typed["long_range_ft"]) * ranges["thrown"]["times"]
    return ranges.get(typed.get("source"))


def _wider(state: dict[str, Any], typed: dict[str, Any]) -> bool:
    """Whether a state's ``area_for`` {"of": abilities, "aspects", "add": feet, or feet by shape} widens this technique's area."""
    grown = state.get("area_for") or {}
    return bool(grown and typed.get("area")) and ((typed.get("option_of") or typed.get("source")) in grown.get("of", ())
                                                  or typed.get("aspect") in grown.get("aspects", ()))


def state_ranges(info: dict[str, Any]) -> list[Any] | None:
    """Precompile wider siblings, gated by the active state, so the legal-target listing uses the correct range or area.

    ``range_holding`` names a resource that also opens the wider range for as long as it is held."""
    import copy

    from .factory_compiler import _grow_area

    def ranged(rows):  # also a state chosen or answered with
        for row in rows if isinstance(rows, list) else rows.values() if isinstance(rows, dict) else ():
            if isinstance(row, dict) and row.get("type") == "state" and (row.get("range_for") or row.get("area_for")):
                yield row
            yield from ranged(row)

    made = []
    # One state may be given by several abilities (a Form learned, kept and replaced).
    states = {row["name"]: row for key in info["owned_ids"] for row in ranged((info["mechanics"].get(key) or {}).get("effects"))}
    for spec in states.values():
        for action in info["actions"]:
            typed = copy.deepcopy((action.parameters or {}).get("typed") or {})
            feet = _range_for(spec, typed)
            if _wider(spec, typed):
                _grow_area(typed, {"add_area_ft": spec["area_for"]["add"]})
                feet = action.range_ft
            elif feet is None:
                continue
            if feet == "ranged_weapon":  # as far as the normal range of the owner's ranged weapon
                feet = max((int(shot.range_ft or 0) for shot in info["actions"] if ((shot.parameters or {}).get("typed") or {}).get("weapon")), default=0)
            if feet is not None:
                typed["range_ft"] = feet = int(feet)
            made.append(action.model_copy(update={"source_definition_id": action.source_definition_id + "+range_" + slug(spec["name"]),
                                                 "range_ft": feet, "parameters": {**action.parameters, "typed": typed,
                                                                                       "state_range_rule": {"state": spec["name"], **({"holding": spec["range_holding"]} if spec.get("range_holding") else {})}}}))
            if spec.get("range_holding"):
                action.parameters["short_while_holding"] = spec["range_holding"]
    return made or None


def state_range_candidates(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is None:
        return None
    parameters = action.parameters or {}
    rule = parameters.get("state_range_rule")
    if parameters.get("short_while_holding") and not rule and actor.resources.get(parameters["short_while_holding"], 0):
        return False
    if rule:
        if rule.get("holding") and actor.resources.get(rule["holding"], 0):  # "while holding Martial Focus" needs no button
            return None
        return None if any(active(engine, actor, state) for state in rule.get('states', [rule.get('state')])) else False
    typed = parameters.get("typed") or {}
    if any(c.condition_id.startswith(PREFIX) and (_range_for(c.data or {}, typed) is not None or _wider(c.data or {}, typed)) for c in actor.conditions.values()):
        return False
    return None


def if_moved(ctx: Any, eff: dict[str, Any]) -> None:
    """Run after enough willing movement this turn, spending the limit only on a qualifying hit.

    {"type": "if_moved", "min_ft": 30, "once_per_turn": "wings", "effects": [...]}
    Uses the existing event-based distance counter; movement need not approach the target.
    """
    from .hold_position import moved_ft

    if moved_ft(ctx.engine, ctx.actor) < int(eff.get("min_ft") or 0):
        return
    flag = "typed_moved_hit:" + str(eff.get("once_per_turn") or "")
    if eff.get("once_per_turn"):
        if ctx.actor.turn_flags.get(flag):
            return
        ctx.actor.turn_flags[flag] = True
    run_effects(ctx, eff.get("effects") or [])


def if_aspect(ctx: Any, eff: dict[str, Any]) -> None:
    """A stance rider for a named Aspect; spend its per-turn limit only on that Aspect's hit.

    {"type": "if_aspect", "ids": ["tianxia.aspect.lightning"], "once_per_turn": "body_becomes_thunder", "effects": [...]}
    """

    if ctx.typed.get("aspect") not in (eff.get("ids") or []):
        return
    flag = "typed_aspect_hit:" + str(eff.get("once_per_turn") or "")
    if eff.get("once_per_turn"):
        if ctx.actor.turn_flags.get(flag):
            return
        ctx.actor.turn_flags[flag] = True
    run_effects(ctx, eff.get("effects") or [])


def if_answering(ctx: Any, eff: dict[str, Any]) -> None:
    """In an answer to damage: ``effects`` only when that damage is of one of these ``types``, or comes from a technique of one of these ``aspects``."""
    from .typed_reactions import _typed

    engine = ctx.engine
    if str(engine._typed_pending_damage_type).lower() in eff["types"] or _typed(engine, engine._active_action_source_id).get("aspect") in eff.get("aspects", ()):
        run_effects(ctx, eff["effects"])


def end_incapacitated_states(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """End explicitly opted-in states on Incapacitated or Unconscious."""
    if event_type not in ("CONDITION_APPLIED", "DAMAGE_COMMITTED", "TURN_STARTED"):
        return

    for actor in list(engine.state.actors.values()):
        incapacitated = any(rule.get("no_actions") for rule in condition_rules(actor))
        unconscious = actor.current_hp <= 0 or any(str(c.condition_id).endswith("unconscious") for c in actor.conditions.values())
        if not incapacitated and not unconscious:
            continue
        # The one who made the state holds the rest of it: a shared dose ends for both, whichever of them falls.
        sources = {(c.source_definition_id, c.source_actor_id) for c in actor.conditions.values()
                   if c.condition_id.startswith(PREFIX) and ((incapacitated and (c.data or {}).get("ends_if_incapacitated"))
                                                             or (unconscious and (c.data or {}).get("ends_if_unconscious")))}
        unconscious_sources = {c.source_definition_id for c in actor.conditions.values()
                               if unconscious and c.condition_id.startswith(PREFIX) and (c.data or {}).get("ends_if_unconscious")}
        for holder in list(engine.state.actors.values()):
            for source, maker in sources:
                remove_conditions(engine, holder, source, maker, reason="INCAPACITATED")
            for mid, modifier in list(holder.modifiers.items()):
                if (modifier.source_definition_id, modifier.source_actor_id) in sources:
                    del holder.modifiers[mid]
                    engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=actor.entity_id,
                                         target_ids=(holder.entity_id,), payload={"modifier_id": mid, "reason": "INCAPACITATED"})
        # New opt-in lifecycle also ends areas created by that same activation.
        # Historical incapacitated-only states retain their existing contract.
        from . import zones
        for zone in list(engine.state.zones.values()):
            if zone.active and zone.owner_id == actor.entity_id and zone.source_definition_id in unconscious_sources:
                zones.remove(engine, zone, "UNCONSCIOUS")




def owner_damage_type(ctx: Any, effect: dict[str, Any], kinds: list[str], targets: list[Any]) -> str | None:
    if not effect.get("owner_chooses_type") or len(kinds) < 2:
        return None
    from .choice_presentation import action_context
    from .needle import CHOICE, ask

    best = choose_damage_type(ctx, list(kinds), list(targets))
    name = str(effect.get("source_name") or ctx.action.display_name)
    target = targets[0] if targets else None
    slug = re.sub(r"[^a-z0-9_]+", "_", str(effect.get("source_feature") or name).lower())
    # The prompt names the feature, the action it rides on and the creature hit, as every owner prompt does (rule 9).
    hit_on = target.display_name if target is not None else "a creature"
    picked = ask(ctx.engine, ctx.intent, "TECHNIQUE_USE", ctx.actor, CHOICE + "owner_damage_type." + slug,
                 list(kinds), labels={kind: f"{kind.title()} damage" for kind in kinds}, preferred=[best],
                 target_id=target.entity_id if target is not None else None, name=name,
                 feature_id=str(effect.get("source_feature") or ""),
                 prompt=f"{name}: choose the damage type of your {ctx.action.display_name} against {hit_on}.",
                 prompt_context=action_context(ctx.engine, ctx.actor, ctx.source, target) if target is not None else None)
    return picked[0] if picked else best




def has_damage(effects: Any) -> bool:
    """Whether these effects contain immediate or recipient-turn damage."""
    for row in effects or []:
        if not isinstance(row, dict):
            continue
        if row.get('type') in ('damage', 'extra_damage'):
            return True
        if row.get('type') == 'periodic_damage_state':
            # periodic_damage_state stores these packets on the save's recipient and
            # delivers them at its turn start, just like own_turn_start below.
            packets = row.get('damage') or ([row] if row.get('dice') else [])
            if any(isinstance(packet, dict) and (packet.get('dice') or packet.get('flat'))
                   for packet in packets):
                return True
        if any(has_damage(row.get(key)) for key in (
                'on_fail', 'on_success', 'on_hit', 'on_miss', 'effects', 'own_turn_start')):
            return True
    return False




#: engine transient, never fight state: {"resolution": <transaction id>, "counts": {bucket: n}}
ATTRIBUTE = "_trigger_occurrence_counts"


def current_strike(engine: Any) -> dict | None:
    """Current typed strike, including its actual recipient and local scratch data."""
    return getattr(engine, '_trigger_strike', None)


@contextmanager
def strike_scope(engine: Any, actor: Any, target: Any):
    """Scope one attack attempt through its roll, reactions and all follow-up effects.

    Nested attacks get fresh scratch data and restore their parent even on exceptions.
    Consumers: Kindled Responses arbitration and Complete Aim recipient selection.
    Effects committed for after the attack run only on a completed attempt.
    """
    parent = current_strike(engine)
    engine._trigger_strike = {'actor': actor, 'target': target, 'scratch': {}}
    try:
        yield engine._trigger_strike
        for apply in engine._trigger_strike["scratch"].get("after_attack", ()):
            apply()
    finally:
        engine._trigger_strike = parent


def reset_on_intent(engine: Any, event: Any) -> None:
    """A retry on the same engine starts counting again even after a rollback.

    A failed transaction restores fight state, but transient attributes are not
    rolled back. INTENT_ACCEPTED marks each fresh traversal, including retries
    of the same transaction id. Engines that never count occurrences are inert.
    """
    if event.event_type == "INTENT_ACCEPTED" and hasattr(engine, ATTRIBUTE):
        setattr(engine, ATTRIBUTE, {})


def resolution(engine: Any) -> str:
    """The id of the resolution now resolving, or "" when nothing is resolving."""
    return str(getattr(engine, "_transaction_id", "") or "")


def bucket(engine: Any) -> dict[str, int]:
    """The counters of the resolution now resolving, fresh whenever the resolution changes."""
    current = resolution(engine)
    counts = getattr(engine, ATTRIBUTE, None)
    if not isinstance(counts, dict) or counts.get("resolution") != current:
        counts = {"resolution": current, "next": {}}
        setattr(engine, ATTRIBUTE, counts)
    return counts["next"]


def next_occurrence(engine: Any, name: str) -> int:
    """How many times ``name`` has already been reached in this resolution; 0 for the first time.

    Replay-stable: the same action run twice from the same state counts the same occurrences in the
    same order, because it asks the same questions in the same places.
    """
    counts = bucket(engine)
    seen = int(counts.get(name) or 0)
    counts[name] = seen + 1
    return seen
