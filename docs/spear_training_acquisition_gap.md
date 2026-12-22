# Spear Training acquisition gap

Scope: `SPEAR_BASE_SPEAR_TRAINING` only. Source inspection against
`8bd818c78df011c2b67145d8e33975468c3e6a75`; no runtime behavior changes.

The decoded entry in `APP/authority/typed_mechanics/rules_text.json` hashes to
`2b4e727b5e0547795fff0c7655f4aa6d13ff3fa0e863494770795ddadbfe5afb`.
The generated CAT3 catalog places it under Spear's Base Aspect Abilities,
with automatic, non-removable, non-talent-slot ownership. Its source scope is
lines 82746–82747 of the Aspect Compendium. The larger source-file and authority
hashes are separate commitments; they are not hashes of this decoded entry.

## Existing producers

- `APP/stage2/service.py::_attach_aspect_components_from_event` calls
  `aspect_component_authority.attach_aspect_automatic_component_receipt`,
  which attaches source-bound automatic-component receipts. This records
  ownership, not execution of every printed clause.
- `APP/combat/factory_compiler.py::compile_character` includes automatic
  component IDs in owned IDs. `_weapon_proficiency` consumes the grant in
  `APP/combat/rules/weapon_specials.json`, whose Spear group contains `qiang`,
  `mao`, `cha_hu_cha`, and `duan_cha`. This is an existing proficiency producer;
  do not duplicate it in a combat plug-in.
- `APP/character_creation/service.py` validates a bonus talent for constructed
  `new_aspect` training. `APP/creation_training_authority.py` describes that
  benefit as unconditional for a newly trained Aspect. It does not test whether
  the character already had all four Spear proficiencies.
- `APP/combat/ext/martial_spear.py` provides weapon selection and damage binding
  for combat techniques. It does not perform Aspect acquisition or award talents.

## Missing producer

No conditional acquisition producer was found that snapshots proficiency in all
four weapon types before learning Spear, then offers and durably grants one
additional eligible Spear talent. Current combat compilation computes proficiency
from current ownership and carried weapons; it is not authoritative evidence of
the prior acquisition state. Checking after the automatic Spear grant would make
the condition true for every learner.

Completion needs a general acquisition entitlement seam, not a new combat hook
or a reviewed-text overlay. The acquisition path must bind the prior proficiency
facts, enumerate all prerequisite-legal Spear talents, obtain the owner's choice
(or an authorized automatic choice), and persist a non-slot talent grant exactly
once. It must remain separate from the ordinary new-Aspect training bonus.

Required native acceptance cases: actual Aspect acquisition with incomplete and
complete prior proficiency; missing/unknown prior facts; another aspect/owner;
eligible and ineligible talent choices; no duplicate entitlement on retry; and
cold commit/reload of both entitlement and chosen talent. None of these are
claimed verified here. There is no combat action, range, target, resource cost,
duration, expiry, or hidden scene fact in this assigned acquisition clause.
