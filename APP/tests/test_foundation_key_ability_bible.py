"""Foundation typed rows match the pinned Bible's Path key ability (FOUNDKEY1).

The Bible is LAW (owner 2026-11-26). Three clauses were typed from older
Foundation wording instead:

- Ancient Desolate Sacred Body (Bible
  04_methods_and_foundations/02_foundations_rules_and_catalog.md:86-88)
  prints "your Path key ability modifier" for Golden Sea Guard, Saint-Body
  Rebuke and Refuse Heaven-Lock. Body Refining's key ability is Strength,
  Dexterity or Constitution, chosen once (01_cultivators_handbook/
  04_body_refining.md:7), so a STR or DEX Body Refiner must not read
  Constitution. The typed rows now use the ``key`` formula variable.
- Dragon-Wind Vessel, Storm-Marrow Guard (Bible :797) lists ten causes; the
  engine has cause ids for thunder, lightning and falling today, so the
  typed row's cause table holds exactly those three and the effect evidence
  quotes the Bible's full list.
- Red Lotus Cautery (Bible :264) adds Proficiency Bonus when you or the
  source is below half Hit Points; that clause is covered at the table in
  test_cautery_wounded_bonus.py.

These tests read the compiled bundle a character actually fights with, so a
re-typing that drops the Path key (or reintroduces a fixed ability) fails
here before any fight.
"""
import json
from pathlib import Path

from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.typed_amounts import static_bonus
from tests.h1_support import sheet
from tests.test_mgr_t14_ling_cautery_sum import seal_qualifying_attack
from tests.worker2_support import OWNER, FOE, fixture, candidate, settle, turn, reload

APP = Path(__file__).resolve().parents[1]
GUARD = 'foundation.ancient_desolate_sacred_body_v0_2C.golden_sea_guard'
LOCK = 'foundation.ancient_desolate_sacred_body_v0_2C.refuse_heaven_lock'
REBUKE = 'foundation.ancient_desolate_sacred_body_v0_2C.saint_body_rebuke'
STORM = 'foundation.dragon_wind_vessel_v0_2E.storm_marrow_guard'
CONSENT = 'reaction:typed.' + GUARD


def _sacred_sheet(key, *, str_score=18, con_score=8):
    """An Ancient Desolate owner whose Path key is ``key`` (STR by default)."""
    document = sheet([GUARD], key=key, foundation={
        'foundation_id': 'ancient_desolate_sacred_body_v0_2C', 'stage': 'Awakened',
        'resource': {'name': 'Golden Sea Pulse', 'resource_id': 'tianxia.resource.test',
                     'maximum': 1, 'current': 1}})
    document['identity']['proficiency_bonus'] = 2
    for row in document['ability_scores_and_statistics']['abilities']:
        if row['ability'] == 'STR':
            row['score'], row['modifier'] = str_score, (str_score - 10) // 2
        if row['ability'] == 'CON':
            row['score'], row['modifier'] = con_score, (con_score - 10) // 2
    return document


def _compiled(document):
    return compile_character(document, actor_id=OWNER, reaction_plan={'ask': True})


def test_golden_sea_guard_reads_the_path_key_not_constitution():
    # STR key (+4) against a Constitution modifier of -1: 2*PB + key = 8, while
    # the old hard-coded Constitution reading would give 4 - 1 = 3.
    bundle = _compiled(_sacred_sheet('STR'))
    [reaction] = [row for row in bundle['typed_reactions'] if row.get('feature_id') == GUARD]
    [effect] = reaction['effects']
    assert effect['formula'] == '2*pb+key'
    assert 'Path key ability modifier' in effect['evidence']
    assert static_bonus(effect, reaction['numbers']) == 2 * 2 + 4


