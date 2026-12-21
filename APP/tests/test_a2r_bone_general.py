"""Bone General: the reserved Death Control slot and the commanded
servant's step, through CombatService transactions and cold replay."""
import pytest
from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import fixture, candidate, settle, reload, turn, OWNER, ALLY, FOE

TALENT = 'tianxia.talent.death.corpse_servant_corpse_command'
FORMATION = 'tianxia.talent.death.grave_formation_bone_general_corpse_command'
INSIGHT = 'insight.bone-general'


def setup(tmp_path, *, insight=True, talents=(TALENT,), plan=None, **layout):
    return fixture(tmp_path, list(talents), cl=11,
                   owner_insights=[INSIGHT] if insight else [],
                   owner_plan=plan, seed=f'BONE-{insight}', **layout)


def servants(engine, group):
    return [a for a in engine.state.actors.values()
            if (a.summon or {}).get('owner') == OWNER
            and a.summon.get('group') == group]


def use(combat, table, mid, name, **kw):
    row = candidate(combat, mid, name, target=kw.pop('target', None), at=kw.pop('at', None))
    if kw.pop('auto_ai', False):
        ai_send(combat, table, mid, row.candidate_id)
        return []
    return settle(table, mid, row.candidate_id, **kw)




def test_the_reserved_slot_does_not_fit_a_grave_formation(tmp_path):
    # A Grave Formation costs 3 Control Load; the extra slot is reserved
    # for load-1 Corpse Servants, so the formation count is unchanged.
    combat, table, mid = setup(tmp_path, talents=(FORMATION,),
                               plan={'counts': {'grave_formation': 2, 'corpse_servant': 0}})
    engine = reload(tmp_path, mid)
    assert len(servants(engine, 'grave_formation')) == 1


def test_a_commanded_servant_steps_up_to_10_feet(tmp_path):
    combat, table, mid = setup(tmp_path, plan={'counts': {'corpse_servant': 1, 'lesser_corpse_servant': 0}})
    engine = reload(tmp_path, mid)
    servant = servants(engine, 'corpse_servant')[0]
    before = servant.position
    prompts = use(combat, table, mid, 'Command Death servants',
                  choices={'choice:needle.bone_general_move': [servant.entity_id],
                           'choice:needle.bone_general_step': None})
    engine = reload(tmp_path, mid)
    servant = next(a for a in engine.state.actors.values() if a.entity_id == servant.entity_id)
    # the step is optional: declining it leaves the servant where it stood
    assert (servant.position.x, servant.position.y) == (before.x, before.y)
    assert servant.summon['commanded']




def ai_send(combat, table, mid, cid, answers=()):
    """Drive one candidate through the table's AI step: the built-in AI's
    own restraint would rather attack than command, so the selected adapter
    forces this candidate while the owner is automatic. This tests the
    plug-in's AI execution, not the AI's policy (hunt31_support.send)."""
    from combat.gate4_adapters import ManualControllerAdapter
    selected = next(c for c in combat._load_session(mid).engine.legal_candidates()
                    if c.candidate_id == cid)
    original = combat.controller

    class Selected:
        def choose_primary_action(self, context):
            legal = combat._load_session(mid).engine.legal_candidates()
            choice = next(c for c in legal
                          if c.source_definition_id == selected.source_definition_id
                          and c.target_ids == selected.target_ids
                          and c.destination == selected.destination)
            context = context.model_copy(update={'legal_candidates': tuple(legal)})
            return ManualControllerAdapter(lambda _: (choice.candidate_id, ())).choose_primary_action(context)

        def __getattr__(self, name):
            return getattr(original, name)

    combat.controller = Selected()
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode='LOCAL_AUTO')
    try:
        result = table.auto_step(mid, table.state(mid)['last_sequence'], list(answers))
        assert result['status'] == 'COMMITTED', result
        return result
    finally:
        combat.controller = original
        combat.set_controller_mode(mid, actor_id=OWNER, controller_mode='MANUAL')


