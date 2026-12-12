"""The activation frame shared by native and typed actions.

The frame lives only for this activation, never in catalogs. No engine
pre-payment admission or declaration provider remains (STRIPALL), so it carries
the accepted action unchanged and no damage/forced-movement limits.
"""
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from dataclasses import dataclass


class InterceptionError(ValueError):
    """A declaration error must roll back, even inside generic reaction adapters."""


def redirected_action(action, target_kind):
    """Change recipient domain while retaining the original harmful nature."""
    parameters = action.parameters
    if action.target_kind == 'HOSTILE_ENTITY' or parameters.get('harmful') is True:
        parameters = {**parameters, 'harmful': True}
    return action.model_copy(update={'target_kind': target_kind, 'parameters': parameters})


def named_ability(action):
    """Use the bound typed source's authority record, never cost or weapon delivery."""
    from .typed_numbers import authority_mechanics
    typed = action.parameters.get('typed') or {}
    sources = (typed.get('source'), typed.get('immortal_from'), typed.get('forged_from'))
    return any(source in authority_mechanics() for source in sources if source)


@contextmanager
def activation(engine, user, action, candidate, intent, *, caller_pays=False, relocation_continuation=False,
               settle_on_exit=True, response=None):
    from .paid_relocation import activation as relocation_activation

    # Ordinary declarations belong to the accepted foreground activation.
    # A separately accepted reaction owns its payments, effects and late falls.
    # A declared free follow-up to the current named ability is still part of
    # that ability, including interception choices and any additional payment.
    ownership = relocation_activation(engine, user, action.source_definition_id,
                                      independent=candidate.kind.value == 'REACTION',
                                      continuation=relocation_continuation)
    if response is None:
        response = candidate.kind.value == "REACTION"
    response_scope = (engine._response_consequence(user, action.source_definition_id, "accepted reaction")
                      if response else nullcontext())
    with response_scope, ownership:
        old = getattr(engine, '_interception_frame', None)
        # No engine admission or declaration provider remains (STRIPALL): the
        # activation is never canceled, rewritten or limited before payment.
        engine._interception_frame = {'actor_id': user.entity_id, 'source_id': action.source_definition_id,
                                     'action': action}
        try:
            yield action, candidate, False
            if settle_on_exit:
                from .paid_relocation import settle_activation
                settle_activation(engine, action.source_definition_id, intent)
        finally:
            engine._interception_frame = old


@contextmanager
def native_reaction(engine, actor, target, row, *, settle_on_exit=True):
    """Declare/account a source-owned specialized reaction, then report success.

    Used by Earth responses and Water defenses. The caller checks eligibility
    and consent before entering and pays/applies its native effects only when
    the yielded Context is not None. Normal exit reports completion; exceptions
    report none. ``row`` uses generic_reaction_context's feature_id/name/numbers/
    costs schema. No source id has special semantics here. A multi-phase effect
    delivered by later event hooks sets settle_on_exit=False, retains capture()
    beside that effect and resumes it through paid_relocation.completion_scope.
    Transaction settlement is a fallback when no later phase remains.
    """
    from .typed_reactions import generic_reaction_context
    from .gate2_runtime_models import CandidateKind
    from .paid_relocation import technique_completed
    from .typed_reactions import allowed as economy_allowed
    from .turn_uses import reaction_allowed
    from .typed_executor import reactions as present_to_react
    # Every row permission answers (none short-circuits); any False refuses the row.
    replies = (generic_row_below_printed_gate(engine, actor, row), reaction_alignment(engine, actor, row),
               economy_allowed(engine, actor, row), reaction_allowed(engine, actor, row),
               present_to_react(engine, actor, row))
    if any(reply is False for reply in replies):
        yield None
        return
    intent = getattr(engine, '_active_intent', None)
    ctx = generic_reaction_context(engine, actor, target, row, intent)
    candidate = engine._candidate(CandidateKind.REACTION, actor, row['feature_id'],
        ctx.action.display_name, target_ids=(target.entity_id,) if target is not None else ())
    with activation(engine, actor, ctx.action, candidate, intent,
                    settle_on_exit=settle_on_exit) as (declared, _, _):
        replies = (generic_row_below_printed_gate(engine, actor, row), reaction_alignment(engine, actor, row),
                   economy_allowed(engine, actor, row), reaction_allowed(engine, actor, row),
                   present_to_react(engine, actor, row))
        if any(reply is False for reply in replies):
            yield None
            return
        ctx.action = declared
        ctx.typed = deepcopy(declared.parameters['typed'])
        yield ctx
        technique_completed(ctx)


