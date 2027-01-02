# Tianxia Editorial Style & Balance Standard

This standard governs every chapter, Aspect, Path, Method, Foundation, Insight, and Item in the Tianxia Bible.

---

## 1. Writing & Editorial Style

Write for a player who knows basic D&D 5e (2024 / 5.5e) and wants to run a character at the table without wading through legal disclaimers.

### Core Rules
- **Plain, active second person ("you").** Lead every ability with one sentence saying what happens in play.
- **State rules once, in one place.** Universal definitions (Barriers, Domains, Formation Anchors, Concentration, Area Recipients, Source CL) live in the Cultivator's Handbook and Aspect Frontmatter—never repeated verbatim inside 90 separate entries.
- **Compact fact line on every active ability.** Use one clean line:
  `**Action** | **Range:** 60 ft | **Duration:** Concentration, up to 1 minute | **Cost:** 3 CP`
  Omit free costs (`0 CP`), omit `Duration` for instantaneous effects, and include `**Use Limit:**` or `**Prerequisite:**` only when present.
- **Keep mechanics exact and scannable.** Use short bullets and small Realm tables. Clearly distinguish hits from damage, turns from rounds, damage types from conditions, and "may" from "must."
- **No internal factory jargon.** Strip `Factory Combat Bucket`, `Factory Routing`, `Canonical Action Type`, `apply manually`, `rider`, and `damage packet` from the Bible.
- **No exclamation marks in rules text.** Write like an authoritative tabletop rules reference, never like a sales pitch or promo copy.
- **Zero undefined abilities, terrain, or effects.** Every named condition, terrain hazard (such as Lava Lake, Molten Terrain, Deep Sand, Dense Smoke), prerequisite, or referenced technique must be explicitly defined in its Aspect's Core Rules, inline on the ability, or in Book 1 / `00_how_aspects_work.md`.

### Banned AI-isms & Bloat
- **No negative parallelism:** No *"It's not X, it's Y."* No *"No X. No Y. Just Z."* No *"Wax does not win by being harder than the world. Wax wins by..."*
- **No defensive boundary essays:** Do not write 40 lines saying what an Aspect *cannot* replace (*"Wax does not replace Fire. Wax does not replace Protection. Wax does not replace Illusion..."*). State what the Aspect **does**; if one specific boundary matters, state it in one sentence.
- **No purple prose or fake proverbs:** Cut melodramatic epigraphs, reflexive triplets, em-dash-heavy rhythm, and generic filler (*"a testament to"*, *"tapestry"*, *"palpable tension"*). Flavor should be concrete, sharp, and brief—one or two sentences max per section.
- **No finicky stipulations:** Cut awkward tracking hoops (*"moving more than 10 feet through your terrain for the first time on a turn"*, 45-word Hide exceptions, multi-condition gates that rarely trigger). Use clean 5.5e triggers (*"enters or starts its turn in"*, *"can't Hide unless behind Total Cover"*).

---

## 2. Factory Canon Baked Into the Bible

Every book reflects the current live Factory rules:

