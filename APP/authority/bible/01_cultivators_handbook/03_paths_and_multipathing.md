# Chapter 3: Paths, Resources & Multi-Pathing

A **Path** is your core cultivation chassis from CL 1 through CL 20. Tianxia has four orthodox Paths, and every character begins with all four tracked independently at level 0 until initiated through a Method.

| Path | Key Ability | Hit Die | Resource (CP) | Armor Training | Weapon Training |
|---|---|---:|---|---|---|
| **Body Refining** | Strength, Dexterity, or Constitution *(chosen once)* | d12 | **Stamina** | Light, Medium, Shields | Simple & Martial weapons |
| **Qi Cultivation** | Intelligence or Charisma *(chosen once)* | d8 | **Qi** | Light armor | Simple weapons |
| **Spirit Awakening** | Wisdom | d8 | **Resonance** | None | Simple weapons |
| **Chakra** | Constitution or Wisdom *(chosen once)* | d10 | **Chakra Points** | Light, Medium, Shields | Simple & Martial weapons |

### Path Skill Lists (Choose 2 Nonduplicate Skills Per Attained Path)
- **Body Refining:** Acrobatics, Athletics, Intimidation, Perception, Survival
- **Qi Cultivation:** Arcana, History, Insight, Investigation, Medicine, Nature, Perception, Persuasion, Religion
- **Spirit Awakening:** Deception, Insight, Investigation, Medicine, Perception, Persuasion, Religion
- **Chakra:** Athletics, Insight, Medicine, Nature, Perception, Performance, Survival

---

## Path Identity & Projection Boundaries

Each Path interacts with the world differently:
- **Body Refining** turns power inward. Unless a specific talent, variant, Insight, or item explicitly allows external projection, Body Refining abilities originate from your body, breath, strikes, movement, or held weapons. *(Martial Aspect ranged attacks like thrown axes or bows use physical skill, not projected Qi.)*
- **Qi Cultivation** refines and projects external energy through techniques, Domain Armaments, Fields, Formations, talismans, and artifacts.
- **Spirit Awakening** works through soul authority, perception, vows, spiritual pressure, exorcism, bonded spirits, and Domains.
- **Chakra** turns power through seven Wheels. Techniques begin in your body, breath, voice, gaze, or held weapon.

### Saving Throws
None of the four orthodox Paths grant permanent saving throw proficiencies. Instead, each Path grants an active defensive Response at CL 1 (**Tempered Response**, **Cultivated Response**, **Soulward Response**, or **Chakra Response**) that lets you add your Proficiency Bonus to failed saves or resist effects under its printed trigger. Adding PB this way does not stack with actual saving throw proficiency from another source.

---

## Hit Points & Cultivation Points (CP)

### Hit Points (Single Track)
You have **one Hit Point and Hit Die progression** at your **Overall CL**, using the **largest Hit Die** among the Paths you have attained above level 0:
- **Body Refining (d12):** `12 + CON mod` at CL 1, then `1d12` (or `7`) `+ CON mod` per CL.
- **Chakra (d10):** `10 + CON mod` at CL 1, then `1d10` (or `6`) `+ CON mod` per CL.
- **Qi Cultivation / Spirit Awakening (d8):** `8 + CON mod` at CL 1, then `1d8` (or `5`) `+ CON mod` per CL.
- Minimum +1 HP gained per CL.
- When a new Path raises your largest Hit Die, add `2 + (Overall CL − 1)` to maximum HP per step from d8 to d10 to d12. Going straight from d8 to d12 adds `4 + 2 × (Overall CL - 1)`. Do not reroll past Hit Dice.

### Maximum CP Pools (Tracked Separately Per Path)
Each Path you attain above level 0 has its own separate CP pool calculated from **that Path's attained level**:

| Path | Maximum CP Formula |
|---|---|
| **Body Refining (Stamina)** | `Body CL × STR, DEX, or CON modifier` *(minimum 0)* |
| **Qi Cultivation (Qi)** | `Qi CL × INT or CHA modifier` *(minimum `2 × Qi CL`)* |
| **Spirit Awakening (Resonance)** | `Spirit CL × WIS modifier` *(minimum `2 × Spirit CL`)* |
| **Chakra (Chakra Points)** | `Chakra CL × chosen CON or WIS modifier` *(minimum 0)* |

Methods, Foundations, Insights, and items modify maximum CP only where explicitly stated.

### Spending CP & Reaching 0 CP
- Pay CP when you activate a technique. Missing an attack or having a target pass its save does not refund CP.
- **0 CP Exhaustion Rule:** Whenever any of your CP pools drops from **above 0 to exactly 0**, you immediately gain **1 level of Exhaustion**. Each pool tracks this separately. Starting a scene at 0 CP does not add another level, but regaining CP and dropping to 0 again does.

### CP Recovery by Path

