"""Regression tests for the Sol SOLAUTO-MAGMA1 review findings.

Each test fails on the pre-fix branch:
- Furnace Mantle lost its printed save Advantage and scent Disadvantage rows (review finding 1);
- stale GM-run reminders appeared in the active player-facing card for turn-start riders that now resolve natively;
- skill_check published its d20 scope only for actual tools, so a pending next-check condition could not consume its roll.
"""
import json
from functools import lru_cache
from pathlib import Path

import pytest

import combat.factory_compiler as factory_compiler
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import Context
from tests.h1_support import FOE as H1_FOE

APP = Path(__file__).resolve().parents[1]
ROOT = APP
ME = "actor:factory.lane1"
BASE = "TAL_THE_HIDDEN_EYE_BASE_SPHERE_FEATURES"


# Harness copied here (REFOUT1): the lane-1 sheet/engine pair and the lane-14 bundle that only
# builds a generic Hidden Eye character for the skill_check case below. The retired lane test
# files also carried their own ability tests, which stay retired with them.
@lru_cache(maxsize=4)
def _load_mechanics(path):
    return json.loads(Path(path).read_bytes())["mechanics"]


def _mechanics():
    return _load_mechanics(str(factory_compiler.TYPED_AUTHORITY))


def _ready(engine):
    me = engine.state.actors[ME]
    engine.state.current_actor_id = ME
    me.action_available, me.bonus_action_available, me.reaction_available = True, True, True
    return me


def _sheet(mid, *, cl=10, dc=16, foundation=None):
    """A character owning exactly one mechanic (talent, sphere base ability, subpath or foundation)."""
    mech = _mechanics()[mid]
    sphere, kind = mech.get("sphere_id"), mech.get("kind")
    sheet = {
        "identity": {"proficiency_bonus": 4, "cultivation_level": cl, "path": "Qi Cultivation", "key_ability": "CON"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
            "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 8,
        },
    }
    if sphere:
        bases = [k for k, m in _mechanics().items() if m.get("sphere_id") == sphere and m.get("kind") == "base_ability"]
        sheet["spheres_and_talents"] = {"sphere_record_ids": [sphere], "learned_talent_record_ids": [mid],
                                        "automatic_sphere_component_record_ids": bases}
    elif kind == "subpath_feature":
        sheet["path_and_subpath"] = {"path_feature_record_ids": [mid]}
    elif kind == "foundation_feature":
        sheet["foundation"] = foundation or {"foundation_id": mech["foundation_id"], "stage": mech.get("stage") or "Perfected"}
    return sheet


def _engine(bundle, *, allies=()):
    bundles = (bundle, *allies)
    ids = [ME, *(b["actor_id"] for b in allies), AN]
    engine = Gate4ControllerEngine(
        ROOT, match_seed="LANE1", typed_bundles=bundles,
        roster_setup={"primary_actor_ids": ids, "team_by_actor": {ME: "team:a", **{b["actor_id"]: "team:a" for b in allies}, AN: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, **{b["actor_id"]: {"x": 3, "y": 7} for b in allies}, AN: {"x": 4, "y": 6}}})
    from tests.hunt24_support import finish_direct_setup
    finish_direct_setup(engine)
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    engine.state.actors[AN].armor_class = -50
    _ready(engine)
    return engine


