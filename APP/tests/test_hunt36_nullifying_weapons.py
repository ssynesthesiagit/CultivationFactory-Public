"""Printed Nullifying Strike: 'Void Needle, an unarmed strike, or a melee weapon attack'; '2 CP or 2 Stamina'."""
import hashlib
import pytest
from tests.hunt36_support import LEFT, RIGHT, act, fight, reload, send, turn
from tests.test_hunt12_critical import KIT as TREASURE

NULL = "tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#nullifying_strike"


def seed_for(kind, critical):
    for i in range(10000):
        seed = f"H36-nullifying-{kind}-{'crit' if critical else 'normal'}-{i}"
        natural = int.from_bytes(hashlib.sha256(seed.encode() + b"\0" + (2).to_bytes(16, "big")).digest(), "big") % 20 + 1
        if natural == (20 if critical else 19):
            return seed
    raise AssertionError("no natural seed")


def script_the_attack(monkeypatch, critical):
    """Force the d20 through the engine's own attack resolution (the hunt12 seam).

    seed_for predicted the attack die from a hardcoded roller counter, so any
    extra roll before the attack (initiative or turn-start machinery) silently
    turned the searched seed into a miss or a non-critical hit.
    """
    from combat.gate4_engine import Gate4ControllerEngine
    from tests.h1_support import script

    original = Gate4ControllerEngine._resolve_attack_spec

    def resolve(engine, *args, **kwargs):
        script(engine, [20 if critical else 19, *([1] * 60)])
        return original(engine, *args, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, "_resolve_attack_spec", resolve)


@pytest.mark.parametrize("ai", [False, True])
@pytest.mark.parametrize("critical", [False, True])
@pytest.mark.parametrize("kind", ["melee", "treasure"])
def test_nullifying_melee_hit_and_critical_commit_reload(tmp_path, monkeypatch, kind, critical, ai):
    script_the_attack(monkeypatch, critical)
    combat, table, mid = fight(tmp_path, [NULL], primary="Stamina", kit=TREASURE if kind == "treasure" else None, seed=seed_for(kind, critical))
    turn(combat, table, mid)
    engine = reload(combat, mid)
    before = engine.state.event_sequence
    stamina = engine.state.actors[LEFT].resources["resource:core.stamina"]
    label = "Mountainblade attack" if kind == "treasure" else "Bi Shou (Dagger) attack"
    candidate = next(c for c in engine.legal_candidates() if c.display_name == label and tuple(c.target_ids) == (RIGHT,))
    prompts = send(combat, table, mid, candidate.candidate_id, ai=ai, pick=lambda o: "Speed -10" in o["label"])
    if not ai:
        assert any(p.get("choice") for p in prompts), "Manual owner chooses after the triggering hit"
    engine = reload(combat, mid)
    events = [e for e in engine.events if e.sequence > before]
    attack = next(e for e in events if e.event_type == "ATTACK_ROLLED")
    assert attack.payload["provisional_hit"] and (attack.payload["natural_result"] == 20) == critical
    bonus = [e for e in events if e.event_type == "DAMAGE_ROLLED" and e.payload.get("damage_label") == "Nullifying Strike"]
    assert len(bonus) == 1 and bonus[0].payload["expression"] == ("6d6+0" if critical else "3d6+0")
    assert engine.state.actors[LEFT].resources["resource:core.stamina"] == stamina - 2


def test_nullifying_does_not_augment_thrown_or_ranged_weapons(tmp_path):
    combat, table, mid = fight(tmp_path, [NULL], primary="Stamina")
    turn(combat, table, mid)
    engine = reload(combat, mid)
    assert not [a for a in engine.action_catalog.values() if "Nullifying Strike" in a.display_name and (a.parameters.get("typed") or {}).get("weapon") and (a.parameters.get("typed") or {}).get("range_ft")]
    assert not [a for a in engine.action_catalog.values() if (a.parameters.get("typed") or {}).get("range_ft")
                and (a.parameters.get("typed") or {}).get("paid_hit_choices")]


