"""General next_d20_mode and source_condition_relief effects (opt-in rows).

They preserve native roll modes, original save provenance and exact-instance
cleanup. ``next_mode`` is a shared helper: the Harvest restorative-seed rows
import it for their own native d20 mode.

The old add-on is kept read-only in reference/addons/combat/ext/qi_subpaths_1.py (STRIPALL 2026-12-07).
"""
from . import effect, hook

NEXT = 'condition:typed.next_d20_mode'


def subjects(ctx):
    return [ctx.target] if ctx.target is not None else list(ctx.targets)


@effect('next_d20_mode')
def next_mode(ctx, row):
    from ..typed_executor import effect_expiry
    mode = row.get('mode', 'ADVANTAGE')
    kinds = row.get('kinds', ['attack', 'check', 'save'])
    if mode not in {'ADVANTAGE', 'DISADVANTAGE'} or not set(kinds) <= {'attack', 'check', 'save'}:
        raise ValueError('next_d20_mode requires valid mode and roll kinds')
    rule = {}
    if 'attack' in kinds:
        rule['attacks_have'] = mode
    if 'check' in kinds:
        rule['check_mode'] = {'ALL': mode}
    if 'save' in kinds:
        rule['save_mode'] = {a: mode for a in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA')}
        # Death saves read a separate native rule but share the d20 checkpoint.
        rule['death_save_mode'] = {'mode': mode, 'first': False}
    for subject in subjects(ctx):
        ctx.engine._apply_condition(subject, NEXT, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, subject, condition=True),
            data={'rule': rule, 'kinds': list(kinds), 'label': f'{mode.title()} on the next qualifying roll'})


@hook('d20_bonus')
def consume_next_mode(engine, roll, intent):
    # This is the actual post-draw checkpoint, never a menu/AI mode query.
    category = {'ATTACK': 'attack', 'CHECK': 'check', 'SAVE': 'save',
                'QI_HAZARD_DEX_SAVE': 'save'}.get(str(roll.reason).partition(':')[0])
    actor = engine.state.actors.get(roll.actor_id)
    if actor is None or category is None or roll.natural_result is None:
        return None
    from .condition_ownership import remove_instance
    for held in list(actor.conditions.values()):
        if held.condition_id == NEXT and category in held.data.get('kinds', []):
            remove_instance(engine, actor, held.instance_id, held.source_definition_id)
    return None


def relief_options(ctx, subject, row):
    from .end_effect import source_cl
    from .repeat_saves import save_of
    names = set(row.get('conditions') or [])
    categories = set(row.get('categories') or [])
    mine = int(ctx.numbers.get('cl') or 1)
    result = []
    for iid, held in subject.conditions.items():
        name = held.condition_id.removeprefix('condition:typed.')
        if not held.condition_id.startswith('condition:typed.'):
            continue
        tags = set(held.data.get('categories') or [])
        if name not in names and name not in categories and not tags.intersection(categories):
            continue
        if held.data.get('secret') or held.data.get('permanent'):
            continue
        level = source_cl(ctx, held)
        if row.get('operation') == 'repeat':
            if save_of(held) is not None and (not row.get('higher_only') or level > mine):
                result.append((iid, held))
        elif level <= mine:
            result.append((iid, held))
    return result


@effect('source_condition_relief')
def condition_relief(ctx, row):
    from .needle import ask, checkpoint_id, CHOICE
    from .end_effect import remove_instance
    from .repeat_saves import save_of
    for subject in subjects(ctx):
        options = relief_options(ctx, subject, row)
        if not options:
            continue
        labels = {iid: held.data.get('label') or held.condition_id.rsplit('.', 1)[-1].replace('_', ' ').title()
                  for iid, held in options}
        chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'source_relief', ctx.source, subject.entity_id),
            ctx.actor, CHOICE + 'source_relief', list(labels), labels=labels, minimum=1, maximum=1,
            preferred=list(labels)[:1], target_id=subject.entity_id,
            prompt=f'{ctx.action.display_name}: choose one effect on {subject.display_name} to '
                   + ('repeat its saving throw with Advantage.' if row.get('operation') == 'repeat' else 'end.'))
        for iid, held in options:
            if iid not in chosen or iid not in subject.conditions:
                continue
            if row.get('operation') == 'repeat':
                save = save_of(held)
                roll = ctx.engine._roll_save(subject, str(save['ability']).upper(), int(save['dc']), ctx.source,
                    'ADVANTAGE', roll_context={'source_actor_id': held.source_actor_id,
                        'named': [held.condition_id.removeprefix('condition:typed.')]})
                if roll is None or roll.total < int(save['dc']):
                    continue
            remove_instance(ctx, subject, 'condition', iid, held)
