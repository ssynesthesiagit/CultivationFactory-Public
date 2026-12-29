"""A paid answer and its bonus action share one Wheel use even when both actions are ready."""
from combat import typed_reactions
from tests import athletics_sweep_support as fight
from tests.h1_support import finish_direct_setup


def test_wheel_answer_spends_the_same_round_as_its_free_form():
    path = "tianxia.path.chakra"
    source = path + ".feature.still_the_mind"
    sheet = fight._sheet(None, [], {}, cl=5)
    sheet["identity"].update(path="Chakra", key_ability="WIS")
    sheet["ability_scores_and_statistics"]["primary_resource"] = {"name": "Chakra Points", "maximum": 15}
    sheet["path_and_subpath"] = {"path_record_ids": [path], "path_feature_record_ids": [source],
                                 "wheels": {"open": ["crown"], "primary": ["crown"], "foundation": [], "center": []}}
    engine = fight._engine(fight.compile_character(sheet, actor_id=fight.ME))
    finish_direct_setup(engine)
    actor = fight._ready(engine)
    assert any(name.startswith("Still the Mind") for name in fight._legal(engine))
    roll = engine.roller.d20(modifier=actor.saving_throws["DEX"], actor_id=actor.entity_id, reason="SAVE:test:wave:DEX", mode="NORMAL")
    with engine.d20_scope({"kind": "save", "actor_id": actor.entity_id, "ability": "DEX", "source_id": "test:wave"}):
        save = typed_reactions.on_save(engine, actor, "DEX", roll.total + 2, roll, "test:wave")
    assert save.total == roll.total + 2
    assert actor.resources["resource:core.chakra"] == 14
    assert not any(name.startswith("Still the Mind") for name in fight._legal(engine))
