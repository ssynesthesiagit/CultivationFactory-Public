"""Every Foundation and every Circulation in the book, played: what a page prints is in the fight, it answers, and nothing it does breaks down."""
import pytest

from combat import table_advance
from combat.factory_compiler import compile_character
from non_aspect_authority import book, foundation_mechanics as fm
from non_aspect_authority.foundation_features import features_for_stage, owned_features
from stage2.formulas import evaluate_formula
from tests import foundation_table_support as at_table, worker2_support as crew
from tests.foundation_fight import ALLY, FOE, ME, Fight, foundation_fight_with, mechanics, ready
from tests.h1_support import sheet, use

RAY = "FIRE_TAL_SCORCHING_RAY_ART"  # a CP attack technique, for "when you pay for a technique"
BOOK = fm.verified_foundation_records()
FID = "sword_bones_v0_2B"
PATHS = ["tianxia.path.body_refining", "tianxia.path.qi_cultivation", "tianxia.path.spirit_awakening"]


def _fighter(f):
    """Every ability id the character fights with: its buttons, its reactions and its lasting rules."""
    return " ".join([*f.e.action_catalog, *(str(r.get("feature_id")) for r in (*f.e.typed_reaction_rows[ME], *f.e.typed_passive_rows[ME]))])


@pytest.mark.parametrize("fid", BOOK)
def test_everything_a_page_prints_is_in_the_fight_or_on_the_sheet(fid):
    there, printed = _fighter(Fight(fid, "Perfected")), features_for_stage(fid, "Perfected")
    body = fm.resolve_initial_foundation_mechanics(BOOK[fid], PATHS, cl=15)
    pools = body["resource_modifiers"]
    numbers = {row["feature_name"] for row in (*body["hp_maximum_modifiers"], *pools)}
    assert [r["name"] for r in printed if r["id"] not in there and r["name"] not in numbers and not mechanics()[r["id"]].get("upgrades")] == []
    effects = [r["fields"].get("Effect", "") for r in printed]
    gains = [text for text in effects if text.startswith("Your maximum Hit Points increase by")]
    assert sum(evaluate_formula(m["formula"]["root"], {"pb": 5}).value for m in body["hp_maximum_modifiers"]) == sum(10 if "by twice" in text else 5 for text in gains)
    assert bool(pools) == any(text.startswith("Your maximum CP increases by your Proficiency Bonus.") for text in effects)


def test_a_foundation_grows_with_its_bearer_and_is_silent_while_strained():
    """Refined from level 10, Perfected from 15, each stage on top of the last; a strained Foundation gives a fight nothing."""
    owned = [[r["name"] for r in owned_features({"identity": {"cultivation_level": cl}, "foundation": {"foundation_id": FID, "stage": "Awakened"}})] for cl in (9, 10, 15)]
    assert owned == [[r["name"] for r in features_for_stage(FID, stage)] for stage in ("Awakened", "Refined", "Perfected")]
    assert len(owned[0]) < len(owned[1]) < len(owned[2])
    doc = {**sheet([], cl=9), "foundation": {"foundation_id": FID, "stage": "Awakened", "resource": {
        "name": "Severance Edge", "resource_id": "foundation.resource." + FID, "maximum": 1, "current": 1}}}
    whole, strained = (str(compile_character(table_advance.apply(doc, {**table_advance.normalized({}), "foundation_status": status}), actor_id=ME))
                       for status in ("", "strained"))
    assert "sheath_bone_guard" in whole and "sheath_bone_guard" not in strained


def _stand(f):
    for who, x, y in ((f.me, 3, 6), (f.ally, 3, 7), (f.foe, 4, 6)):
        who.position = who.position.model_copy(update={"x": x, "y": y})
        who.current_hp = who.maximum_hp


GUARD, BLOW = "guard", "blow"


