"""The first level of a draft as the ordered list of events a character is built from."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from combat.tabletop import SKILLS
from creation_training_authority import CREATION_TRAINING_ASPECT_CHANNEL, CREATION_TRAINING_TALENT_CHANNEL, constructed_outcome, constructed_source

ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")
SKILL_ABILITY = dict(SKILLS)
STARTING_STATE = "tianxia.source.canon.authority.manifest.p2a.json"


def numbers(picks: list[str]) -> dict[str, int]:
    """["STR:2", "DEX:1"] as {"STR": 2, "DEX": 1}."""
    return {name: int(value) for name, value in (pick.split(":") for pick in picks)}


def being(choices: dict[str, list[str]]) -> dict[str, Any]:
    birth = {key: choices[key][0] for key in ("people", "likeness", "hunger", "core") if choices.get(key)}
    if chosen := choices.get("spiritual_body"):
        birth["spiritual_body"], _, mark = chosen[0].partition(":")
        birth["mastered"] = mark == "mastered"
    return birth


def path_level(rules: Any, choices: dict[str, list[str]], cl: int) -> list[dict[str, Any]]:
    from character_creation.path_attainment import native_path_progressions

    return native_path_progressions([rules.record(path_id) for path_id in choices["path"]], cl)


def build(rules: Any, choices: dict[str, list[str]], kit: dict[str, Any]) -> list[dict[str, Any]]:
    """The events of level 1. What later levels bring is growth, as for any character levelled at the table."""
    one = {slot: picks[0] for slot, picks in choices.items() if picks}
    rows: list[dict[str, Any]] = []

    def add(kind: str, record_id: str, channel: str, cl: int = 1, **parameters: Any) -> None:
        rows.append({"kind": kind, "effective_cl": cl, "record_id": record_id, "acquisition_channel": channel, "parameters": parameters})

    add("starting_state", STARTING_STATE, "source-document", cl=0, ability_scores=numbers(choices["scores"]))
    add("background_acquisition", one["background"], "background-selection", increases=numbers(choices["background_ability"]))
    if "background_aspect" in one:
        add("background_aspect_acquisition", one["background_aspect"], "background-grant")
        add("background_talent_acquisition", one["background_talent"], "background-grant")
    add("origin_insight_acquisition", one["origin"], rules.origin_channel(one["origin"]))
    for path_id in choices["path"]:
        add("path_acquisition", path_id, "path-selection", key_ability=one[f"key:{path_id}"])
    add("method_acquisition", one["method"], "method-acquisition")
    add("method_activation", one["method"], "method-activation")
    if "aspect" in one:
        add("ai_bootstrap_aspect_acquisition", one["aspect"], "ai-bootstrap-free-cl1-aspect")
        add("ai_bootstrap_talent_acquisition", one["aspect_talent"], "ai-bootstrap-free-cl1-talent")
    progressions = path_level(rules, choices, 1)
    add("level_advance", progressions[0]["automatic_feature_record_ids"][0], "level-advance", native_path_progressions=progressions)
    for slot, record_id in enumerate(choices.get("training:1", []), 1):
        route = rules.training_route(record_id)
        shared = {"slot": slot, "choice_type": route["choice_type"], "source": constructed_source(route, choice_type=route["choice_type"]), "outcome": constructed_outcome()}
        if route["choice_type"] == "known_aspect_talent":
            add("creation_training_talent_acquisition", record_id, CREATION_TRAINING_TALENT_CHANNEL, **shared)
        else:
            bonus = one[f"bonus:{record_id}"]
            add("creation_training_aspect_acquisition", record_id, CREATION_TRAINING_ASPECT_CHANNEL, **shared, bonus_talent_id=bonus)
            add("new_aspect_bonus_talent_acquisition", bonus, "new-aspect-bonus", entitlement_attempt_id=f"creation-training:1:{slot}:{record_id}")
    if "talent:1" in one:
        add("level_talent_acquisition", one["talent:1"], "ai-bootstrap-free-cl1-talent")
    add("equipment_acquisition", kit["record_id"], kit["compatibility"]["factory"]["stage2_authority"]["allowed_channels"][0], **deepcopy(kit.get("event_parameters") or {}))
    for target in ("foundation", "manuals", "forged_techniques"):
        add("typed_none", f"tianxia.c1a.none.{target}", "typed-none", target=target, reason_code="not_selected_for_c1a_proof", reason=f"No {target.replace('_', ' ')} yet.")
    return rows
