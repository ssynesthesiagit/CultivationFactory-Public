"""The Shape and wearer take the same form through the table's choices."""

import pytest

from combat import summons
from combat.relation_models import side
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent, Position, ReactionDecision
from combat.gate4_engine import Gate4ControllerEngine
from combat.summon_forms import FORM, bond, origins, held
from combat.ai_tactics import restraint
from tests.h1_support import script
from tests.test_summons import _sheet, _turn_of, _use, ROOT, OWNER, FOE, foe_bundle

TALENT = "tianxia.talent.primal_chaos."
ALLY = "actor:factory.friend"


def table(*talents, cl=12, friend=False, path="qi_cultivation"):
    ids = [name if "." in name else TALENT + name for name in ("call_a_shape", "reshape", "unformed_bolt", *talents)]
    pb = 2 + (cl - 1) // 4
    sheet = _sheet(ids, pb=pb, cl=cl)
    sheet["aspects_and_talents"]["aspect_record_ids"] = ["tianxia.aspect.primal_chaos"]
    sheet["identity"].update(path_ids=["tianxia.path." + path], path=path.replace("_", " ").title())
    sheet["ability_scores_and_statistics"]["primary_resource"]["name"] = {
        "qi_cultivation": "Qi",
        "body_refining": "Stamina",
        "spirit_awakening": "Resonance",
        "chakra": "Chakra",
    }[path]
    sheet["ability_scores_and_statistics"]["primary_resource"]["maximum"] = 100
    bundles = [compile_character(sheet, actor_id=OWNER), foe_bundle(cl=cl)]
    places = {OWNER: {"x": 3, "y": 6}, FOE: {"x": 6, "y": 6}}
    if friend:
        bundles.append(foe_bundle(ALLY, cl=cl))
        places[ALLY] = {"x": 6, "y": 7}
    e = Gate4ControllerEngine(
        ROOT,
        match_seed="CLAY",
        typed_bundles=tuple(bundles),
        roster_setup={
            "primary_actor_ids": list(places),
            "starting_positions": places,
            "team_by_actor": {k: "team:b" if k == FOE else "team:a" for k in places},
        },
    )
    _turn_of(e, OWNER)
    foe = e.state.actors[FOE]
    foe.maximum_hp = foe.current_hp = 1000
    script(e, [1] * 200)
    return e, e.state.actors[OWNER], foe


def choose(e, *keys):
    def select(req):
        offered = req.get("legal_option_ids", ())
        for key in keys:
            if key in offered and req["extension_choice"]["minimum_selections"] == 1:
                return ReactionDecision(
                    **{k: req[k] for k in ("checkpoint", "reactor_id", "reaction_source_id")}, selection="USE", option_ids=(key,)
                ), None
        return None, None

    e.set_reaction_provider(select)


def shape(e, owner, form, *choices):
    action = "reshape" if bond(owner) else "call_a_shape"
    _turn_of(e, OWNER)
    choose(e, "chaos_" + form, *choices)
    _use(e, OWNER, action)
    data = bond(owner)
    assert data["group"] == "chaos_" + form
    return origins(e, owner, data)[0]


def hit(e, actor, target, suffix=".natural.unarmed_strike"):
    _turn_of(e, actor.entity_id)
    c = next(
        c
        for c in e.legal_candidates()
        if c.source_definition_id.split("+")[0].endswith(suffix) and target.entity_id in c.target_ids
    )
    script(e, [19] + [1] * 100)
    e.execute_intent(
        ActionIntent(
            intent_id="strike",
            actor_id=actor.entity_id,
            candidate_id=c.candidate_id,
            decision_id=c.decision_id,
            state_version=c.state_version,
            target_ids=c.target_ids,
            destination=c.destination,
        )
    )


def state(body):
    return next(c.data for c in body.conditions.values() if c.condition_id == FORM)


@pytest.mark.parametrize("form", ["hunter", "bulwark", "wing", "burrower", "swallower", "swarm"])
def test_coming_and_going(form):
    e, o, t = table()
    start = o.position
    body = shape(e, o, form, "cell:4,6" if form in ("wing", "bulwark") else "cell:5,6")
    assert body.summon["commanded"]
    if form == "hunter":
        hit(e, body, t, ".attack0")
        assert t.current_hp == 994, t.current_hp
    elif form == "bulwark":
        assert t.position.x == 8 and body.armor_class == 19
        assert e._raw_cover_bonus_actor_to_actor(t, o) >= 2
    elif form == "wing":
        assert o.position != start and e.grid.distance_ft(start, o.position) <= 30
    elif form == "burrower":
        assert t.current_hp == 997 and any(c.condition_id.endswith(".prone") for c in t.conditions.values())
    elif form == "swallower":
        assert held(body, t)
    else:
        assert any("no_opportunity" in c.condition_id for c in t.conditions.values())
    hp = t.current_hp
    shape(e, o, "hunter" if form != "hunter" else "wing")
    if form == "hunter":
        assert any(m.target_field == "incoming_attack_mode" for m in t.modifiers.values())
    elif form == "bulwark":
        assert o.temporary_hp == 6
    elif form == "wing":
        assert e._effective_speed(t) == 20
    elif form == "burrower":
        assert any(z.active for z in e.state.zones.values())
    elif form == "swallower":
        assert not held(body, t) and t.current_hp == hp - 3 and t.position.x != 6
    else:
        assert t.current_hp == hp - 1