@pytest.mark.parametrize("fid, stage, act, kind, points", [
    ("sword_bones_v0_2B", "Awakened", GUARD, "FIRE", 14), ("sword_bones_v0_2B", "Refined", GUARD, "FIRE", 18),
    ("heavy_gold_body_v0_2C", "Awakened", GUARD, "FIRE", 14), ("heavy_gold_body_v0_2C", "Awakened", GUARD, "NECROTIC", 18),
    ("nine_red_gates_body_v0_2D", "Awakened", GUARD, "FIRE", 14), ("ash_born_remnant_core_v0_2B", "Awakened", GUARD, "FIRE", 18),
    ("black_seam_second_skin_v0_2B", "Awakened", GUARD, "FIRE", 14),
    ("sword_bones_v0_2B", "Awakened", BLOW, None, 12), ("sword_bones_v0_2B", "Refined", BLOW, None, 16),
    ("heavy_gold_body_v0_2C", "Awakened", BLOW, None, 12), ("nine_red_gates_body_v0_2D", "Awakened", BLOW, None, 12),
    ("black_seam_second_skin_v0_2B", "Awakened", BLOW, None, 12), ("ash_born_remnant_core_v0_2B", "Awakened", BLOW, None, 12)])
def test_a_point_buys_the_printed_dice(fid, stage, act, kind, points):
    """A guard takes one die per point of PB (4 here) + the key ability (2) off the damage; a blow adds one die per point of PB. Every such die rolls 3."""
    taken = []
    for held in (0, 1):
        f = Fight(fid, stage)
        f.e.roller._die = lambda sides, r=f.e.roller: (3, r.counter)
        f.me.resources[f._pool()] = held
        f.foe_hits(24, kind) if act is GUARD else f.me_hits()
        taken.append(f.me.maximum_hp - f.me.current_hp if act is GUARD else 2000 - f.foe.current_hp)
    assert abs(taken[1] - taken[0]) == points


def _no_faults(f, caplog):
    assert [e.payload["rider"] for e in f.e.events if "could not" in str((e.payload or {}).get("rider"))] == [] and not caplog.records


def _press_all(f, *ids):
    """Each button of these abilities once, at the first creature or place it can reach."""
    done = set()
    while True:
        _stand(f)
        ready(f.e)
        f.me.resources[f._pool()] = 1
        left = [c for c in f.e.legal_candidates() if c.actor_id == ME and any(i in c.source_definition_id for i in ids) and c.source_definition_id not in done]
        if not left:
            return
        done.add(left[0].source_definition_id)
        use(f.e, left[0].display_name, (left[0].target_ids or (None,))[0])


@pytest.mark.parametrize("fid", BOOK)
def test_a_whole_fight_fills_the_pool_empties_it_and_never_breaks_down(fid, caplog):
    f = foundation_fight_with(RAY, fid, "Perfected")
    f.me.action_ids = type(f.me.action_ids)(a for a in f.me.action_ids if "FIRE_BASE" not in a)
    _press_all(f, fid, RAY)
    for held in (0, 1):
        _stand(f)
        f.e._system_start_turn()
        use(f.e, "Move to 3,2")
        for step in (f.me_hits, f.me_misses, lambda: f.foe_hits(24), lambda: f.foe_hits(24, who=ALLY), f.foe_misses,
                     *(lambda who=who, made=made: f.save(who, "WIS", success=made, condition="frightened") for who in (ME, ALLY) for made in (True, False)),
                     lambda: f.i_force_save(FOE, "WIS", condition="frightened"), lambda: f.heal(ALLY, 5), lambda: f.temp(ALLY, 5)):
            _stand(f)
            f.me.resources[f._pool()] = held
            step()
        f.my_turn_ends()
        f.next_round()
    assert {"RESOURCE_GAINED", "RESOURCE_SPENT"} <= {e.event_type for e in f.e.events if (e.payload or {}).get("resource_id") == f._pool()}
    _no_faults(f, caplog)