| Path | Short Rest (1 hr) | Long Rest (8 hrs) | Full Cultivation Session (2 hrs, 1/Long Rest) |
|---|---|---|---|
| **Body Refining** | Recover half max Stamina (rounded down); usable **twice** per Long Rest | Full Stamina | Full Stamina |
| **Qi Cultivation** | Recover Qi equal to **Qi CL**; usable **once** per Long Rest | Half max Qi (rounded down) | Full Qi |
| **Spirit Awakening** | Recover Resonance equal to **Spirit CL**; usable **once** per Long Rest | Half max Resonance (rounded down) | Full Resonance |
| **Chakra** | Recover half max Chakra Points (rounded down), **twice** per Long Rest | Full Chakra Points | Full Chakra Points |

One 2-hour Full Cultivation Session restores **all** active Path pools if your practice covers each Path.

### Powering Path (Multi-Path Characters)
- Path features always spend their own Path's pool.
- Abilities that name Stamina, Qi, Resonance, or Chakra Points must use that pool.
- For generic CP abilities (such as Aspect talents or Forged Techniques), record which legal Path powers it when you learn or create it. You cannot split a single activation's cost across two pools unless an ability explicitly says so.

---

## Independent Multi-Path Cultivation

Tianxia uses a **gestalt-style independent Path model**:
1. **All four Paths exist at level 0.** You advance a Path from 0 to 1 through a legal **Method initiation** (never by inventing a level-0 AP cost).
2. **Each Path tracks its own attained level** (for example, `Qi 5 / Body 2 / Spirit 0 / Chakra 0`).
3. **Overall CL equals your highest attained Path level.** Overall CL drives your Proficiency Bonus, Realm, Hit Points, Ability Cap, Concentration Limit, Level Talents (`n + 2`), Trained Choices (up to 5 per new highest CL), ASI/Insight milestones (CL 4, 8, 12, 16, 19), Foundation access (CL 5+), and Immortal Arts (CL 15+).
4. **Each Path grants features at its own attained levels.** Choose a Subpath at Path level 3 with tiers at 6, 10, 14, and 18. Chakra opens Wheels at 1, 5, 10, 15, and 20 instead.
5. **No duplicate stacking.** If two Paths grant the same universal benefit (such as Extra Attack or adding PB to a saving throw), take the stronger version rather than stacking them.
6. **Catching up a lower Path does not repeat character-level grants.** If you are `Qi 5 / Body 2` and raise Body to 4, you gain Body's CL 3 Subpath and CL 4 Body state, but you do *not* get a second CL 4 ASI/Insight or extra Level Talents.

### Method AP Routing & Per-Path Advancement Costs
Your **Primary Method** controls which Path(s) receive Attainment Points (AP) and sets each Path's **AP Multiplier** (for example: `×1` for a single-Path Method, `×3` for a dual-Path Method, `×5` for a tri-Path Method, or a custom split printed in the Method).

For each Path `p`, the AP needed to advance from its current level to its next level is:

> **`Required AP = Base AP for Path p's current level × Primary Method Multiplier for Path p`**

| Current Path Level | Base AP to Next Level | Current Path Level | Base AP to Next Level |
|---:|---:|---:|---:|
| **1 → 2** | 300 | **11 → 12** | 20,000 |
| **2 → 3** | 600 | **12 → 13** | 20,000 |
| **3 → 4** | 1,800 | **13 → 14** | 25,000 |
| **4 → 5** *(Foundation)* | 3,800 | **14 → 15** *(Nascent Soul)* | 30,000 |
| **5 → 6** | 7,500 | **15 → 16** | 35,000 |
| **6 → 7** | 9,000 | **16 → 17** | 35,000 |
| **7 → 8** | 11,000 | **17 → 18** | 40,000 |
| **8 → 9** | 14,000 | **18 → 19** | 45,000 |
| **9 → 10** *(Core Formation)* | 16,000 | **19 → 20** *(Immortal)* | 50,000 |
| **10 → 11** | 18,000 | **20 → 21** *(Void Realm)* | 60,000 |

#### Mythic Realms Base AP (CL 21–40, Same Method Multiplier Formula)

| Current Path Level | Base AP to Next Level | Current Path Level | Base AP to Next Level |
|---:|---:|---:|---:|
| **21 → 22** | 65,000 | **31 → 32** | 170,000 |
| **22 → 23** | 70,000 | **32 → 33** | 185,000 |
| **23 → 24** | 75,000 | **33 → 34** | 200,000 |
| **24 → 25** | 80,000 | **34 → 35** | 215,000 |
| **25 → 26** *(Dao Lord)* | 95,000 | **35 → 36** *(Primordial)* | 245,000 |
| **26 → 27** | 105,000 | **36 → 37** | 270,000 |
| **27 → 28** | 115,000 | **37 → 38** | 295,000 |
| **28 → 29** | 125,000 | **38 → 39** | 320,000 |
| **29 → 30** | 135,000 | **39 → 40** *(Transcendence)* | 400,000 |
| **30 → 31** *(Heavenly Emperor)* | 155,000 | | |

