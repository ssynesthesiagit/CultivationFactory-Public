"""AUDIT3 printed-text data fixes: the confirmed typed-data mismatches now carry the printed value.

Each test names the printed rule it holds the data to, so a regression says which
printed sentence the typed record has stopped matching.

Three levels are used, and the difference matters:

* **Executed** -- a character owning the ability is put in a real duel
  (``tests.h1_support.duel``), the dice are scripted, and the ability is taken
  from the menu.  This is the level the two claims that are about *behaviour*
  are held to: that Myriad-Venom Sovereign actually spends its 10 Qi and is
  refused when the Qi is short, and that Sword Array Field actually rolls 3d8
  below CL17 and 4d8 at CL17.  A cost that is stored but never charged, or a
  CL table the executor ignores, fails here.
* **Compiled action** -- ``combat.factory_compiler.compile_character`` output is
  inspected.  Used for the header fields (range, area), which are what the
  table measures a target with.
* **Record data** -- used only for rows the compiler does not turn into an
  action (a passive, a modifier with nothing typed to add, a talent the
  character builder treats as out of scope).  Those rows are listed in
  ``NOT_COMPILED_TO_AN_ACTION`` with the reason, so a test here is never read
  as a claim that the engine pays or rolls it.

``test_every_row_this_file_claims_is_classified`` keeps the lists honest: every
record id the live regression tests name must be classified exactly once, and no
classification may outlive the test that justified it.  The lists are never read
by that scan, and a negative control deletes a regression in memory to prove it.
The two action/data lists are also checked against what the compiler really does.

Rows 1 (Song of the Forgotten Name's GM-chosen save), 4 (Brace the Heavens'
two separate 1 Qi sub-costs) and 12 (Twin Sword Refinement's per-hit CL
scaling) are deliberately absent: forcing them into this data charged or rolled
the wrong thing.  ``DEFERRED_NEEDS_ENGINE_SUPPORT`` names them and why, and
``test_deferred_row_is_left_at_the_record_the_model_pass_wrote`` pins what they
must not become.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from character_creation.constructed_arts.forging_authority import realm_for_cl
from combat.factory_compiler import RESOURCE_IDS, compile_character
from factory_authoring.typed_mechanics import dice_for_cl
from tests.h1_support import FOE, ME, duel, give, ready, script, sheet, use

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
OVERRIDES = ROOT / "authority/typed_mechanics/reviewed_final.d"

QI = "tianxia.subpath.qi"
GREATBOW = f"{QI}.star_piercing_greatbow_cultivator.feature"
VENOM = f"{QI}.venomous_poison_cultivator.feature"
SWORDS = f"{QI}.ten_thousand_sword_array_cultivator.feature"
TEA = f"{QI}.tea_sage_cultivator.feature"
STORM = f"{QI}.storm_soul_cultivator.feature"
YINYANG = f"{QI}.yin_yang_cultivator.feature"

# Rows this lane holds to the printed text that DO compile to an action, and are
# therefore checked on the compiled action (the level a bug report is written at).
COMPILES_TO_AN_ACTION = {
    f"{VENOM}.myriad_venom_sovereign",
    f"{VENOM}.venomous_incarnation",
    "tianxia.talent.ink.world_as_canvas",
    f"{SWORDS}.sword_array_field",
}

# Why a row is only checkable as data: what the compiler does with it, observed
# by compiling a character that owns it (factory_compiler diagnostics).
NOT_COMPILED_TO_AN_ACTION = {
    f"{GREATBOW}.celestial_firing_platform": "compiled as a generic reaction (creature_d20), so it has no "
                                             "action a Qi cost could be charged to",
    f"{STORM}.lightning_reflexes": "skipped as a passive (no action economy, no modifier)",
    f"{TEA}.grandmaster_infusion": "skipped as a passive; its printed 'Touch, or 30 feet' range is a "
                                   "conditional the compiler cannot reduce to a number, so the stored text "
                                   "is correct but no targeting changes",
    f"{YINYANG}.balanced_flow": "compiled as a modifier with 'nothing typed to add'",
    "tianxia.talent.alchemy.heaven_defying_pill": "out of scope for a bare character sheet; the refinement "
                                                  "CP is cost text, shown and not enforced",
    "tianxia.talent.alchemy.resurrection_pill": "same as Heaven-Defying Pill",
    "tianxia.talent.destruction.ruin_tempered_armament": "skipped as a passive, so there is no attack the "
                                                         "printed bonus damage would be added to; the CL "
                                                         "table is stored and asserted as data",
}

# Rows the audit flagged that the data already gets right.  Listed so they are
# not mistaken for a deferred row, and so the realm-vs-CL question stays closed.
FALSE_POSITIVE_ROWS = {
    "tianxia.talent.disease.contaminated_wound": "the printed Realm stages and the engine's CL tiers are the "
                                                 "same axis (a realm IS a function of CL); the dice are rolled by "
                                                 "the disease plug-in since 084e11e86, see the parametrized case below",
}

# AUDIT3 rows this lane deliberately does not hold to the printed text, because
# the schema/engine cannot express them without charging or rolling the wrong
# thing.  See MMX5.report.md ("Review fixes (MMX25)").
DEFERRED_NEEDS_ENGINE_SUPPORT = {
    "tianxia.talent.music.song_of": "the print assigns the save choice to the GM; the '_OR_' pattern picks "
                                    "the target's better save, an unauthorized substitution",
    f"{GREATBOW}.brace_the_heavens": "two independently payable 1 Qi sub-costs (Greatbow Conduction's "
                                     "additional cost and Fix the Star's on-hit cost) on one bonus action",
    f"{SWORDS}.twin_sword_refinement": "the second attack's CL table on a payload shared by both attacks",
}


def _record(record_id: str) -> dict:
    return AUTHORITY["mechanics"][record_id]


def _compiled(record_id: str, *, cl: int = 17) -> dict:
    """The action a character owning ``record_id`` actually gets, or a failure explaining why not.

    This is the level the bug was reported at: what the engine hands the player.
    """
    doc = sheet([record_id], cl=cl, primary="Stamina")
    doc["ability_scores_and_statistics"]["hit_points"]["maximum"] = 1000
    bundle = compile_character(doc, actor_id="actor:test.audit_printed_text_fixes")
    actions = [action for action in (bundle.get("action_catalog") or [])
               if record_id in json.dumps(action, default=str)]
    assert actions, (
        f"{record_id} compiled to no action at CL{cl}, so it cannot be checked at the action level. "
        f"Diagnostics: {json.dumps(bundle.get('diagnostics'), default=str)}. "
        f"If this is expected, move the row to NOT_COMPILED_TO_AN_ACTION with its reason."
    )
    return actions[0]


def _typed(action: dict) -> dict:
    return (action.get("parameters") or {}).get("typed") or {}


def _walk_rows(rows: list) -> list[dict]:
    """Every nested effect row, so a check does not depend on list depth."""
    found: list[dict] = []
    for row in rows or []:
        if isinstance(row, dict):
            found.append(row)
            for value in row.values():
                if isinstance(value, list):
                    found.extend(_walk_rows(value))
    return found


# ------------------------------------------------------- execution: a real duel, real dice


def _button(engine, ability_name: str):
    """The menu button the engine offers for ``ability_name``, or None.

    The engine appends the aimed-at square to the label ("Sword Array Field at
    6,6"), so the button is matched on the ability's printed name and the
    candidate's own destination is handed back to the engine.
    """
    return next((c for c in engine.legal_candidates()
                 if c.actor_id == ME and c.display_name.startswith(ability_name)), None)


def _at_table(record_id: str, *, cl: int, qi: int, seed: str = "AUDIT3"):
    """``record_id``'s owner standing at the table with exactly ``qi`` Qi, turn open."""
    engine = duel([record_id], cl=cl, primary="Qi", seed=seed)
    give(engine, ME, qi=qi)
    ready(engine)
    return engine


def _rolls(events) -> list[dict]:
    return [e.payload for e in events if e.event_type == "DAMAGE_ROLLED"]








# ------------------------------------------------------- the costs that were never charged






# ------------------------------------------------------- the header fields the model pass dropped










# ------------------------------------------------------- the CL tables the model pass dropped






# ------------------------------------------------------- the refinement CP the cost dropped




# ------------------------------------------------------- the row the audit called a Realm table


@pytest.mark.parametrize("cl, realm, count", [
    (4, "Mortal", 1), (9, "Foundation", 1), (10, "Core Formation", 2), (14, "Core Formation", 2),
    (15, "Nascent Soul", 3), (20, "Immortal", 3),
])
def test_contaminated_wound_scaling_follows_the_printed_realm_stages(cl: int, realm: str, count: int):
    """increases to 2d6 at Core Formation and 3d6 at Nascent Soul" -- the table is keyed on CL, which is
    the axis the realm comes from, so the two readings cannot disagree.

    Since 084e11e86 the record carries no effects: Contaminated Wound is its printed trigger ("You damage a creature
    with Sow the Fever Seed or a weapon attack"), resolved by combat/ext/disease.py. So the dice are read where the
    engine rolls them: Sow the Fever Seed damages the foe, the owner uses Contaminated Wound, and its extra damage roll
    is counted.
    """
    from combat.gate2_runtime_models import ReactionDecision

    assert realm_for_cl(cl) == realm
    record_id = "tianxia.talent.disease.contaminated_wound"
    engine = duel([record_id], cl=cl, primary="Qi", seed="AUDIT3-WOUND")
    give(engine, ME, qi=10)
    ready(engine)

    def provider(request):
        use = request["reaction_source_id"] == "choice:needle.contaminated_wound"
        return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                reaction_source_id=request["reaction_source_id"], selection="USE" if use else "DECLINE",
                                option_ids=("WOUND",) if use else ()), None

    engine.set_reaction_provider(provider)
    from tests.h1_support import FOE
    engine.state.actors[FOE].armor_class = -50  # Sow the Fever Seed's attack hits (no critical), so the foe is damaged
    events = use(engine, next(c.display_name for c in engine.legal_candidates()
                              if c.actor_id == ME and c.display_name.startswith("Sow the Fever Seed")))
    wound = [e.payload for e in events if e.event_type == "DAMAGE_ROLLED"
             and record_id in (e.source_definition_id, (e.payload or {}).get("display_source_id"))]
    assert [r["expression"] for r in wound] == [f"{count}d6+0"], [(e.event_type, e.source_definition_id) for e in events]


