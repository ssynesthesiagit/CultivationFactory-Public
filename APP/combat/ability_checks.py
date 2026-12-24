"""Ability-check modifiers shared by restraint, skill, Hidden Eye and mount checks.

Summons persist their own score modifiers separately from saves, which may use
their owner's statistics. Older compiled checks and roster templates retain
their historical numbers when no separate modifier source is available.
"""
from typing import Any

from .sheet_fields import canonical_skill_name


def passive_score(skill_bonus: int) -> int:
    """The standing passive check, before any situational bonuses or overrides."""
    return 10 + skill_bonus


def ordinary_check_bonus(engine: Any, actor: Any, ability: str, skill: str, *,
                         numbers: dict[str, Any] | None = None) -> int | None:
    """Recorded skill or ordinary modifier; None means the check is unsupported.

    Used by optional Study actions, including native and older catalogues.
    Saving-throw proficiency cannot reveal an ordinary ability modifier.
    No missing statistic is invented and existing legacy callers stay unchanged.
    """
    value = _listed_skill_bonus(engine, actor, skill)
    return value if value is not None else _recorded_modifier(actor, ability, engine=engine, numbers=numbers)


def _recorded_modifier(actor: Any, ability: str, *, engine: Any = None,
                       numbers: dict[str, Any] | None = None) -> int | None:
    from .compiled_numbers import sealed_actor_numbers

    if (summon := getattr(actor, "summon", None)) and "ability_mods" in summon:
        numbers = summon
    elif engine is not None and "ability_mods" not in (numbers or {}):
        numbers = sealed_actor_numbers(engine, actor)
    value = ((numbers or {}).get("ability_mods") or {}).get(ability.upper())
    return int(value) if value is not None else None


def proficiency_rank(row: dict[str, Any]) -> int | None:
    """Explicit skill proficiency for the compiler, Expertise grants and roll exclusions.

    Totals cannot distinguish proficiency from unrelated bonuses. Unknown legacy
    ranks remain unknown; no caller may infer Expertise from a large modifier.
    """
    rank = row.get("proficiency_multiplier")
    if type(rank) is int and rank in (0, 1, 2):
        return rank
    label = str(row.get("proficiency") or "").lower()
    if label in {"expertise", "proficient", "untrained", "none"}:
        return {"expertise": 2, "proficient": 1, "untrained": 0, "none": 0}[label]
    if row.get("expertise") is True:
        return 2
    if row.get("proficient") is False:
        return 0
    return None


def roll_skill_proficiency(engine: Any, actor: Any, roll: Any) -> int | None:
    """Read the rolled skill's provenance, for Fate and other PB stacking exclusions.

    Scoped opposed checks name their skill; native Hide/Search encode it in the
    reason. Old bundles without ranks and unnamed reaction checks stay unknown.
    """
    context = engine.d20_context(roll) or {}
    skill = context.get("skill")
    if not skill and str(roll.reason).startswith("CHECK:"):
        skill = str(roll.reason).rpartition(":")[2]
    return skill_rank(engine, actor, skill)


def skill_rank(engine: Any, actor: Any, skill: Any) -> int | None:
    """How proficient its sheet says it is in this skill."""
    bundle = next((row for row in getattr(engine, "typed_bundle_documents", ()) or ()
                   if row.get("actor_id") == actor.entity_id), {})
    return (bundle.get("skill_proficiency") or {}).get(canonical_skill_name(skill))


def _listed_skill_bonus(engine: Any, actor: Any, name: str) -> int | None:
    bundle = next((row for row in getattr(engine, "typed_bundle_documents", ()) or ()
                   if row.get("actor_id") == actor.entity_id), {})
    key = canonical_skill_name(name)
    value = (bundle.get("skills") or {}).get(key, (actor.skills or {}).get(key))
    return int(value) if value is not None else None


def skill_bonus(engine: Any, actor: Any, name: str, fallback: int) -> int:
    """Sheet skill total shared by Scoundrel and general opposed checks.

    Compiled bundle skills precede native actor skills; neither adds proficiency
    twice. The supplied ability modifier is used only when no skill is recorded.
    """
    value = _listed_skill_bonus(engine, actor, name)
    return value if value is not None else int(fallback)


def key_modifier(engine: Any, actor: Any, *, numbers: dict[str, Any] | None = None) -> int:
    """The creature's own Key Ability modifier, the spellcasting ability this system casts from.

    Rules text, Minor Qi Arts: "Use your Key Ability as the spellcasting ability". Used by
    combat/typed_executor.resolve_opposed_check's ``kind: "key_ability"`` target check (a
    printed "its spellcasting ability check") and by combat/ext/contests.py, which ranks the
    printed alternatives a defender may choose between. A creature that compiled no numbers
    falls back to +2, the same default combat/ext/needle.py uses. Read-only.
    """
    if numbers is None:
        from .needle import numbers_of

        numbers = numbers_of(engine, actor)
    value = (numbers or {}).get("key_mod")
    return int(value) if value is not None else 2


