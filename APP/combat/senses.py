"""Senses in a fight: Darkvision, Blindsight, Tremorsense, Scent, and the Aspects' own unique
senses ... so plain Darkness (Darkvision sees through) differs from Pure Darkness (Darkvision 5 ft, other senses halved);
hiding/Search/attack modes should read them.

A fighter's senses come from its compiled bundle (``bundle["senses"]``, written by combat/factory_compiler.py from the
records it owns and combat/rules/senses.json) and from abilities it is using now (a Sense condition, granted below
in this module). What each sense does here:

  Darkvision        sees through the Way of Darkness's plain Darkness within its range ("A creature with Darkvision can
                    see through this Darkness"); inside Pure Darkness only within 5 feet.
  Blindsight        sees within its range through darkness, smoke and fog, and sees a hidden or invisible creature.
  Truesight         sees within its range through magical darkness and sees a hidden or invisible creature.
  Spiritual Sense   works as Blindsight against living creatures (Spirit Awakening).
  Tremorsense, Spiritual Truesight   pinpoint (not sight): a Search finds a hidden creature in range with no roll
                    (proposed ruling, combat/rules/senses.json).
  Hearing           everybody's: tells the place of whoever is within 60 feet, neither hidden nor invisible, with nothing in between (``hears``).
  Bloodsense        observer-only authored blood facts; never grants targeting sight.
  Scent, Qi Sensing, Wicksight   kept and shown; no fight rule of their own.
Pure Darkness halves every sense but Darkvision for a creature inside it or looking at one inside it. No sense sees
through a wall that blocks sight (Total Cover): line of sight is still the grid's.

A sense an ability gives for a while (gain_sense) is held by whoever it was given to; the Way of Darkness's Meld is one.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any
from dataclasses import dataclass

from .concentration import concentrating_on
from .creature_types import matches
from .read_queries import pure, shared_query, memo, enumeration_cache, invariant_query
from .gate2_runtime_models import Position
from .space import point
from .shot_geometry import sight, sight_action
from .sight_lines import answers
from .terrain_occlusion import segment_clear
from types import SimpleNamespace
from .stealth import masked, veil
from .summons import owned_by

RULES_PATH = Path(__file__).resolve().parent / "rules" / "senses.json"
EARSHOT_FT = 60  # as far as an ordinary noise carries (Dungeon Master's Guide 2024, audible distance)
SENSE = "condition:typed.sense"      # a sense for a while (data: sense, range_ft, until_round, source, concentration)
MARTIAL_FOCUS = "resource:core.martial_focus"


@dataclass(frozen=True)
class Subject:
    """Ephemeral reference to an existing combat subject; never a second state store.

    ``source`` retains the identity/concealment-bearing source object (object,
    zone/effect owner, or actor). ``kind`` controls which existing adapter is
    authoritative; missing manifestation facts remain unknown.
    """
    kind: str
    key: str
    source: Any
    host: Any = None


def creature_subject(actor: Any) -> Subject:
    return Subject("creature", str(actor.entity_id), actor)


def object_subject(obj: Any) -> Subject:
    return Subject("object", str(getattr(obj, "object_id", "")), obj)


def assess(engine: Any, observer: Any, subject: Subject, *, purpose: str = "combat_sight") -> dict[str, Any]:
    """Evaluate only the requested permission through existing public adapters.

    The result keeps sight, exact location and presentation independent. It
    intentionally does not infer effect visibility from a visible host.
    """
    source = subject.source
    if subject.kind == "object":
        sight = perceives_object(engine, observer, source)
        location = sight
    elif subject.kind in {"effect", "mark", "signal"}:
        # A manifestation must provide its own perception probe. Never reveal
        # a concealed effect/mark merely because its caster or host is visible.
        probe = getattr(source, "perception_subject", None)
        sight = bool(probe is not None and perceives(engine, observer, probe))
        location = sight
    elif subject.kind == "cell":
        sight = perceives(engine, observer, source)
        location = sight
    elif subject.kind == "creature":
        sight = perceives(engine, observer, source, locate_concealed=(purpose != "visual_sight"),
                          sight_only=purpose == "visual_sight")
        location = (sight or observer is source or pinpoints(engine, observer, source)
                    or getattr(observer, "team_id", None) == getattr(source, "team_id", object()))
    else:
        raise ValueError(f"unsupported perception subject kind: {subject.kind}")
    allowed = sight if purpose in {"combat_sight", "visual_sight"} else location
    return {"subject": subject.key, "purpose": purpose, "allowed": bool(allowed),
            "sight": bool(sight), "location": bool(location),
            "rejection": None if allowed else "You cannot perceive that from here."}


@lru_cache(maxsize=1)
def rules() -> dict[str, Any]:
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


def _range(row: dict[str, Any], cl: int) -> int:
    if row.get("range_by_cl"):
        return next((int(feet) for low, high, feet in row["range_by_cl"] if int(low) <= cl <= int(high)), 0)
    return int(row.get("range_ft") or 0)


def compile_grants(owned_ids: list[str], cl: int, own: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The bundle's senses: every always-on (or Martial Focus) sense its records give, and its body's ``own``. None when it has none."""
    table = rules()
    owned = list(dict.fromkeys(owned_ids))
    rows = list(own or ())
    for record in owned:
        grant = (table.get("grants") or {}).get(record)
        if not grant or grant.get("when") == "active":
            continue
        for row in grant.get("senses") or []:
            rows.append({"feature_id": record, "sense": row["sense"], "range_ft": _range(row, cl), "when": grant.get("when") or "always",
                         **{key: row[key] for key in ("or_add_ft", "against_kinds") if row.get(key)}})
    gm = {record: note for record, note in (table.get("gm") or {}).items() if record in owned}
    if not rows and not gm:
        return None
    return {"rows": rows, **({"gm": gm} if gm else {})}


def _bundle(engine: Any, actor_id: str) -> dict[str, Any]:
    cache = engine.__dict__.setdefault("_sense_bundles", {})
    if actor_id not in cache:
        bundle = next((row for row in getattr(engine, "typed_bundle_documents", ()) or () if row.get("actor_id") == actor_id), None)
        if bundle is None:
            # A summoned creature's own bundle rides its summoner's ("summons" rows, combat/summons.py):
            # its senses are read the same way, so a creature with Darkvision in its data row sees by it.
            bundle = next((row for doc in getattr(engine, "typed_bundle_documents", ()) or ()
                           for row in doc.get("summons") or () if row.get("actor_id") == actor_id), None)
        cache[actor_id] = (bundle or {}).get("senses") or {}
    return cache[actor_id]


