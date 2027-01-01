"""Which second effect a Base Form can carry, as the compiler judges it (combat.forged.secondary_fit)."""
import json

from combat.action_text import forged_told, forged_untold
from combat.factory_compiler import TYPED_AUTHORITY, _every_row, compile_character
from combat.forged import PRINTED_PATH, mechanic_for, price, rules, secondary_fit
from character_creation.constructed_arts import forging_authority as printed
from character_creation.constructed_arts.forged_technique import construct_forged_technique, delivered_design, design_mechanics
from character_creation.constructed_arts.forging_authority import load_forging_authority
from tests.auto_support import ME, SHEET
from tests.test_grow1_abilities import ROOT

MECHANICS = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]
PRIMARY = "FIRE_TAL_FLAME_LASH"          # single-target attack on Fire
AREA = "tianxia.talent.air.cyclone_prison_storm"          # save + zone over enemies_in_area (Air)
TARGET_MOVE = "ASH_TAL_ASHEN_BURIAL"   # target condition with an effect the compiler carries
SELF_MOVE = "tianxia.talent.air.arrow_turning_breath_guard"  # ally modifier extracted but dropped by Ward/Movement


def test_weapon_form_refuses_area_and_accepts_a_target_effect():
    assert secondary_fit("strike", PRIMARY, AREA, MECHANICS)[0] is False
    assert secondary_fit("strike", PRIMARY, TARGET_MOVE, MECHANICS)[0] is True


def test_area_form_takes_the_area_effect():
    assert secondary_fit("zone", PRIMARY, AREA, MECHANICS)[0] is True
    assert secondary_fit("burst", PRIMARY, AREA, MECHANICS)[0] is True


def test_ward_refuses_hostile_effects_and_dropped_ally_modifiers():
    fits, reason = secondary_fit("ward", PRIMARY, AREA, MECHANICS)
    assert fits is False and "Ward" in reason
    fits, reason = secondary_fit("ward", PRIMARY, SELF_MOVE, MECHANICS)
    assert not fits and "drops" in reason


def test_movement_form_carries_foe_effects_along_the_way():
    assert secondary_fit("movement", PRIMARY, TARGET_MOVE, MECHANICS) == (True, "")
    assert secondary_fit("ward", PRIMARY, "tianxia.talent.air.clear_the_air_flowing_step", MECHANICS)[0] is False


def test_every_augment_and_drawback_offered_changes_what_some_technique_does():
    """A piece that compiles to nothing would be paid for and do nothing (Lingering Effect, Additional Target and Backlash once did)."""
    def compiled(talent, form, piece=None, kind="augments"):
        own = [{f"{kind[:-1]}_id": piece, "display_name": piece}] if piece else []
        technique = {"name": "Probe", "base_form": {"form_id": form}, "primary_aspect_effect": {"talent_id": talent}, "secondary_aspect_effects": [], "augments": [], "drawbacks": [],
                     "action_type": "action", "design_policy": "single_resolution_v1", kind: own}
        return mechanic_for(technique, MECHANICS)

    paid_elsewhere = {"reaction_activation", "bonus_action_activation", "once_per_short_rest", "once_per_long_rest"}  # the record's own action type and limits
    for kind in ("augments", "drawbacks"):
        for piece in set(rules()[kind]) - paid_elsewhere:
            assert any(compiled(talent, form, piece, kind) != compiled(talent, form) for talent in (PRIMARY, "FIRE_BASE_IGNITE", "ASH_TAL_CINDER_BURST") for form in rules()["forms"]), piece


def test_a_technique_does_what_its_art_takes_over_from_another_art():
    """"The target can use its Reaction to Mend the Pulse": a technique made of it heals. The reference to the other art alone did nothing."""
    made = {"name": "Late Mending", "base_form": {"form_id": "strike"}, "action_type": "action", "primary_aspect_effect": {"talent_id": "tianxia.talent.life.latent_healing", "talent_name": "Latent Healing"}}
    bundle = compile_character({**SHEET, "equipment": [], "forged_techniques": [made]}, actor_id=ME)
    [row] = [row for row in bundle["action_catalog"] if row["display_name"] == "Late Mending"]
    kinds = {each.get("type") for each in _every_row(row["parameters"]["typed"]["effects"])}
    assert "healing" in kinds and "same_effects" not in kinds
    arts = [art for art in design_mechanics().values() if art.get("aspect_id")]
    assert not [art["name"] for art in arts for each in _every_row([art.get("effects"), art.get("options")]) if each.get("type") == "same_effects" and "of" in each]