def ability_modifier(actor: Any, ability: str, *, engine: Any = None, numbers: dict[str, Any] | None = None,
                     fallback: int | None = None) -> int:
    """Read the check's modifier source, not a mutable copy on the actor.

    Summons use their own modifiers. Scoped packets may supply a complete
    modifier map (including an empty one); otherwise callers with an engine
    can read the actor's sealed build. Without a recorded modifier, callers
    retain their score or legacy fallback.
    """
    modifier = _recorded_modifier(actor, ability, engine=engine, numbers=numbers)
    if modifier is not None:
        return modifier
    return int(actor.saving_throws.get(ability.upper(), 0) if fallback is None else fallback)


VISUAL_CONCEALMENT = "visual_concealment"
# The hazard a check carries when its outcome turns on sound: a Stealth check made
# to avoid being heard, a Perception check made by hearing. The engine's own
# checks declare it (combat/stealth.py: the Hide check avoids detection, which
# this engine models by sight and sound -- its detection counterpart, the Search
# check, is hearing-sensitive, since muffled sound gives it Disadvantage), so a
# scoped check mode (a check_against rule, or a check_mode rule's "hazards" list,
# typed_executor.check_modes) reaches exactly the checks that rely on sound and
# never an unrelated one. Any printed hazard name may be used; this one is the
# shared spelling for Sound-Aspect abilities.
SOUND_RELIANCE = "sound_reliance"


def hide_check_mode(engine: Any, actor: Any) -> str:
    """The mode for a Dexterity (Stealth) check made to hide, from every source, including the scoped ones.

    Used by combat/stealth.py ``hide`` and by the two Hide attempts that roll their own die
    (combat/ext/eye_reflexive_stealth.py, combat/ext/riders14_eye.py ``vanish``). A Hide check is by its nature
    a check that relies on visual concealment, so it is the one Stealth check that carries the
    ``visual_concealment`` hazard: a printed "Disadvantage on Dexterity (Stealth) checks relying on visual
    concealment" (Radiance's Expose False Form) is filed as a ``check_against`` condition naming that hazard, and
    a Stealth check made for any other reason -- sneaking past on sound, or scent -- never names it and is left
    alone. ``check_mode`` itself is unchanged, so every other check and every existing saved fight is.
    """
    from .typed_executor import check_mode

    return check_mode(actor, "DEX", "Stealth", engine=engine, hazards=(VISUAL_CONCEALMENT,))


# --- Folded from APP/combat/ext/contests.py (ENGINEIN2D).
from dataclasses import replace
from typing import Any

from .needle import CHOICE, ask, checkpoint_id

D20_PAIRS = 400  # two d20s are 400 equally likely pairs; a printed difficulty draws no die of its own,
                 # so its share of them is the same chance counted twenty times over


def holds_against_die(attacker_bonus: int, defender_bonus: int) -> int:
    """Out of `D20_PAIRS`: how often a defending d20 + ``defender_bonus`` holds against d20 + ``attacker_bonus``.

    A rolled contest is won only by the higher total, so the pairs that draw level hold for the defender.
    """
    gap = int(attacker_bonus) - int(defender_bonus)
    beaten = sum(min(20, max(0, roll + gap - 1)) for roll in range(1, 21))
    return D20_PAIRS - beaten


def reaches_difficulty(attacker_bonus: int, difficulty: int) -> int:
    """Out of `D20_PAIRS`: how often a d20 + ``attacker_bonus`` reaches a printed ``difficulty``.

    A fixed difficulty is met by getting to the number, so landing exactly on it is one of these rolls.
    """
    short = min(20, max(0, int(difficulty) - 1 - int(attacker_bonus)))
    return 20 * (20 - short)


def holds_against_difficulty(attacker_bonus: int, difficulty: int) -> int:
    """Out of `D20_PAIRS`: how often a d20 + ``attacker_bonus`` falls short of a printed ``difficulty``.

    The complement of `reaches_difficulty`: the same number a defence of this difficulty holds on.
    """
    return D20_PAIRS - reaches_difficulty(attacker_bonus, difficulty)


def printed_modifier(engine: Any, actor: Any, row: dict[str, Any], *, numbers: dict[str, Any] | None = None) -> int | None:
    """The bonus the d20 of one printed alternative carries, or None when it prints a difficulty.

    ``kind`` names the shape: ``cultivation`` (Proficiency Bonus plus Key Ability modifier), ``key_ability``
    (the creature's own Key Ability, no Proficiency Bonus), ``save`` (one saving throw), ``weapon_attack`` (the
    attack roll of the weapon in hand, else of an unarmed strike) or a plain ability / skill check. A ``dc`` alternative prints a number instead of a die, so the caller resolves that number
    through `combat/save_dcs.py` and asks `reaches_difficulty` about it.
    """

    if row.get("kind") == "dc":
        return None
    ability = str(row.get("ability") or "").upper()
    if row.get("kind") == "cultivation":
        return int((numbers or {}).get("pb") or actor.proficiency_bonus) + int((numbers or {}).get("key_mod") or 0)
    if row.get("kind") == "key_ability":
        return key_modifier(engine, actor, numbers=numbers)
    if row.get("kind") == "save":
        return int(actor.saving_throws.get(ability, 0))
    if row.get("kind") == "weapon_attack":
        from .typed_executor import _best_weapon_action

        weapon = _best_weapon_action(engine, actor)
        if weapon:
            return int(engine.action_catalog[weapon].parameters["typed"]["numbers"]["attack_bonus"])
        return ability_modifier(actor, "STR", engine=engine, numbers=numbers) + int(actor.proficiency_bonus)
    fallback = (int(actor.dexterity_score) - 10) // 2 if ability == "DEX" else None
    modifier = ability_modifier(actor, ability, engine=engine, numbers=numbers, fallback=fallback)
    if row.get("skill"):
        modifier = skill_bonus(engine, actor, str(row["skill"]), modifier)
    elif row.get("proficient"):
        modifier += int(actor.proficiency_bonus)
    return modifier


