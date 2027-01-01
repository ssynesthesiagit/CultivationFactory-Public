# Way of Alchemy

| Field | Value |
|---|---|
| **Type** | Restricted Power / Refinement & Volatile Combat Aspect |
| **Qi Expression** | Primary: Furnace Qi · Supporting: Medicinal Qi, Fire Qi, Refinement Qi, Earth-Digestive Qi |
| **Paths** | **Primary:** Qi Cultivation · **Open:** Spirit Awakening, Chakra · **Conditional:** Body Refining (via *Body as Cauldron*) |
| **Core Loop** | Refine game-changing **Pills & Elixirs** in downtime, sling **Field Formulae** and **Volatile Pellets** in combat, and summon **Pill Spirits** |

### Dao Profile
- **Reality Principle:** Impurity and potential can be separated by refinement.
- **Dao Trail:** Preparation, mastering furnace heat, accepting calculated risk, and distilling raw spirit materials into pills that defy mortality.
- **Shadow:** Shortcuts, pill addiction, treating living beings as ingredients, or believing refinement justifies any cruelty.
- **Trigrams:** Natural: Li (Fire), Xun (Wind), Gen (Mountain) · Testing: Zhen (Thunder), Kan (Water), Dui (Lake) · Shadow: Li Line 6, Xun Line 6, Dui Line 6.

---

## Core Alchemy Rules