# ------------------------------------------------------------------------------------------------ its senses now
def of(engine: Any, actor: Any, *, unrestricted_only: bool = False, seen: Any = None) -> dict[str, dict[str, Any]]:
    """Best live range per sense; unrestricted_only excludes creature-qualified grants before merging.

    The default preserves the existing perception query. Effect-immunity readers
    can request general sight without a restricted grant masking an ordinary one.
    """
    info = _bundle(engine, actor.entity_id)
    plain: dict[str, int] = {}
    adds: dict[str, list[tuple[int, int]]] = {}
    against: dict[str, list[str]] = {}
    rows = list(info.get("rows") or [])
    for condition in actor.conditions.values():
        rule = condition.data.get("rule") or {}
        if material := rule.get("on_material"):
            from .terrain_materials import query
            if not any(r["material"] == material for r in query(engine, actor.position)):
                continue
        if rule.get("sense_origin"):
            plain |= {sense: 0 for sense in rule["senses"] if sense not in plain}  # from another square: ``reach``
        else:
            rows += [{"sense": sense, "range_ft": feet} for sense, feet in (rule.get("senses") or {}).items()]
        if condition.condition_id == SENSE:
            data = condition.data or {}
            required = data.get("requires_condition")
            if required:
                state = data.get("requires_condition_data") or {}
                live = any(c.condition_id == required and
                           all((c.data or {}).get(key) == value for key, value in state.items())
                           for c in actor.conditions.values())
                if not live:
                    continue
            if data.get("concentration") and not concentrating_on(engine.state.actors.get(condition.source_actor_id, actor), data.get("source")):
                continue
            source = str(data.get("source") or condition.source_definition_id)
            action = engine.action_catalog.get(source)
            typed_source = ((action.parameters or {}).get("typed") or {}) if action is not None else {}
            rows.append({"feature_id": str(typed_source.get("option_of") or typed_source.get("source") or source),
                         "sense": data.get("sense"), "range_ft": int(data.get("range_ft") or 0), "when": "active",
                         **({"or_add_ft": int(data["or_add_ft"])} if data.get("or_add_ft") else {}),
                         **({"against_conditions": list(data["against_conditions"])} if data.get("against_conditions") else {}),
                         **({"against_kinds": list(data["against_kinds"])} if data.get("against_kinds") else {})})
    for row in rows:
        if unrestricted_only and row.get("against_conditions"):
            continue
        if row.get("against_kinds") and (unrestricted_only or not is_creature(seen) or not matches(seen, row["against_kinds"])):  # Ghost Sight: only spirits and the dead
            continue
        when = row.get("when") or "always"
        if when == "echolocation":
            from .speech import silenced
            from .typed_executor import cant_hear
            if cant_hear(actor) or silenced(actor):
                continue
        if when == "martial_focus" and actor.resources.get(MARTIAL_FOCUS, 0) < 1:
            continue
        sense, feet = str(row.get("sense") or ""), int(row.get("range_ft") or 0)
        if not sense or feet <= 0:
            continue
        if row.get("against_conditions"):
            against[sense] = list(row["against_conditions"])  # a limited sense (Fruiting Body of the Dream)
        if row.get("or_add_ft"):
            adds.setdefault(sense, []).append((feet, int(row["or_add_ft"])))
        else:
            plain[sense] = max(plain.get(sense, 0), feet)
    lost = {name for c in actor.conditions.values() for name in ((c.data or {}).get("rule") or {}).get("loses_senses") or ()}
    out = {}
    for sense in sorted({*plain, *adds} - lost):
        feet = plain.get(sense, 0)
        for granted, extra in adds.get(sense, []):
            feet = feet + extra if feet else granted  # "If the target already possesses Darkvision, increase its range by 30 feet instead"
        out[sense] = {"range_ft": max(0, feet), **({"against_conditions": against[sense]} if sense in against else {})}
    return out


def pure_zone(zone: Any) -> bool:
    """Whether this area is Pure Darkness, which plain Darkvision does not see through at all (public: the light model
    asks it to decide whether a Darkvision range has to be measured square by square, combat/lighting.py _darkvision)."""
    return (rules().get("pure") or {}).get("talent", "Pure Darkness") in (zone.trigger_profile.get("talents") or [])


def pure_zones(engine: Any) -> tuple[Any, ...]:
    """The areas of Pure Darkness on the table."""
    from . import zones

    return shared_query(engine, ("senses.pure_zones",), lambda: tuple(zone for zone in zones.typed_zones(engine) if pure_zone(zone)))


def _pure_around(engine: Any, viewer: Any, seen: Any) -> bool:
    from . import zones

    areas = shared_query(engine, ("pure_areas", id(viewer)), lambda: tuple(
        area for area in pure_zones(engine) if not zones.unharmed_by(area, viewer)), refs=(viewer,))
    return bool(areas) and (shared_query(engine, ("pure_viewer", id(viewer), point(viewer.position)),
                                         lambda: any(zones._inside(engine, viewer, area) for area in areas), refs=(viewer,))
                             or any(zones._inside(engine, seen, area) for area in areas))