def select_check(ctx: Any, subject: Any, opponent: Any, spec: dict[str, Any], side: str,
                 opposing: dict[str, Any] | None = None) -> dict[str, Any]:
    """A printed alternative belongs to its roller; the AI takes the one that works most often.

    Every alternative is scored out of `D20_PAIRS` by how often its own roller gets what it came for -- the
    attacker's land rate, the defender's hold rate, which are complements of each other -- so a printed
    difficulty and a rolled check sit on one scale with the d20 actually in the arithmetic. That is what
    makes them comparable: against a +7 Sound Check a difficulty of 15 is reached by 13 rolls in 20, while a
    defending +7 check is beaten by 19 in 40, so the check holds more often even though 15 is the bigger
    number.

    ``opposing`` is the other side's printed check: the alternative it has already chosen when this is the
    defender's turn to answer, or the whole spec it chooses from when this is the attacker's. A rolled attack
    improves exactly with its own bonus whatever the defence turns out to be, so the attacker is measured
    against the best defence the opponent could print rather than a guess; with no ``opposing`` at all the
    alternatives are ranked against a plain +0 attack.
    """
    options = spec.get("options") or [spec]
    if len(options) == 1:
        return dict(options[0])
    choices = {str(i): row for i, row in enumerate(options)}
    defending = side == "target"
    foe_rows = list((opposing or {}).get("options") or ([opposing] if opposing else []))

    def numbers_for(who: Any) -> dict[str, Any]:
        from .needle import numbers_of

        return ctx.numbers if who is ctx.actor else numbers_of(ctx.engine, who)

    def bonus_of(who: Any, row: dict[str, Any]) -> int | None:
        """What the d20 of this alternative carries, or None when it prints a difficulty instead."""
        return printed_modifier(ctx.engine, who, row, numbers=numbers_for(who))

    def difficulty_of(who: Any, row: dict[str, Any]) -> int:
        from .save_dcs import save_dc

        return save_dc(ctx.engine, who, str(row.get("basis") or "save_dc"))

    def attack_on() -> int:
        """The attack already made, as a d20 bonus: the alternative the opponent chose, when it is known."""
        bonuses = [bonus_of(opponent, row) for row in foe_rows]
        return max((bonus for bonus in bonuses if bonus is not None), default=0)

    def defence_against(attack: int) -> int:
        """How well the opponent's best printed alternative holds against a d20 + ``attack``.

        Nothing printed to measure against (no ``opposing``) is read as one defending d20 and no die,
        which keeps the ranking among a menu of rolled checks in the order their bonuses run: a bigger
        attack bonus can only help, whatever the defence turns out to be.
        """
        rows = foe_rows or [{"kind": "check"}]
        holds = []
        for row in rows:
            if row.get("kind") == "dc":
                holds.append(holds_against_difficulty(attack, difficulty_of(opponent, row)))
            else:
                holds.append(holds_against_die(attack, bonus_of(opponent, row)))
        return max(holds, default=0)

    def strength(row: dict[str, Any]) -> int:
        """Out of `D20_PAIRS`: how often this alternative hands its own roller what it came for."""
        mine = bonus_of(subject, row)
        if row.get("kind") == "dc":
            # A printed difficulty draws no defending die: the attacker has to reach the number itself.
            attack = mine if mine is not None else attack_on()
            lands = reaches_difficulty(attack, difficulty_of(subject, row))
            return D20_PAIRS - lands if defending else lands
        if defending:
            return holds_against_die(attack_on(), mine)
        return D20_PAIRS - defence_against(mine)

    best = max(choices, key=lambda key: strength(choices[key]))
    if spec.get("best"):  # different skills for one and the same roll: nobody picks a worse one
        return dict(choices[best])
    from .save_context import trigger_name

    reaction = str(ctx.action.display_name or "an opposed check")
    trigger = trigger_name(ctx.engine)
    opening = (f"{reaction} against {opponent.display_name}" if trigger in ("", reaction)
               else f"{reaction} against {opponent.display_name} using {trigger}")
    # A tie is only a thing between two rolled checks: facing a printed difficulty there is nothing to
    # roll for, and reaching that number exactly succeeds. A menu offering both has to state both rules,
    # or the player is told a tie rule applies to the difficulty they did not pick.
    kinds = [row.get("kind") for row in choices.values()]
    printed, rolled = "dc" in kinds, any(kind != "dc" for kind in kinds)
    if printed and rolled:
        closing = ("choose what to roll or which difficulty to meet: a rolled check has to be beaten by a higher "
                   "total, and a tie leaves the situation unchanged, while a printed difficulty is met by a total "
                   "that reaches it exactly.")
    elif printed:
        closing = "choose the difficulty the opposing roll must meet; a total that reaches it exactly succeeds."
    else:
        closing = "choose your opposing roll. A tie leaves the situation unchanged."
    chosen = ask(ctx.engine, ctx.intent,
                 checkpoint_id(ctx.engine, "contest_" + side, ctx.source, ctx.actor.entity_id, opponent.entity_id),
                 subject, CHOICE + "contest_" + side, list(choices),
                 preferred=[best], target_id=opponent.entity_id,
                 labels={key: str(row.get("label") or row.get("skill") or row.get("ability")) for key, row in choices.items()},
                 prompt=f"{opening}: {subject.display_name}, {closing}")
    return dict(choices[chosen[0]])


