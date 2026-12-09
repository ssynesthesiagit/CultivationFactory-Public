"""Light's rule hooks (FD-19; the contract is docs/specs/LIGHTING_SPEC.md §5.1 and §5.3).

The model itself is combat/lighting.py: one level per square, one resolved level per viewer, no rules here. This
plug-in answers the two places a fight asks a question the model cannot answer on its own -- the sight checks Dim
Light makes harder -- and nothing else.

Hooks: ability_check_hazard_mode, ability_check_mode, search_mode, ai_light_policy. No state, no saved fields, no lock or choice-authority edits. A fight on
a map that declares no light and whose creatures carry none answers None to both, so every check resolves exactly as
its print says.
"""

from __future__ import annotations

from typing import Any

def darkness_maker(engine: Any, actor: Any, action: Any) -> dict[str, bool] | None:
    """Whether an owned ability makes Darkness (spec §9, §11 S4): its own typed data says the area it makes is darkness.

    The field is the area's typed ``visual.darkness`` -- the same field combat/zones.py ``_heavy`` reads on a zone's
    trigger_profile to treat an area as darkness (zones.py:1297), set at compile time by
    combat/factory_compiler.py ``_zone_visual`` (factory_compiler.py:3940). The answer is a pure read of the action's
    parameters (the compiled ``typed.zone_spec.visual``); the scan covers the whole tree, so a nested area spec is
    still classified by its own field. No typed field, no answer: None.
    """
    stack = [getattr(action, "parameters", None)]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            visual = item.get("visual")
            if isinstance(visual, dict) and visual.get("darkness"):
                return {"creates_darkness": True}
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return None


def _check_uses_sight(engine: Any, actor: Any) -> bool:
    """Explicitly nonvisual check provenance is not changed by dim light; unmarked checks use ordinary sight."""
    from ..check_context import current

    senses = current(engine, actor).get("senses")
    return not isinstance(senses, (list, tuple, set)) or not senses or "sight" in senses


def _dim_perception_answer(engine: Any, actor: Any, skill: Any) -> str | None:
    """The one Dim Light rule for a sight Perception check (spec §2.6, §5.3 row 8), shared by both check hooks."""
    if str(skill or "") != "Perception" or not _check_uses_sight(engine, actor):
        return None
    from .. import lighting

    return "DISADVANTAGE" if lighting.perception_mode(engine, actor) == "DISADVANTAGE" else None


def dim_sight_check(engine: Any, actor: Any, ability: str, skill: Any, against: Any, hazards: Any) -> str | None:
    """A Wisdom (Perception) check made from Dim Light is at Disadvantage (spec §2.6, §5.3 row 8).

    The caller has already named this check's hazards, and this answer joins them as one more printed contribution, so
    the ordinary combination and cancellation apply unchanged. Any other skill, Bright Light, and every map with no
    light data answer None.
    """
    return _dim_perception_answer(engine, actor, skill)


def dim_perception_check(engine: Any, actor: Any, ability: str, skill: Any, against: Any) -> str | None:
    """The same Dim Light rule for an ordinary sight Perception check that names no hazard (spec §2.6, §5.3 row 8).

    ability_check_hazard_mode runs only for a check that names hazards, so Analyze's Wisdom (Perception) roll, which
    supplies the target and no hazards, is answered here. check_modes unions the answers, so a check that gets both
    still resolves to one Disadvantage.
    """
    return _dim_perception_answer(engine, actor, skill)


def dim_search(engine: Any, actor: Any) -> str | None:
    """The same rule for the Search and Sweep actions (spec §5.3 row 9: stealth.search_modes).

    check_modes runs the hazard hook only for a check that names hazards, and an ordinary Search names none, so this
    is the documented seam that can answer for one without editing check_mode or check_modes.
    """
    from .. import lighting

    return "DISADVANTAGE" if lighting.perception_mode(engine, actor) == "DISADVANTAGE" else None
