"""Foundation typed rows read the Path key ability the pinned Bible prints (FOUNDKEY1).

Ancient Desolate Sacred Body prints the Path key ability modifier for Golden Sea
Guard, Saint-Body Rebuke and Refuse Heaven-Lock. Body Refining's key ability is
Strength, Dexterity or Constitution, chosen once, so a Strength or Dexterity
Body Refiner must not read Constitution. The typed rows use the `key` formula
variable. Dragon-Wind Vessel, Storm-Marrow Guard's cause table holds exactly the
three cause ids the engine has today (thunder, lightning, falling).

These checks read the authority and the reviewed rows only: formulas, numbers
and ids, which the public copy keeps. Checks that quote printed wording or
compile a reaction from its printed trigger live in
test_foundation_key_ability_printed.py, which stays private.
"""
import json
from pathlib import Path

from combat.typed_amounts import static_bonus

APP = Path(__file__).resolve().parents[1]
AUTHORITY = APP / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json'
GUARD = 'foundation.ancient_desolate_sacred_body_v0_2C.golden_sea_guard'
LOCK = 'foundation.ancient_desolate_sacred_body_v0_2C.refuse_heaven_lock'
REBUKE = 'foundation.ancient_desolate_sacred_body_v0_2C.saint_body_rebuke'
STORM = 'foundation.dragon_wind_vessel_v0_2E.storm_marrow_guard'


def _mechanics():
    return json.loads(AUTHORITY.read_text(encoding='utf-8'))['mechanics']


def test_golden_sea_guard_formula_reads_the_path_key_not_constitution():
    [effect] = _mechanics()[GUARD]['effects']
    assert effect['formula'] == '2*pb+key'
    # STR key (+4), Constitution (-1), PB 2: twice PB plus the key is 8, and
    # Constitution must not move it.
    assert static_bonus(effect, {'pb': 2, 'key_mod': 4, 'con_mod': -1}) == 2 * 2 + 4


def test_refuse_heaven_lock_formula_reads_the_path_key_not_constitution():
    [effect] = _mechanics()[LOCK]['effects']
    assert effect['formula'] == 'pb+key'
    assert static_bonus(effect, {'pb': 2, 'key_mod': 4, 'con_mod': -1}) == 2 + 4


def test_no_foundation_row_hardcodes_an_ability_where_the_bible_prints_path_key():
    # Rule by pattern: no foundation.* typed row in a reviewed file carries a
    # fixed-ability formula.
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
    # as a GM rider. The reviewed row stays empty and NEEDS-SYSTEM.
    reviewed = json.loads((APP / 'authority/typed_mechanics/reviewed_final.d/tabik.json').read_text(encoding='utf-8'))
    row = reviewed['mechanics'][REBUKE]
    assert row.get('effects') == []
    assert 'riders' not in row
    assert _mechanics()[REBUKE]['effects'] == []


def test_storm_marrow_guard_cause_table_holds_the_engine_causes():
    # The engine names causes by id. Only thunder, lightning and falling have
    # ids today, so the table holds exactly those three at 10 ft and nothing invented.
    [effect] = _mechanics()[STORM]['modifier']['effects']
    assert effect['distance_ft_by_cause'] == {
        'thunder': 10, 'lightning': 10, 'system:combat.falling': 10}
