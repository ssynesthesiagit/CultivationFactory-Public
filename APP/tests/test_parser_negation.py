"""A clause governed by a negation states the absence of an effect, not the effect (PARSENEG1).

The parser cuts effects out of a sentence with keyword regexes; without a clause check it read "weather
do not impose Disadvantage on your greatbow attacks" as a disadvantage on the attacker and "the target
cannot gain Temporary HP" as a temp-HP grant.  A match a negation in its own clause governs emits nothing
(the clause stays a rider); the same sentence without the negation still yields its effect, and a negation
in an earlier clause or a conditional's protasis does not suppress a real grant that follows it.
"""

import pytest

from factory_authoring.typed_mechanics import type_mechanic


def _types(text):
    mechanic = type_mechanic("X", "X", f"Action Type: Passive\n{text}", kind="talent", sphere_id="s", source={})
    return [effect["type"] for effect in mechanic["effects"]]


@pytest.mark.parametrize("negated, positive, kind", [
    ("Ordinary wind, rain, and nonmagical weather do not impose Disadvantage on your attacks.",
     "Ordinary wind, rain, and nonmagical weather impose Disadvantage on your attacks.", "disadvantage"),
    ("The target cannot gain Temporary Hit Points.",
     "The target gains Temporary Hit Points equal to your Proficiency Bonus.", "temp_hp"),
    ("The target cannot regain Hit Points or gain Temporary Hit Points.",
     "The target gains Temporary Hit Points.", "temp_hp"),
    ("The target does not fall Prone.",
     "The target falls Prone.", "condition"),
    ("Hostile creatures inside the Domain cannot gain Advantage on attack rolls against you.",
     "Hostile creatures inside the Domain gain Advantage on attack rolls against you.", "advantage"),
    ("You do not have Disadvantage on ranged attacks with the paired weapon.",
     "You have Disadvantage on ranged attacks with the paired weapon.", "disadvantage"),
])
def test_a_negated_clause_emits_no_positive_effect(negated, positive, kind):
    assert kind not in _types(negated)
    assert kind in _types(positive)


def test_a_negated_attack_or_save_opens_no_delivery():
    """'Quiet Modulation does not make an attack Hidden' is no attack delivery; 'does not make a saving throw' opens no save."""
    assert "attack" not in _types("Quiet Modulation does not make an attack Hidden.")
    assert "save" not in _types("The target does not make a Strength saving throw.")


@pytest.mark.parametrize("text, kind", [
    ("The target cannot use Reactions and has Disadvantage on Concentration saving throws.", "disadvantage"),
    ("If the drinker is not currently affected, it gains Advantage on the next saving throw.", "advantage"),
    ("The effect is not suppressed, but the host gains Advantage on its next saving throw.", "advantage"),
    ("A creature without eyes has Advantage on this saving throw.", "advantage"),
    ("The target cannot take Reactions.", "condition"),
])
def test_a_negation_elsewhere_does_not_suppress_a_real_grant(text, kind):
    """The negation must govern this clause's verb: across an 'and'/'but', in a conditional protasis, or as
    the 'cannot take Reactions' effect itself, the real effect still types."""
    assert kind in _types(text)