METHODS = {key: row for key, row in book.methods().items() if row["features"]}
BY_KIT = ("METHOD-035", "METHOD-039", "METHOD-059", "METHOD-097", "METHOD-109", "METHOD-129")  # these ask for a weapon, a shield, a consumable or Concentration
PAY = ("tianxia.path.body_refining.feature.iron_voice", RAY, "tianxia.path.spirit_awakening.feature.soul_gaze")  # Stamina, Qi, Resonance


def _pay(f, art):
    f.e.state.current_actor_id = ME
    ready(f.e)
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.source_definition_id.endswith(art)), FOE)


def _walk(f, who, x, y):
    ready(f.e)
    f.e.state.current_actor_id = who
    f.e.state.actors[who].movement_remaining_ft = 30
    f.e.state.actors[who].conditions.clear()
    use(f.e, f"Move to {x},{y}", actor_id=who)


def _turn_of(f, who):
    f.next_round()
    _stand(f)
    f.e.state.current_actor_id = who
    f.e._system_start_turn()


def _rounds(f):
    """Two plain rounds, then what they do not hold: a miss, a mended friend, a walk, a foe that comes and goes, wounds, a second foe, distance."""
    for order in (PAY, PAY[::-1]):
        _turn_of(f, ME)
        for art in order:
            _stand(f)
            _pay(f, art)
        _stand(f)
        f.me_hits(), f.foe_hits(24), f.my_turn_ends()
    yield
    for blow in (f.me_misses, lambda: f.heal(ALLY, 5), f.foe_misses, lambda: f.foe_hits(24, who=ALLY)):
        _turn_of(f, ME)
        blow()
        _pay(f, RAY)
        yield
    _turn_of(f, ME)
    _walk(f, ME, 3, 3), _walk(f, ME, 3, 6), f.me_hits()
    yield
    _turn_of(f, FOE)
    _walk(f, FOE, 8, 6), _walk(f, FOE, 4, 6)
    yield
    _stand(f)
    f.me.current_hp, f.foe.current_hp = f.me.maximum_hp // 3, f.foe.maximum_hp // 3
    f.e._system_start_turn()
    _pay(f, RAY)
    yield
    f.ally.team_id = f.foe.team_id
    for x in (4, 9):
        _turn_of(f, ME)
        f.foe.position = f.foe.position.model_copy(update={"x": x})
        for art in PAY[:2]:
            _pay(f, art)
        yield


@pytest.mark.parametrize("key", METHODS)
def test_a_method_circulates(key, caplog):
    f = Fight(list(PAY), cl=15, method=key, allies=[], stamina=30, qi=30, resonance=30)
    there = _fighter(f)
    assert [r["name"] for r in METHODS[key]["features"] if r["id"] not in there and not mechanics()[r["id"]].get("upgrades")] == []
    mark = len(f.e.events)
    answered = lambda: any(r["id"] in f"{e.source_definition_id} {e.payload}" for e in f.e.events[mark:] for r in METHODS[key]["features"])
    assert any(answered() for _ in _rounds(f)) or key in BY_KIT
    _no_faults(f, caplog)


def test_a_boon_for_an_ally_goes_to_the_ally(tmp_path):
    """Still Lake Breath at the table: the ally gains the temporary Hit Points and the Advantage, its maker neither."""
    combat, table, mid = at_table.setup(tmp_path, "mirror", initial=1)
    crew.turn(table, mid, crew.OWNER)
    at_table.use(combat, table, mid, "Still Lake Breath", crew.ALLY)
    actors = crew.reload(tmp_path, mid).state.actors
    better = {who: [c.data["rule"]["save_against"]["mode"] for c in actors[who].conditions.values() if c.condition_id == "condition:typed.save_against"]
              for who in (crew.ALLY, crew.OWNER)}
    assert (actors[crew.ALLY].temporary_hp, actors[crew.OWNER].temporary_hp) == (6, 0) and better == {crew.ALLY: ["ADVANTAGE"], crew.OWNER: []}