# ------------------------------------------------------- the rows this lane deliberately defers

# "This field is not typed at all" -- the honest base value for a CL table the
# model pass never wrote.  Kept distinct from a field typed as null, because
# those are two different claims about the record.
_NOT_TYPED = object()

# What each deferred row must still contain, pinned to the values the model pass
# wrote at the base commit.  These are the exact fields that made the forced
# fixes unsafe, so a record cannot come back marked "unchecked" while carrying
# the payload this lane rejected.  Dotted path -> the value it must have.
DEFERRED_BASELINE = {
    "tianxia.talent.music.song_of": {
        # must stay a plain Wisdom save: "WIS_OR_CHA" is the one this lane tried
        # and backed out, because the print hands the choice to the GM.
        "effects.0.ability": "wis",
    },
    f"{GREATBOW}.brace_the_heavens": {
        # the printed feature carries two separate 1 Qi sub-costs; one blanket
        # cost on the shared bonus action would charge the free stance.
        "cost": [],
    },
    f"{SWORDS}.twin_sword_refinement": {
        # the second attack's table; on this shared payload it also raised the
        # first attack, which the print does not say.
        "effects.0.on_hit.0.dice_by_cl": _NOT_TYPED,
        "effects.0.count": 2,
    },
}


def _at(record: dict, path: str):
    """The value at a dotted path like ``effects.0.on_hit.0.dice_by_cl``.

    Returns ``_NOT_TYPED`` for an absent key, so "the model never typed this"
    cannot be quietly read as "this is null".
    """
    value = record
    for step in path.split("."):
        if isinstance(value, list):
            value = value[int(step)]
        elif isinstance(value, dict):
            if step not in value:
                return _NOT_TYPED
            value = value[step]
        else:
            return _NOT_TYPED
    return value


