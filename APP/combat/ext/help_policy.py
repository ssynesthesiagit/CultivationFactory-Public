"""Shared acceptance policy for effects explicitly delivered by a Help action.

Default-inert; ordinary buffs are not Help. Producers check this before offering
or delivering assistance, including an ability's specialized Help variant.
Consumers: needle_feint, spirit_bonds, beastmastery_riders and escape_options.
"""


def allowed(engine, helper, recipient):
    """Whether the represented helper may grant Help to this recipient."""
    return True
