"""Sky-Sovereign Incarnation: its printed Fly Speed 80 and Hover, held through a real table cast."""
from combat.flight import profile
from tests.worker2_support import FOE, OWNER, act, candidate, fixture, reload, sealed_native_attack, settle, turn

SKY_SOVEREIGN = 'TAL_AIR_SKY_SOVEREIGN_INCARNATION'
ARROW_TURNING = 'tianxia.talent.air.arrow_turning_breath_guard'


def test_sky_sovereign_incarnation_grants_fly_speed_and_hover_not_walking_speed(tmp_path):
    combat, table, mid = fixture(tmp_path, [SKY_SOVEREIGN], cl=17, owner_speed=30)
    settle(table, mid, candidate(combat, mid, 'Sky-Sovereign Incarnation').candidate_id)
    e = reload(tmp_path, mid)
    actor = e.state.actors[OWNER]
    assert profile(e, actor).speed_ft == 80 and profile(e, actor).hover is True
    assert e._effective_speed(actor) == 30


def test_sky_sovereign_arrow_turning_breath_is_free_once_per_round(tmp_path):
    # Printed (rules_text TAL_AIR_SKY_SOVEREIGN_INCARNATION): "You may use
    # Arrow-Turning Breath without spending your Reaction once per round."
    # Arrow-Turning Breath is a Reaction, so the grant is the reaction_economy
    # free row (combat/rules/feature_blocks.d/riders_c15.json), not a state
    # free_use sibling: a two-shot ranged hit in one round answers twice, the
    # Reaction is still there for the second shot, and only that second use
    # spends it.
    def delivery(bundles):
        sealed_native_attack(bundles[2], 'Hostile shot', range_ft=60, attack_bonus=100, attacks=2)

    combat, table, mid = fixture(tmp_path, [SKY_SOVEREIGN, ARROW_TURNING], cl=17, owner_speed=30,
                                 owner_ac=14, bundle_transform=delivery)
    settle(table, mid, candidate(combat, mid, 'Sky-Sovereign Incarnation').candidate_id)
    turn(table, mid, FOE)
    shot = candidate(combat, mid, 'Hostile shot', target=OWNER).candidate_id
    answers, seen = [], []
    result = act(table, mid, shot, answers)
    for _ in range(20):
        if result['status'] != 'REACTION_REQUIRED':
            break
        prompt = result['reaction']
        seen.append(prompt)
        answer = {**prompt['context'], 'selection': 'USE'}
        if prompt.get('choice'):
            answer['option_ids'] = [prompt['choice']['options'][0]['id']]
        answers.append(answer)
        result = act(table, mid, shot, answers)
    assert result['status'] == 'COMMITTED', result
    arrow_prompts = [p for p in seen if 'ARROW_TURNING' in str(p['context'].get('reaction_source_id') or '')]
    assert len(arrow_prompts) == 2, [p['context'].get('reaction_source_id') for p in seen]
    e = reload(tmp_path, mid)
    assert not any(getattr(a, 'display_name', None) == 'Arrow-Turning Breath (free)'
                   for a in e.action_catalog.values())
    resolved = [ev for ev in e.events if ev.event_type == 'REACTION_RESOLVED'
                and ev.source_definition_id == ARROW_TURNING and ev.actor_id == OWNER
                and (ev.payload or {}).get('pending_damage_reduction', 0) > 0]
    assert len(resolved) == 2, [(ev.event_type, ev.source_definition_id) for ev in e.events]
    # First use free (the second shot was still answered this round); the second
    # use spent the ordinary Reaction.
    assert e.state.actors[OWNER].reaction_available is False
