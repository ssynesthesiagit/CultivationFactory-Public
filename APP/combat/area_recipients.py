"""An area's roster is the union of its effects. Each effect filters that roster."""
from .effect_harm import classify_effect
from .relation_models import is_foe, is_friend


ENEMIES = {"enemies_in_area", "chosen_enemies_in_area"}
ALLIES = {"ally", "allies", "allies_in_area"}


def effect_recipient_scope(row, inherited=None):
    scope = row.get("applies_to")
    return inherited if inherited and scope in (None, "target") else scope


def origin_shape_excludes_user(area):
    return area.get("shape") in {"cone", "line"} and not area.get("placed")


def trigger_who(effects):
    """Who can set off a repeated packet; individual rows still filter their subjects."""
    scopes = {row.get("applies_to") for row in effects}
    return "hostile" if scopes <= ENEMIES else "ally" if scopes <= ALLIES else "any"


def scoped_area(area, effects):
    """Geometry for targeting and AI. Benefits keep their own recipients in mixed areas."""
    if not area.get("size_ft"):
        return area
    payload = [r for r in effects or () if isinstance(r, dict) and r.get("applies_to") != "self"]
    harm = [r for r in payload if classify_effect(r, ignore_self=True) is True]
    if not harm:
        return area
    mixed = len(payload) != len(harm)
    scope = {"hostile": "hostile", "ally": "allies", "any": "all"}[trigger_who(harm)]
    include = mixed or any(r.get("applies_to") in {"creatures_in_area", "allies_in_area", "ally"}
                           and not r.get("exclude_self") for r in harm)
    return {**area, "recipients": "all" if mixed else scope, **({"harmful_recipients": scope} if mixed else {}),
            "include_self": include, "exclude_self": not include}


def harmful_effect_scope(area, effect, *, inherited=None):
    if area.get("size_ft"):
        return effect_recipient_scope(effect, inherited)


def harmful_area_subject_allowed(engine, actor, subject, area, effect, *, explicit_self=False,
                                 recipient_is_creature=True, inherited=None):
    if not area.get("size_ft") or effect.get("applies_to") == "self":
        return True
    own = recipient_is_creature and subject.entity_id == actor.entity_id
    if own and (origin_shape_excludes_user(area) or effect.get("exclude_self")):
        return False
    if own and explicit_self:
        return True
    scope = effect_recipient_scope(effect, inherited)
    if scope in ENEMIES:
        return is_foe(engine, actor, subject)
    if scope in ALLIES:
        return is_friend(engine, actor, subject)
    if scope == "other_creatures_in_area":
        return not own
    return True
