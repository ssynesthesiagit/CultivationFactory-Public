"""Body as Center: the four printed gravity talents may be
centered on the body for one less Stamina, and a centered area
rides its owner only until the start of the owner's next turn --
through CombatService, the session's execute_intent flow and a
cold reload."""
from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import (ALLY, FOE, OWNER, candidate, fixture,
                                    reload, settle, turn)
from tests.auto_worker1_support import cell_send, resolve

INSIGHT = 'insight.body-as-center'
GRAVITIC_PULL = 'tianxia.talent.gravity.gravitic_pull'
GRAVITY_WELL = 'TAL_GRAVITY_GRAVITY_WELL'
CRUSHING_FIELD = 'TAL_GRAVITY_CRUSHING_FIELD'
FLIGHT_SUPPRESSION = 'TAL_GRAVITY_FLIGHT_SUPPRESSION'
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
        document['spheres_and_talents']['cultivation_insight_record_ids'] = [INSIGHT]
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


