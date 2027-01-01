"""Shared harness for the d20-rewrite ability tests (automation lane H1): a real Factory character that owns exactly the named
mechanics is compiled and put in a duel, the dice are scripted, and the roll under test is forced through the engine's own save,
attack or check code -- so what runs is the shipped ability, not a stand-in."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import path_keys
import combat.factory_compiler as factory_compiler
from combat import typed_executor
from combat.factory_compiler import compile_character
from tests.generic_reactions_support import FOE, foe_bundle
from combat.gate2_runtime_models import ActionIntent, DiceSpec
from combat.gate4_engine import Gate4ControllerEngine

ROOT = Path(__file__).resolve().parents[1]


def allow_fixture_none_actions(bundle, original_economies=None):
    """Give synthetic test actions the explicit permission required by NONE economy.

    Bundle builders call this after test transforms. Newly added actions and
    compiled actions changed to NONE by a test transform are fixture actions;
    compiled character actions that were already NONE are left untouched.
    """
    changed = False
    for action in bundle.get("action_catalog", []):
        source = action.get("source_definition_id", "")
        is_fixture_action = (source.startswith("test:") or source.startswith("action:test."))
        if original_economies is not None:
            is_fixture_action = is_fixture_action or original_economies.get(source) != action.get("economy") or source not in original_economies
        if action.get("economy") == "NONE" and is_fixture_action:
            parameters = action.setdefault("parameters", {})
            if "free_primary" not in parameters:
                parameters["free_primary"] = True
                changed = True
    return changed
ME = "actor:factory.h1"
ALLY = "actor:factory.h1_ally"


@lru_cache(maxsize=4)
def _load_mechanics(path):
    return json.loads(Path(path).read_bytes())["mechanics"]


def mechanics():
    return _load_mechanics(str(factory_compiler.TYPED_AUTHORITY))


def sheet(mids, *, cl=10, dc=16, primary="Qi", key="INT", body_key="CON", score=14, foundation=None, method=None, kit=None, name=None, picks=None, forged=(), arts=()):
    """A character owning exactly ``mids`` (talents, aspect base abilities, path/subpath/tradition features, foundation features)."""
    mids = [mids] if isinstance(mids, str) else list(mids)
    mods = mechanics()
    aspects, talents, features, insights, found, origin = [], [], [], [], None, None
    for mid in mids:
        mech = mods[mid]
        if mech["kind"] == "cultivation_insight":
            insights.append(mid)
        elif mech["kind"] == "origin_insight":
            origin = mid
        elif mech.get("aspect_id"):
            if mech["aspect_id"] not in aspects:
                aspects.append(mech["aspect_id"])
            talents.append(mid)
        elif mech["kind"] in ("path_feature", "subpath_feature"):
            features.append(mid)
        elif mech["kind"] == "foundation_feature":
            found = foundation or {"foundation_id": mech["foundation_id"], "stage": mech.get("stage") or "Perfected"}
    modifier = (score - 10) // 2
    # The two keys are two recorded picks, never one: identity.key_ability is this sheet's
    # primary Path (Qi Cultivation: Intelligence or Charisma, 05_qi_cultivation.md:7) and a
    # granted feature's Path row records that Path's own pick (Body Refining: Strength,
    # Dexterity or Constitution, 04_body_refining.md:7-9). Both are checked where they are
    # written, as path_keys.checked does for the creator and Stage 2; the fixture's recorded Body pick is CON.
    identity = {"proficiency_bonus": 4, "cultivation_level": cl, "path": "Qi Cultivation",
                "key_ability": path_keys.checked("tianxia.path.qi_cultivation", key)}
    # A granted Path feature belongs to the Path that grants it (03_paths_and_multipathing.md,
    # Independent Multi-Path Cultivation: "Each Path grants its own Path features ... at its own
    # attained levels"), so a sheet owning one records that Path and its key the way the creator's
    # projector writes a Path row (path_id + key_ability; body_refining_support does the same for
    # Body Refining). Qi Cultivation is already this sheet's named primary Path, so only the other
    # owning Paths need a row. Without the row, recorded_keys() omits the Path and a formula
    # naming it (Unarmored Defense's Body Refining key, 04_body_refining.md:54) fails for want of
    # that key when the sheet compiles.
    granted_paths = []
    for feature_id in features:
        mech = mods[feature_id]
        owner = mech.get("path_id")
        if owner is None:
            segment = (mech.get("subpath_id") or "").split(".")[2:3]
            owner = {"body": "tianxia.path.body_refining", "qi": "tianxia.path.qi_cultivation",
                     "spirit": "tianxia.path.spirit_awakening"}.get(segment[0]) if segment else None
        if not owner or owner == "tianxia.path.qi_cultivation" or not path_keys.is_path(owner):
            continue
        if any(row["path_id"] == owner for row in granted_paths):
            continue
        # Use the first printed key for other granted Paths.
        row_key = path_keys.checked(owner, body_key if owner == path_keys.BODY_REFINING else path_keys.key_options(owner)[0])
        granted_paths.append({"path_id": owner, "display_name": path_keys.path_name(owner), "key_ability": row_key})
    if granted_paths:
        identity["paths"] = granted_paths
    # A sheet may name its creature. Without one the compiler falls back to a single
    # shared placeholder for every actor, which makes a prompt's creature names
    # indistinguishable: a test asserting "the striker is named" passes even when the
    # names are reversed, because every comparison is the same string.
    if name:
        identity["name"] = name
    out = {
        "identity": identity, "equipment": [kit] if kit else [],
        "selected_record_sections": {}, "advancement_history": {"levels": []},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": score, "modifier": modifier} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": primary, "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
            "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 8,
        },
    }
    if aspects:
        bases = [k for k, m in mods.items() if m.get("aspect_id") in aspects and m.get("kind") == "base_ability"]
        out["aspects_and_talents"] = {"aspect_record_ids": aspects, "learned_talent_record_ids": talents, "automatic_aspect_component_record_ids": bases}
        if "tianxia.aspect.weather" in aspects:  # a sheet here knows every Weather Sign
            out["aspects_and_talents"]["weather_signs"] = ["wind", "rain", "cold", "heat", "dry", "thunder"]
    if kit:
        out["equipment"] = [kit]
    if forged:
        out["forged_techniques"] = list(forged)
    if arts:
        out["immortal_arts"] = list(arts)
    if origin:
        out["background_and_origin"] = {"origin_insight": {"origin_insight_id": origin}}
    if insights:
        out.setdefault("aspects_and_talents", {})["cultivation_insight_record_ids"] = insights
    if features:
        out["path_and_subpath"] = {"path_feature_record_ids": features}
    if found:
        out["foundation"] = found
    if method:  # it circulates between the Paths it teaches, so the sheet walks them all and holds their pools
        identity.update(primary_method_id=method, path_ids=[f"tianxia.path.{p}" for p in ("body_refining", "qi_cultivation", "spirit_awakening")])
        out["ability_scores_and_statistics"]["primary_resource"]["definitions"] = [{"name": "Stamina", "max": 30}, {"name": "Resonance", "max": 30}]
    if picks:  # {feature id: option id}, what the player chose on the sheet
        out.setdefault("path_and_subpath", {})["feature_build_choices"] = {key: {"choice": pick} for key, pick in picks.items()}
    return out


def bundle(mids, actor_id=ME, owner_items=None, **kw):
    return compile_character(sheet(mids, **kw), actor_id=actor_id, owner_items=owner_items)


def finish_direct_setup(engine):
    """Direct-engine fixtures must finish new initiative tasks before ordinary play."""
    if engine.state.setup_tasks:
        candidate = engine.legal_candidates()[0]
        engine.execute_intent(ActionIntent(intent_id='test:initiative-setup', decision_id=candidate.decision_id,
            candidate_id=candidate.candidate_id, state_version=candidate.state_version, actor_id=candidate.actor_id))


def duel(mids, *, allies=(), foe_team_size=1, foe_cl=None, seed="H1", primary="Qi", cl=10, ally_mids=None, surprised=(), **kw):
    """ME owns ``mids``; ALLY (optional) owns ``ally_mids``; the Gate 2 sparring foe stands next to ME. Returns the engine, ME's turn open."""
    bundles = [bundle(mids, primary=primary, cl=cl, **kw)]
    if ally_mids is not None:
        bundles.append(bundle(ally_mids, actor_id=ALLY, primary=primary, cl=cl))
    ids = [b["actor_id"] for b in bundles]
    engine = Gate4ControllerEngine(
        ROOT, match_seed=seed, typed_bundles=(*bundles, foe_bundle(cl=cl if foe_cl is None else foe_cl)),
        roster_setup={"primary_actor_ids": [*ids, FOE], "surprised": list(surprised), "team_by_actor": {**{i: "team:a" for i in ids}, FOE: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, **({ALLY: {"x": 3, "y": 7}} if ALLY in ids else {}), FOE: {"x": 4, "y": 6}}})
    finish_direct_setup(engine)
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    foe = engine.state.actors[FOE]
    foe.armor_class = 10
    foe.maximum_hp = 2000
    foe.current_hp = 2000
    ready(engine)
    return engine