@pytest.mark.parametrize(
    "cl,hp,ac,price,dice,burst",
    [(3, 14, 14, 1, 1, 5), (7, 35, 15, 2, 2, 9), (12, 60, 17, 3, 3, 12), (17, 102, 19, 4, 4, 14), (20, 120, 20, 5, 5, 16)],
)
def test_body_dice_bolt_and_waking(cl, hp, ac, price, dice, burst):
    e, o, t = table(*(["seven_days_in_one_breath"] if cl >= 15 else []), cl=cl)
    body = shape(e, o, "wing" if cl >= 15 else "hunter")
    assert (body.maximum_hp, body.armor_class) == (hp, ac)
    assert 100 - price in o.resources.values()
    hit(e, o, t, "unformed_bolt")
    assert t.current_hp == 1000 - dice - 2, t.current_hp
    body.current_hp = 1
    if cl >= 15:
        _turn_of(e, OWNER)
        _use(e, OWNER, "seven_days_in_one_breath")
    else:
        for form in ("wing", "hunter", "wing", "hunter", "wing", "hunter", "wing"):
            body = shape(e, o, form, "wake")
    assert body.current_hp == hp and bond(o)["stage"] == 7
    assert any(c.condition_id.endswith(".frightened") for c in t.conditions.values())
    e.end_turn()
    assert e.state.current_actor_id == body.entity_id
    before = t.current_hp
    script(e, [19] * 80)
    _use(e, body.entity_id, ".attack0")
    assert before - t.current_hp == 2 * ((dice + 3) * (8 if cl < 5 else 6) + 2), before - t.current_hp
    script(e, [1] * 100)
    before = t.current_hp
    e.end_turn()
    assert before - t.current_hp == burst and not body.active and not bond(o)


def test_openings_accumulate_once_per_wounded_round_and_carry_over():
    e, o, t = table("six_is_enough", "insight.nobody-home", "insight.plug-the-mouth", "insight.mud-on-the-boots")
    b = shape(e, o, "hunter", "cell:5,6")
    deadline = b.summon["expires_on"]
    hit(e, t, b)
    hit(e, t, b)
    assert bond(o)["stage"] == 1 and state(b)["rule"]["senses"]["blindsight"] == 30
    b.current_hp = 20
    pos = o.position
    b = shape(e, o, "wing")
    assert b.current_hp == 24 and b.summon["expires_on"] == deadline and o.position != pos
    assert "Right Eye" in state(b)["reading"]
    hit(e, b, t, ".attack0")
    assert t.current_hp == 994, t.current_hp
    _turn_of(e, OWNER)
    change = next(c for c in e.legal_candidates() if c.source_definition_id.endswith(".reshape"))
    assert restraint(e, o, change, e.action_catalog[change.source_definition_id]) is not False
    b = shape(e, o, "hunter")
    assert state(b)["rule"]["save_against"]["abilities"] == ["DEX"]
    b = shape(e, o, "wing")
    assert state(b)["rule"]["deny_incoming_advantage"] and "possessed" in bond(o)["rule"]["save_against"]["against"]
    b = shape(e, o, "hunter")
    before = b.current_hp
    _turn_of(e, b.entity_id)
    assert b.current_hp == before + 6
    b = shape(e, o, "wing")
    assert state(b)["speed_delta"] == 15 and state(b)["ac"] == 2 and state(b)["rule"]["save_against"] == {"mode": "ADVANTAGE"}
    b = shape(e, o, "hunter")
    assert bond(o)["stage"] == 6
    b = shape(e, o, "wing", "wake")
    assert bond(o)["awake"]
    e.end_turn()
    e.end_turn()
    assert b.active and bond(o)["stage"] == 3


@pytest.mark.parametrize("cl,pb", [(7, 3), (12, 4)])
def test_drill_kind_friends_and_weather(cl, pb):
    e, o, t = table("the_drill", "weather_in_a_skin", "insight.kind-friends", friend=True, cl=cl)
    b = shape(e, o, "hunter", "cell:5,6", "FIRE")
    assert bond(o)["element"] in state(b)["rule"]["damage_resistances"]
    hit(e, o, t, "unformed_bolt")
    assert o.current_hp == 60 - pb and bond(o)["stage"] == 1
    hit(e, e.state.actors[ALLY], t)
    assert bond(o)["stage"] == 2


