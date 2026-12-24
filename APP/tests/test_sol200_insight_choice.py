"""SOL200: automatic builds take a Cultivation Insight when it is the better pick.

Root cause: production envelopes keep each Insight's typed authority (with its
Realm cap) in ``typed_choice_authority_by_slot.insight_priorities``, not on the
compact row, so the SOL190 advice saw no cap and never recommended an Insight.
"""


from character_creation.insight_build_policy import insight_use, unverified_prerequisites

# Synthetic printed-shape descriptions for the classifier cases below. The classifier reads
# printed-shape markers (combat words, downtime words, a Prerequisite line, CP/Qi use), so each
# case feeds a short invented text carrying the same markers instead of a quoted record. The
# Bible printed format (Prerequisite, Ability Bonus and Repeatable on one line) is a different
# input shape and is not what these cases pin.
SYNTHETIC = {
    "insight.body-like-water": "Your guard slips waves aside.\n\nIn combat, gain Armor Class while you move.",
    "insight.legacy-pressure-intensification": "**Prerequisite:** domain pressure, CL8+\n\nYour pressure grows in combat.",
    "insight.legacy-dao-bound-weapon": "During downtime, maintain the bound weapon.",
    "insight.legacy-comprehension-through-battle": "During downtime, study battles to learn.",
    "insight.legacy-heavens-luck": "In combat, improve attack rolls.",
    "insight.arsenal-script-custodian": "During downtime, maintain owned weapons over hours.",
    "insight.legacy-walking-the-ten-thousand-li-circuit": "During downtime, walk the circuit.",
    "insight.legacy-quiet-foundation": "During downtime, rest quietly.",
    "insight.legacy-pill-connoisseur": "During downtime, craft pills.",
    "insight.legacy-heavenly-comprehension": "During downtime, study scriptures.",
    "insight.legacy-empowered-technique": "Spend 1 CP when you hit in combat.",
    "insight.expanded-dantian": "Your Qi grows.\n\nWhen you spend Qi, your techniques strengthen.",
    "insight.loaded-destiny": "Before your next Full Cultivation Session, in combat replace attack rolls and saving throws.",
}


def _printed(insight_id):
    return SYNTHETIC[insight_id]


def test_use_evidence_comes_from_printed_text_and_owned_choices():
    owned = {"tianxia.path.qi_cultivation", "tianxia.aspect.flowing_river", "tianxia.talent.flowing_river.empty_step_footwork"}
    aspect_row = {"description": _printed("insight.body-like-water"),
                  "prerequisites": [{"kind": "aspect", "operator": "requires", "target_id": "tianxia.aspect.flowing_river"}]}
    assert insight_use(aspect_row, owned)[0] == 3
    assert insight_use(aspect_row, {"tianxia.path.qi_cultivation"}) is None
    # Untyped printed prerequisites (a Path feature, a bond) are not assumed.
    pressure = {"description": _printed("insight.legacy-pressure-intensification"),
                "prerequisites": [{"kind": "path", "operator": "requires", "target_id": "tianxia.path.spirit_awakening"}]}
    assert unverified_prerequisites(pressure, {"tianxia.path.spirit_awakening"}) == ["domain pressure"]
    assert insight_use(pressure, {"tianxia.path.spirit_awakening"}) is None
    assert insight_use({"description": _printed("insight.legacy-dao-bound-weapon"), "prerequisites": []}, owned) is None
    # Downtime-only benefits are not use; combat statistics are.
    assert insight_use({"description": _printed("insight.legacy-comprehension-through-battle"), "prerequisites": []}, {"x"}) is None
    assert insight_use({"description": _printed("insight.legacy-heavens-luck"), "prerequisites": []}, {"x"})[0] == 1


def test_owned_aspect_downtime_only_insight_is_not_recommended_but_mixed_is():
    # Review finding 2: owning the prerequisite Aspect is not use when the
    # whole printed benefit is a downtime project.
    weapons = {"description": _printed("insight.arsenal-script-custodian"),
               "prerequisites": [{"kind": "aspect", "operator": "requires", "target_id": "tianxia.aspect.weapons"}]}
    assert insight_use(weapons, {"tianxia.aspect.weapons"}) is None
    mixed = {"description": _printed("insight.body-like-water"),
             "prerequisites": [{"kind": "aspect", "operator": "requires", "target_id": "tianxia.aspect.flowing_river"}]}
    assert insight_use(mixed, {"tianxia.aspect.flowing_river"})[0] == 3
    # Downtime paragraphs do not hide a combat use elsewhere in the benefit.
    assert insight_use({"description": "**Prerequisite:** CL4+\n\nDuring downtime, keep a ledger.\n\n"
                                       "When you are hit, use your Reaction to halve the damage.", "prerequisites": []},
                       {"x"})[0] == 1
    for downtime in ("insight.legacy-walking-the-ten-thousand-li-circuit", "insight.legacy-quiet-foundation",
                     "insight.legacy-pill-connoisseur", "insight.legacy-heavenly-comprehension"):
        assert insight_use({"description": _printed(downtime), "prerequisites": []},
                           {"tianxia.aspect.fire", "tianxia.path.qi_cultivation"}) is None, downtime


def test_reasons_use_player_facing_names():
    row = {"description": _printed("insight.body-like-water"),
           "prerequisites": [{"kind": "talent", "operator": "requires", "target_id": "tianxia.talent.flowing_river.empty_step_footwork"}]}
    owned = {"tianxia.talent.flowing_river.empty_step_footwork"}
    assert insight_use(row, owned, {"tianxia.talent.flowing_river.empty_step_footwork": "Empty Step"})[1].startswith("builds on your Empty Step")
    fallback = insight_use(row, owned)[1]
    assert "TAL" not in fallback.upper().split() and "Tal " not in fallback and "_" not in fallback
    resource = insight_use({"description": _printed("insight.legacy-empowered-technique"), "prerequisites": []},
                           {"tianxia.aspect.fire"})[1]
    assert "Cultivation Points" in resource and "CP" not in resource.split()
    assert "combat benefit" not in insight_use({"description": _printed("insight.legacy-heavens-luck"),
                                                "prerequisites": []}, {"x"})[1]
