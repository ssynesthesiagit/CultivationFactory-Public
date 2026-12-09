"""Typed per-turn usage clocks shared by native turns and typed consumers.

Only explicitly per-turn namespaces participate. Ordinary owner-turn flags,
round counters and untyped historical modifier gates retain their clocks.
"""

PER_TURN_PREFIXES = ("typed_once_turn:", "once_per_turn:", "creature_kind_once:")


def current_turn_key(engine):
    """Stable scalar identity for the currently active creature turn."""
    state = engine.state
    return f"{state.round_number}:{state.current_slot_index}:{state.current_actor_id}"


def modifier_period(mechanic, modifier):
    """Preserve the printed owner-turn qualification, independent of ability ID."""
    import re
    if modifier.get('limit') != 'once_per_turn':
        return None  # old round/unspecified modifier records keep their existing gate
    trigger = str((mechanic.get('activation') or {}).get('trigger') or '').lower()
    return 'owner_turn' if re.search(r'\b(?:each of your turns|your turn|your own turn)\b', trigger) else 'turn'


def usage_explanations(typed, names=None, action_name='This action'):
    """Shared player-facing refresh wording for Table and sheet action descriptions."""
    rows = set()
    names = names or {}
    def visit(node, nested=False):
        if isinstance(node, list):
            for child in node:visit(child, nested)
        elif isinstance(node, dict):
            label = node.get('source_modifier_name') or names.get(node.get('source_modifier')) or node.get('name')
            if not label:
                kinds = node.get('damage_types') or []
                label = ' and '.join(str(k).replace('_',' ').title() for k in kinds) + ' damage' if kinds else 'This effect'
            label = label + ' bonus' if nested else action_name
            period = 'turn' if node.get('once_per_turn') else node.get('modifier_once_period') or node.get('once')
            if period in ('turn','owner_turn','round'):rows.add((label,period,nested))
            for key in ('effects','on_hit','on_miss','on_fail','on_success'):visit(node.get(key), True)
    visit(typed)
    wording = {'turn': "Once per turn: available again at the start of the next creature's turn.",
               'owner_turn': "Once on your turn only: available again at the start of your next turn.",
               'round': "Once per round: available again at the start of the next round."}
    text = ' '.join(f'{label}: {wording[period]}' for label,period,_ in sorted(rows))
    if rows and all(nested for _,_,nested in rows):
        text += ' The underlying action keeps its normal action and reaction rules.'
    return text


def reset_at_turn_start(engine):
    """Reset all creatures' typed per-turn uses, recording each changed key set.

Called before start-of-turn expiry/triggers, including skipped creature turns.
No matching flags means no event and no change. Keys are sorted for replay.
The historical once_per_turn:_round_ namespace belongs to the round clock;
retain it for old saves as well as current Initiative checkpoints.
"""
    for actor_id, actor in sorted(engine.state.actors.items()):
        keys = sorted(key for key in actor.turn_flags if key.startswith(PER_TURN_PREFIXES)
                      and not key.startswith('once_per_turn:_round_'))
        if not keys:
            continue
        for key in keys:
            del actor.turn_flags[key]
        engine._append_event("PER_TURN_USES_RESET", "system:combat.turn", actor_id=actor_id,
                             payload={"keys": keys, "turn_actor_id": engine.state.current_actor_id})


import re
from typing import Any
from .hook_queries import actor_action

CONDITION = 'condition:typed.response_round'


def available(engine: Any, actor: Any, group: str) -> bool:
    return not any(c.condition_id == CONDITION and c.data.get('group') == group
                   and c.data.get('round') == engine.state.round_number for c in actor.conditions.values())


def groups(value: Any):
    if isinstance(value, dict):
        if value.get('type') == 'response_use' and value.get('group'):
            yield value['group']
        for child in value.values():
            yield from groups(child)
    elif isinstance(value, list):
        for child in value:
            yield from groups(child)


def consume(engine: Any, actor: Any, group: str, source: str, name: str = 'Response') -> None:
    """Commit one accepted allowance; callers own admission and other costs."""
    if not available(engine, actor, group):
        raise ValueError('This response has already been used this round')
    from .ext.condition_ownership import remove_instance
    for iid, c in list(actor.conditions.items()):
        if c.condition_id == CONDITION and c.data.get('group') == group:
            remove_instance(engine, actor, iid, source)
    engine._apply_condition(actor, CONDITION, source, actor.entity_id, expires_on='UNTIL_REMOVED',
        data={'group': group, 'round': engine.state.round_number,
              'label': f'{name}: already used this round'})