| System | Bible Canon |
|---|---|
| **Paths & Multi-Pathing** | All four Paths (Body Refining, Qi Cultivation, Spirit Awakening, Chakra) start at level 0. A legal Method initiation brings a Path to level 1. Path levels track independently; **Overall CL** = highest attained Path level. Gestalt features (duplicates don't stack; highest wins). |
| **Hit Points** | One HP/Hit Die progression at Overall CL using the largest Hit Die among Paths above level 0 (d12 for Body, d10 for Chakra, d8 for Qi/Spirit). |
| **CP Pools & Floors** | Tracked separately per Path: Body Stamina = `Body CL × CON mod` (min 0); Qi = `Qi CL × INT or CHA mod` (min `2 × Qi CL`); Spirit Resonance = `Spirit CL × WIS mod` (min `2 × Spirit CL`), Chakra Points = `Chakra CL × chosen CON or WIS mod` (min 0). |
| **Reaching 0 CP** | Dropping any CP pool from above 0 to 0 gives **1 level of Exhaustion** (applies in and out of combat). |
| **Starting Talents** | At CL 1 with an active Background: **3 baseline talents** (Background talent + Sect-Trial Aspect talent + CL 1 level talent). Total free talents at CL `n` = **`n + 2`**. Up to 5 trained choices per new highest CL. |
| **Skills, Origins, Foundations** | 2 nonduplicate skills per Path first attained above 0; 1 mandatory Origin Insight; 1 Foundation required at CL 5+; ASI or Cultivation Insight at overall CL 4, 8, 12, 16, 19 (once per character). |
| **Realms & Ability Caps** | Mortal (1–4, cap 22), Foundation (5–9, cap 22), Core Formation (10–14, cap 23), Nascent Soul (15–19, cap 24), **Immortal** (20, cap 26), plus Mythic CL 21–40 (Void 28, Dao Lord 30, Heavenly Emperor 32, Primordial 34, Transcendence 40). |
| **Immortal Arts** | Unlock at **CL 15** (1 new Immortal Art per CL from 15 onward). |
| **Concentration** | **Realm-scaled capacity:** Mortal **1**, Foundation **2**, Core Formation **3**, Nascent Soul **4**, Immortal **5** (+1 per Mythic Realm). Duplicate buffs on the same creature don't stack. Taking damage calls for **one** Concentration save; failing ends only your **most recently started** Concentration technique. Starting one above your limit ends the **oldest**. |
| **Harmful Area Recipients** | Harmful Martial and Hybrid Martial areas affect **enemies only** by default unless an effect explicitly states it hits everyone (such as an earthquake stomp or sphere-wide silence). |
| **Base Aspect Attacks** | All 0-CP Aspect attack abilities deal **listed dice + Path key ability modifier** (uniform across all Aspects). |
| **Live Path Buffs** | **Qi Armor** grants **+5 AC** (was +3). **Iron Fist** uses **Strength, Dexterity, or Constitution**. **Way of Darkness: Meld** is an **Action**. |
| **3D Movement & Altitude** | 3D Chebyshev grid distance in 5-ft steps. Climbing costs +1 ft per ft without a Climb Speed. Falling deals 1d6 Bludgeoning per 10 ft (max 20d6) and knocks Prone if damage is taken; deliberate `jump down` has no free safe drop. |
| **Economy & Starting Kits** | Low-gold society: `10 Copper Cash (CC) = 1 Silver Tael (ST)`, `10 ST = 1 Gold Tael (GT)`, `100 GT = 1 Low-Grade Spirit Stone (LSS)`. Mundane gear priced one denomination below 5.5e SRD (`gp -> ST`). Characters start with Background kit + Path Starting Kit (Option A or B). |

---

## 3. High-Power Xianxia Aspect Balance Standard

Tianxia is a high-power xianxia game. Cultivators shatter walls at Foundation, rewrite battlefields at Core Formation, and warp regions at Nascent Soul. Weak or quirky Aspects should feel **just as lethal, creative, and exciting to play** as Fire, Sword, or Lightning—while apex high-risk Aspects keep their dangerous ceiling.

### Power Tiers & Asymmetrical Top-Ends

1. **Apex Ceiling (Clean & Simplify Only — Do NOT Inflate):**
   - **Way of Unmaking** is the absolute burst-damage ceiling (`16d10–24d10` at Nascent Soul / Secret Inheritance) because you pay HP, Crack, and Black Vein Strain to break the normal curve.
   - Other Restricted apex Aspects already near the ceiling (**Way of the Void, Way of Space, Way of Fate, Way of the Daemon, Way of Hunger, Way of the Source**) are cleaned up and stripped of finicky hoops while never falling below their live printed dice.
2. **High-Power Xianxia Standard — Asymmetrical by Raising Offensive Daos (All Other Aspects):**
   - **Hard Floor Rule:** No Bible ability may deal less damage than the same ability in the live game (`APP/authority/typed_mechanics/rules_text.json`). Create variety by **raising** damage-focused Aspects higher and giving control, social, craft, and defense Aspects stronger utility, lockdown, reflection, or buff effects on top of their full dice—never by cutting damage below live.
   - **Zero Unprompted Cuts:** Preserve every real live ability from the game's Aspect, Path, Subpath, Foundation, and Insight catalogs. Modernize, buff, and streamline weak abilities rather than deleting them (cut only truly dead mechanics that cannot work even after modification).
   - **Consistent Realm Flagship CP Bands:** Realm CP bands (`1–2 / 3–5 / 5–8 / 10–15 CP`) apply consistently to flagship active techniques. Lightweight riders, stances, reactions, and passive upgrades may sit below the flagship band (`0–4 CP`) when appropriate.
   - **Seven Asymmetrical Top-End Archetypes (Nascent Soul & Secret Inheritance):** Do **not** stamp every Aspect with a `12 CP / Fly 60 ft` Sovereign Form or identical Nascent damage. Each Aspect peaks in its own lane:
     1. **Elemental / Cosmic Ascension** *(Air, Fire, Lightning, Radiance, Stars, Space, Void, Weather, Yang, Yin)*: True aerial ascension (Fly 60–80 ft only where flight belongs to the element), raw elemental cataclysms (`14d10–16d10` Nascent / `18d10–20d10` Secret for blasters), or spatial/cosmic law shifts.
     2. **Martial Mastery & Weapon Intent** *(Axe, Barrage, Berserker, Brute, Twin Weapons, Iron Fist, Monkey, Saber, Shield, Spear, Sword, The Piercing Needle, Wrestling, Weapons, Athletics, Drunken Master)*: Weapon-intent zeniths, stance syntheses, counter-riposte chains, reach/tempo explosions, and terrifying executions (`14d10–16d10` Nascent / `18d10–20d10` Secret for offensive weapon Daos)—**no arbitrary 60-ft flying wizard forms** (only Sword-Flight or explicitly winged martial arts fly).
     3. **Battlefield & Domain Architects** *(Earth, Metal, Ice, Water, Magma, Sand, Formations, Traps, Verdant Growth, Chains, Thread, Ink, Wax, Glass, Ash, Smoke)*: Living terrain rewrites, 60–120 ft domains, trap/formation lattices, seal prisons, and multi-round battlefield control alongside full `11d10–13d10` Nascent damage (`14d10–16d10` for Magma).
     4. **Shadow, Subterfuge & Precision** *(Darkness, Shadow, Illusion, The Hidden Eye, Scoundrel, Poison, Dreams)*: Untargetable phantom states, shadow-step ambushes, information omniscience, lethal single-target marks/poisons, and scene-wide narrative deception (`11d10–13d10` Nascent + lethal riders).
     5. **Summoning, Craft & Resource Engines** *(Alchemy, Blacksmith, Harvest, Talismans, Puppetry, Beastmastery, Spirit Companions, Death, Blood, Hunger)*: Living masterworks, instant Legendary talismans/pills, sovereign legions, beast fusions, and persistent resource domination (`11d10–13d10` Nascent + supreme craft/summon impact).
     6. **Command, Social & Court Authority** *(Warleader, Sect Stewardship, Beauty, Music, Jester, Karma, Fate)*: Action-economy multipliers for allies, unbreakable edicts, fate-rewrites, morale reversals, and court-scale mandates on top of full `10d10–13d10` Nascent dice.
     7. **Life, Restoration & Absolute Defense** *(Life, Protection, Guardian, Flowers, Flowing River, Retribution, Sound)*: Cheat-death sanctuaries, mass restoration, 150% attack reflections, and immovable wards on top of full `10d10–13d10` Nascent dice (`20d10` live Sound capstone preserved).

### Unified Realm Power Curves (Varied by Dao Role — Offensive Daos Hit Hardest)

All scaling aligns cleanly to the four standard player Realms: **Mortal (CL 1–4)**, **Foundation (CL 5–9)**, **Core Formation (CL 10–14)**, **Nascent Soul (CL 15–19)**, with an extra step at **Immortal (CL 20)** where appropriate. Damage scales **upward** by Dao role so pure offensive and weapon Aspects sit clearly above `12d10` at Nascent Soul, while hybrid, control, and support Aspects retain full high-power dice plus stronger tactical effects:

- **Tier 0 — Self-Harm Apex (*Unmaking*):** Absolute burst ceiling (**`24d10`** on *Sixth Ruin Form* and *The Moment Nothing Answers*, matching live) because it consumes HP, Crack, and Black Vein Strain.
- **Tier 1 — Damage-Focused Blasters & Weapon Daos** *(Air, Axe, Barrage, Berserker, Brute, Destruction, Twin Weapons, Fire, Force, Gravity, Iron Fist, Lightning, Magma, Radiance, Saber, Sniper, Spear, Stars, Sword, Weather, Yang)*: Highest orthodox damage—`6d10` / `6d12` / `8d10` stance attacks (never below live), **`14d10–16d10`** Nascent Soul signatures, and **`18d10–20d10`** Secret Inheritances.
- **Tier 2 — Hybrid, Control, Terrain, Shadow, Craft, Court & Defense Daos** *(all other Aspects)*: Preserve full pre-nerf & live dice (**`5d10–6d10`** stance attacks, **`10d10–13d10`** Nascent Soul signatures, **`14d10–16d10`** Secret Inheritances, **`20d10`** on Sound's live Secret Inheritance) while stacking stronger lockdown, terrain rewrites, buffs, reflections, summons, or miracles on top.

| Ability Role | Mortal (CL 1–4) | Foundation (CL 5–9) | Core Formation (CL 10–14) | Nascent Soul (CL 15–19) |
|---|---|---|---|---|
| **0-CP Base Attack** (Offensive / Hybrid / Support) | `1d10` / `1d8` + key mod | `2d10` / `2d8` + key mod | `3d10` / `3d8` + key mod | `4d10` / `4d8` + key mod |
| **Flagship CP Band** *(riders/stances may cost less)* | 1–2 CP | 3–5 CP | 5–8 CP | 10–15 CP |
| **Single-Target Strike / Execution** | `2d8–3d10` + rider (1–2 CP) | by cost, see **Harm by cost** | by cost | by cost |
| **Burst AoE (15–30 ft / Line / Cone)** | `3d6–3d8` + rider (1–2 CP) | by cost, see **Harm by cost** | by cost | by cost |
| **Sustained Zone / Domain (Conc, 1 min)** | `1d8–2d6` or strong control (1–2 CP) | by cost + control | by cost, or 30-ft Domain Aura | by cost, or 60–120 ft terrain/law rewrite |
| **Reaction Defense / Counter** | Reduce `1d10 + mod` (1 CP); scales by Realm | Counter / shield + rider (2–3 CP) | High-impact intercept or counterstrike (3–4 CP) | Cheat-death / 150% reflection / counter-chain (4–8 CP) |
| **Combat Summon / Legion / Construct** | Utility helper (1–2 CP) | Skirmisher (`AC 12+PB`, `HP 5×CL`, `1d10+mod`) | Combat avatar (`AC 13+PB`, `HP 6×CL`, `2d10+mod` + rider, 5–6 CP) | Sovereign legion / elite construct (`AC 15+PB`, `HP 8×CL`, 2 attacks) |
| **Nascent Soul Apex (Archetype-Specific)** | — | — | — | **10–15 CP, 1 min, no Conc, 1/LR:** Stance attacks `6d10–8d10` / `6d12` (Offensive) or `5d10–6d10` (Control/Support, never below live); Aerial Ascension (elemental/cosmic only), Martial Zenith, Grand Domain, Phantom Step, Masterwork/Legion, Court Edict, or Immortal Sanctuary |
| **Secret Inheritance (CL 17+, Varied by Dao Tier)** | — | — | — | **10–15 CP, 1/Week or Quest-bound:** **Offensive:** `18d10–20d10` (below Unmaking's `24d10` self-harm ceiling); **Control/Support:** `14d10–16d10` (Sound `20d10` live floor) + supreme terrain, lock, reflection, or non-blast miracles |

#### Harm by cost

What one use of a paid art deals in full, for a Dao that lives by harm. It grows at CL 10 and CL 15 by the same table, and healing counts like a blow at one foe. An art that also holds, blinds or takes something away stays a step below; one with a real price or a setup stands above. A passed save halves it, and the half grows with the level too.

| | 1–2 CP | 3 CP | 4 CP | 5 CP | 6 CP | 7–8 CP | 10+ CP |
|---|---|---|---|---|---|---|---|
| One foe, Foundation | `5d8–6d8` | `7d8` | `8d8` | `10d8` | — | — | — |
| One foe, Core Formation | `6d8–8d8` | `9d8` | `11d8` | `12d8` | `13d8` | `14d8–16d8` | — |
| One foe, Nascent Soul | `8d8–10d8` | `12d8` | `14d8` | `15d8` | `16d8` | `18d8–20d8` | `25d10` |
| An area, Foundation | `6d6–6d8` | `7d8` | `8d8` | `9d8` | — | — | — |
| An area, Core Formation | `8d6–7d8` | `8d8` | `9d8` | `10d8` | `11d8` | `12d8–13d8` | — |
| An area, Nascent Soul | `10d6–9d8` | `10d8` | `12d8` | `13d8` | `14d8` | `15d8–16d8` | `20d10` |
| Every turn in a place, Foundation | `3d8` | `4d8` | `5d8` | `5d8` | — | — | — |
| Every turn in a place, Core Formation | `4d8` | `5d8` | `6d8` | `6d8` | `7d8` | `7d8–8d8` | — |
| Every turn in a place, Nascent Soul | `5d8` | `7d8` | `7d8` | `8d8` | `8d8` | `9d8–10d8` | `10d8` |

#### How long it lasts

- **A hindrance lasts 1 minute.** Whoever bears one that stops them from acting, moving or seeing saves again at the end of each of their turns; a lesser one stays, or somebody spends an Action to take it off. "Until your next turn" is for what belongs to one blow: a stance, a parry, a feint, a lost Reaction.
- **Every Dao has one edge of its own:** a way in which what it leaves behind deepens, spreads, comes due or turns into something else while the fight goes on. It stands once, near the mark or in the Core Rules; the arts only say that they feed it.
- **The same hindrance from the same art is renewed, never doubled.** Different arts add up.

### Aspect Entry Template (Standardized Across All 90 Aspects)

Every Aspect follows this exact order so players and the Factory app can read any Aspect in seconds:
1. **Header & Quick Profile Table** (Type, Qi Expression, Primary / Open / Conditional Paths, Key Mechanics)
2. **Dao Profile** (Reality Principle, Dao Trail, Shadow, Natural / Testing / Shadow Trigrams — 5 crisp lines)
3. **Core Rules** (3–4 clean Aspect-specific keywords; no repeated 5.5e boilerplate)
4. **Base Abilities** (gained automatically when learning the Aspect)
5. **Mortal Realm Talents** (CL 1+)
6. **Foundation Realm Talents** (CL 5+)
7. **Core Formation Realm Talents** (CL 10+)
8. **Nascent Soul Realm Talents** (CL 15+)
9. **Secret Inheritance** (CL 17+, GM/story gated)
10. **Optional Cultivation Variants** (2–3 clean, mutually exclusive variants with real trade-offs and zero busywork)
11. **Path Synergies** (Qi Cultivation, Spirit Awakening, Body Refining, Chakra where eligible — crisp mechanical hooks, no tangled cross-prerequisite loops)
12. **Cultivation Insights** (4–6 clean Aspect-linked Insights)
