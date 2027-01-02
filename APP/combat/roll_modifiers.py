"""Roll-modifier riders raise the printed damage roll instead of opening a second packet.

Several printed riders do not deal damage of their own; they modify a damage roll that is
already being made: Daemonic Cultivation's Demon Mark reads "once per turn when you damage
it, add Proficiency Bonus to the damage", and its Daemonic Augment option reads "add
Proficiency Bonus to one damage roll".  ``extra_damage`` is the typed home for both, but
``block_damage`` committed such a row as its own packet -- its own roll, its own reaction
window and (with no ``damage_types``) an "untyped" log line -- so a bonus never reached the
roll it was printed to modify, and the named bonus was invisible to the player.

This module recognises a *roll modifier*: a dice-free ``extra_damage`` whose printed
evidence adds a value **to** a damage roll or **to** the damage.  Rows that grant their own
damage ("you deal additional X damage", "the target takes extra X damage") keep their own
typed packet.  A modifier is then folded into the damage roll that reaches its target, at
whichever printed fold point that is:

* ``attack_damage_bonus`` for a typed attack -- this hook sees each attempt separately, with
  that attempt's real target, and is the ONLY place an attack's bonus is added.  An attack
  sequence shares one set of dice across every strike and every target (typed_executor
  ``_damage_dice`` at the top of ``block_attack``), and that dice is shaped before any strike
  is rolled, so a bonus added there would be paid on every strike -- including a missed one.
  Armed riders are reserved here and spent by ``attack_result`` after damage commits,
  before later hit subscribers can reuse the same clock, on the creature that was
  actually damaged; ``after_miss`` gives the rider back for a later attempt.
* ``damage_roll_bonus`` for a typed damage effect's own roll, which has already survived its
  save or its aim and therefore always lands.

An area rolls **once** for every creature in it and shares that roll between them, so a
bonus that names one creature is not part of the printed roll at all: the shared roll stays
exactly what the area printed, and the bound rider is added to that one creature's damage at
delivery through the ``deal_bonus`` seam in ``_deal_in_chain``.  A chosen "add ... to one
damage roll" option names no creature, so it is folded into the shared roll and charged once
for the whole area.

Folding *moves* a bonus, so the row's ordinary use-clock keys are recorded when damage
lands, after checking eligibility and effect/recipient vetoes. A row whose gate is already spent, that this
character's level does not allow, or that was not the chosen option is therefore never folded
and never charged.

The executor's per-turn gate is shared with ``_on_hit_bonuses`` (see
``typed_executor.on_hit_turn_key`` and ``spend_on_hit_rider``), so a rider consumed by the roll is not also fired as
its own packet afterwards, and a rider whose attack missed stays armed for a later hit.

Inert without an armed or sibling roll modifier: no subscriber contributes, no damage, no
new event, and every other ability and every saved fight is unchanged.
"""

from __future__ import annotations

from path_keys import CP_POOLS
import re
from typing import Any

# A printed "add/adds ... to ... damage (roll)": the bonus modifies a roll being made.
# Deliberately narrow, so rows that grant their own damage keep their own packet.
ROLL_MODIFIER = re.compile(
    r"\badd(?:s|ed)?\b[^.;]*?\bto\s+(?:one|a|an|the|that|its|this)\s+(?:\w+\s+){0,3}damage(?:\s+roll)?\b", re.I)
# A rider only about "this" creature ("when you damage it"). One that also names a weapon,
# a range or a damage type is left to the ordinary on-hit path, so this module never folds
# a bonus it has not fully qualified.
_BOUND_RIDER = re.compile(r"\bwhen you (?:damage|hit) it\b", re.I)
_RESTRICTED = re.compile(r"\b(unarmed|weapon|melee|ranged|natural weapon|"
                         r"acid|cold|fire|force|lightning|necrotic|poison|psychic|radiant|thunder)\b", re.I)
ONCE_PER_TURN = re.compile(r"\bonce (?:per|each) turn\b|\beach turn\b|\bduring each of your turns\b", re.I)

# Resolution-local bookkeeping (a damage_cache, so it never reaches a saved fight).
# _FOLDED marks a sibling row whose bonus already went into a roll; _RESERVED
# holds (creature id, turn-flag key, turn, source context, row) for a rider waiting to be spent by that creature's
# hit; _PENDING holds (creature id, rows) for a sibling folded into a roll that creature's
# attack has not resolved yet.
_FOLDED = "_roll_mod_folded"
_RESERVED = "_roll_mod_reserved"
_PENDING = "_roll_mod_pending"


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())


def is_roll_modifier(row: dict[str, Any] | None) -> bool:
    """Whether a typed ``extra_damage`` row modifies a damage roll rather than dealing its own.

    A dice-bearing row keeps its own packet (an added ``1d8`` is a second roll the printed
    text grants outright); this recognises only a flat, formula-driven bonus that the text
    adds to a roll or to the damage.
    """
    if not row or row.get("type") != "extra_damage" or row.get("dice"):
        return False
    return bool(ROLL_MODIFIER.search(_clean(row.get("evidence"))))