def _optional(sub: Any, opponent: Any, rider: dict[str, Any]) -> bool:
    """A printed "you may" on a won contest is the actor's own decision.

    Asked through the ordinary checkpoint, so it is put to the player on their own turn and
    on a hostile's, and an AI combatant answers it for itself (combat/ext/needle.ask). Nothing
    answering takes the printed benefit, which is what the AI would choose anyway.
    The prompt names what triggered the contest, the creature it landed on, and -- from the
    row's own ``reading``, when it has one -- what accepting actually does, so a player is
    never asked to answer for a phrase they have not been told.
    """
    from .save_context import trigger_name

    label = str(rider.get("label") or "the extra benefit").rstrip(". ")
    reaction = str(sub.action.display_name or "the check")
    trigger = trigger_name(sub.engine)
    opening = (f"{reaction} against {opponent.display_name}" if trigger in ("", reaction)
               else f"{reaction} against {opponent.display_name} using {trigger}")
    reading = str(rider.get("reading") or "").strip()
    explain = f" {reading}" if reading else ""
    chosen = ask(sub.engine, sub.intent,
                 checkpoint_id(sub.engine, "contest_optional", sub.source, sub.actor.entity_id, opponent.entity_id),
                 sub.actor, CHOICE + "contest_optional", ["apply", "skip"],
                 labels={"apply": f"Apply {label}", "skip": f"Skip {label}"},
                 preferred=["apply"], allow_decline=True, target_id=opponent.entity_id,
                 name=label,
                 prompt=f"{opening}: apply {label}? The check was won by {rider.get('margin')} or more.{explain}")
    return bool(chosen) and chosen[0] == "apply"


def _theft_mode(ctx: Any, target: Any, check: dict[str, Any]) -> str | None:
    """The mode of a check that ``picked`` an object first (hard to take: Disadvantage), or that may use an ``opening``:
    the shared Advantage of "the next attack roll or check against it", spent by whichever roll comes first."""
    from .attack_modes import spend_shared_next_attack
    from .theft import picked_is_hard

    modes = {check.get("mode"), "DISADVANTAGE" if check.get("picked") and picked_is_hard(ctx) else None}
    if check.get("opening") and any(m.target_field == "incoming_attack_mode" and m.value == "ADVANTAGE" and m.applies_to == "NEXT_ATTACK"
                                    and m.application_id and not m.consumed for m in target.modifiers.values()):
        modes.add("ADVANTAGE")
        spend_shared_next_attack(ctx.engine, ctx.actor, target)
    modes &= {"ADVANTAGE", "DISADVANTAGE"}
    return modes.pop() if len(modes) == 1 else None


def contest_against(ctx: Any, row: dict[str, Any]) -> None:
    """The user's check against each target's; with ``one_roll`` its first check is applied to every one of them.
    A row about the user itself (``applies_to`` "self") is its check against a printed DC. ``unaware_check`` is what a
    creature that cannot see the user answers with instead. A user's side that is a DC (``actor_check`` kind "dc") rolls
    nothing: the target makes its check against that number, and reaching it is the row's ``on_fail``.
    ``master_answers``: whoever commands a summoned target rolls for it."""
    from .needle import numbers_of
    from .target_knowledge import can_see
    from .typed_executor import effect_subjects, resolve_opposed_check, run_effects

    first = None
    for target in effect_subjects(ctx, row, harmful=True):
        if target is ctx.actor and row.get("applies_to") != "self" or not target.active:
            continue
        sub = replace(ctx, targets=[target], target=target)
        rival = ctx.engine.state.actors[target.summon["owner"]] if row.get("master_answers") else target
        defence = row["target_check"] if not row.get("unaware_check") or can_see(ctx.engine, target, ctx.actor) else row["unaware_check"]
        if row["actor_check"].get("kind") == "dc":
            theirs = replace(sub, actor=target, targets=[ctx.actor], target=ctx.actor,
                             typed={**ctx.typed, "numbers": numbers_of(ctx.engine, target)})
            reached = resolve_opposed_check(theirs, ctx.actor, select_check(theirs, target, ctx.actor, defence, "actor"),
                                            row["actor_check"]).success
            run_effects(sub, [dict(e) for e in row.get("on_fail" if reached else "on_success") or []])
            continue
        ours = first or select_check(sub, ctx.actor, target, row["actor_check"], "actor", opposing=defence)
        if not first and (ours.get("picked") or ours.get("opening")):
            ours = {**ours, "mode": _theft_mode(sub, target, ours)}
        theirs = select_check(sub, rival, ctx.actor, defence, "target", opposing=ours)
        result = resolve_opposed_check(sub, rival, ours, theirs,
                                      save_fail_effects=row.get("on_success") or [],
                                      save_success_effects=row.get("on_fail") or [])
        if row.get("one_roll"):
            first = {**ours, "rolled": result.actor}
        branch = row.get("on_success" if result.success else "on_fail") or []
        run_effects(sub, [dict(e) for e in branch])
        if result.success:
            for rider in row.get("success_by") or []:
                if result.margin < int(rider["margin"]):
                    continue
                if rider.get("optional") and not _optional(sub, target, {**rider, "margin": result.margin}):
                    continue
                run_effects(sub, [dict(e) for e in rider.get("effects") or []])
        for rider in () if result.success else row.get("fail_by") or []:
            if -result.margin >= int(rider["margin"]):
                run_effects(sub, [dict(e) for e in rider["effects"]])
        winner, loser, lost = (ctx.actor, target, theirs) if result.success else (target, ctx.actor, ours)
        if lost.get("ability") == "STR" and lost.get("kind") != "save":
            from .typed_reactions import on_own_event

            on_own_event(ctx.engine, winner, loser, "strength_contest_failed")