def test_melee_target_seam_accepts_two_independent_reviewed_modifiers():
    """Delivery targeting is generic, not a Nullifying Strike special case."""
    import copy
    from combat.factory_compiler import _core_modifier_pass, compile_character
    from combat.gate2_runtime_models import ActionDefinition
    from tests.h1_support import mechanics, sheet

    bundle = compile_character(sheet([], kit={"starting_kit": {"items": [
        {"item_id": "tianxia.mortal.weapon.bi_shou", "quantity": 1},
        {"item_id": "tianxia.mortal.weapon.gong_jian", "quantity": 1}]}}), actor_id=LEFT)
    actions = [ActionDefinition.model_validate(a) for a in bundle["action_catalog"]]
    mods = {}
    for key in ("test:first", "test:second"):
        row = copy.deepcopy(mechanics()[NULL])
        row.update(name=key, modifier={"targets": ["Melee weapon attack"], "scope": "named", "when": "hit",
                                     "effects": [{"type": "extra_damage", "flat": 1, "applies_to": "target"}]})
        mods[key] = row
    changed, rows = _core_modifier_pass(actions, list(mods), mods, "qi", {"qi": 30}, automated=set(),
                                       foundation_resource=None, actor_id=LEFT, numbers={"cl": 15, "pb": 4})
    assert {r["id"] for r in rows if r["status"] == "applied"} == set(mods)
    for action, original in zip(changed, actions):
        typed = action.parameters.get("typed") or {}
        if typed.get("weapon") and not typed.get("range_ft") and any(e.get("attack_kind") == "weapon" for e in typed.get("effects") or []):
            assert {e["source_modifier"] for attack in typed["effects"] for e in attack.get("on_hit") or [] if e.get("source_modifier")} == set(mods)
        else:
            assert action == original


def test_paid_hit_contract_is_generic_and_preserves_ordinary_attack_counts():
    import copy
    from combat.factory_compiler import _core_modifier_pass, compile_character
    from combat.gate2_runtime_models import ActionDefinition
    from tests.h1_support import mechanics, sheet

    bundle = compile_character(sheet(["tianxia.path.body_refining.feature.extra_attack"], kit={"starting_kit": {
        "items": [{"item_id": "tianxia.mortal.weapon.bi_shou", "quantity": 2}]}}), actor_id=LEFT)
    actions = [ActionDefinition.model_validate(a) for a in bundle["action_catalog"]]
    mods = {}
    for key in ("test:first", "test:second"):
        row = copy.deepcopy(mechanics()[NULL])
        row.update(name=key, modifier={"targets": ["Melee weapon attack"], "scope": "named", "when": "hit",
            "optional": True, "extra_cp": 2, "effects": [{"type": "extra_damage", "flat": 1, "applies_to": "target"}]})
        mods[key] = row
    changed, _ = _core_modifier_pass(actions, list(mods), mods, "qi", {"qi": 30}, automated=set(),
        foundation_resource=None, actor_id=LEFT, numbers={"cl": 10, "pb": 4})
    assert len(changed) == len(actions), "Paid hit riders do not duplicate the Attack action"
    for action, original in zip(changed, actions):
        assert action.parameters.get("expected_damage") == original.parameters.get("expected_damage")
        typed = action.parameters.get("typed") or {}
        if typed.get("paid_hit_choices"):
            assert {c["id"] for c in typed["paid_hit_choices"]} == set(mods)
            assert action.costs == original.costs and action.economy == original.economy
            assert typed["effects"] == original.parameters["typed"]["effects"]
            assert all(c["options"][0]["costs"] == [["resource:core.qi", 2]] for c in typed["paid_hit_choices"])
        else:
            assert action == original


def test_thorn_flesh_armory_charges_one_demon_spine_once():
    """Thorn-Flesh's printed 1 Demon Spine is paid once, through its named hit modifier.

    The record is a passive with a modifier, so it builds no action of its own: the
    unarmed strike carries the rider in its attack_modifier_loadout, and that option's
    payment is the whole charge. No second payment rides the parent strike or a
    Thorn-Flesh action of its own.
    """
    from combat.factory_compiler import compile_character
    from combat.gate2_runtime_models import ActionDefinition
    from tests.h1_support import sheet

    thorn = "tianxia.subpath.body.black_thorn_demon_body.feature.thorn_flesh_armory"
    bundle = compile_character(sheet([thorn]), actor_id=LEFT)
    spine = [r for r in bundle["actor_template"]["resources"] if r["resource_id"] == "resource:named.demon_spine"]
    assert spine, "owning Thorn-Flesh compiles the Demon Spine pool its modifier spends"
    actions = [ActionDefinition.model_validate(a) for a in bundle["action_catalog"]]
    base = [a for a in actions if a.display_name == "Unarmed Strike"]
    assert base and all(list(a.costs) == [] for a in base), "the plain strike stays free"
    payments = [payment for a in base
                for group in (a.parameters.get("typed") or {}).get("attack_modifier_loadout") or []
                if group.get("id") == thorn
                for option in group.get("options") or []
                for payment in option.get("payments") or []]
    assert payments == [[["resource:named.demon_spine", 1]]], payments
    own = [a for a in actions if a.display_name == "Thorn-Flesh Armory"]
    assert own == [], "a passive with a modifier has no action of its own to charge a second time"