@pytest.mark.parametrize("cl,shield", [(12, 30), (17, 51)])
def test_wear_and_return_split_body(cl, shield):
    e, o, t = table("cut_the_mud_in_half", "wear_the_nothing", cl=cl)
    b = shape(e, o, "hunter", "divide")
    parts = origins(e, o, bond(o))
    assert len(parts) == 2 and all(a.active and a.summon["commanded"] for a in parts)
    _turn_of(e, OWNER)
    _use(e, OWNER, "wear_the_nothing")
    assert not any(a.active for a in parts) and o.temporary_hp == shield
    e.end_turn()
    _turn_of(e, OWNER)
    e.end_turn()
    assert not any(a.active for a in parts)
    b = shape(e, o, "wing")
    assert b.active and b.current_hp == 2 * shield


def test_burst_leaves_soft_clay():
    e, o, t = table("seven_days_in_one_breath", cl=17)
    shape(e, o, "hunter")
    _use(e, OWNER, "seven_days_in_one_breath")
    script(e, [1] * 30)
    while not e.deciding_actor() is t:
        e.end_turn()
    held = {c.condition_id for c in t.conditions.values()}
    assert {"condition:typed.soft_clay", "condition:typed.clay_feet"} <= held


def test_scripture_and_impatient_change():
    e, o, t = table("version.primal_chaos.worn_chaos_scripture", "seven_days_in_one_breath", cl=17)
    b = shape(e, o, "wing")
    assert b is o and not summons.owned_by(e, OWNER) and o.temporary_hp == 51 and state(o)["fly_speed_ft"] == 60
    _use(e, OWNER, "seven_days_in_one_breath")
    e.end_turn()
    assert not bond(o) and o.temporary_hp == 0 and t.current_hp < 1000
    e, o, t = table("version.primal_chaos.the_impatient_drill")
    shape(e, o, "wing")
    shape(e, o, "hunter")
    assert bond(o)["stage"] == 2 and o.current_hp == 56


@pytest.mark.parametrize("cl,ac", [(17, 21), (20, 21)])
def test_guest_breaks_free(cl, ac):
    e, o, t = table("the_guest_who_was_here_first", "before_heaven_and_earth", cl=cl)
    shape(e, o, "hunter")
    _use(e, OWNER, "the_guest_who_was_here_first")
    guest = summons.owned_by(e, OWNER, "first_guest")[0]
    assert not bond(o) and guest.active and guest.maximum_hp == cl * 10 and guest.armor_class == ac
    assert t.current_hp == 986
    _turn_of(e, OWNER)
    assert guest.summon["unbound"] and summons.unled(e, o, guest)
    assert side(guest.team_id)[1] == 3  # the page shows it as a side of its own
    _turn_of(e, guest.entity_id)
    attacks = [c for c in e.legal_candidates() if c.source_definition_id.endswith(".attack0")]
    assert attacks and all(t.entity_id in c.target_ids for c in attacks)


@pytest.mark.parametrize("cl", [7, 17])
def test_fused_hands_and_first_free_change(cl):
    e, o, t = table("forget_your_shape", "clay_remembers_a_thumb", cl=cl)
    shape(e, o, "hunter")
    _use(e, OWNER, "forget_your_shape")
    assert t.current_hp < 1000
    pool = dict(o.resources)
    shape(e, o, "wing")
    assert o.resources == pool
    shape(e, o, "hunter", "revert")
    assert o.resources == pool and bond(o)["stage"] == 1


def test_choices_of_the_seventh_form_and_companion():
    e, o, t = table("insight.seventh-form", "wings_on_the_tiger", "trade_places_with_nothing")
    start = o.position
    b = shape(e, o, "hunter", "compose", "chaos_burrower", "chaos_swarm", "secondary", "swap")
    d = bond(o)
    assert d["arrival"] == "chaos_burrower" and d["departure"] == "chaos_swarm"
    assert d["secondary"] == "chaos_burrower" and b.position == start and t.current_hp == 994


def test_cloud_and_swallow_whole():
    e, o, t = table("a_hundred_small_nothings", "swallow_whole")
    shape(e, o, "swarm", "cloud")
    _turn_of(e, FOE)
    assert t.current_hp == 997
    b = shape(e, o, "swallower")
    assert held(b, t)
    hit(e, b, t, ".attack0")
    assert bond(o)["inside"] == FOE
    before = t.current_hp
    _turn_of(e, FOE)
    assert t.current_hp == before - 4
    shape(e, o, "hunter")
    assert not held(b, t) and any(c.condition_id.endswith(".prone") for c in t.conditions.values())


