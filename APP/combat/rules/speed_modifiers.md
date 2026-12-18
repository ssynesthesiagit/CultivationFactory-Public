# Typed speed operation

Consumers: typed_executor.block_speed / pre-save choice preparation and
movement_speeds.speed (the one final mode-Speed composer).

Existing `{"type": "speed", "flat": -10}` and `halved: true` rows are
unchanged: a modifier with no mode key has WALK scope: walking, and every
grant derived from walking, exactly as today. Independent native speeds
are not penalized by keyless rows (apart from existing immobilization).

Optional `movement_mode`: walk, fly, climb, swim or burrow. Flat changes or
halving affect only that mode. Mounted movement and charge spend the Speed
of the mode they use, not independent additional speeds.

For an attacker/recipient choice before a save, put `movement_mode: "choose"`
and `pre_save_choice: {"key": "<decision>", "chooser": "actor" | "target"}`
on both immediate outcome operations. Both bind the same answer before any
save roll or reaction. Optional `choice_prompt` explains both outcomes and
duration in player language. The existing transactional choice transport asks
manual / Ask me owners, including off-turn owners, and chooses for AI owners.
Only native modes the recipient can currently use are offered; no teleport.

Persistence uses ModifierInstance.movement_mode, an optional native-mode string,
with the existing speed_ft / speed_halved fields, integer values and standard
expiry. It is absent from keyless rows/events. Generic penalty/cure readers
still recognize the existing fields; no condition object or float is stored.
Repeated penalties use the same per-source/application stacking as keyless
speed_ft, separately for each field/mode.

Legacy penalty/cure readers (`penalty_instances.modifier_penalty` and
`ext.qi_path._speed_penalty`) deliberately remain mode-agnostic: they classify
and remove the whole penalty instance, not one mode within it. Mode-specific
wording is supplied by movement explanations and modifier history.

`ActionIntent.movement_mode` is route transport, not the modifier's mode key;
it also carries routes such as `jump`. Do not narrow it to the modifier's
native-Speed enum. Chosen Speed modes arrive through `selected_options`.
An unbound or malformed required choice is a data/transport contract error,
not permission to silently skip the printed consequence (see s001_opchoice1).
