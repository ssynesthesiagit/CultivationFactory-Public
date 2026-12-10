"""Exact-value checks for the Abyssal Pressure Seal authority record.

Every expected value is read from the pinned Bible line (02_aspects_of_the_dao/79_water.md:106),
never quoted as a literal, so this file runs on the public export too. The shape checks live in
tests/test_mgr_t15_close_abyssal_pressure_seal_rb2.py.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEAL = 'TAL_WATER_ABYSSAL_PRESSURE_SEAL'
EXPIRY = ROOT / 'authority/typed_mechanics/reviewed_final.d/expiry_fixes.json'
BIBLE = ROOT / 'authority/bible/02_aspects_of_the_dao/79_water.md'


def _record():
    return json.loads(EXPIRY.read_text())['mechanics'][SEAL]


def _line():
    return next(line for line in BIBLE.read_text().splitlines()
                if 'Abyssal Pressure Seal' in line and line.lstrip().startswith('- **'))


def _save():
    return next(row for row in _record()['effects'] if row.get('type') == 'save')


def test_b1_seal_damage_is_the_printed_dice_and_types():
    line = _line()
    count, sides = (int(n) for n in re.search(r'`(\d+)d(\d+)`', line).groups())
    damage = next(row for row in _save()['on_fail'] if row.get('type') == 'damage')
    assert (damage['dice']['count'], damage['dice']['sides']) == (count, sides)
    printed = re.search(r'`\d+d\d+`\s*([A-Za-z/]+)', line).group(1)
    assert set(damage['damage_types']) == {word.lower() for word in printed.split('/')}


def test_b1_seal_restrained_repeats_and_silences():
    save = _save()
    restrained = next(row for row in save['on_fail'] if row.get('condition') == 'restrained')
    assert restrained['repeat_save']['ability'] == 'CON'
    assert any(row.get('condition') == 'silenced' for row in save['on_fail'])


def test_b1_seal_cost_range_and_duration_are_the_printed_ones():
    record = _record()
    assert record['cost'] == [[{'resource': 'cp', 'amount': 4, 'amount_formula': None}]]
    assert record['range'] == {'kind': 'feet', 'feet': 120}
    assert record['duration'] == {'kind': 'minutes', 'amount': 1, 'concentration': True}
    assert record['activation']['economy'] == 'action'