def frame(engine, actor_id, source):
    """Public declaration context for this actor/source's active resolution.

    Includes the actual ActionDefinition, even for a reaction not in the sealed
    catalog. Native child attacks can use it for display/decision provenance.
    The activation restores its parent on exit or pause; nothing is persisted.
    """
    row = getattr(engine, '_interception_frame', None)
    return row if row and row['actor_id'] == actor_id and row['source_id'] == source else {}


def damage_amount(engine, actor_id, source, roll_id, amount):
    row = frame(engine, actor_id, source)
    reduction = row.get('damage_roll_reduction', 0)
    if not reduction:
        return amount
    first = row.setdefault('first_damage_roll_id', roll_id)
    return max(0, amount - reduction) if first == roll_id else amount


def movement_distance(engine, actor_id, source, recipient_id, distance):
    """Remaining movement budget for this activation and recipient (query only)."""
    row = frame(engine, actor_id, source)
    if 'movement_cap_ft' not in row:
        return distance
    used = row.get('movement_used_ft', {}).get(recipient_id, 0)
    return min(distance, max(0, row['movement_cap_ft'] - used))


def movement_committed(engine, actor_id, source, recipient_id, distance):
    """Account only movement actually committed or granted; never saved state."""
    row = frame(engine, actor_id, source)
    if 'movement_cap_ft' in row:
        used = row.setdefault('movement_used_ft', {})
        used[recipient_id] = used.get(recipient_id, 0) + distance


def forced_distance(engine, actor_id, source, distance, recipient_id=None):
    limited = min(distance, frame(engine, actor_id, source).get('forced_cap_ft', distance))
    return movement_distance(engine, actor_id, source, recipient_id or actor_id, limited)




def alignment_admitted(engine, actor, typed):
    # No native restriction, no extra source lookup or eligibility work on the
    # hot menu/AI path. Only this explicit producer writes the canonical row.
    if not any(c.condition_id == "condition:typed.cultivation_limit" for c in actor.conditions.values()):
        return None
    from .cultivation_access import alignment_available
    from .technique_alignment import eligible
    from .typed_numbers import authority_mechanics
    source = authority_mechanics().get(typed.get("source") or typed.get("feature_id")) or {}
    profile = {"sphere": source.get("sphere_id"), "tags": source.get("tags") or [],
               "elemental_alignments": source.get("elemental_alignments") or [], **typed}
    options = eligible(profile)
    if options and not any(alignment_available(engine, actor, element) for element in options):
        return False
    return None


def candidate_alignment(engine, actor, candidate, action):
    return alignment_admitted(engine, actor, (getattr(action, "parameters", None) or {}).get("typed") or {})


def reaction_alignment(engine, actor, row):
    return alignment_admitted(engine, actor, row)


def apply_limit(ctx, row):
    from .typed_executor import effect_subjects, effect_expiry
    from .technique_alignment import ELEMENTS
    rule = {}
    if "cl_cap" in row:
        if type(row["cl_cap"]) is not int or not 0 <= row["cl_cap"] <= 20:
            raise ValueError("An effective cultivation level must be an integer from 0 to 20")
        rule["cultivation_cl_cap"] = row["cl_cap"]
    if "element" in row:
        if row["element"] not in ELEMENTS:
            raise ValueError("An elemental suppression needs a printed element")
        rule["suppressed_element"] = row["element"]
    if not rule or not row.get("duration") and not row.get("expires_on"):
        raise ValueError("A cultivation restriction needs an explicit limit and duration")
    label = (f"Cultivation limited to level {row['cl_cap']}" if "cl_cap" in row
             else f"{row['element'].title()} techniques suppressed")
    for target in effect_subjects(ctx, row, harmful=True):
        ctx.engine._apply_condition(target, "condition:typed.cultivation_limit", ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, target, condition=True),
            data={"rule": rule, "source_cl": int(ctx.numbers.get("cl") or 0), "label": label})


