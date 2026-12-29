"""Every Foundation and every Circulation in the book, played: what a page prints is in the fight, it answers, and nothing it does breaks down."""
import pytest

from combat import table_advance
from combat.factory_compiler import compile_character
from non_aspect_authority import book, foundation_mechanics as fm
from non_aspect_authority.foundation_features import features_for_stage, owned_features
from path_keys import PATHS
from stage2.formulas import evaluate_formula
from tests import foundation_table_support as at_table, worker2_support as crew
from tests.foundation_fight import ALLY, FOE, ME, Fight, foundation_fight_with, mechanics, picking, ready
from tests.h1_support import script, sheet, use

RAY = "FIRE_TAL_SCORCHING_RAY_ART"  # a CP attack technique, for "when you pay for a technique"
BOOK = fm.verified_foundation_records()
FID = "sword_bones_v0_2B"


def _fighter(f):
    """Every ability id the character fights with: its buttons, its reactions and its lasting rules."""
    return " ".join([*f.e.action_catalog, *(str(r.get("feature_id")) for r in (*f.e.typed_reaction_rows[ME], *f.e.typed_passive_rows[ME]))])


@pytest.mark.parametrize("fid", BOOK)
def test_everything_a_page_prints_is_in_the_fight_or_on_the_sheet(fid):
    there, printed = _fighter(Fight(fid, "Perfected")), features_for_stage(fid, "Perfected")
    body = fm.resolve_initial_foundation_mechanics(BOOK[fid], list(PATHS), cl=15)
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
    def activity():
        return {e.event_type for e in f.e.events if (e.payload or {}).get("resource_id") == f._pool()}

    seen = activity()
    def answered():
        return {"RESOURCE_GAINED", "RESOURCE_SPENT"} <= seen | activity()

    if not answered():
        _no_faults(f, caplog)
        from combat import stealth
        kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "name": "weapon.jian", "quantity": 1}]}}
        f = Fight(fid, "Perfected", kit=kit)
        f.me_hits("Jian (Straight Sword) attack")
        f.foe_hits(15, who=ALLY, die=12, attack_bonus=0)
        _stand(f)
        f.foe_hits(12, die=12, attack_bonus=0)
    if not answered():
        _stand(f)
        f.fill(1)
        f.me.movement_remaining_ft = 30
        ready(f.e)
        jump = next((c for c in f.e.legal_candidates() if c.display_name.startswith("Jump to 3,5 ")), None)
        if jump:
            f.me_uses(jump.display_name)
    if not answered():
        _stand(f)
        f.fill(1)
        script(f.e, [19])
        stealth.hide(f.e, f.me, 4, "test:hide", inside="anywhere")
        f.me_hits()
    if not answered():
        _stand(f)
        script(f.e, [1])
        f.me_uses("Grapple", FOE)
        _press_all(f, fid)
        _stand(f)
        f.me_hits("Jian (Straight Sword) attack")
    assert answered()
    _no_faults(f, caplog)


METHODS = {key: row for key, row in book.methods().items() if row["features"]}
BY_KIT = ("METHOD-035", "METHOD-039", "METHOD-058", "METHOD-059", "METHOD-097", "METHOD-109", "METHOD-129")  # these ask for a weapon, a grapple, a shield, a consumable or Concentration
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
    _turn_of(f, ME)
    f.ally.current_hp -= 10
    f.me_uses("Stoke the Coals")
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
    f = Fight([*PAY, "tianxia.path.chakra.feature.stoke_the_coals"], cl=15, method=key, allies=[], stamina=30, qi=30, resonance=30, chakra=30)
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


# The duel fixes PB at four and the key at +2. Show the difference between d4s and d6s.
_levels = pytest.mark.parametrize('cl', [1, 10])


def _method(number, cl, item=None, *, solo=False):
    kit = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.' + item, 'name': item, 'quantity': 1}]}} if item else None
    f = Fight([RAY] if number in (53, 86) else [], cl=cl, method=f'METHOD-{number:03}', kit=kit, name='Hunter', qi=30)
    f.e.roller._die = lambda sides: (min(sides, 6), f.e.roller.counter)
    if solo:
        f.ally.active = f.ally.action_available = f.ally.bonus_action_available = False
    return f


def _ally_strikes(f):
    f.e.state.current_actor_id = ALLY
    script(f.e, [15])
    use(f.e, 'Unarmed Strike', FOE, actor_id=ALLY)


