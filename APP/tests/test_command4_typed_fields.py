"""The Ashfall option shared by Command 4 and the combat action compiler, and the typed economy table."""
from copy import deepcopy
from pathlib import Path

import json
import re

import pytest

from app.core import FoundryError, sha256_json
from factory_authoring.command4_actions import produce_action_documents
from factory_authoring.command4_provider import Command4ProviderAuthoring
from non_sphere_authority.subpath_excerpts import resolve_bible

from tests.command4_provider_fixture_support import seal_command4_workspace
from tests.rider_sheet_support import authority, bundle


def test_lingering_ashfall_uses_the_reviewed_option_cost():
    record = "ASH_BASE_ASHFALL"
    original = authority()
    mechanic = deepcopy(original["mechanics"][record])
    option, = mechanic["options"]
    assert option["cost"] == [[{"resource": "cp", "amount": 2}]]

    # A revised option price must reach both the menu label and the actual charge.
    option["cost"][0][0]["amount"] = 3
    revised = {**original, "mechanics": {**original["mechanics"], record: mechanic}}
    character = bundle([record], actor_id="actor:ash", authority_doc=revised)
    action, = [action for action in character["action_catalog"]
               if action["parameters"].get("lingering_area") == record]
    assert action["display_name"] == "Lingering Ashfall (3 CP)"
    assert action["costs"] == [["resource:core.qi", 3]]


def test_book_two_ashfall_is_prepared_from_its_owning_aspect(tmp_path, monkeypatch):
    record_id = "ASH_BASE_ASHFALL"
    root = Path(__file__).resolve().parents[1]
    rules = json.loads((root / "authority/typed_mechanics/rules_text.json").read_text(encoding="utf-8"))
    text, provenance = resolve_bible(record_id, rules[record_id])
    mechanics = authority()["mechanics"]
    mechanic = mechanics[record_id]
    owner = mechanic["sphere_id"]
    card = {
        "record_id": record_id, "display_name": mechanic["name"], "parent_sphere_id": owner,
        "full_description": text, "source_packet_ids": ["acquisition"],
        "source": {
            "path": provenance["path"], "anchor": f"line:{provenance['line']}",
            "sha256": provenance["file_sha256"],
        },
    }
    packet = {"packet_id": "acquisition", "record_id": owner}
    documents = produce_action_documents([card], acquisition_packets=[packet])
    candidate, = documents["Action_Authoring_Candidates.json"]["candidates"]
    assert candidate["record_id"] == record_id
    assert candidate["action_type"] == "action"
    assert candidate["full_description"] == text
    identity = sha256_json(mechanic)
    assert candidate["mechanics_source"] == {"record_id": record_id, "typed_row_sha256": identity}
    surface = documents["Complete_Action_Surface.json"]
    assert surface["unresolved"] == []
    action, = surface["actions"]
    assert action["record_id"] == record_id
    option, = action["resource_cost_options"]
    assert option["label"] == "Lingering Ashfall (2 CP)"
    assert [(row["resource_id"], row["amount"]) for row in option["resource_costs"]] == [("RES_CP", 2)]

    seal_command4_workspace(tmp_path, documents, [packet])
    service = Command4ProviderAuthoring(workspace_root=tmp_path)
    prepared = service.prepare("project.ash")
    assert prepared["candidate_ids"] == [record_id]
    assert prepared["provider_field_domain_bindings_by_record_id"][record_id]["mechanics_sha256"] == identity
    assert prepared["provider_authorable_fields_by_record_id"][record_id] == []
    response = service._deterministic_response(prepared)
    validated = service._validate_response(prepared, response)
    [prepared_action] = service._surface(prepared, validated, "a" * 64)["actions"]
    assert prepared_action["resource_cost_options"] == [option]

    revised = deepcopy(mechanic)
    revised["options"][0]["cost"][0][0]["amount"] = 3
    assert sha256_json(revised) != identity
    monkeypatch.setattr(
        "factory_authoring.command4_provider.authority_mechanics", lambda: {**mechanics, record_id: revised},
    )
    with pytest.raises(FoundryError) as error:
        service.prepare("project.ash")
    assert error.value.code == "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID"
    with pytest.raises(FoundryError) as replay:
        service._validate_response(prepared, response)
    assert replay.value.code == "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID"


