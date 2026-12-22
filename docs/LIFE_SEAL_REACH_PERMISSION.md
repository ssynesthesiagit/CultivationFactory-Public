# Life-Seal Reach permission for a Body Refiner

The GM must decide whether a technique, subpath feature, scripture, or ruling
explains the required physical connection. Learned feature inventory alone is
not evidence of this decision. Before compiling the character for a new fight,
record the ruling in the imported character sheet JSON:

```json
{
  "path_and_subpath": {
    "life_seal_reach_permission": {
      "talent_id": "tianxia.talent.life.life_seal_reach",
      "record_id": "gm-ruling-1",
      "note": "The GM approved this forged technique because a bodily thread connects the Pulse Seal wearer."
    }
  }
}
```

Keep the existing sheet fields alongside this entry. The talent must match
exactly; the source ruling and connection explanation must be nonempty strings.
The compiler reads this record and seals the range permission into the action
bundle, so table commits and reloads retain it. There is no editor button for
this record. Changing the sheet does not grant permission retroactively to an
existing fight. This field records a GM decision; it does not authenticate who
edited the sheet.
