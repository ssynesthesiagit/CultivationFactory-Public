"""Owned initiative/setup work, committed before the first turn starts.

Consumers declare tasks without changing state, then resolve their own task using
the ordinary choice transport and evented effects. No interactive constructor.
"""
from .alternative_payments import owned
from .gate2_runtime_models import FightSetupTask

SOURCE = 'system:combat.fight_setup'


def collect(engine):
    from .ext.ask_initiative import ask_initiative_tasks
    tasks = []
    for row in ask_initiative_tasks(engine) or ():
        task = FightSetupTask.model_validate(row)
        actor = engine.state.actors.get(task.actor_id)
        if actor is None or not actor.active or not owned(engine, actor, task.source_id):
            continue
        if task in tasks:
            raise ValueError('duplicate fight setup task')
        tasks.append(task)
    return tuple(tasks)


def resolve(engine, intent):
    from .ext.ask_initiative import resolve_ask_initiative
    for task in engine.state.setup_tasks:
        actor = engine.state.actors[task.actor_id]
        if not owned(engine, actor, task.source_id):
            raise ValueError('fight setup ability is no longer owned')
        if resolve_ask_initiative(engine, actor, task.source_id, intent) is not True:
            raise ValueError('exactly one consumer must finish each fight setup task')
    engine.state.setup_tasks = ()
    engine._append_event('FIGHT_SETUP_COMPLETED', SOURCE,
                         payload={'log': 'Fight setup is complete. The first turn begins.'})
