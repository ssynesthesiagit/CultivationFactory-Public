"""Printed Extra Attack counts and readable labels survive table commit/reload."""
import pytest

from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet, script
from tests.table_commit_support import act

PLAYER, FOE = "actor:factory.log1-extra", "actor:factory.log1-extra-target"
IRON = "tianxia.path.body_refining.feature.iron_fist"
EXTRA = "tianxia.path.body_refining.feature.extra_attack"


@pytest.mark.parametrize("cl,owns_extra,count,augmented", [(10, True, 2, False), (11, True, 3, False),
                                                          (17, True, 4, False), (17, False, 1, False),
                                                          (10, True, 2, True)])
def test_extra_attack_count_and_labels_after_table_reload(tmp_path, monkeypatch, cl, owns_extra, count, augmented):
    original = Gate4ControllerEngine._resolve_attack_spec

    def hit(engine, *args, **kwargs):
        # Each ordinary attack is resolved normally, with deterministic hit/damage rolls.
        # The augmented case reproduces the reported first hit, second miss.
        prior = sum(e.event_type == "ATTACK_ROLLED" and e.actor_id == PLAYER for e in engine.events)
        script(engine, [1 if augmented and prior else 19, *([1] * 40)])
        return original(engine, *args, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, "_resolve_attack_spec", hit)
    doc = sheet([IRON, *([EXTRA] if owns_extra else []),
                 *(["TAL_VOID_NULLIFYING_STRIKE"] if augmented else [])], cl=cl)
    doc["identity"]["display_name"] = "Extra Attack Player"
    doc["ability_scores_and_statistics"]["primary_resource"]["definitions"] = [{"name": "Stamina", "max": 30}]
    foe = sheet([], cl=cl)
    foe["identity"]["display_name"] = "Extra Attack Target"
    foe["ability_scores_and_statistics"]["hit_points"]["maximum"] = 500
    bundle = compile_character(doc, actor_id=PLAYER)
    # The compiler names the composed variant "<base> + <mechanic>" with an optional payment
    # suffix (factory_compiler modifier variants); the Hollowed option is a choice inside the
    # variant, not part of its name. Match the prefix, then use the action's actual name below.
    prefix = "Iron Fist attack + Nullifying Strike: Hollowed" if augmented else "Iron Fist attack"
    matches = [a for a in bundle["action_catalog"] if a["display_name"].startswith(prefix)
               and (augmented or a["display_name"] == prefix)]
    # Pay the rider from Stamina when the composed rows offer more than one way to pay.
    action = next((a for a in matches if "Stamina" in a["display_name"]), matches[0])
    name = action["display_name"]
    attack = next(e for e in action["parameters"]["typed"]["effects"] if e["type"] == "attack")
    assert attack["count"] == count
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        [bundle, compile_character(foe, actor_id=FOE)],
        [PLAYER, FOE], {PLAYER: "team:factory", FOE: "team:opponents"},
        {PLAYER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [PLAYER], [FOE],
        control_modes={PLAYER: "MANUAL", FOE: "MANUAL"}, match_seed="LOG1-EXTRA",
        display_name="Extra Attack regression", maximum_rounds=20)["match_id"]
    while table.state(mid)["menu"]["actor_id"] != PLAYER:
        assert act(table, mid, "end")["status"] == "COMMITTED"
    if augmented:
        # Nullifying Strike is an off-by-default rider on a human seat (combat/ext/attack_modifiers.py
        # enabled_variant), so a player first sets it on the table. Turn it on and settle its choices
        # (the Hollowed failed-save result, the Stamina payment, the damage type) so the composed attack
        # is offered and resolves without extra prompts, exactly as the settings rows do in the game.
        parent = action["parameters"]["typed"]["attack_modifier_variant"]
        # A settings row is identified by its spec, never by its display name: the name appends
        # the option's printed effect text after the label (combat/ext/attack_modifiers.py).
        hollowed = next((group["id"], option["id"])
                        for a in combat._load_session(mid).engine.action_catalog.values()
                        if a.source_definition_id == parent
                        for group in a.parameters["typed"].get("attack_modifier_loadout") or []
                        for option in group["options"] if option["label"] == "Hollowed")
        for field, wanted in (("on", lambda a: a.parameters["attack_modifier_setting"]["value"] == "toggle"),
                              ("option", lambda a: (a.parameters["attack_modifier_setting"]["modifier"],
                                                    a.parameters["attack_modifier_setting"]["value"]) == hollowed),
                              ("payment", lambda a: a.display_name.endswith("Stamina")),
                              ("damage", lambda a: a.display_name.endswith(": Necrotic"))):
            engine = combat._load_session(mid).engine
            source = next(a.source_definition_id for a in engine.action_catalog.values()
                          if (a.parameters.get("attack_modifier_setting") or {}).get("family") == parent
                          and a.parameters["attack_modifier_setting"]["field"] == field and wanted(a))
            assert act(table, mid, source)["status"] == "COMMITTED"
    before = dict(combat._load_session(mid).engine.state.actors[PLAYER].resources)
    state = table.state(mid)
    candidate = next(c for c in combat._load_session(mid).engine.legal_candidates()
                     if c.display_name == name)
    from tests.iron_fist_support import answering_iron_fist  # each strike's damage-type question (L45)
    assert answering_iron_fist(lambda answers: table.act(mid, candidate.candidate_id, state["menu"]["decision_id"],
                               state["menu"]["state_version"], state["last_sequence"], answers))()["status"] == "COMMITTED"
    fresh = CombatService(ROOT, tmp_path)
    boundary = fresh.history(mid)["boundaries"][-1]
    events = [e for e in boundary["events"] if e["event_type"] == "ATTACK_ROLLED"]
    assert len(events) == count
    assert [int(e["payload"]["reason"].rsplit(":", 1)[-1]) for e in events] == list(range(1, count + 1))
    assert all(e["actor_id"] == PLAYER and e["target_ids"] == [FOE] for e in events)
    assert len({e["source_definition_id"] for e in events}) == 1
    attacks = [e["summary"] for e in boundary["feed"] if e["event_type"] == "ATTACK_ROLLED"]
    assert len(attacks) == count
    assert "additional attack" not in attacks[0]
    for index, summary in enumerate(attacks[1:], 2):
        assert f"{name} — additional attack {index} vs Extra Attack Target" in summary
    loaded = fresh._load_session(mid)
    actor = loaded.engine.state.actors[PLAYER]
    assert actor.resources == {pool: value - (2 if augmented and pool == "resource:core.stamina" else 0)
                               for pool, value in before.items()}
    assert not actor.action_available
    assert actor.bonus_action_available
    if augmented:
        assert [e["payload"]["provisional_hit"] for e in events] == [True, False]
        saves = [e for e in boundary["events"] if e["event_type"] == "SAVE_ROLLED"]
        assert len(saves) == 1
        assert saves[0]["source_definition_id"] == "passive:TAL_VOID_NULLIFYING_STRIKE"
    assert loaded.mechanical.replay()["status"] == "PASS"
