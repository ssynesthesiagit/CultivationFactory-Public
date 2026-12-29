"""Harmful area recipients are part of the ability, independent of display text."""
from combat import factory_compiler
from combat.area_recipients import _payload_key
from combat.factory_compiler import _action_definition

MECHANIC = "TEST_SCOPE_SEAL_WAVE"
REAL = "Each creature in the area takes 4 fire damage."
SCRAMBLED = "Eahc ertaure in teh aera tkaes 4 fire damge."
# The same damage with the printed CL-scaled dice table, as the builder sees it.
REAL_CL = REAL + "\n\n| CL | Damage |\n| 1–4 | `1d6` |\n| 5–9 | `2d6` |\n| 10–20 | `3d6` |"
SCRAMBLED_CL = "Eahc ertaure in teh aera tkaes 4 fire damge.\n\n| CL | Damge |\n| 1–4 | `1d6` |\n| 5–9 | `2d6` |\n| 10–20 | `3d6` |"


def _built(effects=None):
    effects = effects or [{"type": "damage", "flat": 4, "damage_types": ["fire"],
                           "dice_by_cl": [[1, 4, 1, 6], [5, 9, 2, 6], [10, 20, 3, 6]]}]
    seal = {"inclusive": True, "other_creatures": False, "chosen": False,
            "payload_scopes": {_payload_key(row): "all" for row in effects},
            "cues": {"enemy": False, "allies": False, "choice": False, "in_area": True, "self": False}}
    return {"effects": effects, "area": {"shape": "sphere", "size_ft": 15, "printed_recipient_seal": seal}}


def _row(mechanic):
    area = mechanic["area"]
    typed = {"area": dict(area), "effects": mechanic["effects"], "riders": [], "duration": {"kind": "instant"},
             "numbers": {"cl": 5}, "source": MECHANIC, "aspect": "tianxia.aspect.test"}
    return {"action_id": MECHANIC, "name": "Scope Seal Wave", "economy": "action", "target_kind": "point",
            "range_ft": 30, "costs": [], "mechanic": {"mechanic_id": MECHANIC, "area": dict(area), "effects": mechanic["effects"]},
            "typed": typed}


def _compiled_area(monkeypatch, mechanic, text):
    monkeypatch.setattr(factory_compiler, "_rules_text", lambda: {MECHANIC: text})
    action = _action_definition(_row(mechanic), "actor:test", {"cl": 5})
    return action.parameters["typed"]["area"]


KEYS = ("recipients", "harmful_recipients", "harmful_recipient_override", "include_self",
        "exclude_self", "explicit_harmful_recipients", "chosen_harmful_recipients",
        "harmful_payload_scopes")


def test_cl_scaled_harmful_area_keeps_scope_under_scrambled_text(monkeypatch):
    # Regression: the seal used to be taken before apply_cl_scaling added dice_by_cl, so its
    # payload key no longer matched the row and the inclusive damage fell back to "hostile".
    mechanic = _built()
    assert all("dice_by_cl" in row for row in mechanic["effects"])
    seal = mechanic["area"]["printed_recipient_seal"]
    assert set(seal["payload_scopes"]) == {_payload_key(row) for row in mechanic["effects"]}
    real = _compiled_area(monkeypatch, mechanic, REAL_CL)
    scrambled = _compiled_area(monkeypatch, mechanic, SCRAMBLED_CL)
    assert real["recipients"] == "all"
    assert real["harmful_recipients"] == "all"
    assert {k: scrambled.get(k) for k in KEYS} == {k: real.get(k) for k in KEYS}


def _unsealed_harmful_areas(mechanics):
    """Harmful area payloads whose build-time seal is missing or keyed to other rows."""
    from combat.area_recipients import _harmful, _payload_key

    missing = []
    for key, mechanic in mechanics.items():
        trees = [("", mechanic), *[(f"option{i}", o) for i, o in enumerate(mechanic.get("options") or [])]]
        if mechanic.get("modifier"):
            trees.append(("modifier", mechanic["modifier"]))
        for name, tree in trees:
            area = tree.get("area")
            effects = tree.get("effects") or []
            if not isinstance(area, dict) or not area.get("size_ft"):
                continue
            harmful = [row for row in effects if isinstance(row, dict) and _harmful(row) and row.get("applies_to") != "self"]
            if not harmful:
                continue
            seal = area.get("printed_recipient_seal")
            if seal is None or not all(_payload_key(row) in seal["payload_scopes"] for row in harmful):
                missing.append(f"{key}:{name}")
    return missing


def test_every_harmful_authority_area_carries_its_sealed_scope():
    """Guard: a harmful area payload in the generated authority always has the build-time seal.

    A record without the seal would make the compiler read prose again; that path exists only for
    legacy records outside the authority."""
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
    missing = _unsealed_harmful_areas(json.loads(path.read_text(encoding="utf-8"))["mechanics"])
    assert not missing, missing[:20]


def test_compiler_damage_labels_keep_the_sealed_scope(monkeypatch):
    # Review RB1R2 note 3: the compiler names extra/deferred damage rows (name_damage_effects) before
    # compiling them. The seal must key the same payload whether or not that display name is present.
    from combat.factory_compiler import name_damage_effects

    effects = [{"type": "damage", "flat": 4, "damage_types": ["fire"]},
               {"type": "extra_damage", "flat": 2, "damage_types": ["radiant"]}]
    mechanic = _built(effects)
    labelled = name_damage_effects(mechanic["effects"], MECHANIC)
    assert labelled[1]["damage_label"] == MECHANIC
    seal = mechanic["area"]["printed_recipient_seal"]
    assert _payload_key(labelled[1]) in seal["payload_scopes"]
    mechanic["effects"] = labelled
    compiled = _compiled_area(monkeypatch, mechanic, SCRAMBLED)
    assert set(compiled["harmful_payload_scopes"]) <= set(seal["payload_scopes"])
