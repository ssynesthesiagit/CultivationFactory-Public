"""Void/Null options through table commit, history and fresh disk reload."""
import pytest

from combat.factory_compiler import compile_character
from combat.gate3_reducer import canonical_state_document
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet, script
from tests.lock2_support import act
from tests.persistence_support import last_events

PLAYER, FOE = "actor:factory.p4-player", "actor:factory.p4-foe"
HIDDEN = "tianxia.subpath.qi.ninpo_adept.feature.hidden_strike"


def cast(tmp_path, monkeypatch, pressure, *, failed=True, hidden=False, cl=10, critical=False, payment="Stamina", ruin=False, extra=()):
    original = Gate4ControllerEngine._resolve_attack_spec

    def hit(engine, *args, **kwargs):
        script(engine, [20 if critical else 19, *([1] * 40)])
        return original(engine, *args, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, "_resolve_attack_spec", hit)
    if hidden:
        # Isolate the printed unseen qualification; all effects run via shipped hooks.
        monkeypatch.setattr("combat.target_knowledge.can_see", lambda engine, viewer, target: target.entity_id != PLAYER)
    doc = sheet(["TAL_VOID_VOID_NEEDLE", "tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#nullifying_strike", *extra] + ([HIDDEN] if hidden else [])
                + (["tianxia.talent.unmaking.first_second_ruin_forms#second_ruin_form_black_palm_vessel", "tianxia.path.body_refining.feature.iron_fist",
                    "tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike"] if ruin else []),
                cl=cl, dc=100 if failed else -100)
    doc["ability_scores_and_statistics"]["primary_resource"]["definitions"] = [{"name": "Stamina", "max": 30}]
    foe = sheet([], cl=cl)
    foe["ability_scores_and_statistics"]["hit_points"]["maximum"] = 500
    pool = "stamina" if payment == "Stamina" else "qi"  # picked for every ability of the sheet (combat/paying.py)
    choosable = compile_character(doc, actor_id=PLAYER)["paying"]["choices"]
    bundles = [compile_character(doc, actor_id=PLAYER, powering=dict.fromkeys(choosable, pool)), compile_character(foe, actor_id=FOE)]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, [PLAYER, FOE], {PLAYER: "team:factory", FOE: "team:opponents"},
        {PLAYER: {"x": 3, "y": 6}, FOE: {"x": 4 if ruin else 6, "y": 6}},
        combat.factory_arena("battlefield:factory_pillar_arena", include_retired=True), [PLAYER], [FOE],
        control_modes={PLAYER: "MANUAL", FOE: "MANUAL"}, match_seed="P4",
        display_name="P4 regression", maximum_rounds=20)["match_id"]
    while table.state(mid)["menu"]["actor_id"] != PLAYER:
        assert act(table, mid, "end")["status"] == "COMMITTED"
    if ruin:
        form = next(a for a in combat._load_session(mid).engine.action_catalog.values()
                    if a.owner_id == PLAYER and a.display_name.startswith("Second Ruin Form"))
        assert act(table, mid, form.source_definition_id)["status"] == "COMMITTED"
    state = table.state(mid)
    session = combat._load_session(mid)
    # Nullifying Strike is a composed rider (09b94fe5c): the player drafts its toggle, effect, damage and
    # payment settings on the base attack, then the table previews targets and commits the whole draft once.
    menu = state["menu"]
    base = next(g["source_definition_id"] for g in menu["actions"]
                if g["label"] == ("Iron Fist attack" if ruin else f"Void Needle: {pressure}"))

    def setting(slot, label):
        return next(spec["source"] for spec in menu["composition"].values()
                    if len(spec["key"]) > 1 and spec["key"][1] == base and spec["key"][-1] == slot
                    and spec["label"].startswith(f"Nullifying Strike: {label}"))
    sources = [setting("on", "Nullifying Strike"), setting("damage", "Psychic"),
               setting("payment", "2 Stamina" if payment == "Stamina" else "2 CP")]
    payload = dict(actor_id=PLAYER, decision_id=menu["decision_id"], state_version=menu["state_version"],
                   source_definition_id=base, sources=sources, request_id="p4-draft")
    previewed = table.preview_composition(mid, payload)["menu"]
    candidate_id = next(o["candidate_id"] for g in previewed["actions"] if g["source_definition_id"] == base
                        for o in g["options"] if o.get("target_ids") == [FOE])
    before = dict(session.engine.state.actors[PLAYER].resources)
    expected_pool = f"resource:core.{pool}"
    from tests.iron_fist_support import answering_iron_fist
    strike = answering_iron_fist(lambda answers: table.commit_composition(
        mid, payload, candidate_id, state["last_sequence"], answers, source=base))
    result = strike([])
    answers = []
    seen_choices = set()
    while result["status"] == "REACTION_REQUIRED":
        prompt = result["reaction"]
        source = prompt["context"]["reaction_source_id"]
        assert source not in seen_choices, "the same choice must not repeat"
        seen_choices.add(source)
        # Printed Hidden Strike: "After applying damage, choose one". Retain
        # the original Sever Awareness outcome; an Exploit may be asked first.
        if hidden and source == "choice:needle.effect_choices":
            picked = next(option["id"] for option in prompt["choice"]["options"] if option["label"].startswith("Sever Awareness"))
        elif source == "choice:needle.attack_modifier":
            picked = "use"
        elif source == "choice:needle.rider_step":  # Centered Breath's step, not under test
            answers.append({**prompt["context"], "selection": "DECLINE"})
            result = strike(answers)
            continue
        else:
            assert extra and source == "choice:needle.exploit", prompt
            picked = "tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#chest_strike"
        answers.append({**prompt["context"], "selection": "USE", "option_ids": [picked]})
        result = strike(answers)
    assert result["status"] == "COMMITTED"
    fresh = CombatService(ROOT, tmp_path)
    events = last_events(fresh.persistence, mid)
    loaded = fresh._load_session(mid)
    conditions = {c.condition_id for c in loaded.engine.state.actors[FOE].conditions.values()}
    assert loaded.engine.state.actors[PLAYER].resources == {
        pool: value - (2 if pool == expected_pool else 0) for pool, value in before.items()
    }
    spent = [e["payload"] for e in events if e["event_type"] == "RESOURCE_SPENT"]
    assert [(e["resource_id"], e["amount"]) for e in spent] == [(expected_pool, 2)]
    for condition in loaded.engine.state.actors[FOE].conditions.values():
        if condition.condition_id.startswith("condition:typed.") and not condition.condition_id.startswith("condition:typed.stance."):
            ends = {"END_OF_MARKER_NEXT_TURN"} if condition.condition_id.startswith("condition:typed.mark.") else {"END_OF_SOURCE_TURN_AT:2"}
            if condition.condition_id != "condition:typed.hollowed":  # what else the strike leaves, or the chosen pressure
                ends |= {"START_OF_SOURCE_NEXT_TURN"}
            assert condition.expires_on in ends
    return events, conditions, canonical_state_document(loaded.engine.state)