def use(ctx: Any, row: dict) -> None:
    consume(ctx.engine, ctx.actor, row['group'], ctx.source, row.get('name', 'Response'))


def reaction_allowed(engine: Any, actor: Any, row: dict) -> bool | None:
    return False if any(not available(engine, actor, group) for group in groups(row.get('effects') or [])) else None


def candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    return False if any(not available(engine, actor, group) for group in groups(typed.get('effects') or [])) else None


def clear_old_round(engine: Any, event: Any) -> None:
    """Retire stale display trackers when the next actual round begins."""
    if event.event_type != 'ROUND_STARTED':
        return
    from .ext.condition_ownership import remove_instance
    for actor in engine.state.actors.values():
        for iid, c in list(actor.conditions.items()):
            if c.condition_id == CONDITION and c.data.get('round') != engine.state.round_number:
                remove_instance(engine, actor, iid, 'system:response_round.expiry')


def tracker_status_description(engine: Any, holder: Any, row: dict, data: dict) -> dict | None:
    """Say on the tracker card which response is spent, and when it comes back. Built from the stored label only."""
    if str(row.get('condition_id') or '') != CONDITION:
        return None
    label = str((data or {}).get('label') or '')
    name = label.removesuffix(': already used this round').strip() or 'Response'
    return {'text': f'{name} has already been used this round; it is available again when the next round begins.',
            'duration': 'until the next round begins'}



from typing import Any



_NICK_USED = "weapon_mastery_nick_extra_attack_used"


def _is_nick_extra(action: Any) -> bool:
    """A Nick weapon's off-hand attack, or an action compiled to replace one (typed.replaces_attack provenance)."""
    typed = (getattr(action, "parameters", {}) or {}).get("typed") or {}
    replaced = typed.get("replaces_attack") or {}
    if replaced:
        source, mastery = str(replaced.get("source_definition_id") or ""), replaced.get("mastery")
    else:
        source, mastery = str(getattr(action, "source_definition_id", "")), typed.get("mastery")
    return "#offhand" in source and mastery == "Nick"