THORN = "tianxia.subpath.body.black_thorn_demon_body.feature.thorn_flesh_armory"
EXTRA_ATTACK = "tianxia.path.body_refining.feature.extra_attack"


def _script_thorn_rolls(monkeypatch, *, saved):
    """Force every attack roll to hit (19) through the engine's own attack resolution.

    The dice after the attack rolls are then all 1s (the target's Constitution
    save fails anything the DC asks) or all 20s (the save passes), so the
    rider's save outcome never depends on how many damage dice intervened.
    """
    from combat.gate4_engine import Gate4ControllerEngine
    from tests.h1_support import script

    original = Gate4ControllerEngine._resolve_attack_spec
    tail = 20 if saved else 1

    def resolve(engine, *args, **kwargs):
        script(engine, [19, 19] + [tail] * 60)
        return original(engine, *args, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, "_resolve_attack_spec", resolve)


def _thorn_fight(tmp_path, owned):
    """A persisted duel where LEFT owns Thorn-Flesh with a full Demon Spine pool to spend.

    The compiled pool starts at 0 (it is earned in play), so the fixture seeds
    its initial value through the fight's own actor-template override seam;
    everything else is the shipped character.
    """
    def seed(template):
        for row in template["resources"]:
            if row["resource_id"] == "resource:named.demon_spine":
                row["initial"] = row["maximum"]
        return {}

    return fight(tmp_path, owned, actor_template_overrides={LEFT: seed})


def _configure_thorn(table, mid):
    """Turn Thorn-Flesh on for the Unarmed Strike from the table's own rider panel."""
    for field, value in (("on", "toggle"), ("option", "0"), ("payment", "0"), ("damage", "piercing")):
        state = table.state(mid)
        entry = next(e for e in state["shapes"][LEFT]
                     if any(m["name"] == "Thorn-Flesh Armory" for m in e.get("modifiers") or []))
        modifier = next(m for m in entry["modifiers"] if m["name"] == "Thorn-Flesh Armory")
        if field == "on":
            cid = modifier["candidate_id"]
        else:
            selector = next(s for s in modifier["selectors"] if s["field"] == field)
            cid = next(o["candidate_id"] for o in selector["options"] if o["value"] == value)
        assert cid
        menu = state["menu"]
        result = table.act(mid, cid, menu["decision_id"], menu["state_version"],
                           state["last_sequence"], [], defer_menu=True)
        assert result["status"] == "COMMITTED", result


def _strike_unarmed(combat, table, mid):
    candidates = [c for c in combat._load_session(mid).engine.legal_candidates()
                  if c.display_name == "Unarmed Strike" and c.target_ids and set(c.target_ids) == {RIGHT}]
    return send(combat, table, mid, max(candidates, key=lambda c: len(c.target_ids)).candidate_id,
                return_engine=True)


def _since(engine, sequence, *kinds):
    return [e for e in engine.events if e.sequence > sequence and e.event_type in kinds]


def _bleeding(engine):
    return [c for c in engine.state.actors[RIGHT].conditions.values() if "bleeding" in c.condition_id]


def _thorn_events(engine, before):
    events = _since(engine, before, "RESOURCE_SPENT", "DAMAGE_ROLLED", "DAMAGE_COMMITTED", "SAVE_ROLLED")
    paid = [e for e in events if e.event_type == "RESOURCE_SPENT" and "thorn_flesh_armory" in (e.source_definition_id or "")]
    extra = [e for e in events if e.event_type == "DAMAGE_ROLLED" and e.payload.get("damage_label") == "Thorn-Flesh Armory"]
    committed = [e for e in events if e.event_type == "DAMAGE_COMMITTED"
                 and e.payload.get("display_source_id") == f"passive:{THORN}"]
    saves = [e for e in events if e.event_type == "SAVE_ROLLED" and e.source_definition_id == f"passive:{THORN}"]
    return paid, extra, committed, saves