def _has(who, condition):
    return any(c.condition_id == 'condition:typed.' + condition for c in who.conditions.values())


@_levels
def test_second_bite_belongs_to_the_other_hunter(cl):
    for ally_first in (True, False):
        f = _method(11, cl)
        f.me.current_hp = f.ally.current_hp = 25
        if ally_first:
            _ally_strikes(f)
            f.me_hits()
        else:
            f.me_hits()
            _ally_strikes(f)
        assert 2000 - f.foe.current_hp == 6 + (16 if cl == 1 else 24)
        first, second = (f.ally, f.me) if ally_first else (f.me, f.ally)
        assert (first.current_hp, second.current_hp) == (25 if cl == 1 else 29, 25)


@_levels
def test_ring_passes_only_its_own_remainder(cl):
    for old in (0, 40):
        f = _method(20, cl)
        if old:
            f.temp(ME, old)
        f.foe_hits(6)
        assert (f.me.temporary_hp, f.ally.temporary_hp) == ((34, 0) if old else (0, 12))
        assert _has(f.foe, 'reaction_denied') == bool(old)
        f.e.state.current_actor_id = ME
        f.e._system_start_turn()
        assert f.foe.current_hp == (2000 if cl == 1 else 1984)


@_levels
def test_lightning_can_fork_to_another_foe(cl):
    f = _method(22, cl)
    f.me.position = f.me.position.model_copy(update={'x': 1, 'y': 3})
    f.foe.position = f.foe.position.model_copy(update={'x': 5, 'y': 3})
    f.ally.team_id = f.foe.team_id
    f.ally.position = f.ally.position.model_copy(update={'x': 6, 'y': 3})
    _walk(f, ME, 4, 3)
    f.me_hits()
    assert (2000 - f.foe.current_hp, f.ally.maximum_hp - f.ally.current_hp) == ((3, 16) if cl == 1 else (27, 24))


@_levels
def test_breaking_the_seal_can_heal_after_the_second_blow(cl):
    f = _method(24, cl, solo=True)
    f.foe_hits(8)
    assert f.me.temporary_hp == 4 and 2000 - f.foe.current_hp == (24 if cl == 10 else 0)
    with picking('Heal after'):
        f.foe_hits(16)
    assert f.me.maximum_hp - f.me.current_hp == 4


@_levels
def test_borrowed_face_can_trade_places_on_a_miss(cl):
    f = _method(33, cl)
    with picking('Factory character', 'Trade places'):
        _turn_of(f, ME)
        f.foe_misses(ALLY)
    assert (f.me.position.y, f.ally.position.y) == (7, 6)
    assert _has(f.foe, 'reaction_denied') == (cl == 10)


@_levels
def test_an_empty_hand_is_a_second_weapon(cl):
    f = _method(35, cl, 'weapon.jian', solo=True)
    f.me_hits('Jian (Straight Sword) attack')
    before = f.foe.current_hp
    f.me_hits()
    assert before - f.foe.current_hp == 3 + (16 if cl == 1 else 24)
    assert f.e._attack_defense(f.me, f.foe, {}, 'test:attack')[1] == (10 if cl == 1 else 8)


@_levels
def test_passing_heads_heals_instead_of_hurting(cl):
    f = _method(41, cl)
    f.ally.current_hp = 10
    script(f.e, [14])
    use(f.e, 'Unarmed Strike', FOE)
    f.me_hits()
    assert (f.ally.current_hp, f.foe.current_hp) == (14 if cl == 1 else 38, 1994)


@_levels
def test_sun_can_be_spent_instead_of_rising(cl):
    f = _method(43, cl)
    f.ally.current_hp = 1
    f.next_round()
    f.e._system_start_turn()
    assert f.ally.current_hp == (5 if cl == 1 else 17)
    f.next_round()
    f.e._system_start_turn()
    assert f.ally.current_hp == (6 if cl == 1 else 21)


@_levels
def test_isolation_is_checked_after_the_follow(cl):
    f = _method(45, cl)
    f.ally.team_id = f.foe.team_id
    f.ally.position = f.ally.position.model_copy(update={'x': 3, 'y': 7})
    f.me_hits()
    assert (f.me.position.x, f.foe.position.x) == ((5, 6) if cl == 1 else (7, 8))
    assert 2000 - f.foe.current_hp == (19 if cl == 1 else 27)