def test_same_aspect_and_unknown_form_are_refused_with_plain_words():
    assert secondary_fit("zone", PRIMARY, PRIMARY, MECHANICS) == (False, "One effect per Aspect.")
    assert secondary_fit("nope", PRIMARY, AREA, MECHANICS)[0] is False


def test_creation_time_forging_accepts_authority_bound_base_abilities(tmp_path):
    from character_creation.constructed_arts.forged_technique import _effect_row

    disease = MECHANICS["DISEASE_BASE_SOW_THE_FEVER_SEED"]
    poison = MECHANICS["POISON_BASE_DELIVER_THE_DOSE"]
    source_row = lambda effect: {
        "talent_id": effect["mechanic_id"], "aspect_id": effect["aspect_id"],
        "display_name": effect["name"],
        "source": {"source_id": "typed_mechanics_authority", "path": effect["source"]["path"],
                   "source_hash": effect["source"]["text_sha256"]},
        "published_text": json.loads((TYPED_AUTHORITY.parent / "typed_mechanics" / "rules_text.json").read_bytes())[effect["mechanic_id"]],
    }
    request = {"seed": "base-effect-regression", "project_id": "fixture", "cl": 6, "pb": 3,
               "path_id": "tianxia.path.qi_cultivation", "key_ability": "INT",
               "known_aspects": [{"aspect_id": disease["aspect_id"], "display_name": "Disease"},
                                 {"aspect_id": poison["aspect_id"], "display_name": "Poison"}],
               "known_talents": [source_row(disease), source_row(poison)],
               "concept": {"base_form": "strike", "primary_talent_id": disease["mechanic_id"],
                           "secondary_talent_ids": [poison["mechanic_id"]]}}
    technique = construct_forged_technique(load_forging_authority(ROOT), request, generator_version=3, design_policy=None)
    assert technique["primary_aspect_effect"]["talent_id"] == disease["mechanic_id"]
    assert technique["secondary_aspect_effects"][0]["talent_id"] == poison["mechanic_id"]
    assert _effect_row(source_row(disease), {"aspect_id": disease["aspect_id"], "display_name": "Disease"})["talent_id"] == disease["mechanic_id"]


def test_legacy_compilation_stays_unchanged_even_for_hidden_composites():
    primary = "DISEASE_BASE_SOW_THE_FEVER_SEED"
    secondary = "POISON_BASE_DELIVER_THE_DOSE"
    technique = {"name": "Fever Dose", "base_form": {"form_id": "strike", "display_name": "Strike"},
                 "primary_aspect_effect": {"talent_id": primary},
                 "secondary_aspect_effects": [{"talent_id": secondary, "talent_name": "Deliver the Dose"}],
                 "augments": [], "drawbacks": [], "action_type": "action"}
    action = mechanic_for(technique, MECHANICS)
    assert action and action["kind"] == "forged_technique" and action["base_form"] == "strike"
    hit_effects = action["effects"][0]["on_hit"]
    damage = next(row for row in hit_effects if row.get("type") == "damage")
    assert {"necrotic", "poison", "psychic", "acid"} <= set(damage["damage_types"])
    assert any(row.get("mark") == "Contagion Token" for row in hit_effects)
    assert any(row.get("type") == "save" for row in hit_effects)

    # Existing techniques continue to use stable talent ids.
    saved = dict(technique, primary_aspect_effect={"talent_id": PRIMARY},
                 secondary_aspect_effects=[{"talent_id": "ASH_TAL_ASHEN_BURIAL", "talent_name": MECHANICS["ASH_TAL_ASHEN_BURIAL"]["name"]}])
    assert mechanic_for(saved, MECHANICS) is not None