# --- Folded from APP/combat/ext/tabik_scoundrel.py (ENGINEIN2D).


from typing import Any


def modifier(score: int) -> int:
    return (int(score) - 10) // 2


def skill(engine: Any, creature: Any, name: str, fallback: int) -> int:
    """A fighter's skill bonus: its sheet's (a compiled character's bundle "skills"), else the fallback."""
    return skill_bonus(engine, creature, name, fallback)


# ---- folded from combat/ext/escape_checks.py (ENGINEIN4B): Escape check resolver shared by grapples, bindings and granted escape options. ----
def resolve_escape_save(engine: Any, escaper: Any, ability: str, dc: int, source: str,
                        grips: list[Any], extra_mode: str | None = None) -> bool:
    """Roll a hold's printed escape save, then notify its settled escape outcome once."""
    from .source_compilation import escape_save_advantage, escape_save_disadvantage

    modes = {mode for mode in (escape_save_advantage(engine, escaper, grips),
                               escape_save_disadvantage(engine, escaper, grips))
             if mode in ("ADVANTAGE", "DISADVANTAGE")} | ({extra_mode} if extra_mode else set())
    result = engine._roll_save(escaper, str(ability).upper(), int(dc), source,
                               extra_mode=next(iter(modes)) if len(modes) == 1 else None)
    success = result.total >= int(dc)
    if not success:
        from .posture import stayed_held

        stayed_held(engine, escaper, grips, source)
    return success


def escape_hook_modes(engine: Any, escaper: Any, grips: list[Any],
                      ability: str | None = None, skill: str | None = None) -> set[str]:
    """Pure query combining unscoped and ability-scoped hold escape benefits.

    Unknown legacy mixed-skill checks pass None; scoped providers must decline
    rather than lend one ability's benefit to another. Opposing modes cancel at
    the roll. This query is also used when ranking automatic escape choices.
    """
    from .action_text import assistance_mode
    from .source_compilation import escape_check_advantage, escape_check_disadvantage

    return {mode for mode in (assistance_mode(engine, escaper, grips),
                              escape_check_advantage(engine, escaper, grips),
                              escape_check_disadvantage(engine, escaper, grips))
            if mode in ("ADVANTAGE", "DISADVANTAGE")}