*Example:* A `Qi 4 / Body 1` cultivator using a `×3` dual-Path Method needs `3,800 × 3 = 11,400` routed AP for `Qi 4 → 5`, and `300 × 3 = 900` routed AP for `Body 1 → 2`. The exact same multiplier applies beyond CL 20 (for example, `Qi 20 → 21` on a `×3` Method requires `60,000 × 3 = 180,000` routed AP). Each Path pays its own threshold from AP routed to it; you never duplicate an AP award across Paths.

### Breakthrough Checks
Reaching the required AP makes you **eligible** for breakthrough—it is not automatic:
- **Same-Realm Breakthrough DC:** `10 + target Path level`
- **New Realm Entry DC (CL 5, 10, 15, 20, 21, 26, 31, 36, 40):** `10 + (2 × target Path level)`
- Roll a **Cultivation Check** using that Path's Key Ability and your Proficiency Bonus.
- On a **failed** breakthrough, your routed AP toward that level resets to **half the required threshold** (plus any Method or GM bottleneck consequences).

---

## Core Path Feature Schedules (Summary)

Full feature rules are in Chapters 4, 5, 6, and 6A. Character-level ASI/Insight milestones (CL 4, 8, 12, 16, 19) are gained once per character.

| Path Level | Body Refining | Qi Cultivation | Spirit Awakening | Chakra |
|---:|---|---|---|---|
| **1** | Tempered Response, Unarmored Defense (`10 + key mod + PB`), Iron Fist (`STR/DEX/CON`), Stomping Step | Cultivated Response, Qi Sensing, Qi Technique Potency | Soul Anchor, Soulward Response, Spiritual Sense, Mind Spike, The Mark Goes Deeper | Chakra Awakening, Open Palm, Chakra Response, Primary Wheel, First Breath, Pulse Reading, Embodied Chakra Practice |
| **2** | Stamina Guard | Meridian Regulation | Soul Gaze, Slip the Flesh | Vital Assimilation |
| **3** | **Body Subpath** | **Qi Subpath** | **Spirit Awakening Subpath** *(Spirit Tradition)* | **Deepen your Primary Wheel** |
| **5** | Extra Attack, Body Tempering, Refined Iron Fist | Qi Armor (`+5 AC`) | Domain Pressure, The Soul Leaves Last | Second Wheel, Retained Wheel Foundation, Rising and Falling, Extra Attack (2), Chakra Forging |
| **6** | **Subpath Feature** | **Subpath Feature** | **Tradition Feature** | **Deepen your Foundation Wheel** (or your other Wheel if the first is already Deepened) |
| **7** | Meridian Reinforcement | Featherfall | Astral Projection, Half Out of the World | Vital Grounding |
| **9** | Iron Voice | Domain Armament | Soul Vessel | Deep Pulse Reading |
| **10** | Core Tempering Expression, **Subpath Feature** | Golden Core Form, **Subpath Feature** | **Tradition Feature** | Third Wheel, Living Circuit |
| **11** | Extra Attack Improvement | Golden Core Efficiency | Soul Armor | Stable Wheel Circuit |
| **13** | Indomitable Body | Domain Armament Link | Spiritual Exorcism | Open Wheel Authority |
| **14** | **Subpath Feature** | **Subpath Feature** | **Tradition Feature** | **Deepen all Open Wheels** |
| **15** | Blood Pump | Nascent Soul | Domain Manifestation | Fourth and fifth Wheels, Inner Mandala |
| **17** | Extra Attack Improvement, Heavenly Fist, Perfected Core Tempering | Nine Heavens Gaze, Perfected Golden Core, Domain Armament Upgrade *(Domain Armament damage increase)* | Soul Splitting | Name Held in the Body, improved Living Circuit and Stable Wheel Circuit |
| **18** | **Subpath Feature** | **Subpath Feature** | **Tradition Feature** | **First Apex (Primary or Foundation Wheel)** |
| **20** | Immortal Body, Second Core Tempering Expression | Immortal of Qi, Second Golden Core Form | Immortal Spirit | Last two Wheels, Living Mandala, second Apex, Mandala Center |

---

## Realm Suppression

You can voluntarily suppress your Realm (no action required to suppress or release on your turn unless bound by an oath, duel rule, or seal).

While suppressed to a lower **Effective CL**:
- Use the suppressed CL's Proficiency Bonus and lower-CL ability scaling.
- You cannot activate or benefit from features, talents, Insights, or items requiring a higher CL than your suppressed CL.
- You **keep** your real maximum HP, Hit Dice, maximum CP, ability scores, passive Foundation traits, Soul Anchors, and existing injuries or scars.