def _matched_row(rows: Any, evidence: str) -> dict[str, Any] | None:
    """Return the registered deferred modifier, retaining its amount and restrictions."""
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if row.get("deferred") and is_roll_modifier(row) and _clean(row.get("evidence")) == evidence:
            return row
        for branch in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
            found = _matched_row(row.get(branch), evidence)
            if found is not None:
                return found
    return None


def _armed_riders(ctx: Any, target: Any) -> list[tuple[Any, dict[str, Any], str, str]]:
    """The actor's armed, per-turn, roll-modifier riders that this target's damage triggers.

    Only the universal case is folded: bound to exactly this creature, a plain "add ... to
    the damage", no weapon/range/damage-type limit.  The executor's on-hit path owns every
    other rider, and the shared per-turn gate keeps one use per turn across both.
    """
    from . import typed_executor as te

    if target is None:
        return []
    out = []
    for modifier in list(ctx.actor.modifiers.values()):
        if modifier.target_field != "typed_on_hit":
            continue
        bound, evidence = (str(modifier.value).split("|", 2) + ["", ""])[:2]
        evidence = _clean(evidence)
        if not bound or bound != target.entity_id or not _BOUND_RIDER.search(evidence):
            continue
        if _RESTRICTED.search(evidence) or not ONCE_PER_TURN.search(evidence):
            continue
        if "during each of your turns" in evidence.lower() and ctx.engine.state.current_actor_id != ctx.actor.entity_id:
            continue
        action = ctx.engine.action_catalog.get(modifier.source_definition_id)
        typed = ((action.parameters or {}).get("typed") or {}) if action is not None else {}
        row = _matched_row(typed.get("effects"), evidence)
        if row is None:
            continue
        key, turn = te.on_hit_turn_key(ctx.engine, ctx.actor, modifier.source_definition_id, evidence)
        if not te.on_hit_rider_available(ctx.engine, ctx.actor, key, turn, target.entity_id):
            continue  # this turn's use is already spent
        source_ctx = ctx.on_hit_context(target, action=action, typed=typed,
                                        damage_cache={"_potency_used": True, "_bonus": True})
        immediate = {**row, "deferred": False, "applies_to": "target"}
        if not _permitted(source_ctx, immediate, [target]):
            continue
        out.append((source_ctx, immediate, key, turn))
    return out


def _fold_armed(ctx: Any, target: Any, *, commit: bool) -> int:
    """Sum the armed roll modifiers for ``target`` and record how to consume each.

    ``commit`` spends the executor's per-turn gate now, for a roll that always lands (a typed
    damage effect's own roll, or a rider delivered to one recipient of a shared area roll).
    The attack path reserves against the creature instead and lets that creature's own
    ``attack_result`` commit, so a miss gives the rider back.
    """
    from . import typed_executor as te

    total = 0
    held_keys = set()
    held_clocks = set()
    for source_ctx, row, key, turn in _armed_riders(ctx, target):
        clocks = {(field, row[field]) for field in ("once_per_turn", "once_per_fight") if row.get(field)}
        if key in held_keys or clocks & held_clocks:
            continue
        amount = source_ctx.formula(row.get("formula")) + int(row.get("flat") or 0)
        if not amount:
            continue
        if commit and not te.spend_on_hit_rider(ctx.engine, ctx.actor, key, turn, target.entity_id):
            continue
        total += amount
        held_keys.add(key)
        held_clocks.update(clocks)
        if commit:
            _consume(source_ctx, row)
        else:
            ctx.damage_cache.setdefault(_RESERVED, []).append((target.entity_id, key, turn, source_ctx, row))
    return total


def _shared_roll(ctx: Any) -> list[str]:
    """The creature ids sharing one roll, or ``[]`` when this roll reaches one creature alone.

    The shared query lives below in this module (area_recipients), for the same "one roll, several creatures" case.
    """
    return area_recipients(ctx)


def _fold_siblings(ctx: Any, *, target: Any = None, pending: bool = False, hit_rows=()) -> int:
    """Fold the activation's own sibling roll modifiers into the roll being made.

    A chosen "add ... to one damage roll" option is a sibling of the effect it modifies, so
    it is added to that effect's printed roll and then suppressed as a packet.  A row is
    folded only when the shared ``effect_eligibility`` contract allows it, so a spent
    once-per-turn gate, a level this character is not yet at, and an option that was not
    chosen are all left to the ordinary path.

    ``pending`` records the rows against ``target`` while the roll is still being made: an
    attack that misses hands the option back so a later attempt can fold it instead.
    """
    from . import typed_executor as te

    total = 0
    rows: list[dict[str, Any]] = []
    held_clocks = set()
    recipient_ctx = ctx.on_hit_context(target) if target is not None else ctx
    for row in [*(ctx.typed.get("effects") or []), *hit_rows]:
        if not is_roll_modifier(row) or ctx.damage_cache.get(f"{_FOLDED}:{id(row)}"):
            continue
        if row.get("deferred"):
            continue  # registration is not qualification of a later trigger
        clocks = {(field, row[field]) for field in ("once_per_turn", "once_per_fight") if row.get(field)}
        if clocks & held_clocks:
            continue  # the first folded row reserves this damage use until attack_result
        recipients = ctx.damage_cache.get("_area_targets") or recipient_ctx.targets
        if not recipients or not all(
            [s.entity_id for s in te.effect_subjects(recipient_ctx.on_hit_context(subject), row, harmful=True)]
            == [subject.entity_id]
            and _permitted(recipient_ctx.on_hit_context(subject), row, [subject])
            for subject in recipients):
            # A shared roll may fold only if every recipient permits the bonus.
            # Mixed eligibility retains the ordinary row's recipient filtering.
            continue
        amount = ctx.formula(row.get("formula")) + int(row.get("flat") or 0)
        if not amount:
            continue
        ctx.damage_cache[f"{_FOLDED}:{id(row)}"] = True
        rows.append(row)
        held_clocks.update(clocks)
        total += amount
        if not pending:
            _consume(ctx, row)
    if pending and rows and target is not None:
        ctx.damage_cache.setdefault(_PENDING, []).append((target.entity_id, rows))
    return total