def resolve_escape_check(ctx: Any, effect: dict[str, Any], dc: int,
                         grips: list[Any], against: tuple[str, ...] = (), *, check_name: str = "",
                         target_id: str | None = None, source_id: str | None = None,
                         source_actor_id: str | None = None, check_ability: str | None = None,
                         check_skill: str | None = None, escape_hooks: bool = True) -> bool:
    """Resolve one check; ctx.actor rolls and callers remove their own holds.

    Explicit check_ability/check_skill keywords use that check's unresolved modes
    and hazard scope. Effect check_ability/check_skill fields are the fallback;
    checks without either retain legacy mixed-skill resolution.
    Optional metadata identifies a helped creature and the hold's origin; defaults
    preserve existing callers' roll scope and event payload exactly.
    Ordinary ability checks must set escape_hooks=False: benefits granted only
    for escaping a hold cannot contribute to those checks.
    """
    from .roll_checkpoints import floored
    from .typed_executor import _exhaustion_check_penalty
    from .typed_executor import check_modes
    from copy import copy

    # A provider can request an explicit skill choice only for a mixed-skill
    # physical escape. No answer preserves the historical bonus/mode/event.
    ability = check_ability or effect.get("check_ability")
    if escape_hooks and not ability and not effect.get("check_ability"):
        answer = choose_escape_check(ctx, effect, dc, grips, against)
        if answer:
            ability, check_skill = answer["ability"], answer["skill"]
            effect = {**effect, "bonus": answer["bonus"]}
            against = tuple(answer.get("hazards", against))
    selected_skill = check_skill or effect.get("check_skill")
    skill = str(selected_skill or ability) if ability else "Athletics or Acrobatics"
    modes = (check_modes(ctx.actor, str(ability), selected_skill,
                         engine=ctx.engine, hazards=against) if ability else escape_modes(ctx.actor, effect, against, engine=ctx.engine))
    if escape_hooks:
        modes.update(escape_hook_modes(ctx.engine, ctx.actor, grips, ability, selected_skill))
    bonus_ctx = copy(ctx)
    bonus_ctx.check_ability = str(ability or "").upper()
    bonus_ctx.escape_hazards = against
    modifier = int(effect.get("bonus", ctx.numbers.get("escape_bonus") or 0)) + sum(value for value in (_exhaustion_check_penalty(bonus_ctx, ctx.actor),) if value is not None)
    target_id = ctx.actor.entity_id if target_id is None else target_id
    # The hold's originator is the pressure's source: an escape
    # check names that grip's originator in its roll context, so
    # roll hooks (foundation guards, surges) see who the escape
    # opposes. A caller that already names the source keeps it.
    originator = source_actor_id
    if originator is None:
        for grip in (grips or []):
            grip_actor = getattr(grip, "source_actor_id", None)
            if grip_actor and grip_actor != ctx.actor.entity_id:
                originator = grip_actor
                break
    with ctx.engine.d20_scope({"kind": "check", "actor_id": ctx.actor.entity_id,
                               "target_id": target_id, "source_id": ctx.source if source_id is None else source_id,
                               "source_actor_id": originator if originator is not None else ctx.actor.entity_id,
                               **({'ability': str(ability).upper()} if ability else {}),
                               "skill": skill, "dc": dc, "named": list(against), "reason": f"CHECK:{ctx.source}"}):
        roll = ctx.engine.roller.d20(modifier=modifier, actor_id=ctx.actor.entity_id,
                                     reason=f"CHECK:{ctx.source}", mode=modes.pop() if len(modes) == 1 else "NORMAL")
    ctx.engine._record_roll(roll)
    roll = floored(ctx.engine, ctx.actor, roll, dc)
    success = roll.total >= dc
    ctx.engine._append_event("CHECK_ROLLED", ctx.source, actor_id=ctx.actor.entity_id,
                             target_ids=(target_id,),
                             payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": success,
                                      **({"ability": ability, "skill": selected_skill} if ability else escape_skill_metadata(effect)),
                                      **({"check": check_name} if check_name else {})})
    if escape_hooks and not success:
        from .posture import stayed_held

        stayed_held(ctx.engine, ctx.actor, grips, ctx.source)
    return success




def seal_escape_choices(action, info):
    """Record both physical escape skill bonuses; never read a live sheet."""
    from .factory_compiler import _skill_bonus
    typed = (action.parameters or {}).get("typed") or {}
    if not any(row.get("type") in {"escape_grapple", "escape_binding", "trap_escape"}
               and not row.get("check_ability") for row in typed.get("effects", [])):
        return action
    choices = {
        ability: {"skill": skill, "bonus": _skill_bonus(info["owner_sheet"], skill, info["mods"].get(ability, 0))}
        for ability, skill in (("STR", "Athletics"), ("DEX", "Acrobatics"))}
    return action.model_copy(update={"parameters": {**action.parameters, "typed": {**typed, "escape_check_choices": choices}}})


def choose_escape_check(ctx, effect, dc, grips, hazards):
    """No provider asks for a physical-skill choice; None leaves a caller's legacy roll intact."""
    return None


# --- Folded from APP/combat/ext/scoped_checks.py (ENGINLIVE11).
from typing import Any


CONDITION = "condition:typed.check_against"


def movement_check_action(info):
    """Reachable GM-adjudicated movement check, separate from Hide or movement.

    This general scene-check caller supplies explicit issues to contextual check
    providers (Sound, and future terrain/sensory providers). It grants no movement,
    concealment or guessed DC. Live providers opt the scene into this check via
    scene_check_relevant; the GM supplies its constraints and difficulty.
    """
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    return [ActionDefinition(
        source_definition_id=f"action:typed.{info['short']}.movement_check",
        display_name='Check movement: move quietly', owner_id=info['actor_id'],
        economy=EconomyKind.NONE, resolution_kind='TYPED', target_kind='SELF',
        parameters={'typed': {'effects': [{'type': 'scene_movement_check'}],
                    'numbers': info['numbers'], 'duration': {'kind': 'instant'},
                    'manual_inline_choice': True, 'gm_adjudication': True}, 'expected_damage': 0,
                    'scene_check_purpose': 'quiet_movement',
                    'description': 'Roll Dexterity (Stealth) to move quietly against a difficulty set by the GM. '
                        'Choose whether sound is the only obstacle or sight also matters. No action or cultivation '
                        'points; this check alone does not move you or make you Hidden.'})]


def relevant_scene_check(engine, actor, candidate, action):
    """Keep compiled scene checks dormant until a live provider opts them in."""
    purpose = (action.parameters or {}).get('scene_check_purpose') if action else None
    if not purpose:
        return None
    return None if _relevant(engine, actor, purpose) else False


def _relevant(engine, actor, purpose):
    return False