def test_a_counter_built_on_an_event_talent_answers_that_event():
    """Weather Backlash answers a melee hit on a Sky Mantle bearer: a Counter forged from it does, for its CP and the Reaction."""
    from tests.foundation_fight import Fight, FOE, ME

    counter = {"technique_id": "forged:backlash", "name": "Backlash Counter", "base_form": {"form_id": "counter"},
               "primary_aspect_effect": {"talent_id": "TAL_WEATHER_WEATHER_BACKLASH"}, "action_type": "reaction",
               "design_policy": "single_resolution_v1"}
    f = Fight(["TAL_WEATHER_WEATHER_BACKLASH"], qi=9, forged=[counter])
    answered = lambda: [e for e in f.e.events if e.event_type == "PASSIVE_TRIGGERED" and e.source_definition_id == "forged:backlash"]
    f.foe_hits()
    assert not answered() and f.pool("qi") == 9  # no Sky Mantle, no Backlash
    f.me_uses("Sky Mantle: Cold", ME)
    held = f.pool("qi")
    f.foe_hits()
    assert len(answered()) == 1 and answered()[0].target_ids == (FOE,)
    assert f.pool("qi") == held - 3 and not f.me.reaction_available
    # The same technique as a Strike lands the first of the talent's effects on whoever it hits.
    strike = mechanic_for({**counter, "base_form": {"form_id": "strike"}, "action_type": "action"}, MECHANICS)
    assert [row["type"] for row in strike["effects"][0]["on_hit"]] == ["damage"]


def test_an_art_that_deals_damage_gives_its_blow_to_a_technique_and_keeps_what_only_it_can_do(caplog):
    """Killing Pounce bites deeper into your Prey in a Strike too. Drive the Vessel's vessel and the foes around an arrow's first stay with the art, and so does an art paid in HP."""
    from tests.foundation_fight import FOE, Fight

    pounce, vessel = "tianxia.talent.predator.killing_pounce", "tianxia.talent.chakra_imbuement.drive_the_vessel"
    arrow, banyan = "tianxia.talent.barrage.one_arrow_becomes_ten_thousand", "tianxia.talent.drain.hungry_banyan_root_canon"
    strike = lambda art: {"technique_id": "forged:blow", "name": "Blow", "base_form": {"form_id": "strike"}, "primary_aspect_effect": {"talent_id": art, "talent_name": "Art"}, "action_type": "action"}
    f = Fight([pounce, "tianxia.talent.predator.name_the_prey"], cl=12, qi=30, forged=[strike(pounce)])

    def blows():
        f.foe.current_hp = f.foe.maximum_hp
        start = len(f.e.events)
        f.me_hits("Blow")
        return sum(e.event_type == "DAMAGE_COMMITTED" for e in f.e.events[start:])

    before = blows()
    f.me_uses("Name the Prey", FOE)
    assert before and blows() == before + 1 and not caplog.records
    for art, gives in ((vessel, ["damage"]), (arrow, ["damage", "ignore_resistance"])):
        assert [row["type"] for row in mechanic_for(strike(art), MECHANICS)["effects"][0]["on_hit"]] == gives
    assert forged_untold(mechanic_for(strike(banyan), MECHANICS), {"cl": 12, "pb": 4, "key_mod": 4, "save_dc": 16, "ability_mods": {}})


def test_a_technique_costs_what_its_arts_cost():
    """A 12-CP art went for 1 CP once it was put into a technique, and a second art's Focus was free."""
    authority = json.loads(PRINTED_PATH.read_bytes())
    eclipse, focus = "tianxia.talent.dark.eclipse_of_the_black_sun_midnight#eclipse_of_the_black_sun", "TAL_BRUTE_MOUNTAIN_MOVING_PALM"

    def cp(primary, seconds=(), augments=(), drawbacks=()):
        rows = [printed.augment(authority, key) for key in augments], [printed.drawback(authority, key) for key in drawbacks]
        return price(authority, printed.base_form(authority, "projection"), primary, seconds, *rows, MECHANICS)[0]["final"]

    assert cp(eclipse) == 12
    assert cp(eclipse, augments=["increased_damage"]) == 13 and cp(eclipse, augments=["increased_damage"], drawbacks=["once_per_long_rest"]) == 12
    assert cp(eclipse, [focus]) == 13


def test_an_art_that_takes_damage_off_a_blow_does_so_in_a_counter_and_its_card_says_so():
    """Cushion the Blow was refused as a Counter, because the card had no words for what it takes off."""
    from tests.foundation_fight import Fight

    art = "TAL_FORCE_CUSHION_THE_BLOW"
    counter = {"technique_id": "forged:cushion", "name": "Soft Landing", "base_form": {"form_id": "counter"}, "primary_aspect_effect": {"talent_id": art, "talent_name": "Cushion the Blow"},
               "action_type": "reaction", "design_policy": "single_resolution_v1", "table_choices": {"trigger": "A foe within 30 feet hits you with an attack"}}
    made, numbers = mechanic_for(counter, MECHANICS), {"cl": 12, "pb": 4, "key_mod": 4, "save_dc": 16, "ability_mods": {}}
    assert not forged_untold(made, numbers, counter["table_choices"]["trigger"]) and forged_told(counter, made, numbers)[1:] == ["The blow deals 3d10+4 less damage."]
    assert forged_untold(made, numbers, "A foe within your reach misses you with an attack")  # nothing was dealt, so nothing is taken off
    f = Fight([art], cl=12, qi=30, forged=[counter])
    f.foe_hits(24)
    assert f.me.maximum_hp - f.me.current_hp < 24 - 6


