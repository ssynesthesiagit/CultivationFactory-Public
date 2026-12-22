# No-action inventory and activation contract

## Runtime NONE census

Print the current census (one row per compiled economy-NONE action, with its class and typed evidence) on demand:

    cd APP && python3 tools/economy_none_inventory.py

It compiles the five named fixture kits and every typed ownership family, without creating a fight. The classes are (a) later-use preference, (b) standing configuration, (c) immediate activation, and unclassified, which names the missing typed contract.

As of commit b50a3a94 the counts were a: 1843, b: 68, c: 92, unclassified: 311. These counts are a note, not a test. The census changes whenever data adds or changes a NONE action.

The instant toggle shows a press before the server confirms it only when the server's `is_setting_action` is true. `tests/test_economy_none_inventory.py` checks the one invariant that path depends on: no compiled NONE action with an immediate-activation effect type also claims `is_setting_action`.

## Implementation boundary

The existing `option_composition` plug-in contract now admits opt-in attack-delivery scope (`any`, `melee`, `unarmed`). A general presentation seam nests approved selectors in the existing attack Options; `OptionDraft`, composition preview, and journaled composition commit are reused unchanged.

Other No-action entries are not assumed to be modifiers just because they cost no Action. Their typed `NONE` economy opts them into `menu_read`; it never suppresses effects, costs, prompts or legal options. No ability IDs are added to core or client logic.

## Whole-record boundary

This branch changes choosing/refreshing, not these abilities' combat implementations. Hidden Strike and Pressure-Point Strike retain their existing hit-time implementations and prompts. Existing authority still lists Numbing Point's next-roll specificity (Arm/Grip/Reflex) as a GM rider; the runtime also documents Precision Contact eligibility/Reading Touch limitations. Those pre-existing mechanics gaps are not repaired or disguised by this UI change.
