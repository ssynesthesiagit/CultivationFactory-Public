"""Powers that hold while a form or aura is up: one test per shape, one row per ability, real buttons and real hits."""
import pytest

from tests.foundation_fight import Fight, FOE, ME
from tests.h1_support import ready, script, use

T = "tianxia.talent."
SEED = "TAL_DAEMONIC_CULTIVATION_DEMON_SEED"
DEMON = T + "daemonic_cultivation."
ESSENCE = "resource:named.devoured_essence"


def press(f, name):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, [1] * 14)
    use(f.e, name, None)


def button(f, start):
    f.e.state.current_actor_id = ME
    ready(f.e)
    return next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(start))


def bone_regeneration(f):
    from combat import typed_reactions

    f.me.current_hp = 40
    typed_reactions.on_turn_start(f.e, f.me)
    return f.me.current_hp - 40, f.me.resources[ESSENCE]


def devil_qi(f):
    press(f, button(f, f"Hunger-Refining Breath at {f.foe.position.x},{f.foe.position.y}"))
    return f.me.resources[ESSENCE]


def heaven_spiting(f):
    f.me.current_hp = 5
    f.foe_hits(50)
    return f.me.current_hp, f.me.resources.get("resource:named.corruption", 0)


# ids, essence held, what happens, result before Demon Seed, result after it (Devour Essence itself gives 1 for the failed save)
DEMON_RIDERS = [
    ([DEMON + "devour_the_scripture_fragment_demon_bone_regeneration"], 3, bone_regeneration, (0, 3), "healed"),
    (["insight.devil-qi-circulation", DEMON + "hunger_refining_breath_hunger"], 0, devil_qi, 1, 2),
    ([DEMON + "heaven_spiting_recovery_hunger"], 3, heaven_spiting, (0, 0), (1, 1)),
]


@pytest.mark.parametrize("ids,essence,moment,unseeded,seeded", DEMON_RIDERS)
def test_demon_seed_riders(ids, essence, moment, unseeded, seeded):
    def fight(seed):
        f = Fight([*ids, SEED], qi=15, devoured_essence=essence, cl=15)
        if seed:
            press(f, "Demon Seed")
        return f

    assert moment(fight(False)) == unseeded
    got = moment(fight(True))
    if seeded == "healed":
        assert got[0] > 0 and got[1] == essence - 1
    else:
        assert got == seeded


@pytest.mark.parametrize("option,condition", [("Halt", "condition:typed.reaction_denied"), ("Kneel", "condition:typed.prone")])
def test_commanding_voice_options(option, condition):
    f = Fight(["tianxia.subpath.qi.kiai_master.feature.commanding_voice"], qi=9, cl=15)
    press(f, "Commanding Voice: " + option)
    assert any(c.condition_id == condition for c in f.foe.conditions.values())


AURAS = [
    (T + "death.court_of_the_ninth_grave_death_domain", "Court of the Ninth Grave", "undead", "armor_class"),
    (T + "beastmastery.ten_thousand_beast_procession_tamer_sovereign_form", "Ten-Thousand-Beast Procession", "beast", "speed"),
]


@pytest.mark.parametrize("ability,name,kind,bonus", AURAS)
def test_aura_bonus_only_for_its_creature_kind(ability, name, kind, bonus):
    for types in ((), (kind,)):
        f = Fight([ability], qi=9, cp=9, martial_focus=1, cl=15)
        f.ally.creature_types = types
        press(f, name)
        fields = {m.target_field for m in f.ally.modifiers.values()}
        assert any(bonus in field for field in fields) == bool(types)