def _permitted(ctx: Any, row: dict[str, Any], subjects: Any) -> bool:
    """Keep eligibility, all damage clocks and recipient vetoes before moving a row."""
    from .effect_eligibility import eligible
    from .typed_executor import _subject_refused
    from .equipment_properties import paid_projectile_effect
    from .creature_types import kind_effect_allowed
    from .effect_eligibility import effect_allowed as type_allowed
    from .item_uses import property_effect_allowed
    from .typed_executor import regeneration_refused
    from .effect_eligibility import self_hp_state_effect_allowed as self_state_allowed

    if not eligible(ctx, row):
        return False
    if any(row.get(field) and ctx.actor.turn_flags.get(f"{prefix}:{row[field]}")
           for field, prefix in (("once_per_turn", "typed_once_turn"),
                                 ("once_per_fight", "typed_round_once"))):
        return False
    # The effect_allowed rules except this module's own suppress_folded_sibling (the caller excludes
    # itself, as the old effect_permitted query did), then every subject must be admissible.
    replies = (paid_projectile_effect(ctx, row), kind_effect_allowed(ctx, row), type_allowed(ctx, row),
               property_effect_allowed(ctx, row), regeneration_refused(ctx, row), self_state_allowed(ctx, row))
    return not any(reply is False for reply in replies) and all(
        not _subject_refused(ctx, row, subject) for subject in subjects)


def _consume(ctx: Any, row: dict[str, Any]) -> None:
    """Record the same use keys as run_effects and block_damage, once damage lands."""
    from .effect_eligibility import modifier_gate

    gate = row.get("modifier_once")
    if gate:
        modifier_gate(ctx.engine, ctx.actor, row, spend=True)
        ctx.damage_cache[("modifier_once", gate)] = True
    for field, prefix in (("once_per_turn", "typed_once_turn"), ("once_per_fight", "typed_round_once")):
        if row.get(field):
            ctx.actor.turn_flags[f"{prefix}:{row[field]}"] = True


def fold_into_attack(ctx: Any, target: Any, effect_row: dict[str, Any] | None) -> int | None:
    """Add a bound rider and a chosen "one damage roll" option to one attack's damage.

    This hook runs once per attempt with that attempt's real target, so neither a retargeted
    attack nor a second target nor a second strike repeats the bonus.  Both contributions are
    reserved rather than spent: ``attack_result`` commits the rider for the creature that was
    damaged, and ``after_miss`` gives both back for a later attempt.
    """
    if ctx.damage_cache.get("_bonus"):
        return None  # this roll is itself a rider's own packet
    hit_rows = (effect_row or {}).get("on_hit") or []
    total = _fold_armed(ctx, target, commit=False) + _fold_siblings(
        ctx, target=target, pending=True, hit_rows=hit_rows)
    return total or None


def fold_confirmed_rows(ctx: Any, target: Any, rows: list[dict]) -> int:
    """Attack loadouts use the same eligibility, reservation and clock delivery as siblings."""
    return _fold_siblings(ctx, target=target, pending=True, hit_rows=rows)


def fold_into_damage(ctx: Any, effect_row: dict[str, Any] | None, kinds: list[str] | None) -> int | None:
    """Add a bound rider and a chosen option to a typed damage effect's printed roll.

    ``effect_row`` is ``None`` for the shared dice of an attack sequence (typed_executor
    ``block_attack``).  That dice is shaped once, before any strike or target is rolled, so
    nothing is added there; ``attack_damage_bonus`` is the per-attempt fold point.  A typed
    damage roll has already survived its save or its aim, so what lands here is committed.
    """
    if ctx.damage_cache.get("_bonus"):
        return None
    if effect_row is None:
        return None  # an attack sequence's shared dice: see attack_damage_bonus
    # A row that is itself a roll modifier keeps its own packet and never folds options into itself.
    total = 0 if is_roll_modifier(effect_row) else _fold_siblings(ctx)
    if _shared_roll(ctx):
        # One roll, several creatures. The printed option names no creature, so it joins the
        # shared roll; a bound rider names one creature, so it is not in this roll at all and is
        # delivered per recipient by the deal_bonus hook instead.
        return total or None
    return (_fold_armed(ctx, ctx.target, commit=True) + total) or None


