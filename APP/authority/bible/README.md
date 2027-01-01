# Tianxia: The Immortal's Path — Master Rules Bible

This repository is the **single source of truth** for the Tianxia tabletop RPG and the **Cultivation Factory** app. Every rules change, balance pass, and editorial update happens here first before being compiled and mirrored into the Factory docs.

## Design Goals

1. **Plain, direct English.** Written for someone who knows basic D&D 5e (2024 / 5.5e). Short sentences, active verbs, concrete xianxia cultivation flavor, zero filler, zero AI-isms, and zero internal software tags.
2. **Matches live game canon.** All 35 owner rulings, Realm-scaled Multi-Concentration (`1 / 2 / 3 / 4 / 5`, +1/Mythic Realm), enemies-only harmful Martial/hybrid areas (with the four explicit `everyone` overrides preserved), 3D flight/altitude/roof combat, `+Path key mod` on base `0 CP` Aspect attacks, `Qi Armor` (`+5 AC`), `Iron Fist` (`STR/DEX/CON`), `Way of Darkness: Meld` (Action), Stamina-0 Exhaustion, and the Low-Gold economy with Path & Background Starting Kits are baked directly into the text.
3. **High-power xianxia feel across all 90 Aspects.** Weak and overly timid Aspects are lifted to a real, satisfying xianxia baseline with clear combat loops alongside their signature flavor, while apex high-risk ceilings (**Way of Unmaking**, **Way of the Daemon**, **Way of Fate**, **Way of Hunger**, **Way of the Source**, **Way of Space**, **Way of the Void**) stay respected without power creep.
4. **No finicky stipulations.** Awkward tracking conditions, dead-math costs, and duplicate boilerplate are simplified into clean 5.5e triggers.

## Complete 7-Book Library

| Book | Folder | Compiled Output | Scope & Authoritative Coverage | Status |
|---|---|---|---|---|
| **Book 1: Cultivator's Handbook** | `01_cultivators_handbook/` | `compiled/CULTIVATORS_HANDBOOK.md` | 18 chapters (including 6A): core rules, creation (playable peoples & devils), 4 Paths, CL 1–20 progression, combat, flight/3D battlefields, manuals & forged techniques, economy & wealth, exploration/sects, **43 Backgrounds**, **74 Origin Insights**, and **Demonic & Tennin Cores (72 Imprints)** | Complete |
| **Book 2: Aspects of the Dao** | `02_aspects_of_the_dao/` | `compiled/ASPECTS_OF_THE_DAO.md` | Shared Aspect rules, Path access, Dao Profiles, and **all 91 rebalanced Aspects** (`01_air.md`–`91_primal_chaos.md`) | Complete |
| **Book 3: Paths & Subpaths Compendium** | `03_paths_and_subpaths/` | `compiled/PATHS_AND_SUBPATHS.md` | Subpath rules, **42 Body Refining Subpaths** (+ Body Variants), **80 Qi Cultivation Subpaths**, **34 Spirit Awakening Traditions**, **7 Chakra Wheels**, and Bonded Companions | Complete |
| **Book 4: Cultivation Methods & Foundations** | `04_methods_and_foundations/` | `compiled/METHODS_AND_FOUNDATIONS.md` | Method rules & AP routing, **all 142 Cultivation Methods**, and **all 90 Authoritative Foundations** | Complete |
| **Book 5: Cultivation Insights Compendium** | `05_cultivation_insights/` | `compiled/CULTIVATION_INSIGHTS.md` | Insight rules & **all 609 selectable Cultivation Insights** (238 Path/General + 371 Aspect Insights) | Complete |
| **Book 6: Treasury & Armory** | `06_treasury_and_armory/` | `compiled/TREASURY_AND_ARMORY.md` | Low-Gold economy, Path Starting Kits, **200 Mundane Equipment items**, custom weapon & armor forging (**32 Weapon Chassis / 38 Materials / 77 Enchantments**; **13 Armor Chassis / 33 Materials / 60 Enhancements**; **2 Worked Examples**), **179 Consumables/Pills/Talismans**, **456 Wondrous Treasures, Set Pieces & Immortal Artifacts**, and **9 Treasure Sets** | Complete |
| **Book 7: Immortal Arts & Mythic Realms** | `07_immortal_arts_and_mythic/` | `compiled/IMMORTAL_ARTS_AND_MYTHIC.md` | CL 15+ Immortal Art construction engine, **all 17 Dao Divinities** (13 Common + 4 Restricted: Fate, Time, Soul, Heaven), the **Mythic Realms framework (CL 21–40)** with tactical Trigram Tribulations, **Presence & Dao Images** (all 90 Aspects), **12 very rare Spiritual Bodies**, the **Escaping Soul**, breakable terrain, Immortal Manners, and the **God-Corpse Labyrinth** (divinity, Gifts, Ruins and the Beat) | Complete |

## Working Standards & Build Script

- **Editorial & Balance Standard:** [STYLE_AND_BALANCE_STANDARD.md](STYLE_AND_BALANCE_STANDARD.md)
- **Compile Script:** Run `python3 tools/build_books.py` to stitch each modular book folder into a single-file Markdown book under `compiled/`.

## Source Provenance

Reconciled from the Tianxia source manuscripts and live Cultivation Factory authorities:
- `Tianxia_PHB_Manuscript_v0_7_Subpaths_Inserted.md`
- The 85-Aspect compendium source manuscript
- `TIANXIA_RULES_AS_WRITTEN.md` & `rules_as_written.json` (RAW-001–191, owner rulings Q01–Q35)
- `Tianxia_Methods_Complete_Readable_MET1R4.md`, `Authoritative_Foundations_v0_4B.json`, and `rules_grants_index.json`
- Factory runtime authorities (`owner_text_edits.json`, `concentration.json`, `forged_techniques.json`, `area_recipient_overrides.json`, the Aspect Path-access and Dao authority tables, `Tianxia_Body_Refining_Variants_R1.md`, `Tianxia_Starting_Kit_Authority_R1.json`, `FLIGHT_ALTITUDE.md`, and the Immortal Arts / Dao Aspects modules).