def nick_extra_attack_available(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """All Nick off-hand buttons and their replacements share one Attack-action use during the actor's turn."""
    if _is_nick_extra(action) and actor.turn_flags.get(_NICK_USED):
        return False
    return None


def spend_nick_extra_attack(engine: Any, actor: Any, action: Any) -> None:
    """Spend the shared Nick use when its extra attack (or a replacement for it, attack roll or save) is made."""
    if _is_nick_extra(action):
        actor.turn_flags[_NICK_USED] = True
    return None


def choose_cleave_target(ctx: Any, effect: dict[str, Any], eligible_targets: list[Any], preferred_target_id: str) -> str | None:
    """Ask for the optional Cleave target; None for any other effect that uses this seam."""
    if effect.get("type") != "cleave":
        return None
    from .ext.needle import ask, checkpoint_id

    first = ctx.target
    options = [actor.entity_id for actor in eligible_targets]
    labels = {actor.entity_id: actor.display_name for actor in eligible_targets}
    picked = ask(
        ctx.engine, ctx.intent,
        checkpoint_id(ctx.engine, "cleave", ctx.actor.entity_id, first.entity_id, ctx.source),
        ctx.actor, "choice:needle.cleave", options, labels=labels,
        prompt=(f"After your {ctx.action.display_name} hits {first.display_name}, use Cleave to make one extra attack "
                "against a different creature within 5 feet of it and within your reach? Cleave works once per turn; "
                "declining keeps it for a later hit this turn. It costs no extra action or resource."),
        preferred=[preferred_target_id], allow_decline=True, automatic=True,
        target_id=first.entity_id, name="Cleave", feature_id=ctx.source,
        prompt_context={"source_definition_id": ctx.source, "action_name": ctx.action.display_name,
                       "action_actor_id": ctx.actor.entity_id, "affected_id": first.entity_id})
    return picked[0] if picked else ""


# A benefit "a creature can receive once per Long Rest" (riders lane 4, 2026-09-29: Meridian Stitch's CP restoration, Life-Line
# Stitch): the ability's typed effects carry a ``mark`` row flagged ``"once_per_creature": true`` that lasts until removed
# (the fight); a creature that already bears that mark, from anyone, is not a legal target of the ability again.
#
# The engine has no rests between fights, so the Long Rest is the fight -- the same reading combat/ext/qi_instability.py takes
# for Regulated Breathing's "once per short rest".  The mark is an ordinary condition (block_mark), so a saved fight replays it.
# Hooks: candidate_allowed (an action) and reaction_subject_allowed (a reaction row), which never turn a benefit on.
# ``once_per_caster`` scopes the same record to the acting cultivator instead of
# granting target-wide immunity; used by Empty-Lung Edict.
from typing import Any



def _walk(rows: Any):
    for row in rows or []:
        if isinstance(row, dict):
            yield row
            for value in row.values():
                if isinstance(value, list):
                    yield from _walk(value)


def limited_marks(effects: Any) -> list[str]:
    return [str(row["mark"]) for row in _walk(effects) if row.get("type") == "mark" and row.get("once_per_creature") and row.get("mark")]


def caster_marks(effects: Any) -> list[str]:
    return [str(row["mark"]) for row in _walk(effects) if row.get("type") == "mark" and row.get("once_per_caster") and row.get("mark")]


def _used(holder: Any, effects: Any, owner: Any) -> bool:
    from .typed_executor import mark_condition_id

    ids = {mark_condition_id(name, owner.entity_id) for name in caster_marks(effects)}
    return _received(holder, limited_marks(effects)) or any(c.condition_id in ids for c in holder.conditions.values())


def _received(holder: Any, names: list[str]) -> bool:
    from .typed_executor import mark_condition_id

    prefixes = tuple(mark_condition_id(name, "") for name in names)  # every owner's
    return any(condition.condition_id.startswith(prefixes) for condition in holder.conditions.values())


def action_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    effects = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("effects")
    if not limited_marks(effects) and not caster_marks(effects):
        return None
    for target_id in candidate.target_ids or ():
        holder = engine.state.actors.get(target_id)
        if holder is not None and _used(holder, effects, actor):
            return False
    return None


def once_reaction_allowed(engine: Any, reactor: Any, other: Any, row: dict[str, Any]) -> bool | None:
    return False if other is not None and _used(other, row.get("effects"), reactor) else None


# ---- W3-L4 target_limits: folded from reference/addons/combat/ext/target_limits.py ----
# Per-target use limits (owner 2026-09-29: "i want everything we can automated"; BLOCKED_SYSTEMS.md).
#
# "Use Limit: Once per creature per long rest" (Soul Sunder, Quivering Gate Strike), "Once per creature per short rest"
# (Meridian-Cutting Strike, Meridian-Wrenching Lock), "Limit: Once per target per scene" (Hammer the Core Out of Rhythm, Essence
# Rot), "Once per creature per scene" (Hold the Departing Soul).  Owner ruling 2026-09-29: a scene, day, week or rest limit is one
# use per fight -- and a *per-creature* limit is one use per creature per fight.  The compiler used to read every one of them as
# one use per fight for the whole ability, so a second foe could never be met with it.
#
# How it is carried.  The compiler still gives the ability a "resource:uses.<ability>" cost (combat/factory_compiler.py
# ``_fight_limited``); for a per-target limit ``per_target_counters`` (called where the compiler finishes its resources) widens that
# counter to ``PER_TARGET_USES``, so the counter itself never runs out and ``resource_maximums`` says which counters are per-target.
# The limit is then kept here, in the fight's own state: a condition on the user ("condition:typed.target_uses") lists, for each
# per-target counter, the creatures it has been used on.
#
# - ``candidate_allowed``: a use aimed at a creature already on the list is not offered.
# - ``technique_used``: a use that ran (hit or miss: the use is spent when it is made) puts its targets on the list.
#   Using a per-creature limit **on yourself** counts: you are one of the creatures it is printed per, and an
#   ally-or-self ability aimed at you is a chosen target, not a bystander.  A user who merely happens to stand
#   inside their own area is not a chosen target, so an area use is not recorded against them.
# - ``note_use(engine, actor, counter, subject, source)``: the same, for a plug-in whose limit is not an action's cost (a reaction or a
#   passive trigger keyed by its own counter name).
# - ``used_on(actor, counter, subject)``: whether the list already holds that creature.
#
# A limit whose area names no single creature (an action that hits everyone in an area) is recorded but not gated, as nothing
# printed says which of them the user "chose".
#
# **Both printed word orders** (hunt 76).  The records disagree with themselves about where the creature goes:
# "Once per creature per long rest" (Soul Sunder) and "Once per long rest per creature" (Kindle the Wounded Breath)
# print the same limit.  ``PER_TARGET`` accepts either, so every record whose printed line names a creature or a
# target hands this one model the same limit and none of them compiles down to one use for the whole fight.

NAME = "target_uses"
PER_TARGET_USES = 99  # what a per-target counter starts at: enough that the count itself never stops a use
USES = "resource:uses."

# The printed limit, as combat/factory_compiler.py ``_fight_limited`` reads it (lower case, "text:" and underscores
# removed).  The creature may be named before the rest ("once per creature per long rest") or after it ("once per
# long rest per creature"): the two are the same printed limit, so both word orders are read here.  A limit that
# names no creature at all ("once per long rest", "once per item per scene") is not a per-creature limit and is
# left to the compiler's fight-wide counter.
_PER_CREATURE = r"(?:target|creature)"
_PER_WHEN = r"(?:scene|combat|fight|encounter|day|week|short rest|long rest)"
PER_TARGET = re.compile(rf"\bonce per (?:{_PER_CREATURE} per { _PER_WHEN }|{ _PER_WHEN } per { _PER_CREATURE })\b")

# Which rest the printed limit recharges on, for the reason the player is shown.  Anything a fight is shorter than
# (a scene, a day, a week) is reported as coming back after the fight, which is what it does.
RECHARGE = {"short rest": "a Short Rest", "long rest": "a Long Rest"}


def recharge_label(limit: str) -> str:
    """How long the printed limit lasts, in the words a player reads: "a Short Rest", "a Long Rest" or
    "the end of this fight"."""
    text = str(limit or "").lower().replace("_", " ")
    for printed, plain in RECHARGE.items():
        if printed in text:
            return plain
    return "the end of this fight"


_LIMIT_LINE = re.compile(r"^\s*(?:use )?limit\s*:\s*(.+)$", re.I | re.M)


def printed_limit(mechanic_id: str) -> str:
    """The "Use Limit:" line the owner printed for an ability, read from authority/typed_mechanics/rules_text.json
    (the same cached access combat/ext/alchemy_riders.py uses). The player's own sheet is what the reason quotes."""
    from .factory_compiler import _rules_text

    found = _LIMIT_LINE.search(_rules_text().get(mechanic_id) or "")
    return found.group(1).strip() if found else ""


def recharge_for(counter: str) -> str:
    """When the printed limit behind ``counter`` comes back, in the words a player reads."""
    return recharge_label(printed_limit(mechanic_key(counter)))


def condition_id() -> str:
    from .typed_executor import CONDITION_PREFIX

    return CONDITION_PREFIX + NAME


def per_target_limit(mechanic: dict[str, Any]) -> bool:
    limit = str(mechanic.get("use_limit") or "").lower().removeprefix("text:").replace("_", " ")
    return bool(PER_TARGET.search(limit))


def mechanic_key(resource_id: str) -> str:
    """The ability a use counter belongs to: "resource:uses.<key>" (a modifier's) or "resource:uses.action:typed.<short>.<key>"."""
    rest = resource_id.removeprefix(USES)
    return rest.split(".", 2)[2] if rest.startswith("action:typed.") and rest.count(".") >= 2 else rest


def per_target_counters(resources: list[Any], mechanics: dict[str, Any]) -> list[Any]:
    """The compiled resources with each per-target limit's use counter widened (the compiler calls this last)."""
    from .gate2_runtime_models import ResourceDefinition

    out = []
    for row in resources:
        if row.resource_id.startswith(USES) and per_target_limit(mechanics.get(mechanic_key(row.resource_id)) or {}):
            row = ResourceDefinition(resource_id=row.resource_id, initial=PER_TARGET_USES, maximum=PER_TARGET_USES)
        out.append(row)
    return out


def is_per_target(actor: Any, resource_id: str) -> bool:
    return resource_id.startswith(USES) and int(actor.resource_maximums.get(resource_id) or 0) == PER_TARGET_USES


def _ledger(actor: Any) -> tuple[str | None, dict[str, list[str]]]:
    for iid, condition in actor.conditions.items():
        if condition.condition_id == condition_id():
            return iid, {key: list(value) for key, value in ((condition.data or {}).get("used") or {}).items()}
    return None, {}


def used_on(actor: Any, counter: str, subject: Any) -> bool:
    return getattr(subject, "entity_id", subject) in _ledger(actor)[1].get(counter, [])


def _label(engine: Any, used: dict[str, list[str]], names: dict[str, str]) -> str:
    """The plain sentence the player's sheet shows for a recorded use.

    Each recorded use is described in its own sentence, naming the creature, the ability **and that ability's own**
    recharge: two abilities with different printed limits (Kindle the Wounded Breath's Short Rest, Soul Sunder's
    Long Rest) must not be explained by one shared rest, so the recharge is read per counter.  ``mechanic_key``
    (an ability id) is deliberately *not* the fallback for the ability's name: a missing display name is left out
    rather than shown as an id.
    """
    parts = []
    for counter, ids in used.items():
        who = ", ".join(engine.state.actors[i].display_name if i in engine.state.actors else i for i in ids)
        ability = names.get(counter)
        said = f"Already used on {who}"
        if ability:
            said += f" with {ability}"
        parts.append(f"{said}; comes back after {recharge_for(counter)}.")
    return " ".join(parts)


def note_use(engine: Any, actor: Any, counter: str, subject: Any, source: str, name: str | None = None) -> None:
    """Put ``subject`` on the list of creatures ``counter`` has been used on (state changes only through the engine's evented calls)."""
    subject_id = getattr(subject, "entity_id", subject)
    iid, used = _ledger(actor)
    if subject_id in used.get(counter, []):
        return
    used[counter] = [*used.get(counter, []), subject_id]
    names = {**(next((c.data or {} for c in actor.conditions.values() if c.condition_id == condition_id()), {}).get("names") or {}),
             **({counter: name} if name else {})}
    if iid is not None:
        del actor.conditions[iid]
        engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                             payload={"condition_id": condition_id(), "instance_id": iid})
    engine._apply_condition(actor, condition_id(), source, actor.entity_id, expires_on="UNTIL_REMOVED",
                            data={"used": used, "names": names, "label": _label(engine, used, names)})