def deliver_to_recipient(ctx: Any, subject: Any, amount: int) -> int | None:
    """Add a bound rider to its creature's damage, including a flat damage packet.

    Fixed damage has no dice hook, so its bound rider is folded here too. The
    shared per-turn gate skips riders already folded into a roll or attack.
    An area's shared roll stays exactly what it printed. Whether its marked creature is
    rolled for first or last decides whether ``damage_roll_bonus`` is reached for it at all --
    a cached roll is reused without calling that hook -- so the decision is made here, per
    recipient, rather than once at the roll.  The use is charged here because this creature has
    only just been damaged.  Every other creature, and any roll of its own, is untouched.
    """
    if ctx.damage_cache.get("_bonus"):
        return None
    if subject is None or amount <= 0:
        return None
    # Next-roll records held by the damage's source: read only when this damage is really delivered,
    # so a miss or a fully negated packet never spends one.
    extra = sum(int(held["amount"]) for held in roll_modifiers(
        ctx.engine, ctx.actor, "damage", ctx.source, target=subject.entity_id,
        damage_type=getattr(ctx.engine, "_typed_pending_damage_type", None)))
    return (_fold_armed(ctx, subject, commit=True) + extra) or None


def commit_reservation(ctx: Any, target: Any, hit: bool, critical: bool) -> None:
    """Spend landed reservations before later hit subscribers make their own damage rolls."""
    from . import typed_executor as te

    if not hit:
        return
    if ctx.attack_damage_context is not None:
        target = ctx.engine.state.actors[ctx.attack_damage_context.target_id]
    reserved = ctx.damage_cache.get(_RESERVED) or []
    for creature, key, turn, source_ctx, row in reserved:
        if creature == target.entity_id:
            if te.spend_on_hit_rider(ctx.engine, ctx.actor, key, turn, target.entity_id):
                _consume(source_ctx, row)
    held = [entry for entry in reserved if entry[0] != target.entity_id]
    if held:
        ctx.damage_cache[_RESERVED] = held
    else:
        ctx.damage_cache.pop(_RESERVED, None)
    # A sibling folded into this creature's roll was made; keep it folded.
    for creature, rows in ctx.damage_cache.get(_PENDING) or []:
        if creature == target.entity_id:
            for row in rows:
                _consume(ctx, row)
    pending = [entry for entry in ctx.damage_cache.get(_PENDING) or [] if entry[0] != target.entity_id]
    if pending:
        ctx.damage_cache[_PENDING] = pending
    else:
        ctx.damage_cache.pop(_PENDING, None)


def release_reservation(ctx: Any, target: Any) -> None:
    """A miss on this creature damaged nothing, so its rider and option stay unspent."""
    held = [entry for entry in ctx.damage_cache.get(_RESERVED) or [] if entry[0] != target.entity_id]
    if held:
        ctx.damage_cache[_RESERVED] = held
    else:
        ctx.damage_cache.pop(_RESERVED, None)
    pending = [entry for entry in ctx.damage_cache.get(_PENDING) or [] if entry[0] != target.entity_id]
    for creature, rows in ctx.damage_cache.get(_PENDING) or []:
        if creature == target.entity_id:
            for row in rows:
                ctx.damage_cache.pop(f"{_FOLDED}:{id(row)}", None)
    if pending:
        ctx.damage_cache[_PENDING] = pending
    else:
        ctx.damage_cache.pop(_PENDING, None)


def suppress_folded_sibling(ctx: Any, row: dict[str, Any]) -> bool | None:
    """A sibling roll modifier already folded into this activation's roll is not a packet.

    The fold records the ordinary clocks when damage lands (immediately for a damage
    effect, attack_result for an attack). Suppression consumes nothing and cannot turn
    an unqualified deferred registration into an immediate effect.
    """
    if not is_roll_modifier(row) or not ctx.damage_cache.get(f"{_FOLDED}:{id(row)}"):
        return None
    return False
# ---------------------------------------------------------------- next-roll modifier records
# One record for every printed "modify a later roll" rider: an amount (a number, "pb" or a dice
# string), the roll it changes (attack, damage, healing, save, check, or the holder's own save_dc; a row naming "rolls" instead of
# "roll" holds ONE record that the next roll of any listed kind spends, for printed "its next
# attack roll, ability check, or saving throw" dice), an optional scope (which source or
# target it applies against, which save categories or damage types), how it is spent (the next
# qualifying roll, while held, or until it expires) and its printed expiry.
# combat/typed_executor.py reads it at the attack, save and damage checkpoints through
# roll_modifiers(); the condition carries the printed deadline (effect_expiry), so a held record
# ends when its state ends and a saved fight reloads it unchanged (plain strings, numbers, lists).
ROLL_RECORD = "condition:typed.roll_modifier"
# "attacked": an attack made against the creature; its amount counts for the creature, like Armor Class.
ROLLS = frozenset({"attack", "attacked", "checked", "damage", "healing", "save", "check", "critical", "save_dc"})


def _names(value: Any) -> list[str]:
    return [str(item) for item in (value if isinstance(value, (list, tuple)) else [value]) if item not in (None, "")]


