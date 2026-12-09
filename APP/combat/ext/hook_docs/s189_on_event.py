"""One event seam for non-Reaction "when X happens" rules.

on_event(engine, event) -> None

```python
event = {"kind": str, "actor": ActorState | None, "subject": ActorState | None,
         "damage_type": str | None, "ability": str | None, "amount": int | None,
         "source_id": str | None, "mark": str | None, "condition": str | None}
```

`kind` is a name from combat/reaction_triggers.py RUNNABLE_KINDS (the same
vocabulary a Reaction trigger uses). Every active mechanic's typed `on_event`
rows are matched on event name, watcher (self | target | marked | ally |
any_creature), mark, condition, damage type and range; each matching row runs
its existing typed effects once per its own `once` limit. `cause` is a fragment
of the event's `source_id` that the triggering source must contain (a row for
"your Beauty talent" names tianxia.talent.beauty, one for "your Unarmed Shove"
names unarmed.shove_prone), so an event from another source never answers it.
`same_surface: true` requires the row owner and the event subject to be in
contact with the same solid surface (combat/surface_contact.connected), the
general query the printed "provided both of you are touching the same surface"
needs. A row's `effects` may use the existing extra_targets seam to choose and
act on a different creature near the event subject. A row does not answer
an event whose `source_id` is its own feature (so an effect it causes cannot
re-trigger it) unless the row sets `answers_own`. A row never spends a
Reaction, and no row means no state change: the seam is default-inert.
A row's `numbers` are the character's sealed number set (Save DC, technique
attack bonus, key and Constitution modifiers), as an action row's are, so a
nested save or attack runs at the character's own DC and bonus.

A save's outcome event (`creature_save_succeeded`/`creature_save_failed`) is
emitted once, by the save that settles it (combat/typed_executor.settle_typed_save
through on_creature_event), carrying the save's own `source_id`.

Emitted today by combat/typed_reactions.py (on_attack_hit, after_d20,
on_own_event, on_creature_event), combat/ext/reaction_targets.after_condition
(condition_gained) and combat/typed_executor.block_spend_mark (spend_mark).
Interceptors (replace a save, redirect a teleport) are not riders and stay in
the Reaction machinery.
"""