# Pre-spend dependencies for owned actions and generic reactions.
#
# Compiled typed metadata may supply requires_compiled_actions: exact
# action IDs that must exist in this actor's action_ids and the action catalogue.
# It may also supply min_cl: a printed "Prerequisite: CL N+" construction gate,
# read against the actor's own compiled Cultivation Level (typed numbers.cl,
# baked when the character was compiled).
# Reaction activation.requires_any_state lists alternative condition names (matched by
# condition_requirements) or "falling" (the native falling.required predicate).
# compile_reaction carries the list into the row; row_allowed checks it before
# consent, rolls or payment. Missing metadata is inert.
#
# Candidate regeneration and reaction admission check before any payment. A generic
# reaction row carries the same gate on row_allowed, the path _can_trigger consults for
# every generic row, so a plug-in that admits its own row without _subject_ok reads it too
# (Thousand-Grain Grip answering the escape check). This is not a substitute implementation
# for a missing action (for example Tumble). Absent metadata leaves older fights and
# unrelated characters unchanged.
def min_cl_ready(actor, row, *, engine=None):
    """"Prerequisite: CL N+" on its own: False below the printed gate, else None (no opinion)."""
    min_cl = row.get('min_cl')
    if min_cl is None:
        return None
    cl = int((row.get('numbers') or {}).get('cl') or 1)
    if engine is not None:
        from .cultivation_access import effective_cl
        cl = effective_cl(engine, actor, cl)
    if cl < int(min_cl):
        return False  # this character is below the printed gate.
    return None


def dependencies_ready(engine, actor, row):
    """Pure readiness shared by primary and reaction admission."""
    below_gate = min_cl_ready(actor, row, engine=engine)
    if below_gate is False:
        return below_gate
    required = row.get('requires_compiled_actions')
    if required is None:
        return None
    owned = set(engine.actor_templates[actor.entity_id].action_ids)
    if not isinstance(required, list) or not required or any(
            not isinstance(source, str) or source not in owned or source not in engine.action_catalog
            for source in required):
        return False
    return None


def candidate_ready(engine, actor, candidate, action):
    return dependencies_ready(engine, actor, (getattr(action, 'parameters', None) or {}).get('typed') or {})


def reaction_ready(engine, actor, subject, row):
    return dependencies_ready(engine, actor, row)


def compile_state_requirement(row, info):
    states = ((info.get('mechanic') or {}).get('activation') or {}).get('requires_any_state')
    return {**row, 'requires_any_state': list(states)} if states is not None else None


def state_requirement_ready(engine, actor, row):
    """A typed OR of the actor's conditions and native falling state; absent is inert."""
    states = row.get('requires_any_state')
    if states is None:
        return None
    from .condition_requirements import condition_present
    from .falling import required

    return None if any(required(engine, actor) if state == 'falling' else condition_present(actor, state)
                       for state in states) else False


def generic_row_below_printed_gate(engine, actor, row):
    """The printed CL gate on a generic reaction row, on the admission path every generic row takes.

    ``_can_trigger`` consults row_allowed for every generic row (combat/typed_reactions.py), so a
    plug-in that admits its own row through _can_trigger instead of _subject_ok still reads the
    gate: Thousand-Grain Grip, which offers the burier's compiled "moved" row on its Action
    escape check (combat/ext/sand_burial.py _offer_grip). Absent min_cl, inert.
    """
    if min_cl_ready(actor, row, engine=engine) is False:
        return False
    return state_requirement_ready(engine, actor, row)