def test_surviving_hit_and_learning_damage():
    e, o, t = table("change_before_the_blow", "it_saw_you_do_that")
    b = shape(e, o, "hunter")
    choose(e, "intercept", "chaos_wing")
    hit(e, t, b)
    assert not b.active and bond(o)["group"] == "chaos_wing" and not o.reaction_available
    _turn_of(e, OWNER)
    b = origins(e, o, bond(o))[0]
    choose(e, "learn")
    hit(e, t, b)
    assert bond(o)["learned"].upper() == "BLUDGEONING"


def test_scattered_remains_replace_without_a_departure():
    e, o, t = table("spilled_not_dead")
    b = shape(e, o, "hunter")
    b.current_hp = 1
    hit(e, t, b)
    assert not bond(o) and not t.modifiers
    assert any(c.condition_id.endswith(".restrained") for c in t.conditions.values())
    shape(e, o, "wing")
    assert bond(o)["stage"] == 2


def test_domain_bolt_origin_and_gate_to_clay():
    e, o, t = table(
        "before_heaven_and_earth", "thrown_from_its_hand", "return_to_clay", "the_faceless_emperor", "it_wears_your_face", cl=17
    )
    b = shape(e, o, "hunter", "imitate")
    assert bond(o)["imitated"] == FOE
    assert any(
        c.metadata.get("effect_origin", {}).get("id") == b.entity_id
        for c in e.legal_candidates()
        if c.source_definition_id.endswith("unformed_bolt")
    )
    _use(e, OWNER, "before_heaven_and_earth")
    _turn_of(e, FOE)
    before = t.current_hp
    assert before < 1000
    _turn_of(e, OWNER)
    _use(e, OWNER, "the_faceless_emperor")
    hit(e, o, t, "unformed_bolt")
    struck = t.current_hp
    assert struck < before
    _turn_of(e, OWNER)
    script(e, [1] * 100)
    _use(e, OWNER, "return_to_clay")
    assert t.current_hp < struck and any(c.condition_id.endswith(".incapacitated") for c in t.conditions.values())


def test_three_friends():
    e, o, t = table("version.primal_chaos.three_old_friends")
    b = shape(e, o, "hunter")
    assert b.maximum_hp == 72 and b.armor_class == 18
    assert len(next(c.data["known_forms"] for c in o.conditions.values() if "known_forms" in c.data)) == 3


@pytest.mark.parametrize("cl,talent", [(12, "unfinished_ground"), (31, "the_first_flood_had_no_water_in_it")])
def test_ground_and_flood(cl, talent):
    e, o, t = table(talent, cl=cl)
    choose(e, "chaos_hunter")
    c = next(c for c in e.legal_candidates() if c.source_definition_id.endswith(talent) and c.destination == t.position)
    e.execute_intent(
        ActionIntent(
            intent_id="ground",
            actor_id=OWNER,
            candidate_id=c.candidate_id,
            decision_id=c.decision_id,
            state_version=c.state_version,
            target_ids=c.target_ids,
            destination=c.destination,
        )
    )
    assert t.current_hp < 1000
    if cl == 31:
        assert bond(o)["stage"] == 3
    else:
        zone = next(z for z in e.state.zones.values() if z.active)
        assert zone.trigger_profile["difficult"] == "hostile" and zone.trigger_profile["profile"]["opens_lesser_walls"]
        e.state.round_number += 11
        _turn_of(e, OWNER)
        assert not zone.active


def test_void_interception():
    e, o, t = table("it_was_already_there", cl=21)
    b = shape(e, o, "hunter")
    t.position = Position(x=3, y=7)
    choose(e, "substitute", "chaos_wing")
    hit(e, t, o)
    assert o.current_hp == 60 and not b.active and bond(o)["group"] == "chaos_wing"


@pytest.mark.parametrize("path", ["body_refining", "spirit_awakening", "chakra"])
def test_path_gifts(path):
    e, o, t = table(path=path)
    b = shape(e, o, "wing")
    if path == "body_refining":
        assert b is o and o.temporary_hp == 30
        assert o.resources["resource:core.stamina"] == 97
        assert bond(o)["rule"]["saves_against_of"] == ["grapple", "shove"]
    elif path == "spirit_awakening":
        assert bond(o)["all_senses"] and "charmed" in bond(o)["rule"]["save_against"]["against"]
    else:
        shape(e, o, "hunter")
        assert o.temporary_hp == 4


def test_world_starts_at_six_and_returns_to_three():
    e, o, t = table("before_heaven_and_earth", "the_guest_who_was_here_first", "seven_days_in_one_breath", cl=40)
    b = shape(e, o, "hunter")
    assert bond(o)["stage"] == 6
    _use(e, OWNER, "seven_days_in_one_breath")
    e.end_turn()
    assert e.state.current_actor_id == b.entity_id
    e.end_turn()
    assert b.active and bond(o)["stage"] == 3