def _counters(actor: Any, action: Any) -> list[str]:
    return [resource for resource, _amount in getattr(action, "costs", ()) or () if is_per_target(actor, resource)]


def not_twice_on_one_creature(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    counters = _counters(actor, action)
    if not counters or not getattr(candidate, "target_ids", None):
        return None
    return not any(used_on(actor, counter, target_id) for counter in counters for target_id in candidate.target_ids)


def _subjects(ctx: Any) -> list[Any]:
    """The creatures this use was actually made on, for the ledger.

    You are one of them whenever the use was aimed at you, because a printed "once per creature" is spent on you
    just as it is spent on anyone else:

    * an **ally-or-self** ability whose candidate you chose yourself -- combat/typed_executor.py keeps an
      explicitly selected self recipient on those, so you are a real target here (Kindle the Wounded Breath);
    * a **self-only** ability, where you are the only creature it can ever be used on.

    An **area** is different: it names no single creature, and standing inside your own cone or Aspect is not
    choosing yourself, so the user is not recorded against it (unchanged behaviour).
    """
    chosen = list(ctx.targets or ([ctx.target] if ctx.target is not None else []))
    area = ((getattr(ctx, "typed", None) or {}).get("area") or {})
    if area.get("size_ft"):
        return [subject for subject in chosen if subject is not ctx.actor]
    if ctx.actor in chosen or str(getattr(ctx.action, "target_kind", "")) == "SELF":
        return chosen or [ctx.actor]
    return chosen


def spent_on_these_creatures(ctx: Any) -> None:
    counters = _counters(ctx.actor, ctx.action)
    for counter in counters:
        for subject in _subjects(ctx):
            if subject is not None:
                note_use(ctx.engine, ctx.actor, counter, subject, ctx.source, ctx.action.display_name)