# Opt-in cancel/roll modes bound to the exact pending typed activation.
#
# Cancellation uses the executor's existing paid-counter protocol. Roll policies
# are evented conditions keyed by the triggering intent and action; unrelated
# attacks, reaction saves, and subsequent uses never borrow them. Completion
# removes the exact instance; an interrupted activation's fallback current-turn
# expiry is native. Historical rows without this effect remain inert.
from typing import Any

CONDITION = 'condition:typed.pending_technique_modes'


def apply(ctx: Any, row: dict) -> None:
    engine = ctx.engine
    pending = getattr(engine, '_typed_pending_technique', None) or {}
    target = ctx.target
    intent = getattr(engine, '_active_intent', None)
    source = getattr(engine, '_active_action_source_id', None)
    if target is None or pending.get('actor') != target.entity_id or intent is None or not source:
        if target is not None and row.get('otherwise'):  # nothing pending: no d20 Test to hinder
            from .typed_executor import run_effects
            run_effects(ctx, [dict(r) for r in row['otherwise']])
        return
    if row.get('cancel'):
        if row.get('refund'):  # "abandon ... before paying its cost": what was paid comes back
            # The table spent the effective costs, not the listed ones, so each
            # listed cost goes back through the one bounded refund
            # (combat/technique_costs.refund): a discounted payment returns only
            # what was paid, a substituted payment returns only its named pool's
            # part, and the receipt stops a second refund paying twice.
            from .technique_costs import refund as bounded_refund
            action = pending['context'].action
            for resource, amount in action.costs:
                bounded_refund(engine, target, action.source_definition_id, action.costs,
                               resource, int(amount), ctx.source)
        engine._typed_countered = True
        return
    engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id,
        expires_on='END_OF_CURRENT_TURN', data={'intent_id': intent.intent_id,
            'source': source, 'attack_mode': row.get('attack_mode'), 'save_mode': row.get('save_mode'),
            'after': row.get('after'), 'otherwise': row.get('otherwise'), 'numbers': dict(ctx.numbers),
            'label': f'{ctx.action.display_name}: this technique has Disadvantage on attacks; its targets have Advantage on saves'})


def policies(ctx: Any):
    return [c for c in ctx.actor.conditions.values() if c.condition_id == CONDITION
            and c.data.get('intent_id') == getattr(ctx.intent, 'intent_id', None)
            and c.data.get('source') == ctx.source]


def attack_mode(ctx: Any, target: Any) -> str | None:
    for c in policies(ctx):
        if c.data.get('attack_mode'):
            c.data['used'] = True  # the technique did roll an attack
            return c.data['attack_mode']
    return None


def save_mode(ctx: Any, subject: Any, ability: str, named: Any) -> dict | None:
    modes = [c.data['save_mode'] for c in policies(ctx) if c.data.get('save_mode')]
    return {'modes': modes} if modes else None


def finished(ctx: Any) -> None:
    from .ext.condition_ownership import remove_instance
    from .typed_executor import run_effects
    from .typed_reactions import generic_reaction_context
    for c in policies(ctx):
        # "resolve it normally, then ..." runs the after rows; a technique that never rolled
        # its d20 Test also runs the otherwise rows (no Reactions).
        after = list(c.data.get('after') or []) + ([] if c.data.get('used') else list(c.data.get('otherwise') or []))
        if not after:
            remove_instance(ctx.engine, ctx.actor, c.instance_id, ctx.source)
            continue
        # Mirror effect_kinds.finish, the proven deferred-row runner: the policy instance
        # comes off first, inside the same response-consequence scope, and the rows run in
        # a generic reaction context (reacting creature acts, technique's user is the
        # affected target, technique's intent rides along) only while that creature stands.
        owner = ctx.engine.state.actors.get(c.source_actor_id)
        with ctx.engine._response_consequence(owner, c.source_definition_id, "after_technique"):
            remove_instance(ctx.engine, ctx.actor, c.instance_id, ctx.source)
            if owner is None or not owner.active:
                continue
            inner = generic_reaction_context(ctx.engine, owner, ctx.actor,
                {"feature_id": c.source_definition_id, "effects": after,
                 "numbers": c.data.get('numbers') or {}}, ctx.intent)
            run_effects(inner, [dict(row) for row in after])