def scene_check_unavailable(engine, actor, action):
    """The same source-wide check for the compact-menu header (no target is chosen yet)."""
    purpose = (action.parameters or {}).get('scene_check_purpose') if action else None
    if purpose and not _relevant(engine, actor, purpose):
        return 'No part of this scene calls for that check.'
    return None


def scene_movement_check(ctx, eff):
    """Journal the scene's sensory constraints and GM DC before any check dice."""
    from .needle import ask, checkpoint_id
    from .typed_executor import resolve_opposed_check
    issues = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'movement_issues', ctx.source),
        ctx.actor, 'choice:needle.movement_issues', ['sound', 'mixed'], name='Move quietly',
        automatic=False, allow_decline=True, default='decline', gm_adjudication=True,
        labels={'sound': 'Only sound matters', 'mixed': 'Sound and sight matter'},
        prompt='Move quietly: choose the obstacles specified by the GM. This free Dexterity (Stealth) check '
            'does not move you or make you Hidden; it costs no cultivation points.')
    if not issues:
        return
    dc = select_gm_dc(ctx, 'Move quietly')
    if dc is None:
        return
    metadata = {'purpose': 'quiet_movement', 'source_actor_id': ctx.actor.entity_id,
                'issues': ['sound'] if issues[0] == 'sound' else ['sound', 'sight']}
    resolve_opposed_check(ctx, ctx.actor,
        {'kind': 'check', 'ability': 'DEX', 'skill': 'Stealth', 'metadata': metadata},
        {'kind': 'dc', 'dc': dc, 'label': 'GM-set movement difficulty'})


def select_gm_dc(ctx, name):
    """Enter an arbitrary nonnegative GM-set DC through journaled digit choices.

    Shared scene-check protocol. No fixed DC menu, invented AI difficulty,
    speculative roll, persistent object or truncation of legal difficulties.
    Players enter the GM's number; the actual check rolls only after Done.
    """
    from .needle import ask, checkpoint_id
    digits = ''
    step = 0
    while True:
        options = list('0123456789') + (['done', 'clear'] if digits else [])
        picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'scene_gm_dc', ctx.source, str(step), digits),
            ctx.actor, 'choice:needle.scene_gm_dc', options, name=name, automatic=False,
            allow_decline=True, default='decline', preferred=['done'] if digits else [], gm_adjudication=True,
            labels={**{d: 'Append ' + d for d in '0123456789'}, 'done': 'Use GM difficulty ' + (digits or '0'), 'clear': 'Clear the number'},
            prompt=f'{name}: enter the difficulty already set by the GM. Current number: {digits or "empty"}. No check is rolled until you finish.')
        if not picked:
            return None
        if picked[0] == 'done':
            return int(digits)
        digits = '' if picked[0] == 'clear' else digits + picked[0]
        step += 1


def check_against(ctx: Any, eff: dict[str, Any]) -> None:
    from .typed_executor import effect_expiry

    if not ctx.typed.get("source") or eff.get("applies_to") != "self":
        return
    ctx.engine._apply_condition(ctx.actor, CONDITION, ctx.source, ctx.actor.entity_id,
        expires_on=effect_expiry(ctx, eff, ctx.actor, condition=True),
        data={"rule": {"check_against": {"abilities": list(eff.get("abilities") or []),
              **({"skills": list(eff["skills"])} if eff.get("skills") else {}),
              "against": list(eff.get("against") or []), "mode": str(eff.get("mode") or "ADVANTAGE")}},
              "label": str(eff.get("evidence") or "Scoped check mode")})


def escape_skill_metadata(eff: dict[str, Any]) -> dict[str, Any]:
    """Receipt metadata for the skill modes actually consulted by an escape.

    Shared escape_checks and Trap use this with the same effect passed to
    escape_modes. An explicit skill is authoritative; an ability-only check
    is unskilled. Legacy mixed-skill checks consult both named skill modes for
    one draw with their precompiled better bonus, so mode_skills discloses both
    inputs without claiming a player selected either or changing that roll.
    """
    if eff.get("check_ability"):
        return {"skill": eff.get("check_skill") or None}
    return {"skill": None, "mode_skills": ["Athletics", "Acrobatics"]}


def escape_modes(actor: Any, eff: dict[str, Any], against: tuple[str, ...], *, engine: Any = None) -> set[str]:
    from .typed_executor import check_modes

    if eff.get("check_ability"):
        return check_modes(actor, str(eff["check_ability"]), eff.get("check_skill"), hazards=against, engine=engine)
    return (check_modes(actor, "STR", "Athletics", hazards=against, engine=engine)
            | check_modes(actor, "DEX", "Acrobatics", hazards=against, engine=engine))


def _effects(value: Any):
    if isinstance(value, dict):
        if value.get("type") == "check_against":
            yield value
        for child in value.values():
            yield from _effects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _effects(child)


