"""Harmful area recipient scope is sealed at authority build, from the final rows, not re-read from prose.

One inclusive-wording harmful area record is compiled twice: once with its real
printed rules text and once with the same text scrambled, as public CI exports
it. The sealed scope must not depend on which text the compiler was handed.

The builder runs apply_cl_scaling (adds dice_by_cl to damage rows) and option
splits after typing, so the seal is taken last (seal_mechanic_areas). A seal
taken before those rewrites no longer matches the row's content hash.
"""
import pytest

from combat import factory_compiler
from combat.area_recipients import _payload_key, scoped_area, seal_mechanic_areas
from combat.factory_compiler import _action_definition
from factory_authoring.typed_mechanics import apply_cl_scaling

MECHANIC = "TEST_SCOPE_SEAL_WAVE"
REAL = "Each creature in the area takes 4 fire damage."
SCRAMBLED = "Eahc ertaure in teh aera tkaes 4 fire damge."
# The same damage with the printed CL-scaled dice table, as the builder sees it.
REAL_CL = REAL + "\n\n| CL | Damage |\n| 1–4 | `1d6` |\n| 5–9 | `2d6` |\n| 10–20 | `3d6` |"
SCRAMBLED_CL = "Eahc ertaure in teh aera tkaes 4 fire damge.\n\n| CL | Damge |\n| 1–4 | `1d6` |\n| 5–9 | `2d6` |\n| 10–20 | `3d6` |"


def _damage():
    return [{"type": "damage", "flat": 4, "damage_types": ["fire"]}]


def _built(text, effects=None):
    """A mechanic in the builder's final order: CL dice first, then the seal of the final rows."""
    mechanic = {"effects": effects or _damage(), "area": {"shape": "sphere", "size_ft": 15}}
    apply_cl_scaling(mechanic, text)
    seal_mechanic_areas(mechanic, text)
    return mechanic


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


def test_inclusive_harmful_area_scope_survives_scrambled_rules_text(monkeypatch):
    mechanic = _built(REAL)
    real = _compiled_area(monkeypatch, mechanic, REAL)
    scrambled = _compiled_area(monkeypatch, mechanic, SCRAMBLED)
    # The printed wording is genuinely inclusive: every creature, allies included.
    assert real["recipients"] == "all"
    assert real["harmful_recipients"] == "all"
    assert {k: scrambled.get(k) for k in KEYS} == {k: real.get(k) for k in KEYS}


def test_cl_scaled_harmful_area_keeps_scope_under_scrambled_text(monkeypatch):
    # Regression: the seal used to be taken before apply_cl_scaling added dice_by_cl, so its
    # payload key no longer matched the row and the inclusive damage fell back to "hostile".
    mechanic = _built(REAL_CL)
    assert all("dice_by_cl" in row for row in mechanic["effects"])
    seal = mechanic["area"]["printed_recipient_seal"]
    assert set(seal["payload_scopes"]) == {_payload_key(row) for row in mechanic["effects"]}
    real = _compiled_area(monkeypatch, mechanic, REAL_CL)
    scrambled = _compiled_area(monkeypatch, mechanic, SCRAMBLED_CL)
    assert real["recipients"] == "all"
    assert real["harmful_recipients"] == "all"
    assert {k: scrambled.get(k) for k in KEYS} == {k: real.get(k) for k in KEYS}


def test_option_area_is_sealed_from_its_own_rows():
    option = {"label": "Wave", "effects": [{"type": "damage", "flat": 4, "damage_types": ["fire"]}],
              "area": {"shape": "sphere", "size_ft": 15}}
    mechanic = {"effects": [], "area": None, "options": [option]}
    seal_mechanic_areas(mechanic, REAL_CL)
    sealed = mechanic["options"][0]["area"]["printed_recipient_seal"]
    assert set(sealed["payload_scopes"]) == {_payload_key(row) for row in option["effects"]}
    assert sealed["payload_scopes"] == {_payload_key(row): "all" for row in option["effects"]}


def test_stale_seal_is_removed_when_no_harmful_payload_remains():
    mechanic = _built(REAL)
    mechanic["effects"] = [{"type": "condition", "condition": "prone"}]
    seal_mechanic_areas(mechanic, REAL)
    assert "printed_recipient_seal" not in mechanic["area"]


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


SEALED_HARM_MECHANICS = (
    "tianxia.talent.destruction.blast_shapes#calamity_pearl",
    "tianxia.talent.destruction.persistent_blast_shapes#calamity_curtain",
    "tianxia.talent.destruction.blast_shapes#ruin_crossing_step",
    "tianxia.talent.thread.sovereign_thread_arts#heaven_net_casting",
    "tianxia.subpath.qi.mantra_cultivator.feature.mantra_of_silence",
    "tianxia.subpath.qi.sound_cultivator.feature.song_of_fear",
)


def test_harm_declarations_keep_printed_recipient_seal_on_six_mechanics():
    """Regression: HOOKCUT1 dropped the harm declarations these payloads need, so the builder skipped their
    seal and combat read prose again. Check the shipped records directly, not through the harm lookup the
    guard above uses; that lookup returned no harm for these rows, so the guard silently skipped them."""
    import json
    from pathlib import Path

    from combat.area_recipients import _payload_key
    from combat.effect_harm import classify_effect

    path = Path(__file__).resolve().parents[1] / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
    mechanics = json.loads(path.read_text(encoding="utf-8"))["mechanics"]
    for key in SEALED_HARM_MECHANICS:
        record = mechanics[key]
        seal = record["area"].get("printed_recipient_seal")
        assert seal is not None, key
        harmful = [row for row in record["effects"] if classify_effect(row, ignore_self=True) is True]
        assert harmful, key
        assert all(_payload_key(row) in seal["payload_scopes"] for row in harmful), key