def _show(value) -> str:
    return "not typed at all" if value is _NOT_TYPED else repr(value)


def _override_registrations() -> dict[str, list[str]]:
    """Which ``reviewed_final.d`` files register each record, by record id.

    The attribution for a reviewed record lives in the override file, not in the
    built authority, so this is the only place a deferral can actually be
    enforced against.
    """
    found: dict[str, list[str]] = {}
    for path in sorted(OVERRIDES.glob("*.json")):
        mechanics = json.loads(path.read_text(encoding="utf-8")).get("mechanics") or {}
        for record_id in mechanics:
            found.setdefault(record_id, []).append(path.name)
    return found






# The four classification lists.  They are the *claims* under test, so the scanner
# below must never read them: a list that named its own rows could keep a
# classification alive after the test that justified it had been deleted.
CLASSIFICATION_LISTS = (
    "COMPILES_TO_AN_ACTION",
    "NOT_COMPILED_TO_AN_ACTION",
    "DEFERRED_NEEDS_ENGINE_SUPPORT",
    "FALSE_POSITIVE_ROWS",
)

# The subpath prefixes the f-strings above are written against (``f"{VENOM}.some_talent"``).
PREFIXES = ("QI", "VENOM", "SWORDS", "GREATBOW", "TEA", "STORM", "YINYANG")