def ready(engine):
    me = engine.state.actors[ME]
    engine.state.current_actor_id = ME
    me.action_available, me.bonus_action_available, me.reaction_available = True, True, True
    return me


def give(engine, actor_id, **pools):
    """Set resource pools by the cost names the rules use (focus, stamina, rebirth_ember ...)."""
    from combat.d20_rewrite import pool_id

    actor = engine.state.actors[actor_id]
    for name, amount in pools.items():
        resource = pool_id(actor, name) or f"resource:named.{name}"
        actor.resource_maximums.setdefault(resource, 99)
        actor.resources[resource] = amount


def amount(engine, actor_id, name):
    from combat.d20_rewrite import pool_id

    actor = engine.state.actors[actor_id]
    return actor.resources.get(pool_id(actor, name) or f"resource:named.{name}", 0)


def script(engine, values):
    """The next dice this engine rolls (of any size, in the order rolled) come from ``values``; then the seeded roller carries on."""
    queue = list(values)
    roller = engine.roller
    original = roller._die

    def _die(sides):
        if queue:
            counter = roller.counter
            roller.counter += 1
            return min(int(queue.pop(0)), sides), counter
        return original(sides)

    roller._die = _die
    return queue


def events(engine, event_type, start=0):
    return [e for e in engine.events[start:] if e.event_type == event_type]