def _name_matches(wanted: Any, actual: str | None) -> bool:
    """A source or target id matches exactly, as a family prefix, a '.'/':' family, or by the way it is used ("#conducted_spear")."""
    if not wanted:
        return True
    if actual is None:
        return False
    for name in _names(wanted):
        if actual == name or actual.startswith(name + ":") or actual.startswith(name + ".") \
                or (name.endswith((".", ":")) and actual.startswith(name)) or name[0] == "#" and name in actual:
            return True
    return False


def _record_matches(data: dict[str, Any], sources: tuple[str | None, ...], target: str | None,
                    against: Any, damage_type: str | None, weapon: str | None = None) -> bool:
    scope = data.get("scope") if isinstance(data.get("scope"), dict) else {}
    if not any(_name_matches(scope.get("source"), name) for name in sources) or not _name_matches(scope.get("target"), target):
        return False
    if scope.get("not_target") and target in (None, scope["not_target"]):
        return False
    if scope.get("weapon") == "none":  # only a roll made without one: a Cultivation Attack
        if weapon is not None:
            return False
    elif scope.get("weapon") == "unarmed":
        if "unarmed" not in str(weapon):
            return False
    elif scope.get("weapon") and (weapon is None if scope["weapon"] is True else scope["weapon"] != weapon):
        return False  # tied to one weapon: only a roll made with that weapon counts; true: any weapon attack
    categories = {str(item) for item in (against or ())}
    named = _names(data.get("against")) + _names(scope.get("against"))
    if named and not any(name in categories or f"category:{name}" in categories for name in named):
        return False
    kinds = {str(item).lower() for item in _names(data.get("damage_types")) + _names(scope.get("damage_types"))}
    if kinds and str(damage_type or "").lower() not in kinds:
        return False
    return True


