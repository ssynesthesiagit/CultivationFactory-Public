# Chapter 11: Combat & Cultivation Actions

Combat in Tianxia runs on the **2024 D&D 5e (5.5e)** turn structure—Initiative, Movement, Action, Bonus Action, Reaction, attack rolls, saving throws, and standard conditions *(defined in Book 2, `00_how_aspects_work.md`, under **Shared Combat Conditions & Terrain Hazards**)*—upgraded for high-power martial arts, 3D battlefields, and Realm-scaled Concentration.

---

## Action Economy

On each round you have:
- **Movement** up to your Speed (splitting before and after actions freely).
- **1 Action** (Attack, Cultivation Technique, Dash, Disengage, Dodge, Help, Hide, Influence, Ready, Search, Study, Utilize).
- **1 Bonus Action** (if a feature or technique gives you one).
- **1 Reaction** per round (resets at the start of your turn).
- **1 Free Object Interaction** on your turn (for drawing, stowing, or handling gear on your person). Picking up a dropped or unattended weapon or item off the ground in combat—such as after being **Disarmed**—costs a **Bonus Action**.

### Initiative & Ties
At the start of combat, each combatant rolls `1d20 + Initiative bonus` (rolling with Advantage only when an explicit feature or encounter condition grants it). When two or more combatants tie on total Initiative, break ties in descending order:
1. Higher **Initiative bonus**.
2. Higher **Dexterity score**.
3. If still tied, the GM decides (or, in digital play, ascending combatant ID order).

### Dodge
Taking the **Dodge** action focuses your guard until the start of your next turn. While dodging, attack rolls against you have **Disadvantage** if you can see the attacker, and you have **Advantage** on Dexterity saving throws. Dodge does not alter your AC, and its benefit ends early if you become **Incapacitated** or your Speed drops to **0**.