@pytest.mark.parametrize("pressure,failed,payment", [("Empty Vitality", True, "CP"), ("Cost Lock", False, "Stamina"),
    ("Unsettle Invisibility", False, "CP"), ("Cost Lock", True, "Stamina")])
def test_option_isolation_save_order_and_reload(tmp_path, monkeypatch, pressure, failed, payment):
    events, conditions, _ = cast(tmp_path, monkeypatch, pressure, failed=failed, payment=payment)
    assert [e["event_type"] for e in events if e["event_type"] in
            {"ATTACK_ROLLED", "DAMAGE_ROLLED", "DAMAGE_COMMITTED", "SAVE_ROLLED"}] == [
                "ATTACK_ROLLED", "DAMAGE_ROLLED", "DAMAGE_COMMITTED", "DAMAGE_ROLLED", "DAMAGE_COMMITTED", "SAVE_ROLLED"]
    # Owner 2026-09-30: Void Needle's main hit adds the Path key modifier (+2 here); Nullifying Strike does not.
    assert [e["payload"]["expression"] for e in events if e["event_type"] == "DAMAGE_ROLLED"] == ["3d8+2", "3d6+0"]
    save_index = next(i for i, e in enumerate(events) if e["event_type"] == "SAVE_ROLLED")
    applied = [(i, e["payload"]["condition_id"]) for i, e in enumerate(events) if e["event_type"] == "CONDITION_APPLIED"]
    assert ("condition:typed.hollowed" in conditions) == failed
    assert all(i > save_index for i, cid in applied if cid == "condition:typed.hollowed")
    assert sum(cid == "condition:typed.no_temp_hp" for _, cid in applied) == (
        int(pressure == "Empty Vitality") + int(failed))
    assert ("condition:typed.no_invisible" in conditions) == (pressure == "Unsettle Invisibility" or failed)
    assert all(i < save_index for i, cid in applied[:1] if pressure == "Empty Vitality" and cid == "condition:typed.no_temp_hp")


# Hidden Strike's bonus packet and rider choice lived only in the stripped
# tabik_ninpo add-on (reference/addons/combat/ext/tabik_ninpo.py), so the
# playtest-sequence test that pinned it was removed with the add-on
# (STRIPALL accepted debt). The critical test below keeps its typed packets:
# the Iron Fist base strike, Second Ruin Form's stance hit rider and
# Nullifying Strike's modifier, plus the Centerline/Breaking Knuckle flats.
@pytest.mark.parametrize("critical", [False, True])
def test_critical_hit_bonus_dice_and_flat_damage_survive_table_reload(tmp_path, monkeypatch, critical):
    events, _, _ = cast(tmp_path, monkeypatch, "Empty Vitality",
                       critical=critical, ruin=True)
    rolls = [e["payload"] for e in events if e["event_type"] == "DAMAGE_ROLLED"]
    expected = ["2d10+2", "4d10+0", "6d6+0"] if critical else ["1d10+2", "2d10+0", "3d6+0"]
    assert [r["expression"] for r in rolls] == expected
    assert [bool(r.get("critical")) for r in rolls] == [critical] * 3
    # Both flat packets (Centerline Impact and Breaking Knuckle) remain +PB.
    flat, rolled = [], False
    for event in events:
        if event["event_type"] == "DAMAGE_ROLLED":
            rolled = True
        elif event["event_type"] == "DAMAGE_COMMITTED":
            if not rolled:
                flat.append(event["payload"]["hp_damage"])
            rolled = False
    assert flat == [4, 4]


# The cancelled-critical test was removed with its stripped add-ons: Helmet
# Discipline's cancellation lived only in lane4_crit and its expected rolls
# included Hidden Strike's stripped packet (STRIPALL accepted debt).