def voice_trigger(engine: Any, reactor: Any, other: Any, row: dict) -> bool | None:
    """Opt-in voice predicates narrow the classifier's broad technique route."""
    def needs(value):
        if isinstance(value, dict):
            return (value.get('type') == 'pending_technique_result' and value.get('requires_voice')) or any(needs(v) for v in value.values())
        return any(needs(v) for v in value) if isinstance(value, list) else False
    if not needs(row.get('effects') or []):
        return None
    from . import speech, senses
    from .typed_executor import cant_hear
    pending = getattr(engine, '_typed_pending_technique', None) or {}
    action = engine.action_catalog.get(getattr(engine, '_active_action_source_id', ''))
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    if other is None or pending.get('actor') != other.entity_id or not (speech.needs_voice(action) or typed.get('requires_hearing')):
        return False
    # This response answers a perceived vocal declaration, never an unheard
    # hidden action. Native sight/pinpointing or an unobstructed audible voice
    # supplies that perception; no hidden tactical roster is consulted.
    seen = senses.perceives(engine, reactor, other, locate_concealed=True)
    heard = not cant_hear(reactor) and not speech.silenced(other) and engine._line_of_sight_actor_to_actor(reactor, other)
    return None if seen or heard else False


def owns_result(row: dict) -> bool:
    def visit(value):
        if isinstance(value, dict):
            return value.get('type') == 'pending_technique_result' or any(visit(v) for v in value.values())
        return any(visit(v) for v in value) if isinstance(value, list) else False
    return visit(row.get('effects') or [])


def consent(engine: Any, row: dict, reactor: Any, checkpoint: str) -> bool | None:
    if not owns_result(row):
        return None
    from .ext.needle import ask, checkpoint_id
    from .choice_presentation import action_context
    pending = getattr(engine, '_typed_pending_technique', None) or {}
    caster = engine.state.actors.get(pending.get('actor', ''))
    source = getattr(engine, '_active_action_source_id', '')
    action = engine.action_catalog.get(source)
    if caster is None or action is None:
        return False
    chosen = ask(engine, getattr(engine, '_active_intent', None),
        checkpoint_id(engine, 'pending_technique_consent', reactor.entity_id, source), reactor,
        'choice:needle.pending_technique_consent', ['answer'], labels={'answer': 'Spend Reaction and ' + quote(row.get('costs') or [])},
        allow_decline=True, automatic=False, default='decline', name=row.get('name', 'Technique response'),
        feature_id=row['feature_id'], target_id=caster.entity_id,
        prompt_context=action_context(engine, caster, source, caster),
        prompt=f"{row.get('name', 'Technique response')}: {caster.display_name} uses {action.display_name}. Spend your Reaction and {quote(row.get('costs') or [])}? A failed Constitution save stops that technique with its cost spent; a success gives its attacks Disadvantage and its targets Advantage on saves. Decline to let it resolve normally.")
    return 'answer' in chosen


def choosers(engine: Any) -> tuple[str, ...]:
    return tuple(aid for aid, rows in engine.typed_reaction_rows.items() if any(owns_result(row) for row in rows))