def _amount(engine: Any, holder: Any, held: Any, value: Any) -> int:
    """A record's amount: a signed number, "pb"/"half_pb" (the user's Proficiency Bonus) or a dice string ("-1d4")."""
    if value is None or value == "":
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().lower().replace(" ", "")
    sign = -1 if text.startswith("-") else 1
    text = text.lstrip("+-")
    user = engine.state.actors.get(getattr(held, "source_actor_id", None) or "") or holder
    pb = int(getattr(user, "proficiency_bonus", 0) or 2)
    if text == "pb":
        return sign * pb
    if text == "half_pb":
        return sign * (pb // 2)
    match = re.fullmatch(r"(\d+)d(\d+)", text)
    if match:
        from .gate2_runtime_models import DiceSpec
        rolled = engine.roller.roll(DiceSpec(count=int(match.group(1)), sides=int(match.group(2)), modifier=0),
                                    actor_id=holder.entity_id, reason="ROLL_MODIFIER")
        return sign * int(rolled.total)
    return sign * int(text)


def eased(engine: Any, creature: Any, amount: int) -> int:
    """One amount on a creature's roll after its rules on penalties: ``eases_penalties`` takes that much off each,
    ``turns_penalty`` makes the next one an equal bonus and is then over."""
    if amount >= 0:
        return amount
    for held in list(creature.conditions.values()):
        if ((held.data or {}).get("rule") or {}).get("turns_penalty"):
            from .condition_requirements import remove_instance
            remove_instance(engine, creature, held.instance_id, held.source_definition_id)
            return -amount
    less = max((((held.data or {}).get("rule") or {}).get("eases_penalties") or 0 for held in creature.conditions.values()), default=0)
    return min(0, amount + less)


def harden(engine: Any, holder: Any, held: Any) -> None:
    """``hardens: n``: a lasting modifier or reduction has just counted and grows by n, as often as its giver's Proficiency Bonus."""
    data, times = held.data, held.data.get("hardened", 0)
    if times < engine.state.actors[held.source_actor_id].proficiency_bonus:
        amount = _amount(engine, holder, held, data["amount"]) + data["hardens"]
        label = {"label": f"{data['label'].rsplit(' ', 1)[0]} {amount}"} if data.get("label") else {}  # it ends in the amount
        engine._update_condition_data(holder, held, {**data, **label, "amount": amount, "hardened": times + 1}, held.source_definition_id)


def _record(row: dict[str, Any]) -> dict[str, Any]:
    roll = str(row.get("roll") or "").lower()
    rolls = [name.lower() for name in _names(row.get("rolls")) if name.lower() in ROLLS]
    consume = str(row.get("consume") or "next").lower()
    record = {"roll": roll, "consume": consume,
              "scope": dict(row.get("scope") or {}), "expires": str(row.get("expires") or "")}
    if rolls:
        record["rolls"] = rolls
    for key in ("on_success", "amount", "mode", "label", "once_per_turn", "against", "damage_types", "lowest", "kinds", "checks", "untrained", "hardens"):
        if row.get(key) is not None:
            record[key] = row[key]
    return record


def _harmful(row: dict[str, Any]) -> bool:
    mode = str(row.get("mode") or "").upper()
    if mode == "DISADVANTAGE":
        return True
    if mode == "ADVANTAGE":
        return False
    amount = row.get("amount")
    if isinstance(amount, (int, float)):
        return amount < 0
    return str(amount or "").strip().startswith("-")


def apply(ctx: Any, row: dict[str, Any]) -> None:
    """Hold one roll-modifier record on its subject for its printed deadline."""
    from .typed_amounts import effect_flat
    from .typed_executor import effect_subjects, effect_expiry

    if row.get("formula"):
        row = {**row, "amount": ctx.formula(row["formula"])}
    if row.get("flat_by_cl"):
        row = {**row, "amount": effect_flat(row, ctx.numbers)}
    record = _record(row)
    if record["scope"].get("weapon") == "triggering":
        from .weapon_delivery import triggering_weapon

        record["scope"]["weapon"] = triggering_weapon(ctx)
    if row.get("vs") == "others":  # "attacking creatures other than you"
        record["scope"] = {**record["scope"], "not_target": ctx.actor.entity_id, "target": None}
    for subject in effect_subjects(ctx, row, harmful=_harmful(row)):
        if row.get("vs") == "first":  # against the creature an extra_targets row measures from
            record["scope"]["target"] = ctx.damage_cache["_first_target"]
        elif row.get("vs") and row["vs"] != "others":  # only between these two: "the next attack roll it makes against you", "one save you make against it"; "target": even when an ally holds it
            record["scope"]["target"] = (ctx.target if subject is ctx.actor or row["vs"] == "target" else ctx.actor).entity_id
        expires = effect_expiry(ctx, row, subject, condition=True)
        ctx.engine._apply_condition(subject, ROLL_RECORD, ctx.source, ctx.actor.entity_id,
                                    expires_on=expires, data={**record, "expires": record["expires"] or expires or ""})


def critical_ranges(engine: Any, attacker: Any, weapon: str | None, target: str, role=None) -> list[int]:
    """The critical ranges a "critical" row gives this weapon's attacks on ``target``: 19 for "crits on 19-20", 21 for "cannot".
    A "next" one is spent by the attack that reads it."""
    from .condition_requirements import remove_instance

    held = [c for c in attacker.conditions.values() if c.condition_id == ROLL_RECORD and (c.data or {}).get("roll") == "critical"
            and (c.data.get("scope") or {}).get("pair_role", role) == role and _record_matches(c.data, (None,), target, None, None, weapon)]
    for c in held:
        if c.data.get("consume") == "next":
            remove_instance(engine, attacker, c.instance_id, c.source_definition_id or "system:roll_modifier.consumed")
    return [int(c.data["lowest"]) for c in held]


def roll_modifiers(engine: Any, creature: Any, roll: str, source: str | None = None, *, target: str | None = None,
                   against: Any = None, damage_type: str | None = None, weapon: str | None = None, check: str | None = None) -> list[dict[str, Any]]:
    """The applicable records on ``creature`` for one ``roll``, consuming the "next" ones.

    ``scope.aspect`` limits the roll to that Aspect, e.g. "tianxia.aspect.fire".
    Each answer is ``{"amount": int, "mode": str | None, "source_id": str | None}``.
    ``source`` is the ability or effect the roll belongs to (an attack's action, a save's
    cause, a damage packet's origin); a record scoped against another source is left
    untouched. ``against`` are the save categories already named for the roll and
    ``damage_type`` its damage type, for records that scope on them. A record holding
    "rolls" (several kinds) answers the next roll of any listed kind. A "held" record
    stays while its condition is held and ends with it; ``holder`` tests a state at roll time; "until_expiry" is never spent by
    a roll; "next" is removed here, exactly once.
    """
    from .creature_types import matches
    from .effect_endings import ability_of
    from .typed_reactions import _typed

    answers: list[dict[str, Any]] = []
    if creature is None or roll not in ROLLS:
        return answers
    from .tempers import active
    if roll == "save" and against:
        held = active(creature)
        change = sum(n for label, name, n in (("frightened", "Skittish", -1), ("charmed", "Headstrong", 1),
                                              ("stunned", "Drowsy", 1)) if label in against and name in held)
        if change:
            answers.append({"amount": change, "mode": None, "source_id": source})
    if roll == "check" and "Nosy" in active(creature):
        change = {"perception": 2, "stealth": -2}.get(str(check).lower(), 0)
        if change:
            answers.append({"amount": change, "mode": None, "source_id": source})
    sources = (source, ability_of(engine, source))  # a scope names the action, or the ability it belongs to
    records = [(held, dict(held.data or {})) for held in creature.conditions.values() if held.condition_id == ROLL_RECORD]
    # An area gives those inside it its rule's "rolls" records for as long as they stay ("+2 to attack rolls").
    records += [(held, {**row, "consume": "held"}) for held in creature.conditions.values()
                for row in ((held.data or {}).get("rule") or {}).get("rolls") or []]
    # A mark can grant successive rolls a die, not all its dice to the first roll.
    used = set()
    for held, data in records:
        kinds = [str(name).lower() for name in _names(data.get("rolls"))] or [str(data.get("roll") or "").lower()]
        if roll not in kinds or not _record_matches(data, sources, target, against, damage_type, weapon):
            continue
        scope = data.get("scope") or {}
        if by := scope.get("by"):  # the grantor's side, or another member of that side
            user = engine.state.actors[held.source_actor_id]
            if engine.state.actors[target].team_id != user.team_id or by == "ally" and target == user.entity_id:
                continue
        if scope.get("queue") in used:
            continue
        if scope.get("aspect") and _typed(engine, source).get("aspect") != scope["aspect"]:
            continue
        if scope.get("weapon_group"):
            from .factory_compiler import in_group
            if not in_group(_typed(engine, weapon), scope["weapon_group"]):
                continue
        if roll == "save_dc" and (target is None) == bool(data.get("kinds") or data.get("against") or scope.get("target")):
            continue  # the DC is raised for everyone at once, or for each creature of these "kinds" and each save "against" this
        if roll in ("check", "checked") and data.get("checks") and check not in data["checks"]:  # only these checks ("Cultivation Check")
            continue
        if data.get("untrained") and _typed(engine, weapon).get("proficient") is not False:
            continue  # only an attack with a weapon its user is not proficient with
        if data.get("kinds") and not matches(engine.state.actors[target], data["kinds"]):
            continue
        if data.get("holder"):
            from .event_filters import _in_state
            if not _in_state(engine, creature, creature, data["holder"]):
                continue
        if data.get("facing"):  # only against a creature in this state ("hemmed"), as whoever granted this sees it
            from .event_filters import _in_state
            if not _in_state(engine, engine.state.actors[held.source_actor_id], engine.state.actors[target], data["facing"]):
                continue
        once = data.get("once_per_turn")
        if once and data.get("each"):
            once = f"{once}:{target}"  # once per turn against each creature
        if once and creature.turn_flags.get(f"typed_once_turn:{once}"):
            continue
        amount = _amount(engine, creature, held, data.get("amount"))
        if roll != "save_dc":
            amount = eased(engine, creature, amount)
        mode = data.get("mode")
        if not amount and not mode:
            continue
        if queue := scope.get("queue"):
            used.add(queue)
        answers.append({"amount": amount, "mode": mode, "source_id": held.source_definition_id})
        if data.get("on_success"):
            answers[-1].update(on_success=data["on_success"], giver=held.source_actor_id)
        if once:
            creature.turn_flags[f"typed_once_turn:{once}"] = True
        if data.get("hardens"):
            harden(engine, creature, held)
        if data.get("consume", "next") == "next":
            from .condition_requirements import remove_instance
            remove_instance(engine, creature, held.instance_id,
                            held.source_definition_id or "system:roll_modifier.consumed")
    return answers


def standing(engine: Any, creature: Any, roll: str, weapon: str | None) -> int:
    """What its rules add to every such roll with this weapon, whoever it is aimed at; nothing is rolled or spent."""
    from .event_filters import _in_state

    return sum(row["amount"] for held in creature.conditions.values() for row in ((held.data or {}).get("rule") or {}).get("rolls") or ()
               if row.get("roll") == roll and type(row.get("amount")) is int and not row.get("kinds") and not row.get("facing")
               and _record_matches(row, (None,), None, None, None, weapon) and _in_state(engine, creature, creature, row.get("holder") or []))


def shape_check(engine: Any, actor: Any, name: str | None, request: dict[str, Any]) -> None:
    """Add to a check about to be rolled what the records its roller holds were printed for."""
    from .source_expressions import combine_modes

    records = roll_modifiers(engine, actor, "check", check=name)
    request["modifier"] += sum(held["amount"] for held in records)
    if modes := {held["mode"] for held in records if held["mode"]}:
        request["mode"] = combine_modes({request["mode"], *modes} - {"NORMAL"})


DEFENSE_RECORD = "condition:typed.held_defense"


def hold_defense(ctx: Any, row: dict[str, Any]) -> None:
    """Hold one flat damage reduction on its subject for its printed deadline.

    Serves both effect types: ``held_defense`` (``amount`` in roll_modifiers'
    vocabulary) and ``damage_reduction`` (``flat`` plus ``formula`` in
    ``ctx.formula()``'s vocabulary, form N7; ``dice`` are rolled as it is granted). Several held reductions coexist;
    nothing is refreshed away, so different abilities stack. ``next``: only the
    first instance of damage, then this grant is spent. ``most``: no more than that many of this ability's at once. ``before_resistance``
    lands the reduction in typed_reactions' pre-Resistance bucket. ``duration: "triggering_attack"`` protects against the
    attack being answered only.
    """
    from .typed_executor import effect_subjects, _effect_dice, _roll, effect_expiry

    amount = (_amount(ctx.engine, ctx.actor, None, row.get("amount"))
              + int(row.get("flat") or 0) + int(ctx.formula(row.get("formula"))))
    if row.get("dice"):
        amount += _roll(ctx, ctx.dice(_effect_dice(ctx, row)), "DAMAGE_REDUCTION")
    if not amount:
        return  # nothing to take off
    types = [str(kind).upper() for kind in row.get("damage_types") or []]
    label = (f"Incoming {', '.join(kind.title() for kind in types)} damage reduced by {amount}"
             if types else f"Incoming damage reduced by {amount}")
    data = {**{key: row[key] for key in ("melee_only", "ranged_only", "return_damage", "against_attack", "reflect", "hardens") if row.get(key)},
            **({"ablative": row["ablative"]} if "ablative" in row else {}), "amount": amount, "once_per_round": bool(row.get("once_per_round")), "next": bool(row.get("next")),
            "damage_types": types, "before_resistance": bool(row.get("before_resistance")),
            "label": label}
    for subject in effect_subjects(ctx, row, harmful=False):
        if "most" in row and sum(held.condition_id == DEFENSE_RECORD and held.source_definition_id == ctx.source for held in subject.conditions.values()) >= row["most"]:
            continue
        before = set(subject.conditions)
        ctx.engine._apply_condition(subject, DEFENSE_RECORD, ctx.source, ctx.actor.entity_id,
                                    expires_on=effect_expiry(ctx, row, subject, condition=True), data=data)
        if row.get("duration") == "triggering_attack":  # gone when that attack is over (attack_provenance.resolving_defenses)
            ctx.typed["triggering_attack_spec"].setdefault("attack_only_held", []).extend(
                (subject.entity_id, key) for key in set(subject.conditions) - before)


def held_defenses(engine: Any, target: Any, kind: str) -> list[dict[str, Any]]:
    """The held reductions on ``target`` against one damage type, as defense rows for typed_reactions._defenses."""
    from .attack_provenance import current

    def matches(data):
        if data.get("against_attack"):
            attack = current(engine)
            return attack and attack["target_id"] == target.entity_id and attack["source"] == data["against_attack"]
        if not (data.get("melee_only") or data.get("ranged_only")):
            return True
        attack = current(engine)
        if not attack or attack["target_id"] != target.entity_id:
            return False
        from .attack_delivery import is_ranged
        typed = attack["context"].typed
        ranged = is_ranged(attack["effect"].get("attack_kind"), typed.get("range_ft"), typed.get("weapon"),
                           engine._distance_actor_to_actor(attack["context"].actor, target))
        return ranged == bool(data.get("ranged_only"))

    return [{"kind": ("reduction_before_resistance" if data.get("before_resistance") else "reduction"),
             "amount": int(data.get("amount") or 0), "damage_types": [kind],
             "once_per_round": bool(data.get("once_per_round")), "feature_id": held.source_definition_id, "grantor": held.source_actor_id,
             **({"spends": held.instance_id} if data.get("next") or data.get("ablative") or data.get("hardens") else {})}
            for held in target.conditions.values() if held.condition_id == DEFENSE_RECORD
            for data in [held.data or {}] if (not data.get("damage_types") or kind in data["damage_types"]) and matches(data)]




def cp_pool(actor: Any) -> str | None:
    for pool in (CP_POOLS[0], "resource:core.cp", *CP_POOLS[1:]):
        if pool in actor.resources:
            return pool
    return next((key for key in actor.resources if key.startswith("resource:core.")), None)


def pour_cp(ctx: Any, eff: dict[str, Any]) -> None:
    """The user gives the target Cultivation Points of its own: at most ``most`` (a number or a formula), no more than it
    has and no more than the other has room for."""
    from .typed_executor import run_effects

    mine, theirs = cp_pool(ctx.actor), cp_pool(ctx.target)
    if mine is None or theirs is None:
        return
    most = eff["most"] if isinstance(eff["most"], int) else ctx.formula(eff["most"])
    amount = min(most, ctx.actor.resources[mine], ctx.target.resource_maximums[theirs] - ctx.target.resources[theirs])
    if amount > 0:
        run_effects(ctx, [{"type": "spend_resource", "applies_to": "self", "resource_id": mine, "flat": amount},
                          {"type": "gain_resource", "applies_to": "target", "resource_id": theirs, "flat": amount}])


def remove_instance(engine: Any, holder: Any, iid: str, source: str) -> None:
    """Remove exactly the selected condition; preserve other casters/copies."""
    condition = holder.conditions.pop(iid, None)
    if condition is not None:
        engine._append_event("CONDITION_REMOVED", source, actor_id=condition.source_actor_id,
                             target_ids=(holder.entity_id,),
                             payload={"condition_id": condition.condition_id, "instance_id": iid})


def area_recipients(ctx: Any) -> list[str]:
    """The creature ids that share ONE damage roll, or ``[]`` when this roll reaches a single creature.

    Shared by the riders that fold a printed bonus into one named creature's damage: an area rolls once
    for every creature in it, so a bonus that names one of them is not part of the shared roll and is
    added at delivery instead (``deal_bonus``). The executor records the subjects under ``_area_targets`` (see
    ``typed_executor._save_each`` and ``damage_roll``), the same signal the damage-type choice uses to
    keep an area's roll shared.
    """
    subjects = [subject for subject in (ctx.damage_cache.get("_area_targets") or []) if subject is not None]
    return [subject.entity_id for subject in subjects] if len(subjects) > 1 else []


def teleport(ctx: Any, mover: Any, destination: Any) -> bool:
    """Shadow travel and companion riders use ordinary typed teleport resolution.

    Preserve the originating action/typed metadata while checking the mover's
    seal, footprint, teleport gates and destination entry effects.
    """
    from dataclasses import replace
    from .typed_executor import block_movement

    start = mover.position
    block_movement(replace(ctx, actor=mover, destination=destination),
                   {"type": "teleport", "applies_to": "self"})
    return mover.position != start