@_levels
def test_current_passed_back_pushes_only_on_the_second_bearers_hit(cl):
    f = _method(53, cl)
    _pay(f, RAY)
    with picking('Hunter'):
        _ally_strikes(f)
    assert f.foe.position.x == 4 and not _has(f.foe, 'reaction_denied')
    before = f.foe.current_hp
    f.me_hits()
    assert (f.foe.position.x, before - f.foe.current_hp) == (6, 19 if cl == 1 else 27)
    assert _has(f.foe, 'reaction_denied') == (cl == 10)


@_levels
def test_counting_ribs_squeezes_or_carries_then_releases(cl):
    for option in ('Squeeze', 'Carry'):
        f = _method(58, cl, solo=True)
        script(f.e, [1])
        use(f.e, 'Grapple', FOE)
        f.next_round()
        with picking(option, 'Walk to 3,4'):
            f.e._system_start_turn()
        assert f.me.temporary_hp == (6 if cl == 10 else 0)
        if option == 'Carry':
            assert f.me.position.y == 4 and _has(f.foe, 'prone') and not _has(f.foe, 'grappled')
        else:
            assert 2000 - f.foe.current_hp == (16 if cl == 1 else 24) and _has(f.foe, 'grappled')


@_levels
def test_roof_covers_the_triggering_attack(cl):
    f = _method(59, cl, 'armor.shield')
    ac = lambda who: f.e._attack_defense(f.foe, who, {}, 'test:attack')[1]
    before = ac(f.me)
    _walk(f, ME, 3, 4)
    assert ac(f.me) == before + 2
    f.ally.position = f.ally.position.model_copy(update={'x': 4, 'y': 5})
    f.foe_hits(8, who=ALLY)
    roll = next(e.payload for e in reversed(f.e.events) if e.event_type == 'ATTACK_ROLLED')
    assert roll['target_ac'] == ac(f.ally) == 16
    assert ac(f.me) == before + (2 if cl == 10 else 0)


@_levels
def test_only_a_wholly_missed_volley_helps_the_next_ally(cl):
    for hit in (True, False):
        f = _method(61, cl, 'weapon.gong_jian')
        f.foe.position = f.foe.position.model_copy(update={'x': 9})
        bow = 'Gong Jian (Bow and Arrow) attack'
        script(f.e, [1])
        use(f.e, bow, FOE)
        _walk(f, ME, 4, 6)
        if hit:
            f.me_hits(bow)
            assert 2000 - f.foe.current_hp >= (16 if cl == 1 else 24)
        f.my_turn_ends()
        f.ally.position = f.ally.position.model_copy(update={'x': 8})
        _ally_strikes(f)
        roll = next(e.payload for e in reversed(f.e.events) if e.event_type == 'ATTACK_ROLLED')
        assert roll['mode'] == ('NORMAL' if hit else 'ADVANTAGE')


@_levels
def test_a_collision_stops_the_horns_but_not_the_shock(cl):
    f = _method(66, cl)
    f.ally.team_id = f.foe.team_id
    f.ally.position = f.ally.position.model_copy(update={'x': 6, 'y': 6})
    f.me_hits()
    assert (f.me.position.x, f.foe.position.x, f.me.maximum_hp - f.me.current_hp) == (3, 5, 1)
    assert 2000 - f.foe.current_hp >= 19 and _has(f.foe, 'prone') == (cl == 10)
    assert f.ally.maximum_hp - f.ally.current_hp == (24 if cl == 10 else 0)


@_levels
def test_breath_remembers_its_direction_across_idle_rounds(cl):
    f = _method(68, cl)
    f.foe.current_hp = 600
    f.ally.current_hp = 1
    for who in (FOE, FOE, ALLY):
        f.next_round()
        f.next_round()
        f.e.state.current_actor_id = who
        f.e._system_start_turn()
    assert (f.foe.current_hp, f.ally.current_hp) == (568, 19)


@_levels
def test_crossing_the_bridge_depends_on_posture_before_healing(cl):
    f = _method(86, cl)
    f.ally.position = f.ally.position.model_copy(update={'x': 8})
    f.me.current_hp = 25
    f.save(ME, 'STR', success=False, condition='prone')
    _pay(f, RAY)
    assert not _has(f.me, 'prone') and f.me.current_hp == (43 if cl == 1 else 51)
    assert (f.e._distance_actor_to_actor(f.me, f.ally) <= 5) == (cl == 10)