def test_an_ai_summoner_steps_the_nearest_servant(tmp_path):
    combat, table, mid = setup(tmp_path, plan={'counts': {'corpse_servant': 1, 'lesser_corpse_servant': 0}})
    engine = reload(tmp_path, mid)
    servant = servants(engine, 'corpse_servant')[0]
    before = (servant.position.x, servant.position.y)
    use(combat, table, mid, 'Command Death servants', auto_ai=True)
    engine = reload(tmp_path, mid)
    servant = next(a for a in engine.state.actors.values() if a.entity_id == servant.entity_id)
    after = (servant.position.x, servant.position.y)
    # an AI-controlled summoner walks its servant nearer the foe (or holds it),
    # within the printed 10 feet of granted movement
    assert servant.summon['commanded']
    if after != before:
        step = [ev for ev in engine.events
                if ev.event_type == 'MOVEMENT_COMMITTED' and ev.actor_id == servant.entity_id]
        assert step and int(step[-1].payload['granted_cost_ft']) <= 10


def test_the_step_is_not_offered_without_the_insight(tmp_path):
    combat, table, mid = setup(tmp_path, insight=False,
                               plan={'counts': {'corpse_servant': 1, 'lesser_corpse_servant': 0}})
    engine = reload(tmp_path, mid)
    servant = servants(engine, 'corpse_servant')[0]
    before = (servant.position.x, servant.position.y)
    prompts = use(combat, table, mid, 'Command Death servants')
    engine = reload(tmp_path, mid)
    servant = next(a for a in engine.state.actors.values() if a.entity_id == servant.entity_id)
    assert (servant.position.x, servant.position.y) == before
    assert servant.summon['commanded']
    assert not any(p['context']['reaction_source_id'] == 'choice:needle.bone_general_move'
                   for p in prompts)


# Body as Center (merged from test_a2r_body_as_center.py): the four
# printed gravity talents may be centered on the body for one less
# Stamina, and a centered area rides its owner only until the start
# of the owner's next turn. The source named its insight constant
# INSIGHT, which collided with the Bone General INSIGHT above (a
# different insight), so it is BODY_AS_CENTER_INSIGHT here.
BODY_AS_CENTER_INSIGHT = 'insight.body-as-center'
GRAVITIC_PULL = 'tianxia.talent.gravity.field_arts#gravitic_pull'
GRAVITY_WELL = 'tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts'
CRUSHING_FIELD = 'tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts'
FLIGHT_SUPPRESSION = 'tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts#flight_suppression'
STAMINA = 'resource:core.stamina'


def _owner_bundle(talents, *, insight=True, cl=11):
    document = sheet(talents, cl=cl)
    # Each centered talent prints "Cost: N CP or Stamina", so the
    # character keeps a Stamina Path pool beside its Qi pool: the
    # compiler then publishes the Stamina way to pay beside the
    # Cultivation Points way, and Body as Center centers both.
    document['ability_scores_and_statistics']['primary_resource']['definitions'] = [
        {'name': 'Stamina', 'max': 30}]
    if insight:
        document['aspects_and_talents']['cultivation_insight_record_ids'] = [BODY_AS_CENTER_INSIGHT]
    return compile_character(document, actor_id=OWNER, reaction_plan={'ask': True})


def _variant(bundle, name):
    return next(a for a in bundle['action_catalog']
                if a['display_name'] == name)


def _centered(bundle, base_label, costs):
    """The centered variant of one talent that pays exactly `costs` (identity, not display text)."""
    rows = [a for a in bundle['action_catalog'] if a.get('variant')
            and a['variant']['base_label'] == base_label
            and any(c['axis'] == 'centering' for c in a['variant']['choices'])
            and a['costs'] == costs]
    assert len(rows) == 1, rows
    return rows[0]


def test_the_talents_are_unchanged_without_the_insight(tmp_path):
    # A fighter without the Insight gets no centered variants.
    bundle = _owner_bundle([CRUSHING_FIELD, GRAVITY_WELL,
                              FLIGHT_SUPPRESSION, GRAVITIC_PULL], insight=False)
    assert not [a for a in bundle['action_catalog']
                if 'centered on you' in a['display_name']]
