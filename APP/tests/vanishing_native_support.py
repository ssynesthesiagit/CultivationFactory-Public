"""Support for the Vanishing Technique table tests: the CL14 Ninpo fixture, its activation and
condition checks. Used by test_mgr_t15_vanishing_boundaries.py and test_mgr_t15_vanishing_damage.py."""
from tests.worker2_support import fixture, settle

NINPO = "tianxia.subpath.qi.ninpo_adept.feature."


VANISH = NINPO + "vanishing_technique"


FEATURES = [NINPO + "shadow_step", NINPO + "smoke_veil", NINPO + "hidden_strike", VANISH]


TRUE_SIGHT_FEATURES = ["TAL_THE_HIDDEN_EYE_DISCERN_ILLUSIONS",
                       "TAL_THE_HIDDEN_EYE_PIERCING_SENSES", "TAL_THE_HIDDEN_EYE_TRUE_SIGHT"]


def held(actor, name):
    return [c for c in actor.conditions.values() if c.condition_id == "condition:typed." + name]


def setup(tmp_path, talents=(), **kwargs):
    combat, table, mid = fixture(tmp_path, talents, cl=14, owner_features=FEATURES,
        owner_path="Qi Cultivation", foe_position={"x": 4, "y": 5},
        battlefield_transform=lambda arena: arena.update(terrain_regions=[]), **kwargs)
    # Keep the complete CL14 progression. Choose the printed non-displacing
    # rider through a native setting, so attack tests keep the foe's Reactions.
    settle(table, mid, offered(combat, mid, lambda s: s.endswith(".ninpo.hidden_strike.vanish")).candidate_id)
    return combat, table, mid


def is_vanishing(source_id):
    # Structured id: the native Vanishing Technique action (authority mechanic id), never its printed label.
    return str(source_id).endswith(".feature.vanishing_technique")


def offered(combat, mid, match, *, target=None, at=None):
    """The offered candidate whose source id the predicate accepts."""
    engine = combat._load_session(mid).engine
    rows = [c for c in engine.legal_candidates() if match(str(c.source_definition_id))
            and (target is None or c.target_ids == (target,))
            and (at is None or (c.destination is not None and (c.destination.x, c.destination.y) == at))]
    assert rows, "no offered candidate matched the source id"
    return rows[0]


def activate(combat, table, mid):
    settle(table, mid, offered(combat, mid, is_vanishing).candidate_id)