def escape_choices(info: dict[str, Any]) -> list[Any] | None:
    # Inspect owned typed data; this also supports later abilities using the effect.
    sources = [key for key in sorted(info["owned_ids"])
               if any(set(row.get("against") or []).intersection(("grappled", "restrained"))
                      for row in _effects(info["mechanics"].get(key) or {}))]
    if not sources:
        return None
    from .factory_compiler import _skill_bonus
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    out = []
    for key, name, held, hazards in (
        ("escape_grapple", "Escape grapple", "condition:typed.grappled", ("grappled", "restrained")),
    ):
        for ability, skill, label in (("STR", "Athletics", "Strength"), ("DEX", "Acrobatics", "Dexterity")):
            bonus = _skill_bonus(info["owner_sheet"], skill, info["mods"].get(ability, 0))
            out.append(ActionDefinition(
                source_definition_id=f"action:typed.{info['short']}.scoped.{key}.{ability.lower()}",
                display_name=f"{name}: {label} ({skill})", owner_id=info["actor_id"],
                economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="SELF",
                parameters={"typed": {"effects": [{"type": key, "bonus": bonus,
                    "check_ability": ability, "check_skill": skill}], "numbers": info["numbers"],
                    "duration": {"kind": "instant"}, "riders": []}, "expected_damage": 1,
                    "requires_condition": held, "basic": True, "scoped_check_sources": sources,
                    "scoped_check_hazards": list(hazards)}))
    return out


def active_escape_choice(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is None:  # movement/end-turn candidates have no ActionDefinition
        return None
    sources = (action.parameters or {}).get("scoped_check_sources")
    if not sources:
        return None
    hazards = set(action.parameters["scoped_check_hazards"])
    for state in actor.conditions.values():
        if state.condition_id != CONDITION or state.source_actor_id != actor.entity_id:
            continue
        source = engine.action_catalog.get(state.source_definition_id)
        owned = ((source.parameters or {}).get("typed") or {}).get("source") if source else None
        rule = ((state.data or {}).get("rule") or {}).get("check_against") or {}
        if owned in sources and hazards.intersection(rule.get("against") or []):
            return None
    return False


def contextual_check(ctx, spec):
    """Roll against a native, revision-bound subject offered by its producer.

    Used by Thread's line checks. A provider supplies actual active subject ids,
    each with a plain ``label`` and, for a creature subject, that creature's entity
    id as ``against``. Arbitrary actor ids, labels, a bare skill or a freeform
    approval do not supply scope. The committed receipt binds
    scope/subject/against/ability/skill to this roll, and a named creature makes the
    roll an ordinary check against it, so every source/target-qualified resolver
    hook (``typed_executor.check_modes``'s ability_check_mode) applies here too.
    Other source effects may use the same seam without changing ordinary checks.
    """
    from .needle import ask, checkpoint_id
    from .source_expressions import combine_modes
    from .typed_executor import check_modes
    subjects = {}
    if not subjects:
        raise ValueError('This check needs an active subject supplied by its source.')
    if not all(isinstance(row, dict) and isinstance(row.get('label'), str) for row in subjects.values()):
        raise ValueError('Each check subject needs a plain label.')
    selected = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'contextual_check_subject', ctx.source),
        ctx.actor, 'choice:needle.contextual_check_subject', list(subjects),
        labels={subject_id: row['label'] for subject_id, row in subjects.items()},
        name=ctx.action.display_name, prompt='Choose the actual line or object this check involves.')
    checks = spec['checks']
    skill = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'contextual_check_skill', ctx.source),
        ctx.actor, 'choice:needle.contextual_check_skill', list(checks),
        labels={s: s for s in checks}, name=ctx.action.display_name,
        prompt='Choose the ability check you are making. Action, no CP.')
    if not selected or not skill:
        return
    ability = checks[skill[0]]['ability']
    against_id = subjects[selected[0]].get('against')
    against = ctx.engine.state.actors.get(against_id) if against_id else None
    if against_id and against is None:
        raise ValueError('This check names a creature that is not on the battlefield.')
    frame = {'scope': spec['scope'], 'subject': selected[0],
             'against': against.entity_id if against else None, 'skill': skill[0], 'ability': ability}
    modes = check_modes(ctx.actor, ability, skill[0], engine=ctx.engine, against_creature=against)
    from .roll_checkpoints import floored
    # The same seams the typed check resolver uses (typed_executor.check): every check_bonus
    # provider (Exhaustion's penalty, Invoke the Ledger's die -- spent once, here) adds to the
    # compiled skill bonus before the roll, and the check_floor provider (Complete Mandala
    # Auspice) may raise the total after it. No DC is known for a line check, so no floor is spent.
    from .typed_executor import _exhaustion_check_penalty
    bonus = int(checks[skill[0]]['bonus']) + sum(int(n) for n in (_exhaustion_check_penalty(ctx, ctx.actor),)
        if isinstance(n, int) and not isinstance(n, bool))
    with ctx.engine.d20_scope({'kind': 'check', 'actor_id': ctx.actor.entity_id,
            'source_id': ctx.source, 'skill': skill[0], 'ability': ability}):
        roll = ctx.engine.roller.d20(modifier=bonus, actor_id=ctx.actor.entity_id,
            reason='CHECK:' + ctx.source, mode=combine_modes(modes))
        roll = floored(ctx.engine, ctx.actor, roll, None)
    ctx.engine._record_roll(roll)
    ctx.engine._append_event('CHECK_ROLLED', ctx.source, actor_id=ctx.actor.entity_id,
        payload={'actor': roll.model_dump(mode='json'), 'skill': skill[0], 'ability': ability,
                 'check_context': frame})