def rewrites(engine, start=0):
    return events(engine, "D20_REWRITTEN", start)


def force_save(engine, target_id, ability, *, dc=16, source_id="test:effect", typed=False, condition=None, forcer=FOE, on_fail=None):
    """``target_id`` rolls a saving throw. typed=True goes through the typed executor's own save (with what a failure imposes and
    who forces it); otherwise the engine's `_roll_save`. Returns the roll the caller reads."""
    target = engine.state.actors[target_id]
    if not typed:
        return engine._roll_save(target, ability, dc, source_id)
    action = next(iter(engine.action_catalog.values()))
    actor = engine.state.actors[forcer]
    ctx = typed_executor.Context(engine, actor, action, None, {"numbers": {"pb": 4, "save_dc": dc}}, [target], target, {})
    fail = on_fail or ([{"type": "condition", "condition": condition, "applies_to": "target"}] if condition else [])
    typed_executor.block_save(ctx, {"type": "save", "ability": ability.lower(), "on_fail": fail, "on_success": []})
    return next(e for e in reversed(engine.events) if e.event_type == "SAVE_ROLLED")


def attack(engine, attacker_id, target_id, *, bonus=0, source_id="test:attack", index=1, ac=None):
    """``attacker_id`` makes one attack roll against ``target_id`` (through the engine's own attack resolution); returns whether it hit."""
    attacker, target = engine.state.actors[attacker_id], engine.state.actors[target_id]
    if ac is not None:
        target.armor_class = ac
    spec = {"attack_bonus": bonus, "damage": DiceSpec(count=1, sides=4, modifier=0), "damage_type": "SLASHING", "reach_ft": 5}
    intent = ActionIntent(intent_id="i-h1", decision_id="d-h1", candidate_id="c-h1", state_version=engine.state.state_version, actor_id=attacker_id,
                          target_ids=(target_id,))
    # A real attack runs inside its action, which sets the active intent for any reaction that moves the creature
    # (Empty Cup's reroll move). Mirror that here, as gate2_engine does, so the helper is not a special case.
    engine._active_intent = intent
    try:
        return engine._resolve_attack_spec(attacker, target, spec, intent, source_definition_id=source_id, attack_index=index)
    finally:
        engine._active_intent = None


def last(engine, event_type):
    return next(e for e in reversed(engine.events) if e.event_type == event_type)


def use(engine, name, target=None, actor_id=ME, *, candidates=None):
    """The fighter takes the named legal action (a menu button); returns the events it wrote."""
    if candidates is None:
        candidates = engine.legal_candidates()
    matches = [c for c in candidates if c.display_name == name and c.actor_id == actor_id and (target is None or tuple(c.target_ids) == (target,))]
    assert matches, f"{name!r} is not legal; legal: {sorted({c.display_name for c in engine.legal_candidates() if not c.display_name.startswith('Move')})}"
    candidate = matches[0]
    targets = (target,) if target else (candidate.target_ids or ())
    before = len(engine.events)
    engine.execute_intent(ActionIntent(intent_id=f"i-{name}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=actor_id, target_ids=targets, destination=candidate.destination))
    return engine.events[before:]


def held(actor, prefix):
    return [c for c in actor.conditions.values() if c.condition_id.startswith(prefix)]


def no_saving_up(monkeypatch):
    """Whether Auto would rather keep its Reaction is not what is looked at here."""
    from combat import reaction_moment
    monkeypatch.setattr(reaction_moment, "judge", lambda engine, reactor, answers, event: next(iter(answers), None))
