"""Read-only inputs and a synthetic owner sheet for the fight-setup copy tests (SETUPA1F5).

The setup tests give the setup read-only inputs, so a write into a shared sheet, bundle or action raises.
The owner sheet is the checked-in synthetic Ashfall character from tests.test_zones with its ash records
widened to every Ashfall base ability and talent of the typed authority, so a compiled character has a real menu.
"""
from __future__ import annotations

import copy

from tests.test_zones import SHEET as _ZONE_SHEET

# One real skill row with a proficiency rank, so the compile emits both "skills" and
# "skill_proficiency": the whole-character test compares those two maps, and a comparison
# of two absent keys would prove nothing. The character has no skill rows otherwise.
_STATS = copy.deepcopy(_ZONE_SHEET["ability_scores_and_statistics"])
_STATS["skills"] = [{"skill": "Insight", "ability": "WIS", "bonus": 6,
                     "proficiency": "proficient", "proficiency_multiplier": 1}]

SHEET = {**copy.deepcopy(_ZONE_SHEET), "ability_scores_and_statistics": _STATS, "spheres_and_talents": {
    "sphere_record_ids": ["tianxia.sphere.ash"],
    "learned_talent_record_ids": [
        "ASH_BASE_ASHFALL", "ASH_BASE_CINDER_BRAND", "ASH_TAL_ASHEN_BURIAL", "ASH_TAL_CINDER_BURST",
        "ASH_TAL_CREMATION_PRISON", "ASH_TAL_DEEP_CINDER_BRAND", "ASH_TAL_RUINOUS_ASH",
        "ASH_TAL_SMOTHERING_CLOUD", "ASH_TAL_SOOT_IN_LUNGS"],
}}


class InputChanged(TypeError):
    """A setup step changed a shared input in place instead of copying what it changes."""


def _refuse(*_args, **_kwargs):
    raise InputChanged("fight setup changed a shared read-only input in place")


class _ReadOnlyDict(dict):
    __setitem__ = __delitem__ = __ior__ = popitem = clear = _refuse

    def update(self, *args, **kwargs):
        if args or kwargs:
            _refuse()

    def setdefault(self, key, default=None):
        if key in self:
            return self[key]
        _refuse()

    def pop(self, key, *default):
        if key not in self and default:
            return default[0]
        _refuse()

    def __deepcopy__(self, memo):  # a deep copy is an ordinary, writable dict
        out = memo[id(self)] = {}
        for key, value in self.items():
            out[key] = copy.deepcopy(value, memo)
        return out

    def __copy__(self):
        return dict(self)

    def __reduce_ex__(self, protocol):
        return dict, (dict(self),)


class _ReadOnlyList(list):
    __setitem__ = __delitem__ = __iadd__ = __imul__ = _refuse
    append = extend = insert = remove = pop = clear = sort = reverse = _refuse

    def __deepcopy__(self, memo):
        out = memo[id(self)] = []
        out.extend(copy.deepcopy(value, memo) for value in self)
        return out

    def __copy__(self):
        return list(self)

    def __reduce_ex__(self, protocol):
        return list, (list(self),)


def _read_only(value):
    if isinstance(value, dict):
        return _ReadOnlyDict({key: _read_only(item) for key, item in value.items()})
    if isinstance(value, list):
        return _ReadOnlyList(_read_only(item) for item in value)
    return value