def test_thorn_flesh_hit_bleeds_on_a_failed_save_until_the_attackers_next_turn(tmp_path, monkeypatch):
    """Printed initial hit on the table: pay 1 Demon Spine, +2d6 Piercing, Constitution save, Bleeding on a failure."""
    _script_thorn_rolls(monkeypatch, saved=False)
    combat, table, mid = _thorn_fight(tmp_path, [THORN])
    turn(combat, table, mid)
    engine = combat._load_session(mid).engine
    before = engine.state.event_sequence
    spines = engine.state.actors[LEFT].resources["resource:named.demon_spine"]
    assert spines == 4, "the fixture seeds the pool the printed price spends"
    _configure_thorn(table, mid)
    _, engine = _strike_unarmed(combat, table, mid)
    paid, extra, committed, saves = _thorn_events(engine, before)
    assert len(paid) == 1 and paid[0].payload["amount"] == 1, paid
    assert engine.state.actors[LEFT].resources["resource:named.demon_spine"] == spines - 1
    assert len(extra) == 1 and extra[0].payload["expression"] == "2d6+0", extra
    assert [e.payload["damage_type"] for e in committed] == ["PIERCING"], committed
    assert len(saves) == 1 and saves[0].payload["actor_id"] == RIGHT, saves
    bleeding = _bleeding(engine)
    assert len(bleeding) == 1 and bleeding[0].expires_on and "START_OF" in bleeding[0].expires_on, bleeding
    act(combat, table, mid, "end", reload_after=False)
    turn(combat, table, mid, reload_after=False)
    assert _bleeding(reload(combat, mid)) == [], "Bleeding ends at the start of the attacker's next turn"


def test_thorn_flesh_hit_deals_extra_damage_without_bleeding_on_a_successful_save(tmp_path, monkeypatch):
    """The same printed hit when the Constitution save succeeds: the extra damage lands, nothing bleeds."""
    _script_thorn_rolls(monkeypatch, saved=True)
    combat, table, mid = _thorn_fight(tmp_path, [THORN])
    turn(combat, table, mid)
    engine = combat._load_session(mid).engine
    before = engine.state.event_sequence
    _configure_thorn(table, mid)
    _, engine = _strike_unarmed(combat, table, mid)
    paid, extra, committed, saves = _thorn_events(engine, before)
    assert len(paid) == 1 and paid[0].payload["amount"] == 1, paid
    assert len(extra) == 1 and extra[0].payload["expression"] == "2d6+0", extra
    assert [e.payload["damage_type"] for e in committed] == ["PIERCING"], committed
    assert len(saves) == 1 and saves[0].payload["actor_id"] == RIGHT, saves
    assert _bleeding(engine) == [], "a successful save leaves the target not Bleeding"


def test_thorn_flesh_rider_lands_once_per_turn_across_extra_attacks(tmp_path, monkeypatch):
    """Extra Attack makes several unarmed attacks in one Attack action; the printed once-per-turn rider pays and rolls once."""
    _script_thorn_rolls(monkeypatch, saved=False)
    combat, table, mid = _thorn_fight(tmp_path, [THORN, EXTRA_ATTACK])
    turn(combat, table, mid)
    engine = combat._load_session(mid).engine
    before = engine.state.event_sequence
    _configure_thorn(table, mid)
    _, engine = _strike_unarmed(combat, table, mid)
    attacks = _since(engine, before, "ATTACK_ROLLED")
    assert len([e for e in attacks if e.payload["provisional_hit"]]) >= 2, "every extra attack was scripted to hit"
    paid, extra, committed, saves = _thorn_events(engine, before)
    assert len(paid) == 1 and paid[0].payload["amount"] == 1, paid
    assert len(extra) == 1 and extra[0].payload["expression"] == "2d6+0", extra
    assert len(committed) == 1, committed
    assert len(saves) == 1, saves
    assert len(_bleeding(engine)) == 1