### Reactions & Clean Triggers
A Reaction fires only when its exact printed trigger occurs (such as taking a named damage type, failing a named save, or holding a required resource).
- Unless a rule says otherwise, you cannot use a Reaction on your own turn.
- **Follow-up Reactions:** When a talent explicitly triggers off your own Reaction (such as Force's *Returning Impact* triggering off *Counterpressure*), it rides that same Reaction once per round without costing a second Reaction—you still pay its CP cost, and only one follow-up can answer a single trigger.

---

## Realm-Scaled Multi-Concentration

Higher-Realm cultivators can weave multiple ongoing techniques at the same time. Your **Concentration Limit** depends on your **Overall CL / Realm**:

| Realm | Overall CL | Max Simultaneous Concentrations |
|---|---:|---:|
| **Mortal Realm** | 1–4 | **1** |
| **Foundation Realm** | 5–9 | **2** |
| **Core Formation Realm** | 10–14 | **3** |
| **Nascent Soul Realm** | 15–19 | **4** |
| **Immortal Realm** | 20 | **5** |
| **Mythic Realms** | 21–40 | **6–10** *(+1 per Mythic Realm)* |

### How Multi-Concentration Works
1. **Starting above your limit:** If you start a new Concentration technique while already at your limit, your **oldest** active Concentration technique ends immediately.
2. **Multiple copies of the same technique:** You may concentrate on more than one copy of the same technique at once (for example, two separate *Ashfall* zones in different areas). Each copy tracks its own zone, targets, and duration independently. However, **identical buffs on the same creature never stack**—the newer copy supersedes the older one on that creature.
3. **Taking damage (Concentration save):** When you take damage, make **one** Constitution saving throw (`DC = 10` or half the damage taken, whichever is higher).
   - **Success:** You keep all active Concentration techniques.
   - **Failure:** Only your **most recently started** Concentration technique ends. Your older held Concentration techniques stay active.
4. **Incapacitated or Dead:** Becoming Incapacitated or dying immediately ends **all** of your Concentration techniques.
5. **Voluntary release:** You can end any one of your Concentration techniques at any time (no action required).

> **Optional High-Power Table Rule (Unlimited Concentration):** Campaigns using unlimited continuation mode remove the Realm ceiling entirely—you may hold any number of Concentration techniques (duplicate buffs still don't stack, and a failed Concentration save still drops only the newest technique).

---

## Areas, Targeting & Friendly Fire

### Harmful Martial Areas Hit Enemies Only
Harmful area effects from **Martial** and **Hybrid Martial** Aspects (and martial Subpaths) affect **enemies only** by default—even when an ability sweeps an area around you.
- **Helpful effects** still affect you and allies as written.
- **Explicit collateral exceptions** still affect everyone when the physical effect obviously shakes or blankets everyone (such as an earthquake stomp or a sphere-wide silence field).
- **Power / Elemental Aspects** (such as Way of Fire or Way of Destruction) affect all creatures in the area unless the technique specifies hostile creatures or lets you designate allies.

### Combining Effects & Temporary HP
- Identically named bonuses, penalties, and conditions from the same source do not stack; apply the strongest effect and refresh the duration.
- Temporary Hit Points do not stack; if you gain a new pool of Temporary HP, keep the higher amount.
- When Gap of Cultivation, Resistance, damage reduction, and Temporary HP all apply to incoming damage, apply them in this order:
  1. **Gap of Cultivation** (when a creature deals damage to a creature of a lower realm; see *Attacks, Saves, Damage & Special Actions*).
  2. Immunity, Resistance, or Vulnerability.
  3. Flat prevention and reduction, reactions included (such as Stamina Guard or Ash Ward), unless a feature says "before Resistance".
  4. Temporary Hit Points.
  5. Hit Points.

---

## 3D Battlefields: Flight, Altitude, Roofs, Climbing & Falling

Tianxia combat uses **3D grid geometry** measured in 5-foot steps:
- **Distance:** Reach, range, auras, and radius areas use **3D Chebyshev distance** (a diagonal or upward 5-foot step counts as 5 feet). Cones and lines stay directional with length measured on the grid.
- **Volumes:** Radius-backed zones (spheres and cylinders) extend vertically into 3D space. Painted ground terrain stays on its surface plane.

### Flight & Altitude
- Flying and walking share your movement pool for the turn (including Dash and dragging).
- Flight ignores ground difficult terrain, but still respects 3D volumetric hazards (such as a sphere of Ashfall or a Sandstorm cylinder).
- If a flying creature without **Hover** has its Speed reduced to 0, is knocked **Prone**, or becomes **Incapacitated**, it immediately falls.

### Roofs, High Jumps & Climbing
- **Roofs & Platforms:** Solid roofs block movement, sight, and line of effect from both sides. Open skylights and trapdoors let movement and effects through; closed skylights allow sight while still blocking physical movement and effects.
- **High Jump:** A running high jump (after moving at least 10 feet straight immediately before leaving the ground) clears `3 + STR modifier` feet (halved for a standing jump), rounded down to whole 5-foot altitude steps.
- **Climbing:** Climbing costs **1 extra foot of movement per foot** climbed unless you have a Climb Speed. Ordinary walls require no check; slippery or handhold-poor walls require a **DC 15 Strength (Athletics)** check (a failed attempt spends the movement without advancing). Becoming Prone, Incapacitated, or letting go ends a wall grip and starts a fall.

### Falling & Deliberate Drops
- Without ground, roof, climb grip, flight, hover, or suspension, you fall at the end of the movement or effect that removed your support.
- **Deliberate Jump Down:** You may deliberately step off an edge or end flight to drop. There is **no free safe 10-foot drop**—a 10-foot fall deals normal falling damage unless a feature reduces or prevents it.
- **Falling Damage:** `1d6` Bludgeoning damage per complete 10 feet fallen (maximum `20d6`). Taking any falling damage knocks you **Prone**.
- If you fall onto an occupied square, you land in the nearest unoccupied legal space without dealing collision damage unless an ability specifically says otherwise.

---

## Attacks, Saves, Damage & Special Actions

- **Cultivation Attacks:** Roll `d20 + PB + Path Key Ability Modifier` against target AC. On a hit, **all 0-CP Aspect base attacks deal their listed dice + Path Key Ability Modifier**.
- **Cultivation Saves:** Target rolls `d20 + save modifier` against `8 + PB + Path Key Ability Modifier`.
- **Gap of Cultivation:** When a creature deals damage to a creature of a lower realm, that damage is doubled. Each further realm between them adds the damage once more: two realms make it three times, three realms four times, and so on. Multiply after the dice are rolled (a critical hit's dice included) and before reductions, Resistance or Vulnerability, and Temporary Hit Points. Damage that no creature deals, such as a fall or a natural hazard, is not multiplied. A creature without a cultivation level counts by its Challenge Rating instead (at least 1).
- **Countering Techniques:** You can counter or dispel another cultivator's technique only when a feature explicitly grants a counter/dispel procedure. When Source CL matters, compare the counter's Source CL against the target effect's Source CL.
- **Forged Techniques in Combat:** A Forged Technique uses one of the ten standard Base Forms below, delivering its Primary Aspect Effect (dice and save) plus any Secondary Aspect Effects (their conditions and their damage) and Augments:

| Base Form | Action / Delivery | Default Area / Range |
|---|---|---|
| **Strike** | Weapon attack | Weapon reach/range; Primary Effect on hit |
| **Projection** | Ranged Cultivation Attack | 60 ft; Primary Effect on hit |
| **Burst** | Area save (enemies) | 15-ft radius sphere, 60 ft range |
| **Cone** | Area save (enemies) | 15-ft cone from self |
| **Line** | Area save (enemies) | 30-ft line from self |
| **Ward** | Defensive buff | Self or ally within 30 ft; Temp HP = PB + Resistance to technique's damage types until start of your next turn |
| **Aura** | Moving zone (Conc, 1 min) | 10-ft radius around self; hostile entry/start-of-turn save |
| **Zone** | Placed zone (Conc, 1 min) | 20-ft radius, 60 ft range; hostile entry/start-of-turn save |
| **Movement** | Reposition | Move 30 ft without provoking Opportunity Attacks |
| **Counter** | Reaction | Triggered counter defined when forged |

- **Nonlethal Defeat & Mercy:** Any melee attack or explicitly nonlethal technique can knock a creature to 0 HP unconscious rather than killing it. Sparing, humiliating, or accepting surrender directly impacts Face, Karma, and Sect law.
- **Summons & Companions:** Unless a summon says it acts freely, it acts immediately after your turn. A single **Bonus Action** commands all active summons of that group within command range to take an action from their stat block; uncommanded summons take the **Dodge** action.

---

## Flanking

When you and at least one ally surround an enemy on opposite sides, your coordinated pressure opens its guard:

- **When a Creature Is Flanked:** You and an ally flank an enemy when all of the following are true:
  1. Both you and that ally are **creatures**, are not **Incapacitated**, and can **see** the enemy.
  2. The enemy is within both your and that ally's **melee reach**, measured on the 3D grid, without sharing the enemy's space. For flanking, a creature's melee reach is the reach of its wielded melee weapon (including any Reach property)—or its unarmed strike reach (5 feet by default) if it is not wielding a melee weapon—plus any reach increase currently on it that also applies outside its own turn. A reach increase that lasts only during the creature's own turn or applies only to a single attack does not count for flanking. A creature in line on the far side whose melee reach does not reach the enemy does not flank.
  3. You and that ally are on **opposite sides or opposite corners** of the enemy's space: ignoring elevation once both of you can reach the enemy, a straight line drawn on the horizontal grid between the centers of your spaces passes through the interior of the enemy's space, entering and leaving at least one continuous stretch through boundary sides facing opposite directions (north and south, or east and west). Passing exactly through a corner counts as crossing every boundary side of the enemy's space that meets at that corner; a line that only touches a corner or edge without entering the interior does not flank. In 3D combat, a space directly above the enemy's space and a space directly below it also flank each other, and a space directly above or below the enemy's space never flanks with a space beside it.
- **Creatures Larger Than One Space:** If the enemy, you, or your ally occupies more than one 5-foot square, test by choosing any one 5-foot square of your space from which the enemy is within your melee reach and any one 5-foot square of your ally's space from which the enemy is within its melee reach. If at least one such pair satisfies condition 3 (using the horizontal centers of those two squares, or one square directly above and the other directly below the enemy's space), the enemy is flanked.
- **Benefit:** While flanking an enemy, you have **Advantage** on **melee attack rolls** (weapon, unarmed, or melee Cultivation Attacks) against it. Flanking is free—it requires no action, costs no CP or Stamina, and has no per-turn or per-rest limit.
- **Who Cannot Provide Flanking:** Only creatures can flank or provide flanking. Objects, non-creature constructs, Cultivation Assets, echoes, nodes, and visual illusions do not provide flanking unless a feature expressly states otherwise. A creature that is **Incapacitated** or **cannot see** the enemy cannot provide flanking or gain Advantage from flanking.
- **Exceptions:** Features that prevent flanking (such as "cannot be flanked"), relax positioning (such as flanking from any angle), or allow non-creatures to provide flanking (such as clones that expressly provide flanking) override the relevant part of this rule.