# --- Choice costs (moved from combat/ext/choice_costs.py) ---
# One price, one wording, one payment: the shared cost quote for choice prompts.
#
# A choice that costs something must say so, and the words it says must be the
# words the table charges. Two things used to break that. A plug-in that spent a
# resource itself after the answer said nothing, so the prompt fell back to
# whatever price the *enclosing action* carried -- which is a different payment,
# already committed, and charging it twice in the player's head. And the menu that
# asks "how do you want to pay for this?" carried no price at all, so it read
# "none" while its own options quoted one.
#
# This module is the single place a choice's own price is built. Consumers:
#
# * ``ext.blood_riders`` -- Bloodletting Strike (1 point) and Crimson Feast (2).
#   Each builds one ``Payment``, shows it and spends it, so the prompt and the
#   spend cannot disagree.
# * ``ext.flowing_second_pass`` -- Empty Bank Evasion quotes and spends one
#   Martial Focus with the same Payment; successful-save movement costs nothing.
# * ``ext.ice_fracture`` -- Winter Stores the Blow quotes and spends the same
#   one-point payment; choosing its storage space adds no second payment.
# * ``ext.needle.ask`` -- the shared choice transport every ``choice:needle.*``
#   menu rides, plus the sibling menus that reuse it. A choice with no payment of
#   its own still quotes the action it rides (Spinning Shot's target pick commits
#   the Barrage's Martial Focus); a choice that *does* pay quotes both, apart.
# * ``combat.alternative_payments`` -- the substitution menu, which quotes the
#   amount being covered and leaves each option's own price to its label.
#
# Display only: nothing here spends, decides or validates. The caller still pays,
# through :meth:`Payment.pay`, from the same object it quoted.

# Trigger keys the choice transport already carries to the table.
COST = "cost"
POOL = "paying_pool"


def quote(costs: Any) -> str:
    """A price in the table's own cost wording ("1 Stamina"), or "" when nothing is charged.

    Delegates to the single formatter every other cost on the table uses, so a
    choice prompt cannot invent a phrasing the rest of the sheet does not use.
    """
    from .decision_text import costs_text

    return costs_text(costs or ())


@dataclass(frozen=True)
class Payment:
    """One price a choice charges its own chooser: which pool, and how much of it."""

    pool: str
    amount: int

    def quote(self) -> str:
        """The price as the table reads it, from the same formatter as every other cost."""
        return quote(((self.pool, self.amount),))

    def context(self) -> dict[str, str]:
        """The display keys ``prompt_context`` already accepts; payment stays the caller's."""
        return {COST: self.quote(), POOL: self.pool}

    def available(self, engine: Any, actor: Any) -> bool:
        """Shared affordability query, including same-event generation holds.

        Foundation combat and damage-support conversions use this before
        consent, so a count alone cannot authorize an illegal same-event spend.
        """
        from .typed_reactions import _holds
        return _holds(engine, actor, self.pool, self.amount)

    def pay(self, engine: Any, actor: Any, source_id: str) -> None:
        """Spend exactly what was quoted -- the caller's promise, kept by this object."""
        engine._spend_resource(actor, self.pool, self.amount, source_id)


def payable(actor: Any, pool: str, amount: int) -> Payment | None:
    """A Payment only when the chooser really holds it, so a quote is never a promise the table breaks.

    ``None`` means "do not offer this", which is how a plug-in keeps a rider off
    the table for a chooser who cannot pay: no option, no quote, no charge.
    """
    return Payment(pool, amount) if int(amount) > 0 and int(actor.resources.get(pool, 0)) >= int(amount) else None


def separating(action_cost: str, own_cost: str) -> str:
    """A choice's own price and the price of the action it rides, kept apart.

    A paid action is charged whether or not the choice is taken, so a player who
    answers "Not now" has still paid it. Naming one number for both makes the
    choice look dearer or cheaper than it is, so when a choice pays something of
    its own the two are stated separately: what answering spends, then what the
    enclosing action already costs.

    Two payments are two payments even when the numbers match: accepting spends
    both and declining still spends one, so an equal pair is described exactly
    like any other. Collapsing them to a single figure would promise a total
    that no outcome actually charges.

    With only one of the two known, that one is the whole answer -- a free action
    stays free, and an unpaid choice shows only its own price.
    """
    if not own_cost:
        return action_cost
    if not action_cost:
        return own_cost
    return f"{own_cost} to answer this choice; the action you are already paying for costs {action_cost} separately"


def covering(costs: Any) -> str:
    """What a payment menu has to cover, phrased so it cannot be read as the price paid.

    The options of that menu each name their own price in their label, and the
    price actually paid is the option chosen -- HP, or a different pool. So the
    header names the amount being covered and points at the options.
    """
    text = quote(costs)
    return f"{text} to cover; each option below states what paying it costs you" if text else ""