def test_a_counter_that_does_just_what_its_art_does_says_so():
    """Witness My Hand as a Counter said when it may be used and not what it does."""
    def lines(art, trigger):
        counter = {"name": "Answer", "base_form": {"form_id": "counter"}, "primary_aspect_effect": {"talent_id": art, "talent_name": "Art"}, "action_type": "reaction",
                   "design_policy": "single_resolution_v1", "table_choices": {"trigger": trigger}}
        return forged_told(counter, delivered_design(counter), {"cl": 15, "pb": 5, "key_mod": 5, "save_dc": 18, "ability_mods": {}})[1:]

    hit = "A foe within 30 feet hits you with an attack"
    assert lines("tianxia.talent.tab_beetle.witness_my_hand", hit) == ["The foe that set it off takes 5d8 psychic damage and it cannot take Reactions until the end of its next turn."]
    assert lines("tianxia.talent.iron_fist.iron_forearm_guard_reaction_0_cp", hit) == [
        "The foe that set it off gains your Opened mark until the end of your next turn if no damage is left.", "The blow deals 10 less damage."]  # both of its amounts, as one
    assert lines("tianxia.talent.vitality.hundred_pulse_choir", hit) == ["Up to 12 allies within 60 feet: each regains 10d8+5 hit points."]
    assert not lines("tianxia.talent.alchemy.the_whole_table_eats", hit)  # a pill from the belt is no part of a technique


def _sun_visual(*secondary):
    from combat.factory_compiler import _zone_visual
    technique = {"name": "Black Sun", "technique_id": "forge.7", "base_form": {"form_id": "zone"},
                 "primary_aspect_effect": {"talent_id": "tianxia.talent.dark.eclipse_of_the_black_sun_midnight#eclipse_of_the_black_sun"},
                 "secondary_aspect_effects": [{"talent_id": key} for key in secondary]}
    return _zone_visual(mechanic_for(technique, MECHANICS), "", {}, None)


def test_forged_sun_keeps_the_dark_art():
    visual = _sun_visual()
    assert visual["material"] == "darkness" and visual["technique_id"] == "forge.7"
    assert "secondary" not in visual


def test_forged_zone_keeps_the_first_different_art():
    assert _sun_visual("DARK_BASE_SHADOW_BOLT", PRIMARY, AREA)["secondary"] == "fire"


def test_a_ward_forged_to_answer_being_targeted_stands_before_the_roll():
    """It guards whoever was aimed at, you or a friend, and the AC of an answer to a hit counts against the blow that set it off."""
    from tests.foundation_fight import ALLY, FOE, ME, Fight
    from tests.h1_support import script, use

    skin = "tianxia.talent.metal.iron_skin_moment_reaction_when_hit_1_cp"
    for trigger, aimed_at, ac in (("A foe within 30 feet targets you with an attack or a technique", ME, 18),
                                  ("A foe within 30 feet targets you or an ally with an attack", ALLY, None)):
        f = Fight([skin], cl=12, qi=30, allies=[skin], forged=[{
            "technique_id": "forged:ward", "name": "Iron Ward", "base_form": {"form_id": "ward"}, "action_type": "reaction",
            "primary_aspect_effect": {"talent_id": skin}, "augments": [{"augment_id": "reaction_activation"}], "trigger": trigger}])
        guarded = f.e.state.actors[aimed_at]
        for actor, steps in ((f.foe, 1), (f.ally, 2)):
            actor.position = f.me.position.model_copy(update={"x": f.me.position.x + steps})
        f.me.reaction_available = f.foe.action_available = True
        f.e.state.current_actor_id = FOE
        script(f.e, [2])
        rolled, = [e.payload for e in use(f.e, "Unarmed Strike", aimed_at, actor_id=FOE) if e.event_type == "ATTACK_ROLLED"]
        assert guarded.temporary_hp == 4 and not f.me.reaction_available
        assert ac in (None, rolled["target_ac"])