def _this_file_tree() -> ast.Module:
    return ast.parse(Path(__file__).read_text(encoding="utf-8"), filename=str(Path(__file__)))


def _record_ids_in(nodes) -> set[str]:
    """Authority record ids written as string literals, whole or as an f-string tail.

    Both spellings this file uses are resolved: the whole id
    (``"tianxia.talent.ink.world_as_canvas"``) and the tail of a prefixed
    f-string (``f"{VENOM}.myriad_venom_sovereign"``), which is joined onto each
    prefix the file defines.  Anything that is not a known record is dropped.
    """
    found: set[str] = set()
    for node in nodes:
        for leaf in ast.walk(node):
            if isinstance(leaf, ast.Constant) and isinstance(leaf.value, str):
                found.add(leaf.value)
            elif isinstance(leaf, ast.JoinedStr):
                for part in leaf.values:
                    if isinstance(part, ast.Constant) and isinstance(part.value, str):
                        tail = part.value.strip()[1:]
                        if part.value.strip().startswith(".") and tail \
                                and all(character.isalnum() or character == "_" for character in tail):
                            found |= {f"{globals()[prefix]}.{tail}" for prefix in PREFIXES}
    return {name for name in found if name in AUTHORITY["mechanics"]}


def _rows_the_live_tests_name(tree: ast.Module) -> set[str]:
    """The authority records this file's *regressions* name -- in both directions.

    Only the bodies of live test functions are read, plus any module-level table
    that a test still uses as its data (``DEFERRED_BASELINE`` is the deferral
    test's data, not a classification).  The four classification lists are skipped
    entirely, so a row that nothing asserts on any more is no longer counted as
    named, and ``test_the_classification_check_would_notice_a_deleted_regression``
    proves it by deleting a regression from this tree in memory.
    """
    live = [node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")]
    names: set[str] = set()
    used_by_tests: set[str] = set()
    for function in live:
        names |= _record_ids_in(ast.walk(function))
        used_by_tests |= {leaf.id for leaf in ast.walk(function) if isinstance(leaf, ast.Name)}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and target.id not in CLASSIFICATION_LISTS \
                and target.id in used_by_tests:
            names |= _record_ids_in(ast.walk(node))
    return names


def _compiles_to_an_action(record_id: str, *, cl: int = 17) -> bool:
    """Does a character owning ``record_id`` get an action of its own out of the compiler?

    An activatable record's action is defined for it: the action's definition id
    names the record (action:typed.<short>.<record_id>).  A passive that *grants* a
    differently priced action names itself only as that action's typed ``source``
    (Grandmaster Infusion grants Nine-Temperature Service, Balanced Flow grants
    Restorative Palm), so a substring test alone would call every granting passive
    an action and contradict the cost test above, which holds the passive's own
    printed cost as record data. Compiler option, payment and recipe suffixes
    belong to the base record; a recipe's own row after #recipe is not matched.
    """
    doc = sheet([record_id], cl=cl, primary="Stamina")
    doc["ability_scores_and_statistics"]["hit_points"]["maximum"] = 1000
    bundle = compile_character(doc, actor_id="actor:test.audit_printed_text_fixes")
    for action in bundle.get("action_catalog") or []:
        if record_id not in json.dumps(action, default=str):
            continue
        definition = action.get("source_definition_id") or ""
        if not definition or definition.split("#", 1)[0].split("+", 1)[0].endswith(record_id):
            return True
    return False