def bundle(*talents, cl=1, scores=None, actor_id=ME):
    sheet = _sheet(BASE, cl=cl, dc=50)
    sheet["spheres_and_talents"]["learned_talent_record_ids"] = list(talents)
    sheet["equipment"] = [{"starting_kit": {"items": [
        {"item_id": "tianxia.mortal.weapon.fei_biao", "name": "Fei Biao", "quantity": 1, "wielded": True},
        {"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1, "wielded": True}]}}]
    if scores:
        sheet["ability_scores_and_statistics"]["abilities"] = [
            {"ability": k, "score": 10 + 2 * v, "modifier": v} for k, v in scores.items()]
    return compile_character(sheet, actor_id=actor_id)


TYPED = APP / "authority" / "typed_mechanics"
STALE_REMINDERS = {
    "TAL_MAGMA_OBSIDIAN_SKIN": "GM-run: turn-tpcte pnshhk and votvfmmyuf awidai tuloiy; the ynyepg lofgsd lktttmmcaw ulbsoa kyyram clgbsv.",
    "TAL_MAGMA_FURNACE_MANTLE": "GM-run: turn-ymbeh Fire kgtivo and minpicyvas lsfsea kmtpds; the afkflc lfgavd nlgbngderi tmicwd tgsilc richwo.",
    "TAL_MAGMA_MAGMA_ARMOR": "Immunity to damage from your own Molten Terrain remains GM-run; hit damage executes. Gnyymhan turn-bhhtv hdvsrc and vbrihicmuw mkovmg lkvkye are GM-run sufwv pwoesy daepok-uupma gfncwlgo is weipdktwf.",
}
FURNACE_STALE_HEAT_PRESSURE = (
    "Heat Pressure choice: klmsrkrvhhhs on the podh Sotpgbnd or Duhiiylmv ygehh (GM-run one-cnnsi pcfunooirwv).",
    "Heat Pressure: the daatwtkl migc gfoebk eafyvof edcnuitm or an Anyeas on its kffy turn, not semi (GM-run iptigbc ykfu).",
)


def _player_text():
    return json.loads((TYPED / "player_text.json").read_text())


def _text(obj):
    return json.dumps(obj, ensure_ascii=False)


@pytest.mark.parametrize("record", sorted(STALE_REMINDERS))
def test_stale_gm_run_reminder_is_not_projected_to_players(record):
    # Evidence maps are retained for audit; only the actual projected card is player-facing.
    active_player_text = _player_text()["records"][record]
    assert STALE_REMINDERS[record] not in active_player_text


@pytest.mark.parametrize("reminder", FURNACE_STALE_HEAT_PRESSURE)
def test_furnace_mantle_heat_pressure_reminders_are_not_projected(reminder):
    # Keep audit evidence intact, while ensuring it is not projected into the player card.
    active_player_text = _player_text()["records"]["TAL_MAGMA_FURNACE_MANTLE"]
    assert reminder not in active_player_text


def runtime_rows(runtime, record):
    found = []

    def walk(value):
        if isinstance(value, dict):
            if isinstance(value.get("type"), str):
                found.append(value)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(runtime[record])
    return found


def test_rebuilt_runtime_authority_contains_reviewed_magma_effects():
    runtime = json.loads((APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]

    def effects(record):
        found = []
        def walk(value):
            if isinstance(value, dict):
                if value.get("type") in {"magma_heat_pressure", "rider_damage_state"}:
                    found.append(value)
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)
        walk(runtime[record])
        return found

    # Restored printed Advantage rows: typed ids and fields only, never the printed prose.
    armor_rows = {(row["type"], row.get("on")) for row in runtime_rows(runtime, "TAL_MAGMA_MAGMA_ARMOR")}
    # The combined row supplies save Advantage; the check half remains a GM rider until
    # contests can classify checks against forced movement and Prone.
    assert ("advantage", "checks and saving throws against forced movement and Prone") in armor_rows
    assert ("advantage", "checks against forced movement and Prone") not in armor_rows
    assert ("advantage", "saving throws against forced movement and Prone") not in armor_rows
    assert ("advantage", "checks and saving throws against ordinary extreme heat") in {
        (row["type"], row.get("on")) for row in runtime_rows(runtime, "TAL_MAGMA_OBSIDIAN_SKIN")}
    dead = ("magma_check_hazards", "magma_save_tags")
    assert not any(key in row for record in ("TAL_MAGMA_MAGMA_ARMOR", "TAL_MAGMA_OBSIDIAN_SKIN", "TAL_MAGMA_FURNACE_MANTLE")
                   for row in runtime_rows(runtime, record) for key in dead)
    assert any(row.get("near_hostile_turn_start") for row in effects("TAL_MAGMA_FURNACE_MANTLE"))
    for record in ("TAL_MAGMA_HEAVEN_FALLING_METEOR", "TAL_MAGMA_VOLCANIC_SMOKE"):
        assert any(row["type"] == "magma_heat_pressure" for row in effects(record))


def test_obsidian_skin_player_text_has_no_by_hand_damage_reminder():
    text = json.dumps(_player_text()["records"]["TAL_MAGMA_OBSIDIAN_SKIN"], ensure_ascii=False)
    assert "by hand" not in text


def test_furnace_mantle_keeps_its_printed_save_and_scent_defences():
    rows = json.loads((TYPED / "reviewed_final.d" / "elements.json").read_text())["mechanics"]["TAL_MAGMA_FURNACE_MANTLE"]["effects"]
    save = [e for e in rows if e["type"] == "advantage" and e.get("on", "").startswith("saving throws against ordinary smoke")]
    scent = [e for e in rows if e["type"] == "disadvantage" and e.get("on") == "checks relying on scent"]
    assert len(save) == 1 and save[0]["applies_to"] == "self"
    assert len(scent) == 1 and scent[0]["applies_to"] == "enemies_in_area" and scent[0]["distance_ft"] == 5
    armor = next(e for e in rows if e["type"] == "rider_damage_state")
    assert "magma_save_tags" not in armor and "scent_radius_ft" not in armor


def test_skill_check_with_a_pending_condition_still_publishes_its_ability(monkeypatch):
    from combat.ext.tabik_dark import skill_check

    e = _engine(bundle())
    me = e.state.actors[ME]
    e._apply_condition(me, "condition:typed.check_mode", "test:pending", ME,
                       expires_on="UNTIL_REMOVED", data={"rule": {"check_mode": {"ALL": "ADVANTAGE"}}})
    scopes = []
    real = e.d20_scope

    def record(ctx):
        scopes.append(ctx)
        return real(ctx)

    monkeypatch.setattr(e, "d20_scope", record)
    action = next(iter(e.action_catalog.values()))
    skill_check(Context(e, e.state.actors[H1_FOE], action, None, {"numbers": {"save_dc": 50}}, [me], me),
                {"type": "skill_check", "ability": "DEX", "skill": "Acrobatics"})
    checks = [s for s in scopes if s.get("kind") == "check"]
    assert len(checks) == 1 and checks[0]["ability"] == "DEX"