def test_refuse_heaven_lock_reads_the_path_key_not_constitution():
    bundle = _compiled(_sacred_sheet('STR'))
    # The lock row compiles from the same sheet shape; read its numbers off
    # the Guard row (same compiled numbers) and evaluate the lock formula.
    [guard] = [row for row in bundle['typed_reactions'] if row.get('feature_id') == GUARD]
    assert static_bonus({'formula': 'pb+key'}, guard['numbers']) == 2 + 4
    authority = json.loads((APP / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text(encoding='utf-8'))
    lock = authority['mechanics'][LOCK]
    [effect] = lock['effects']
    assert effect['formula'] == 'pb+key'
    assert 'Path key ability modifier' in effect['evidence']


def test_no_foundation_row_hardcodes_an_ability_where_the_bible_prints_path_key():
    # Rule by pattern: every foundation.* typed row whose printed Bible clause
    # says "Path key ability modifier" must not carry a fixed-ability formula.
    import glob, re
    fixed = re.compile(r'\b(str|dex|int|wis|cha|con)\b')
    for path in sorted(glob.glob(str(APP / 'authority/typed_mechanics/reviewed_final.d/*.json'))):
        for key, row in (json.loads(Path(path).read_text(encoding='utf-8')).get('mechanics') or {}).items():
            if not key.startswith('foundation.'):
                continue
            for effect in row.get('effects') or []:
                if isinstance(effect, dict) and effect.get('formula'):
                    assert not fixed.search(str(effect['formula'])), (path, key, effect['formula'])


def test_saint_body_rebuke_has_no_rider_and_no_fixed_ability_amount():
    # FOUNDKEY1F1: the Rebuke clause is combat-automatable, so it must not sit
    # as a GM rider. The reviewed row stays empty and NEEDS-SYSTEM: a general
    # no_action own_hit cost gate (spend 1 earlier Golden Sea Pulse). The
    # generated authority keeps only the builder's own template riders beside
    # the empty effects; the Path key correction lives in the audit and
    # feature_blocks text instead.
    reviewed = json.loads((APP / 'authority/typed_mechanics/reviewed_final.d/tabik.json').read_text(encoding='utf-8'))
    row = reviewed['mechanics'][REBUKE]
    assert row.get('effects') == []
    assert 'riders' not in row
    authority = json.loads((APP / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text(encoding='utf-8'))
    rebuke = authority['mechanics'][REBUKE]
    assert rebuke['effects'] == []
    assert not any('Saint-Body Rebuke' in rider or 'the GM applies it' in rider
                   for rider in rebuke.get('riders') or [])


def test_storm_marrow_guard_cause_table_holds_the_engine_causes():
    # The Bible lists ten causes (:797); the engine names causes from the
    # pending packet (damage type, source id, pressure kind, source flags).
    # Only thunder, lightning and falling have engine ids today, so the table
    # holds exactly those three at 10 ft and nothing invented.
    authority = json.loads((APP / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text(encoding='utf-8'))
    storm = authority['mechanics'][STORM]
    [effect] = storm['modifier']['effects']
    assert effect['distance_ft_by_cause'] == {
        'thunder': 10, 'lightning': 10, 'system:combat.falling': 10}
    for cause in ('collision', 'forced-movement', 'pressure', 'wind', 'storm',
                  'breath weapon', 'anti-flight'):
        assert cause in effect['evidence'], cause


def test_golden_sea_guard_reduces_by_twice_pb_plus_str_key_at_the_table(tmp_path):
    # Table level: a STR-key Body Refiner (STR 18 -> +4, CON 8 -> -1) takes a
    # hostile hit with a prior Pulse held; the reduction is 2*2 + 4 = 8.
    def delivery(bundles):
        seal_qualifying_attack(bundles)
        # The compiled sheet already seeds one Golden Sea Pulse; it was not
        # generated by this hit, so the same-event hold does not block it.
        for b in bundles:
            b.pop('bundle_sha256', None)
            b['bundle_sha256'] = canonical_sha256(b)
    combat, table, mid = fixture(tmp_path, [], seed='MGR-T14-s0',
                                 owner_bundle=_compiled(_sacred_sheet('STR')),
                                 bundle_transform=delivery)
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Cautery qualifying attack',
           target=OWNER).candidate_id,
           {CONSENT: 'first'})
    engine = reload(tmp_path, mid)
    rows = [e.payload for e in engine.events if e.event_type == 'REACTION_RESOLVED'
            and e.source_definition_id == GUARD]
    assert rows and rows[-1]['reduction'] == 8