def reach(engine: Any, viewer: Any, sense: str, seen: Any, *, zone: Any = None,
          unrestricted_only: bool = False) -> int:
    """How far this sense of the viewer reaches toward ``seen``: Pure Darkness around either of them cuts Darkvision to
    5 feet and halves the others."""
    if sense == "spiritual_sense" and getattr(seen, "perception_cell", False):
        return 0  # Spiritual Sense perceives creatures, not empty terrain.
    from .typed_executor import condition_rules

    if seen.conditions and any(rule.get("undetectable") for rule in condition_rules(seen)):
        return 0  # no sense but ordinary sight has it
    from .zones import unharmed_by
    pure = _pure_around(engine, viewer, seen) if zone is None else pure_zone(zone) and not unharmed_by(zone, viewer)
    if getattr(seen, "perception_cell", False):
        # One bare square is like the next: only the Pure Darkness around it tells them apart.
        key = ("senses.reach", id(viewer), sense, unrestricted_only, pure)
        own = shared_query(engine, key, lambda: _reach(engine, viewer, sense, seen, pure, unrestricted_only), refs=(viewer,))
    else:
        own = _reach(engine, viewer, sense, seen, pure, unrestricted_only)
    if zone is None and any(rule.get("sense_origin") and engine.grid.distance_ft(viewer.position.model_copy(update=rule["sense_origin"]), seen.position)
                            <= rule["senses"].get(sense, -1) // (1 + pure) for rule in condition_rules(viewer)):
        return max(own, engine._distance_actor_to_actor(viewer, seen))  # it senses from another square
    return own


def _reach(engine: Any, viewer: Any, sense: str, seen: Any, pure: bool, unrestricted_only: bool) -> int:
    row = of(engine, viewer, unrestricted_only=unrestricted_only, seen=seen).get(sense)
    if not row:
        return 0
    if row.get("against_conditions") and not any(condition.condition_id in row["against_conditions"] for condition in seen.conditions.values()):
        return 0
    feet = int(row["range_ft"])
    if pure:
        if sense == "darkvision":
            feet = min(feet, int((rules().get("pure") or {}).get("darkvision_ft") or 5))
        else:
            feet //= 2
    return feet


def false_images(engine: Any, viewer: Any, who: Any) -> bool:
    """Whether this viewer cannot tell the true body of ``who`` from the images around it: a state of ``who`` says
    {"false_images": <the mark each image is counted by>}, one is left, and neither Truesight nor Blindsight of the
    viewer reaches it, nor does it see through illusions (rule ``sees_through_illusions``)."""
    from .typed_executor import bears_mark, condition_rules

    return any(bears_mark(who, who.entity_id, rule["false_images"]) for rule in condition_rules(who) if rule.get("false_images")) \
        and not sees_true_body(engine, viewer, who) and not any(rule.get("sees_through_illusions") for rule in condition_rules(viewer))


def sees_true_body(engine: Any, viewer: Any, who: Any) -> bool:
    """Whether this viewer's Truesight or Blindsight reaches ``who``."""
    return any(_within(engine, viewer, who, reach(engine, viewer, sense, who)) for sense in ("truesight", "blindsight"))


def _within(engine: Any, viewer: Any, seen: Any, feet: int) -> bool:
    return feet > 0 and engine._distance_actor_to_actor(viewer, seen) <= feet


def _kinds() -> dict[str, dict[str, Any]]:
    return rules().get("kinds") or {}


def perception_senses(engine: Any, viewer: Any, seen: Any, *, sight_only: bool = False) -> dict[str, dict[str, Any]]:
    """Filter live senses for visual presentation without changing combat sight.

    Blindsight and Spiritual Sense count as combat sight by the printed rules,
    but locate creatures without ordinary vision. Visual enhancements such as
    Darkvision and Truesight remain subject to their existing range/area policy.
    """
    available = of(engine, viewer, seen=seen)
    if not sight_only:
        return available
    return {sense: row for sense, row in available.items()
            if (_kinds().get(sense) or {}).get("sight")
            and sense not in ("blindsight", "spiritual_sense")}


def pierces(engine: Any, zone: Any, viewer: Any, seen: Any, *, sight_only: bool = False) -> bool:
    """Whether the viewer's senses see ``seen`` through this area of darkness or heavy obscurement (combat/zones.py
    _blocks): Darkvision through the Way of Darkness's Darkness, Truesight through magical darkness, Blindsight through
    both and through smoke or fog -- each within its range."""
    # How far they see through it is one fact for every square a creature might stand on.
    key = ("pierces", id(viewer), id(zone), seen.entity_id, getattr(seen, "perception_cell", False), tuple(seen.conditions), sight_only)
    return _within(engine, viewer, seen, shared_query(engine, key, lambda: _pierced_ft(engine, zone, viewer, seen, sight_only), refs=(viewer, zone)))


def _pierced_ft(engine: Any, zone: Any, viewer: Any, seen: Any, sight_only: bool) -> int:
    from .typed_executor import condition_rules
    senses = perception_senses(engine, viewer, seen, sight_only=sight_only)
    profile = zone.trigger_profile
    darkness = bool((profile.get("visual") or {}).get("darkness"))
    named = str(profile.get("name") or "") in ((rules().get("darkvision_sees_through") or {}).get("names") or [])
    feet = max((rule["see_through_ft"] for rule in condition_rules(viewer)
                if str(profile.get("name", "")).lower() in (rule.get("see_through") or ())), default=0)
    for sense in senses:
        through = set((_kinds().get(sense) or {}).get("through") or [])
        if ("darkness" in through and darkness) or ("darkness_named" in through and darkness and named) or \
                ("obscured" in through and profile.get("obscured") == "heavy"):
            feet = max(feet, reach(engine, viewer, sense, seen, zone=zone))
    return feet


def pierces_wall(engine: Any, zone: Any, viewer: Any, seen: Any, *, sight_only: bool = False) -> bool:
    """A wall that hides without blocking (Wall of Smoke, Wall of Darkness, Monsoon Wall): Blindsight within range sees
    through any of them, Darkvision and Truesight through a wall of the Way of Darkness's Darkness."""
    senses = perception_senses(engine, viewer, seen, sight_only=sight_only)
    if not senses:
        return False
    material = str((zone.trigger_profile.get("wall") or {}).get("material") or (zone.trigger_profile.get("visual") or {}).get("material") or "")
    darkness = material == "darkness" or bool((zone.trigger_profile.get("visual") or {}).get("darkness"))
    for sense in senses:
        through = set((_kinds().get(sense) or {}).get("through") or [])
        fits = "obscured" in through or (darkness and ("darkness" in through or "darkness_named" in through))
        if fits and _within(engine, viewer, seen, reach(engine, viewer, sense, seen)):
            return True
    return False


def sees_hidden(engine: Any, viewer: Any, seen: Any) -> bool:
    """Whether a qualifying sense detects concealment, subject to range and intervening obscurement."""
    return perceives(engine, viewer, seen, locate_concealed=True)


def _condition_query_key(actor: Any) -> tuple[Any, ...]:
    """The conditions it stands under: a pass only reads, and holds the creature, so each row stands for its contents."""
    return tuple((condition_id, id(condition)) for condition_id, condition in actor.conditions.items())


def _footprint_query_key(engine: Any, actor: Any) -> tuple[Any, ...]:
    """Include the projected occupied cells because perception rays use actor footprints."""
    cells = engine._actor_cells(actor)
    return tuple(sorted((int(x), int(y)) for x, y in cells))


def _cells_key(cells: Any) -> tuple:
    """The squares of a body as a key: a footprint cell (x, y) is the same ray endpoint as (x, y, 0). A body always lists its squares in one order."""
    return tuple(map(point, cells))


@pure
def perceives(engine: Any, viewer: Any, seen: Any, *, locate_concealed: bool = False,
              sight_only: bool = False) -> bool:
    """Shared table perception decision for sight and special senses.

    Sight needs line of sight, an unblinded viewer, and the engine's area and
    obscuring-wall visibility. Blindsight and Spiritual Sense work while
    Blinded; senses that find Hidden or Invisible creatures must also reach them
    and obey the engine's endpoint-area and intervening-wall policy. Deafened affects hearing,
    not these visual senses.

    ``sight_only`` excludes nonvisual senses throughout concealment, blindness,
    endpoint areas and intervening walls. It is an opt-in presentation query;
    the default keeps all existing combat perception permissions.

    Candidate enumeration asks this same question for every sampled square and
    every option root of one ability. One candidate pass shares the answer for
    one unchanged pair of projected creatures, keyed by their identities,
    squares, condition ids and the ability whose shot sees its own way (shot_geometry.sight_action). Outside a pass every call computes afresh.
    """
    if any((limit := c.data.get("rule", {}).get("sight_ft")) and not _within(engine, viewer, seen, limit) for c in viewer.conditions.values()):
        return False
    if getattr(engine, "sight_limit", None) and not _within(engine, viewer, seen, engine.sight_limit):
        return False
    if any(c.data.get("suspended") for c in viewer.conditions.values()):
        return False
    if enumeration_cache(engine) is None:
        # No candidate pass to share into: the key below would be built and thrown away
        # (invariant_query computes afresh without a cache), and building it json-dumps
        # both creatures' condition data on every call. Presentation reads (fog
        # perception) ask thousands of times per read.
        return (_perceives(engine, viewer, seen, locate_concealed=locate_concealed, sight_only=sight_only)
                or _through_creatures(engine, viewer, seen, locate_concealed, sight_only))
    # A shot's own way round a corner leads to a creature. Synthetic cell probes ("can this square be seen?") have no
    # creature target, so their answer is independent of which ability asked.
    cell_probe = str(seen.entity_id) == 'perception:cell'
    viewer_key = (id(viewer), viewer.entity_id, viewer.position.x, viewer.position.y,
                  viewer.position.z, bool(viewer.active),
                  _condition_query_key(viewer), _footprint_query_key(engine, viewer))
    # A square probe is rebuilt per call but carries exactly its position,
    # active/conditions/summon/perception_cell (senses.PROBE_FIELDS), so its
    # content is the key: the same square asked by another ability shares it.
    seen_key = (getattr(seen, 'face', (seen.position.x, seen.position.y, seen.position.z)) if cell_probe else
                (id(seen), seen.entity_id, seen.position.x, seen.position.y, seen.position.z,
                 bool(seen.active),
                 _condition_query_key(seen), _footprint_query_key(engine, seen),
                 str(getattr(seen, 'summon', None))))
    key = ('perceives', viewer_key, seen_key, locate_concealed, sight_only,
           None if cell_probe else sight_action(engine, viewer))
    return invariant_query(engine, key,
                           lambda: _perceives(engine, viewer, seen,
                                              locate_concealed=locate_concealed,
                                              sight_only=sight_only),
                           refs=(viewer, seen)) or _through_creatures(engine, viewer, seen, locate_concealed, sight_only)


def _through_creatures(engine: Any, viewer: Any, seen: Any, locate_concealed: bool, sight_only: bool) -> bool:
    """A state's rule "sees_from": the viewer also perceives, with its own senses, from the place of each of its creatures of that group
    ("eyes_away": and does not see through its own eyes meanwhile), or what is inside each of its areas of that name."""
    from . import zones

    from .living_sources import rules_for
    for held in viewer.conditions.values():
        if family := held.data.get("share_family_senses"):
            for eye in owned_by(engine, viewer.entity_id, family):
                if eye.active and eye is not seen and (held.data.get("all_senses") or
                        not sight_only and _within(engine, eye, seen, reach(engine, eye, held.data["sense"], seen))):
                    if _perceives(engine, eye, seen, locate_concealed=locate_concealed, sight_only=sight_only, through=True):
                        return True
    if any(held.data.get("rule", {}).get("cloud_senses") for held in viewer.conditions.values()):
        rules = rules_for(engine, viewer)
        if rules.get("cloud_origins") and any(
                _perceives(engine, viewer.model_copy(update={"position": cell}), seen,
                           locate_concealed=locate_concealed, sight_only=sight_only, through=True)
                for zone in zones.owned(engine, viewer, rules["call_area"]) for cell in zone.affected_cells):
            return True
    return any(_perceives(engine, viewer.model_copy(update={"position": place}), seen,
                          locate_concealed=locate_concealed, sight_only=sight_only, through=True)
               for held in viewer.conditions.values() if (named := ((held.data or {}).get("rule") or {}).get("sees_from"))
               for place in (*(eye.position for eye in owned_by(engine, viewer.entity_id, named) if eye.active and eye is not seen),
                             *(zone.center for zone in zones.owned(engine, viewer, named) if engine._in_zone(seen, zone))))


def exposed(engine, viewer, seen):
    return any(held.data.get("rule", {}).get("exposed_to_team") and engine.state.actors[held.source_actor_id].team_id == viewer.team_id
               for held in seen.conditions.values())


def _perceives(engine: Any, viewer: Any, seen: Any, *, locate_concealed: bool = False,
               sight_only: bool = False, through: bool = False) -> bool:
    # Position/footprint queries (reaction teleport destinations) copy the actor
    # and retain its id. Only the actual actor object is a self-target here.
    if not engine._looks_on(viewer) or not engine._on_battlefield(seen):
        return False
    if not viewer.active or viewer is seen:
        return False
    if engine.labyrinth:
        sight = engine.divine_sight(viewer, seen)
        if sight is not None:
            return sight
    if not physical_sight(engine, viewer, seen):
        return False
    from . import zones

    hidden_ids = set(rules().get("hidden_conditions") or [])
    blinded_ids = set(rules().get("blinded_conditions") or [])
    # A viewer-specific suppression removes only those condition instances.
    # Keep the same ownership rules as attack modes; walls, area visibility and
    # the viewer's own blindness still apply independently below.
    # Innate senses are checked below. Their derived masks call perception,
    # so query only plug-in suppression here to avoid recursion on Hidden.
    masked = plugin_condition_masks(engine, viewer, seen, sight_only=sight_only).get(seen.entity_id, set())
    target_hidden = any(iid not in masked and c.condition_id in hidden_ids
                        for iid, c in seen.conditions.items())
    viewer_blinded = any(c.condition_id in blinded_ids for c in viewer.conditions.values()) \
        or not through and any(((c.data or {}).get("rule") or {}).get("eyes_away") for c in viewer.conditions.values())
    if any(((c.data or {}).get("rule") or {}).get("blind_to_source") and c.source_actor_id == seen.entity_id for c in viewer.conditions.values()) and (
            sight_only or not any(_within(engine, viewer, seen, reach(engine, viewer, sense, seen)) for sense in ("truesight", "blindsight", "spiritual_sense"))):
        return False
    available = perception_senses(engine, viewer, seen, sight_only=sight_only)

    if viewer_blinded:
        if sight_only:
            return False
        return any(sense in (("blindsight",) if getattr(seen, "perception_cell", False)
                             else ("blindsight", "spiritual_sense"))
                   and _within(engine, viewer, seen, reach(engine, viewer, sense, seen))
                   for sense in available)

    from . import lighting

    # A square the viewer cannot see into is no sight target at all: the light model says Heavily Obscured, and only a
    # sense that sees through darkness lets the creature act anyway (docs/specs/LIGHTING_SPEC.md §2.5, §4.1 step 7).
    # Darkness, smoke and fog areas keep their own route below, so this adds unlit squares rather than re-deciding them.
    laid_bare = any(c.source_actor_id == viewer.entity_id and "obscured" in (((c.data or {}).get("rule") or {}).get("no_benefit_from") or ())
                    for c in seen.conditions.values())
    if not laid_bare and lighting.creature_heavily_obscured(engine, viewer, seen) and not _sees_into_dark(engine, viewer, seen, available):
        return False

    if locate_concealed and target_hidden:
        kinds = [sense for sense in available if (_kinds().get(sense) or {}).get("sees_hidden")]
        return (not zones.hidden_from(engine, viewer, seen, sight_only=sight_only)
                and any(_within(engine, viewer, seen, reach(engine, viewer, sense, seen)) for sense in kinds))

    if not laid_bare and zones.hidden_from(engine, viewer, seen, sight_only=sight_only):
        return False
    invisible = any(iid not in masked and c.condition_id == "condition:typed.invisible"
                    for iid, c in seen.conditions.items())
    if invisible and not exposed(engine, viewer, seen) or veil(engine, viewer, seen):
        kinds = [sense for sense in available if (_kinds().get(sense) or {}).get("sees_hidden")]
        return any(_within(engine, viewer, seen, reach(engine, viewer, sense, seen)) for sense in kinds)
    return True


def _sees_into_dark(engine: Any, viewer: Any, seen: Any, available: dict[str, dict[str, Any]]) -> bool:
    """Whether a sense that sees through darkness or obscurement -- Blindsight, Truesight, Spiritual Sense -- reaches
    this square. Such a sense does not change the light level; it lets the creature act anyway (spec §2.8)."""
    for sense in available:
        through = set((_kinds().get(sense) or {}).get("through") or ())
        if "darkness_ordinary" in through:
            return True  # ordinary (unlit) darkness only, with no printed range: pierces() never matches this token
        if not (through & {"darkness", "obscured"}):
            continue
        if _within(engine, viewer, seen, reach(engine, viewer, sense, seen)):
            return True
    return False


def sees_into_dark(engine: Any, viewer: Any, seen: Any) -> bool:
    """Public form of _sees_into_dark for callers asking one viewer about one creature (combat/zones.py attack modes)."""
    return _sees_into_dark(engine, viewer, seen, perception_senses(engine, viewer, seen))


def physical_sight(engine: Any, viewer: Any, seen: Any) -> bool:
    """A clear ray, or a sense that sees through walls and reaches this far."""
    return _sight_ray(engine, viewer, seen) or any(
        "walls" in ((_kinds().get(sense) or {}).get("through") or ()) and _within(engine, viewer, seen, reach(engine, viewer, sense, seen))
        for sense in of(engine, viewer))


def _sight_ray(engine: Any, viewer: Any, seen: Any) -> bool:
    """Perception ray from the creature's real position, including altitude.

    Shared by terrain probes, creature perception and sight-independent senses.
    Effect origins never move the viewer's eyes. Explicit source-backed
    projectile sight routes retain their scoped attack exception; ordinary fog
    and AI knowledge queries have no attack route. Empty-cell probes retain
    their requested z; finite terrain and
    object spans are resolved by the grid's common line-of-sight geometry.
    """
    alternate = sight(engine, viewer, seen)
    if alternate is not None:
        return alternate
    if (getattr(seen, 'perception_cell', False) and viewer.position.z
            and not getattr(seen, 'near_side', False)):
        # An airborne floor/surface probe sees the actual surface, rather than
        # the near face of an obstacle occupying its target square: a wall's or
        # object's interior stays unlit. A walk-through screen
        # is not an interior - a creature can stand in it - so screens=True
        # keeps the near-face exemption for those spans only, the same answer
        # grid.line_of_sight gives the ground fog. Creature rays retain their
        # endpoint/volume policy. Use physical base-altitude origins, not a
        # rounded voxel or a scoped projectile origin.
        origins = engine._actor_cells(viewer)
        endpoint = getattr(seen, 'surface_position', seen.position)
        return any(segment_clear(engine.grid, Position(x=x, y=y, z=viewer.position.z),
                                 endpoint, screens=True)
                   for x, y in origins)
    elevated = viewer.position.z or seen.position.z or engine.grid.finite_heights
    cells = engine._actor_volume if elevated else engine._actor_cells
    target = (seen.position,) if getattr(seen, "perception_cell", False) else cells(seen)
    viewer_cells = cells(viewer)
    # One ray serves every sight question between the same two cell sets in a pass:
    # _perceives casts it, then the lighting check, the ordinary-sight re-ask and the
    # nonvisual-sense re-ask cast it again (over half the raycasts in a table read
    # were repeats). The grid call is pure for fixed cell sets
    # inside a pass, so shared_query can hand the one answer to all of them.
    key = ('senses.physical_sight', _cells_key(viewer_cells), _cells_key(target))
    return shared_query(engine, key, lambda: engine.grid.line_of_sight_between_cell_sets(
        viewer_cells, target))


def learn_space(ctx, row):
    """A single observation stays at that square when the subject moves."""
    from .target_knowledge import learn
    from .event_filters import _in_state
    e, actor = ctx.engine, ctx.actor
    if feet := row.get("listeners_ft"):
        listeners = [a for a in e.state.actors.values() if a.active and a is not actor
                     and _within(e, a, actor, feet) and _in_state(e, actor, a, "hearing")]
        if listeners:
            learn(e, listeners, actor)
    else:
        learn(e, [actor], ctx.target)


def seen_enemies(engine, scout):
    from .relation_models import opposed
    return {a.entity_id: a.display_name for a in engine.state.actors.values()
            if a.active and opposed(scout, a) and sees_hidden(engine, scout, a)}


def share_sighting(ctx, row):
    from . import save_context, speech, typed_executor
    e, caller, scout = ctx.engine, ctx.actor, ctx.target
    foes = seen_enemies(e, scout)
    chosen, = save_context.pick(e, caller, "sighting", ctx.action.display_name, list(foes), labels=foes, subject=scout, optional=False)
    for speaker in (caller, scout):
        speech.announce(e, speaker, ctx.source, ctx.action.display_name)
    hearers = [a.entity_id for a in e.state.actors.values() if a.team_id == caller.team_id
               and _within(e, caller, a, row["range_ft"]) and speech.can_hear_from(e, scout, a)]
    typed_executor.state(ctx.on_hit_context(e.state.actors[chosen]), {**row, "name": "reported_position", "applies_to": "target",
                         "rule": {"witness": scout.entity_id, "hearers": hearers}})


def ringing_items(engine, bearer):
    from . import armour, carry, typed_executor
    quiet = {r["silent_item"] for r in typed_executor.condition_rules(bearer) if "silent_item" in r}
    return {i["key"]: i["name"] for i in (carry.carrying_of(engine, bearer.entity_id) or {}).get("items", ())
            if (i.get("weapon_action") or armour.is_worn_body_armor(i)) and carry.is_metal(i["item_id"])
            and i.get("material_id") not in carry._not_metal() and i["key"] not in quiet
            and carry.item_location(engine, bearer, i)[0] == bearer.entity_id}


def silence_item(ctx, row):
    from . import save_context, typed_executor
    items = ringing_items(ctx.engine, ctx.target)
    item, = save_context.pick(ctx.engine, ctx.actor, "silence_item", ctx.action.display_name, list(items),
                              labels=items, subject=ctx.target, optional=False)
    typed_executor.state(ctx, {**row, "name": "silent_item", "applies_to": "target", "rule": {"silent_item": item}})


def pinpoints(engine: Any, viewer: Any, seen: Any) -> bool:
    """Whether a sense that pinpoints (Tremorsense, Spiritual Truesight) reaches ``seen``, or it bears an effect of the viewer's
    whose rule says ``traced`` (its place is known to them within that many feet), or it stands in an area of the viewer's own
    that a rule of its conditions listens to (``pinpoints_in``: the area's name), or an ally that bears the
    viewer's state ``spotter`` (named by a rule of the viewer's own conditions) sees it, or the viewer bears an effect of
    its making that says ``knows_giver``, or the viewer hears it."""
    from .event_filters import _in_state
    from .typed_executor import condition_rule_instances, condition_rules

    if not is_creature(seen) or not engine._looks_on(viewer) or not engine._on_battlefield(seen):
        return False
    from . import zones
    for zone in engine.state.zones.values():
        if not zone.active:
            continue
        for pair in zone.trigger_profile.get("profile", {}).get("pinpoints", ()):
            if all((spec["who"] == "self" or zones._inside(engine, who, zone)) and zones._applies(engine, zone, who, spec)
                   for who, spec in ((viewer, pair["viewer"]), (seen, pair["subject"]))):
                return True
    for held, rule in condition_rule_instances(seen):
        if rule.get("traced") and seen.active and held.source_actor_id == viewer.entity_id and _within(engine, viewer, seen, rule["traced"]):
            return True
        if rule.get("audible_ft") and _within(engine, viewer, seen, rule["audible_ft"]) and _in_state(engine, seen, viewer, rule["listeners"]):
            return True
        if viewer.entity_id in rule.get("hearers", ()) and sees_hidden(engine, engine.state.actors[rule["witness"]], seen):
            return True
    if any(rule.get("knows_giver") and held.source_actor_id == seen.entity_id for held, rule in condition_rule_instances(viewer)):
        return True
    if any(_in_state(engine, viewer, seen, f"inside {rule['pinpoints_in']}") for rule in condition_rules(viewer) if rule.get("pinpoints_in")):
        return True
    spotting = {f"condition:typed.state.{rule['spotter']}" for rule in condition_rules(viewer) if rule.get("spotter")}
    if spotting and any(held.condition_id in spotting and held.source_actor_id == viewer.entity_id and perceives(engine, spotter, seen, sight_only=True)
                        for spotter in engine.state.actors.values() if spotter is not seen for held in spotter.conditions.values()):
        return True
    kinds = [sense for sense in of(engine, viewer) if (_kinds().get(sense) or {}).get("pinpoints")]
    return any(_within(engine, viewer, seen, reach(engine, viewer, sense, seen)) for sense in kinds) or hears(engine, viewer, seen)


def hears(engine: Any, viewer: Any, seen: Any) -> bool:
    """Whoever is near by, neither hidden nor invisible and with nothing in between, is heard: in the dark its place is known too."""
    from .stealth import veil
    from .target_knowledge import concealed
    from .typed_executor import cant_hear, condition_rules
    from .zones import muffled

    from .stealth import sign_hidden

    from .living_sources import heard
    from .living_sources import rules_for
    if is_creature(seen) and not cant_hear(viewer) and (rules := rules_for(engine, viewer)).get("cloud_origins"):
        from .zones import owned
        if any(engine.grid.distance_ft(cell, seen.position) <= EARSHOT_FT
               for area in owned(engine, viewer, rules["call_area"]) for cell in area.affected_cells):
            return True
    if is_creature(seen) and heard(engine, viewer, seen):
        return True
    return (is_creature(seen) and not sign_hidden(viewer, seen, "sound") and _within(engine, viewer, seen, EARSHOT_FT) and not concealed(seen) and not veil(engine, viewer, seen, sense="sound")
            and not cant_hear(viewer) and not muffled(engine, viewer) and not muffled(engine, seen)
            and not any(rule.get("undetectable") for rule in condition_rules(seen)) and physical_sight(engine, viewer, seen))


def cell_probe(position: Any) -> Any:
    """The lightweight stand-in ``perceives_cell`` uses to ask about one empty square.

    A square is not a creature, but the perception policy is shared with creatures, so this probe is passed
    through ``perceives`` and on to every ``masked_conditions`` subscriber as if it were a target. It carries
    only ``PROBE_FIELDS``: no team, no turn flags, no name, no modifiers, no resources. Plug-in hooks that run
    per probe must ask ``is_creature`` first (a square never owns a printed rule) rather than reading creature
    attributes off it.
    """
    return SimpleNamespace(entity_id="perception:cell", position=position,
                            active=True, conditions={}, summon=None,
                            perception_cell=True)


def is_creature(actor: Any) -> bool:
    """Whether ``actor`` is a real fighter (or summon) rather than the square probe or nothing at all.

    The shared per-probe entry points (``masked_conditions``, ``darkness_lifted``) are called once per visible
    square during a fog projection, with a probe in place of one or both creatures. A plug-in hook that reads a
    creature attribute (team, turn flags, name) must return early here: the probe has none of them, and a
    square can never own a printed rule, so skipping it is always the right answer and never a behaviour change
    for a real actor.
    """
    return actor is not None and not getattr(actor, "perception_cell", False)


def perceives_cell(engine: Any, viewer: Any, position: Any) -> bool:
    """Public square-level sight query, using ``perceives``' endpoint policy.

    A square is empty terrain, not a living creature: Spiritual Sense and
    pinpointing senses do not reveal it. Blindsight can reveal terrain while
    Blinded. Heavy areas use the same inside/outward and directional decisions
    as creatures; only obscuring walls block intervening ray cells. No separate
    far-side rule is inferred from painted area opacity.
    """
    key = ('perceives_cell', id(viewer), point(viewer.position), point(position))
    return shared_query(engine, key, lambda: (viewer, perceives(engine, viewer, cell_probe(position))), refs=(viewer,))[1]


def surface_probe(x, y, feet):
    """Exact terrain/object surface for table sight; never persisted.

    Sense/area rules use the native voxel containing the surface, while the
    physical ray uses its authored height without rounding.
    """
    from fractions import Fraction
    from .space import SurfacePoint
    probe = cell_probe(Position(x=x,y=y,z=feet//5))
    probe.surface_position = SurfacePoint(x,y,Fraction(feet,5))
    return probe


def perceives_object(engine, viewer, obj):
    """Table object visibility independent of the floor beneath its body.

    Above a known top, query that surface. Other views retain the grid's near
    face endpoint rule; roofs and senses still apply. Uses public footprint
    geometry, not object-kind guesses or another plug-in's private helpers.
    """
    from .object_geometry import target_cells
    top = None if obj.height_ft is None else obj.position.z*5+obj.height_ft
    for cell in target_cells(engine,obj):
        if top is not None and viewer.position.z*5 >= top:
            probe = surface_probe(cell.x,cell.y,top)
        else:
            probe = cell_probe(cell)
            probe.near_side = True
            # What fills its square takes no light into it: it is seen by the light on the side turned to the viewer.
            nearer = lambda eye, at: at + (eye > at) - (eye < at)
            probe.face = ((cell.x, cell.y, cell.z), (nearer(viewer.position.x, cell.x), cell.y, cell.z),
                          (cell.x, nearer(viewer.position.y, cell.y), cell.z))
        if perceives(engine,viewer,probe):
            return True
    return False


def floor_rays(grid: Any, origins: Any, clear: Any, **options: Any) -> tuple[tuple[int, int], ...]:
    """The floor squares, row by row, that one of these eyes has a clear ray to. Only the walls decide it, so every
    creature that ever looks from the same squares shares the answer (sight_lines.answers)."""
    known, key = answers(grid), ("floor_rays", clear.__name__, _cells_key(origins), *options)
    if key not in known:
        eyes = [Position(x=x, y=y, z=z) for x, y, z in _cells_key(origins)]
        found = []
        for y in range(grid.height):
            for x in range(grid.width):
                floor = Position(x=x, y=y)
                if any(clear(grid, eye, floor, **options) for eye in eyes):
                    found.append((x, y))
        known[key] = tuple(found)
    return known[key]


def _line_of_sight(grid: Any, eye: Any, floor: Any) -> bool:
    return grid.line_of_sight(eye, floor)


def floor_seen(engine: Any, viewer: Any) -> tuple[tuple[int, int], ...]:
    """All visible floor squares for the table, in row order."""
    if not viewer.active or not engine._looks_on(viewer):
        return ()
    origins, clear, options, seen = _floor_view(engine, viewer)
    return tuple(filter(seen, floor_rays(engine.grid, origins, clear, **options)))


def floor_test(engine, viewer):
    """The same sight test for individual squares as exploration needs them."""
    if not viewer.active or not engine._looks_on(viewer):
        return lambda cell: False
    origins, clear, options, seen = _floor_view(engine, viewer)
    eyes = [Position(x=x, y=y, z=z) for x, y, z in _cells_key(origins)]

    def visible(cell):
        floor = Position(x=cell[0], y=cell[1])
        return any(clear(engine.grid, eye, floor, **options) for eye in eyes) and seen(cell)
    return visible


def _floor_view(engine, viewer):
    """Prepare the rays and the light and concealment tests once per viewpoint."""
    from . import lighting, zones

    if viewer.position.z:
        eyes = [(x, y, viewer.position.z) for x, y in engine._actor_cells(viewer)]
        clear, options = segment_clear, {"screens": True}
    else:
        eyes = (engine._actor_volume if engine.grid.finite_heights else engine._actor_cells)(viewer)
        clear, options = _line_of_sight, {}
    blinded = set(rules().get("blinded_conditions") or ())
    own_eyes = not any(
        condition.condition_id in blinded or ((condition.data or {}).get("rule") or {}).get("eyes_away")
        for condition in viewer.conditions.values())
    hidden = zones.hidden_squares(engine, viewer) if own_eyes else None
    dark = lighting.declared(engine)
    # The table also draws this light field. Roof light belongs to the roof, not the floor below.
    from .read_queries import presentation_active
    levels = lighting._view_bytes(engine, viewer) if dark and presentation_active(engine) and not engine.grid.roof_surfaces else None
    direct = own_eyes and not any(
        c.data.get("suspended") or (c.data.get("rule") or {}).get("sees_from")
        or (c.data.get("rule") or {}).get("blind_to_source") for c in viewer.conditions.values())
    available = of(engine, viewer, seen=cell_probe(viewer.position))

    def seen(cell):
        covered = hidden is None or cell in hidden
        if not covered and (not dark or lighting.base(engine, *cell) > lighting.DARK):
            return True
        floor = cell_probe(Position(x=cell[0], y=cell[1]))
        if covered and not direct:
            return perceives(engine, viewer, floor)
        # The floor ray is clear and a bare square has no concealment of its own.
        if covered and zones.hidden_from(engine, viewer, floor):
            return False
        level = levels[cell[1] * engine.grid.width + cell[0]] if levels is not None else lighting.seen_level(engine, viewer, floor.position)
        if covered and viewer.position.z and level > lighting.DARK:
            # The floor ray ended on the surface. Light also needs the near face visible.
            floor.near_side = True
            if physical_sight(engine, viewer, floor):
                return True
        elif level > lighting.DARK:
            return True
        return _sees_into_dark(engine, viewer, floor, available)
    return eyes, clear, options, seen


@pure
def perception(engine: Any, viewer: Any) -> dict[str, Any]:
    """Public tabletop projection for one viewer, built on ``perceives``.

    Cells use ``perceives_cell``; creatures use concealed-target perception or
    pinpointing. Teammates remain known, as in target knowledge. Positioned
    downed/defeated creatures remain targets; only active creatures are viewers.
    sensed_creatures maps already-known ids to the senses locating them when
    their creature is not seen by the sight-only perception query.
    Blindsight's combat sight permission is unchanged. It explains knowledge; it
    never grants perception. The result is derived coordinates/string ids and
    reason names, never saved state.
    """

    if not viewer.active or viewer.position is None:
        return {"cells": [], "creatures": [], "sensed_creatures": {}}
    creatures = []
    sensed = {}
    for target in engine.state.actors.values():
        if target.position is None:
            continue
        result = assess(engine, viewer, creature_subject(target), purpose="known_location")
        perceived = result["sight"]
        pinpointed = pinpoints(engine, viewer, target)
        if not (target.entity_id == viewer.entity_id or target.team_id == viewer.team_id
                or perceived or pinpointed):
            continue
        creatures.append(target.entity_id)
        if target.entity_id == viewer.entity_id or ordinary_sight_perceives(engine, viewer, target):
            continue
        reasons = []
        if perceived and perceives_without_sight(engine, viewer, target):
            reasons.extend(sense for sense in ("spiritual_sense", "blindsight")
                           if _within(engine, viewer, target, reach(engine, viewer, sense, target)))
        if pinpointed:
            reasons.extend(sense for sense in of(engine, viewer)
                           if (_kinds().get(sense) or {}).get("pinpoints")
                           and _within(engine, viewer, target, reach(engine, viewer, sense, target)))
            if not reasons:
                reasons.append("heard" if hears(engine, viewer, target) else "pinpointed")
        sensed[target.entity_id] = reasons or ["allied_location" if target.team_id == viewer.team_id
                                              else "known_location"]
    result = {
        "cells": [[x, y] for x, y in floor_seen(engine, viewer)],
        "creatures": creatures,
        "sensed_creatures": sensed,
    }
    if viewer.position.z:
        # Separate sense/area restrictions from geometric shadows. The browser
        # projects the latter continuously; only rule-limited surfaces need a
        # cell mask. Roof tops are queried at exact authored feet, never rounded
        # to a five-foot voxel and never substituted for the floor beneath them.
        from .terrain_occlusion import sight_geometry
        origins = [Position(x=x, y=y, z=viewer.position.z) for x,y in engine._actor_cells(viewer)]
        seen = {tuple(c) for c in result['cells']}
        limits = [[x, y, 0] for x, y in floor_rays(engine.grid, origins, segment_clear) if (x, y) not in seen]
        geometry = sight_geometry(engine.grid)
        tops = {(r['x'],r['y'],r['top_ft']) for r in geometry['roofs']}
        tops.update((r['x'],r['y'],r['top_ft']) for r in geometry['volumes']
                    if r.get('solid') and r['top_ft'] is not None)
        for x,y,top in sorted(tops):
            if top > viewer.position.z*5:
                continue
            probe = surface_probe(x,y,top)
            endpoint = probe.surface_position
            if (not perceives(engine,viewer,probe)
                    and any(segment_clear(engine.grid, origin, endpoint) for origin in origins)):
                limits.append([x,y,top])
        if limits:
            result['surface_limits'] = limits
    # All viewers receive object-body visibility, including ground-level viewers.
    # A visible floor is not proof that a temporary image/object is visible.
    result['objects'] = [obj.object_id for obj in engine.state.objects.values()
                         if not obj.destroyed and not obj.suppressed
                         and assess(engine, viewer, object_subject(obj), purpose="visual_sight")["allowed"]]
    from .information_results import for_observer, describe
    information = for_observer(engine, viewer)
    if information:
        result['information'] = information
        result['information_text'] = describe(engine, viewer, information)
    return result


def ordinary_sight_perceives(engine: Any, viewer: Any, seen: Any) -> bool:
    """Creature vision, using the combat perception path with alternate senses off."""
    return perceives(engine, viewer, seen, locate_concealed=True, sight_only=True)


def perceives_without_sight(engine: Any, viewer: Any, seen: Any) -> bool:
    """Alternate-sense capability, whether or not the viewer is Blinded.

    Blindsight and Spiritual Sense must reach the queried creature or footprint;
    ordinary sight alone cannot satisfy sight-independent attack/teleport rules.
    """
    return (viewer.active and viewer is not seen
            and physical_sight(engine, viewer, seen)
            and any(_within(engine, viewer, seen, reach(engine, viewer, sense, seen))
                    for sense in ("blindsight", "spiritual_sense")))


def plugin_condition_masks(engine: Any, attacker: Any, target: Any, *, sight_only: bool = False) -> dict[str, set[str]]:
    """Shared rule masks for perception and attack-mode condition queries.

    Innate sense masks are derived separately, because they query perception.
    The masks come from exposure (combat/stealth.masked) and visible residue
    (field rules), in that order. Answers are visual by
    default; an answer may be ``{"conditions": {entity_id: {condition_ids}}, "visual": False}``
    when a nonvisual sense lets its owner ignore concealment. Sight-only presentation
    skips those masks; combat queries retain them. Empty answers are inert and
    never change stored conditions.
    """
    from .zones import visible_residue

    out: dict[str, set[str]] = {}
    for extra in (masked(engine, attacker, target), visible_residue(engine, attacker, target)):
        if not isinstance(extra, dict):
            continue
        visual = extra.get("visual", True)
        conditions = extra.get("conditions", extra)
        if sight_only and visual is False:
            continue
        if not isinstance(conditions, dict):
            continue
        for entity_id, ids in conditions.items():
            out.setdefault(entity_id, set()).update(ids)
    return out


def masked_conditions(engine: Any, attacker: Any, target: Any) -> dict[str, set[str]]:
    """The conditions whose Advantage or Disadvantage do not count for this attack (2024 Invisible: "If a creature can
    somehow see you, you don't gain this benefit against that creature"): the target's Hidden/Invisible when the attacker
    sees it with Blindsight or Truesight, the attacker's when the target sees it; a Blinded creature's own Blinded toward
    a creature its Blindsight reaches. Read by Gate4ControllerEngine._attack_mode."""
    hidden = set(rules().get("hidden_conditions") or [])
    blinded = set(rules().get("blinded_conditions") or [])
    out: dict[str, set[str]] = {}
    for who, other in ((target, attacker), (attacker, target)):
        rows = {iid for iid, condition in who.conditions.items() if condition.condition_id in hidden}
        if rows and sees_hidden(engine, other, who):
            out.setdefault(who.entity_id, set()).update(rows)
        rows = {iid for iid, condition in who.conditions.items() if condition.condition_id in blinded}
        if rows and perceives_without_sight(engine, who, other):
            out.setdefault(who.entity_id, set()).update(rows)
    for entity_id, ids in plugin_condition_masks(engine, attacker, target).items():
        out.setdefault(entity_id, set()).update(ids)
    return out


def finds(engine: Any, searcher: Any, hidden_one: Any) -> bool:
    """A Search finds a hidden creature with no roll when the searcher's senses reach it (proposed ruling)."""
    return perceives(engine, searcher, hidden_one, locate_concealed=True) or pinpoints(engine, searcher, hidden_one)


def summary(engine: Any, actor: Any) -> list[str]:
    """"Darkvision 60 ft", ... -- for the sheet and the fight log."""
    return [f"{sense.replace('_', ' ').title()} {row['range_ft']} ft" for sense, row in of(engine, actor).items()]


# ------------------------------------------------------------------------------------------------ senses for a while
def _grant(ctx: Any, sense: str, feet: int, *, duration: dict[str, Any], against: list[str] | None = None,
           requires_condition: str | None = None, requires_condition_data: dict[str, Any] | None = None,
           or_add_ft: int = 0, holder: Any = None, against_kinds: list[str] | None = None) -> None:
    from .effect_endings import until_round

    if feet <= 0:
        return
    engine, actor = ctx.engine, holder or ctx.actor
    for iid, condition in list(actor.conditions.items()):  # using it again renews it
        if condition.condition_id == SENSE and (condition.data or {}).get("source") == ctx.source and (condition.data or {}).get("sense") == sense:
            actor.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid})
    concentration = bool(duration.get("concentration"))
    until = None if concentration else until_round(engine, duration)
    label = f"{sense.replace('_', ' ').title()} {feet} ft"
    engine._apply_condition(actor, SENSE, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                            data={"sense": sense, "range_ft": feet, "source": ctx.source, "label": label, "concentration": concentration,
                                  **({"until_round": until} if until is not None else {}),
                                  **({"or_add_ft": or_add_ft} if or_add_ft else {}),
                                  **({"against_conditions": list(against)} if against else {}),
                                  **({"against_kinds": list(against_kinds)} if against_kinds else {}),
                                  **({"requires_condition": requires_condition} if requires_condition else {}),
                                  **({"requires_condition_data": dict(requires_condition_data)} if requires_condition_data else {})})


def sense_while_active(ctx: Any) -> None:
    """An ability whose text gives a sense for its duration (combat/rules/senses.json grants with when "active")."""
    typed = ctx.typed or {}
    record = str(typed.get("option_of") or typed.get("source") or "")
    grant = (rules().get("grants") or {}).get(record)
    if not grant or grant.get("when") != "active" or not ctx.actor.active:
        return
    duration = dict(grant.get("duration") or typed.get("duration") or {})
    cl = int((ctx.numbers or {}).get("cl") or 1)
    for row in grant.get("senses") or []:
        _grant(ctx, str(row["sense"]), _range(row, cl), duration=duration, against=row.get("against_conditions"))


def gain_sense(ctx: Any, eff: dict[str, Any]) -> None:
    """A typed sense for the ability's duration, for the user or (applies_to "ally") whoever it is used on;
    ``or_add_ft``: how much further it reaches for one who has it already; requires_condition binds it to live owner state.
    The row's own ``duration`` wins over the ability's."""
    from .typed_executor import duration_round_count

    own = eff.get("duration") if isinstance(eff.get("duration"), dict) else {"kind": str(eff.get("duration") or "")}
    if own["kind"] in ("until_end_of_your_next_turn", "until_end_of_next_turn"):  # over at the start of the turn after that one
        own = {"kind": "rounds", "amount": 2}
    if duration_round_count(own["kind"], own.get("amount")) is None:
        own = dict((ctx.typed or {}).get("duration") or {})
    if eff.get("expend") == "martial_focus":
        if ctx.actor.resources.get(MARTIAL_FOCUS, 0) < 1:
            ctx.rider("No Martial Focus to expend.")
            return
        ctx.engine._spend_resource(ctx.actor, MARTIAL_FOCUS, 1, ctx.source)
    feet = _range(eff, int((ctx.numbers or {}).get("cl") or 1))
    _grant(ctx, str(eff.get("sense") or ""), feet, duration=own,
           requires_condition=str(eff["requires_condition"]) if eff.get("requires_condition") else None,
           requires_condition_data=eff.get("requires_condition_data"), or_add_ft=int(eff.get("or_add_ft") or 0),
           holder=ctx.target if eff.get("applies_to") == "ally" else None, against_kinds=eff.get("against_kinds"))


def nominal_senses_end(engine: Any, actor: Any, checkpoint: str) -> None:
    if checkpoint == "START_OF_TURN":
        senses_end(engine, actor)


def senses_end(engine: Any, actor: Any) -> None:
    """A sense held for a while ends when its time is up (checked at the start of its holder's turn) or with the
    Concentration that held it."""
    for iid, condition in list(actor.conditions.items()):
        if condition.condition_id != SENSE:
            continue
        data = condition.data or {}
        over = data.get("until_round") is not None and engine.state.round_number >= int(data["until_round"])
        dropped = data.get("concentration") and not concentrating_on(engine.state.actors.get(condition.source_actor_id, actor), data.get("source"))  # current or held
        if over or dropped:
            actor.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", str(data.get("source") or "senses"), actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid, "reason": "ended"})