- **Alchemy Key Ability:** **Intelligence** by default (or **Wisdom** via Spirit Awakening, **your Body Refining key ability** via Body Refining's *Body as Cauldron*, or **Constitution or Wisdom** via Chakra).
- **Alchemy Check:** `d20 + PB + Alchemy Key Mod`. Before rolling, spend up to **PB CP** to add **`+1` per CP spent** to the check.
- **Cauldrons & Pill Rarity (Low-Gold Pricing):** Refining requires alchemist's supplies and a cauldron (Travel Cauldron `50 ST` handles Common/Uncommon; Bronze Pill Cauldron `50 GT` handles Rare and grants `+1`; Spirit Furnace `500 GT` handles Very Rare+ and grants `+2`). Improvised gear imposes `−2` on Common/Uncommon checks.

| Pill Rarity | DC | Base Ingredient Cost | Refinement Time | AP Pill Yield *(if AP pill)* |
|---|---:|---:|---|---:|
| **Common** | 12 | `25 ST` | 1 hour | `50 AP` |
| **Uncommon** | 15 | `100 ST` | 2 hours | `150 AP` |
| **Rare** | 18 | `50 GT` | 8 hours | `400 AP` |
| **Very Rare** | 22 | `250 GT` | 7 days | `1,000 AP` |
| **Legendary** | 28 | `1,000 GT` + 1 Heavenly Material | 30 days | Recipe-specific |

- **Refinement Outcomes:**
  - **Success by 5+ (Refined Quality):** Add one bonus: `+PB` to healing/restoration, `+50%` duration, `−1` Saturation, `+1` Save DC, `+25%` AP, or `+1` extra dose (Common/Uncommon).
  - **Failure by 5 or less (Broken Product):** Usable at half potency or adds `+1` Pill Impurity (salvageable as *Bitter Dregs*; hold up to `PB` doses, spend instead of Reagent Stock on *Field Formula* to add **`+PB` Acid or Poison damage**).
  - **Failure by 6+:** Ingredients ruined and furnace backlash (`1d6` Fire/Poison per rarity tier).
- **Pill Saturation & Impurity:** A creature safely takes **1 Cultivation/Enhancement pill per Long Rest**. Additional ones require a Constitution save (`DC 10 + 2 × prior pills taken`): success works with `+1` **Pill Impurity** (`−1` per Impurity to Breakthrough checks); failure wastes the pill and adds `+1` Impurity.
- **Reagent Stock:** Every Long Rest you freely prepare combat vials, smoke tubes, and volatile pellets up to **`PB + Alchemy Key Mod`** uses (free basic stock replenished from ordinary foraging/supplies; special recipes use their own pills).

---

## Base Abilities

### Alchemy Training
Gain proficiency with **Alchemist's Supplies** (if already proficient, gain **1 bonus Mortal Realm Alchemy talent**). You learn *Pill Forging* and *Field Formula*.

### Field Formula
**Action** | **Range:** 60 ft | **Cost:** 0 CP *(basic throw)* or **1 Reagent Stock** *(enhanced burst)*
Hurl a sealed combat vial, smoke packet, or corrosive pellet. Choose one base formula (scales cleanly by Realm: `1d8 + key mod` Mortal, `2d8 + key mod` Foundation, `3d8 + key mod` Core Formation, `4d8 + key mod` Nascent Soul, `5d8 + key mod` Immortal):
- **Medicinal Smoke *(Ally)*:** One ally within range gains **Temporary HP** equal to `dice + key mod` and immediately repeats a save against Poisoned or Disease with Advantage.
- **Numbing Powder *(10-ft radius)*:** Enemies inside make a Constitution save: **Fail** = **Poison** damage (`dice + key mod`) and **cannot take Reactions** until the start of your next turn; **Success** = half damage.
- **Corrosive Dregs *(Single Target or 5-ft square)*:** Dexterity save: **Fail** = **Acid** damage (`dice + key mod`) and coated in burning dregs (the next time it takes damage before your next turn, add **`2 × PB` Acid damage**); **Success** = half damage.
- *(Spending **1 Reagent Stock** adds **`+1` damage/healing die** and widens any area by **+5 feet**.)*

---

## Mortal Realm Talents (CL 1+)

### Core Recipes *(Choose as Separate Talents or Bundle by Focus)*
- **Healing Pill *(Common, Bonus Action)*:** Restores **`2d8 + key mod` HP** (`4d8` at CL 5, `6d8` at CL 10, `8d8` at CL 15; usable `PB` times per Long Rest per creature).
- **Antidote Pill & Calming Heart Pill *(Common, Bonus Action)*:** Choose on refinement: *Antidote Pill* (Advantage vs Poison for 1 hr + immediate repeat save) **or** *Calming Heart Pill* (`+2` on saves vs Charmed, Frightened, Heart Demons, and Concentration for 1 hr).
- **Spirit-Gathering Pill *(Common)*:** Consumed during a 10-minute meditation to gain **`50 AP`** (counts toward Pill Saturation).
- **Fasting Pill *(Common)*:** Eliminates ordinary need for food and water for 7 days.

### Furnace Vent *(Volatile)*
**Action** | **Area:** 15-ft cone | **Cost:** 1 CP + 1 Reagent Stock
Crack a pressurized furnace packet. Enemies in the cone make a Constitution save:
- **Fail:** Take **Fire or Poison** damage (`3d6` Mortal, `5d6` Foundation, `7d6` Core, `9d6` Nascent) and have **Disadvantage on their next attack roll**.
- **Success:** Half damage only.

### Binding Dregs & Corrosive Distillate *(Furnace)*
Enhance your *Field Formulae*:
- **Corrosive Distillate:** Targets failing against Acid *Field Formulae* suffer **`−2 AC`** until the start of your next turn.
- **Binding Dregs *(Action, 30 ft, 1 CP + 1 Reagent Stock)*:** Hurl adhesive furnace slag at one creature (Strength save): **Fail** = Speed drops by **15 feet** (to `0` at CL 5+) and **cannot Dash** until the start of your next turn; **Success** = Speed reduced by 5 feet.

### Cauldron Guard *(Cauldron)*
**Reaction** | **Trigger:** Hit by an attack | **Cost:** 1 CP
Interpose a flash of furnace vapor, reducing damage by **`1d10 + key mod`** (`2d10 / 3d10 / 4d10` by Realm) and stepping **10 feet** without provoking Opportunity Attacks.

### Refinement Foundations *(Refinement)*
- **Rapid Refinement:** Spend `+2 CP` to cut Common/Uncommon refinement time to **one-quarter** (`PB`/Long Rest).
- **Pill Appraisal & Furnace Mastery:** Advantage on Study checks to identify pills, elixirs, powders, ashes, cauldrons, and recipe fragments (auto-identify Common/Uncommon in 10 minutes); `+2` to Alchemy Checks with a cauldron (no penalty with improvised tools).
- **Clean Furnace Method:** After a Short Rest, stabilize one cauldron you used since your last Long Rest. On your next Alchemy Check with it, either ignore one Broken Product flaw or reduce furnace backlash damage by **PB**.
- **Ingredient Substitution:** Replace one required ingredient with a compatible narrative-appropriate ingredient of equal value (`+2` to Alchemy Check DC per substitution).
- **Sealed Dose Method & Bitter Dregs:** Increase max Reagent Stock by **`+PB`**; allies may carry and administer one prepared *Sealed Dose* (*Medicinal Smoke*, *Healing Pill*, *Antidote Pill*, or safe field recipe) as an Action; failed Broken products salvage into **Bitter Dregs** (`+PB` damage on your next *Field Formula*).

### Flour of the White Shell
**Action** | **Range:** 30 ft | **Area:** 10-ft radius | **Duration:** Until the start of your next turn | **Cost:** 1 CP
You break a vial of white powder at a point in range. Each creature in the burst, including you and your allies, makes a Dexterity save. On a failure it leaves a white outline that anyone who can see the powder can follow. It loses the benefits of being Hidden or Invisible for the duration. The powder gives off no light.

---

## Foundation Realm Talents (CL 5+)

### Explosive Pill *(Recipe, Volatile)*
**Prerequisite:** CL 5+ | **Action** | **Range:** 90 ft | **Area:** 20-ft-radius sphere | **Cost:** 3 CP *(or 1 pre-refined Explosive Pill for 0 CP)*
Hurl a volatile pill tuned to **Acid, Cold, Fire, Lightning, or Poison**. Creatures inside make a Dexterity save:
- **Fail:** Take **`6d6` damage** (`8d6` Core Formation, `10d6` Nascent Soul) and suffer a 1-round secondary effect (Poisoned / Slowed / Burning / no Reactions).
- **Success:** Half damage.

### Poison Pill *(Recipe, Volatile)*
**Prerequisite:** CL 5+ | **Action** | **Range:** 60 ft | **Cost:** 3 CP *(or 1 prepared Poison Pill)*
Choose **Venom**, **Nerve**, or **Rotting** formula (Constitution save; each scales to `8d8` at CL 10 and `10d8` at CL 15):
- **Fail:** **Venom** deals **`6d8` Poison/Necrotic damage** and **Poisoned** for 1 minute; **Nerve** deals **`6d8` Poison/Necrotic damage** and **cannot take Reactions or Bonus Actions** (Speed halved) for 1 minute; **Rotting** deals **`6d8` Poison/Necrotic damage** and **cannot regain HP** for 1 minute (repeat save at end of each turn).
- **Success:** Half damage only.

### Meridian-Sealing Pill *(Recipe, Volatile)*
**Prerequisite:** CL 5+ | **Action** | **Range:** 60 ft | **Cost:** 3 CP
Launch a meridian-blocking smoke pellet. Target makes a Constitution save: **Fail** = **`4d8` Acid/Poison damage**, **cannot regain CP**, and **costs of its techniques increase by +1 CP** for 1 minute (repeat save each turn); **Success** = half damage and 1-round penalty.

### Restorative, Energy & Treacherous Pills *(Uncommon Recipes)*
**Prerequisite:** CL 5+
- **Qi Infusion Pill & Stamina Boiling Pill *(Uncommon, `15 GT` ingredients, 3 CP/Stamina refinement, Bonus Action, 1/Short Rest)*:** Recover **`2d6 + PB` CP** (*Qi Infusion Pill* for Qi/Resonance, or *Stamina Boiling Pill* for Stamina or Chakra Points).
- **Pill of Restoration *(Action)*:** Ends one Disease, Poisoned condition, or 1 level of non-0-CP Exhaustion, and restores `4d8 + key mod` HP.
- **False Medicine Pill *(Uncommon, Treacherous)*:** Perfectly mimics one beneficial recipe you know (Study check vs your Save DC to spot). When consumed, grants no benefit and forces a Constitution save: **Fail** = **Poisoned** until finishing a Short Rest; **Success** = Poisoned until end of next turn.
- **Smoke of Returning Breath *(Medicine)*:** With *Medicinal Smoke*, the target may end **Deafened** or **Blinded**, stand from **Prone** freely, or gain **Advantage** on its next Constitution save before your next turn.

### Choking Smoke Pellet & Backdraft Fumes *(Volatile)*
**Prerequisite:** CL 5+
- **Choking Smoke Pellet *(Action, 60 ft, 15-ft radius, 2 CP)*:** Heavily Obscured toxic cloud (Conc 1 min). Enemies entering/starting turn make a Constitution save: **Fail** = `4d8` Poison damage and **Silenced** until next turn; **Success** = half damage.
- **Backdraft Fumes *(Reaction, when hit in melee, 1 CP)*:** Attacker makes a Constitution save or takes **`4d8 + key mod` Fire or Poison damage** and has Disadvantage on its remaining attacks this turn (half damage on a successful save).

### Batch & Enhanced Refinement *(Refinement)*
**Prerequisite:** CL 5+
- **Batch Refinement:** Refine up to **PB doses** in one check (`+50%` time, `+1 CP` per extra dose).
- **Enhanced Pill Effect:** Spend extra CP during refinement to boost healing/CP recovery by `+50%` (`+2 CP`), double duration (`+3 CP`), raise Save DC by `+2` (`+4 CP`), or cut Saturation by 1 (`+4 CP`).

---

## Core Formation Realm Talents (CL 10+)

### Court of the Three-Legged Cauldron *(Alchemy Domain)*
**Prerequisite:** CL 10+ | **Bonus Action** | **Area:** 30-ft aura centered on you | **Duration:** Concentration, up to 1 minute | **Cost:** Expend Martial Focus *(or 5 CP)*
Manifest a roaring spiritual pill furnace around yourself:
- **You and Allies:** Gain **Resistance to Poison and Acid**, regain **`PB` HP** at the start of each turn, and may drink pills as a **Bonus Action**. Your Alchemy Checks gain `+2` and *Field Formulae* gain `+30 ft` range and `+1` die.
- **Enemies:** Starting their turn inside make a Constitution save: **Fail** = **`3d8` Acid, Fire, Poison, or Force damage** and **Poisoned** until the start of their next turn; **Success** = half damage.

### Ten Thousand Dregs Field *(Volatile)*
**Prerequisite:** CL 10+ | **Action** | **Range:** 90 ft | **Area:** 20-ft-radius sphere | **Duration:** Concentration, up to 1 minute | **Cost:** 3 CP
Blanket the ground in boiling cauldron sludge (difficult terrain for enemies). Once per turn on entry or turn start, enemies make a Constitution save: **Fail** = **`5d8` Acid or Poison damage**, **−2 AC**, and **cannot regain HP** until next turn; **Success** = half damage.

### Pill Devouring *(Volatile)*
**Prerequisite:** CL 10+ | **Bonus Action** | **Duration:** 1 minute (no Concentration) | **Cost:** Consume 1 pill or `100 ST` reagent | **Use Limit:** 1/Short Rest
Swallow raw unrefined potency: gain **`6d8` Temporary HP**, **`+2` to Alchemy Save DCs**, **`+15 feet` Speed**, and add **`+2d6`** damage to your *Field Formulae* for 1 minute (gain 1 Pill Impurity when it ends).

### Pill Spirit Creation, Advanced Pill Forging & Core Recipes *(Realm Evolution)*
**Prerequisite:** CL 10+
- **Advanced Pill Forging:** You may craft **Rare and Very Rare** recipes; once per recipe attempt, spend **5 CP** to reroll a failed Rare/Very Rare Alchemy Check.
- **Formula Intensification *(Cauldron, +2 CP on Field Formula)*:** Add one enhancement: step up damage dice (`d8 -> d10`), add `+30 ft` range, widen an area by `+5 ft`, shift `10 ft` without Opportunity Attacks after casting, or push one affected target `10 ft` on a fail/hit.
- **Pill Spirit Creation:** Spend `+6 CP` refining a Rare+ pill (DC `20 + tier`). Awaken a spirit (AC 15, HP `4 × CL`, Fly 30 ft) that Helps at the furnace and senses poison within 30 ft. Within 60 ft it delivers a healing dose as your Bonus Action.
- **Seven-Flavor Furnace:** Choose any 3 damage types (*Acid, Cold, Fire, Lightning, Necrotic, Poison, Radiant, Thunder*) after each Long Rest and freely swap your Alchemy damage types to them.
- **Purification Formula *(Rare, `50 GT` ingredients, 5 CP refinement, Action)*:** Remove one major poison, one disease, `1d4` Pill Impurities, or one alchemical side effect—or grant Advantage on the next save vs curse, possession, Heart Demon, or spiritual injury before a Long Rest.
- **Eternal Pill Formula *(Very Rare, repeatable)*:** Learn one Enhancement pill (counts toward Saturation): *Longevity Pill* (slows aging), *Vitality Pill* (`+5 max HP`), *Meridian Pill* (`+2 max CP`), *Resistance Pill* (chosen elemental Resistance), or *Ability-Refining Pill* (`+1` ability score within Realm cap).
- **Sect Pill Hall (`500 GT`, 30 days):** Halves Common/Uncommon craft time, doubles Batch limits, prevents spoilage.

---

## Nascent Soul Realm Talents (CL 15+)

### Living Pill Spirit & Grand Pill Hall *(Craft Engine Apex)*
**Prerequisite:** CL 15+
- **Living Pill Spirit (*Pill Spirit Creation*):** Bind one Very Rare+ Pill Spirit for **7 days**. It still delivers healing doses. At the furnace it Helps on Alchemy Checks within 60 ft, warns of flawed or poisoned pills within 30 ft and may sacrifice itself to turn a failed Alchemy Check into a success.
- **Grand Pill Hall (*Sect Pill Hall*, `5,000 GT`, 1 year):** Establish a regional immortal alchemy hall supporting army supply, epidemic relief, bulk Common–Rare production, apprentice training, and safe storage for a Heavenly Material.

### Cauldron-Sovereign Furnace *(Craft & Support Apex — Grounded Master)*
**Prerequisite:** CL 15+ | **Bonus Action** | **Duration:** 1 minute (no Concentration) | **Cost:** 10 CP | **Use Limit:** Once per Long Rest
Open your dantian as a living sovereign pill furnace (grounded in swirling herbal fire and jade vapor—no flight):
- **Immunity to Poison, Acid, Disease, and Poisoned**; **Resistance to Fire and Necrotic damage**; **`+2 AC`** from orbiting bronze-and-jade cauldron rings.
- **Field Formulae** cost **0 Reagent Stock**, deal **`5d10 + key mod`** damage/Temp HP, and can be hurled once per turn as a **Bonus Action** (with one free *Formula Intensification* option).
- **Instant Dosage:** Whenever you or an ally within 30 feet consumes a pill or receives *Medicinal Smoke*, also end one condition (*Blinded, Deafened, Frightened, Paralyzed, Poisoned,* or *Restrained*) and grant **`PB` CP recovery** (once per ally per activation).

### World Within the Furnace *(Sovereign Furnace)*
**Prerequisite:** CL 15+ | **Action** | **Range:** 120 ft | **Area:** 40-ft-radius sphere | **Duration:** Concentration, up to 1 minute | **Cost:** 8 CP
Trap the battlefield inside a living refinement chamber:
- **Allies** regain **`3d8` HP** at the start of their turns and gain Advantage on all saving throws.
- **Enemies** make a Constitution save on entry or turn start: **Fail** = **`8d8` Fire, Acid, or Poison damage** (ignores Resistance), **Poisoned**, and one furnace choke chosen when you manifest the chamber until the start of its next turn—**Burn Away Dross** (cannot regain HP), **Numb the Meridians** (cannot take Reactions), or **Clog the Breath** (cannot speak above a whisper or supply Verbal components); **Success** = half damage.

### Heaven-Defying & Resurrection Pills *(Legendary Recipes)*
**Prerequisite:** CL 15+
- **Heaven-Defying Pill (Legendary, DC 28, 30 days, 1/year):** Craft legendary permanent-boon pills (Body Rebuilding, Meridian Rebirth, Tribulation Shield, or Great Breakthrough Pill granting `+5` + Advantage on a Realm breakthrough). Select one legendary formula each time you learn this talent: **Ability Formula** (permanently raise one ability score by **+2**, up to the campaign Realm cap; 1/lifetime per consumer), **Heavenly Purification Formula** (purge one major curse, severe poison, spiritual injury, alchemical corruption, or Pill Impurity crisis; Secret, divine, or artifact afflictions may require an opposed check), or **Heavenly Resistance Formula** (grant one daily use of **Legendary Resistance** per Long Rest; 1/lifetime per consumer).
- **Resurrection Pill (Legendary, DC 30, 30 days, 1/lifetime):** Restore a dead creature whose soul is willing and reachable to full life with no Exhaustion.
- **Nine-Revolution Refinement:** Roll Rare+ Alchemy Checks with Disadvantage for `×2` output & guaranteed Super-Refined quality (`+10` margin).

---

## Secret Alchemy Inheritance (CL 17+)

### Realm Ascension Pill *(Immortal Craft Miracle)*
**Prerequisite:** CL 17+, *Heaven-Defying Pill*, lost scripture | **DC 32** | **1 Year** | **Cost:** 0 CP *(refinement)* | **Use Limit:** Once per lifetime (alchemist & consumer)
Condense an entire Realm crossing into a single glowing elixir:
- **Breakthrough Miracle:** Allows the consumer to attempt their next Realm breakthrough immediately with **Advantage + `+10` + `1d10` Mythic Enlightenment Die** (still faces Heavenly Tribulation).
- **Uncork the Immortal Cauldron *(Combat Miracle, Action, 12 CP, 1/week)*:** Shatter a miniature Ascension Essence in mid-air (60-ft radius). Every willing ally inside immediately regains **`10d10 + key mod` HP**, recovers **`10 CP`**, and sheds **all** curses, poisons, diseases, and conditions (including up to 2 levels of Exhaustion); every enemy inside makes a Constitution save or has **all active non-Secret buffs stripped** and suffers **`8d10` Acid/Fire backlash** (plus `4d10` per stripped buff, max `16d10`, half on success).

---

## Void Realm Talents (CL 21+)

### Catch the Bitter Fraction *(Void Realm, CL 21+)*
**Reaction** | **Trigger:** you or an ally within 60 feet takes Acid or Poison damage | **Cost:** 5 CP
Reduce the damage by `10d10` and collect 1 dose of Bitter Dregs, up to your PB. You may immediately spend that dose to throw *Corrosive Dregs* at the source within 120 feet. The target has Disadvantage on its save.

---

## Heavenly Emperor Realm Talents (CL 31+)

### Three Mouths of the Furnace *(Heavenly Emperor Realm, CL 31+)*
**Bonus Action** | **Range:** 90 ft | **Cost:** 10 CP | **Duration:** 1 minute
Seat a Pill Spirit on each of up to three willing allies as a mark. At the start of its turn each bearer may receive *Medicinal Smoke* for free or swallow the spirit, ending its mark to regain `12d10` HP and 8 CP.

---

## Optional Cultivation Variants *(Choose at Most One)*

- **Field Alchemist:** Trade high-tier Rare+ pill crafting (until unlocked by story) for **Furnace Vent**, **Choking Smoke Pellet**, and **`+2 × PB`** max Reagent Stock.
- **Pill Hall Traditionalist:** Trade combat Action *Field Formulae* for **Batch Refinement** (or *Rapid Refinement* below CL 5) and **`+2`** to all workshop Alchemy Checks.
- **Poison Furnace:** Medicinal pills cost `+25%`, but gain **Poison Pill** (or *Corrosive Distillate* below CL 5) free and **ignore Poison Resistance** on Alchemy talents.

---

## Path Synergies

- **Qi Cultivation — Qi Flame Refinement:** Refine without an external fire using Qi flame; spend CP to substitute up to `25 ST × PB` of ordinary Common/Uncommon ingredients per craft.
- **Spirit Awakening — Spiritual Herb Sense:** Use **Wisdom** as your Alchemy Key Ability. Automatically sense pills, poisons, spirit herbs, and alchemical residue within **120 feet**.
- **Body Refining — Body as Cauldron:** Use **your Body Refining key ability and Stamina** (unlocked via the *Body as Cauldron* Insight). Refine Common/Uncommon recipes internally with no cauldron, fire *Field Formulae* through breath/blood/sweat, and swallow your own medicinal pills as a **Bonus Action**.

---

## Cultivation Insights

- **Body as Cauldron** *(Body Refining, CL 4+, CON 15+):* Unlock Way of Alchemy using your Body Refining key ability and Stamina and gain the *Body as Cauldron* synergy.
- **Alchemical Prodigy** *(Alchemy, CL 4+):* 1/Long Rest, produce **2 pills** for one successful Common/Uncommon craft (Rare at CL 10+; supply ingredients for both).
- **Alchemical Constitution** *(Alchemy or Body Refining, CL 8+):* Advantage vs Poison and furnace backlash; 1/Long Rest take an extra Cultivation/Enhancement pill with no Saturation save (still +1 Impurity).
- **Medicine Saint** *(Alchemy, CL 12+):* Administer any medicinal pill as a **Bonus Action**, adding your Alchemy Key Mod to its healing and granting Advantage on the target's next Con save.
- **Furnace-Tyrant's Stomach** *(Alchemy, CL 12+):* Resistance to Poison damage, Advantage vs Poisoned, and reduce self-inflicted Alchemy Poison damage by **PB**.

---

## Mythic Realms

- **Mark:** `Damage Types:` Acid, Cold, Fire, Force, Lightning, or Poison | `Effect:` refining vapor (loses 1 non-Mythic Damage Resistance or Poisoned until the start of your next turn).
- **Void Realm (CL 21–25) — Dao Body:** `Damage:` `26d10` Acid, Cold, Fire, Force, Lightning, or Poison (once per turn hit floor; attacks and Aspect techniques carry these types) | `Movement:` glide 30 ft on alchemical mist while ignoring all hazardous clouds, poisons, and corrosive terrain | `Aura:` 30-ft furnace-mist aura neutralizes hostile toxins for allies and coats enemies in volatile residue (Disadvantage on Constitution saves).
- **Dao Lord Realm (CL 26–30) — Dao Territory:** `Domain:` *Court of the Three-Legged Cauldron* | `Radius:` 120 ft (permanent, no Concentration, 0 cost) | `Damage:` `15d10` Acid, Cold, Fire, Force, Lightning, or Poison | `Effect:` allies recover `4 × PB` HP and shed Poisoned/Diseased at turn start; enemies three or more levels below you entering or starting inside make a Constitution save or take `15d10` Acid, Cold, Fire, Force, Lightning, or Poison damage and suffer Disadvantage on saving throws against Acid, Cold, Fire, Force, Lightning, and Poison until the start of your next turn (half damage on a success).
- **Heavenly Emperor Realm (CL 31–35) — Decree:** `Principle:` Impurity and potential can be separated by refinement. | `Trigger:` When an enemy inside your Dao Territory drinks a potion, regains HP, or activates a buff without passing a Constitution save | `Punishment:` the healing or buff is refined into backlash—dealing `34d10` Acid, Cold, Fire, Force, Lightning, or Poison damage and stripping 1 active non-Mythic buff.
- **Primordial Realm (CL 36–39) — Origin:** `Immunity & Pierce:` Immunity to Acid, Cold, Fire, Force, Lightning, and Poison; your attacks, Territory, and Decrees dealing these types ignore Resistance and treat Immunity as Resistance | `Unbound Inheritance:` *Realm Ascension Pill* keeps its once-per-lifetime refinement; its *Uncork the Immortal Cauldron* loses its weekly limit, heals every willing ally in your Dao Territory for `10d10 + key mod` HP plus `10 CP` recovery, and scales its hostile Acid, Cold, Fire, Force, Lightning, or Poison backlash floor to `38d10`.
- **Transcendence (CL 40) — Dao World:** `Pocket World:` a luminous cauldron-sanctuary of herb terraced mountains, medicinal springs, and pure refining mist where impurities dissolve on contact | `World Law:` Every ally starting its turn inside cleanses one Poison, Disease, or Curse and regains `5 × PB` HP, while hostile potions, elixirs, and consumable buffs turn inert unless the user passes a Constitution save; your Decree also applies with no saving throw (ignoring cover and lower-Realm immunities) and deals `44d10` Acid, Cold, Fire, Force, Lightning, or Poison damage.