def test_compiled_by_plugin_keeps_command4_economy_without_generic_combat_rows():
    from combat.reaction_triggers import distribution

    original = authority()
    mechanics = original["mechanics"]
    expected = {
        "PUPPETRY_BASE_RAISE_THE_VESSEL": "action",
        "TAL_FLOWERS_CULTIVATE_BLOSSOM": "action",
        "TAL_ILLUSION_CONTROL_FIGMENT": "action",
        "TAL_ILLUSION_CREATE_FIGMENT": "action",
        "TAL_ILLUSION_MINOR_ILLUSION": "action",
        "TAL_THE_HIDDEN_EYE_LURKER": "reaction",
        "tianxia.talent.space.cut_the_road_behind_you": "bonus_action",
        "tianxia.talent.space.safe_return_mark": "bonus_action",
    }
    cards = []
    packets = []
    for index, (record_id, economy) in enumerate(expected.items()):
        mechanic = mechanics[record_id]
        assert mechanic.get("compiled_by_plugin") is True
        assert mechanic["activation"]["economy"] == economy
        packet_id = f"p{index}"
        packets.append({"packet_id": packet_id, "record_id": record_id})
        cards.append({
            "record_id": record_id,
            "display_name": mechanic["name"],
            "full_description": "Card display text.",
            "source_packet_ids": [packet_id],
        })
    documents = produce_action_documents(cards, acquisition_packets=packets)
    by_id = {
        row["record_id"]: row["action_type"]
        for row in documents["Action_Authoring_Candidates.json"]["candidates"]
    }
    assert by_id == expected

    # Combat skips generic compilation when compiled_by_plugin is true, and compiles it when absent.
    mark_id = "tianxia.talent.space.safe_return_mark"
    compiled = bundle([mark_id], actor_id="actor:space", bases=False)
    assert not any(a["source_definition_id"].endswith(f".{mark_id}") for a in compiled["action_catalog"])
    without_flag = deepcopy(mechanics[mark_id])
    without_flag.pop("compiled_by_plugin", None)
    revised = {**original, "mechanics": {**mechanics, mark_id: without_flag}}
    unflagged = bundle([mark_id], actor_id="actor:space", bases=False, authority_doc=revised)
    assert any(a["source_definition_id"].endswith(f".{mark_id}") for a in unflagged["action_catalog"])

    # Generic reaction distribution excludes plugin-owned reactions and counts them when unflagged.
    lurker_id = "TAL_THE_HIDDEN_EYE_LURKER"
    assert sum(distribution({lurker_id: mechanics[lurker_id]}).values()) == 0
    lurker_unflagged = deepcopy(mechanics[lurker_id])
    lurker_unflagged.pop("compiled_by_plugin", None)
    assert sum(distribution({lurker_id: lurker_unflagged}).values()) == 1

import re



APP = Path(__file__).resolve().parents[1]
AUTHORITY = APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
RULES_TEXT = APP / "authority" / "typed_mechanics" / "rules_text.json"

ECON = {"Action": "action", "Bonus Action": "bonus_action", "Reaction": "reaction",
        "No Action": "no_action", "Free Action": "free_action"}
WORD = re.compile(r"\b(Bonus Action|No Action|Free Action|Reaction|Action)\b")
LEAD_BOLD = re.compile(r"^\s*(?:[-*]\s+|\d+\.\s+)?\*\*(.*?)\*\*")
PAREN = re.compile(r"\(([^),]*)")
STAT_BOLD = re.compile(r"\*\*(.+?)\*\*")


def printed_words(span, name):
    """The printed economy words for one row, or None when the row prints none of its own."""
    lines = span.splitlines()
    anchor = next((i for i, line in enumerate(lines) if name and name in line), None)
    if anchor is None:
        return None
    line = lines[anchor]
    if line.lstrip().startswith("#"):
        paren = PAREN.search(re.sub(r"^\s*#+", "", line))
    else:
        bold = LEAD_BOLD.match(line)
        paren = PAREN.search(bold.group(1)) if bold else None
    if paren and WORD.findall(paren.group(1)):
        return WORD.findall(paren.group(1))
    head = next((i for i in range(anchor, -1, -1) if lines[i].startswith("#")), None)
    if head is None:
        return None
    following = [line for line in lines[head + 1:] if line.strip()]
    if not following or not following[0].lstrip().startswith("**"):
        return None
    bolds = STAT_BOLD.findall(following[0].split("|")[0])
    return WORD.findall(bolds[0]) if bolds and WORD.findall(bolds[0]) else None


