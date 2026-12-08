"""Every augment toggle must name an action that is actually in the catalog.

A toggle row carries a typed effect, so publication keeps it even when the
ability it toggles was dropped. The table then reads the toggle's
``augment_toggle`` target out of the catalog and fails when the base action
is not there. That happened on the public copy for the Flowers base ability
with the Lingering augment: the base's zone came only from words in its
printed description, the public copy scrambles those words, and the base
compiled without a zone and dropped out while its toggles stayed.

The check is on ids only, through the live harness: no printed wording is
read, so the same actors compile the same way on the private and public
copies.
"""
from tests.h1_support import duel

# (ability id, augment talent id) pairs: each actor is built with the ability
# and the talent that becomes its augment toggle.
ACTORS = (
    ("FLOWERS_BASE_FRAGRANCE", "TAL_FLOWERS_LINGERING_FRAGRANCE"),
    ("DARK_BASE_DARKNESS", "TAL_DARK_OBFUSCATION"),
)


def test_every_augment_toggle_names_a_catalog_action():
    for base_id, augment_id in ACTORS:
        engine = duel([base_id, augment_id], primary="Stamina", cl=10)
        catalog = engine.action_catalog
        toggles = [action for action in catalog.values()
                   if (action.parameters or {}).get("augment_toggle")]
        assert toggles, f"the actor for {base_id} compiled no augment toggles at all"
        dangling = [action.source_definition_id for action in toggles
                    if action.parameters["augment_toggle"] not in catalog]
        assert not dangling, (
            f"augment toggles name actions missing from the catalog: {dangling}"
        )