@pytest.fixture(scope="module")
def built_authority():
    from tools.build_typed_mechanics_authority import build

    return build()


def _sealed_harmful(mechanic):
    area = mechanic.get("area") or {}
    return isinstance(area, dict) and "printed_recipient_seal" in area


def _cl_scaled_rows(rows):
    """Every CL-scaled damage row of a tree, including the branches of a save or an attack."""
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        if "dice_by_cl" in row:
            yield row
        for key in ("effects", "on_fail", "on_success", "on_hit", "on_miss"):
            yield from _cl_scaled_rows(row.get(key) or ())


def test_builder_seals_cl_scaled_areas_against_final_rows(built_authority):
    """Regression at builder level: the builder runs apply_cl_scaling and option splits
    AFTER typing. A seal taken before them (the old order) keys stale rows, so CL-scaled
    inclusive damage fell back to "hostile" in the shipped authority."""
    # The CL-scaled path is really exercised: a sealed harmful area carries CL-scaled damage rows.
    # ASH_TAL_CINDER_BURST prints "Failed Save: Take Fire or Necrotic damage" with a CL damage table,
    # so its damage row (a branch of the save) carries dice_by_cl.
    cl_sealed = sorted(key for key, mechanic in built_authority["mechanics"].items()
                       if _sealed_harmful(mechanic) and any(_cl_scaled_rows(mechanic.get("effects"))))
    assert cl_sealed, "no sealed harmful area carries CL-scaled damage rows"
    assert "ASH_TAL_CINDER_BURST" in cl_sealed
    # Entries read "<id>:<option>", so match the id as a prefix.
    unsealed = _unsealed_harmful_areas(built_authority["mechanics"])
    assert not [entry for entry in unsealed if entry.startswith("ASH_TAL_CINDER_BURST:")]

def test_compiler_damage_labels_keep_the_sealed_scope(monkeypatch):
    # Review RB1R2 note 3: the compiler names extra/deferred damage rows (name_damage_effects) before
    # compiling them. The seal must key the same payload whether or not that display name is present.
    from combat.factory_compiler import name_damage_effects

    effects = [{"type": "damage", "flat": 4, "damage_types": ["fire"]},
               {"type": "extra_damage", "flat": 2, "damage_types": ["radiant"]}]
    mechanic = _built(REAL, effects)
    labelled = name_damage_effects(mechanic["effects"], MECHANIC)
    assert labelled[1]["damage_label"] == MECHANIC
    seal = mechanic["area"]["printed_recipient_seal"]
    assert _payload_key(labelled[1]) in seal["payload_scopes"]
    mechanic["effects"] = labelled
    compiled = _compiled_area(monkeypatch, mechanic, SCRAMBLED)
    assert set(compiled["harmful_payload_scopes"]) <= set(seal["payload_scopes"])


def test_modifier_area_is_not_sealed():
    # Review RB1R2 note 4: a forged variant is scoped with the BASE area's seal, so a modifier's own seal
    # was never read. Sealing it was dead data; the modifier area must carry no seal.
    mechanic = {"effects": [], "area": None,
                "modifier": {"effects": _damage(), "area": {"shape": "sphere", "size_ft": 15}}}
    seal_mechanic_areas(mechanic, REAL)
    assert "printed_recipient_seal" not in mechanic["modifier"]["area"]


def test_sealed_scope_matches_prose_scope_for_every_shipped_harmful_area():
    # Review RB1R2 note 2: the behaviour diff never sampled the rebuilt areas. Compare every shipped sealed
    # harmful area's scope under its printed text with the same scope read from the seal alone.
    import copy
    import json
    from pathlib import Path

    from combat.area_recipients import _harmful
    from tools.build_typed_mechanics_authority import bible_rules_texts

    texts = bible_rules_texts()
    path = Path(__file__).resolve().parents[1] / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
    mechanics = json.loads(path.read_text(encoding="utf-8"))["mechanics"]
    mismatched = []
    checked = 0
    for key, mechanic in mechanics.items():
        for name, tree in [("", mechanic), *[(f"option{i}", o) for i, o in enumerate(mechanic.get("options") or [])]]:
            area = tree.get("area")
            effects = tree.get("effects") or []
            if not isinstance(area, dict) or area.get("printed_recipient_seal") is None:
                continue
            if not any(isinstance(row, dict) and _harmful(row) for row in effects):
                continue
            checked += 1
            text = texts.get(key) or texts.get(key.split("#")[0]) or ""
            plain = {k: v for k, v in area.items() if k != "printed_recipient_seal"}
            prose = scoped_area(copy.deepcopy(plain), effects, text)
            sealed = scoped_area(copy.deepcopy(area), effects, "")
            if {k: prose.get(k) for k in KEYS} != {k: sealed.get(k) for k in KEYS}:
                mismatched.append(f"{key}:{name}")
    assert checked > 300
    assert not mismatched, mismatched[:20]