# Rows whose printed own word the typed authority must match. Pins the 30 economy fixes and the 8 rows already agreeing.
ECONOMY_TABLE = [
    "BLACKSMITH_BASE_QUENCH_THE_MARK",
    "DREAMS_BASE_DREAM_SEED",
    "DREAMS_BASE_DROWSY_THOUGHT",
    "HARVESTING_GATHERING_BASE_READ_THE_SIGN",
    "LIFE_BASE_LIFE_INITIATION",
    "PROTECTION_BASE_AEGIS",
    "PROTECTION_BASE_ARMORED_AEGIS",
    "PROTECTION_BASE_BARRIER_WARD",
    "PROTECTION_BASE_WARD",
    "TAL_DARK_PERSISTENT_DARKNESS",
    "TAL_DARK_PERSISTENT_MELD",
    "TAL_FORCE_CUSHION_THE_BLOW",
    "TAL_FORCE_REFUSE_THE_MOVEMENT",
    "TAL_ILLUSION_MISDIRECTION_RESPONSES",
    "TAL_LIGHTNING_COURT_OF_CHARGED_PATHS",
    "TAL_SHADOW_UNWILLING_CREATURE",
    "TAL_SHADOW_WILLING_CREATURE",
    "TAL_UNMAKING_UNBOUND_TRACE",
    "TAL_WAX_CLINGING_SEAL",
    "TAL_WAX_SEAL_WOUND",
    "TAL_WAX_WAXEN_SHELL",
    "tianxia.subpath.body.jujutsu.feature.redirect_force",
    "tianxia.subpath.body.sun_piercing_bow_body.feature.sky_pinning_arrow",
    "tianxia.subpath.body.thousand_fold_steel_body.feature.quench_the_impact",
    "tianxia.subpath.body.vermilion_gate_guardian_body.feature.guardian_at_the_gate",
    "tianxia.subpath.body.white_elephant_sovereign_body.feature.shelter_beneath_the_tusks",
    "tianxia.subpath.qi.banner_cultivator.feature.advancing_standard",
    "tianxia.subpath.qi.banner_cultivator.feature.imperial_standard_of_heaven",
    "tianxia.subpath.qi.banner_cultivator.feature.rally_the_line",
    "tianxia.subpath.qi.blood_moon_execution_saber_cultivator.feature.blood_moon_falls_on_the_condemned",
    "PUPPETRY_BASE_RAISE_THE_VESSEL",
    "TAL_BEASTMASTERY_MEAT_SHIELD",
    "TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE",
    "TAL_FENCING_COURT_OF_MEASURED_OPENINGS",
    "TAL_MAGMA_BLACKGLASS_RIVER",
    "TAL_MAGMA_LAVA_FLOW",
    "TAL_MONKEY_STYLE_COURT_OF_THE_LAUGHING_SAGE",
    "TAL_SAND_DEVOURING_DUNE_MOUTH",
]


@pytest.fixture(scope="module")
def typed_authority():
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


@pytest.fixture(scope="module")
def rules_text():
    return json.loads(RULES_TEXT.read_text(encoding="utf-8"))


@pytest.mark.parametrize("key", ECONOMY_TABLE)
def test_typed_economy_matches_printed_own_word(key, typed_authority, rules_text):
    record = typed_authority[key]
    resolved = resolve_bible(key, rules_text[key])
    assert resolved is not None, f"{key}: no Bible span"
    words = printed_words(resolved[0], record.get("name") or "")
    assert words is not None, f"{key}: no own printed economy word"
    allowed = {ECON[word] for word in words}
    typed = record["activation"]["economy"]
    assert typed in allowed, f"{key}: printed {words}, typed {typed}"
