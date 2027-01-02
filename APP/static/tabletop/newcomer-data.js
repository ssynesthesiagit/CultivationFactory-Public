// Generated from Bible-sourced rules by tools/newcomer_text_data.py.
export const PATH_POOLS = {"qi": "Qi", "stamina": "Stamina", "resonance": "Resonance", "chakra": "Chakra Points", "nectar": "Nectar"};
export const RESOURCE_RULES = {};
Object.assign(RESOURCE_RULES, {
  "Affliction Adaptation": [
    {
      "source": "tianxia.subpath.body.heaven_answering_adaptive_body.feature.meridians_remember_affliction",
      "name": "Meridians Remember Affliction",
      "text": "CL6 - Meridians Remember Affliction\nOnce per round after failing a save and becoming Blinded, Charmed, Frightened, Paralyzed, Poisoned, Restrained, or Stunned, record it as your Affliction Adaptation until scene end. Maintain one.\nWhile affected by the adapted condition:\n- Add Proficiency Bonus to saves made to end it.\n- If no save is normally allowed during your turn, spend 2 Stamina at the end of your turn to repeat the original save against the original DC, once per round."
    },
    {
      "source": "tianxia.subpath.body.heaven_answering_adaptive_body.feature.perfect_counter_evolution",
      "name": "Perfect Counter-Evolution",
      "text": "CL18 - Perfect Counter-Evolution\nReaction\nTrigger: You take a valid unadapted damage type or fail a save imposing an eligible condition.\nCost: 2 Stamina\nLimit: Once per round\n- Damage Response: Gain the Adaptation before damage is finalized and apply its benefits to the triggering packet.\n- Affliction Response: Gain the Affliction Adaptation and reroll the failed save, using the new result.\nReturn the Lesson deals 4d8 Force instead of 2d8.\nYou still cannot adapt to Void, untyped damage, maximum-Hit-Point loss, aging, Realm Suppression, CL reduction, permanent identity rewriting, or an effect explicitly barring adaptation."
    }
  ],
  "Air Root": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Air Root",
      "text": "- Name: Air Root\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Air Root when you roll Initiative, use your seated Wheel’s Move (Still the Mind), succeed on a Wisdom or Charisma save or hit a hostile creature while within 10 feet of an ally. Refresh a root you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Keep the Name\n - Evict the Guest\n - Root Stroke"
    }
  ],
  "Amber Drop": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Amber Drop",
      "text": "- Name: Amber Drop\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Slip the Net or Tiger's Mark), deal Piercing damage to a hostile creature or leave one below full Hit Points with an attack.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of combat\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Match the Pulse\n - Second Sting"
    }
  ],
  "Ancestral Resonance": [
    {
      "source": "tianxia.subpath.qi.bloodline_cultivator.feature.blood_recognizes_blood",
      "name": "Blood Recognizes Blood",
      "text": "CL23 — Blood Recognizes Blood\nWhen you spend Ancestral Resonance on your Bloodline Art, you may give one willing ally within 60 feet your Foundational Lineage Gift until the start of your next turn. If that ally meets your lineage’s Resonance Trigger during that time, you gain 1 additional Ancestral Resonance once that round."
    },
    {
      "source": "tianxia.subpath.qi.bloodline_cultivator.feature.the_ancestor_has_many_heirs",
      "name": "The Ancestor Has Many Heirs",
      "text": "CL33 — The Ancestor Has Many Heirs\nDuring True Ancestor Manifestation, each willing ally inside your Ancestral Aura gains your Foundational Lineage Gift. Once per round one such ally may spend 2 of your Ancestral Resonance with your consent to use your Bloodline Art from its own space. It supplies the action or Reaction and uses your modifiers, affinity and save DC. You gain Core-Fusion Response."
    }
  ],
  "Answering Tug": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Answering Tug",
      "text": "- Name: Answering Tug\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature with a technique of this Foundation, or a hostile creature damages you or an ally within 30 feet of you.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - My Hands\n - Your Watch\n - Take My Place"
    }
  ],
  "Anvil Fracture": [
    {
      "source": "tianxia.subpath.qi.heaven_anvil_maul_cultivator.feature.earthshaking_blow",
      "name": "Earthshaking Blow",
      "text": "CL6 — Earthshaking Blow\nAction\nOrigin: You, your wielded maul, or your Maul Domain Armament touching a solid surface\nArea: 15-foot-radius, 10-foot-high cylinder\nCost: 3 Qi\nSaving Throw: Dexterity\nStrike the ground, wall, platform, or another connected solid surface.\nFailed Save:\n- 5d8 Bludgeoning or Force damage.\n- Knocked Prone.\n- Pushed 10 feet away from the origin.\nSuccessful Save:\n- Half damage.\n- Remains standing.\n- Pushed 5 feet.\nDamage becomes:\n- 7d8 at CL11.\n- 9d8 at CL17.\nBroken Ground\nThe area becomes difficult terrain until repaired.\nIf the surface can be physically damaged, create one of the following:\n- A crater up to 5 feet deep.\n- A field of broken stone.\n- A split platform.\n- A fractured wall section.\n- A buckled metal surface.\nEarthshaking Blow deals double damage to:\n- Objects.\n- Vehicles.\n- Structures.\n- Temporary barriers.\n- Formation Anchors.\n- Cultivation Assets.\nIt treats ordinary Damage Threshold as 0.\nShock Through the Guard\nA creature using a physical shield, projected shield, armor shell, or defensive stance has Disadvantage on its first saving throw against each Earthshaking Blow activation.\nA creature immune to being knocked Prone remains immune to that condition but takes the damage and forced movement normally.\nHammer the Opening\nAfter a creature fails its saving throw, spend 1 Qi to apply one Anvil Fracture.\nA creature can receive one Fracture from each activation."
    },
    {
      "source": "tianxia.subpath.qi.heaven_anvil_maul_cultivator.feature.hundred_hammer_meteor_foundry",
      "name": "Hundred-Hammer Meteor Foundry",
      "text": "CL14 — Hundred-Hammer Meteor Foundry\nYou turn a heavy weapon into a mobile siege battery.\nMeteor Hammerfall\nAction\nRange: 90 feet\nCost: 5 Qi\nSaving Throw: Dexterity\nChoose a number of impact points up to your Proficiency Bonus.\nEach point creates a 10-foot-radius, 20-foot-high cylinder.\nThe cylinders may overlap, but a creature is affected by one cylinder per activation.\nFailed Save:\n- 6d8 Bludgeoning or Force damage.\n- Knocked Prone.\n- Apply one Anvil Fracture.\nSuccessful Save:\n- Half damage.\n- Remains standing.\n- Apply no Fracture.\nA target at the exact center of a cylinder subtracts 1d4 from its saving throw.\nEach impact point:\n- Creates difficult terrain until repaired.\n- Deals double damage to objects, structures, vehicles, Formation Anchors, and Cultivation Assets.\n- Treats ordinary Damage Threshold as 0.\nMeteor Hammerfall may originate from a floating Maul Domain Armament.\nImpact Orbit\nYour Maul Domain Armament gains a specialized Impact Orbit mode.\nWhile in Impact Orbit:\n- Its control range becomes 90 feet.\n- Its movement becomes 40 feet.\n- It may Hover regardless of physical weight.\n- It cannot make an ordinary Domain Armament Attack.\n- It may serve as the origin of Earthshaking Blow and Meteor Hammerfall.\n- It counts as touching the nearest solid surface within 10 feet for Earthshaking Blow.\nSwitching into or out of Impact Orbit requires no action once during each of your turns.\nA real bound maul remains the actual item and can be physically targeted, restrained, trapped, or suppressed.\nFalling Anvil Interception\nReaction\nTrigger: A creature you can perceive within 60 feet moves willingly, teleports, or is forcibly moved at least 10 feet.\nCost: 2 Qi\nLimit: Once per round\nMove your Maul Domain Armament up to 30 feet and make one Domain Armament Attack against the triggering creature if it is within reach of the final position.\nOn a hit:\n- Deal normal Domain Armament damage.\n- Reduce the remaining triggering movement by 15 feet.\n- The movement ends completely if reduced to 0.\nFalling Anvil Interception cannot trigger itself or another additional attack."
    }
  ],
  "Ash Charge": [
    {
      "source": "insight.cremation-furnace-core",
      "name": "Cremation-Furnace Core",
      "text": "Cremation-Furnace Core\nRequires: Cinder Heart Cultivator or Way of Fire / Way of Ash access, CL8+ · Ability Bonus (+1): Constitution, Intelligence, Charisma\nAbility Increase (Level Selection): Increase your Constitution, Intelligence, or Charisma score by 1, to the maximum allowed by your current Realm.\nWhen a qualifying creature is reduced to 0 Hit Points within 30 feet after taking Fire, Radiant, or Ash-tagged damage from you during the current turn, gain 1 Ash Charge.\n- Maximum Ash Charges: Your Proficiency Bonus.\n- A creature yields one Ash Charge until its body, spirit, or cultivation is genuinely restored.\n- Ash Charges disappear after a Full Cultivation Session unless incorporated into another printed procedure.\nSpend 1 Ash Charge when activating a Qi-powered feature to choose one:\n- Add 1d8 Fire or Necrotic damage to one roll.\n- Reduce its Qi cost by 1, minimum 1.\n- Gain Temporary Hit Points equal to 2 × your Proficiency Bonus.\n- Move 10 feet without provoking Opportunity Attacks.\n- Prevent one damaged target from regaining Hit Points until the start of your next turn.\nUsing this Insight leaves visible cremation residue on your Golden Core and victims."
    },
    {
      "source": "tianxia.subpath.qi.cremation_cinder_heart.feature.ash_sentence",
      "name": "Ash Sentence",
      "text": "CL6 — Ash Sentence\nTrigger: Your Cremation Fire damages a creature.\nCost: 2 Qi\nLimit: Once per turn\nSaving Throw: Constitution\nMark the target with an Ash Sentence for 1 minute.\nFailed Save\nThe target is Cremation-Sealed.\nWhile Cremation-Sealed:\n- Healing it receives is reduced by your Proficiency Bonus.\n- It cannot gain Temporary Hit Points.\n- When it spends Cultivation Points, it takes Cremation Fire damage equal to the number spent.\n- It repeats the Constitution saving throw at the end of each turn, ending the Sentence on a success.\nSuccessful Save\nUntil the start of your next turn:\n- Healing it receives is reduced by your Proficiency Bonus.\n- It cannot gain Temporary Hit Points.\nA creature can bear one Ash Sentence from you. Reapplying it refreshes the duration.\nFuneral Flame\nWhen a creature bearing your Ash Sentence is reduced to 0 Hit Points:\n- Gain one Ash Charge, subject to your normal limit.\n- Its body and spirit trace begin to cremate.\n- Until the end of your next turn, an effect attempting to heal it from 0 Hit Points, revive it, capture its soul, possess its body, or convert it into an undead or asset must succeed on a Cultivation Check against your Cultivation Save DC.\nOn failure, the attempt is wasted only if its cost is ordinary and recoverable. Permanent sacrifices, irreplaceable materials, and story-limited charges are not spent on a failed pre-resolution check unless their Source Rule says otherwise."
    }
  ],
  "Ash Sentence": [
    {
      "source": "tianxia.subpath.qi.cremation_cinder_heart.feature.ash_sentence",
      "name": "Ash Sentence",
      "text": "CL6 — Ash Sentence\nTrigger: Your Cremation Fire damages a creature.\nCost: 2 Qi\nLimit: Once per turn\nSaving Throw: Constitution\nMark the target with an Ash Sentence for 1 minute.\nFailed Save\nThe target is Cremation-Sealed.\nWhile Cremation-Sealed:\n- Healing it receives is reduced by your Proficiency Bonus.\n- It cannot gain Temporary Hit Points.\n- When it spends Cultivation Points, it takes Cremation Fire damage equal to the number spent.\n- It repeats the Constitution saving throw at the end of each turn, ending the Sentence on a success.\nSuccessful Save\nUntil the start of your next turn:\n- Healing it receives is reduced by your Proficiency Bonus.\n- It cannot gain Temporary Hit Points.\nA creature can bear one Ash Sentence from you. Reapplying it refreshes the duration.\nFuneral Flame\nWhen a creature bearing your Ash Sentence is reduced to 0 Hit Points:\n- Gain one Ash Charge, subject to your normal limit.\n- Its body and spirit trace begin to cremate.\n- Until the end of your next turn, an effect attempting to heal it from 0 Hit Points, revive it, capture its soul, possess its body, or convert it into an undead or asset must succeed on a Cultivation Check against your Cultivation Save DC.\nOn failure, the attempt is wasted only if its cost is ordinary and recoverable. Permanent sacrifices, irreplaceable materials, and story-limited charges are not spent on a failed pre-resolution check unless their Source Rule says otherwise."
    }
  ],
  "Banked Frost": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Banked Frost",
      "text": "- Name: Banked Frost\n- Maximum: 1\n- Starting: 0\n- Gain: After you place a mark on a hostile creature or spend CP on a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Numb the Fingers\n - Ice Under Silk\n - Lock the Ford"
    }
  ],
  "Banked Smoke": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Banked Smoke",
      "text": "- Name: Banked Smoke\n- Maximum: 1\n- Starting: 0\n- Gain: After a hostile attack misses you or you hit a hostile creature with a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Down the Wrong Pipe\n - Out the Back"
    }
  ],
  "Bastion Section": [
    {
      "source": "tianxia.subpath.qi.mason_cultivator.feature.raise_the_imperial_bastion",
      "name": "Raise the Imperial Bastion",
      "text": "CL18 — Raise the Imperial Bastion\nAction\nRange: 90 feet\nArea: 40-foot-radius, 40-foot-high cylinder\nDuration: 1 minute\nConcentration: Required\nCost: 8 Qi\nLimit: Once per scene\nRaise up to four Bastion sections as Low Wall, Tall Wall, Ramp, Platform, 10-foot watchtower, or 10-foot bridge section.\nBastion Section\n- AC: 18\n- HP: 6 × CL\n- Damage Threshold: 2 × PB\n- Resistance: All damage except Force, Psychic, Void\n- Immunity: Poison, Psychic\nSections cannot appear through creatures or unsupported in open air.\nChosen allies inside gain Half Cover against ranged attacks when a section lies between them and the attacker, Advantage against Prone and forced movement, ignore rubble/stone/earth/siege difficult terrain, and climb sections without checks.\nMaster Builder’s Command\nAt the start of each turn, choose one:\n- Repair: One section or allied Asset regains 3d8 + key modifier HP.\n- Reconfigure: Move or rotate one section 15 feet while supported and not passing through creatures.\n- Raise New Work: Create one temporary Low Wall Barrier; maintain up to PB, disappearing with the Bastion.\n- Covered Advance: Move one willing ally along or adjacent to structures 15 feet without provoking.\n- Brace the Defender: One adjacent ally gains +2 AC until your next turn.\nFortress Cannot Collapse\nThe first time each Bastion section would be reduced to 0 Hit Points, it remains at 1 instead. Each section benefits once."
    }
  ],
  "Battle Hand": [
    {
      "source": "tianxia.subpath.body.hundred_hand_battle_mandala.feature.seven_spokes_of_the_wheel",
      "name": "Seven Spokes of the Wheel",
      "text": "CL33 — Seven Spokes of the Wheel\nDuring Thousand-Hand Incarnation, each different Weapon Form you hit with on your turn counts as one Battle Hand spent toward Mandala Completion. If you complete the Mandala with four different Forms, you may spend 4 Battle Hands to apply all four completion options. You may give the movement and AC bonus to two different allies within reach."
    },
    {
      "source": "tianxia.subpath.body.hundred_hand_battle_mandala.feature.four_hand_sequence",
      "name": "Four-Hand Sequence",
      "text": "CL3 - Four-Hand Sequence\nOnce per turn when you take the Attack action, spend 1 Battle Hand to choose one:\n- Draw or stow two weapons.\n- Move 5 feet without provoking.\n- Gain +1 AC until your next turn.\n- After one attack misses, add Proficiency Bonus to the attack roll, potentially turning it into a hit.\n- After one attack hits, deal additional damage equal to Proficiency Bonus.\nOnly one Battle Hand can modify the same attack roll."
    }
  ],
  "Beat": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Beat",
      "text": "- Name: Beat\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Slip the Net or Stoke the Coals), hit a hostile creature with a melee attack, or see an ally within 15 feet hit one.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Crossed Petals\n - Barefoot Courage\n\nCL10 - Counter-Resonance\nReaction\nTrigger: You or a creature within 10 feet takes damage from an attack or area effect.\nCost: 2 Stamina and 1 Body Beat\nLimit: Once per round\nReduce damage to one protected creature by 3d8 + your Body Refining key ability modifier.\nIf reduced to 0, each chosen hostile creature within 10 feet of the protected creature makes a Constitution save, taking 2d8 Thunder damage and being pushed 10 feet on a failure, or half damage and no push on a success.\n\nCL3 - Bone-Drum Strike\nYour unarmed strikes may deal Thunder damage.\nTrigger: You hit with an unarmed strike.\nCost: 1 Body Beat\nLimit: Once per turn\nDeal an additional 1d8 Thunder damage, increasing to 2d8 at CL11 and 3d8 at CL17.\nChoose one:\n- No Reactions until the start of the target's next turn.\n- Push 5 feet.\n- Disadvantage on its next Constitution save to maintain Concentration before the start of your next turn.\n- One object, temporary barrier, or Formation Anchor struck takes additional Thunder damage equal to twice your Proficiency Bonus."
    }
  ],
  "Beauty Mark": [
    {
      "source": "tianxia.talent.beauty.social_perception_craft#gentle_smile_method",
      "name": "Gentle Smile Method",
      "text": "Social & Perception Craft\n- Gentle Smile Method: Placing a Beauty Mark outside combat reveals one truth about what the target respects, wants, or fears losing face over."
    },
    {
      "source": "tianxia.talent.beauty.courtly_grace_shared_spotlight_beautiful_warning#beautiful_warning",
      "name": "Beautiful Warning",
      "text": "Courtly Grace, Shared Spotlight & Beautiful Warning\n- Beautiful Warning: Trigger Adorn the Moment freely when rolling Initiative, and place a Beauty Mark on one visible enemy until the end of your next turn."
    }
  ],
  "Binding Seal": [
    {
      "source": "TAL_SPIRIT_COMPANIONS_BINDING_SEAL",
      "name": "Binding Seal",
      "text": "- Binding Seal (Restricted/Forbidden): Coercive containment of a defeated, trapped, or hostile spirit (starts at Bond Strain 1)."
    }
  ],
  "Bite": [
    {
      "source": "tianxia.treasure.immortal.006.a_coat_with_twenty_rats_in_it_immortal#bite",
      "name": "Bite",
      "text": "Bite. As an Action you divide your rats evenly among any enemies in your square. Each makes a Dexterity saving throw against your Technique save DC and takes 1d8 Piercing damage for each rat that bit it, or half on a success."
    },
    {
      "source": "tianxia.treasure.wondrous.493.a_coat_with_twenty_rats_in_it#bite",
      "name": "Bite",
      "text": "Bite. As an Action you divide your rats evenly among any enemies in your square. Each makes a Dexterity saving throw against your Technique save DC and takes 1d4 Piercing damage for each rat that bit it, or half on a success."
    },
    {
      "source": "tianxia.treasure.wondrous.494.a_coat_with_twenty_rats_in_it_imperial#bite",
      "name": "Bite",
      "text": "Bite. As an Action you divide your rats evenly among any enemies in your square. Each makes a Dexterity saving throw against your Technique save DC and takes 1d6 Piercing damage for each rat that bit it, or half on a success."
    }
  ],
  "Bitter Dreg": [],
  "Bitter Heartfire": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Bitter Heartfire",
      "text": "- Name: Bitter Heartfire\n- Maximum: 1\n- Starting: 0\n- Gain: You miss a hostile creature, a hostile creature succeeds on a save against a technique of this Foundation, or you fail a save or check against a hostile creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Bitter Return Strike\n - Refuse the Bitter Lesson\n - Heartfire Surge"
    }
  ],
  "Black Gall": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Black Gall",
      "text": "- Name: Black Gall\n- Maximum: 1\n- Starting: 0\n- Gain: When Bottle the Fever succeeds or a hostile creature damages you, you may gain 1 Black Gall if empty.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next Short or Long Rest\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Bitter Draught\n - Spit Black\n - Clear the Gall"
    }
  ],
  "Black Petal": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Black Petal",
      "text": "- Name: Black Petal\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Stoke the Coals or Slip the Net) or finish your turn in combat without spending Chakra Points.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of the scene\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Bitter Tea\n - Night Pollen"
    }
  ],
  "Black Vein Strain": [
    {
      "source": "tianxia.talent.unmaking.last_inch_control_black_vein_1_turn",
      "name": "Last Inch Control",
      "text": "- Last Inch Control (Black Vein, 1/turn): Con save vs your own Save DC when gaining Black Vein Strain—on success, take PB Ruin self-damage instead of gaining Strain."
    },
    {
      "source": "tianxia.treasure.wondrous.691.pot_of_gold_lacquer#mend",
      "name": "Better Where It Broke",
      "text": "Better Where It Broke. When your weapon takes its third Crack, or your hand its third Black Vein Strain, you paint the seam, without an action: all the Crack or Strain is gone."
    }
  ],
  "Black-Wax Seal": [
    {
      "source": "tianxia.tradition.spirit.candlemaker.feature.feed_the_wick",
      "name": "Feed the Wick",
      "text": "CL23 — Feed the Wick\nAfter Candle Against the Dark resolves, you may consume one Soul-Wick Mark on the hostile source in place of choosing Burn Bright or Take the Soot. Restore half the Soul Candle’s maximum Hit Points and give the protected creature a Black-Wax Seal even if its reroll failed."
    },
    {
      "source": "tianxia.tradition.spirit.candlemaker.feature.candle_against_the_dark",
      "name": "Candle Against the Dark",
      "text": "CL6 — Candle Against the Dark\nYour Soul Candle can catch a spiritual failure before it becomes final.\nReaction\nTrigger: You or an ally within 30 feet of you or your Soul Candle fails an Intelligence, Wisdom, or Charisma saving throw\nCost: 2 Resonance\nThe target rerolls the saving throw and must use the new result.\nIf the effect involves possession, fear, dreams, memory, illusion, identity, a spirit, or a Soul-Wick Mark, the target also gains Temporary Hit Points equal to Wisdom modifier + Proficiency Bonus after the reroll resolves.\nAfter this reaction resolves, choose one:\n- Burn Bright: The Soul Candle takes damage equal to 2 × Proficiency Bonus, ignoring Resistance. The protected creature gains Advantage on the next saving throw it makes against the same named source before the end of its next turn.\n- Take the Soot: You become Resonance Marked by the hostile source until the end of your next turn and suffer one ordinary Spiritual Pressure effect resolved through Take the Soot in this Tradition's Execution Notes. The Soul Candle takes no damage.\nA creature can benefit from Candle Against the Dark only once against the same triggering roll. It cannot be recursively triggered by another reroll of that roll.\nBlack-Wax Seal\nWhen Candle Against the Dark turns a failure into a success, you may spend 1 additional Resonance to place a Black-Wax Seal on the protected creature until the end of its next turn. During that time, ordinary possession, forced soul movement, and removal of the creature’s soul from its body automatically fail. Equal- or higher-authority effects require a Cultivation Check rather than being automatically negated."
    }
  ],
  "Blackblood Pressure": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Blackblood Pressure",
      "text": "- Name: Blackblood Pressure\n- Maximum: 1\n- Starting: 0\n- Gain: A hostile creature damages you and you are conscious and Bloodied after the damage.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Blackblood Guard\n - Blackblood Refusal\n - Blackblood Return"
    }
  ],
  "Blood Thread": [
    {
      "source": "BLOOD_BASE_BLOOD_THREAD",
      "name": "Blood Thread",
      "text": "Blood Thread\nAction\nRange: 60 ft\n- Willing Creature: Automatically apply Blood Thread (1 minute).\n- Unwilling Creature: Make a ranged Cultivation Attack. On a hit, apply Blood Thread (until the start of your next turn) and deal Piercing or Necrotic damage (+1d8 if the target is Bloodied):\n - Mortal (CL 1–4): 1d8 + key mod\n - Foundation (CL 5–9): 2d8 + key mod\n - Core Formation (CL 10–14): 3d8 + key mod\n - Nascent Soul (CL 15–19): 4d8 + key mod"
    }
  ],
  "Blood-Moon Mark": [
    {
      "source": "tianxia.subpath.qi.blood_moon_execution_saber_cultivator.feature.the_wound_signs_again",
      "name": "The Wound Signs Again",
      "text": "CL23 — The Wound Signs Again\nWhen Close the Wound prevents an enemy from regaining HP, restore one spent Blood-Moon Mark to it. Once per round when this makes it Condemned, you may use Moon-Edged Sentence against it as a Reaction if it is within range."
    },
    {
      "source": "tianxia.subpath.qi.blood_moon_execution_saber_cultivator.feature.write_the_first_sentence",
      "name": "Write the First Sentence",
      "text": "CL3 — Write the First Sentence\nApply Blood-Moon Mark\nTrigger: You hit a creature with a saber-family weapon or saber-delivered cultivation technique.\nCost: 1 Qi\nLimit: Once per turn\nApply one Blood-Moon Mark.\nAfter applying the mark, learn:\n- Whether the target is above or below half its Hit Point maximum.\n- Whether it has active regeneration or automatic healing.\n- Whether an active cultivation effect is preventing death or restoring it from 0 Hit Points.\n- Whether its body is ordinary, transformed, projected, possessed, reconstructed, or an external vessel.\nYou do not automatically learn exact Hit Points, hidden abilities, or the precise name of the effect.\nMarked Cut\nOnce per turn when you damage a marked creature with a saber-family weapon or Qi-powered saber technique, deal additional Slashing or Necrotic damage equal to:\nyour Proficiency Bonus + the number of Blood-Moon Marks on it\nRead the Execution Line\nBonus Action\nChoose one creature bearing at least one mark within 120 feet.\nLearn one of the following:\n- Its current Hit Points.\n- Its current Cultivation Points.\n- The location of one active bodily or cultivation weakness.\n- The Source CL of one effect preventing death, healing it automatically, or restoring it from 0 Hit Points.\n- Whether its body can survive decapitation, dismemberment, heart destruction, Core destruction, or soul displacement.\nA concealed higher-authority effect requires a Cultivation Check against its save DC. On failure, you learn that the answer is concealed."
    }
  ],
  "Blue Flash": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Blue Flash",
      "text": "- Name: Blue Flash\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Slip the Net or Tiger's Mark), roll Initiative, leave a hostile creature’s reach on your turn, or have a hostile creature miss you with an attack.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of combat\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Look Here\n - Fold Brown"
    }
  ],
  "Body Beat": [
    {
      "source": "tianxia.subpath.body.heaven_thunder_drum_body.feature.counter_resonance",
      "name": "Counter-Resonance",
      "text": "CL10 - Counter-Resonance\nReaction\nTrigger: You or a creature within 10 feet takes damage from an attack or area effect.\nCost: 2 Stamina and 1 Body Beat\nLimit: Once per round\nReduce damage to one protected creature by 3d8 + your Body Refining key ability modifier.\nIf reduced to 0, each chosen hostile creature within 10 feet of the protected creature makes a Constitution save, taking 2d8 Thunder damage and being pushed 10 feet on a failure, or half damage and no push on a success."
    },
    {
      "source": "tianxia.subpath.body.heaven_thunder_drum_body.feature.heaven_drum_circulation",
      "name": "Heaven-Drum Circulation",
      "text": "CL14 - Heaven-Drum Circulation\nGain Resistance to Thunder and Force damage, Immunity to Deafened, and Tremorsense 30 feet while touching a solid surface.\nMaximum Body Beats becomes Proficiency Bonus + 2.\nOnce per round after spending Stamina on a Body Refining Path or Subpath feature, gain 1 Body Beat after it resolves, still obeying the one-per-round gain limit.\nBone-Drum Strike ignores ordinary hardness and Damage Threshold against temporary barriers, objects, structures, vehicles, and Formation Anchors."
    }
  ],
  "Bond Strain": [
    {
      "source": "TAL_SPIRIT_COMPANIONS_BINDING_SEAL",
      "name": "Binding Seal",
      "text": "- Binding Seal (Restricted/Forbidden): Coercive containment of a defeated, trapped, or hostile spirit (starts at Bond Strain 1)."
    },
    {
      "source": "tianxia.talent.spirit_companions.gentle_offering_method",
      "name": "Gentle Offering Method",
      "text": "- Gentle Offering Method: Giving a genuine Offering during a Short Rest reduces Bond Strain by 1 (-2 once per Long Rest for a deeply meaningful Offering)."
    }
  ],
  "Bone Bell Tone": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Bone Bell Tone",
      "text": "- Name: Bone Bell Tone\n- Maximum: 1\n- Starting: 0\n- Gain: You hit a hostile creature with a technique of this Foundation or succeed on a save against one of the hostile effects listed in Bell-Bone Frame.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Unbowed Guard\n - Bell-Bone Strike\n - Bone Bell Surge"
    }
  ],
  "Breach Mark": [
    {
      "source": "tianxia.subpath.qi.oath_ledger_cultivator.feature.the_beneficiary_collects",
      "name": "The Beneficiary Collects",
      "text": "CL23 — The Beneficiary Collects\nWhen you spend a Breach Mark, the obligation’s beneficiary may receive Honored Performance or Granted Passage alongside the sanction. If the beneficiary bears a Fulfillment Mark for that same obligation, it may instead spend that Mark to make one immediate attack against the breacher with Advantage."
    },
    {
      "source": "tianxia.subpath.qi.oath_ledger_cultivator.feature.invoke_the_clause",
      "name": "Invoke the Clause",
      "text": "CL6 — Invoke the Clause\nWhen you spend a Fulfillment or Breach Mark, choose one additional effect appropriate to the recorded obligation. A creature can be affected by one Invoke the Clause effect per turn.\nFulfillment Effects\nHonored Performance\nThe creature regains 2d8 + your Qi Cultivation key ability modifier Hit Points or gains the same amount as Temporary Hit Points.\nGranted Passage\nMove it up to 15 feet without provoking Opportunity Attacks, including across a boundary the fulfilled term authorizes.\nWitnessed Authority\nIt gains Advantage on its next Charisma, Wisdom, or Cultivation Check made to prove, enforce, explain, or complete the obligation.\nReleased Burden\nEnd one non-Secret Restrained, Charmed, Frightened, or oath-created condition whose Source CL is no higher than yours when fulfillment expressly releases it.\nBreach Effects\nPain of Perjury\nDeal 2d8 Psychic or Force damage, increasing to 3d8 at CL11 and 4d8 at CL17.\nReturn to the Boundary\nPush or pull the creature up to 10 feet toward a position required by the breached term.\nStay the Violating Hand\nOne held object or one Domain Armament used in the breach cannot be stowed, dismissed, remotely moved, or activated until the start of your next turn. A higher-authority sentient or artifact item may resist using its own save DC.\nForfeit the Moment\nChoose one beneficiary of the obligation within 30 feet. It may move 10 feet without provoking or gain Temporary Hit Points equal to 2 × PB.\nSpeak the Clause\nLearn whether the creature knowingly understood the term, whether the triggering act met the recorded breach condition, and whether another effect transferred or disguised responsibility. This reveals the obligation’s operation, not private thoughts or objective morality."
    }
  ],
  "Brood": [
    {
      "source": "tianxia.subpath.body.ten_thousand_parasite_vessel.feature.brood_substitution",
      "name": "Brood Substitution",
      "text": "CL10 - Brood Substitution\nReaction\nTrigger: You are hit by an attack or fail a Dexterity or Constitution save against a damaging effect.\nCost: 2 Brood\nLimit: Once per round\nReduce damage by 4d8 + your Body Refining key ability modifier, move 10 feet without provoking, and leave a swarm-shell in your original space until the start of your next turn.\nSwarm-Shell\n- AC: Your Cultivation Save DC\n- Hit Points: 2 x CL\n- Immunity: Poison and Psychic\n- Vulnerability: Fire and Radiant\n- Space: 5 feet; creatures move through as difficult terrain"
    },
    {
      "source": "tianxia.subpath.body.ten_thousand_parasite_vessel.feature.internal_brood",
      "name": "Internal Brood",
      "text": "CL3 - Internal Brood\nGain Resistance to Poison damage and Advantage against disease.\nAt the start of your turn, spend 1 Brood to regain 1d8 + your Body Refining key ability modifier Hit Points, increasing to 2d8 at CL11 and 3d8 at CL17. This requires no action, functions once per turn, and cannot heal you at 0 Hit Points.\nInfesting Strike\nTrigger: You hit with an unarmed strike.\nCost: 1 Brood\nLimit: Once per turn\nSaving Throw: Constitution\nDeal an additional 1d8 Poison or Necrotic damage. On a failed save, the target becomes Infested until the end of your next turn."
    }
  ],
  "Bud": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Bud",
      "text": "- Name: Bud\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Stoke the Coals or Share the Beat), roll Initiative, take damage from a hostile creature, or see an ally within 30 feet become Bloodied.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of combat\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Plant the Orchid\n - Burst the Husk"
    }
  ],
  "Burden Mark": [
    {
      "source": "tianxia.talent.earth.burden_the_blade_the_ground_keeps_score_burden#the_ground_keeps_score",
      "name": "The Ground Keeps Score",
      "text": "- The Ground Keeps Score (CL 7+): When a marked foe misses an attack or fails a STR/DEX save, bounce its Burden Mark to another foe touching the ground within 30 feet."
    },
    {
      "source": "tianxia.talent.earth.load_bearing_back_body",
      "name": "Load-Bearing Back",
      "text": "Combat, Stance & Response Talents\n- Load-Bearing Back (Body): Double carrying capacity; Reaction to reduce an adjacent ally's forced movement by 15 feet (and place a Burden Mark on the source if rooted)."
    }
  ],
  "Buried Heat": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Buried Heat",
      "text": "- Name: Buried Heat\n- Maximum: 1\n- Starting: 0\n- Gain: After you damage a hostile creature with a technique of this Foundation before walking on your turn, or end your turn without walking.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Pour the Edge\n - Slag Coat\n - Open the Seam"
    }
  ],
  "CP": [
    {
      "source": "authority/bible/01_cultivators_handbook/01_welcome_and_core_rules.md",
      "name": "CP",
      "text": "CP (Cultivation Points): Spendable energy for techniques: Stamina (Body Refining), Qi (Qi Cultivation), Resonance (Spirit Awakening), or Chakra Points (Chakra)."
    }
  ],
  "CXP": [],
  "Calamity": [
    {
      "source": "tianxia.talent.destruction.blast_shapes#calamity_form",
      "name": "Calamity Form",
      "text": "Blast Shapes\n- Calamity Form: +0 CP = 5-ft-radius burst (Dexterity save); +2 CP = 30-ft cone or 120-ft × 5-ft line (Dexterity save)."
    },
    {
      "source": "tianxia.talent.destruction.blast_shapes#calamity_pearl",
      "name": "Calamity Pearl",
      "text": "Blast Shapes\n- Calamity Pearl: +0 CP = 5-ft cube burst (Dexterity save) or condense into a Sealed Pearl (throw 20/60 ft, sling, or set as a proximity mine, lasts 1 hour)."
    }
  ],
  "Calamity Charge": [
    {
      "source": "tianxia.treasure.enchantment.calamity_hungry_edge",
      "name": "Calamity-Hungry Edge",
      "text": "- Calamity-Hungry Edge (+3 eq · Min Imperial): When you succeed on a saving throw against a damaging effect, the weapon stores 1 Calamity charge, to a maximum of 3.\nWhenever you hit with the weapon, you can expend 1 Calamity charge to deal an additional 2d8 damage of a type dealt by the triggering effect that created the charge.\nAll unused Calamity charges disappear when you complete a Long Rest."
    },
    {
      "source": "tianxia.subpath.qi.tribulation_vessel.feature.gather_calamity",
      "name": "Gather Calamity",
      "text": "CL3 — Gather Calamity\nAfter a Qualifying Calamity resolves, gain one Calamity Charge of the appropriate type.\nSpend Calamity\nOnce per turn, when you activate a Qi-powered feature or make a Cultivation Attack, spend one Charge to choose one benefit:\n- Add 1d8 damage of a type associated with the Charge to one damage roll.\n- Gain Temporary Hit Points equal to twice your Proficiency Bonus.\n- Move 10 feet without provoking Opportunity Attacks.\n- Increase one push, pull, lift, or forced movement by 10 feet.\n- Move your Domain Armament 20 feet.\n- Add your Proficiency Bonus to one Cultivation Check made as part of the activation.\nThe Charge is spent even if the attack misses or the target succeeds unless the feature never legally activates.\nCalamity Sense\nWhen you perceive an active hazard, hostile field, tribulation residue, damaged Formation, unstable artifact, or environmental catastrophe within 60 feet, you learn:\n- Its broad Calamity Type.\n- Whether it is stable, growing, collapsing, or about to discharge.\n- Its Source CL.\n- Whether surviving it could create a Calamity Charge.\nCalamity Sense does not reveal exact damage or hidden triggers unless another feature permits it."
    }
  ],
  "Caught Bolt": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Caught Bolt",
      "text": "- Name: Caught Bolt\n- Maximum: 1\n- Starting: 0\n- Gain: After a hostile creature damages you, or you deal Lightning or Thunder damage to a hostile creature with a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Knuckle Flash\n - Back Along the Iron\n - Draw the Nail"
    }
  ],
  "Celestial Mark": [],
  "Chain-Script Seal": [
    {
      "source": "tianxia.talent.chains.chain_armor_rescue_line_chain_the_door_chain_script_seal#chain_script_seal",
      "name": "Chain-Script Seal",
      "text": "Chain Armor, Rescue Line, Chain the Door & Chain-Script Seal\nRequires: CL 5+\n- Chain-Script Seal (Action, 30 ft, 1 min, 3 CP): Brand a creature, spirit, or object (Charisma save): links to Link-Sense/Anchor the Link and forces Disadvantage on its first attempt to turn Invisible, phase, or teleport."
    }
  ],
  "Chakra Points": [
    {
      "source": "authority/bible/01_cultivators_handbook/06a_chakra.md",
      "name": "Chakra Points",
      "text": "Cultivation Points: Chakra Points (Chakra CL × key ability modifier, minimum 0)\nRecovery: Short Rest: Half maximum Chakra Points, rounded down (2/Long Rest) · Long Rest: Full · Full Cultivation Session: Full (1/Long Rest)"
    }
  ],
  "Character Scroll": [
    {
      "source": "tianxia.subpath.qi.calligraphy_cultivator.feature.a_stroke_through_the_margin",
      "name": "A Stroke Through the Margin",
      "text": "CL23 — A Stroke Through the Margin\nYou may store a Great Character in a Character Scroll by paying its Qi cost when you write it. The holder may open any of your scrolls as a Bonus Action. If the Character requires Concentration, the holder maintains it. Each of your Gate exits also serves as an origin for the holder’s Character."
    },
    {
      "source": "tianxia.subpath.qi.calligraphy_cultivator.feature.scroll_of_storage",
      "name": "Scroll of Storage",
      "text": "CL6 — Scroll of Storage\nYou learn to store Living Characters inside prepared scrolls.\nPrepare Character Scrolls\nAfter a long rest or Full Cultivation Session, prepare a number of Character Scrolls equal to your Proficiency Bonus.\nPreparation requires:\n- Paper, silk, bamboo, bark, metal foil, or another suitable writing surface.\n- Ink, pigment, carving material, or another suitable medium.\n- 10 minutes of work for the complete set.\nEach scroll stores one Living Character you know.\nRecord the stored Character on the scroll.\nPrepared Character Scrolls remain usable until:\n- Activated.\n- Destroyed.\n- You prepare a new complete set.\nActivate Character Scroll\nAction\nA creature holding a prepared scroll may activate it.\nThe creature must:\n- Be able to read the script, or\n- Have been instructed by you during preparation.\nThe scroll uses:\n- Your Cultivation Save DC.\n- Your Qi Cultivation key ability modifier.\n- Your Source CL.\n- Your Living Character scaling.\nThe holder chooses legal targets and origins.\nActivation:\n- Does not cost the holder Qi.\n- Consumes and destroys the scroll.\n- Counts as your Qi-powered feature for Source ownership.\n- Does not allow the holder to modify the Character through its own talents unless a rule explicitly permits it.\nRapid Inscription\nAction\nCost: 2 Qi\nPrepare one Character Scroll during a scene.\nYou must possess a legal blank writing surface and writing medium.\nThe scroll disappears at the end of the scene if unused.\nYou cannot exceed your normal prepared-scroll maximum."
    }
  ],
  "Charge": [
    {
      "source": "TAL_LIGHTNING_GATHER_CHARGE",
      "name": "Charge",
      "text": "First Circuit Method & Gather Charge\n- Gather Charge (Bonus Action): Gain 1 Charge (2 Charge at Core Formation, 3 Charge at Nascent Soul) and crackle with static until the start of your next turn (melee attackers take PB Lightning damage if they hit you). Before the Charge fades, you may also consume 1 Charge on a weapon hit for +PB Lightning, or charge a 5-ft Conductive space within 30 feet (60 ft at Foundation, first creature entering before the Charge ends takes PB Lightning, once per turn)."
    }
  ],
  "Charge Momentum": [
    {
      "source": "tianxia.subpath.qi.iron_rain_cavalry_saber_cultivator.feature.ride_between_the_ranks",
      "name": "Ride Between the Ranks",
      "text": "CL23 — Ride Between the Ranks\nWhen you Carry the Formation, you may spend 1 Charge Momentum to let one accompanying ally serve as the moving center of Iron Cavalry Front throughout Iron-Rain Passage. Your saber can strike enemies within reach of either path. The Front returns to its original center when the Passage ends."
    },
    {
      "source": "tianxia.subpath.qi.iron_rain_cavalry_saber_cultivator.feature.close_the_pincers",
      "name": "Close the Pincers",
      "text": "CL33 — Close the Pincers\nDuring Heavenly Cavalry Procession, each ally moving with Carry the Formation also triggers Procession Impact, still once per enemy per turn. Once per turn when an enemy comes within 10 feet of both you and a companion during the Passage, spend 3 Charge Momentum to apply a Line-Breaking Sentence. You and that companion may each make one weapon attack against it if in range."
    }
  ],
  "Choreography String": [
    {
      "source": "tianxia.tradition.spirit.soulstring_dancer.feature.pass_the_leading_string",
      "name": "Pass the Leading String",
      "text": "CL23 — Pass the Leading String\nWhen Marionette Defense redirects an attack, you may tie the spent Choreography String to the attacker. If the redirected attack hits, use Stolen Rhythm on the attacker for free after the blow lands. Its save determines how many effects you choose and whether it keeps the String."
    },
    {
      "source": "tianxia.tradition.spirit.soulstring_dancer.feature.threaded_step",
      "name": "Threaded Step",
      "text": "CL3 — Threaded Step\nWhen you hit a creature with Mind Spike or it fails a saving throw against one of your Spirit Awakening features, you may place one Choreography String and move it 5 feet in a direction of your choice if it is Large or smaller and physically able to move.\n- This is forced movement and does not provoke Opportunity Attacks.\n- It cannot move the creature into an obviously lethal hazard unless another Source Rule permits it.\n- A creature with equal or higher Source CL can make a Strength or Wisdom saving throw to ignore the movement while still receiving the String.\nDancer’s Counterstep\nOnce per round when a creature bearing one of your Strings moves willingly within 30 feet of you, you may move 5 feet without provoking Opportunity Attacks. This does not use your Reaction, but you cannot use it while Incapacitated or Restrained."
    }
  ],
  "Claim": [
    {
      "source": "foundation.arsenal_spine.refined_claim_the_rack",
      "name": "Refined: Claim the Rack",
      "text": "Features\n - Refined: Claim the Rack: When you use Leave the Weapon, you may then move up to 15 feet without provoking Opportunity Attacks."
    },
    {
      "source": "TAL_VERDANT_GROWTH_SOW_LIVING_CLAIM",
      "name": "Sow Living Claim",
      "text": "Sow Living Claim & Feed the Root\n- Sow Living Claim (Bonus Action, Touch or 30 ft, 0 CP): Sprout 1 Living Claim in any legal Living Medium (1 min)."
    }
  ],
  "Clean Notch": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Clean Notch",
      "text": "- Name: Clean Notch\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature with a melee attack of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Into the Notch\n - Take the Weight"
    }
  ],
  "Clear Pulse": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Clear Pulse",
      "text": "- Name: Clear Pulse\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Slip the Net or Tiger's Mark), take the Hide action, or regain Hit Points from an ally.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of combat\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Green Ambush"
    }
  ],
  "Contagion Token": [
    {
      "source": "tianxia.talent.disease.plague_cloud_2_cp_on_outbreak_mode",
      "name": "Plague Cloud",
      "text": "Veil & Outbreak Talents\nRequires: CL 5+\n- Plague Cloud (+2 CP on Outbreak Mode): Lightly obscured spore cloud; failed saves also add 1 Contagion Token (and halve healing at CL 10+)."
    },
    {
      "source": "tianxia.talent.disease.spreading_infection_1_round_2_cp",
      "name": "Spreading Infection",
      "text": "Veil & Outbreak Talents\nRequires: CL 5+\n- Spreading Infection (1/round, 2 CP): When a token-bearing foe starts its turn within 120 ft, another foe within 10 ft of it saves (Constitution) or gains 1 Contagion Token."
    }
  ],
  "Corruption": [
    {
      "source": "tianxia.talent.daemonic_cultivation.consume_fear_profane_breakthrough_pressure_demon_court_retainer#profane_breakthrough_pressure",
      "name": "Profane Breakthrough Pressure",
      "text": "- Profane Breakthrough Pressure: Add +PB to a Breakthrough or cultivation meditation check, then gain 1 Corruption (2 if it still fails)."
    },
    {
      "source": "foundation.black_seam_second_skin_v0_2B.second_skin_frame",
      "name": "Second-Skin Frame",
      "text": "Features\n - Second-Skin Frame: Your maximum Hit Points increase by your Proficiency Bonus. You have Advantage on saves against a hostile creature's drain, origin theft, possession and source corruption."
    }
  ],
  "Course": [
    {
      "source": "tianxia.talent.hunger.beast_bone_broth_predator_s_course",
      "name": "Beast-Bone Broth & Predator's Course",
      "text": "- Beast-Bone Broth & Predator's Course: Store bone/shell meals as Bone Satiety (unlocks Thick Hide at 2 × PB at CL 5); Predator Step adds +10 ft jump and Advantage tracking Bloodied foes."
    },
    {
      "source": "tianxia.talent.hunger.hundred_flavour_mantle_three_course_battle_body_mantle",
      "name": "Hundred-Flavour Mantle & Three-Course Battle Body",
      "text": "- Hundred-Flavour Mantle & Three-Course Battle Body (Mantle): Spend +1 Satiety on activation to run a primary + 2-round secondary Mantle benefit (Hundred-Flavour); Bonus Action + 1 Satiety mid-fight to swap Mantle benefits and gain PB Temp HP (PB/LR, Three-Course)."
    }
  ],
  "Crack": [
    {
      "source": "tianxia.talent.ice.tactical_reactions_lattice_manipulation#ninefold_crack_calculation",
      "name": "Ninefold Crack Calculation",
      "text": "Tactical Reactions & Lattice Manipulation\n- Ninefold Crack Calculation (+1 CP): Apply two different Fracture Responses to the same trigger."
    },
    {
      "source": "BLACKSMITH_BASE_CLOSE_THE_CRACK",
      "name": "Close the Crack",
      "text": "Core Forge Responses (Spend 1 Forge Mark)\n- Close the Crack (Action or 1 Minute): Restore 2d8 + key mod + PB HP to a damaged object or Construct (4d8 at CL 10)."
    }
  ],
  "Crane Breath": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Crane Breath",
      "text": "- Name: Crane Breath\n- Maximum: 1\n- Starting: 0\n- Gain: You walk at least 15 feet on your turn, a hostile creature misses you after you have walked at least 5 feet since your last turn began, or you succeed on a Dexterity save against falling, Prone, Grappled, Restrained or forced movement.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Cloud-Step Deflection\n - Crane-Wing Cut\n - Light-Body Recovery"
    }
  ],
  "Credence": [
    {
      "source": "tianxia.tradition.spirit.plain_truth_fist.feature.finish_what_you_started",
      "name": "Finish What You Started",
      "text": "CL23 — Finish What You Started\nWhen Deed Follows Word misses, you may leave its Credence on the declared subject until the end of your next turn. If you repeat the same declaration against that subject, use the stored Credence toward that deed’s cost. If you change your word, the stored Credence is lost. You may hold up to three points on one subject this way."
    },
    {
      "source": "tianxia.tradition.spirit.plain_truth_fist.feature.deed_follows_word",
      "name": "Deed Follows Word",
      "text": "CL10 — Deed Follows Word\nYou compress Credence into one declared martial deed.\nAction\nCost: 5 Resonance\nRange: 60 feet before movement\nRequirement: You have at least 1 Credence\nChoose Challenge, Pursuit, Guard, or Break and spend 1–3 Credence. State the subject and exact completion condition before moving or rolling.\nYou may move up to 10 feet per Credence spent as part of this activation. This movement must directly advance the declaration and does not provoke opportunity attacks from creatures other than the declared hostile subject. It cannot cross illegal spaces or escape restraint without a successful contest.\nThen make one cultivation attack through an unarmed strike or a weapon you are proficient with. Use your Cultivation Attack Modifier. The legal attack target is determined by the declared deed:\n- Challenge: the named hostile creature;\n- Pursuit: the named hostile creature;\n- Guard: one hostile creature that threatened, targeted, damaged, moved, restrained, or spiritually affected the named protected subject during the current or previous round;\n- Break: the named creature, Asset, external Anchor, barrier, object, or source maintaining the named effect.\nIf no legal attack target exists when the attack would be made, the activation fails after its movement and its costs remain spent.\nHit: The attack deals its normal damage plus 3d8 + 1d8 per Credence spent Psychic or Force damage. Apply the matching completion:\n- Challenge: The target becomes Resonance Marked for the scene. Until the start of your next turn, it has Disadvantage on attacks against creatures other than you while you remain a legal target.\n- Pursuit: Move to a legal space adjacent to the target after damage. Until the start of your next turn, its voluntary movement away from you costs 2 feet for every 1 foot moved.\n- Guard: Choose the declared willing subject within 30 feet. It gains Temporary Hit Points equal to 2 × Proficiency Bonus + Wisdom modifier, may move 10 feet without provoking opportunity attacks, and gains Advantage on its next Intelligence, Wisdom, or Charisma saving throw before the start of your next turn.\n- Break: Make a Cultivation Check against one ongoing effect, Concentration source, Asset, external Anchor, or barrier damaged by the attack. On a success, end an ordinary lower-authority effect, suppress one equal-authority expression until the end of your next turn, or deal an additional 2d8 Force damage to an Asset, Anchor, or object. Higher authority yields only the printed contest result.\nMiss: The declaration is not completed by this activation. You may move 5 feet toward or adjacent to the declared subject. Resonance and Credence remain spent.\nIf the declaration became impossible after activation because the target was removed by another effect, you may redirect the attack to another legal hostile creature within reach, but gain no declaration secondary effect.\nDeed Follows Word is one attack and one Spirit Awakening technique. It cannot be divided among multiple targets or used to activate another extra-action feature."
    }
  ],
  "Cycle Charge": [
    {
      "source": "insight.five-element-meridian-cycle",
      "name": "Five-Element Meridian Cycle",
      "text": "Five-Element Meridian Cycle\nRequires: Five Elements Cultivator or at least three elemental Aspects, CL12+ · Ability Bonus (+1): Constitution, Intelligence, Wisdom\nAbility Increase (Level Selection): Increase your Constitution, Intelligence, or Wisdom score by 1, to the maximum allowed by your current Realm.\nWhen you activate Qi-powered features carrying three different elemental alignments during the same scene, gain 1 Cycle Charge after the third resolves.\n- Maximum Cycle Charges: Your Proficiency Bonus.\n- Each distinct activation can count toward one sequence.\n- Repeating an element before completing the sequence does not erase progress but does not advance it.\n- A new sequence begins after a charge is gained.\nSpend 1 Cycle Charge when activating a Qi-powered feature to choose one:\n- Reduce its Qi cost by 1, minimum 1.\n- Add 2d8 to one damage or healing roll.\n- Increase one forced movement by 10 feet.\n- Increase one radius or cone by 5 feet or one line by 10 feet.\n- Grant one affected ally Temporary Hit Points equal to 2 × your Proficiency Bonus.\n- Gain +2 AC until the start of your next turn.\nUnused Cycle Charges disappear when the scene ends."
    }
  ],
  "Damage Adaptation": [
    {
      "source": "tianxia.subpath.body.heaven_answering_adaptive_body.feature.flesh_remembers_pain",
      "name": "Flesh Remembers Pain",
      "text": "CL3 - Flesh Remembers Pain\nOnce per round after qualifying hostile damage, choose one valid type in the packet. Gain a Damage Adaptation until scene end.\nAt CL3, maintain one; a new one replaces it.\nWhile adapted:\n- Reduce the first instance of that damage each round by Proficiency Bonus.\n- You know when an effect about to damage you includes that type.\nReaction\nTrigger: You take adapted damage.\nCost: 1 Stamina\nLimit: Once per round\nGain Resistance to that type against the triggering packet."
    }
  ],
  "Dawnmark": [
    {
      "source": "tianxia.talent.radiance.dawnmark_scripture_purifying_radiance#dawnmark_scripture",
      "name": "Dawnmark Scripture",
      "text": "Dawnmark Scripture & Purifying Radiance\nRequires: CL 5+\n- Dawnmark Scripture (Realm Evolution): Your Dawnmarks last until the end of your next turn, shed Bright Light (5 ft), once per turn when you damage an Unclean creature bearing your Dawnmark add +1d8 Radiant damage, and once per turn when a Dawnmarked foe starts its turn you may flare the mark to deny its Reactions (+PB Radiant vs Unclean)."
    },
    {
      "source": "printed_option:Burning Purification",
      "name": "Dawnmark Scripture & Purifying Radiance",
      "text": "Dawnmark Scripture & Purifying Radiance\nRequires: CL 5+\n- Dawnmark Scripture (Realm Evolution): Your Dawnmarks last until the end of your next turn, shed Bright Light (5 ft), once per turn when you damage an Unclean creature bearing your Dawnmark add +1d8 Radiant damage, and once per turn when a Dawnmarked foe starts its turn you may flare the mark to deny its Reactions (+PB Radiant vs Unclean).\n- Purifying Radiance (Purification, Action, 30 ft, 2 CP): Either cleanse an ally of 1 curse, Poisoned, Blinded, Frightened, or possession pressure (Cultivation Check vs magical effects, Burning Purification [+1 CP]: also blast Unclean foes within 10 feet of the cleansed ally for 8d8 Radiant, Con save for half), or fire a purifying ray (ranged Cultivation Attack) dealing 4d8 Radiant (6d8 CL 10, 8d8 CL 15) and imposing Disadvantage on the target's attacks until the start of your next turn."
    }
  ],
  "Debt Imprint": [
    {
      "source": "TAL_KARMA_RECORD_THE_DEED",
      "name": "Record the Deed",
      "text": "Record the Deed\nReaction\nRange: 60 ft (120 ft in Court, 300 ft Incarnation)\nTrigger: Witness a meaningful Cause within range\nUse Limit: Once per round\nPlace 1 Debt Imprint (harm, betrayal, oath-breaking, theft, cruelty) or 1 Grace Imprint (healing, protection, rescue, loyalty, mercy) on the responsible creature."
    },
    {
      "source": "tianxia.talent.karma.harm_returned_karmic_mirror_burden_of_deeds#burden_of_deeds",
      "name": "Burden of Deeds",
      "text": "Harm Returned, Karmic Mirror & Burden of Deeds\nRequires: CL 5+\nRange: 60 ft\n- Burden of Deeds (Action, Conc 1 min, 3 CP, 1+ Debt): Charisma save: Fail = 5d8 Psychic (7d8 CL 10, 9d8 CL 15) plus stack 1 burden per Debt Imprint (−5 ft Speed, −1 attacks, −1 saves, no Reactions, Disadvantage on checks, repeats save end of turn)."
    }
  ],
  "Demon Mark": [
    {
      "source": "tianxia.talent.daemonic_cultivation.black_claw_manifestation_dread_appetite_demon_mark#demon_mark",
      "name": "Demon Mark",
      "text": "Black-Claw Manifestation, Dread Appetite & Demon Mark\n- Demon Mark (Bonus Action, 60 ft, 1 min, 1 CP or 1 Essence): Charisma save: Fail = once per turn add +PB damage to hits against it, Disadvantage to Hide within 60 ft, and gain 1 Devoured Essence when it drops to 0 HP."
    }
  ],
  "Demon Spine": [
    {
      "source": "tianxia.subpath.body.black_thorn_demon_body.feature.a_forest_in_every_wound",
      "name": "A Forest in Every Wound",
      "text": "CL33 — A Forest in Every Wound\nDuring Calamity Briar Incarnation, when an enemy within 60 feet triggers damage from your Bleeding, you may spend 4 Demon Spines as a Reaction to grow Forest of Impalement from its wound. Center the forest on that enemy's space. Resolve the usual save and effects for 34d10 Piercing damage. Each enemy lifted by the forest restores 1 Demon Spine outside your normal gain limit, up to 3."
    },
    {
      "source": "tianxia.subpath.body.black_thorn_demon_body.feature.spines_answer_violence",
      "name": "Spines Answer Violence",
      "text": "CL6 - Spines Answer Violence\nReaction\nTrigger: A creature within reach hits you with a melee attack, Grapples you, or begins its turn Grappling you.\nCost: 1 Demon Spine\nLimit: Once per round\nSaving Throw: Dexterity\n- Failed Save: 3d8 Piercing, Bleeding, and pushed 5 feet if not Grappling you.\n- Successful Save: Half damage and no Bleeding.\nIf Grappling you, resolve damage before any check to maintain or move the Grapple."
    }
  ],
  "Demonic Debt": [
    {
      "source": "insight.demon-emperor-s-price",
      "name": "Demon Emperor’s Price",
      "text": "Demon Emperor’s Price\nRequires: Demon Emperor Incarnation, CL 15+ · Ability Bonus (+1): Constitution, Wisdom, Charisma\nAbility Increase (Level Selection): Increase your Constitution, Wisdom, or Charisma score by 1, to the maximum allowed by your current Realm.\nWhen Demon Emperor Incarnation ends, you may reduce Corruption gained by 1.\nIf you do, choose one price:\nlose one Hit Die until your next Full Cultivation Session;\nsuffer Disadvantage on the next social check against an orthodox cultivator;\ngain 1 Demonic Debt recorded against you;\none visible demonic sign remains until purified."
    }
  ],
  "Depth Mark": [
    {
      "source": "tianxia.subpath.qi.black_sea_leviathan_womb.feature.a_mouth_in_every_current",
      "name": "A Mouth in Every Current",
      "text": "CL23 — A Mouth in Every Current\nWhen Swallow the Current protects a creature inside Gate of the Inner Sea, store the Current even if damage remains. You may release it through Abyssal Maw from any point in the Gate. Each enemy that fails against that Maw gains one additional Depth Mark beyond the usual turn limit."
    },
    {
      "source": "tianxia.subpath.qi.black_sea_leviathan_womb.feature.inner_sea_awakening",
      "name": "Inner Sea Awakening",
      "text": "CL3 — Inner Sea Awakening\nGain:\n- Resistance to Cold damage.\n- Swim Speed equal to walking Speed.\n- Ability to breathe air and water.\n- Immunity to ordinary deep-water pressure.\n- Darkvision 60 feet while submerged or inside an Abyssal field.\nPressure of Recognition\nOnce per turn after one of your Qi-powered features damages, pulls, pushes, Grapples, Restrains, or slows a hostile creature, place one Depth Mark on it.\nSpend Depth — Crushing Water\nTrigger: One of your Qi-powered features affects a creature bearing a Depth Mark.\nCost: 1 Inner-Sea Depth\nLimit: Once per turn\nChoose one:\n- Deal 2d8 Cold or Force damage.\n- Pull it 10 feet.\n- Reduce its Speed by 15 feet until the start of your next turn.\n- Prevent it from taking Reactions until the start of its next turn.\n- Gain Temporary Hit Points equal to twice your Proficiency Bonus.\nAt CL17, damage becomes 4d8."
    }
  ],
  "Devil Qi": [
    {
      "source": "tianxia.subpath.qi.devil_heart_second_furnace.feature.a_black_pulse_between_heartbeats",
      "name": "A Black Pulse Between Heartbeats",
      "text": "CL23 — A Black Pulse Between Heartbeats\nWhen you pay for a technique with both ordinary Qi and Devil Qi, you may use Furnace Motion before the technique resolves. If you move your Domain Armament this way, you may originate the technique from it without a surcharge and apply Devil-Qi Augment for free."
    },
    {
      "source": "tianxia.subpath.qi.devil_heart_second_furnace.feature.the_devil_pays_the_difference",
      "name": "The Devil Pays the Difference",
      "text": "CL33 — The Devil Pays the Difference\nDuring Demon Emperor’s Second Engine, when you use Emperor’s Overdraw, you may spend 3 Devil Qi in place of each point of Corruption you would gain. If you pay both points this way, you may activate the discounted Action technique as a Bonus Action. At 10 Corruption you still need a Furnace Breach."
    }
  ],
  "Devotion": [
    {
      "source": "tianxia.tradition.spirit.heartbinder.feature.chain_of_devotion",
      "name": "Chain of Devotion",
      "text": "CL14 — Chain of Devotion\nYou manifest the living relationship between chosen souls as a battlefield network.\nAction\nCost: 6 Resonance\nDuration: The scene\nTargets: Up to your Proficiency Bonus willing creatures bearing your Vow Mark, including yourself\nConcentration: Required\nWhile at least two linked creatures remain within 60 feet of one another, they form a Devotion Chain.\nEach linked creature gains:\n- +1 to Intelligence, Wisdom, and Charisma saving throws;\n- knowledge of the direction and broad distress state of every other linked creature within 1 mile;\n- the ability to communicate one brief emotional impression to the chain once per turn without an action.\nOnce per round when a linked creature within 60 feet takes damage, another willing linked creature may use its Reaction to take any portion of that damage, up to half, after Resistance and before Temporary Hit Points. The transferred damage retains its type and source and cannot be reduced again by the receiving creature’s Resistance unless a Source Rule expressly allows it.\nOnce per round when a linked creature fails an Intelligence, Wisdom, or Charisma saving throw, another linked creature within 60 feet may spend 1 Devotion and use its Reaction to grant a reroll. The target must use the new result.\nChain Anchor\nYou may externalize the Devotion Chain as a visible Heart-Knot Anchor in an unoccupied space within 30 feet:\n- AC: your Cultivation Save DC\n- Hit Points: 8 × Proficiency Bonus\n- Saving Throws: uses your Intelligence, Wisdom, and Charisma saving throw bonuses\n- Resistances: Psychic damage\n- Source CL: your effective Spirit Awakening CL\nWhile the Anchor exists, the Chain does not require Concentration. Destroying or suppressing it ends the Chain, but does not end the underlying Vow Marks.\nA linked creature can leave the Chain at any time without an action. Unwilling creatures cannot be added."
    },
    {
      "source": "tianxia.tradition.spirit.heartbinder.feature.take_my_place",
      "name": "Take My Place",
      "text": "CL23 — Take My Place\nWhen a willing member of your Devotion Chain takes damage for another, the pair may swap places immediately after sharing the blow. If both agree, you may spend 1 Devotion to give the one who took the blow Courage Shared and let the other move up to half its Speed without provoking opportunity attacks."
    }
  ],
  "Devoured Calamity": [
    {
      "source": "tianxia.subpath.qi.calamity_devouring_tribulation_vessel.feature.refine_it_on_the_way_down",
      "name": "Refine It on the Way Down",
      "text": "CL23 — Refine It on the Way Down\nWhen you Steal the Tribulation, you may feed the resulting Devoured Calamity straight into Calamity Refining Furnace. Record its Pattern immediately. Until the end of your next turn, you may Release Calamity Pattern as a Bonus Action from the original target’s space or your own."
    },
    {
      "source": "tianxia.subpath.qi.calamity_devouring_tribulation_vessel.feature.calamity_refining_furnace",
      "name": "Calamity Refining Furnace",
      "text": "CL10 — Calamity Refining Furnace\nYou can preserve and reproduce the pattern of one devoured disaster.\nRefine Calamity Pattern\nRitual Time: 10 minutes\nCost: Spend one Devoured Calamity\nRecord one Pattern until your next long rest:\n- Damage type.\n- Area shape.\n- One minor secondary effect.\n- Source CL.\nYou can maintain a number of Patterns equal to half your Proficiency Bonus, rounded up.\nRelease Calamity Pattern\nAction\nRange: 90 feet\nCost: 4 Qi and expend one Pattern\nSaving Throw: Determined by the Pattern\nRecreate the Pattern as one of these areas:\n- 20-foot-radius sphere.\n- 30-foot cone.\n- 60-foot-long, 5-foot-wide line.\n- 20-foot-radius, 40-foot-high cylinder.\nChoose a save appropriate to the original calamity: Dexterity, Constitution, Strength, Wisdom, or Charisma.\nFailed Save\n- 6d8 recorded damage.\n- Apply the recorded minor secondary effect until the start of your next turn.\nSuccessful Save\n- Half damage.\n- No secondary effect.\nGreat Pattern\nWhen the consumed Calamity was Great:\n- Damage becomes 8d8.\n- Increase one area dimension by 50 percent.\n- The secondary effect may last until the end of your next turn.\n- Releasing it costs 6 Qi.\nA reproduced Pattern is your feature. It does not retain the original creator’s item properties, once-per-use effects, permanent consequences, or Secret authority unless this variant explicitly permits them."
    }
  ],
  "Devoured Essence": [
    {
      "source": "TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE",
      "name": "Devour Essence",
      "text": "Devour Essence\nBonus Action or Reaction\nRange: 30 ft\nTrigger: Within range, a hostile creature drops to 0 HP, fails a save against your Daemonic talent, or suffers Frightened/exhaustion from your act.\nGain 1 Devoured Essence (max PB, once per trigger)."
    },
    {
      "source": "tianxia.talent.daemonic_cultivation.demon_skin_reinforcement_mutant_seed",
      "name": "Demon-Skin Reinforcement",
      "text": "Demon-Skin Reinforcement (Mutant, Seed)\nReaction\nTrigger: You take damage while Demon Seed is active\nCost: 1 CP / Stamina / Essence\nReduce triggering damage by 1d10 + key mod (2d10 Foundation, 3d10 Core, 4d10 Nascent). Reducing damage to 0 grants 1 Devoured Essence."
    }
  ],
  "Dose Mark": [
    {
      "source": "tianxia.talent.poison.bitter_trace",
      "name": "Bitter Trace",
      "text": "- Bitter Trace: Forego the saving throw secondary effect on Deliver the Dose to place 1 subtle Dose Mark automatically on a hit (undetected without diagnosis)."
    },
    {
      "source": "tianxia.talent.poison.coated_weapon_bonus_action_1_min_1_cp",
      "name": "Coated Weapon",
      "text": "- Coated Weapon (Bonus Action, 1 min, 1 CP): Coat one weapon, unarmed strike, or 10 ammo pieces—once per turn on a hit, add +PB Poison or Acid and force a Con save or apply 1 Dose Mark."
    }
  ],
  "Downbeat": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Downbeat",
      "text": "- Name: Downbeat\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Downbeat when you roll Initiative, use your seated Wheel’s Move (Halt or Share the Beat), hit a hostile creature with a technique of this Foundation or succeed on a Dexterity or Constitution save. Refresh a Downbeat you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Duck Together\n - Break the Bank"
    }
  ],
  "Dragon-Wind Momentum": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Dragon-Wind Momentum",
      "text": "- Name: Dragon-Wind Momentum\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature having walked at least 20 feet since the start of your most recent turn.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Momentum Drive\n - Momentum Guard\n - Momentum Step"
    }
  ],
  "Dread": [
    {
      "source": "tianxia.talent.daemonic_cultivation.black_claw_manifestation_dread_appetite_demon_mark#dread_appetite",
      "name": "Dread Appetite",
      "text": "Black-Claw Manifestation, Dread Appetite & Demon Mark\n- Dread Appetite (Bonus Action, 60 ft, 1 CP or 1 Essence): Wisdom save: Fail = Frightened until end of your next turn (already Frightened = −10 ft Speed); Success = immune until Short Rest."
    },
    {
      "source": "tianxia.talent.daemonic_cultivation.black_claw_manifestation_dread_appetite_demon_mark",
      "name": "Black-Claw Manifestation, Dread Appetite & Demon Mark",
      "text": "Black-Claw Manifestation, Dread Appetite & Demon Mark\n- Black-Claw Manifestation (Bonus Action, while Demon Seed active, 1 CP): Unarmed Strikes deal Slashing, Piercing, Necrotic, or Force; once per turn on a hit, gain PB Temp HP or shift 5 feet freely.\n- Dread Appetite (Bonus Action, 60 ft, 1 CP or 1 Essence): Wisdom save: Fail = Frightened until end of your next turn (already Frightened = −10 ft Speed); Success = immune until Short Rest.\n- Demon Mark (Bonus Action, 60 ft, 1 min, 1 CP or 1 Essence): Charisma save: Fail = once per turn add +PB damage to hits against it, Disadvantage to Hide within 60 ft, and gain 1 Devoured Essence when it drops to 0 HP."
    }
  ],
  "Dream Morsel": [
    {
      "source": "tianxia.tradition.spirit.dream_eater.feature.eat_the_hour_before_dawn",
      "name": "Eat the Hour Before Dawn",
      "text": "CL33 — Eat the Hour Before Dawn\nWhen you use Dream Eater Ascension on a creature bearing your Nightmare Scar, you may consume the Scar in place of choosing a Consumption. Roll 34d10 Psychic damage for the technique. On a failed save, steal 3 Resonance for each Dream Morsel spent. On a success, deal half damage and steal no Resonance. You keep any Devoured Dream already held."
    },
    {
      "source": "tianxia.tradition.spirit.dream_eater.feature.nightmare_touch",
      "name": "Nightmare Touch",
      "text": "CL6 — Nightmare Touch\nYou can bite into the spiritual residue of sleep, helplessness, or a marked fear.\nAction\nRange: Touch, or 30 feet against a sleeping creature or a creature bearing your Resonance Mark\nCost: 3 Resonance\nThe target makes a Wisdom saving throw.\nFailed Save: It takes 4d8 + Wisdom modifier Psychic damage, gains a Nightmare Scar, and cannot regain Hit Points from sleep or rest until the start of your next turn. If it is asleep, it wakes after the damage unless you spend 1 Dream Morsel to keep it asleep until the end of its next turn or until it takes damage from another source.\nSuccessful Save: It takes half damage and does not gain a Scar.\nIf the target was sleeping, helpless, Frightened, or already scarred and is meaningful and hostile, gain 1 Dream Morsel subject to the normal limit.\nFeed on Resistance\nWhen a meaningful hostile creature succeeds on its saving throw against Nightmare Touch while already scarred, you may spend 1 Dream Morsel to impose one ordinary Spiritual Pressure effect and prevent the Scar’s first-save Disadvantage from being expended by that successful save.\nPredatory Trace\nA creature damaged by Nightmare Touch can identify that its sleep or fear was spiritually attacked, even if it cannot identify you. Soul Gaze, Read the Spirit, and appropriate dream diagnosis can identify your spiritual signature unless you defeat the diagnosis with a Cultivation Check."
    }
  ],
  "Dream Resonance": [
    {
      "source": "tianxia.subpath.qi.dream_qi_cultivator.feature.dream_refinement",
      "name": "Dream Refinement",
      "text": "CL10 — Dream Refinement\nYou learn to consume the distortion around a real mind without automatically devouring that mind’s defining self.\nRefine a Waking Dream\nAction\nRange: 60 feet\nCost: 4 Qi\nLimit: Once per turn\nSaving Throw: Wisdom\nChoose one creature affected by at least one of the following:\n- Asleep.\n- Charmed.\n- Frightened.\n- A Dream-tagged effect.\n- An Illusion it has not overcome.\n- One of your Lucid Distortions.\n- Your Shared Dream Concordance.\n- Your Dream Ascension field.\nA willing creature may choose to fail.\nFailed Save:\n- The target takes 6d8 Psychic damage.\n- Choose one: regain 2 Qi, gain Temporary Hit Points equal to 3 × PB, or remove one Lucid Distortion or Dream condition you created on the target.\nSuccessful Save:\n- The target takes half damage.\n- You gain no Qi or Temporary Hit Points.\nYou can regain Qi through Refine a Waking Dream once per round and no more than PB times during one scene.\nHarvest a Surface Dream\nRitual Time: 10 minutes\nRange: Touch\nCost: 2 Qi\nTarget: One sleeping, dreaming, Unconscious, Incapacitated, Restrained, Completely Subdued, or willing creature with genuine consciousness\nSaving Throw: Wisdom\nA willing creature may choose to fail. A helpless target still saves unless another feature removes resistance.\nOn a failed save, choose one:\nRefine Cultivation Residue\nChoose one Cultivation Point resource the target possesses.\n- Drain current points up to your Proficiency Bonus.\n- Regain Qi equal to the amount actually drained.\n- The target cannot recover those drained points until it completes a Full Cultivation Session or receives equal- or higher-Source-CL dream restoration.\n- The target gains one level of Exhaustion.\nRefine Surface Memory\n- Observe one brief memory fragment connected to a declared person, place, object, or event.\n- The fragment cannot reveal a true name, Secret inheritance, sealed memory, or defining identity without a Cultivation Check against the protecting authority.\n- The target has Disadvantage on one relevant Intelligence or Wisdom check before its next long rest as the surface association becomes blurred.\n- The memory is not permanently removed.\nRefine Emotional Residue\n- Learn the strongest emotion attached to the current dream.\n- Gain one Dream Resonance until the end of your next long rest.\n- Spend the Resonance to add 1d8 to one Dream-tagged damage or healing roll, or to one Cultivation Check involving Dreams.\nYou can hold one Dream Resonance. Gaining another replaces it.\nOn a successful save:\n- You gain nothing.\n- The target takes 2d8 Psychic damage.\n- If sleeping, it awakens unless another effect keeps it asleep.\n- It knows an outside presence attempted to enter its dream unless the intrusion is concealed by another authority.\nRepeated Harvesting\nA genuine willing donor, patient, captive, sleeper, enemy, or condemned target can be harvested repeatedly. Each additional Harvest before the target completes a Full Cultivation Session or long rest causes:\n- One additional level of Exhaustion on a failed save.\n- 2d8 additional Psychic damage.\n- Disadvantage on the target’s save after the second successful harvest.\nRepeated harvesting can kill or psychologically ruin a target. Ordinary Dream Qi does not thereby gain the right to steal a defining dream permanently.\nInvalid Recursive Sources\nDream Refinement cannot regain Qi from yourself, a consciousness created by your own feature, a mindless construct, a disposable illusion, a recursive copy, or an entity incapable of genuine dreams unless its Source Rule gives it an equivalent independent inner state."
    }
  ],
  "Dream Stone": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Dream Stone",
      "text": "- Name: Dream Stone\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Stoke the Coals or Still the Mind), succeed on a Wisdom save against a hostile creature, use Take the Dream or see an ally within 30 feet miss a hostile creature.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of the scene\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Chew the Stone\n - Spit the Pit"
    }
  ],
  "Dream Thread": [
    {
      "source": "tianxia.tradition.spirit.dreamweaver.feature.a_miss_in_two_dreams",
      "name": "A Miss in Two Dreams",
      "text": "CL23 — A Miss in Two Dreams\nWhen Dream Stitch makes an attack miss, you may give both the attacker and its intended victim a Dream Thread. The victim may immediately repeat one save against an ongoing effect. Until your next turn, each further miss by that attacker against the same victim grants another such save while both Threads remain."
    },
    {
      "source": "tianxia.tradition.spirit.dreamweaver.feature.the_next_sleeper",
      "name": "The Next Sleeper",
      "text": "CL33 — The Next Sleeper\nWhen an enemy escapes World of One, you may snap a Dream Thread on another enemy within 60 feet of it. The second enemy immediately faces World of One with Disadvantage on the initial save. Resolve either result normally. This costs no Action or Resonance and transfers your Concentration to the new prison on a failure. You can pass the dream once per round."
    }
  ],
  "Dream-Spore Mark": [
    {
      "source": "tianxia.tradition.spirit.mushroom_dreamwalker.feature.where_the_third_spore_falls",
      "name": "Where the Third Spore Falls",
      "text": "CL23 — Where the Third Spore Falls\nWhen an enemy gains its third Dream-Spore Mark, you may consume all three to grow a Mycelial Node in an empty space beside it for free. Until the end of your next turn, you can use Rootline Passage between that Node and any other Node within 120 feet without preparing a route."
    },
    {
      "source": "tianxia.tradition.spirit.mushroom_dreamwalker.feature.spore_murmur",
      "name": "Spore Murmur",
      "text": "CL6 — Spore Murmur\nYour spores speak directly to the target’s nerves, dreams, and soul.\nAction\nRange: 60 feet from you or a Mycelial Node\nCost: 3 Resonance\nChoose one creature. It makes a Constitution saving throw.\nFailed Save: It takes 4d8 + Wisdom modifier Poison or Psychic damage, your choice, gains one Dream-Spore Mark, and suffers one of the following Murmurs until the start of your next turn:\n- Heavy Cap: Its Speed is reduced by 15 feet.\n- Whispering Gills: It cannot take Reactions.\n- False Forest: It has Disadvantage on the next attack roll it makes.\n- Drowsing Root: It has Disadvantage on the next Wisdom saving throw it makes against one of your Spirit Awakening features.\nSuccessful Save: It takes half damage and gains no mark or Murmur.\nA mindless creature can take Poison damage but is immune to False Forest and Drowsing Root. A creature immune to poison can be affected normally by the Psychic option if it has a mind or spirit.\nHyphal Spread\nIf the target already bears two or more Dream-Spore Marks when it fails, choose one creature within 10 feet of it. That creature makes a Constitution saving throw.\nFailed Save: It gains one Dream-Spore Mark and takes Psychic damage equal to 2 × Proficiency Bonus.\nSuccessful Save: It is unaffected.\nHyphal Spread cannot bounce, chain, or trigger itself."
    }
  ],
  "Edge Momentum": [
    {
      "source": "SABERS_BASE_BATTLEFIELD_DAO_METHOD",
      "name": "Battlefield Dao Method",
      "text": "Five Saber Methods (Choose 1 When Learning Way of the Saber)\n- Battlefield Dao Method: Moving 10+ feet before a saber hit adds +PB Slashing (min +2) and generates 1 Edge Momentum (1/turn, requires open room to swing)."
    },
    {
      "source": "tianxia.talent.sabers.cleaves_hewing_entries_cruel_edges#banner_cleaving_advance",
      "name": "Banner-Cleaving Advance",
      "text": "Cleaves, Hewing Entries & Cruel Edges\nRequires: CL 5+\n- Banner-Cleaving Advance (Battleline, Bonus Action, 1 CP/Stamina): Ignore nonmagical Difficult Terrain (crowds, rubble, mud, debris) this turn and gain 1 Edge Momentum on a saber hit."
    }
  ],
  "Edict Seal": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Edict Seal",
      "text": "- Name: Edict Seal\n- Maximum: 1\n- Starting: 0\n- Gain: After a hostile creature fails a save against a technique of this Foundation, or you succeed on a save against being Charmed, Frightened or silenced by a hostile creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Seal of Final Authority\n - Golden Writ Rebuke\n - Golden Seal Bearing"
    }
  ],
  "Empty Bowl Mark": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Empty Bowl Mark",
      "text": "- Name: Empty Bowl Mark\n- Maximum: 1\n- Starting: 0\n- Gain: After a technique of this Foundation restores Hit Points or grants temporary Hit Points, after you reduce damage, or after you save against fear, hunger, deprivation or devouring.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Hunger Answers Hunger\n - Anchor Answers Need — Self\n - Anchor Answers Need — Ally\n - Share the Bowl\n - Famine Saint Intercession\n - Domain Shelter Intercession"
    }
  ],
  "Empty Mile": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Empty Mile",
      "text": "- Name: Empty Mile\n- Maximum: 1\n- Starting: 0\n- Gain: After you teleport without spending an Empty Mile, succeed on a save against a hostile creature, or spend CP on a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Nail the Horizon\n - Through the Middle\n - Lost in Transit"
    }
  ],
  "Erosion Mark": [],
  "Essence": [
    {
      "source": "tianxia.talent.harvesting_gathering.vaults_catalogues_sect_supply#essence_thread_packing",
      "name": "Essence-Thread Packing",
      "text": "Vaults, Catalogues & Sect Supply\n- Essence-Thread Packing: Bind matching Lots into a recipe packet: halves Alchemy prep time, grants +1 Alchemy Check, and curbs backlash."
    },
    {
      "source": "HARVESTING_GATHERING_BASE_SEAL_THE_ESSENCE",
      "name": "Seal the Essence",
      "text": "Seal the Essence\nProcedure (10 minutes or Short Rest)\nPreserve up to PB + key mod Lots against spoilage: 7 days (Mortal), 30 days (Foundation), 1 year (Core Formation), indefinite (Nascent Soul)."
    }
  ],
  "Execution Mark": [
    {
      "source": "tianxia.talent.axes.deep_bite_execution_mark_bite_execution#execution_mark",
      "name": "Execution Mark",
      "text": "Deep Bite & Execution Mark (Bite / Execution)\n- Execution Mark: Hitting a Bloodied foe places an Execution Mark (counts as Bite). If the marked foe heals, teleports, turns Invisible, or Disengages before your next turn, make an immediate Reaction axe attack against it with Advantage."
    }
  ],
  "Extraction Needle": [
    {
      "source": "tianxia.subpath.qi.meridian_physician.feature.draw_the_poison_on_the_first_beat",
      "name": "Draw the Poison on the First Beat",
      "text": "CL23 — Draw the Poison on the First Beat\nWhen you use Physician Bears the Pain to take an eligible affliction, you may immediately Extract Affliction from yourself for free using one Extraction Needle. If you seal it, you may Redirect Affliction from that Needle at the next creature you hit with a medical implement, without an Action. If you use Disruptive Needle on that hit, use one Constitution save for both effects."
    },
    {
      "source": "tianxia.subpath.qi.meridian_physician.feature.extract_and_redirect_affliction",
      "name": "Extract and Redirect Affliction",
      "text": "CL6 — Extract and Redirect Affliction\nYou can pull an affliction into a prepared needle, vessel, or your own meridians.\nPrepare Extraction Needles\nAfter a long rest or Full Cultivation Session, prepare a number of Extraction Needles equal to your Proficiency Bonus.\nA prepared Needle may be:\n- A physical medical needle.\n- A talisman needle.\n- A projected Qi needle.\n- Another recorded medical vessel.\nA Needle remains prepared until used or until you prepare a new set.\nExtract Affliction\nAction\nRange: Touch\nCost: 3 Qi and one Extraction Needle\nChoose one condition or affliction affecting a willing target:\n- Bleeding.\n- Blinded from bodily damage or irritants.\n- Deafened from bodily damage.\n- Disease.\n- Poisoned.\n- One poison.\n- One meridian blockage.\n- One Speed reduction.\n- One ordinary paralysis or numbness effect.\n- One identified cultivated bodily impairment.\nIf its Source CL is lower than yours:\n- Remove it from the target.\n- Seal it inside the Needle.\nIf its Source CL equals yours:\n- Make a Cultivation Check against its save DC.\n- On success, remove and seal it.\n- On failure, suppress it until the start of your next turn.\nIf its Source CL exceeds yours:\n- Make a Cultivation Check against its save DC.\n- On success, suppress it for 1 minute and seal an echo rather than the full source.\n- On failure, suppress one printed penalty until the end of the target’s next turn.\nExtract Affliction cannot fully remove at this CL:\n- A Curse.\n- Foundation Injury.\n- Hidden Injury.\n- Possession.\n- Permanent transformation.\n- Soul Damage.\n- Destroyed cultivation structure.\n- Secret Law effect.\nSealed Affliction Needle\nA Needle containing an affliction is a Tiny Cultivation Asset.\n- AC: 15\n- Hit Points: 1\n- Immunity: Poison and Psychic damage\n- Source CL: The higher of your CL or the extracted effect’s Source CL\nThe sealed affliction remains until:\n- The scene ends.\n- You safely neutralize it during 10 minutes of treatment.\n- The Needle is destroyed.\n- You implant it into another target through a feature.\nIf the Needle is destroyed before neutralization:\n- The affliction returns to the original target when it is within 60 feet and on the same plane.\n- Otherwise, it affects the nearest legal creature within 10 feet that could suffer it.\n- If no legal target exists, the affliction dissipates unless its Source Rule says it cannot.\nRedirect Affliction\nAction\nRange: Touch\nCost: 1 Qi and one Sealed Affliction Needle\nTarget: One willing creature or one unwilling creature you have successfully hit with a medical implement during the current turn\nAn unwilling target makes a Constitution saving throw.\nFailed Save: Receive the sealed affliction using its remaining duration and Source CL.\nSuccessful Save: The Needle remains sealed and is not consumed.\nRedirecting a disease, poison, curse-like injury, or hostile condition into an unwilling creature may be illegal, condemned, or forbidden by a tradition. It does not automatically receive a Daemonic tag.\nPhysician Bears the Pain\nReaction\nTrigger: An ally within 30 feet fails a saving throw against a bodily condition or would receive a meridian injury.\nCost: 2 Qi\nLimit: Once per round\nChoose one:\n- Add your Proficiency Bonus to the saving throw, potentially turning failure into success.\n- Transfer the condition or injury to yourself when you are a legal target for it.\n- Reduce its duration to the end of the ally’s next turn when its Source CL is lower than yours.\nWhen transferred to you:\n- You receive the complete effect.\n- You may not use Extract Affliction on yourself until the start of your next turn.\n- The transfer is real and cannot be used to create a closed resource loop."
    }
  ],
  "False Premise": [
    {
      "source": "tianxia.talent.illusion.impossible_premise_world_of_false_premises_grand_illusions#world_of_false_premises",
      "name": "World of False Premises",
      "text": "Impossible Premise, World of False Premises & Grand Illusions\nRequires: CL 15+\n- World of False Premises (Illusion Domain, Action, 60-ft aura, Conc 1 min, 8 CP): Enemies inside have Disadvantage Studying your illusions and take 7d8 Psychic + False Premise at the start of each turn (Wisdom save for half)."
    },
    {
      "source": "tianxia.talent.illusion.illusion_domain_court_of_false_premises_domain",
      "name": "Illusion Domain: Court of False Premises",
      "text": "Illusion Domain: Court of False Premises (Domain)\nRequires: CL 10+\nAction\nArea: 30-ft aura\nDuration: Concentration, up to 1 minute\nCost: 5 CP\n- Reshape the 30-ft court's appearance (mirrors, phantom army, false hall); allies gain +2 AC from shifting afterimages and Advantage on Stealth/Deception.\n- Enemies starting their turn inside save (Wisdom) or take 5d8 Psychic damage (7d8 CL 15), gain a False Premise, and suffer Disadvantage on Investigation/Perception inside (half damage on success)."
    }
  ],
  "Fate Tension": [
    {
      "source": "tianxia.tradition.spirit.fate_reader.feature.keep_the_discarded_die",
      "name": "Keep the Discarded Die",
      "text": "CL23 — Keep the Discarded Die\nOnce per round, when Invoke the Omen replaces an attack roll or saving throw, you may gain 1 Fate Tension to keep the displaced d20 as your new Omen die. You must still be below maximum Fate Tension after paying. You can invoke that die only for a different creature."
    },
    {
      "source": "tianxia.tradition.spirit.fate_reader.feature.omen_glimpse",
      "name": "Omen Glimpse",
      "text": "CL3 — Omen Glimpse\nYou can read one outcome before it becomes attached to an action.\nPrepare an Omen\nAfter at least 1 minute observing meaningful signs—cards, bones, stars, smoke, dreams, spirit behavior, battlefield movement, blood patterns, falling leaves, or another legal omen medium defined in this Tradition's Execution Notes—spend 1 Resonance and roll one d20. Record the result as your Omen die.\n- You can hold only one Omen die.\n- Preparing a new one replaces the old one.\n- An Omen die lasts until used, until the current scene ends, or until circumstances change so completely that the divination’s subject no longer exists.\n- If a scene begins without preparation because you were genuinely surprised, you may prepare an Omen as a Bonus Action by spending 2 Resonance and gaining 1 Fate Tension.\nInvoke the Omen\nReaction\nTrigger: A creature you can see within 60 feet makes an attack roll, ability check, saving throw, death saving throw, or Cultivation Check\nCost: 1 Resonance\nBefore the final outcome is declared, replace the d20 with your Omen die. The Omen die is then expended.\nIf the target is unwilling and the replacement would make its result worse, it may make a Charisma saving throw.\n- Failed Save: The replacement applies.\n- Successful Save: The original roll stands, but the creature becomes Resonance Marked by you and you retain the Omen die until the end of your next turn.\nOmen Limits\nAn Omen cannot replace a roll that has no d20, retroactively change a fully resolved event, or automatically override a higher-authority fixed result. A Secret Law, divine decree, artifact prophecy, tribulation law, or equal- or higher-Source-CL certainty can require a Cultivation Check."
    }
  ],
  "Faultline Mark": [
    {
      "source": "tianxia.talent.glass.polished_warning_reaction",
      "name": "Polished Warning",
      "text": "Surface & Combat Talents\n- Polished Warning (Reaction): Angle a Glass Surface when targeted for +2 AC (if it misses, place a Faultline Mark on the attacker)."
    },
    {
      "source": "tianxia.talent.glass.lens_of_the_honest_crack_bonus_action_60_ft",
      "name": "Lens of the Honest Crack",
      "text": "Precision & Utility Talents\n- Lens of the Honest Crack (Bonus Action, 60 ft): Watch one creature. Its first act before your next turn gives it a Faultline Mark."
    }
  ],
  "Favor": [
    {
      "source": "tianxia.talent.weather.shared_weather_favor_1_cp_on_sky_mantle_2_cp_at_foundation",
      "name": "Shared Weather Favor",
      "text": "- Shared Weather Favor (+1 CP on Sky Mantle, +2 CP at Foundation): Buff +1 extra willing ally (+3 allies at Foundation) within 30 feet."
    },
    {
      "source": "tianxia.subpath.qi.shugenja.feature.patron_spirit_s_favor",
      "name": "Patron Spirit’s Favor",
      "text": "CL10 — Patron Spirit’s Favor\nTrigger: You activate a Qi-powered technique carrying your Patron tag.\nCost: 2 additional Qi\nLimit: Once per turn\nChoose one Favor:\n- Empower: Add 3d8 to one damage or healing roll.\n- Overwhelm: Subtract 1d4 from the first saving throw made against the technique.\n- Widen: Increase a radius or cone by 10 feet, a line by 20 feet, or a cube’s side by 10 feet.\n- Drive: Increase one push, pull, lift, or forced movement by 10 feet.\n- Shelter: One willing creature affected by or within 10 feet of the origin gains Temporary Hit Points equal to twice your Proficiency Bonus.\nFavor applies once per activation."
    }
  ],
  "Field Pill": [
    {
      "source": "tianxia.subpath.qi.alchemical_cultivator.feature.medicine_in_the_smoke",
      "name": "Medicine in the Smoke",
      "text": "CL23 — Medicine in the Smoke\nWhen you release a Smoke Pill, you may crush a prepared Field Pill into it. Each willing ally in the cloud receives that recipe immediately. Choose one recipient for Mastered Purification. If you use Flawless Batch, the maximized roll applies to every recipient."
    },
    {
      "source": "tianxia.subpath.qi.alchemical_cultivator.feature.quick_brew",
      "name": "Quick Brew",
      "text": "CL6 — Quick Brew\nLearn one additional Common Field Pill Recipe.\nQuick Brew Field Pill\nAction\nCost: 2 Qi\nCreate one Field Pill using a known Common Recipe.\nThe pill:\n- Requires your alchemical implement.\n- Expires after 1 hour.\n- Does not count against the batch prepared through Pill Master.\n- Has no resale value.\n- Cannot be used as an ingredient to create another item.\nYou may hold a number of Quick Brew pills equal to your Proficiency Bonus.\nCreating another beyond this limit destroys the oldest Quick Brew pill.\nRemote Administration\nWhen your alchemical implement is a bound Domain Armament, you may administer a Field Pill to a willing, Unconscious, or Incapacitated creature within 5 feet of the implement.\nThe creature must be a legal target and have a body capable of receiving the pill."
    }
  ],
  "Final Riddle": [
    {
      "source": "tianxia.subpath.qi.puzzle_cultivator.feature.palace_of_the_final_riddle",
      "name": "Palace of the Final Riddle",
      "text": "CL18 — Palace of the Final Riddle\nAction\nRange: 90 feet\nArea: 30-foot-radius, 30-foot-high cylinder\nDuration: 1 minute\nConcentration: Required\nCost: 8 Qi\nLimit: Once per scene\nA shifting palace, board, labyrinth, archive, court, lockwork world, or geometric impossibility overlays the area. The Palace is a Puzzle Formation with one central Riddle Core and four visible Clue Nodes.\nRiddle Core\n- AC: Your Cultivation Save DC\n- Hit Points: 10 × your CL\n- Resistance: All damage until at least one Clue Node is solved or destroyed\n- Immunity: Poison and Psychic damage\n- Source CL: Your CL\nClue Nodes\nEach Node represents one Method: Observe, Infer, Test, or Contradict.\n- AC: Your Cultivation Save DC\n- Hit Points: 4 × your CL\n- Resistance: Bludgeoning, Piercing, and Slashing from noncultivated attacks\n- Immunity: Poison and Psychic damage\n- Source CL: Your CL\nA creature adjacent to a Node may use an Action and the Node’s Method.\n- Success: The Node is solved and becomes inactive.\n- Success by 5 or more: It is solved, and every ally in the Palace gains Advantage on its next Solve attempt.\n- Failure: The creature takes 4d8 Force or Psychic damage and is moved 10 feet to a legal space chosen by the Palace.\nDestroying a Node also makes it inactive, but causes 2d8 Force damage to every creature within 10 feet.\nEnter the Palace\nWhen a hostile creature enters for the first time during a turn or starts there, it makes an Intelligence saving throw.\n- Failed Save: Gain one unresolved Final Riddle for each active Clue Node, maximum four.\n- Successful Save: Gain one Final Riddle of your choice until the start of its next turn.\nEach unresolved Final Riddle imposes one stage:\n1. Lost Roads: Speed halved; no willing teleportation, phasing, or remote origins.\n2. Broken Sequence: No Reactions; cannot repeat the same named technique on consecutive turns.\n3. Closed Meridians: Cannot recover Cultivation Points and cannot spend more than PB during one turn.\n4. The Unanswered Heaven: Complete Cultivation Suppression under the shared rule.\nA creature with fewer than four Riddles suffers only the first stages equal to its count. A creature always retains ordinary movement, speech, perception, and the ability to take the Solve action unless another effect removes them.\nSolve a Final Riddle\nA creature may use its Action and choose one active Clue Node’s Method.\n- Success: Remove one Final Riddle from itself and count one success toward solving that Node.\n- Success by 5 or more: Remove two Final Riddles and solve that Node immediately.\n- Failure: It gains one additional Final Riddle, maximum four.\nA creature can also earn a true clue by observing another creature solve a Node, identifying a repeated Palace behavior, or using an explicit Puzzle, Divination, Strategy, Formation, Name, Karma, or Conceptual authority.\nEffect of Solved Nodes\nFor every inactive Clue Node:\n- The maximum Final Riddles a creature can bear decreases by one.\n- Every creature immediately removes one Final Riddle of its choice.\n- The Riddle Core loses resistance against all damage.\nWhen all four Nodes are inactive, the Palace ends.\nMaster Key\nA creature that solved a Logic Lock through a success by 5 or more during the current scene, possesses an authorized Key you named when creating the Palace, or has already solved one Clue Node may use a Bonus Action once per turn to grant itself or one creature it can see Advantage on a Solve attempt.\nLeaving the Palace\nLeaving the area does not count as solving the Puzzle. At the end of a creature’s turn after it leaves and remains outside:\n- Remove one Final Riddle.\n- Repeat until all Riddles are gone on later turns.\nIf the creature re-enters before all Riddles are removed, its remaining Riddles return to full effect.\nPuzzle, Not Seal\nThe Palace does not create direct Seal Pillars, chains, or an unconditional binding. Every stage is encoded through visible, interactable logic. Destruction is possible, but understanding the Formation is usually faster than overpowering it."
    },
    {
      "source": "tianxia.subpath.qi.puzzle_cultivator.feature.four_rooms_one_key",
      "name": "Four Rooms, One Key",
      "text": "CL33 — Four Rooms, One Key\nWhen you open the Palace of the Final Riddle, raise a free Puzzle Wall beside each Clue Node. The walls share the Palace’s duration and Concentration. Solving a Final Riddle opens a permanent 5-foot passage of the solver’s choice in the matching wall. When a Node falls or is solved, its wall vanishes. You may teleport each willing ally adjacent to that Node to an open space beside any active Node."
    }
  ],
  "Firefly": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Firefly",
      "text": "- Name: Firefly\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Firefly when you use your seated Wheel’s Move (Share the Beat or Still the Mind), hit a hostile creature with a technique of this Foundation or see an ally within 60 feet drop to 0 Hit Points. Refresh a light you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Third Light\n - Walk Beside Me\n - Mourners' Fire"
    }
  ],
  "First Water": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "First Water",
      "text": "- Name: First Water\n- Maximum: 1\n- Starting: 0\n- Gain: After you spend Stamina, Qi or Resonance on an ability, or restore Hit Points to an ally. Healing from Cup Both Hands counts. Cross the Channels cannot refill the well.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Break the Crust\n - Cup Both Hands\n - Cross the Channels"
    }
  ],
  "Flash-Drawn Talisman": [],
  "Fold": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Fold",
      "text": "- Name: Fold\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Sink the Heel or Tiger's Mark), start your turn within 5 feet of a hostile creature, or have a hostile creature miss you in melee.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Clip the Reach\n - Prayer Cut"
    }
  ],
  "Forge Mark": [
    {
      "source": "BLACKSMITH_BASE_TEMPER_THE_TOOL",
      "name": "Temper the Tool",
      "text": "Core Forge Responses (Spend 1 Forge Mark)\n- Temper the Tool (Bonus Action): Next tool check with the workpiece has Advantage."
    },
    {
      "source": "tianxia.talent.blacksmith.spirit_listening_tap_weapon_birth_preparation_sect_armorer_s_ledger#sect_armorer_s_ledger",
      "name": "Sect Armorer's Ledger",
      "text": "- Sect Armorer's Ledger: After a Long Rest, maintain PB + key mod items: they ignore mundane wear and begin the first fight with 1 free Forge Mark."
    }
  ],
  "Fount of Life": [
    {
      "source": "tianxia.talent.life.fount_of_life",
      "name": "Fount of Life",
      "text": "- Fount of Life: Bank Mend the Pulse healing inside yourself (max 10 × CL, lasts until Long Rest); Action Touch releases any amount at once."
    }
  ],
  "Fracture Mark": [
    {
      "source": "TAL_ICE_MIRROR_SLICK_FLOOR",
      "name": "Mirror-Slick Floor",
      "text": "- Mirror-Slick Floor: Enemies gaining a Fracture Mark by stepping on your Lattice save (Dexterity) or fall Prone (Advantage if moving half Speed or less)."
    },
    {
      "source": "tianxia.talent.ice.bitter_edge_bonus_action_touch_1_min_1_cp",
      "name": "Bitter Edge",
      "text": "- Bitter Edge (Bonus Action, Touch, 1 min, 1 CP): Coat a weapon/unarmed strike: +PB Cold/Piercing (1/turn) and places a Fracture Mark if target stands on your Lattice."
    }
  ],
  "Fulfillment Mark": [
    {
      "source": "tianxia.subpath.qi.oath_ledger_cultivator.feature.the_beneficiary_collects",
      "name": "The Beneficiary Collects",
      "text": "CL23 — The Beneficiary Collects\nWhen you spend a Breach Mark, the obligation’s beneficiary may receive Honored Performance or Granted Passage alongside the sanction. If the beneficiary bears a Fulfillment Mark for that same obligation, it may instead spend that Mark to make one immediate attack against the breacher with Advantage."
    },
    {
      "source": "tianxia.subpath.qi.oath_ledger_cultivator.feature.every_signature_stands",
      "name": "Every Signature Stands",
      "text": "CL33 — Every Signature Stands\nDuring Heaven as Witness, choose one accepted Battlefield Covenant for Heavenly Confirmation. Apply Confirmation separately to every party to that Covenant in the field, choosing each result. Once per fight, four willing parties who each bear a Fulfillment Mark for that Covenant may pool one Mark apiece to qualify one of them for Final Witness."
    }
  ],
  "Funeral Ash": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Funeral Ash",
      "text": "- Name: Funeral Ash\n- Maximum: 1\n- Starting: 0\n- Gain: After you deal damage with a technique of this Foundation that leaves a hostile creature below its maximum Hit Points, a hostile creature deals Fire, Poison or Necrotic damage to you, or a hostile creature drops to 0 Hit Points.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Ash-Returning Strike\n - Red Lotus Cautery\n - Ash-Veil Mercy"
    }
  ],
  "Furnace Heat": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Furnace Heat",
      "text": "- Name: Furnace Heat\n- Maximum: 1\n- Starting: 0\n- Gain: After you resolve a technique of this Foundation you paid at least 1 CP for.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Banked Furnace Expenditure\n - Furnace Vent Guard\n - Jade Furnace Release"
    },
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Furnace Heat",
      "text": "- Name: Furnace Heat\n- Maximum: 1\n- Starting: 0\n- Gain: Spend CP on a technique of this Foundation, take damage from your own technique of this Foundation, or take fire damage from a hostile creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Banked Coals\n - Furnace Guard\n - Venting Strike"
    }
  ],
  "Gale Momentum": [
    {
      "source": "tianxia.subpath.qi.saber_wind_cultivator.feature.ride_the_crescent",
      "name": "Ride the Crescent",
      "text": "CL23 — Ride the Crescent\nWhen Cutting Through the Crowd returns Gale Momentum, you may spend it immediately to move up to 15 feet without provoking Opportunity Attacks. You may then pull one enemy within 20 feet up to 15 feet toward you."
    },
    {
      "source": "tianxia.subpath.qi.saber_wind_cultivator.feature.turn_at_the_hundredth_step",
      "name": "Turn at the Hundredth Step",
      "text": "CL33 — Turn at the Hundredth Step\nAfter Hundred-Step Saber Procession, you may spend 1 Gale Momentum per enemy you missed to retrace your route without provoking. Attack each paid-for enemy once as you pass it. A hit on the return deals an extra 6d10 Slashing damage and may deliver the Procession’s technique for free. The return grants no Momentum."
    }
  ],
  "Glass Reflection": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Glass Reflection",
      "text": "- Name: Glass Reflection\n- Maximum: 1\n- Starting: 0\n- Gain: Spend CP on a technique of this Foundation, succeed on a save against illusion, charm or fear, or take psychic or radiant damage from a hostile creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Shatter-Guard\n - Clear-Heart Rebuke\n - Transparent Witness"
    }
  ],
  "Glaze": [
    {
      "source": "foundation.cracked_jade_vessel.refined_glaze_the_break",
      "name": "Refined: Glaze the Break",
      "text": "Features\n - Refined: Glaze the Break: After resolving Tip the Vessel, regain Hit Points equal to your Proficiency Bonus."
    },
    {
      "source": "tianxia.subpath.qi.kiln_cultivator.feature.glazed_reinforcement",
      "name": "Glazed Reinforcement",
      "text": "CL6 — Glazed Reinforcement\nLearn one additional Formula. After preparing Vessels, apply one Glaze to up to two. At CL14, glaze up to three. A vessel bears one Glaze.\n- Jade Glaze: Healing or Temporary Hit Points increase by PB.\n- Iron Glaze: Either AC +4 and HP become CL, or an activation granting Resistance, reduction, or THP also grants +1 AC until your next turn.\n- Ember Glaze: If it deals damage, add 1d6 Fire to one damage roll.\n- Frost Glaze: One damaged creature’s Speed is reduced by 10 feet until your next turn, once per activation.\n- Spirit Glaze: Range +30 feet or radius +5 feet.\n- Cracked Glaze: An Action activation becomes a Bonus Action; afterward you take 1d6 irreducible Force damage. Does not alter Reactions."
    }
  ],
  "Glazed Vessel": [
    {
      "source": "tianxia.subpath.qi.kiln_cultivator.feature.fired_twice",
      "name": "Fired Twice",
      "text": "CL23 — Fired Twice\nWhen you spend a glazed Vessel on Emergency Vessel, you may also activate its Formula with its Glaze for free. The protected creature serves as the origin. If the Formula requires a trigger, the same event must qualify for both uses."
    }
  ],
  "Glow": [
    {
      "source": "RADIANCE_BASE_GLOW",
      "name": "Glow",
      "text": "Radiance Training & Glow\n- Glow (Bonus Action, 0 CP): Cause yourself, a weapon, or a touched object to shed Bright Light (20 ft) and Dim Light (+20 ft) for 10 minutes; end or dim it freely."
    }
  ],
  "Go Stone": [
    {
      "source": "tianxia.subpath.qi.go_stone_cultivator.feature.place_stone",
      "name": "Place Stone",
      "text": "CL3 — Place Stone\nBonus Action\nRange: 60 feet\nCost: 1 Qi\nDuration: 1 hour\nPlace one Black or White Go Stone in an unoccupied space on a stable surface.\nYou may maintain a number of Go Stones equal to your Proficiency Bonus.\nCreating another beyond this maximum removes one Stone of your choice.\nGo Stone Statistics\n- Size: Tiny\n- AC: 14\n- Hit Points: 2 × your Qi Cultivation CL\n- Resistance: Bludgeoning, Piercing, and Slashing\n- Immunity: Poison and Psychic damage\n- Source CL: Your CL\nA Stone:\n- Occupies no space.\n- Does not provide Cover.\n- Cannot be moved by ordinary wind or incidental contact.\n- May be picked up by a creature using an Action after succeeding on a Strength check against your Cultivation Save DC.\n- Is destroyed if carried more than 60 feet from every other Stone you control.\nBlack Stone Pressure\nA hostile creature treats spaces within 5 feet of a Black Stone as difficult terrain.\nThe first time during each turn that a hostile creature crosses a Board Line connected to a Black Stone, reduce its remaining Speed by 5 feet.\nA creature can suffer this reduction once per turn.\nWhite Stone Opening\nAn ally within 5 feet of a White Stone gains +1 AC against Opportunity Attacks.\nThe first time during each turn that an ally crosses a Board Line connected to a White Stone, it may move 5 feet without provoking Opportunity Attacks.\nA creature can receive this movement once per turn.\nRead the Board\nWhile at least two Stones remain active, you know:\n- The location of every Stone.\n- Whether a creature is standing within 5 feet of one.\n- Whether a Board Line has been crossed.\n- Whether one of your closed boundaries has been entered or exited.\nRead the Board does not identify a concealed creature unless another sense could perceive it."
    }
  ],
  "Grace Imprint": [
    {
      "source": "tianxia.talent.karma.shared_merit_bonus_action_60_ft_1_cp_1_grace",
      "name": "Shared Merit",
      "text": "- Shared Merit (Bonus Action, 60 ft, 1 CP + 1 Grace): Spend a Grace Imprint so both the target and another willing ally within 30 ft gain PB + key mod Temp HP (+PB if linked by Red Thread)."
    },
    {
      "source": "TAL_KARMA_RECORD_THE_DEED",
      "name": "Record the Deed",
      "text": "Record the Deed\nReaction\nRange: 60 ft (120 ft in Court, 300 ft Incarnation)\nTrigger: Witness a meaningful Cause within range\nUse Limit: Once per round\nPlace 1 Debt Imprint (harm, betrayal, oath-breaking, theft, cruelty) or 1 Grace Imprint (healing, protection, rescue, loyalty, mercy) on the responsible creature."
    }
  ],
  "Grave Debt": [
    {
      "source": "tianxia.tradition.spirit.soul_warden_necromancer.feature.soul_harvest",
      "name": "Soul Harvest",
      "text": "CL6 — Soul Harvest\nYou can catch a fragment at the moment a meaningful soul sheds residue.\nReaction\nTrigger: A meaningful creature dies within 30 feet, an undead or spirit is destroyed within 30 feet, or a willing spirit within 30 feet deliberately gives you a fragment\nCost: 1 Resonance\nCreate one Soul Fragment from the triggering source, subject to your maximum.\nThe fragment is Consensual if freely given, Unclaimed if the complete soul has already departed and no lawful custody contests it, or Coerced if the source resists or you obstruct departure.\nUnwilling Source\nIf a spirit or soul remains present and unwilling, it makes a Charisma saving throw.\n- Failed Save: You capture one fragment, not the complete soul. If the source is meaningful and nonhostile or helpless, gain 1 Grave Debt.\n- Successful Save: You gain no fragment, but learn whether the soul is departing, claimed, reincarnating, concealed, or bound by another effect.\nA creature at least 5 Source CL lower than you that dies after being damaged by you cannot prevent collection of ordinary residue, but this still does not grant custody of its complete soul.\nFragment Uses\nAs a Bonus Action, spend one Soul Fragment for one benefit:\n- Recover Resonance equal to half your Proficiency Bonus, rounded up. You can do this only once per scene.\n- Gain Advantage on one Soul Gaze, Speak with the Dead, or Cultivation Check involving death, undead, or the fragment’s source.\n- Cause one specter Asset you control to regain Hit Points equal to 5 × Proficiency Bonus.\n- Prevent one spirit or soul within 30 feet from becoming spiritually concealed until the start of your next turn; an equal- or higher-Source-CL creature may resist with a Charisma saving throw.\nSpending a fragment releases or consumes the residue according to the declared use. Consuming a Coerced fragment for personal recovery without necessity gains 1 Grave Debt."
    },
    {
      "source": "tianxia.tradition.spirit.soul_warden_necromancer.feature.soul_drain_and_death_custody",
      "name": "Soul Drain and Death Custody",
      "text": "CL14 — Soul Drain and Death Custody\nYou can draw spiritual vitality from a living soul or collapse the animating residue of an undead creature.\nAction\nRange: 30 feet\nCost: 6 Resonance\nChoose one creature. It makes a Constitution saving throw. A spirit, incorporeal undead, possessed creature, or creature bearing your Resonance Mark may use Charisma instead if that bonus is higher.\nFailed Save: The target takes 6d8 + Wisdom modifier Necrotic or Psychic damage, your choice. Until the end of its next turn, it cannot regain Hit Points or restore Cultivation Points. If it is a spirit or undead, it also cannot become incorporeal, possess another creature, or return to a prepared vessel during that time.\nSuccessful Save: It takes half damage and cannot become spiritually concealed until the start of your next turn.\nCapture at the Brink\nIf Soul Drain reduces a qualifying hostile creature to 0 Hit Points, choose one:\n- Create one Soul Fragment without using your Reaction.\n- Stabilize the creature and place its departing residue under Death Custody until the end of the scene.\nA creature under Death Custody does not die, depart, reincarnate, become undead, or have its soul seized by an ordinary lower-Source-CL effect while custody remains. It is stable at 0 Hit Points. You must choose one outcome before the scene ends:\n- Release it to die or depart normally.\n- Permit legal healing.\n- Transfer custody to a willing healer, funerary authority, or prepared vessel.\n- Attempt a lawful interrogation through Speak with the Dead if death occurs.\n- Convert the residue into a Coerced Soul Fragment, gaining 1 Grave Debt unless necessary to prevent a greater spiritual catastrophe.\nEqual- or higher-authority death claims, divine custody, Secret Laws, Samsara, or artifacts can contest Death Custody with Source CL and their printed procedures.\nWarden’s Reversal\nAs a Reaction when an ally within 30 feet would have its soul displaced, consumed, trapped, or converted into an undead manifestation, spend one Soul Fragment. The ally gains Advantage on the relevant save. If no save exists, it makes a Charisma saving throw against the effect’s save DC. On success, delay the effect until the end of the ally’s next turn, allowing escape, healing, Exorcism, or another intervention."
    }
  ],
  "Grave Mark": [
    {
      "source": "tianxia.talent.death.harvest_the_fallen_grave_tax_ghostly_retinue#harvest_the_fallen",
      "name": "Harvest the Fallen",
      "text": "Harvest the Fallen, Grave Tax & Ghostly Retinue\n- Harvest the Fallen (Reaction, 60 ft, Trigger: Creature drops to 0 HP or dies, 2 CP): Regain PB CP, heal a servant 2 × CL HP, move a servant its Speed, or place a Grave Mark."
    },
    {
      "source": "tianxia.talent.death.grave_chill_mark_for_the_grave_withering#mark_for_the_grave",
      "name": "Mark for the Grave",
      "text": "Grave Chill & Mark for the Grave (Withering)\n- Mark for the Grave (Bonus Action, 60 ft, Conc 1 min, 2 CP): Place a Grave Mark: add +PB to the first Necrotic damage roll from you or your servants each turn, and Disadvantage on death saves."
    }
  ],
  "Gravebeat": [
    {
      "source": "tianxia.tradition.spirit.thrum_of_the_grave.feature.gravebeat",
      "name": "Gravebeat",
      "text": "CL3 — Gravebeat\nYou begin the rhythm that every corpse remembers.\nBonus Action\nCost: 1 Resonance\nDuration: The scene\nWhile Gravebeat persists:\n- You know the direction and broad category of corpses, undead, dying creatures, grave-soil, active death magic, and death-haunted objects within 30 feet, unless blocked by higher concealment.\n- Once per turn when you deal Psychic or Necrotic damage to a Resonance Marked hostile creature, add your Proficiency Bonus to the damage.\n- When a hostile creature within 30 feet becomes Bloodied or is reduced to 0 Hit Points, you may place a Resonance Mark on one hostile creature within 10 feet of it without using an action.\n- Your footsteps, weapon impacts, heartbeat, voice, drum, bell, staff, or another chosen rhythm become spiritually audible to creatures you can spiritually perceive.\nGravebeat ends if you dismiss it or become Unconscious. Silence does not automatically end it unless the silence explicitly suppresses spiritual or Resonant techniques.\nHear the Burial\nAs an Action while Gravebeat persists, choose one corpse, grave, battlefield feature, or death-haunted object within 30 feet and spend 1 Resonance. Learn one of the following:\n- approximate time and manner of death;\n- whether the soul departed, remains, was taken, was consumed, was trapped, or cannot be determined;\n- the direction of the strongest creature or effect involved in the death;\n- whether the death was ordinary, cursed, sacrificial, possessed, divine, artifact-caused, tribulation-caused, or otherwise unusual.\nThis is diagnosis, not corpse testimony. It does not create dialogue or summon the dead."
    }
  ],
  "Great Calamity Pattern": [
    {
      "source": "tianxia.subpath.qi.calamity_devouring_tribulation_vessel.feature.walking_apocalypse",
      "name": "Walking Apocalypse",
      "text": "CL18 — Walking Apocalypse\nBonus Action\nDuration: 1 minute\nCost: 10 Qi\nLimit: Once per scene\nFor the duration:\n- Gain Resistance to Acid, Cold, Fire, Force, Lightning, Necrotic, Radiant, and Thunder damage.\n- Gain two Overflow Calamities at the start of each turn. They disappear at the end of that turn.\n- Devour the Blow may trigger twice per round from different events.\n- Consume the Price may spend up to two Calamities per turn.\n- Release Calamity Pattern costs 2 less Qi, minimum 1.\n- Eat the Heavenly Decree does not require spending a Calamity once per round.\n- Your body radiates a 15-foot calamity aura.\nCalamity Aura\nA hostile creature makes a Dexterity or Constitution saving throw, your choice when it enters or starts its turn in the aura.\nOn failure:\n- 4d8 damage of a Calamity Type you hold.\n- Apply one recorded minor secondary effect until the start of its next turn.\nOn success:\n- Half damage.\nA creature is affected once per turn.\nDevour the Tribulation Whole\nOnce during the activation, target one active calamity, field, tribulation, curse-sentence, catastrophic Formation, or hostile area effect within 120 feet.\nMake a Cultivation Check against its effect DC.\nYou have Advantage if:\n- You already hold a Calamity from that effect.\n- You have suffered it during the scene.\n- Its Source CL is lower than yours.\nOn success:\n- End the effect if its Source CL is lower than yours.\n- Suppress it for 1 minute if equal.\n- Suppress one major component for 1 round if higher.\n- Gain a Great Calamity Pattern from it.\nOn failure:\n- The effect remains.\n- You become its target or center when legally possible.\n- You take 8d10 damage of its principal type or Force damage if none.\nBecome the Next Tribulation\nAfter successfully devouring a Great Calamity, you may retain its Pattern indefinitely instead of until a long rest.\nYou can retain one permanent Great Pattern.\nReleasing it:\n- Costs 8 Qi.\n- Deals 10d8 damage.\n- Uses the original broad area type and one major secondary effect.\n- May impose Prone, Stunned until the start of your next turn, reaction denial, flight suppression, teleportation suppression, Cultivation Point loss equal to your Proficiency Bonus, or another secondary effect of equivalent authority.\nAfter release, the permanent Great Pattern becomes unavailable until you survive another Great Calamity or complete a long rest while exposed to a meaningful natural disaster.\nWalking Apocalypse does not grant permanent ownership of a Secret Law, true heavenly mandate, or artifact-exclusive property merely because you devoured one expression of it."
    }
  ],
  "Growth Mark": [
    {
      "source": "TAL_VERDANT_GROWTH_FEED_THE_ROOT#feed",
      "name": "Feed the Root",
      "text": "- Feed the Root (Passive, 1/turn): Place a Growth Mark near a Living Claim to gain 1 Root Feed."
    },
    {
      "source": "TAL_VERDANT_GROWTH_FEED_THE_ROOT",
      "name": "Feed the Root",
      "text": "Sow Living Claim & Feed the Root\n- Feed the Root (Passive, 1/turn): Place a Growth Mark near a Living Claim to gain 1 Root Feed."
    }
  ],
  "Guarding Iron": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Guarding Iron",
      "text": "- Name: Guarding Iron\n- Maximum: 1\n- Starting: 0\n- Gain: After a hostile creature damages you while an ally is within 30 feet of you, or damages your protected subject within 30 feet of you.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Iron Oath Guard\n - Oath-Mark Strike\n - Stand-Fast Witness"
    }
  ],
  "Harmony": [
    {
      "source": "tianxia.talent.music.choruses_echoes_counter_harmonies#disruptive_harmony",
      "name": "Disruptive Harmony",
      "text": "Choruses, Echoes & Counter-Harmonies\nRequires: CL 5+\n- Disruptive Harmony (Reaction when enemy within 60 ft casts/activates a technique, 2 CP): Force a Con or Wis save (target's choice) or suffer 3d8 Psychic/Thunder and Disadvantage on its attack/Concentration roll (or allies gain Advantage on saves vs that technique)."
    },
    {
      "source": "tianxia.talent.drain.capacity_without_harmony",
      "name": "Capacity Without Harmony",
      "text": "Capacity Without Harmony\nNo action\nRange: Self\nCost: 1 Stolen Pulse and 8 additional HP\nUse Limit: Once per Short Rest\nPull up to PB Cultivation Points from one of the source’s pools, capped by your missing Chakra Points, and regain that many Chakra Points. If you take fewer than PB, you may make up the difference from your marrow, regaining the balance up to your maximum and becoming Dazed until the end of your next turn."
    }
  ],
  "Heart Aspect": [],
  "Heave": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Heave",
      "text": "- Name: Heave\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Sink the Heel or Share the Beat), roll Initiative, take damage from a hostile creature, or see an ally within 30 feet fall Prone.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of combat\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Over My Shoulder\n - Under the Yoke"
    }
  ],
  "Heaven's Notice": [
    {
      "source": "authority/bible/02_aspects_of_the_dao/24_fate.md",
      "name": "Heaven's Notice",
      "text": "- Heaven's Notice: Changing a natural 1 or 20, preventing 0 HP, flipping a visible d20 outcome, tampering with names/breakthroughs/tribulations, or using Nascent Soul/Secret Fate talents adds 1 Heaven's Notice—drawing imperial astrology, karmic debt, or harsher tribulations."
    }
  ],
  "Heavenly Integrity": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Heavenly Integrity",
      "text": "- Name: Heavenly Integrity\n- Maximum: 1\n- Starting: 0\n- Gain: A hostile creature damages you and you remain conscious.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Integrity Guard\n - Integrity Rejection\n - Integrity Strike"
    }
  ],
  "Heavy-Gold Pulse": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Heavy-Gold Pulse",
      "text": "- Name: Heavy-Gold Pulse\n- Maximum: 1\n- Starting: 0\n- Gain: After a hostile creature damages you, you make a Strength or Constitution save against one, or you hit one within 5 feet with a technique of this Foundation after it damaged, moved or imposed a condition on you since the start of your previous turn.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Heavy-Gold Guard\n - Heavy-Gold Rebuke\n - Refuse Heaven-Lock"
    }
  ],
  "Held Breath": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Held Breath",
      "text": "- Name: Held Breath\n- Maximum: 1\n- Starting: 0\n- Gain: At the end of your turn if you moved less than 5 feet that turn. Forced movement and teleportation do not count.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Stitch the Hem\n - Read the String\n - Narrow the World"
    }
  ],
  "Honeycomb": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Honeycomb",
      "text": "- Name: Honeycomb\n- Maximum: 1\n- Starting: 0\n- Gain: In combat, gain 1 Honeycomb when you use your seated Wheel’s Move (Share the Beat or Halt) or a technique of this Foundation heals an ally or reduces damage to one. Refresh a comb you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Pass the Spoon\n - Guard Bees"
    }
  ],
  "Impurity": [
    {
      "source": "foundation.true_blackblood_physique_v0_2C.perfected_self_owned_impurity",
      "name": "Perfected: Self-Owned Impurity",
      "text": "Features\n - Perfected: Self-Owned Impurity: Black veins spread from your feet through the ground and beat in time with your heart. Once per long rest, as a Bonus Action, gain temporary Hit Points equal to your Cultivation Level + your Path key ability modifier. For 1 minute, gain 1 Blackblood Pressure at the start of each of your turns, maximum 1, even when you are not Bloodied. Each hostile creature starting its turn within 20 feet of you makes a Constitution save against your technique save DC. On a failure it takes one d6 of Necrotic damage per point of your Proficiency Bonus and cannot regain Hit Points until the start of its next turn."
    },
    {
      "source": "tianxia.talent.hunger.marrow_furnace_pulse_mantle",
      "name": "Marrow-Furnace Pulse",
      "text": "- Marrow-Furnace Pulse (Mantle): Once per turn when spending CP during Mantle, gain PB Temp HP (or +PB damage with Demon-Beast Satiety for +1 Impurity at end)."
    }
  ],
  "Incense Dose": [
    {
      "source": "tianxia.subpath.qi.incense_cultivator.feature.layered_fragrance",
      "name": "Layered Fragrance",
      "text": "CL10 — Layered Fragrance\nBonus Action\nRequirement: You have an active Incense Cloud\nCost: 2 Qi and expend one prepared Incense Dose\nAdd a second Formula you know to the active cloud.\nBoth Formulas:\n- Share the same center, radius, duration, and Concentration.\n- Resolve independently.\n- Do not duplicate the same named bonus or penalty.\nYou may maintain two Formulas in one cloud.\nFragrance Reaction\nOnce per turn, after a creature inside your cloud succeeds or fails on a saving throw against one of its Formulas, choose one reaction of atmosphere:\n- Move the cloud’s center 10 feet.\n- Move one willing creature in the cloud 5 feet without provoking Opportunity Attacks.\n- Grant one ally Temporary Hit Points equal to your Proficiency Bonus.\n- Reduce one hostile creature’s Speed by 5 feet until the start of your next turn.\n- Reveal the direction of one concealed creature affected by the cloud until the start of your next turn.\nCoercive Fragrance\nWhen a hostile creature fails a save against Calming Sandalwood or Dreaming Jasmine, spend 2 Qi to impose one additional effect until the start of your next turn:\n- It cannot willingly move closer to you.\n- It cannot target one creature you designate with a hostile attack.\n- It must speak at no more than a whisper.\n- It cannot take the Dash action.\n- It cannot knowingly tell a deliberate factual lie.\nCoercive Fragrance is supernatural influence and may be illegal, forbidden, or condemned in many regions. It is not mechanically Daemonic unless another rule gives it that tag."
    },
    {
      "source": "tianxia.subpath.qi.incense_cultivator.feature.foundational_incenses",
      "name": "Foundational Incenses",
      "text": "CL3 — Foundational Incenses\nLearn three Formulas from the list below.\nYou learn one additional Formula at CL6 and all Formulas at CL14.\nBurn Incense\nBonus Action\nRange: 30 feet\nArea: 10-foot-radius sphere\nDuration: 1 minute\nConcentration: Required\nCost: Expend one prepared Incense Dose\nCreate a cloud centered on one legal point or burner.\nYou may maintain one Incense Cloud at a time.\nThe cloud:\n- Is Lightly Obscured unless a Formula says otherwise.\n- Passes through openings large enough for smoke.\n- Cannot pass through an airtight barrier.\n- Can be dispersed by a feature explicitly removing smoke, mist, or airborne Qi.\nCalming Sandalwood\nAffects: Breathing creatures and spirits\nAllies you choose in the cloud gain Advantage on saving throws against Charmed and Frightened.\nA hostile creature beginning its turn in the cloud makes a Wisdom saving throw.\nFailed Save:\n- Subtract 1d4 from its first hostile attack roll before the start of its next turn.\nSuccessful Save:\n- No hostile penalty.\nRevealing Camphor\nAffects: Breathing creatures, spirits, and supernatural traces\nInside the cloud:\n- Invisible spirits and possessing entities leave visible outlines.\n- Visual Illusions visibly flicker.\n- Active poison, disease, curse, Corruption, or possession leaves a visible discoloration.\n- A creature attempting to Hide subtracts 1d4 from its check.\nAn effect whose Source CL is lower than yours is revealed automatically.\nAgainst an equal or higher Source CL, make a Cultivation Check against its save DC.\nOn failure, you know something is concealed but not its exact nature.\nBitter Smoke\nAffects: Breathing creatures\nA hostile creature makes a Constitution saving throw when it:\n- Enters the cloud for the first time during a turn.\n- Starts its turn inside the cloud.\nA creature is affected once per turn.\nFailed Save:\n- 2d6 Poison damage.\n- Speed reduced by 10 feet until the start of its next turn.\nSuccessful Save:\n- Half damage.\n- Speed reduced by 5 feet until the start of its next turn.\nDamage becomes:\n- 3d6 at CL11.\n- 4d6 at CL17.\nA creature that does not breathe is immune to Bitter Smoke unless another feature spiritualizes it.\nLotus Focus\nAffects: Breathing creatures and spirits\nAllies you choose gain:\n- +1 to Concentration saving throws.\n- +1 to Cultivation Checks.\n- Advantage on checks made to meditate, analyze Qi, maintain a ritual, or resist distraction.\nA creature cannot benefit from multiple Lotus Focus clouds.\nDreaming Jasmine\nAffects: Breathing creatures and spirits capable of dream, imagination, or subjective experience\nA hostile creature starting its turn in the cloud makes a Wisdom saving throw.\nFailed Save:\n- Subtract 1d6 from its next attack roll or Cultivation Check before the start of its next turn.\n- It cannot take Reactions until the start of its next turn.\nSuccessful Save:\n- Subtract 1d4 from its next attack roll before the start of its next turn.\nA mindless entity incapable of dream or subjective experience is immune unless another feature gives it a dream-state.\nMourning Myrrh\nAffects: Spirits, Undead, Possessing Entities, and breathing creatures\nAllies you choose gain Advantage on saving throws against possession, soul displacement, and fear caused by spirits or the dead.\nA hostile Spirit, Incorporeal creature, Possessing Entity, or Undead starting its turn in the cloud makes a Charisma saving throw.\nFailed Save:\n- 2d6 Radiant or Psychic damage.\n- It cannot possess another creature until the start of its next turn.\nSuccessful Save:\n- Half damage."
    }
  ],
  "Infusion Cup": [
    {
      "source": "tianxia.subpath.qi.tea_sage_cultivator.feature.a_second_steeping",
      "name": "A Second Steeping",
      "text": "CL23 — A Second Steeping\nWhen you spend an Infusion Cup on Corrective Pour, the recipient also drinks the cup without using an action. If you have read its pulse this fight, both Formulas from Tea Changes with the Guest may continue together. The next cup replaces the pair."
    },
    {
      "source": "tianxia.subpath.qi.tea_sage_cultivator.feature.corrective_pour",
      "name": "Corrective Pour",
      "text": "CL6 — Corrective Pour\nYou can brew a precise correction at the moment imbalance appears.\nReaction\nTrigger: A creature you can see within 30 feet fails a saving throw, becomes Charmed, Frightened, Poisoned, Prone, or Restrained, is forcibly moved, or takes damage.\nCost: Consume one prepared Infusion Cup you carry, or spend 2 Qi\nTarget: The triggering creature\nChoose one correction appropriate to the trigger:\nTurn the Bitter Current\nThe target immediately repeats the triggering saving throw. It has Advantage when the Source CL is no higher than yours.\nSettle the Heart\nEnd lower- or equal-Source-CL Charmed or Frightened. Against higher authority, suppress the condition until the end of the target’s next turn and allow an immediate repeat save.\nRedirect the Breath\nReduce the triggering damage by 2d8 + your Qi Cultivation key ability modifier after resistance but before Hit Point loss.\nRecenter the Step\nReduce forced movement by up to 15 feet, or allow the target to stand and move up to 10 feet without provoking Opportunity Attacks.\nClear the Senses\nSuppress Blinded, Deafened, or one Illusion affecting the target until the end of its next turn when the Source CL is no higher than yours. Against higher authority, grant Advantage on the next relevant save or check.\nOpen the Constricted Meridian\nThe target may spend up to your Proficiency Bonus Cultivation Points despite one lower- or equal-Source-CL effect that would prevent voluntary expenditure. This does not end the suppressing effect.\nA creature can receive one Corrective Pour per turn. Corrective Pour does not require the target to physically swallow tea; steam, scent, a thrown droplet, or a remote pour through your Domain Armament carries the correction."
    }
  ],
  "Ink Mark": [
    {
      "source": "tianxia.talent.ink.combat_strokes_mobility#ink_step",
      "name": "Ink Step",
      "text": "Combat Strokes & Mobility\n- Ink Step (Bonus Action, 30 ft, 1 CP): Teleport from your space to a visible Ink Mark, between two Ink Marks, or from shadow to an Ink Mark."
    },
    {
      "source": "INK_BASE_READ_THE_TRACE",
      "name": "Read the Trace",
      "text": "Living Ink, Press Mark & Read the Trace\n- Read the Trace (Action, Touch): Analyze any text, seal, rune, talisman, or Ink Mark to determine its origin, age, authenticity, and active curses/wards."
    }
  ],
  "Inner-Sea Depth": [
    {
      "source": "tianxia.subpath.qi.black_sea_leviathan_womb.feature.spit_back_the_fleet",
      "name": "Spit Back the Fleet",
      "text": "CL33 — Spit Back the Fleet\nAs an Action, spend 3 Inner-Sea Depth to release any number of swallowed enemies into separate open spaces of your choice inside World Beneath the Black Sea. Fire a 60-foot cone of Abyssal Maw from each arrival for free. Each enemy saves against only one cone, with Disadvantage where cones overlap. You may release one Swallowed Current through all the cones together."
    },
    {
      "source": "tianxia.subpath.qi.black_sea_leviathan_womb.feature.inner_sea_awakening",
      "name": "Inner Sea Awakening",
      "text": "CL3 — Inner Sea Awakening\nGain:\n- Resistance to Cold damage.\n- Swim Speed equal to walking Speed.\n- Ability to breathe air and water.\n- Immunity to ordinary deep-water pressure.\n- Darkvision 60 feet while submerged or inside an Abyssal field.\nPressure of Recognition\nOnce per turn after one of your Qi-powered features damages, pulls, pushes, Grapples, Restrains, or slows a hostile creature, place one Depth Mark on it.\nSpend Depth — Crushing Water\nTrigger: One of your Qi-powered features affects a creature bearing a Depth Mark.\nCost: 1 Inner-Sea Depth\nLimit: Once per turn\nChoose one:\n- Deal 2d8 Cold or Force damage.\n- Pull it 10 feet.\n- Reduce its Speed by 15 feet until the start of your next turn.\n- Prevent it from taking Reactions until the start of its next turn.\n- Gain Temporary Hit Points equal to twice your Proficiency Bonus.\nAt CL17, damage becomes 4d8."
    }
  ],
  "Integrity": [
    {
      "source": "foundation.heavenly_body_v0_2F.generate_heavenly_integrity",
      "name": "Generate Heavenly Integrity",
      "text": "Features\n - Generate Heavenly Integrity: Gain 1 Heavenly Integrity or refresh the point you hold."
    },
    {
      "source": "foundation.heavenly_body_v0_2F.integrity_guard",
      "name": "Integrity Guard",
      "text": "Features\n - Integrity Guard: Reaction, when a hostile creature damages you: spend 1 Heavenly Integrity. Roll one d6 per point of your Proficiency Bonus. Reduce the damage by the total + your Path key ability modifier."
    }
  ],
  "Jade Bead": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Jade Bead",
      "text": "- Name: Jade Bead\n- Maximum: 1\n- Starting: 0\n- Gain: After you use a technique of this Foundation with a listed cost of at least 2 CP, or after a hostile creature damages you and you are Bloodied.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Tip the Vessel\n - Splinter Through"
    }
  ],
  "Jade Fruit": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Jade Fruit",
      "text": "- Name: Jade Fruit\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Jade Fruit when you use your seated Wheel’s Move (Share the Beat) or you hit a hostile creature with a technique of this Foundation. Refresh a fruit you already hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Split the Fruit\n - Green Bark"
    }
  ],
  "Joint Seal": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Joint Seal",
      "text": "- Name: Joint Seal\n- Maximum: 1\n- Starting: 0\n- Gain: After you spend Stamina, Qi or Resonance on an ability, or a hostile creature fails a save against a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Deliver Judgement\n - Adjourn the Blow\n - Writ of Release"
    }
  ],
  "Karmic Due": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Karmic Due",
      "text": "- Name: Karmic Due\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature or it fails a save against your technique, if it damaged you or an ally since the end of your last turn.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Knot Judgment\n - Red Cord Guard\n - Ledger Witness"
    }
  ],
  "Karmic Imprint": [
    {
      "source": "tianxia.subpath.qi.karma_thread_cultivator.feature.see_and_bind_the_thread",
      "name": "See and Bind the Thread",
      "text": "CL3 — See and Bind the Thread\nKarma Sight\nYour Qi Sensing can perceive active Karmic Imprints, causal burdens, transferred consequences, substituted victims, and major cause-and-effect links within its normal range.\nAs an Action, analyze one visible creature or effect and learn:\n- Whether it currently bears more Burden than Merit, more Merit than Burden, or is balanced.\n- The direction of one creature most directly connected to its strongest active karmic thread while within 1 mile and on the same plane.\n- Whether an active oath, contract, curse, or repayment term is causally connected to an actual consequence; formal validity alone is not judged.\n- The Source CL of one active karmic effect.\n- Whether a visible effect is the original cause, an echo, a transferred consequence, or a substitute.\nKarma Sight does not automatically reveal:\n- Private thoughts.\n- Complete history.\n- Objective moral guilt.\n- Hidden names.\n- A cause erased by higher Secret authority.\nA concealed thread may require a Cultivation Check against its save DC.\nBind Karmic Imprint\nBonus Action\nRange: 60 feet\nCost: 1 Qi\nChoose one creature you can perceive.\nIt bears a Karmic Imprint until the scene ends.\nAn unwilling creature makes a Charisma saving throw.\n- On failure, the Imprint is fully bound.\n- On success, it can gain at most 1 Burden and 1 Merit from you until the start of your next turn, after which the Imprint ends unless you bind it again.\nA willing creature can accept the Imprint without a save.\nImmediate Record\nWhen binding the Imprint, record one genuine Burden or Merit event you witnessed during the previous minute.\nThe target gains 1 matching mark.\nYou cannot record an event you did not perceive or learn through reliable supernatural evidence."
    },
    {
      "source": "tianxia.subpath.qi.karma_thread_cultivator.feature.return_the_deed",
      "name": "Return the Deed",
      "text": "CL6 — Return the Deed\nReaction\nTrigger: A creature with your Karmic Imprint deals damage, restores Hit Points, grants Temporary Hit Points, moves another creature, imposes a condition, or pays Cultivation Points for another creature.\nCost: 2 Qi and 1 matching Burden or Merit Mark\nLimit: Once per round\nChoose one return matching the event.\nReturn Harm\nSpend 1 Burden from the source.\nAfter the triggering damage resolves, the source makes a Charisma saving throw.\nFailed Save:\n- It takes damage equal to half the triggering damage, up to 4d8 + your Qi Cultivation key ability modifier.\n- Use one damage type from the triggering event.\nSuccessful Save:\n- It takes damage equal to your Proficiency Bonus.\nReturn Harm does not reduce the original damage.\nReturn Aid\nSpend 1 Merit from the source.\nChoose the source or one creature within 30 feet of it.\nThat creature receives healing or Temporary Hit Points equal to half the triggering amount, up to:\n4d8 + your Qi Cultivation key ability modifier\nHealing cannot exceed maximum Hit Points.\nReturn Movement\nSpend 1 Burden or Merit from the source.\n- Burden: move the source back toward its starting position by up to half the triggering forced movement or teleportation distance. It makes a Strength or Charisma saving throw, appropriate to the movement, to resist.\n- Merit: move one willing creature within 30 feet by up to half the triggering distance without provoking Opportunity Attacks.\nReturn Condition\nSpend 1 Burden from the source.\nThe source makes a Charisma saving throw.\nOn failure, it suffers the triggering condition until the start of its next turn, provided the condition can legally affect it.\nThis cannot return death, permanent transformation, complete cultivation erasure, or a Secret condition without a successful Cultivation Check against the original effect’s save DC.\nReturn Expenditure\nSpend 1 Merit from the paying creature.\nIt regains 1 Cultivation Point after the triggering effect resolves.\nA Cultivation Point expenditure cannot refund itself more than once."
    }
  ],
  "Kept Note": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Kept Note",
      "text": "- Name: Kept Note\n- Maximum: 1\n- Starting: 0\n- Gain: After you spend CP on a technique of this Foundation, hit a hostile creature with one, or a hostile creature within 30 feet declares a technique with a Verbal component.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Break the Measure\n - Swallow the Clapper\n - Knock Twice"
    }
  ],
  "Kindled Mark": [
    {
      "source": "tianxia.talent.yang.kindle_the_wounded_breath_bonus_action_60_ft_2_cp_1_sr_per_ally",
      "name": "Kindle the Wounded Breath",
      "text": "- Kindle the Wounded Breath (Bonus Action, 60 ft, 2 CP, 1/SR per ally): Ally with ≥1 HP gains a Kindled Mark and heals 1d8 + key mod (2d8 CL 10, 3d8 CL 15)."
    },
    {
      "source": "YANG_BASE_KINDLE_THE_RISING",
      "name": "Kindle the Rising",
      "text": "Kindle the Rising, Force the Rising & Rising Thread\n- Kindle the Rising (Bonus Action, 60 ft, 0 CP): Place a Kindled Mark on yourself, a willing ally, or an unattended object/effect you created."
    }
  ],
  "Knock": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Knock",
      "text": "- Name: Knock\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Sink the Heel or Halt), hit a hostile creature in melee, or touch a Barrier with Sound the Wall.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Hollow the Beam\n - Hold the Roof\n - Loose Flagstone"
    }
  ],
  "Knot Tension": [
    {
      "source": "tianxia.tradition.spirit.knot_weaver.feature.pull_both_ends",
      "name": "Pull Both Ends",
      "text": "CL23 — Pull Both Ends\nWhen you spend Knot Tension on Tie the Moment to reduce an attack roll or saving throw, keep the amount actually subtracted. Add that amount to the next attack roll or saving throw made by the other creature in the Observed Tie before your next turn. Each Tie holds one such bonus, up to 6."
    },
    {
      "source": "tianxia.tradition.spirit.knot_weaver.feature.tie_the_moment",
      "name": "Tie the Moment",
      "text": "CL6 — Tie the Moment\nReaction\nTrigger: A Resonance Marked creature within 60 feet involved in an Observed Tie makes an attack roll, saving throw, or ability check, or willingly moves 10 feet or more\nCost: 3 Resonance or 1 Knot Tension\nDeclare the tug before the outcome is finalized. Choose one:\n- subtract 1d6 from the triggering attack roll or saving throw;\n- reduce the triggering movement by 10 feet;\n- deny Advantage granted by the other side of the Observed Tie on the triggering roll;\n- if the triggering creature moved away from the other side, pull it 5 feet back after its movement resolves;\n- if it targeted the other side with a hostile effect, impose one ordinary Spiritual Pressure effect after the effect resolves.\nTie the Moment cannot reverse an already resolved event, create an attack target that was illegal at declaration, or force a creature to spend an additional limited resource.\nCounter-Tug\nAn equal- or higher-Source-CL target may spend its Reaction to make a Charisma saving throw. On success, reduce the numerical adjustment by half or ignore the forced movement. This does not refund your cost."
    }
  ],
  "Last Laugh": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Last Laugh",
      "text": "- Name: Last Laugh\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Last Laugh when you roll Initiative, use your seated Wheel’s Move (Stoke the Coals or Halt), hit a hostile creature in melee or a hostile creature misses you. Refresh a laugh you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of combat\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Catch a Heel\n - Fever Pitch\n - Over the Rail"
    }
  ],
  "Life Echo": [
    {
      "source": "tianxia.origin_insight.old_dream",
      "name": "Old Dream",
      "text": "11. Old Dream\nProficiency: History, Insight, or Religion.\n1/Long Rest: Reroll a failed Intelligence or Wisdom check tied to a place, person, symbol, or technique that feels strangely familiar. When encountering a past-life echo, pick one true emotional resonance: danger, debt, loss, promise, betrayal, or unfinished work."
    },
    {
      "source": "tianxia.subpath.qi.samsara_wheel_cultivator.feature.wheel_turns_once",
      "name": "Wheel Turns Once",
      "text": "CL6 — Wheel Turns Once\nTurn the Roll\nReaction\nTrigger: You fail a d20 roll.\nCost: 3 Qi\nLimit: Once per round\nReroll the d20 and use the new result.\nAfter the reroll, choose one:\n- Switch Former-Life Mantles and gain its Arrival benefit.\n- Move 5 feet without provoking Opportunity Attacks.\n- Gain Temporary Hit Points equal to your Proficiency Bonus.\n- Gain Advantage on your next saving throw before the start of your next turn.\n- Move your Domain Armament 10 feet.\nTurn the Roll:\n- Is not proficiency.\n- Cannot reroll a roll already rerolled.\n- Cannot reroll a breakthrough, training, or permanent-price roll unless the Source Rule explicitly allows Samsara intervention.\nReturn to the Turn’s Beginning\nReaction\nTrigger: Before the end of your turn, you become Incapacitated, are reduced to 0 Hit Points, lose at least half your current Hit Points from one event, or suffer a major hostile condition.\nCost: 5 Qi and 1 Life Echo\nLimit: Once per scene\nReturn yourself to the state recorded at the start of your current turn.\nRestore:\n- Your start-of-turn location, if legal.\n- Your start-of-turn Hit Points.\n- Your start-of-turn current Qi.\n- Conditions gained during the turn.\n- Your start-of-turn Former-Life Mantle.\n- The position and state of one Domain Armament you controlled at the start of the turn.\nDo not restore:\n- Actions, Bonus Actions, Reactions, or movement already spent.\n- Item charges or consumables expended.\n- Permanent prices.\n- Damage, healing, conditions, movement, or effects applied to other creatures.\n- A destroyed artifact or Anchor.\n- Information learned during the turn.\nIf the original space is occupied or no longer exists:\n- Return to the nearest legal space within 10 feet.\nReturn to the Turn’s Beginning does not create a duplicate timeline. The current sequence is overwritten only for your personal state."
    }
  ],
  "Living Character": [
    {
      "source": "tianxia.subpath.qi.calligraphy_cultivator.feature.living_character",
      "name": "Living Character",
      "text": "CL3 — Living Character\nAction\nRange: 30 feet\nCost: 1 Qi\nWrite one Living Character.\nAt CL11, damage and healing from Living Character increase by one die.\nAt CL17, they increase by another die.\nCharacter of Flame\nTarget: One creature\nSaving Throw: Dexterity\nFailed Save:\n- 2d6 Fire damage.\n- Cannot take Reactions until the start of its next turn.\nSuccessful Save:\n- Half damage.\n- Retains its Reactions.\nDamage becomes:\n- 3d6 at CL11.\n- 4d6 at CL17.\nCharacter of Push\nTarget: One creature\nSaving Throw: Strength\nFailed Save: Push or pull the target 10 feet.\nSuccessful Save: Push or pull it 5 feet.\nThe target must end in a legal space.\nAt CL11, failed-save movement becomes 15 feet.\nAt CL17, it becomes 20 feet.\nCharacter of Mend\nTarget: One willing creature\nThe target regains:\n- 1d8 + your Qi Cultivation key ability modifier Hit Points.\n- 2d8 + modifier at CL11.\n- 3d8 + modifier at CL17.\nA creature can receive Character of Mend once per turn.\nCharacter of Mend cannot repair a destroyed body, restore maximum Hit Points, or remove a condition.\nCharacter of Shield\nTarget: One willing creature\nThe target gains +1 AC until the start of your next turn.\nAt CL11, it also gains Temporary Hit Points equal to your Proficiency Bonus.\nAt CL17, the AC bonus becomes +2.\nA creature cannot benefit from multiple Characters of Shield simultaneously.\nCharacter of Light\nChoose one:\n- One willing creature.\n- One unattended object.\n- One unoccupied point.\nThe target sheds:\n- Bright Light for 20 feet.\n- Dim Light for another 20 feet.\nThe Light lasts 1 hour.\nInside the Bright Light:\n- Ordinary darkness is illuminated.\n- Invisible spirits leave visible traces when their Source CL is lower than yours.\n- Visual Illusions whose Source CL is lower than yours visibly flicker.\nAgainst a concealed effect whose Source CL equals or exceeds yours, make a Cultivation Check against its save DC.\nOn failure, you know concealment exists but do not learn its exact location or nature.\nYou may maintain a number of Light Characters equal to your Proficiency Bonus."
    }
  ],
  "Loose Change": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Loose Change",
      "text": "- Name: Loose Change\n- Maximum: 1\n- Starting: 0\n- Gain: After you miss a hostile creature with an attack of this Foundation, or a hostile creature succeeds on a saving throw against a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Catch This\n - Bow to the House\n - Wrong Pocket"
    }
  ],
  "Loose Measure": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Loose Measure",
      "text": "- Name: Loose Measure\n- Maximum: 1\n- Starting: 0\n- Gain: After a hostile creature misses you with an attack, moves you by force, or fails a save against a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Pass the Jug\n - Keep My Seat"
    }
  ],
  "Loose Sand": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Loose Sand",
      "text": "- Name: Loose Sand\n- Maximum: 1\n- Starting: 0\n- Gain: After you walk at least 15 feet on your turn or take damage from a hostile creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Fill the Shoes\n - Give at the Ribs\n - Leave a Hollow"
    }
  ],
  "Loose Weight": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Loose Weight",
      "text": "- Name: Loose Weight\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature with a technique of this Foundation, after you force a hostile creature to move, or after a hostile creature within 5 feet misses you with an attack.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Shorten the Fall\n - Take the Load\n - Trade Footing"
    }
  ],
  "Lotus Dew": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Lotus Dew",
      "text": "- Name: Lotus Dew\n- Maximum: 1\n- Starting: 0\n- Gain: Spend CP on a technique of this Foundation, or have either of these happen to you or an ally within 30 feet of you: regain Hit Points or succeed on a save against poison or disease.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Mud-Lotus Guard\n - Lotus-Root Recovery\n - Humble Medicine Witness"
    }
  ],
  "Lunar Yin Dew": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Lunar Yin Dew",
      "text": "- Name: Lunar Yin Dew\n- Maximum: 1\n- Starting: 0\n- Gain: After a technique of this Foundation reduces damage as a creature takes it, restores Hit Points to another creature or hits a hostile creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Moon-Cold Guard\n - Taiyin Stilling Touch\n - Preserving Moon Breath"
    }
  ],
  "Mandate": [
    {
      "source": "tianxia.talent.fate.edicts#reveal_mandate_edict",
      "name": "Reveal Mandate Edict",
      "text": "Edicts\n- Reveal Mandate Edict (Action, 15-ft aura, Conc 1 min, 3 CP): Read oaths, curses, possession, Fate effects, or karmic weight of creatures inside."
    },
    {
      "source": "tianxia.talent.imbuement.mass_mandate_true_tempering_heavy_light_field#mass_mandate",
      "name": "Mass Mandate",
      "text": "Mass Mandate, True Tempering & Heavy-Light Field\n- Mass Mandate (+2 CP): Apply one Imbue or Fray to up to PB targets at once (uses half Load, rounded up)."
    }
  ],
  "Marked Star": [
    {
      "source": "foundation.seven_star_sword_heart_v0_2B.refined_no_blind_tunnel",
      "name": "Refined: No Blind Tunnel",
      "text": "Features\n - Refined: No Blind Tunnel: When your Marked Star drops to 0 Hit Points, you may immediately mark another hostile creature within 60 feet you can see."
    },
    {
      "source": "foundation.seven_star_sword_heart_v0_2B.seven_star_sword_heart_vessel",
      "name": "Seven-Star Sword-Heart Vessel",
      "text": "Features\n - Seven-Star Sword-Heart Vessel: Your maximum Hit Points increase by your Proficiency Bonus. Your Marked Star's speed is reduced by 5 feet while it bears your mark."
    }
  ],
  "Martial Focus": [
    {
      "source": "authority/bible/02_aspects_of_the_dao/00_how_aspects_work.md",
      "name": "Martial Focus",
      "text": "- Martial Focus: A state of peak physical readiness used by Martial Aspects. You can hold at most 1 Martial Focus at a time. You start every combat holding Martial Focus unless surprised or Incapacitated. Expending Martial Focus requires no action; regaining it restores it only if currently absent. You can always spend an Action (or a Short Rest / 1 minute of breath centering outside combat) to regain Martial Focus, and each Martial Aspect provides its own combat triggers to recover it faster."
    }
  ],
  "Masterpiece Scroll": [
    {
      "source": "tianxia.subpath.qi.painting_cultivator.feature.masterpiece_scroll",
      "name": "Masterpiece Scroll",
      "text": "CL18 — Masterpiece Scroll\nYou can prepare one Masterpiece Scroll.\nPaint Masterpiece\nRitual Time: 1 hour\nCost: 5 Qi\nChoose one Masterpiece:\n- Guardian Beast.\n- Painted Landscape.\nYou may maintain one prepared Masterpiece Scroll.\nPreparing another destroys the previous Scroll.\nThe Scroll persists until activated or destroyed.\nActivate Masterpiece\nAction\nRange: 90 feet\nDuration: 1 minute\nConcentration: Required\nCost: 8 Qi\nLimit: Once per scene\nConsume the Masterpiece Scroll and manifest its chosen Masterpiece."
    }
  ],
  "Maze Riddle": [
    {
      "source": "tianxia.subpath.qi.puzzle_cultivator.feature.maze_of_the_mind",
      "name": "Maze of the Mind",
      "text": "CL10 — Maze of the Mind\nAction\nRange: 60 feet\nDuration: 1 minute\nConcentration: Required\nCost: 5 Qi\nSaving Throw: Intelligence\nChoose one creature you can see. The Maze overlays its perception, route selection, and technique sequencing.\nFailed Save\nThe target gains two Maze Riddles, chosen from the list below. It cannot gain the same Riddle twice.\nSuccessful Save\nThe target gains one Maze Riddle until the start of its next turn.\nFalse Distance\nThe target treats all spaces more than 15 feet away as 15 feet farther for range and movement calculations.\nReversed Gate\nThe first time each turn the target willingly moves toward a chosen point or creature, it instead moves up to 10 feet in the opposite legal direction.\nHidden Origin\nThe target cannot use a Remote Technique Origin, Domain Armament origin, Formation node, or projected origin it cannot physically touch.\nBroken Sequence\nThe target cannot use the same named action, attack, or technique on consecutive turns.\nMisnamed Target\nThe first time each turn the target chooses a creature more than 10 feet away as the sole target of a hostile feature, it must succeed on a Wisdom save or choose a different legal target.\nSolve the Maze\nAt the end of each of its turns, the target repeats the Intelligence save, removing one Maze Riddle on success.\nIt may instead use an Action and choose a Puzzle Method:\n- Success: Remove one Maze Riddle.\n- Success by 5 or more: Remove all Maze Riddles.\n- Failure: One Riddle of your choice activates its penalty immediately if possible.\nA creature that receives a true explanation from an ally gains Advantage on its next Solve attempt.\nPattern Key\nWhen creating the Maze, name one concrete behavior as a Pattern Key, such as moving only diagonally, speaking every target’s name, striking a mirrored image, closing one eye, using no repeated damage type, or following a marked route. A creature that deliberately performs the Key removes one Maze Riddle after the triggering action resolves.\nThe Key must be possible and observable. It cannot require surrender, self-destruction, permanent loss, or knowledge concealed outside the scene."
    }
  ],
  "Meal Portion": [
    {
      "source": "tianxia.subpath.qi.culinary_cultivator.feature.body_tempering_meal",
      "name": "Body-Tempering Meal",
      "text": "CL3 — Body-Tempering Meal\nLearn three Meal Courses from the list below. Learn one additional Course at CL6 and all Courses at CL14.\nPrepare Body-Tempering Meal\nRitual Time: 1 hour\nCost: 1 Qi\nIngredients: One day of ordinary food per target\nTargets: Yourself and up to 2 × PB willing creatures\nDuration: Until the end of the target’s next long rest\nEach target consumes one Meal Portion and gains one Course. A creature may benefit from one Culinary Course at a time; another replaces it.\nIron-Bone Stew\nHit Point maximum increases by 2 × PB, and current Hit Points increase by the same amount. Both decrease when the Course ends, never reducing current Hit Points below 1.\nLong-March Rice\nSpeed increases by 5 feet. The creature has Advantage against Exhaustion caused by travel, forced marching, hunger, thirst, ordinary exposure, or carrying loads.\nBitter-Herb Broth\nAdvantage on saving throws against poison, disease, contaminated food or water, parasites, and ordinary environmental sickness.\nFurnace-Spice Skewers\nWhen Initiative is rolled, gain Temporary Hit Points equal to 2 × PB. Once before the Course ends, add PB to a Strength or Constitution check after rolling.\nClear-Fish Soup\nGain +2 to Perception, Survival, and Medicine checks involving food, water, tracks, bodily condition, or environmental hazards. Passive scores increase equally where relevant.\nFestival Dumplings\nAdvantage on the first saving throw during each scene against Charmed or Frightened. After succeeding, gain Temporary Hit Points equal to PB.\nPreserve Provisions\nDuring the same ritual, you may spend ingredients to create a number of Supply Units equal to your Proficiency Bonus. They remain fresh for 7 days, are protected from ordinary vermin and spoilage, and weigh half as much as equivalent untreated provisions."
    }
  ],
  "Meld": [
    {
      "source": "TAL_DARK_MELD",
      "name": "Meld",
      "text": "Meld\nAction\nRange: Touch (30 ft at CL 5+)\nTarget: One creature\nDuration: Concentration, up to 1 hour\nGrant the target one Meld talent you know (unwilling target makes a Wisdom save to resist). (Note: Meld is an Action, not a Ritual.)\n- Persistent Meld (+2 CP): Remove Concentration (may apply on your turn after casting, no Action)."
    }
  ],
  "Mercy Scar": [
    {
      "source": "tianxia.tradition.spirit.mercy_flayer.feature.return_the_incision",
      "name": "Return the Incision",
      "text": "CL23 — Return the Incision\nWhen Carry the Failure turns an ally’s save into a success, you may immediately use Give the Pain a Name for free to transfer the new Mercy Scar to the source of the effect. On a failed save, the source also has Disadvantage on its next attack against that ally before the Scar returns."
    },
    {
      "source": "tianxia.tradition.spirit.mercy_flayer.feature.one_wound_for_the_whole_room",
      "name": "One Wound for the Whole Room",
      "text": "CL33 — One Wound for the Whole Room\nWhen several allies in White Room Mercy take damage from the same effect, you can use Divide the Blow on all of them with one Reaction. Take only the largest share assigned to you. For each other share, gain one Mercy Scar from bodily injury. Choose the allies you protect before dividing the damage, up to the number of Scars you can still carry plus one."
    }
  ],
  "Meridian Gate": [
    {
      "source": "tianxia.subpath.qi.spear_meridian_cultivator.feature.long_dragon_thrust",
      "name": "Long Dragon Thrust",
      "text": "CL6 — Long Dragon Thrust\nYour spear Qi extends beyond the physical weapon.\nDuring your turn, a spear-family weapon you wield gains 5 feet of additional reach for:\n- Your attacks.\n- Opportunity Attacks.\n- Spear Conduction.\n- Features from this Subpath.\nThis additional reach is projected Qi. It does not enlarge the physical weapon and does not allow ordinary object manipulation at the extended distance.\nDragon Through the Ranks\nAction\nArea: 30-foot-long, 5-foot-wide line originating from you, your wielded spear, or your Spear Domain Armament\nCost: 3 Qi\nSaving Throw: Dexterity\nChoose Piercing or Force damage.\nFailed Save:\n- 4d8 damage.\n- Push the creature 10 feet along the line or pull it 10 feet toward the origin.\n- Open one Meridian Gate.\nSuccessful Save:\n- Half damage.\n- No forced movement.\n- No Gate opens.\nDamage becomes:\n- 6d8 at CL11.\n- 8d8 at CL17.\nDragon Through the Ranks:\n- Passes through creatures.\n- Ignores Half Cover.\n- Stops at a solid barrier it cannot penetrate.\n- Deals double damage to temporary barriers, Formation Anchors, and Cultivation Assets whose structure is pierced by the line.\n- Can be delivered through a real or projected Spear Domain Armament.\nA creature can gain one Gate from each activation."
    },
    {
      "source": "tianxia.subpath.qi.spear_meridian_cultivator.feature.heaven_piercing_spear_road",
      "name": "Heaven-Piercing Spear Road",
      "text": "CL14 — Heaven-Piercing Spear Road\nAction\nOrigin: You or your Spear Domain Armament\nArea: 90-foot-long, 10-foot-wide line\nCost: 6 Qi\nSaving Throw: Dexterity\nA white spear-road tears through creatures, barriers, defensive Qi, and battlefield formations.\nFailed Save:\n- 10d8 Piercing or Force damage.\n- Open two Meridian Gates.\n- Push the creature up to 20 feet along the line.\n- It cannot take Reactions until the end of its next turn.\nSuccessful Save:\n- Half damage.\n- Open one Meridian Gate.\n- Push it 5 feet.\n- It cannot take Reactions until the start of its next turn.\nPiercing Authority\nHeaven-Piercing Spear Road:\n- Ignores Half Cover and Three-Quarters Cover.\n- Passes through creatures.\n- Deals double damage to objects, vehicles, temporary barriers, structures, Formation Anchors, and Cultivation Assets.\n- Ignores ordinary Resistance possessed by a barrier or asset whose Source CL is lower than yours.\n- Treats the Damage Threshold of a lower-CL barrier or asset as 0.\n- Creates a visible 10-foot-wide passage through any destroyed section.\nAgainst a barrier, ward, or spatial boundary whose Source CL equals or exceeds yours, make a Cultivation Check against its save DC.\nSuccess: The Spear Road can damage and potentially pass through it.\nFailure: The Spear Road stops at that boundary after resolving against it.\nRide the Spear Road\nAfter the line resolves, move yourself or one willing creature adjacent to the origin up to 60 feet along the line.\nThis movement:\n- Does not provoke Opportunity Attacks.\n- May cross open air.\n- Cannot continue beyond a surviving barrier.\n- Must end in a legal unoccupied space touching or adjacent to the line.\n- Is not teleportation."
    }
  ],
  "Merit Die": [
    {
      "source": "tianxia.talent.sect_stewardship.senior_brother_s_errand_mission",
      "name": "Senior Brother's Errand",
      "text": "- Senior Brother's Errand (Mission): Accepting a courier/escort Duty grants +1 temporary Merit Die usable strictly on that Duty."
    },
    {
      "source": "tianxia.talent.sect_stewardship.quiet_apology_method_etiquette",
      "name": "Quiet Apology Method",
      "text": "- Quiet Apology Method (Etiquette): Spend 1 Merit Die + Sect Check when a minor social faux pas occurs to de-escalate the immediate backlash by one step."
    }
  ],
  "Merit Mark": [
    {
      "source": "tianxia.subpath.qi.karma_thread_cultivator.feature.return_the_deed",
      "name": "Return the Deed",
      "text": "CL6 — Return the Deed\nReaction\nTrigger: A creature with your Karmic Imprint deals damage, restores Hit Points, grants Temporary Hit Points, moves another creature, imposes a condition, or pays Cultivation Points for another creature.\nCost: 2 Qi and 1 matching Burden or Merit Mark\nLimit: Once per round\nChoose one return matching the event.\nReturn Harm\nSpend 1 Burden from the source.\nAfter the triggering damage resolves, the source makes a Charisma saving throw.\nFailed Save:\n- It takes damage equal to half the triggering damage, up to 4d8 + your Qi Cultivation key ability modifier.\n- Use one damage type from the triggering event.\nSuccessful Save:\n- It takes damage equal to your Proficiency Bonus.\nReturn Harm does not reduce the original damage.\nReturn Aid\nSpend 1 Merit from the source.\nChoose the source or one creature within 30 feet of it.\nThat creature receives healing or Temporary Hit Points equal to half the triggering amount, up to:\n4d8 + your Qi Cultivation key ability modifier\nHealing cannot exceed maximum Hit Points.\nReturn Movement\nSpend 1 Burden or Merit from the source.\n- Burden: move the source back toward its starting position by up to half the triggering forced movement or teleportation distance. It makes a Strength or Charisma saving throw, appropriate to the movement, to resist.\n- Merit: move one willing creature within 30 feet by up to half the triggering distance without provoking Opportunity Attacks.\nReturn Condition\nSpend 1 Burden from the source.\nThe source makes a Charisma saving throw.\nOn failure, it suffers the triggering condition until the start of its next turn, provided the condition can legally affect it.\nThis cannot return death, permanent transformation, complete cultivation erasure, or a Secret condition without a successful Cultivation Check against the original effect’s save DC.\nReturn Expenditure\nSpend 1 Merit from the paying creature.\nIt regains 1 Cultivation Point after the triggering effect resolves.\nA Cultivation Point expenditure cannot refund itself more than once."
    }
  ],
  "Minor Seal": [
    {
      "source": "tianxia.subpath.qi.cultivator_of_seals.feature.minor_seal",
      "name": "Minor Seal",
      "text": "CL3 — Minor Seal\nAction\nRange: 30 feet\nDuration: 8 hours\nCost: 1 Qi\nPlace a Minor Seal on one unattended object no larger than a 5-foot cube.\nChoose one function:\nLock Seal\nThe object cannot be opened, unlocked, unfolded, unsheathed, or disassembled through ordinary interaction.\nStill Seal\nThe object cannot be willingly moved from its space. A structure or vehicle already moving before the Seal is placed cannot be targeted.\nDormancy Seal\nOne named non-Secret activated property of the object cannot be used. Passive properties continue unless they expressly depend on activation.\nClosed-Voice Seal\nThe object cannot produce audible sound through an active property. Ordinary impacts may still make noise.\nBound-Hand Seal\nChoose one ordinary mode of handling, such as drawing, wielding, drinking, wearing, reading, or activating. An unauthorized creature cannot use that mode while the Seal remains."
    }
  ],
  "Mirror Stillness": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Mirror Stillness",
      "text": "- Name: Mirror Stillness\n- Maximum: 1\n- Starting: 0\n- Gain: After a hostile attack misses you or an ally within 30 feet, or after you or an ally within 30 feet succeeds on a save against a hostile effect.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Still-Water Reflection\n - Reflected Opening\n - Still Lake Breath"
    }
  ],
  "Mirror Trace": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Mirror Trace",
      "text": "- Name: Mirror Trace\n- Maximum: 1\n- Starting: 0\n- Gain: A hostile creature misses you with an attack or fails a save against a technique of this Foundation you used.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Reflection Cut\n - False-Image Guard\n - True-Name Witness"
    }
  ],
  "Molt Debt": [
    {
      "source": "tianxia.tradition.spirit.seraphic_molter.feature.leave_the_skin_standing",
      "name": "Leave the Skin Standing",
      "text": "CL23 — Leave the Skin Standing\nWhen an attack hits you, you may use your Reaction to swap places with a Cast-Off Self within 60 feet. The attack hits the Cast-Off instead. If the blow destroys it, you may immediately use Burn Away the Lesser Self for free to shed another affliction, taking the usual Molt Debt for the destroyed skin."
    },
    {
      "source": "tianxia.tradition.spirit.seraphic_molter.feature.wingless_ascent",
      "name": "Wingless Ascent",
      "text": "CL6 — Wingless Ascent\nBonus Action\nCost: 3 Resonance\nDuration: The scene\nUnfold incomplete spiritual wings. At the start of each of your turns, choose one mode.\nAscending Beat\nGain a fly Speed equal to your walking Speed until the end of the turn. If you end the turn without another way to remain aloft, descend safely up to 60 feet.\nFolding Glide\nUntil the start of your next turn, you can move across liquids, fragile surfaces, open air gaps of up to 20 feet, and vertical surfaces without falling during the movement. You must end on a surface or descend safely.\nShielding Pinions\nChoose yourself or one ally within 10 feet. Until the start of your next turn, reduce the first instance of Psychic, Radiant, or Necrotic damage to that creature by Wisdom modifier + Proficiency Bonus.\nYou may use one mode each turn without additional Resonance. After using Ascending Beat on three turns during the same scene, each later Ascending Beat costs 1 Resonance.\nTorn Wings\nIf an equal- or higher-Source-CL effect suppresses the wings while you are airborne, you descend safely 30 feet before falling normally. A feature that explicitly destroys spiritual anatomy can instead inflict a Hidden Injury or Molt Debt according to its printed procedure."
    }
  ],
  "Momentum": [
    {
      "source": "foundation.dragon_wind_vessel_v0_2E.generate_dragon_wind_momentum",
      "name": "Generate Dragon-Wind Momentum",
      "text": "Features\n - Generate Dragon-Wind Momentum: Once per round after the triggering hit, gain 1 Dragon-Wind Momentum or refresh the one you hold."
    },
    {
      "source": "foundation.nine_red_gates_body_v0_2D.refined_gate_momentum",
      "name": "Refined: Gate Momentum",
      "text": "Features\n - Refined: Gate Momentum: Add your Proficiency Bonus to Crush damage, Shoulder-Gate damage reduction and Surge temporary Hit Points."
    }
  ],
  "Momentum Mark": [
    {
      "source": "tianxia.talent.warleader.coordinated_aid",
      "name": "Coordinated Aid",
      "text": "Command, Shout & Focus Talents\n- Coordinated Aid: Ally using Help grants a bonus Momentum Mark; spend 1 Mark so an ally can Help as a Reaction."
    },
    {
      "source": "tianxia.talent.warleader.warleader_domain_court_of_moving_banners_domain",
      "name": "Warleader Domain: Court of Moving Banners",
      "text": "Warleader Domain: Court of Moving Banners (Domain)\nRequires: CL 10+\nBonus Action\n60-ft Emanation\nDuration: 1 minute\nCost: Expend Focus (or 4 CP/Stamina)\n1/Short Rest\n- Command Range expands to the full 60-ft Domain and your active Standard persists with 0 Bonus Actions.\n- Gain +1 bonus Momentum Mark whenever you earn Momentum (max PB), and trigger 2 Command Responses per round."
    }
  ],
  "Monkey Link": [
    {
      "source": "MONKEY_STYLE_BASE_MONKEY_LINK_1_TURN_2_TURN_IN",
      "name": "Monkey Link (1/turn; 2/turn in",
      "text": "2. Monkey Link (1/turn, 2/turn in Great Sage): After an Opener, apply one Link talent (vaulting, tripping, snatching, feinting) as part of your movement or attack."
    },
    {
      "source": "TAL_MONKEY_STYLE_IMPROVISED_MASTER",
      "name": "Improvised Master",
      "text": "- Improvised Master: Improvised weapons you wield deal at least 1d8 Bludgeoning (1d10 at CL 10) and gain the Thrown (30/60) property; spending your Monkey Link on Tap Finish with an improvised weapon adds +1d6 + PB damage, and breaking an improvised weapon over a foe adds +1d10 damage."
    }
  ],
  "Moon-Sea Radiance": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Moon-Sea Radiance",
      "text": "- Name: Moon-Sea Radiance\n- Maximum: 1\n- Starting: 0\n- Gain: After you pay CP for a technique of this Foundation, a hostile creature fails a save against one, or you reduce damage to yourself or an ally.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Tide-Moon Interposition\n - Moon-Disc Descent\n - Deep-Water Bearing"
    }
  ],
  "Mouthful": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Mouthful",
      "text": "- Name: Mouthful\n- Maximum: 1\n- Starting: 0\n- Gain: Swallow the Blow gives you 1 Mouthful worth as many points as the damage it stopped. Record the amount stopped.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn or when spent\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Spit Iron\n - Poison-Burning Liver"
    }
  ],
  "Nectar": [
    {
      "source": "authority/bible/01_cultivators_handbook/06b_gu.md",
      "name": "Nectar",
      "text": "Cultivation Points: Nectar (Gu CL × key ability modifier, minimum Gu CL)\nRecovery: Short Rest: Nectar equal to Gu CL (1/Long Rest) · Long Rest: Half maximum Nectar (rounded down) · Full Cultivation Session: Full (1/Long Rest)"
    }
  ],
  "Nightmare Essence": [
    {
      "source": "tianxia.subpath.qi.nightmare_dream_qi_cultivator.feature.the_dream_finds_another_sleeper",
      "name": "The Dream Finds Another Sleeper",
      "text": "CL23 — The Dream Finds Another Sleeper\nWhen a creature earns the last successful save against your Nightmare Seed, you may spend 1 Nightmare Essence to move the Seed to an unseeded enemy within 30 feet. The new host starts with no successes and the Seed’s remaining duration. You may immediately use Devour Dream on it as a Reaction."
    },
    {
      "source": "tianxia.subpath.qi.nightmare_dream_qi_cultivator.feature.one_door_out_of_the_nightmare",
      "name": "One Door Out of the Nightmare",
      "text": "CL33 — One Door Out of the Nightmare\nWhen a creature escapes your Shared Nightmare Prison, you may spend 2 Nightmare Essence to draw a different enemy bearing your Seed within 60 feet into the vacated Prison. It makes the normal initial Wisdom save. On failure, consume its Seed and imprison it for the remaining duration. On success, apply the Prison’s successful save effects. Each Prison created by Dream-Eating Eclipse can pass this way."
    }
  ],
  "Nightmare Scar": [
    {
      "source": "tianxia.tradition.spirit.dream_eater.feature.eat_the_hour_before_dawn",
      "name": "Eat the Hour Before Dawn",
      "text": "CL33 — Eat the Hour Before Dawn\nWhen you use Dream Eater Ascension on a creature bearing your Nightmare Scar, you may consume the Scar in place of choosing a Consumption. Roll 34d10 Psychic damage for the technique. On a failed save, steal 3 Resonance for each Dream Morsel spent. On a success, deal half damage and steal no Resonance. You keep any Devoured Dream already held."
    },
    {
      "source": "tianxia.tradition.spirit.grief_eater.feature.eat_the_bitter_memory",
      "name": "Eat the Bitter Memory",
      "text": "CL6 — Eat the Bitter Memory\nAction\nRange: Touch\nCost: 3 Resonance\nTouch a willing creature suffering Frightened, Charmed, a Nightmare Scar, ordinary despair, grief paralysis, emotional corruption, or an ordinary memory-emotion wound.\nChoose one:\nConsume\nEnd one ordinary effect. Gain 1 Sorrow Burden if you are below your maximum. You take 1d8 Psychic damage per authority tier, normally one die for ordinary, two for Restricted, three for Rare or Forbidden, and four for Secret or comparable effects. This damage cannot be reduced, redirected, transferred, converted into healing, or used to generate another Sorrow Burden.\nSuppress a stronger effect until the end of your next turn. You take 2d8 Psychic damage that cannot be reduced. The target gains Advantage on the next save or Cultivation Check it makes against that effect during the suppression.\nDiagnose\nDo not remove the effect. Learn its Source CL relationship to yours, whether it is self-generated or externally imposed, one trigger that strengthens it, one condition that weakens it, and one lawful recovery route.\nEqual- or higher-Source-CL effects can require a Cultivation Check. Failure never worsens the target’s condition; instead, you become Resonance Marked by the hostile source until the end of your next turn."
    }
  ],
  "Nightmare Seed": [
    {
      "source": "tianxia.subpath.qi.nightmare_dream_qi_cultivator.feature.the_dream_finds_another_sleeper",
      "name": "The Dream Finds Another Sleeper",
      "text": "CL23 — The Dream Finds Another Sleeper\nWhen a creature earns the last successful save against your Nightmare Seed, you may spend 1 Nightmare Essence to move the Seed to an unseeded enemy within 30 feet. The new host starts with no successes and the Seed’s remaining duration. You may immediately use Devour Dream on it as a Reaction."
    },
    {
      "source": "tianxia.subpath.qi.nightmare_dream_qi_cultivator.feature.feast_of_sleeping_minds",
      "name": "Feast of Sleeping Minds",
      "text": "CL14 — Feast of Sleeping Minds\nDream Harvest Field\nAction\nRange: 90 feet\nArea: 30-foot-radius, 30-foot-high cylinder\nDuration: 1 minute\nConcentration: Required\nCost: 7 Qi\nHostile creatures treat the area as difficult terrain.\nA hostile creature makes a Wisdom saving throw when it:\n- Enters for the first time during a turn.\n- Starts its turn inside.\nFailed Save\n- 4d8 Psychic damage.\n- Gain a Nightmare Seed.\n- If already bearing a Seed, it becomes Drowsing until the start of its next turn: it may take an Action or Bonus Action, not both, and cannot take Reactions.\nSuccessful Save\n- Half damage.\n- No Seed.\nFeed the Field\nOnce per round when a creature inside fails a Dream, Illusion, Charmed, Frightened, sleep, or Nightmare saving throw, choose one:\n- Gain one Nightmare Essence.\n- Regain 2 Qi.\n- Grant yourself or one ally Temporary Hit Points equal to twice your Proficiency Bonus.\n- Move your Domain Armament 20 feet.\nDream Through the Weapon\nA bound weapon, bow, mirror, incense vessel, bell, pillow charm, or other legal Dream focus used as your Domain Armament may originate:\n- Nightmare Seed.\n- Devour Dream.\n- Sleepwalker Command.\n- Shared Nightmare Prison.\nA weapon-delivered Dream technique applies only to the first qualifying attack unless it explicitly states otherwise."
    }
  ],
  "Oath Ring": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Oath Ring",
      "text": "- Name: Oath Ring\n- Maximum: 1\n- Starting: 0\n- Gain: Gain or refresh 1 Oath Ring after planting your first watch in combat, using your seated Wheel’s Move (Sink the Heel or Share the Beat) or seeing a hostile creature enter your watch.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Keep the Threshold\n - Out You Go\n - Door Brace"
    }
  ],
  "Offering": [
    {
      "source": "tianxia.talent.spirit_companions.gentle_offering_method",
      "name": "Gentle Offering Method",
      "text": "- Gentle Offering Method: Giving a genuine Offering during a Short Rest reduces Bond Strain by 1 (-2 once per Long Rest for a deeply meaningful Offering)."
    },
    {
      "source": "tianxia.talent.spirit_companions.an_offering_of_breath",
      "name": "An Offering of Breath",
      "text": "An Offering of Breath (Void Realm, CL 21+)\nBonus Action\nRange: 60 ft\nCost: 6 CP\nReduce Bond Strain by 1. One of your spirits in range regains 6d10 HP. If you host the spirit, regain those HP yourself. You may immediately Manifest the Spirit Nature for free with one of its Simple Expressions."
    }
  ],
  "Old Light": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Old Light",
      "text": "- Name: Old Light\n- Maximum: 1\n- Starting: 0\n- Gain: Spend CP on a technique of this Foundation, hit a hostile creature with one or have a hostile creature fail a save against one.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Sovereign Ray\n - Distant Core Guard\n - Omen Witness"
    }
  ],
  "Omen": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Omen",
      "text": "- Name: Omen\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Omen when you roll Initiative, use Pulse Reading on a hostile creature, hit one with a technique of this Foundation or use your seated Wheel’s Move (Tiger's Mark). Refresh the Omen if held.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Wake the Sleeper\n - Dust in the Cut"
    }
  ],
  "Omen Die": [
    {
      "source": "tianxia.tradition.spirit.fate_reader.feature.keep_the_discarded_die",
      "name": "Keep the Discarded Die",
      "text": "CL23 — Keep the Discarded Die\nOnce per round, when Invoke the Omen replaces an attack roll or saving throw, you may gain 1 Fate Tension to keep the displaced d20 as your new Omen die. You must still be below maximum Fate Tension after paying. You can invoke that die only for a different creature."
    },
    {
      "source": "tianxia.tradition.spirit.fate_reader.feature.stake_the_ending",
      "name": "Stake the Ending",
      "text": "CL33 — Stake the Ending\nWhen you create a Borrowed Ending, you may move your Omen die into its token. While the token lasts, the bearer may invoke that die on its own attack roll or saving throw for free without a Reaction, even if you become Fate-Tangled. If the replacement turns failure into success, the bearer immediately regains 30d10 Hit Points. An unused die expires with the token."
    }
  ],
  "Openings": [
    {
      "source": "tianxia.talent.the_piercing_needle.court_of_measured_openings_martial_domain",
      "name": "Court of Measured Openings",
      "text": "Court of Measured Openings (Martial Domain)\nAction or Bonus Action\n30-ft Emanation\nDuration: 1 minute\nCost: Expend Martial Focus\n1/Short Rest\nEvery twitch, inhale, and weight-shift inside your court becomes glaringly transparent:\n- Your first attack each turn against any enemy inside the Domain has Advantage without needing to Feint.\n- Gain one extra Reaction per round usable exclusively for Parry and Riposte / Parry Anything.\n- Your Needle attacks score a Critical Hit on 19–20 inside the Domain."
    },
    {
      "source": "tianxia.talent.primal_chaos.six_is_enough",
      "name": "Six Is Enough",
      "text": "Six Is Enough\nWhile your Shape has exactly six Openings\nYour Shape has +2 AC and Advantage on all saving throws. Once per turn when it hits, you may move 15 feet without provoking Opportunity Attacks."
    }
  ],
  "Overflow Calamity": [
    {
      "source": "tianxia.subpath.qi.tribulation_vessel.feature.walking_tribulation",
      "name": "Walking Tribulation",
      "text": "CL18 — Walking Tribulation\nBonus Action\nDuration: 1 minute\nCost: 8 Qi\nLimit: Once per scene\nYou become a mobile convergence of preserved calamities.\nWhen activated, gain three overflow Calamity Charges. These Charges:\n- May exceed your normal maximum.\n- May be any types you choose from calamities you have previously survived.\n- Disappear when the transformation ends.\nFor the duration:\n- Gain Resistance to Acid, Cold, Fire, Lightning, and Thunder damage.\n- Gain Resistance to Bludgeoning, Piercing, and Slashing damage.\n- You may gain Calamity Charges twice per round when they come from different triggering events.\n- Spending one Charge grants two different normal or typed benefits.\n- Furnace Response costs 1 Charge instead of 2 once per round.\n- Tribulation Release costs 0 Qi once per turn.\n- Tribulation Release may originate from any point within 30 feet of you.\nCalamity Aura\nA hostile creature makes a Dexterity saving throw when it:\n- Enters a space within 15 feet of you for the first time during a turn.\n- Starts its turn within 15 feet of you.\nA creature is affected once per turn.\nChoose one damage type represented by a Charge you currently possess.\nFailed Save:\n- 3d8 selected damage.\n- Apply one associated Calamity secondary effect from Tribulation Release.\nSuccessful Save:\n- Half damage.\n- No secondary effect.\nHeaven Strikes Twice\nOnce during the activation, when a creature succeeds on a saving throw against your Tribulation Release, force it to repeat the saving throw.\nIt must use the new result.\nThis is not a reroll granted by luck. It is a second descending wave of the stored tribulation.\nVessel Breaks Before the Calamity\nIf Walking Tribulation ends while you have four or more unspent overflow or normal Charges:\n- Take 1d8 Force damage per unspent Charge beyond three.\n- This damage cannot be reduced by Tribulation Vessel features.\nAll overflow Charges then disappear.\nNormal Charges remain, up to your normal maximum."
    }
  ],
  "Overkindled Mark": [
    {
      "source": "tianxia.talent.yang.twofold_rising_seal_breaking_warmth_flame_mantle#radiant_overpressure",
      "name": "Radiant Overpressure",
      "text": "- Radiant Overpressure (2 CP on spending Overkindled Mark): Target glows with 10-ft Bright Light—cannot benefit from Invisibility until your next turn."
    },
    {
      "source": "YANG_BASE_FORCE_THE_RISING",
      "name": "Force the Rising",
      "text": "Kindle the Rising, Force the Rising & Rising Thread\n- Force the Rising (Reaction, 60 ft, 0 CP): When a visible enemy hits with an attack, forces a save, heals, spends CP, or casts a spell, brand it with an Overkindled Mark."
    }
  ],
  "Pack Echo": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Pack Echo",
      "text": "- Name: Pack Echo\n- Maximum: 1\n- Starting: 0\n- Gain: Hit a hostile creature with a technique of this Foundation while an ally is within 30 feet of you or the target. Any hit on a hostile beast, monstrosity, spirit beast or demon beast also counts.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Pack-Marrow Strike\n - Marrow Pack Guard\n - Beast-Sense Witness"
    }
  ],
  "Palm Seal": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Palm Seal",
      "text": "- Name: Palm Seal\n- Maximum: 1\n- Starting: 0\n- Gain: Press the Seal puts 1 Palm Seal on a weapon or shield. Stamping ends your previous seal.\n- Timing: after stamping\n- Frequency: once per use of Press the Seal\n- Expiry: end of your next Long Rest\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Wake the Edge\n - Brace the Rim"
    }
  ],
  "Pattern": [
    {
      "source": "tianxia.talent.formations.additional_pattern_repeatable",
      "name": "Additional Pattern",
      "text": "- Additional Pattern (Repeatable): Learn 1 additional Basic Pattern, old or new."
    },
    {
      "source": "tianxia.talent.drunken_style.laughing_at_certain_death_no_pattern_the_world_swings_wide_falling_upward#no_pattern_to_counter",
      "name": "No Pattern to Counter",
      "text": "- No Pattern to Counter: While Focused, Advantage on saves/checks against divination, movement-locking, or pattern-reading counters."
    }
  ],
  "Pearl": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Pearl",
      "text": "- Name: Pearl\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Pearl when you roll Initiative, use your seated Wheel’s Move (Slip the Net or Tiger's Mark), succeed on a Wisdom save or a hostile creature misses you. Refresh a Pearl you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Return the Look\n - Late Reflection\n - Pearl Flash"
    }
  ],
  "Perfect Lot": [
    {
      "source": "tianxia.talent.harvesting_gathering.heavenly_material_recognition_sovereign_clean_cut_realm_evolutions#sovereign_clean_cut",
      "name": "Sovereign Clean Cut",
      "text": "Heavenly Material Recognition & Sovereign Clean Cut (Realm Evolutions)\nRequires: CL 15+\n- Sovereign Clean Cut (Jade Knife, 8 CP): On Very Rare/Legendary harvests, success creates a Pure Lot, beat-by-5 creates a Perfect Lot, fail by ≤ 5 still yields a Normal Lot, and deep failure lets you spare the source unharmed."
    },
    {
      "source": "tianxia.talent.harvesting_gathering.keep_the_root_alive",
      "name": "Keep the Root Alive",
      "text": "Keep the Root Alive (Heavenly Emperor Realm, CL 31+)\nBonus Action\nRange: 90 ft\nCost: 10 CP\nDuration: 1 minute\nOpen one sealed Pure or Perfect Lot. Place three sprigs from it on different willing allies in range. Each sprig dissolves when its bearer becomes Bloodied or starts a turn Bloodied, restoring 14d10 HP and ending Bleeding. A Perfect Lot also ends Poisoned and grants 6d10 Temporary HP. The Lot is consumed when opened."
    }
  ],
  "Pill Impurity": [
    {
      "source": "tianxia.talent.alchemy.pill_devouring_volatile",
      "name": "Pill Devouring",
      "text": "Pill Devouring (Volatile)\nRequires: CL 10+\nBonus Action\nDuration: 1 minute (no Concentration)\nCost: Consume 1 pill or 100 ST reagent\nUse Limit: 1/Short Rest\nSwallow raw unrefined potency: gain 6d8 Temporary HP, +2 to Alchemy Save DCs, +15 feet Speed, and add +2d6 damage to your Field Formulae for 1 minute (gain 1 Pill Impurity when it ends)."
    },
    {
      "source": "tianxia.talent.alchemy.heaven_defying_resurrection_pills_legendary_recipes#heaven_defying_pill",
      "name": "Heaven-Defying Pill",
      "text": "Heaven-Defying & Resurrection Pills (Legendary Recipes)\n- Heaven-Defying Pill (Legendary, DC 28, 30 days, 1/year): Craft legendary permanent-boon pills (Body Rebuilding, Meridian Rebirth, Tribulation Shield, or Great Breakthrough Pill granting +5 + Advantage on a Realm breakthrough). Select one legendary formula each time you learn this talent: Ability Formula (permanently raise one ability score by +2, up to the campaign Realm cap, 1/lifetime per consumer), Heavenly Purification Formula (purge one major curse, severe poison, spiritual injury, alchemical corruption, or Pill Impurity crisis, Secret, divine, or artifact afflictions may require an opposed check), or Heavenly Resistance Formula (grant one daily use of Legendary Resistance per Long Rest, 1/lifetime per consumer)."
    }
  ],
  "Plume": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Plume",
      "text": "- Name: Plume\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Halt or Tiger's Mark), roll Initiative or see a hostile creature within 60 feet attack an ally.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Scarlet Alarm\n - Catcall"
    }
  ],
  "Prepared Talisman": [
    {
      "source": "tianxia.talent.talismans.hidden_sleeve_preparation",
      "name": "Hidden Sleeve Preparation",
      "text": "Script, Trigger & Preparation Talents\n- Hidden Sleeve Preparation: +2 Prepared Talisman Limit and draw/stow 1 prepared talisman free each turn."
    },
    {
      "source": "tianxia.talent.talismans.talisman_spirits_bombs_permanent_jade#talisman_spirit",
      "name": "Talisman Spirit",
      "text": "Talisman Spirits, Bombs & Permanent Jade\nRequires: CL 10+\n- Talisman Spirit (Action, 1 min, 6 CP): Animate a prepared talisman (AC 15, 5 × PB HP, Fly 30 ft Hover) that carries and flies another prepared talisman into position and triggers it on your command."
    }
  ],
  "Prepared Vessel": [
    {
      "source": "tianxia.talent.spirit_companions.avatar_hosting_court_between_breaths#heaven_sealing_binding",
      "name": "Heaven-Sealing Binding",
      "text": "- Heaven-Sealing Binding (Forbidden, 1-hour Ritual, 7 CP): Ritually seal a defeated, willing, or contained Great Spirit into a prepared vessel, shrine, formation, or relic."
    },
    {
      "source": "tianxia.talent.puppetry.ironwood_practice_body_vessel",
      "name": "Ironwood Practice Body",
      "text": "- Ironwood Practice Body (Vessel): Customize your prepared vessel on a Long Rest: Guard Body (+2 AC), Running Body (+10 ft Speed), Needle Body (10-ft Piercing Puppet Strike), Heavy Body (Advantage vs forced movement, -5 ft Speed), or Tool Body (operates 1 mundane tool)."
    }
  ],
  "Pressure Anchor": [
    {
      "source": "TAL_FORCE_DISMISS_ANCHOR#pressure_anchor",
      "name": "Pressure Anchor",
      "text": "- Pressure Anchor: You always count as your own Pressure Anchor. Maintain up to PB external Pressure Anchors on willing creatures, unattended objects, or 5-ft surfaces (last 1 hour, dismiss freely)."
    }
  ],
  "Prop Root": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Prop Root",
      "text": "- Name: Prop Root\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Sink the Heel or Slip the Net), enter water or Difficult Terrain on your turn, or hit a hostile creature with a melee attack.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Raise the Ford\n - Ebb at the Knee"
    }
  ],
  "Pulse Seal": [
    {
      "source": "LIFE_BASE_LIFE_INITIATION",
      "name": "Life Initiation",
      "text": "Read the Pulse & Life Initiation\nBonus Action (or Action for deeper diagnosis)\nRange: Touch\nAutomatically recognize bleeding, poison, disease, shock, 0 HP, Blinded, Deafened, Paralyzed, and Poisoned; place a Pulse Seal on the target. You may use your Life key ability for Medicine checks to stabilize or diagnose."
    },
    {
      "source": "LIFE_BASE_READ_THE_PULSE",
      "name": "Read the Pulse",
      "text": "Read the Pulse & Life Initiation\nBonus Action (or Action for deeper diagnosis)\nRange: Touch\nAutomatically recognize bleeding, poison, disease, shock, 0 HP, Blinded, Deafened, Paralyzed, and Poisoned; place a Pulse Seal on the target. You may use your Life key ability for Medicine checks to stabilize or diagnose."
    }
  ],
  "Pure Lot": [
    {
      "source": "tianxia.talent.harvesting_gathering.rare_site_survey_realm_evolution_source_sparing_harvest#cleansing_at_the_source",
      "name": "Cleansing at the Source",
      "text": "Rare Site Survey (Realm Evolution) & Source-Sparing Harvest\n- Cleansing at the Source (3 CP): Purge poison, rot, blood-taint, or Bruised damage during extraction (Pure Lot on beat-by-5)."
    },
    {
      "source": "tianxia.talent.harvesting_gathering.spirit_herb_appraisal_realm_evolution_jade_knife_clean_cut#jade_knife_clean_cut",
      "name": "Jade Knife Clean Cut",
      "text": "Spirit-Herb Appraisal (Realm Evolution) & Jade Knife Clean Cut\nRequires: CL 5+\n- Jade Knife Clean Cut (1 CP before Clean Harvest): Success creates a Pure Lot; failing by ≤ 5 still yields a Normal Lot."
    }
  ],
  "Qi": [
    {
      "source": "authority/bible/01_cultivators_handbook/05_qi_cultivation.md",
      "name": "Qi",
      "text": "Cultivation Points: Qi (Qi CL × Key Mod, minimum 2 × Qi CL)\nRecovery: Short Rest: Qi equal to Qi CL (1/Long Rest) · Long Rest: Half max Qi · Full Cultivation Session: Full (1/Long Rest)"
    }
  ],
  "Quick Beat": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Quick Beat",
      "text": "- Name: Quick Beat\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature on your turn with a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Knock Through\n - Catch the Return\n - Steal the Interval"
    }
  ],
  "Quicksilver Mass": [
    {
      "source": "tianxia.subpath.qi.living_quicksilver_immortal_embryo.feature.thousandfold_quicksilver_court",
      "name": "Thousandfold Quicksilver Court",
      "text": "CL14 — Thousandfold Quicksilver Court\nYou may maintain two Quicksilver Bodies.\nDistributed Existence\nWhile at least one Body remains:\n- You cannot be killed solely by decapitation, dismemberment, or destruction of one body segment.\n- An effect must destroy your complete living substance or explicitly erase the Immortal Embryo to kill you in that manner.\n- You may perceive from every Body simultaneously.\n- Qi Sensing originates from every Body.\n- You know the location and condition of every Body on the same plane.\nThis does not protect against:\n- Hit Point loss.\n- Instant death that destroys all substance.\n- Void erasure.\n- Soul destruction.\n- A Secret Law explicitly targeting the Immortal Embryo.\nMultiple Origins\nOnce per turn, when activating a Qi-powered feature with an area, choose two different legal origins among yourself, your Bodies, and your Domain Armament.\nResolve the feature from both origins under these rules:\n- Pay its cost once plus 2 additional Qi.\n- Damage and healing apply once to each creature, even if areas overlap.\n- A creature affected from both origins makes one saving throw with Disadvantage.\n- A creature hit by attacks from both origins takes the higher damage result, not both, unless the feature explicitly supports multiple attacks.\n- Once-per-activation secondary effects apply once.\n- Weapon-delivered techniques still apply only to the first qualifying attack unless explicitly expanded.\nQuicksilver Replacement\nReaction\nTrigger: You would be reduced to 0 Hit Points but not killed outright.\nCost: Destroy one Quicksilver Body within 120 feet and spend 2 Quicksilver Mass\nInstead:\n- Remain at 1 Hit Point.\n- Teleport to the destroyed Body’s space.\n- End Grappled and Restrained on yourself.\n- Gain Temporary Hit Points equal to twice your Proficiency Bonus.\nQuicksilver Replacement can be used once per scene."
    },
    {
      "source": "tianxia.subpath.qi.living_quicksilver_immortal_embryo.feature.divide_the_immortal_embryo",
      "name": "Divide the Immortal Embryo",
      "text": "CL6 — Divide the Immortal Embryo\nCreate Quicksilver Body\nBonus Action\nRange: 15 feet\nCost: 2 Qi or 1 Quicksilver Mass\nCreate one Quicksilver Body in a legal unoccupied space.\nYou may maintain one Body at CL6, two at CL10, and three at CL18.\nQuicksilver Body Statistics\n- Size: Your size.\n- AC: Your AC.\n- Hit Points: 2 × your Qi Cultivation CL.\n- Speed: Your walking Speed.\n- Resistances: Poison; Bludgeoning, Piercing, and Slashing from ordinary weapons.\n- Immunities: Charmed, Frightened, Poisoned.\n- Source CL: Your CL.\nA Body:\n- Is a cultivation projection composed of your actual immortal substance.\n- Is not a separate creature for initiative.\n- Occupies space and can be targeted.\n- Cannot attune items.\n- Cannot independently use limited-use item properties.\n- Cannot create another Body.\n- Cannot regain Hit Points except through Rejoin or a feature specifically repairing cultivation assets.\nMove Bodies\nOnce during each of your turns, move each Body up to its Speed without using an action.\nBody Origin\nA Qi-powered feature may originate from:\n- You.\n- One Quicksilver Body.\n- Your Mercurial Domain Armament.\nA single activation uses one origin unless it explicitly permits multiple origins.\nExchange Substance\nReaction\nTrigger: An attack roll hits you or one Quicksilver Body.\nCost: 1 Quicksilver Mass\nLimit: Once per round\nExchange positions with one Body within 60 feet.\nThe attack resolves against the arriving target using the same attack roll.\nIf the arriving target is no longer legal for the attack due to range, line of sight, line of effect, or another requirement, the attack misses.\nExchange Substance is teleportation and can be blocked by spatial locks, sealed Formations, planar boundaries, or artifact restraints.\nRejoin\nOnce during each of your turns, absorb one adjacent Body without using an action.\nChoose one:\n- Regain Hit Points equal to the Body’s remaining Hit Points.\n- Regain 1 Quicksilver Mass.\n- End one Grappled or Restrained condition on yourself whose Source CL is no higher than yours.\nRejoining destroys the Body."
    }
  ],
  "Reagent Stock": [
    {
      "source": "ALCHEMY_BASE_REAGENT_STOCK",
      "name": "Reagent Stock",
      "text": "- Reagent Stock: Every Long Rest you freely prepare combat vials, smoke tubes, and volatile pellets up to PB + Alchemy Key Mod uses (free basic stock replenished from ordinary foraging/supplies, special recipes use their own pills)."
    }
  ],
  "Rebirth Ember": [
    {
      "source": "tianxia.subpath.body.phoenix_rebirth_body.feature.cinder_blood",
      "name": "Cinder Blood",
      "text": "CL3 - Cinder Blood\nGain Resistance to Fire damage.\nAt the start of your turn, spend 1 Rebirth Ember to regain 1d8 + your Body Refining key ability modifier Hit Points, increasing to 2d8 at CL11 and 3d8 at CL17. This requires no action and functions once per turn, but not while at 0 Hit Points."
    },
    {
      "source": "tianxia.subpath.body.phoenix_rebirth_body.feature.flame_wing_rush",
      "name": "Flame-Wing Rush",
      "text": "CL10 - Flame-Wing Rush\nWhenever you spend a Rebirth Ember through Cinder Blood, move up to half your Speed without provoking.\nUntil the end of the turn, the first unarmed strike you hit with deals an additional 2d8 Fire or Radiant damage.\nMoving through open flame or burning terrain during this movement does not damage you or count as difficult terrain."
    }
  ],
  "Red Gate Pulse": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Red Gate Pulse",
      "text": "- Name: Red Gate Pulse\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature with a melee technique of this Foundation, take damage from an enemy within 10 feet, or succeed on a Strength or Constitution save against an enemy forcing you to move, knocking you Prone, Grappling or Restraining you.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Red Gate Crush\n - Shoulder-Gate\n - Red Gate Surge"
    }
  ],
  "Reed Flex": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Reed Flex",
      "text": "- Name: Reed Flex\n- Maximum: 1\n- Starting: 0\n- Gain: A hostile creature misses you with an attack after you have walked at least 10 feet since the start of your last turn.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Reed Slip\n - Bend-Without-Breaking Guard\n - Reed Recovery"
    }
  ],
  "Reflection Trace": [
    {
      "source": "tianxia.tradition.spirit.mirror_speaker.feature.strike_the_silver_side",
      "name": "Strike the Silver Side",
      "text": "CL23 — Strike the Silver Side\nWhen Inverted Glance makes an attack miss, you may use Exchange With the Image on the protected creature and your Reflection Double for free, with the creature’s consent. If the attacker bears a Reflection Trace, the Double may move up to its Speed before the exchange, carrying the ally’s destination with it."
    },
    {
      "source": "tianxia.tradition.spirit.mirror_speaker.feature.inverted_glance",
      "name": "Inverted Glance",
      "text": "CL6 — Inverted Glance\nYou catch hostile intention in the attacker’s reflected motion and turn that discrepancy against it.\nReaction\nTrigger: A creature you can perceive targets you or an ally within 30 feet with an attack, or forces you or that ally to make an Intelligence, Wisdom, or Charisma saving throw\nCost: 2 Resonance\nRequirement: The triggering creature or protected creature has a valid reflection you can perceive\nChoose the triggering creature. It makes a Wisdom saving throw.\nFailed Save: Choose one result:\n- The triggering attack is made with Disadvantage.\n- The protected creature makes the triggering saving throw with Advantage.\n- If the triggering effect would charm, frighten, possess, deceive, alter memory, or change identity, the protected creature also gains Temporary Hit Points equal to Wisdom modifier + Proficiency Bonus after the roll resolves.\nThe triggering creature then takes 2d8 + Wisdom modifier Psychic damage if it bears your Reflection Trace.\nSuccessful Save: The protected creature gains +2 to AC against the triggering attack or +2 to the triggering saving throw. Apply this bonus after seeing the roll but before the outcome is finalized.\nReflected Consequence\nIf Inverted Glance causes the triggering attack to miss or the saving throw to succeed, you may spend 1 additional Resonance to place a Reflection Trace on the triggering creature. If it already bears your trace, choose one ordinary Spiritual Pressure effect for it until the start of its next turn.\nInverted Glance can affect one triggering attack or saving throw only once. A reflected reroll, reaction, or correction cannot recursively trigger another Inverted Glance from you on the same roll."
    }
  ],
  "Remnant": [
    {
      "source": "foundation.ash_born_remnant_core_v0_2B.generate_remnant_cinder",
      "name": "Generate Remnant Cinder",
      "text": "Features\n - Generate Remnant Cinder: After a listed event, gain 1 Remnant Cinder if you have none."
    },
    {
      "source": "foundation.ash_born_remnant_core_v0_2B.remnant_core_reserve",
      "name": "Remnant Core Reserve",
      "text": "Features\n - Remnant Core Reserve: Your maximum CP increases by your Proficiency Bonus. You have Advantage on saves against fear and possession."
    }
  ],
  "Remnant Cinder": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Remnant Cinder",
      "text": "- Name: Remnant Cinder\n- Maximum: 1\n- Starting: 0\n- Gain: When you spend CP on a technique of this Foundation, a hostile creature within 60 feet of you falls to 0 Hit Points, or you succeed on a save against fear or possession.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Last Cinder Guard\n - Ash-Remnant Strike\n - Survivor Cinder Breath"
    }
  ],
  "Reply": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Reply",
      "text": "- Name: Reply\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Reply after you roll Initiative, use your seated Wheel’s Move (Halt) or hit a hostile creature with a technique of this Foundation. Refresh a Reply you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Answer Back\n - Clear the Road\n - Crack the Reed"
    }
  ],
  "Resonance": [
    {
      "source": "authority/bible/01_cultivators_handbook/06_spirit_awakening.md",
      "name": "Resonance",
      "text": "Cultivation Points: Resonance (Spirit CL × WIS mod, minimum 2 × Spirit CL)\nRecovery: Short Rest: Resonance equal to Spirit CL (1/Long Rest) · Long Rest: Half max Resonance · Full Cultivation Session: Full (1/Long Rest)"
    }
  ],
  "Revealing Ember": [
    {
      "source": "tianxia.subpath.qi.cinder_heart_cultivator.feature.borrowed_ember",
      "name": "Borrowed Ember",
      "text": "CL23 — Borrowed Ember\nAn ally wielding or wearing your Promethean Gift can see through your Revealing Ember as you do. When that ally hits the marked creature, it may consume the ember to add 5d10 Fire damage to the hit and choose Bank the Heat or Ride the Flame for itself."
    },
    {
      "source": "tianxia.subpath.qi.cinder_heart_cultivator.feature.cinder_touch",
      "name": "Cinder Touch",
      "text": "CL3 — Cinder Touch\nGain Resistance to Fire damage.\nOnce per turn, when one of your Qi-powered techniques deals damage, one creature damaged by the activation takes additional Fire damage equal to your Proficiency Bonus.\nRevealing Ember\nAfter applying Cinder Touch, mark the damaged creature with a visible ember until the start of your next turn. While marked:\n- It sheds Dim Light in a 5-foot radius.\n- It cannot benefit from Invisible against you.\n- It cannot Hide from you using darkness, smoke, ash, or heat distortion alone.\n- Its location is revealed to you while within 60 feet and on the same plane.\nA creature may bear one Revealing Ember from you."
    }
  ],
  "Ring": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Ring",
      "text": "- Name: Ring\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Still the Mind or Slip the Net), succeed on a Wisdom or Charisma save, or hit a hostile creature within 10 feet.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Price of a Step\n - Coil Around the Mind\n - Second Turn of the Coil"
    }
  ],
  "Rising Mark": [
    {
      "source": "TAL_YANG_SPENDING_A_RISING_MARK",
      "name": "Spending a Rising Mark",
      "text": "Spending a Rising Mark (No Action, 1/round, 2/round in Sovereign Form)\nWhen a marked subject acts, spend its mark for one response:\n- Kindled Responses:\n - Complete Force: Add +1d6 + key mod (2d6 CL 5, 3d6 CL 10, 4d6 CL 15) to an ally's damage roll.\n - Complete Aim: Add +1d4 (+1d6 CL 10) to an ally's attack roll, OR subtract 1d4 from 1 enemy's save against the ally.\n - Complete Step: Add +10 ft Speed (+15 ft CL 10) for the ally's turn.\n - Complete Resolve: Add +1d4 (+1d6 CL 10) to an ally's saving throw.\n - Complete Breath: Add +1d6 + PB to an ally's healing or Temp HP gained.\n- Overkindled Responses:\n - Overheat Force: After the foe attacks, deals damage, or forces a save, it burns for 1d6 + key mod Fire or Radiant (2d6 CL 5, 3d6 CL 10, 4d6 CL 15).\n - Overexpose: When the foe tries to Hide, turn Invisible, or slip into shadow, it flashes bright—failing Stealth/obscurement until your next turn.\n - Overcommit Step: When the foe moves 10+ ft, push it 5 ft farther in its movement direction or deny its Reactions until your next turn.\n - Overgrown Recovery: When the foe regains HP, gains Temp HP, or restores CP, the first damage roll against it before the start of your next turn adds +PB damage.\n - Overstrain Technique: When the marked foe spends CP, uses a spell slot, activates a limited-use feature, or uses a named cultivation technique, if it uses that same named spell, Aspect talent, forged technique, creature action, or cultivation ability again before the end of its next turn, it immediately gains an Overkindled Mark after the repeated ability resolves."
    },
    {
      "source": "TAL_YANG_KINDLED_RESPONSES#complete_resolve",
      "name": "Complete Resolve",
      "text": "Spending a Rising Mark (No Action, 1/round, 2/round in Sovereign Form)\nWhen a marked subject acts, spend its mark for one response:\n - Complete Resolve: Add +1d4 (+1d6 CL 10) to an ally's saving throw."
    }
  ],
  "Rivalry Mark": [
    {
      "source": "tianxia.talent.beauty.world_adorning_gesture_radiant_rivalry_name_written_in_silk#radiant_rivalry",
      "name": "Radiant Rivalry",
      "text": "World-Adorning Gesture, Radiant Rivalry & Name Written in Silk\nRequires: CL 10+\n- Radiant Rivalry: Whenever a chosen marked foe succeeds on a save against your Beauty talent, gain a Rivalry Mark; spend it to add +PB to a roll against it or impose −1d6 on its next save against you."
    },
    {
      "source": "tianxia.talent.beauty.world_adorning_gesture_radiant_rivalry_name_written_in_silk",
      "name": "World-Adorning Gesture, Radiant Rivalry & Name Written in Silk",
      "text": "World-Adorning Gesture, Radiant Rivalry & Name Written in Silk\nRequires: CL 10+\n- World-Adorning Gesture (Action, 60 ft, 20-ft sphere, 1 min, 3 CP): Create Adorned Terrain: allies gain Advantage on Performance, Acrobatics, and saves vs Frightened; enemies have Disadvantage on Stealth and saves vs your Beauty talents.\n- Radiant Rivalry: Whenever a chosen marked foe succeeds on a save against your Beauty talent, gain a Rivalry Mark; spend it to add +PB to a roll against it or impose −1d6 on its next save against you.\n- Name Written in Silk (2 CP): Extend a 1-minute social Charm into a 24-hour lingering Beauty Mark (Advantage on peaceful social checks until betrayed)."
    }
  ],
  "Root Feed": [
    {
      "source": "TAL_VERDANT_GROWTH_FEED_THE_ROOT#feed",
      "name": "Feed the Root",
      "text": "- Feed the Root (Passive, 1/turn): Place a Growth Mark near a Living Claim to gain 1 Root Feed."
    },
    {
      "source": "TAL_VERDANT_GROWTH_FEED_THE_ROOT",
      "name": "Feed the Root",
      "text": "Sow Living Claim & Feed the Root\n- Feed the Root (Passive, 1/turn): Place a Growth Mark near a Living Claim to gain 1 Root Feed."
    }
  ],
  "Ruin Trace": [
    {
      "source": "tianxia.talent.destruction.catastrophe_engine_ruin_that_remembers_tactical_ruin#ruin_that_remembers",
      "name": "Ruin That Remembers",
      "text": "Catastrophe Engine, Ruin That Remembers & Tactical Ruin\n- Ruin That Remembers (+2 CP): Leave a 1-minute Ruin Trace on a damaged foe; your next Destructive Blast consumes it for +3 Destruction Dice."
    },
    {
      "source": "tianxia.talent.destruction.the_ruin_underfoot",
      "name": "The Ruin Underfoot",
      "text": "The Ruin Underfoot (Heavenly Emperor Realm, CL 31+)\nBonus Action\nRange: 120 ft\nCost: 10 CP\nConsume a foe's Ruin Trace or a Sealed Pearl in range. Fire a 120-foot line, 15 feet wide, from its space. Choose Blast Types as for Destructive Blast. Creatures in the line, including its origin, make a Dexterity save. On a failure they take 34d10 damage and suffer the blast's secondary effects. On a success they take half damage only."
    }
  ],
  "Saber Wound": [
    {
      "source": "SABERS_BASE_CRUEL_EDGE_METHOD",
      "name": "Cruel Edge Method",
      "text": "Five Saber Methods (Choose 1 When Learning Way of the Saber)\n- Cruel Edge Method: Once per turn when dealing Slashing damage with Way of the Saber, apply 1 Saber Wound (max 2 on target)."
    },
    {
      "source": "tianxia.talent.sabers.red_trail_pursuit_pursuit_reaction_when_a_foe_you_hit_this_round_moves_away_0_cp",
      "name": "Red Trail Pursuit",
      "text": "- Red Trail Pursuit (Pursuit, Reaction when a foe you hit this round moves away, 0 CP): Chase up to half your Speed and make 1 saber attack if you reach it (no Opportunity Attacks from targets bearing your Saber Wound)."
    }
  ],
  "Satiety": [
    {
      "source": "tianxia.talent.hunger.marrow_furnace_pulse_mantle",
      "name": "Marrow-Furnace Pulse",
      "text": "- Marrow-Furnace Pulse (Mantle): Once per turn when spending CP during Mantle, gain PB Temp HP (or +PB damage with Demon-Beast Satiety for +1 Impurity at end)."
    },
    {
      "source": "tianxia.talent.hunger.beast_bone_broth_predator_s_course",
      "name": "Beast-Bone Broth & Predator's Course",
      "text": "- Beast-Bone Broth & Predator's Course: Store bone/shell meals as Bone Satiety (unlocks Thick Hide at 2 × PB at CL 5); Predator Step adds +10 ft jump and Advantage tracking Bloodied foes."
    }
  ],
  "Scarlet Tail": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Scarlet Tail",
      "text": "- Name: Scarlet Tail\n- Maximum: 1\n- Starting: 1\n- Gain: Finish a short or long rest, or use your seated Wheel’s Move (Slip the Net or Stoke the Coals) while you lack a tail.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: none\n- Same Event: You must have the tail before the triggering event.\n- Spends:\n - Leave the Tail\n - Boiling Escape\n - Last Piece"
    }
  ],
  "Scent": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Scent",
      "text": "- Name: Scent\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Scent when you use your seated Wheel’s Move (Sink the Heel or Tiger's Mark) or damage a hostile creature with a technique of this Foundation. Refresh the Scent if you have one.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - After the Heel\n - Low Bite\n - Under the Leaves"
    }
  ],
  "Scripture Ash": [
    {
      "source": "tianxia.subpath.qi.cremation_cinder_heart.feature.kindle_the_prison",
      "name": "Kindle the Prison",
      "text": "CL23 — Kindle the Prison\nWhen Burn the Scripture yields Scripture Ash, you may consume it immediately to raise Cremation Prison around the target without an Action for 2 Qi. The Furnace Anchor gains Resistance to one damage type used by the burned effect for the Prison’s duration."
    },
    {
      "source": "tianxia.subpath.qi.cremation_cinder_heart.feature.fire_finds_the_missing_page",
      "name": "Fire Finds the Missing Page",
      "text": "CL33 — Fire Finds the Missing Page\nWhen an enemy inside Cremate Heaven and Earth activates the technique recorded in your Scripture Ash, you may consume the Ash as a Reaction. The enemy makes a Constitution save. On failure, the technique fails, its cost is spent and the enemy takes 34d10 Fire damage as Cremation Fire. On success, the technique resolves and the enemy takes half damage."
    }
  ],
  "Sealed Field Ration": [
    {
      "source": "tianxia.subpath.qi.culinary_cultivator.feature.sealed_field_rations",
      "name": "Sealed Field Rations",
      "text": "CL6 — Sealed Field Rations\nYou learn one additional Meal Course.\nWhenever you Prepare a Body-Tempering Meal, create a number of Sealed Field Rations equal to your Proficiency Bonus. Choose the type of each ration when it is made.\nA creature carrying a ration may consume it as a Bonus Action. Another creature may administer it to an adjacent willing or Unconscious creature as an Action.\nA ration remains potent for 24 hours and then becomes ordinary food. It is a physical preparation and can be stolen, destroyed, distributed, or rationed.\nRestorative Ration\nRegain 2d8 + your Qi Cultivation key ability modifier Hit Points.\nFortifying Ration\nGain Temporary Hit Points equal to 2d8 + your key ability modifier.\nBitter Ration\nRepeat one saving throw against Poisoned, disease, contaminated food or water, or a bodily toxin. Gain Advantage when the Source CL is no higher than yours.\nCourage Ration\nRepeat one saving throw against Frightened or a morale-breaking effect. Gain Advantage when the Source CL is no higher than yours.\nMarching Ration\nMove up to 15 feet without provoking Opportunity Attacks and ignore difficult terrain until the end of the current turn.\nBracing Ration\nGain Advantage on the next Strength, Constitution, or death saving throw before the end of the next turn.\nA creature can consume one Sealed Field Ration per turn. Creating additional rations outside meal preparation requires 10 minutes, actual ingredients, and 2 Qi for up to PB rations. Culinary Cultivators therefore prepare and distribute resources rather than producing unlimited emergency servings on demand."
    },
    {
      "source": "tianxia.subpath.qi.culinary_cultivator.feature.eat_on_the_march",
      "name": "Eat on the March",
      "text": "CL23 — Eat on the March\nYou may Deploy the Rations as a Bonus Action. Each recipient fed a Sealed Field Ration also gains that ration’s printed effect. A recipient eating a Marching Ration may split its movement before and after the other benefit, carrying one adjacent willing ally with it."
    }
  ],
  "Sealing Mark": [
    {
      "source": "tianxia.subpath.qi.cultivator_of_seals.feature.sealing_mark",
      "name": "Sealing Mark",
      "text": "CL10 — Sealing Mark\nAction\nRange: Touch\nTarget: One creature\nSaving Throw: Charisma\nChoose one Seal Grade before paying its cost.\nA willing creature may accept the Mark without a saving throw.\nA creature is Completely Subdued for this feature when at least one of the following is true:\n- It willingly accepts the Seal.\n- It is Unconscious or Incapacitated.\n- It is at 0 Hit Points and Stable.\n- It is at 0 Cultivation Points.\n- It is Restrained by your Chains of Qi.\n- It is imprisoned by your Prison of Law.\n- A campaign procedure has established complete defeat and lawful or coercive sealing.\nBeing Completely Subdued does not remove the saving throw unless the target willingly accepts. It permits stronger Grades and durations.\nFunctional Seal\nCost: 5 Qi\nChoose one exact category:\n- Teleportation.\n- Flight.\n- Becoming Incorporeal.\n- Shapechanging.\n- Creating new summoned creatures or Cultivation Assets.\n- Activating Audible techniques.\n- Manifesting a Spirit Awakening Domain.\n- One named Aspect.\n- One named Path feature.\n- One named Subpath feature.\n- One named item property.\n- Weapon-delivered cultivation techniques.\n- Domain Armament attacks, movement, or Remote Technique Origin.\nFailed Save: Suppressed for 1 minute.\nSuccessful Save: Suppressed until the start of your next turn.\nA resisting target repeats the save at the end of each turn when its CL is within 2 of yours or higher. A target 3–5 CL lower repeats every second turn. A target at least 6 CL lower receives no automatic repeated save.\nMeridian Seal\nCost: 7 Qi\nRequirement: The target is Prepared for Sealing, or you identified its circulation during the current scene.\nChoose one:\n- One named Aspect and all techniques sourced from it.\n- One Cultivation Point resource’s recovery.\n- Voluntary expenditure above your Proficiency Bonus during one turn.\n- One elemental or conceptual Qi channel recorded on the target.\n- All weapon-delivered cultivation techniques.\n- Domain Armament manifestation, attacks, movement, and remote origins.\n- One complete category of summons, transformations, or Formation commands.\nFailed Save: Suppressed for 1 minute.\nSuccessful Save: Suppressed until the start of your next turn.\nA Completely Subdued target that fails is sealed for 1 hour and receives no automatic repeated saves.\nCore Seal\nCost: 10 Qi\nLimit: Once per scene\nRequirement: The target is Completely Subdued or imprisoned by your Prison of Law.\nChoose one major cultivation structure:\n- One complete Path’s active features and Cultivation Point expenditure.\n- One Subpath and all features granted by it.\n- One Method and all benefits granted by it.\n- One Golden Core Form or equivalent Core engine.\n- Nascent Soul or an equivalent autonomous cultivation structure.\n- One Foundation’s active, triggered, and resource-spending benefits.\n- All Aspects known by the target.\n- All cultivated-item activations and Domain Armament functions.\nPassive mundane statistics, Hit Points, Hit Dice, ordinary movement, ordinary senses, and basic bodily functions remain unless the selected structure explicitly produces them.\nFailed Save: Suppressed for 1 hour.\nSuccessful Save: Suppressed until the start of your next turn.\nA target at least 6 CL lower that is Completely Subdued automatically fails unless protected by explicit anti-sealing authority.\nA target at least 3 CL higher downgrades Core Seal to Meridian Seal unless you also succeed on a Cultivation Check against its Cultivation Save DC or the save DC of the protecting effect.\nSealing Mark Anchor\nEvery Sealing Mark creates a visible or Qi-visible Anchor on the target.\n- AC: 17\n- Hit Points: 4 × your Qi Cultivation CL\n- Resistance: Bludgeoning, Piercing, and Slashing\n- Immunity: Poison and Psychic damage\n- Source CL: Your CL\nA creature adjacent to the target may use an Action to attack the Anchor, attempt a Cultivation Check against your Cultivation Save DC, or use explicit seal-breaking, purification, meridian-opening, or authority-overriding features.\nDestroying or lawfully breaking the Anchor ends the Mark. A creature may bear one Sealing Mark from you; a new Mark replaces the previous one.\nBreak the Seal\nA sealed target may use its Action and choose one price:\n- Spend Cultivation Points equal to your Proficiency Bonus.\n- Take 4d10 Force damage that cannot be reduced by the sealed structure.\n- Accept one level of Exhaustion.\nIt then repeats the Charisma save with Advantage.\n- On success, end a Functional or Meridian Seal.\n- Against Core Seal, reduce it to Meridian Seal until the start of the target’s next turn; a second successful Break the Seal ends it.\nThe target cannot choose a price it cannot actually pay."
    }
  ],
  "Sect Stores": [],
  "Severance Edge": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Severance Edge",
      "text": "- Name: Severance Edge\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature with an attack of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Sword-Bone Cut\n - Sheath-Bone Guard\n - Severing Clarity"
    }
  ],
  "Severance Mark": [
    {
      "source": "tianxia.subpath.qi.heaven_splitting_conceptual_severance.feature.the_seam_runs_both_ways",
      "name": "The Seam Runs Both Ways",
      "text": "CL23 — The Seam Runs Both Ways\nWhen Sever Connection cuts a link, you may place one Severance Mark on each endpoint, even if you already marked a target this turn. You may then use Minor Severance on either marked endpoint. If you cut a wielder from a Domain Armament, you may instead pull the inert Armament up to 60 feet toward you."
    },
    {
      "source": "tianxia.subpath.qi.heaven_splitting_conceptual_severance.feature.divide_heaven_and_earth",
      "name": "Divide Heaven and Earth",
      "text": "CL14 — Divide Heaven and Earth\nAction\nRange: 90 feet\nArea: A plane up to 60 feet long, 30 feet high, and 1 inch thick\nDuration: 1 minute\nConcentration: Required\nCost: 6 Qi\nCreate a visible or invisible conceptual division.\nChoose one relation that cannot cross the division.\nDivision of Passage\nCreatures and objects cannot physically cross.\nA creature attempting to cross makes a Strength or Charisma saving throw.\n- On failure, its movement ends in the nearest legal space.\n- On success, it crosses but takes 4d8 Force damage.\nDivision of Qi\nCultivation techniques, Cultivation Point transfer, Remote Technique Origin, Domain Armament control, and active Qi tethers cannot cross.\nA technique whose Source CL equals or exceeds yours may cross after its user succeeds on a Cultivation Check against your save DC.\nDivision of Sight\nVision, Truesight, visual divination, and line-of-sight targeting cannot cross.\nBlindsight, Tremorsense, or another sense crosses only when its physical medium remains connected around the division.\nDivision of Sound, audible commands, audible techniques, and sound-based communication cannot cross.\nThunder damage can cross only if its Source Rule does not require sound transmission and its Source CL equals or exceeds yours.\nDivision of Space\nTeleportation, portals, phasing, pocket-space access, summoning, and planar movement cannot cross.\nEqual/higher Secret or spatial authority requires a Cultivation Check against your save DC.\nDivision of Healing, Temporary Hit Points, condition removal, Cultivation Point restoration, and restorative tethers cannot cross.\nSelf-healing on either side remains functional.\nDivision of Command\nCompanion commands, Formation control, Domain Armament commands, possession control, and summoned-asset orders cannot cross.\nAssets retain their last legal instruction or default behavior.\nDivision of Cause and Effect\nA hostile or beneficial effect originating on one side cannot affect a target on the other side, even when its physical projectile or visual manifestation crosses.\nThis is the most demanding form.\n- Increase its Qi cost by 2.\n- A Source CL equal or higher may contest with a Cultivation Check each activation.\n- Secret, Karma, Fate, Samsara, and conceptual effects are not automatically blocked; they contest normally.\nMove the Division\nOnce during each of your turns, move or rotate the plane up to 10 feet without using an action.\nIt cannot pass through a creature. A creature in the new space chooses the nearest legal side.\nSevered Crossing\nA creature that forcibly crosses after succeeding on a save gains 1 Severance Mark."
    }
  ],
  "Shadow Mark": [
    {
      "source": "tianxia.talent.shadow.grasping_silhouette_imprint_1_cp_on_shadow_mark",
      "name": "Grasping Silhouette",
      "text": "- Grasping Silhouette (Imprint, +1 CP on Shadow Mark): Dex save or target is Restrained until the start of your next turn (-10 ft Speed even on save)."
    },
    {
      "source": "tianxia.talent.shadow.lingering_trace_imprint_1_cp",
      "name": "Lingering Trace",
      "text": "- Lingering Trace (Imprint, +1 CP): Extend a Shadow Mark to 8 hours—while within 1 mile, sense direction, life, consciousness, and mark status (track up to PB targets)."
    }
  ],
  "Shell Plate": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Shell Plate",
      "text": "- Name: Shell Plate\n- Maximum: 3\n- Starting: 3 when you roll Initiative\n- Gain: In combat, regrow 1 Shell Plate after you use your seated Wheel’s Move (Sink the Heel or Still the Mind) or end your turn in the space where you started it.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of combat\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Cast a Plate\n - Scrape Clean\n - Green Edge"
    }
  ],
  "Shroud": [
    {
      "source": "tianxia.talent.weather.lingering_mantle_persistent_shroud_2_cp",
      "name": "Lingering Mantle & Persistent Shroud",
      "text": "- Lingering Mantle & Persistent Shroud (+2 CP): Maintain 1 Sky Mantle or 1 Cloud Shroud without Concentration (Shroud ends after target passes 3 saves)."
    },
    {
      "source": "tianxia.talent.weather.core_stormlord_arts#pressure_cracking_shroud",
      "name": "Pressure-Cracking Shroud",
      "text": "Core Stormlord Arts\nRequires: CL 10+\n- Pressure-Cracking Shroud (2 CP): Spend 2 CP on a failed Shroud save inside matching gathered weather to strip enemy Resistance to that damage type for 1 round."
    }
  ],
  "Signal": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Signal",
      "text": "- Name: Signal\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Sink the Heel or Halt), roll Initiative, hit a hostile creature in melee or see an ally within 30 feet do so.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Clear the Tunnel\n - Set the Wedges"
    }
  ],
  "Silk": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Silk",
      "text": "- Name: Silk\n- Maximum: 1\n- Starting: 0\n- Gain: In combat, gain 1 Silk when you use your seated Wheel’s Move (Slip the Net or Still the Mind) or a hostile creature damages you. Refresh the Silk you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Close the Seam\n - Silk Dressing"
    }
  ],
  "Silver Drop": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Silver Drop",
      "text": "- Name: Silver Drop\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Silver Drop when you use your seated Wheel’s Move (Slip the Net), hit a hostile creature within 5 feet, succeed on a save against Poisoned or end Poisoned with Draw Venom. Refresh a drop you already hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Silver Fang\n - Moon in the Cup"
    }
  ],
  "Sketched Talisman": [],
  "Sky Nail": [
    {
      "source": "tianxia.subpath.qi.star_piercing_greatbow_cultivator.feature.pin_the_far_rank",
      "name": "Pin the Far Rank",
      "text": "CL23 — Pin the Far Rank\nWhile Braced, you may use Sky-Nailing Arrow on one creature that fails against Fortress-Piercing Shot. If it bears your Star Mark, you may carry it along the line to the first surviving barrier behind it, up to 60 feet, on a failed Sky Nail save. Apply Nail to the Earth there even if it was flying."
    },
    {
      "source": "tianxia.subpath.qi.star_piercing_greatbow_cultivator.feature.sky_nailing_arrow",
      "name": "Sky-Nailing Arrow",
      "text": "CL6 — Sky-Nailing Arrow\nYou fire an arrow that anchors motion, flight, and spatial escape.\nTrigger: You hit a creature with a greatbow-family weapon attack, Greatbow Domain Armament Attack, or greatbow-delivered technique.\nCost: 2 Qi\nLimit: Once per turn\nSaving Throw: Strength\nCreate a physical or projected Sky Nail embedded in the target or fixed through its Qi shadow.\nFailed Save\nFor 1 minute:\n- The target’s Fly Speed becomes 0.\n- It descends up to 60 feet immediately.\n- It cannot willingly teleport.\n- It cannot become Incorporeal.\n- Its Speed is reduced by 10 feet.\n- It cannot benefit from movement through a remote Formation route.\nThe target repeats the Strength saving throw at the end of each turn, ending the Sky Nail on a success.\nSuccessful Save\nUntil the start of your next turn:\n- Its Fly Speed is reduced by 20 feet.\n- It cannot willingly teleport.\nSafe and Violent Descent\nA creature descending because its Fly Speed becomes 0:\n- Falls normally after the initial 60-foot descent if still unsupported.\n- May use Featherfall, another flight source, a Reaction, or an ally’s feature if legally available.\n- Is not protected from falling damage by this Scripture.\nSky Nail Anchor\nThe Sky Nail can be targeted while the failed-save effect persists.\n- AC: Your Cultivation Save DC\n- Hit Points: 3 × your Proficiency Bonus\n- Resistance: Bludgeoning, Piercing, and Slashing\n- Immunity: Poison and Psychic damage\n- Source CL: Your CL\nDestroying or removing the Sky Nail ends the effect.\nThe target or an adjacent creature may use an Action to attempt removal.\nIt makes a Strength, Dexterity, Medicine, or relevant cultivation check against your Cultivation Save DC.\nSuccess: Remove the Nail.\nFailure: The Nail remains.\nRemoving a physical Sky Nail may deal 2d8 Piercing damage to the target unless the removal check used Medicine or an appropriate treatment feature.\nNail to the Earth\nWhen a grounded target fails its save and stands adjacent to a solid surface, choose to pin it to that surface.\nUntil the start of its next turn:\n- Its Speed becomes 0 instead of being reduced by 10 feet.\n- It cannot stand from Prone.\nAfterward, the ordinary failed-save Sky Nail effects continue."
    }
  ],
  "Smoke Trace": [
    {
      "source": "SMOKE_BASE_SMOKE_TRACE",
      "name": "Smoke Trace",
      "text": "- Smoke Trace: Catch a creature passing or attacking through your Smoke Veil (up to PB Traces, 1 free per round). Its Trace lasts through your next turn."
    }
  ],
  "Sorrow Burden": [
    {
      "source": "tianxia.tradition.spirit.grief_eater.feature.sorrow_comes_to_supper",
      "name": "Sorrow Comes to Supper",
      "text": "CL23 — Sorrow Comes to Supper\nWhen Taste of Sorrow marks a willing ally, you may use Eat the Bitter Memory on that ally as part of the same Reaction at its usual cost, regardless of distance. If you Consume or Suppress the triggering effect, its source becomes Resonance Marked by you until the end of your next turn. During that time, Weight of Mourning against that source costs no Sorrow Burden."
    },
    {
      "source": "tianxia.tradition.spirit.grief_eater.feature.taste_of_sorrow",
      "name": "Taste of Sorrow",
      "text": "CL3 — Taste of Sorrow\nReaction\nTrigger: A meaningful creature within 60 feet becomes Bloodied, Frightened, Charmed, possessed, reduced to 0 Hit Points, dies, or experiences a major emotional break\nGain 1 Sorrow Burden and choose the triggering creature. If it is willing or fails a Wisdom saving throw, it becomes Resonance Marked by you until the end of your next turn.\nYou learn the dominant emotional category around it: fear, grief, rage, guilt, love, emptiness, despair, relief, using the fixed Emotion Categories in this Tradition's Execution Notes.\nThis does not reveal the cause, hidden facts, exact memories, guilt’s truth, or whether the emotion is morally justified.\nCarry the First Tear\nOnce per round when an ally within 30 feet would suffer an ordinary Spiritual Pressure effect, you may spend 1 Sorrow Burden to take that effect instead. You may choose a different ordinary Spiritual Pressure effect that meaningfully represents the burden. This does not use your Reaction."
    }
  ],
  "Soul Fragment": [
    {
      "source": "tianxia.tradition.spirit.soul_warden_necromancer.feature.wake_beside_the_fallen",
      "name": "Wake Beside the Fallen",
      "text": "CL23 — Wake Beside the Fallen\nWhen Soul Harvest or Capture at the Brink gives you a Soul Fragment, you may spend it immediately to Raise Specter in an empty space beside its source without spending an Action or Resonance. The specter immediately performs Guard the Threshold or Spectral Strike, according to its kind."
    },
    {
      "source": "insight.soul-devouring-scripture",
      "name": "Soul-Devouring Scripture",
      "text": "Soul-Devouring Scripture\nRequires: Qi Devourer, access to a forbidden or predatory manual, CL12+ · Ability Bonus (+1): Constitution, Wisdom, Charisma\nAbility Increase (Level Selection): Increase your Constitution, Wisdom, or Charisma score by 1, to the maximum allowed by your current Realm.\nWhen Qi Devourer consumes essence from a sentient creature, you may take a deeper soul fragment.\nIf you do:\n- regain 4 additional Qi;\n- learn one dominant emotion, unresolved oath, major fear, or active spiritual allegiance carried by the victim; and\n- the victim suffers Soul Depletion.\nSoul Depletion\nUntil repaired, the victim has Disadvantage on its first saving throw in each scene against possession, dream intrusion, emotional manipulation, or soul damage; cannot yield another soul fragment to you; and displays a visible spiritual wound to Qi Sensing.\nSoul Depletion is repaired by one of the following:\n- a 1-hour spiritual treatment that succeeds on a Medicine or Cultivation Check against your Qi Cultivation Save DC;\n- Spiritual Exorcism whose Source CL is at least yours;\n- a Full Cultivation Session performed under a soul-repair Method, Foundation, Spirit, or Samsara Source Rule whose Source CL is at least yours; or\n- another Source Rule that expressly repairs Soul Depletion.\nThis Insight does not trap the complete soul or prevent resurrection unless another higher-authority Source Rule expressly does so."
    }
  ],
  "Soul Treasure Hit Points": [],
  "Soul-Wick Mark": [
    {
      "source": "tianxia.tradition.spirit.candlemaker.feature.feed_the_wick",
      "name": "Feed the Wick",
      "text": "CL23 — Feed the Wick\nAfter Candle Against the Dark resolves, you may consume one Soul-Wick Mark on the hostile source in place of choosing Burn Bright or Take the Soot. Restore half the Soul Candle’s maximum Hit Points and give the protected creature a Black-Wax Seal even if its reroll failed."
    },
    {
      "source": "tianxia.tradition.spirit.candlemaker.feature.wick_of_the_self",
      "name": "Wick of the Self",
      "text": "CL3 — Wick of the Self\nWhile your Soul Candle is within 60 feet, you gain Wicksight:\n- You know when a creature you can spiritually perceive within 60 feet is possessed, dream-haunted, Resonance Marked, Frightened, Charmed, at 0 Hit Points, or sustaining a Concentration effect.\n- You know whether a visible creature’s soul-flame is stable, faltering, divided, borrowed, concealed, or externally sustained.\n- You do not automatically learn the source’s identity, exact feature text, secret weakness, remaining resources, or protected information.\nCandle Marking Rite\nBonus Action\nRange: 60 feet from you or your Soul Candle\nCost: 1 Resonance\nChoose one creature you can spiritually perceive. It makes a Wisdom saving throw. A willing creature may fail automatically.\nFailed Save: Place one Soul-Wick Mark on the target. You learn one current sustaining category: bodily vitality, active defense, courage, Concentration, possession, oath, external blessing, spiritual companion bond, or the next applicable Sustaining Category in this Tradition's Execution Notes.\nSuccessful Save: The target is not marked, but you learn whether its Source CL is lower than, equal to, or higher than yours and whether a stronger effect is concealing its soul-flame.\nIf the target is Bloodied, has failed an Intelligence, Wisdom, or Charisma saving throw since the end of your last turn, has lost Concentration, or has had a supernatural defense suppressed during the scene, it makes this save with Disadvantage."
    }
  ],
  "Spare Outline": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Spare Outline",
      "text": "- Name: Spare Outline\n- Maximum: 1\n- Starting: 0\n- Gain: After you teleport, a hostile attack misses you, or a hostile creature fails a save against a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Cut the Wick\n - Fold Flat\n - Take My Place"
    }
  ],
  "Spear Intent": [
    {
      "source": "tianxia.talent.spear.pursuit_spear_1_turn_after_moving_10_ft_toward_a_foe_and_hitting",
      "name": "Pursuit Spear",
      "text": "- Pursuit Spear (1/turn after moving 10+ ft toward a foe and hitting): Choose: +PB damage, push 5 ft, step 5 ft closer, or apply Spear Intent."
    },
    {
      "source": "tianxia.talent.spear.heart_of_the_spear_stance_evolution#pierce_the_line",
      "name": "Pierce the Line",
      "text": "- Pierce the Line: Moving 10+ ft toward a foe adds +PB damage (1/turn), first 5 ft approaching ignores Opportunity Attacks, and applying Spear Intent lets you step 5 ft closer freely."
    }
  ],
  "Spirit Regard": [
    {
      "source": "SPIRIT_COMPANIONS_BASE_READ_THE_SPIRIT_NATURE",
      "name": "Read the Spirit Nature",
      "text": "Read the Spirit Nature\nBonus Action (Quick Read) or Action (Deep Read)\nRange: 60 ft\nCost: 0 CP\nRead a spirit, vessel, shrine, haunted corpse, or possessed host—learning its general Spirit Nature, Bond Mode (free, covenant, hosted, bound), and placing Spirit Regard for 1 hour (Advantage on your next check to communicate, soothe, bargain, bind, host, or exorcise it)."
    }
  ],
  "Spirit Seed": [
    {
      "source": "tianxia.treasure.enchantment.weapon_spirit_seed",
      "name": "Weapon-Spirit Seed",
      "text": "- Weapon-Spirit Seed (+2 eq · Min Sovereign): The weapon develops a dormant spirit seed.\nChoose one Instinct when the enchantment is created:\n- Guard. Once per Long Rest, when you are hit by an attack, the weapon imposes a -1d6 penalty on the attack roll, potentially causing it to miss.\n- Pursue. Once per Long Rest, when you miss with a weapon attack, the weapon rerolls the attack and must use the new result.\n- Warn. You cannot be surprised while the weapon is on your person and not dormant.\n- Suppress. Once per Long Rest, when you fail a saving throw against being Charmed, Frightened, or possessed, you reroll it and must use the new result.\nThe weapon spirit does not speak, take turns, or activate other properties unless later awakened."
    },
    {
      "source": "tianxia.subpath.qi.harvest_cultivator.feature.graft_the_rootstock",
      "name": "Graft the Rootstock",
      "text": "CL23 — Graft the Rootstock\nWhen you plant a Restoration Seed, you may graft it to a planted Spirit Seed. Its Ward can draw healing from any of your planted Seeds within 10 feet. When a charge would be spent, you may consume that nearby Spirit Seed instead, leaving the Restoration Seed in place."
    }
  ],
  "Spirit-Source Dew": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Spirit-Source Dew",
      "text": "- Name: Spirit-Source Dew\n- Maximum: 1\n- Starting: 0\n- Gain: After you restore Hit Points to another creature, give another creature temporary Hit Points or reduce damage to another creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Returning Source Guard\n - Feed the Living Circuit\n - Gentle Source Pulse"
    }
  ],
  "Spring": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Spring",
      "text": "- Name: Spring\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Sink the Heel or Halt), jump at least 10 feet on your turn, or succeed on a Dexterity save against a hostile creature.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Up from the Reed\n - Two Heels Down"
    }
  ],
  "Spring Dew": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Spring Dew",
      "text": "- Name: Spring Dew\n- Maximum: 1\n- Starting: 0\n- Gain: After you restore another creature's Hit Points, grant it temporary Hit Points or reduce damage as it takes it, except by spending Spring Dew.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Returning-Spring Guard\n - Verdant Mercy Bloom\n - Spring Renewal Pulse"
    }
  ],
  "Stamina": [
    {
      "source": "authority/bible/01_cultivators_handbook/04_body_refining.md",
      "name": "Stamina",
      "text": "Cultivation Points: Stamina (Body CL × STR, DEX, or CON modifier, minimum 0)\nRecovery: Short Rest: half max Stamina (2/Long Rest) · Long Rest: Full · Full Cultivation Session: Full (1/Long Rest)"
    }
  ],
  "Star Intent": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Star Intent",
      "text": "- Name: Star Intent\n- Maximum: 1\n- Starting: 0\n- Gain: Hit or miss your Marked Star with an attack, or have your Marked Star succeed on a save against you.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Seven-Star Correction\n - Sword-Heart Line\n - Star-Refusal Guard"
    }
  ],
  "Star Mark": [
    {
      "source": "foundation.star_sovereign_core_imprint_v0_2B.generate_old_light",
      "name": "Generate Old Light",
      "text": "Features\n - Generate Old Light: Gain 1 Old Light on a trigger above. Each hostile creature you hit with a technique of this Foundation or that fails a save against one bears your Star Mark until the end of your next turn. Only the newest mark remains."
    },
    {
      "source": "foundation.star_sovereign_core_imprint_v0_2B.omen_witness",
      "name": "Omen Witness",
      "text": "Features\n - Omen Witness: When you miss an attack or fail a check or save, spend 1 Old Light to add your Proficiency Bonus to your roll. Alternatively, as a Reaction when a hostile creature you can see within 60 feet bearing your Star Mark hits, spend 1 Old Light and erase its mark to turn its attack die into a 1."
    }
  ],
  "Stellar Mark": [
    {
      "source": "tianxia.talent.stars.comets_anchors_seven_star_steps#stable_stellar_mark",
      "name": "Stable Stellar Mark",
      "text": "- Stable Stellar Mark (Bonus Action, 120 ft, 2 CP): Long-range 1-minute Stellar Mark (Cha save, even on save lasts 1 round) granting +1d6 bonus starlight damage on your first hit each turn."
    },
    {
      "source": "tianxia.talent.stars.guiding_star_bonus_action_90_ft_1_cp",
      "name": "Guiding Star",
      "text": "- Guiding Star (Bonus Action, 90 ft, 1 CP): Cha save or gain a Stellar Mark until your next turn. Each ally gains +2 on its next attack against that foe."
    }
  ],
  "Stolen Radiance": [
    {
      "source": "tianxia.tradition.spirit.halo_eater.feature.a_tooth_in_the_blessing",
      "name": "A Tooth in the Blessing",
      "text": "CL23 — A Tooth in the Blessing\nWhen Taste the Radiance savors an enemy, you may spend 1 Stolen Radiance to use Bite the Halo against it as part of the same Reaction. If the bite ends or suppresses the tasted protection, apply one Benediction Shape for free as though that enemy had triggered Stolen Benediction."
    },
    {
      "source": "tianxia.tradition.spirit.halo_eater.feature.fill_the_vacant_halo",
      "name": "Fill the Vacant Halo",
      "text": "CL33 — Fill the Vacant Halo\nOnce per round after Vacant-Halo Tax allows supernatural healing or Temporary Hit Points through, you may spend 2 Stolen Radiance and choose an ally inside your Crown of Borrowed Light. The enemy wearing the halo makes a Charisma save. On a failure, your ally receives the entire benefit instead. On a success, the enemy keeps the benefit and your ally receives Restoring Shape for free."
    }
  ],
  "Stolen Sentiment": [
    {
      "source": "tianxia.subpath.qi.heart_stealing_emotion_cultivator.feature.pick_the_lock_with_its_own_key",
      "name": "Pick the Lock with Its Own Key",
      "text": "CL23 — Pick the Lock with Its Own Key\nYou may spend a Stolen Sentiment to use Tear the Anchor as a Bonus Action against its original owner. If the chosen effect is a Heart Anchor tied to that Sentiment, the owner has Disadvantage on the Wisdom save. If you end or suppress the effect, recover the Sentiment."
    },
    {
      "source": "tianxia.subpath.qi.heart_stealing_emotion_cultivator.feature.steal_the_surface_heart",
      "name": "Steal the Surface Heart",
      "text": "CL3 — Steal the Surface Heart\nAction\nRange: 30 feet\nCost: 2 Qi\nSaving Throw: Wisdom\nChoose one Heart Sentiment currently present in the target.\nYou must know or reasonably perceive the emotion through:\n- Speech or conduct.\n- Insight.\n- Qi Sensing or emotional perception.\n- A prior Emotional Pulse.\n- A Heart Anchor or Source Rule revealing it.\nFailed Save\nSteal the selected Sentiment until the end of the scene.\nThe target loses the immediate benefits and compulsions of that emotion.\nExamples:\n- Stolen Fear ends Frightened from a Source CL no higher than yours but also removes ordinary caution toward the feared source.\n- Stolen Courage imposes Disadvantage on the first save against Frightened each round.\n- Stolen Rage ends a Rage feature whose Source CL is lower than yours and prevents emotional escalation while stolen.\n- Stolen Loyalty prevents the target from receiving bonuses requiring loyalty to the named person or group.\n- Stolen Calm imposes Disadvantage on Concentration saves.\n- Stolen Attachment prevents the target from receiving emotional support from the named attachment.\nStore the Sentiment.\nSuccessful Save\nThe target retains the Sentiment.\nYou learn:\n- Whether the selected emotion is present.\n- Its broad strength: faint, ordinary, strong, or defining.\nUse a Stolen Sentiment\nBonus Action\nSpend one stored Sentiment to choose one:\n- Implant it in a willing creature for the scene.\n- Gain Advantage on one attack roll, saving throw, or Cultivation Check directly supported by the emotion.\n- Add your Proficiency Bonus to one Emotional Pulse save DC against the original creature.\n- Grant Temporary Hit Points equal to twice your Proficiency Bonus to a creature receiving Courage, Loyalty, Love, Joy, or Calm.\n- Force one creature receiving Fear, Shame, Grief, Rage, or Hatred to make a Wisdom save; on failure, it suffers the matching Emotional Pulse failed-save result until the start of your next turn.\nThe Sentiment disappears after use."
    }
  ],
  "Stolen Spark": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Stolen Spark",
      "text": "- Name: Stolen Spark\n- Maximum: 1\n- Starting: 0\n- Gain: After you damage a hostile creature with a technique of this Foundation or succeed on a save against an enemy's drain, origin theft, possession or source corruption.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Spark-Seizing Blow\n - Devouring Return\n - Shedding-Husk Surge"
    }
  ],
  "Stored Glimpse": [
    {
      "source": "tianxia.subpath.qi.divination_cultivator.feature.stored_glimpse",
      "name": "Stored Glimpse",
      "text": "CL3 — Stored Glimpse\nRead an Omen\nRitual Time: 10 minutes\nCost: 1 Qi\nRoll one d20 and record the result as a Stored Glimpse.\nYou may hold one Stored Glimpse at a time.\nAt CL11, you may hold two Stored Glimpses.\nReading another Omen beyond your maximum replaces one Glimpse of your choice.\nYou cannot Read an Omen during an active scene.\nApply Stored Glimpse\nTrigger: You or one creature you can perceive within 60 feet is about to roll a d20.\nLimit: Once per round\nBefore the die is rolled, replace it with one Stored Glimpse.\nThe replaced roll uses the recorded raw die result.\nThen erase that Glimpse.\nA Stored Glimpse:\n- Can replace an attack roll.\n- Can replace a saving throw.\n- Can replace an ability check.\n- Can replace a Cultivation Check.\n- Cannot replace a death saving throw.\n- Cannot replace a breakthrough or training roll.\n- Cannot replace a roll already made.\n- Does not count as a natural 1 or natural 20 for critical-hit, fumble, or special-trigger purposes.\nRead the Immediate Sign\nOnce per scene when Initiative is rolled, choose one:\n- Add your Proficiency Bonus to your Initiative roll.\n- Move 5 feet without provoking Opportunity Attacks before the first turn begins.\n- Draw or stow one weapon, shield, or cultivation implement.\n- Move your Domain Armament up to 10 feet.\n- Grant one willing creature within 30 feet Temporary Hit Points equal to your Proficiency Bonus."
    }
  ],
  "Stored Thunder": [
    {
      "source": "tianxia.subpath.qi.hidden_thunder_draw_saber_cultivator.feature.catch_the_thunder_in_the_sheath",
      "name": "Catch the Thunder in the Sheath",
      "text": "CL23 — Catch the Thunder in the Sheath\nWhen Sever the Projectile succeeds, you may use Instant Resheathing at the point of interception and gain 2 Stored Thunder beyond the usual round limit. On your next draw from that point, each point spent on reach also adds its damage die."
    },
    {
      "source": "tianxia.subpath.qi.hidden_thunder_draw_saber_cultivator.feature.the_duel_lasts_one_cut",
      "name": "The Duel Lasts One Cut",
      "text": "CL33 — The Duel Lasts One Cut\nWhen your Duel Target triggers Approaching-Thunder Counter, you may spend 3 Stored Thunder to use One Cut Before Heaven Hears in place of the counterattack, paying the cut’s usual Qi cost. The cutting path must cross the Duel Target. Resolve the cut and your arrival before the triggering act. If you sever its technique, the spent cost is lost."
    }
  ],
  "Supply Unit": [
    {
      "source": "tianxia.subpath.qi.culinary_cultivator.feature.thousand_person_commissary",
      "name": "Thousand-Person Commissary",
      "text": "CL14 — Thousand-Person Commissary\nYou learn all Meal Courses.\nDouble Course\nA creature may benefit from two different Meal Courses simultaneously. Receiving a third replaces one of its choice.\nMarching Stores\nSupply Units you preserve:\n- Remain fresh for one year.\n- Weigh one quarter as much as untreated provisions.\n- Resist ordinary fire, water, rot, vermin, and spoilage.\n- Can be recognized and opened only by creatures you authorize unless a thief succeeds on a Dexterity check using suitable tools or a Cultivation Check against your Cultivation Save DC.\nDuring one hour in your Camp Kitchen, you may prepare ordinary food for 100 × your CL creatures or create 10 × PB Supply Units when sufficient ingredients exist.\nDeploy the Rations\nAction\nArea: 20-foot-radius sphere centered on you, your Culinary Domain Armament, or your Camp Kitchen Anchor\nCost: One Sealed Field Ration or one Supply Unit per affected creature\nTargets: Any number of willing creatures inside\nEach target consumes a ration and chooses one:\n- Regain 3d8 + your key ability modifier Hit Points.\n- Gain the same amount as Temporary Hit Points.\n- End lower- or equal-Source-CL Poisoned or Frightened.\n- Repeat a higher-Source-CL save against poison, disease, fear, or physical exhaustion with Advantage.\n- Move up to 15 feet without provoking Opportunity Attacks.\n- Gain Advantage on its next Strength, Dexterity, or Constitution saving throw before the end of its next turn.\nA creature can benefit from Deploy the Rations once per scene. The physical supply cost is paid even if the target later wastes the benefit.\nBody-Forging Course\nWhen you Prepare a Body-Tempering Meal, spend 3 additional Qi and rare ingredients appropriate to the campaign. Each target chooses one bodily reinforcement until the end of its next long rest:\n- +1 AC while wearing armor or wielding a shield it is proficient with.\n- Resistance to one of Acid, Cold, Fire, Lightning, or Poison damage.\n- Carrying capacity and push, drag, and lift limits double.\n- Speed increases by another 10 feet.\n- Advantage on death saving throws and checks made to resist bodily transformation.\nA creature can benefit from one Body-Forging Course at a time."
    },
    {
      "source": "tianxia.subpath.qi.culinary_cultivator.feature.cultivated_camp_kitchen",
      "name": "Cultivated Camp Kitchen",
      "text": "CL10 — Cultivated Camp Kitchen\nSetup Time: 10 minutes\nRange: 30 feet\nArea: 30-foot-radius, 20-foot-high cylinder\nDuration: 24 hours\nCost: 4 Qi\nAnchor: A real or projected stove, cauldron, oven, galley, wagon kitchen, or Culinary Domain Armament\nCreate a fixed Culinary Formation. You may maintain one.\nInside the Kitchen:\n- Ordinary food cooks safely and does not spoil.\n- Ordinary drinking water is purified of mundane contamination.\n- Smoke, scent, sparks, and cooking noise can be contained within the boundary when you choose.\n- Ordinary insects, vermin, and weather cannot contaminate stored provisions.\n- Environmental heat and cold do not interfere with food preparation.\n- With sufficient ingredients, ten minutes of work prepares ordinary meals for 10 × your CL creatures.\n- One hour of work preserves a number of Supply Units equal to 2 × PB for 30 days.\nCamp Discipline\nAllies who spend at least 1 hour resting, eating, repairing equipment, or preparing supplies inside gain:\n- Advantage against Exhaustion from travel, hunger, thirst, exposure, and forced marching until the end of the next travel segment.\n- Advantage on the next Constitution saving throw made before the end of the next scene.\n- Immunity to ordinary food poisoning and contaminated water from provisions prepared in the Kitchen.\nKitchen Recovery\nA creature completing a short rest inside may spend one Supply Unit or one day of ingredients and choose one:\n- Regain additional Hit Points equal to 2 × PB.\n- Regain one additional spent Hit Die, up to its normal maximum.\n- Suppress one level of Exhaustion caused by travel, hunger, thirst, exposure, ordinary illness, or physical overexertion until the end of its next long rest.\n- Repeat one save against an ordinary poison or disease with Advantage.\nA creature can receive Kitchen Recovery once per long rest. Suppressed Exhaustion returns unless removed normally.\nMobile Commissary\nA wagon, ship galley, carried cauldron, or appropriately sized Culinary Domain Armament may serve as the Anchor. The Kitchen can move with that vehicle or Asset, but it cannot move faster than a normal travel pace without ending. It does not function as a combat aura.\nDestroying or removing the Anchor ends the Kitchen under the shared Anchor rules."
    }
  ],
  "Surge Charge": [
    {
      "source": "tianxia.subpath.qi.artifact_cultivator.feature.the_empty_slot_answers",
      "name": "The Empty Slot Answers",
      "text": "CL23 — The Empty Slot Answers\nWhen you spend a Surge Charge, you may use Resonant Discharge to store the spent item in your Hidden Treasury and retrieve another in one exchange. If the stored item occupied your bonus attunement slot, you may immediately perform Resonant Exchange with the retrieved item for free."
    },
    {
      "source": "tianxia.subpath.qi.artifact_cultivator.feature.artifact_surge",
      "name": "Artifact Surge",
      "text": "CL6 — Artifact Surge\nBonus Action\nRange: Touch or bound Domain Armament within 60 feet\nCost: 2 Qi\nLimit: Once per item per scene\nChoose one charged item that spent at least one charge and restore one Surge Charge.\nA Surge Charge cannot exceed printed maximum, is spent before normal charges, disappears at scene end, is visibly unstable to Qi Sensing, cannot transfer between items, and cannot become money, material, or permanent energy. An item holds one Surge Charge.\nArtifact Surge cannot affect a consumed single-use item, consumable destroyed by use, charge usable only once per day/month/year/age/cycle, Legendary or Secret property, permanent sacrifice, wish-equivalent property, resurrection charge, story-condition recharge, permanent-object creation charge, or unwilling sentient item belonging to another creature.\nResonant Discharge\nAfter a Surge Charge is spent, move 5 feet without provoking, move Domain Armament 10 feet, gain PB Temporary Hit Points, draw/stow one item, or gain Advantage on your next Read the Treasure check before your next turn."
    }
  ],
  "Swallowed Current": [
    {
      "source": "tianxia.subpath.qi.black_sea_leviathan_womb.feature.spit_back_the_fleet",
      "name": "Spit Back the Fleet",
      "text": "CL33 — Spit Back the Fleet\nAs an Action, spend 3 Inner-Sea Depth to release any number of swallowed enemies into separate open spaces of your choice inside World Beneath the Black Sea. Fire a 60-foot cone of Abyssal Maw from each arrival for free. Each enemy saves against only one cone, with Disadvantage where cones overlap. You may release one Swallowed Current through all the cones together."
    },
    {
      "source": "tianxia.subpath.qi.black_sea_leviathan_womb.feature.abyssal_maw",
      "name": "Abyssal Maw",
      "text": "CL6 — Abyssal Maw\nAction\nRange: 60 feet\nArea: 15-foot cone originating from you or your Domain Armament\nCost: 3 Qi\nSaving Throw: Strength\nFailed Save:\n- 4d8 Cold or Force damage.\n- Pull the creature up to 20 feet toward the origin.\n- Gain one Depth Mark.\nSuccessful Save:\n- Half damage.\n- Pull it 5 feet.\nA creature pulled into the origin’s space stops in the nearest legal space.\nSwallow the Current\nReaction\nTrigger: A ranged attack, line, cone, projectile, breath, or wave effect crosses a point within 10 feet of you or your Domain Armament.\nCost: 2 Qi or 1 Inner-Sea Depth\nLimit: Once per round\nChoose one target protected by the reaction.\nReduce the triggering damage by:\n3d8 + your Qi Cultivation key ability modifier\nIf the damage is reduced to 0:\n- A secondary effect requiring damage does not affect the protected target.\n- Gain 1 Inner-Sea Depth.\n- Store one Swallowed Current until the end of your next turn.\nA Swallowed Current records one damage type and one visible technique tag from the triggering effect.\nYou can store one Current.\nRelease Swallowed Current\nTrigger: You activate a damaging Qi-powered feature.\nCost: Consume the stored Current\nAdd 3d8 damage of the stored type to one target affected by the activation.\nThe release gains the recorded tag but does not copy the original technique’s other features."
    }
  ],
  "Sword Intent": [
    {
      "source": "tianxia.subpath.qi.ten_thousand_sword_array_cultivator.feature.sword_intent",
      "name": "Sword Intent",
      "text": "CL6 — Sword Intent\nTrigger: You hit a creature with a Seed-Sword Attack, Sword Domain Armament Attack, weapon attack using your bound Seed Sword, Qi-powered sword technique, or weapon-delivered technique delivered through a qualifying sword.\nCost: 1 Qi\nLimit: Once per turn\nSaving Throw: Wisdom\nChoose one Intent. The visible mark lasts until the start of your next turn.\nDread Intent\n- Failed Save: Frightened of you until the start of your next turn.\n- Successful Save: Cannot take Reactions until the start of its next turn.\nA creature immune to Frightened automatically succeeds.\nSevering Intent\n- Failed Save: No Reactions and Disadvantage on its next Concentration saving throw before the start of its next turn.\n- Successful Save: No Reactions until the start of its next turn.\nArresting Intent\n- Failed Save: Speed reduced by 15 feet until the start of your next turn.\n- Successful Save: Speed reduced by 5 feet.\nDisplacing Intent\n- Failed Save: Push or pull up to 10 feet.\n- Successful Save: Push or pull 5 feet.\nExposing Intent\n- Failed Save: Cannot benefit from Invisible or ordinary visual concealment against you, and the next sword attack against it before your next turn gains Advantage.\n- Successful Save: Cannot benefit from Invisible against you until your next turn.\nA creature can bear one Sword Intent from you. Applying another replaces it."
    }
  ],
  "Taut Line": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Taut Line",
      "text": "- Name: Taut Line\n- Maximum: 1\n- Starting: 0\n- Gain: After you create an area with a technique of this Foundation, a hostile creature fails a save against such a technique, or one of your traps goes off on a hostile creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Draw the Peg\n - Catch the Hem\n - Leave a Loop"
    }
  ],
  "Taut Silk": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Taut Silk",
      "text": "- Name: Taut Silk\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature with a technique of this Foundation or spend CP on one, or after an ally within 30 feet of you hits a hostile creature.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Draw the Knot\n - Catch the Sleeve\n - Up by the Collar"
    }
  ],
  "Tempering Form": [],
  "Temporal Arrears": [
    {
      "source": "tianxia.tradition.spirit.well_of_hours.feature.the_well_has_no_bottom",
      "name": "The Well Has No Bottom",
      "text": "CL18 — The Well Has No Bottom\nYou reveal the local truth that every present moment rests above an immeasurable depth of moments that might have been.\nAction\nRange: 90 feet\nArea: 30-foot-radius sphere\nCost: 10 Resonance\nDuration: Concentration, up to 1 minute\nThe area becomes a Well of Hours, a spiritual-temporal field and Source Rule.\nWhen the field appears, record the following for every creature of your choice currently in the area:\n- its space;\n- its current Hit Points;\n- its ordinary conditions.\nThis record is its Round Image.\nAt the start of each of your turns, replace the Round Image of each chosen creature currently in the field with its current state. When a creature enters the field after it appears, you may choose it for the field. If chosen and still in the field, it gains a Round Image at the start of your next turn.\nFriendly Current\nEach willing creature you choose that starts its turn in the field chooses one benefit:\n- move up to 10 feet without provoking opportunity attacks;\n- stand from Prone without spending movement;\n- draw or stow one item and use Spiritual Sense;\n- gain Temporary Hit Points equal to 2 × your Proficiency Bonus;\n- suppress one ordinary Spiritual Pressure effect on itself until the end of the turn.\nHostile Undertow\nThe first time each round a hostile creature in the field voluntarily moves, makes an attack, activates a technique, or takes a Reaction, it makes a Wisdom saving throw.\nFailed Save: Apply Delayed Movement, Delayed Strike, Delayed Technique, or Delayed Reaction without spending Resonance or gaining Time Debt. The creature also becomes Resonance Marked until the end of its next turn.\nSuccessful Save: Choose one:\n- reduce its Speed by 10 feet until the start of its next turn;\n- it cannot take Reactions until the start of its next turn.\nA creature that succeeds against Hostile Undertow twice during the same activation becomes immune to it for the remainder of that activation unless your Source CL increases.\nReturn to the Bell\nOnce during the activation, when a creature of your choice in the field takes damage, fails a saving throw, is moved, gains a condition, or is reduced to 0 Hit Points, you may use your Reaction to return it to its Round Image.\n- Place it in its recorded space or the nearest legal space within 15 feet.\n- If the recorded Hit Point value is higher, set its Hit Points to that value.\n- Remove ordinary conditions gained after the image was recorded.\n- Restore no Resonance, Stamina, Qi, Chakra Points, Hit Dice, item charges, consumed materials, actions, Bonus Actions, Reactions, movement, Concentration, Aspect resources, Insight uses, Domain activations, or other spent resources.\n- Do not restore a destroyed Cultivation Asset, severed limb, broken Foundation, consumed soul, permanent Hidden Injury, completed death, or higher-authority consequence unless a successful Cultivation Check and the originating Source Rule both permit temporal restoration.\nAfter using Return to the Bell:\n- set your Time Debt to its maximum;\n- take 3d10 Psychic damage.\nThis damage ignores Resistance and Immunity and cannot be redirected, deferred, transferred, or reduced by a Well of Hours feature.\nDrink the Unlived Hour\nOnce on each of your turns, you may gain 1 Time Debt to use Borrowed Second without spending Resonance.\nYou can choose Borrowed Second’s weapon-attack or Mind Spike option only once during the entire activation of The Well Has No Bottom.\nCollapse of the Well\nWhen the field ends:\n- every Deferred Consequence whose subject is inside it resolves immediately unless already answered;\n- your remaining Time Debt is converted into Temporal Arrears normally.\nYou cannot activate The Well Has No Bottom again until:\n1. you have no Time Debt;\n2. you have no Temporal Arrears;\n3. after the previous field ends, you complete the Temporal Arrears clearing procedure, even if you had no Arrears remaining.\nThis is a defined cultivation-recharge procedure, not a short-rest or long-rest limit.\nA higher-Source-CL Time, Fate, Void, Samsara, Boundary, Seal, Formation, divine, artifact, or conceptual authority can contest individual operations of the field. Ordinary anti-magic does not automatically erase it unless that effect also suppresses cultivation Source Rules."
    }
  ],
  "Temporary CP": [
    {
      "source": "tianxia.talent.void.cost_denying_needle_barrier_gnaw",
      "name": "Cost-Denying Needle & Barrier Gnaw",
      "text": "- Cost-Denying Needle & Barrier Gnaw: Cost Lock also blocks temporary CP/Stamina recovery; Void Needle adds +PB vs Barriers, constructs, Force objects, and Formation Anchors (stacks with Fray Barrier)."
    },
    {
      "source": "tianxia.talent.qiweaving.feed_current_action_or_bonus_action",
      "name": "Feed Current",
      "text": "Qi Bond Talents\n- Feed Current (Action or Bonus Action): Spend up to PB CP to grant a willing bonded ally equal Temporary CP (lasts 1 min, usable on Aspect/Path techniques, cannot convert to healing or AP)."
    }
  ],
  "Tension Mark": [
    {
      "source": "tianxia.talent.puppetry.puppet_hand_feint_tension",
      "name": "Puppet-Hand Feint",
      "text": "- Puppet-Hand Feint (Tension): False Hand (Help) also places a Tension Mark on the target if the helped roll succeeds."
    },
    {
      "source": "tianxia.talent.puppetry.false_body_on_the_stage_substitute",
      "name": "False Body on the Stage",
      "text": "- False Body on the Stage (Substitute): When you take the Dodge action, your active vessel also Dodges; enemies missing the vessel gain a Tension Mark."
    }
  ],
  "Thousand-Mile Prisoner Line": [
    {
      "source": "tianxia.talent.chains.chain_the_falling_star_seal_the_crossing_gate_prison_of_nine_gates#thousand_mile_prisoner_line",
      "name": "Thousand-Mile Prisoner Line",
      "text": "Chain the Falling Star, Seal the Crossing Gate & Prison of Nine Gates\nRequires: CL 15+\n- Thousand-Mile Prisoner Line (Ritual, Touch, 7 days, 10 CP): Brand a restrained/condemned captive (Charisma save) to track their exact direction and distance across the plane."
    }
  ],
  "Threshold Mark": [
    {
      "source": "tianxia.tradition.spirit.boundary_walker.feature.deny_passage",
      "name": "Deny Passage",
      "text": "CL10 — Deny Passage\nReaction\nTrigger: A creature you can perceive enters, leaves, teleports across, becomes incorporeal through, or spiritually passes through a Threshold Mark or a meaningful threshold within 30 feet\nCost: 4 Resonance\nThe creature makes a Charisma saving throw.\nFailed Save: Choose one:\n- its movement or teleportation fails, and the spent movement is lost;\n- it is returned to the space it occupied immediately before crossing;\n- if it is a possessing or occupying spirit, it is forced into the nearest open space adjacent to its host or vessel.\nIt also suffers one Spiritual Pressure effect.\nSuccessful Save: The crossing succeeds, but its Speed is reduced by 10 feet and it cannot teleport or become incorporeal again until the end of the turn.\nPassage Authority\n- Ordinary lower-Source-CL movement and teleportation are subject to the save normally.\n- Equal-Source-CL route, Gate, artifact, Formation, or Domain effects can require a Cultivation Check after the save.\n- Higher, Secret, divine, tribulation, or world-route authority cannot be permanently closed by this Reaction, but you still learn the route’s source direction, broad destination class, and whether an Anchor exists.\nDeny Passage resolves before the creature receives any benefit from completing the crossing."
    },
    {
      "source": "tianxia.tradition.spirit.boundary_walker.feature.mark_the_door",
      "name": "Mark the Door",
      "text": "CL6 — Mark the Door\nAction\nRange: Touch\nCost: 2 Resonance\nPlace a Threshold Mark. Choose one mode:\nWitnessing Mark\nYou know whenever a spiritually perceptible creature crosses the threshold while you are within 1 mile on the same plane. If it is Resonance Marked, possessed, undead, a spirit, or known to you, you also know its direction of travel and whether it entered willingly.\nInvited Mark\nName up to your Wisdom modifier in creatures, lineages, offices, spiritual signatures, or broad categories. Those subjects can cross without triggering hostile Boundary Walker effects from you. This is permission, not compulsion.\nRefusing Mark\nChoose one spiritually coherent category such as possessing spirits, undead, creatures bearing a named curse, one known individual, or creatures carrying a specific Resonance Mark. The first qualifying creature each round that attempts to cross must make a Charisma saving throw.\nFailed Save: Its movement ends immediately before crossing.\nSuccessful Save: It crosses but becomes Resonance Marked by you until the end of your next turn.\nA Refusing Mark does not stop substantially higher-authority creatures automatically. It alerts you and forces a Source CL contest instead.\nThreshold Mark Profile\nA marked threshold can be attacked or cleansed as an Anchor when hostile effects depend on it:\n- AC: 12 + Proficiency Bonus\n- Hit Points: 5 × Proficiency Bonus\n- Resistance: Psychic and Force\n- Immunity: Poison and Disease\nDestroying the physical threshold normally destroys its Mark. Destroying only the Mark does not destroy the physical object."
    }
  ],
  "Thunder Charge": [
    {
      "source": "tianxia.subpath.body.adamant_thunderbolt_body.feature.body_of_the_unbroken_bolt",
      "name": "Body of the Unbroken Bolt",
      "text": "CL14 - Body of the Unbroken Bolt\nGain Resistance to Force and Thunder, Immunity to Deafened, Advantage against Paralyzed and Stunned, and Immunity to ordinary bone-breaking effects.\nUnarmed strikes ignore ordinary Resistance to Bludgeoning, Lightning, Thunder, and Force.\nOnce per round when a hostile creature within reach misses you with a melee attack, gain 1 Thunder Charge."
    },
    {
      "source": "tianxia.subpath.body.adamant_thunderbolt_body.feature.thunder_runs_through_bone",
      "name": "Thunder Runs Through Bone",
      "text": "CL6 - Thunder Runs Through Bone\nReaction\nTrigger: You take Bludgeoning, Force, Lightning, or Thunder damage.\nCost: 1 Stamina\nLimit: Once per round\nReduce damage by 2d10 + your Body Refining key ability modifier.\nIf reduced to 0, gain 1 Thunder Charge, move 10 feet without provoking, and your next unarmed strike before the end of your next turn has Advantage. This Charge can exceed the normal gain limit."
    }
  ],
  "Thunder Seal": [
    {
      "source": "tianxia.subpath.qi.heaven_thunder_storm_soul.feature.flash_between_seals",
      "name": "Flash Between Seals",
      "text": "CL23 — Flash Between Seals\nEach step of Ninefold Flash may instead carry you beside an enemy bearing your Thunder Seal within 90 feet. You may lift one Seal from that enemy in place of spending a Spark. If a different enemy fails against that flash, give it the lifted Seal as well as the usual Seal. You still take at most three steps."
    },
    {
      "source": "tianxia.subpath.qi.heaven_thunder_storm_soul.feature.nine_bolts_one_sentence",
      "name": "Nine Bolts, One Sentence",
      "text": "CL33 — Nine Bolts, One Sentence\nDuring Living Heavenly Tribulation, Ninefold Flash allows up to nine steps instead of three. After your final arrival, choose one enemy that failed against the Flash. Transfer one Thunder Seal from each other enemy that failed to that target, up to its limit. You may immediately use Sentence the Core against it without an Action."
    }
  ],
  "Tide Flow": [
    {
      "source": "tianxia.subpath.qi.twin_tide_paired_saber_cultivator.feature.the_wave_comes_back",
      "name": "The Wave Comes Back",
      "text": "CL33 — The Wave Comes Back\nWhen a paid Four-Wave Delivery misses, you may spend 2 Tide Flow to hold that delivery in the missed saber until your next turn. Each saber can hold one. When Shoreline Reversal lets the other saber counterattack, release the held technique through that counterattack on a hit without paying again."
    },
    {
      "source": "tianxia.subpath.qi.twin_tide_paired_saber_cultivator.feature.flowing_pair",
      "name": "Flowing Pair",
      "text": "CL6 — Flowing Pair\nReturning Edge\nReaction\nTrigger: A creature you can perceive hits you or an ally within 5 feet of your Falling Saber with an attack roll.\nCost: 2 Qi\nLimit: Once per round\nMake a saber attack roll using the Falling Saber and compare it to the triggering attack roll.\n- If your result equals or exceeds the triggering roll, reduce the triggering damage by 2d8 + your Qi Cultivation key ability modifier.\n- If your result exceeds it by 5 or more, reduce the damage to 0 unless the attack’s Source CL is higher than yours.\n- Against a higher Source CL, reducing the damage to 0 also requires a Cultivation Check against the effect’s save DC.\nAfter the reduction resolves, you may reverse Rising and Falling roles.\nTide Follows Tide\nOnce per turn after the Rising Saber hits, spend 1 Qi to make one attack with the Falling Saber against the same target or a different creature within its reach.\nThis additional attack:\n- Does not add your ability modifier to damage unless another rule normally permits it.\n- Cannot generate another additional attack.\n- Can generate Tide Flow if it satisfies the alternating requirement.\n- Does not repeat a weapon-delivered technique.\nCrossed Current\nWhen both sabers are within 5 feet of the same creature, that creature has Disadvantage on checks and saving throws made to Disarm either saber or forcibly move one away from it."
    }
  ],
  "Time Debt": [
    {
      "source": "tianxia.tradition.spirit.well_of_hours.feature.a_second_paid_in_full",
      "name": "A Second Paid in Full",
      "text": "CL23 — A Second Paid in Full\nWhen Delayed Strike turns a hit into a miss, you may spend the stolen instant on Borrowed Second immediately. Choose an option other than an attack or Mind Spike. This costs no Bonus Action, Resonance or additional Time Debt. The Hourglass Mark’s own cost still applies."
    },
    {
      "source": "tianxia.tradition.spirit.well_of_hours.feature.draw_from_the_well",
      "name": "Draw from the Well",
      "text": "CL33 — Draw from the Well\nWhen you Pay the Second Back inside your Well of Hours, choose a creature in the field with deferred damage. For each point of Time Debt you remove this way, subtract 30 from that damage, to a minimum of 0. If you clear the wound completely, the creature gains one Friendly Current benefit. An ally may also teleport to its unoccupied Round Image space."
    }
  ],
  "Toxin Burden": [
    {
      "source": "tianxia.talent.poison.venom_sovereign_incarnation_apex_attrition#deliver_the_dose",
      "name": "Deliver the Dose",
      "text": "Venom-Sovereign Incarnation (Apex Attrition — Grounded)\n- Deliver the Dose deals 6d10 + key mod Poison or Acid, ignores ordinary Poison/Acid Resistance, and applies 1 Dose Mark plus 1 Toxin Burden."
    },
    {
      "source": "tianxia.talent.poison.delayed_lingering_venom_body_arts#deepen_the_burden",
      "name": "Deepen the Burden",
      "text": "Delayed, Lingering & Venom-Body Arts\nRequires: CL 5+\n- Deepen the Burden (Bonus Action or on hit, 1 CP): Convert 2 Dose Marks on a target into 1 Toxin Burden (Con save, lasts until Long Rest on fail, or end of scene on success)."
    }
  ],
  "Trace": [],
  "Trance Rhythm": [
    {
      "source": "tianxia.tradition.spirit.mudang.feature.change_masks_on_the_beat",
      "name": "Change Masks on the Beat",
      "text": "CL23 — Change Masks on the Beat\nWhenever you gain Trance Rhythm during Possession Trance, you may change Guest Seats for free. If your Spirit Dance is active, immediately perform a different Dance Step from the one you chose this turn. The departing Guest’s benefits linger until the end of the turn."
    },
    {
      "source": "tianxia.tradition.spirit.mudang.feature.dance_of_the_carried_village",
      "name": "Dance of the Carried Village",
      "text": "CL33 — Dance of the Carried Village\nYour Grand Spirit Procession can carry up to six willing Large or smaller creatures together with Carry the Living. When you perform a Dance Step, you may spend 1 Trance Rhythm to have everyone aboard receive its benefits. If you choose Settling Step, the Procession also performs Communal Mending for each passenger, even those it has already mended this fight."
    }
  ],
  "Treasury": [
    {
      "source": "tianxia.talent.death.throne_of_borrowed_bones_black_procession_road_soul_treasury",
      "name": "Throne of Borrowed Bones, Black Procession Road & Soul Treasury",
      "text": "Throne of Borrowed Bones, Black Procession Road & Soul Treasury\nRequires: CL 15+\n- Throne of Borrowed Bones (Bone General, Bonus Action, 60 ft, 1 min, 6 CP): Perceive, speak, and originate Death talents from one Corpse Servant or Grave Formation.\n- Black Procession Road (Deathly Passage, Action, 1 mile, Conc 1 min, 10 CP): Link two grave-signs/corpses/servants up to 1 mile apart as a bidirectional death-road portal for you, allies, and servants.\n- Soul Treasury (Forbidden, Reaction, 60 ft, 10 CP, 1/LR): When a creature falls to 0 HP, hold its soul for 24 hours. It cannot pass on or return; ask it up to 3 questions."
    },
    {
      "source": "tianxia.talent.scoundrel.heaven_s_treasury_was_never_locked",
      "name": "Heaven's Treasury Was Never Locked",
      "text": "Heaven's Treasury Was Never Locked\nRequires: CL 17+, Sovereign of Ten Thousand Empty Sleeves, GM approval\nAction\nRange: 90 ft\nCost: Expend Martial Focus\n1/Week\nYou reach past steel and armor and rob a sovereign of the very reasons their power works. Make a Scoundrel Check with Advantage against one target's Cultivation Save DC:\n- Success: Steal 3 different Reliances until the end of your next turn (plus 10d10 Psychic/Force ego-shatter):\n - Steal Reaction (no Reactions), Steal Footing (Speed 0), Steal Defense (rip away 1 Resistance and gain it yourself), Steal Awareness (take 1 special sense for yourself), Steal Equipment (strip any 1 held/worn non-artifact item including armor), or Steal the Next Answer (target's next Action/Technique fails unless it wins an opposed check).\n- Failure: Still steal 1 Reliance (other than Steal the Next Answer), deal half damage (5d10), and shift half your Speed freely."
    }
  ],
  "Tribulation Scar": [
    {
      "source": "tianxia.subpath.qi.tribulation_vessel.feature.temper_on_the_scar",
      "name": "Temper on the Scar",
      "text": "CL23 — Temper on the Scar\nWhen a calamity matching your Tribulation Scar triggers Furnace Response, you may consume the Scar in place of one Charge and respond without a Reaction. Apply the Scar’s Calamity Tempering benefit as though you had spent a Charge of its type."
    },
    {
      "source": "tianxia.subpath.qi.tribulation_vessel.feature.the_last_wave_breaks_outward",
      "name": "The Last Wave Breaks Outward",
      "text": "CL33 — The Last Wave Breaks Outward\nJust before Walking Tribulation ends, you may spend all remaining Charges in one free Tribulation Release without an Action. With at least four Charges, its damage becomes 34d10 and its radius becomes 60 feet. Resolve Vessel Breaks Before the Calamity afterward. A stored Tribulation Scar adds its type’s secondary effect without consuming the Scar."
    }
  ],
  "Tribulation Spark": [
    {
      "source": "tianxia.subpath.qi.heaven_thunder_storm_soul.feature.tribulation_scarred_meridians",
      "name": "Tribulation-Scarred Meridians",
      "text": "CL3 — Tribulation-Scarred Meridians\nGain Resistance to Lightning and Thunder damage.\nYou may choose Lightning or Thunder whenever one of your Storm Soul features deals either type.\nHeaven-Spark Step\nTrigger: You gain a Tribulation Spark or deal Lightning or Thunder damage with a Qi-powered feature.\nLimit: Once per turn\nMove 5 feet without provoking Opportunity Attacks.\nYou may move:\n- Along the ground.\n- Across a liquid surface.\n- Vertically up to 5 feet.\n- Through one hostile creature’s reach.\nYou must end in a legal space.\nFirst Thunder Seal\nOnce per turn after your Qi-powered Lightning or Thunder damage affects a hostile creature, place one Thunder Seal on one affected target.\nSpend Spark — Thunder Edge\nTrigger: One of your Qi-powered features deals damage.\nCost: 1 Tribulation Spark\nLimit: Once per turn\nDeal an additional:\n2d8\nLightning or Thunder damage to one affected creature.\nIf it bears at least two Thunder Seals, it also cannot take Reactions until the start of its next turn.\nDamage becomes 3d8 at CL11 and 4d8 at CL17."
    },
    {
      "source": "tianxia.subpath.qi.heaven_thunder_storm_soul.feature.heaven_punishing_reprisal",
      "name": "Heaven-Punishing Reprisal",
      "text": "CL6 — Heaven-Punishing Reprisal\nReaction\nTrigger: A creature within 90 feet damages you, forces you to fail a saving throw, or spends Cultivation Points while bearing your Thunder Seal.\nCost: 2 Qi or 1 Tribulation Spark\nLimit: Once per round\nCall a punishment bolt against the source.\nIt makes a Dexterity saving throw.\nFailed Save:\n- 4d8 Lightning or Thunder damage.\n- Gain one additional Thunder Seal.\n- It cannot take Reactions until the start of its next turn.\nSuccessful Save:\n- Half damage.\n- It gains no additional Seal.\nAt CL17, damage becomes 6d8.\nSeal Escalation\nA creature suffers additional consequences based on the number of your Thunder Seals it bears:\n- Two Seals: Speed reduced by 10 feet.\n- Three Seals: It cannot regain Cultivation Points.\n- Four Seals: Its Cultivation Point costs increase by 1.\n- Five or more Seals: At the start of its turn, it makes a Constitution saving throw. On failure, one active Path, Subpath, Aspect, Method, Foundation-active, Golden Core, Nascent Soul, Domain Armament, or cultivated-item system you can perceive is suppressed until the start of its next turn.\nWhen choosing the suppressed system, state it explicitly.\nA creature at least 6 CL lower than you receives no automatic save against the five-seal suppression. A creature of higher Source CL gains Advantage."
    }
  ],
  "True Point": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "True Point",
      "text": "- Name: True Point\n- Maximum: 1\n- Starting: 0\n- Gain: After you place a mark on a hostile creature or hit one with a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Close the Stitch\n - Turn the Point\n - Touch the Thought"
    }
  ],
  "Tuft": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Tuft",
      "text": "- Name: Tuft\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Sink the Heel or Still the Mind), roll Initiative, climb at least 10 feet on your turn, or start your turn at least 10 feet above an ally within 30 feet.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of your next turn\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Spread the Crown\n - Soft Landing"
    }
  ],
  "Turning Tide": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Turning Tide",
      "text": "- Name: Turning Tide\n- Maximum: 1\n- Starting: 0\n- Gain: After you spend Stamina or Qi, or hit a hostile creature with a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Flood Stroke\n - Give With the Ebb\n - Change Banks"
    }
  ],
  "Twist": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Twist",
      "text": "- Name: Twist\n- Maximum: 1\n- Starting: 0\n- Gain: Gain 1 Twist when you grapple a hostile creature, hit one with an unarmed strike or use your seated Wheel’s Move (Sink the Heel or Slip the Net). Refresh a Twist you hold.\n- Timing: after the trigger resolves\n- Frequency: once per round from the triggers above\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Death Roll\n - Shut the Jaws"
    }
  ],
  "Twitch": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Twitch",
      "text": "- Name: Twitch\n- Maximum: 1\n- Starting: 0\n- Gain: Use your seated Wheel’s Move (Tiger's Mark or Halt), hit a hostile creature with a technique of this Foundation or see a hostile creature within 30 feet move at least 5 feet on its turn.\n- Timing: after resolution\n- Frequency: once per round for the triggers above\n- Expiry: end of combat\n- Same Event: Spend only what you held before the triggering event.\n- Spends:\n - Stitch Sleeves\n - Feel the Pluck"
    }
  ],
  "Unwritten Trace": [
    {
      "source": "tianxia.tradition.spirit.unwritten_footprint.feature.a_witness_too_late",
      "name": "A Witness Too Late",
      "text": "CL23 — A Witness Too Late\nWhen an enemy strikes your Afterimage Victim, place an Unwritten Trace on it. You may immediately attempt Slip the Conclusion against a different Witness within range for free. On a failed save, you become Hidden from both Witnesses until you attack or the start of your next turn."
    },
    {
      "source": "tianxia.tradition.spirit.unwritten_footprint.feature.knife_between_thoughts",
      "name": "Knife Between Thoughts",
      "text": "CL6 — Knife Between Thoughts\nYou attack during the interval before a Witness finishes understanding where the threat came from.\nBetween-Thought Strike\nWhen you use Mind Spike or make a weapon attack with a weapon you are proficient with against a creature bearing your Unwritten Trace, you may spend 2 Resonance before the roll.\nOn a hit or failed save:\n- Ambush Without Hatred applies even if the target noticed you;\n- the target cannot communicate your exact location, target you with a Reaction, or grant another creature a targeting benefit based on your location until the start of your next turn;\n- you may move 10 feet without provoking opportunity attacks.\nWhether the attack succeeds or fails, consume the target’s Unwritten Trace after resolution.\nMisattribute the Blow\nReaction\nTrigger: A traced creature targets you with an attack or single-target hostile technique\nCost: 2 Resonance\nMove 10 feet to a legal space. The target then makes a Wisdom saving throw.\nFailed Save: It assigns your former position, an afterimage, a shadow, or another plausible false source as the origin. If the triggering effect cannot legally reach your new position, it misses or fails. Otherwise it has Disadvantage on the attack roll, or you have Advantage on the saving throw.\nSuccessful Save: You gain +2 AC against the attack or +2 to the save.\nMisattribute the Blow consumes the trace."
    }
  ],
  "Vein Anchor": [
    {
      "source": "tianxia.subpath.qi.dragon_vein_geomancer.feature.lay_the_road_as_you_go",
      "name": "Lay the Road as You Go",
      "text": "CL23 — Lay the Road as You Go\nOnce per turn while within 5 feet of your Anchor, spend 1 Qi and no action to place a Vein Anchor on a visible stable surface within 125 feet of you. It joins your active Dragon-Vein Network at once and stays. If Connected, it can be your destination for Dragon-Road Passage."
    },
    {
      "source": "tianxia.subpath.qi.dragon_vein_geomancer.feature.dragon_road_passage",
      "name": "Dragon-Road Passage",
      "text": "CL14 — Dragon-Road Passage\nBonus Action\nCost: 2 Qi\nLimit: Once per turn\nChoose:\n- One active Vein Anchor within 5 feet of you.\n- One Connected Vein Anchor within 120 feet of the first.\nTeleport from an unoccupied space adjacent to the first Anchor to an unoccupied space adjacent to the second.\nDragon-Road Passage fails when:\n- Either Anchor is suppressed.\n- The Anchors are not Connected.\n- No legal arrival space exists.\n- A sealed Formation blocks either Anchor.\n- A spatial lock blocks the route.\n- The Anchors are on different planes.\n- An artifact or higher-authority effect explicitly prevents teleportation.\nNo Qi is spent when the route is visibly illegal before activation.\nCarry a Traveler\nSpend 2 additional Qi to carry one willing creature within reach.\nThe creature:\n- Teleports with you.\n- Must fit in an unoccupied space adjacent to your destination.\nAnchor as Formation Point\nA Vein Anchor may satisfy one required minor Formation Anchor or geometric point when all of the following are true:\n- The Formation’s Source Rule permits a compatible external Anchor.\n- The Anchor lies in a legal position.\n- You pay every normal cost.\n- You satisfy every material and geometry requirement not replaced by the Anchor.\n- The Formation’s required Source CL does not exceed yours.\nA Vein Anchor cannot substitute for:\n- A unique artifact.\n- A consumed material.\n- A creature.\n- A bloodline key.\n- A Secret Law Anchor.\n- A specifically named sacred location.\nMobile Survey Standard\nYou may bind one Vein Anchor to your geomantic Domain Armament.\nThe bound Anchor:\n- Is the same physical or projected Anchor.\n- Moves with the Domain Armament.\n- Projects no Circuit benefits during a turn in which it moves more than 10 feet.\n- Resumes projection at the start of your next turn if it remains on or within 5 feet of a stable surface.\n- Cannot create a valid Dragon-Road Passage endpoint while unsupported in open air.\n- Is never duplicated."
    }
  ],
  "Venom Stage": [
    {
      "source": "tianxia.subpath.qi.venomous_poison_cultivator.feature.poisoned_meridian_scripture",
      "name": "Poisoned Meridian Scripture",
      "text": "CL6 — Poisoned Meridian Scripture\nWhen a creature reaches two or more Venom Stages, choose one Meridian Affliction. The Affliction persists while it has at least two Stages.\nYou may change the Affliction once during each of your turns when you damage the target with a Qi-powered feature.\nClosed Meridian\nThe target cannot regain Cultivation Points.\nLabored Circulation\nThe first Qi-powered feature it activates each turn costs 1 additional Cultivation Point.\nIf it cannot pay the complete cost, the activation fails without spending other costs.\nCrooked Meridian\nThe first time each turn it uses a movement technique, teleportation, flight activation, or Domain Armament movement, reduce that movement by 15 feet.\nIf the movement is 15 feet or less, it is suppressed.\nBleeding Meridian\nThe first time each turn it deals damage with a Qi-powered feature, it takes 1d8 Necrotic or Poison damage.\nMuddled Meridian\nIt has Disadvantage on the first Cultivation Check it makes each turn.\nStolen Breath\nIt cannot take Reactions after spending Cultivation Points until the start of its next turn.\nForced Purge\nA creature with a Meridian Affliction may use its Action and spend Cultivation Points equal to your Proficiency Bonus to make a Constitution saving throw.\nOn success:\n- Remove one Venom Stage.\n- End the current Meridian Affliction if fewer than two Stages remain.\nOn failure:\n- The Cultivation Points remain spent.\n- It takes 2d8 damage of the active Strain’s type.\nA creature at least 6 CL lower than you must spend twice your Proficiency Bonus instead."
    },
    {
      "source": "tianxia.subpath.qi.venomous_poison_cultivator.feature.plague_of_one_hundred_meridians",
      "name": "Plague of One Hundred Meridians",
      "text": "CL10 — Plague of One Hundred Meridians\nAction\nOrigin: You or your Domain Armament\nRange: 90 feet\nArea: 20-foot-radius sphere\nDuration: 1 minute\nConcentration: Required\nCost: 6 Qi\nChoose one known Venom Strain.\nThe cloud, pollen, liquid mist, ash, blood vapor, spirit worms, or invisible meridian pressure fills the area.\nA creature makes a Constitution saving throw when it:\n- Enters the area for the first time during a turn.\n- Starts its turn inside.\nA creature is affected once per turn.\nFailed Save\n- 5d6 damage of the Strain’s type.\n- Gain one Venom Stage of that Strain.\n- If already Deeply Envenomed, apply the Strain’s Plague Effect instead.\nSuccessful Save\n- Half damage.\n- No new Stage.\nPlague Effects\n- Furnace: The target cannot spend more Cultivation Points during one turn than your Proficiency Bonus until the start of its next turn.\n- Frost: Speed becomes 0 until the start of its next turn.\n- Blood: It cannot regain Hit Points until the start of its next turn.\n- Mind: It cannot maintain Concentration until the start of its next turn. Active Concentration ends.\n- Spirit: It cannot become Incorporeal, possess another creature, project its soul, or teleport until the start of its next turn.\n- Bone: It loses Resistance to Bludgeoning, Piercing, and Slashing damage until the start of its next turn.\n- Dream: It is Dazed until the start of its next turn: it may take an Action or Bonus Action, not both, and cannot take Reactions.\nContagious Technique\nOnce per round, when a Deeply Envenomed creature inside the Plague damages another creature within 5 feet, the second creature makes a Constitution saving throw.\nOn failure, it gains one Stage of the active Strain.\nThis cannot spread back to the source creature or recursively spread again during the same turn."
    }
  ],
  "Void Mark": [
    {
      "source": "tianxia.subpath.qi.void_touched_cultivator.feature.void_step",
      "name": "Void Step",
      "text": "CL3 — Void Step\nBonus Action\nRange: 30 feet\nCost: 2 Qi\nLimit: Once per turn\nDisappear through a momentary absence and reappear in one visible or precisely known unoccupied space within range.\nVoid Step may cross:\n- Creatures.\n- Ordinary darkness.\n- Ordinary smoke or mist.\n- Up to 5 feet of nonartifact, noncultivated solid material when you know the destination space exists.\nVoid Step cannot cross:\n- A sealed Formation whose Source CL equals or exceeds yours.\n- A spatial lock.\n- A planar boundary.\n- An artifact prison.\n- A Secret barrier that explicitly prevents Void passage.\n- Material containing an active anti-Void or conceptual anchoring effect of equal or higher authority.\nIf the chosen destination is occupied or no longer legal:\n- Appear in the nearest legal unoccupied space on the destination side.\n- If no such space exists within 10 feet, remain in your original space.\n- Qi is still spent when the destination became illegal only after activation.\nTrace of Nonexistence\nAfter using Void Step, choose one creature you can perceive within 5 feet of either your departure or arrival space.\nIt gains 1 Void Mark.\nA creature can receive one mark from Trace of Nonexistence per turn.\nEmpty Passage\nMovement through Void Step:\n- Does not provoke Opportunity Attacks.\n- Does not count as moving through intervening spaces.\n- Does not carry a Grappled creature unless another feature explicitly allows it.\n- Does not automatically release you from a Grapple, chain, seal, or tether that explicitly blocks teleportation or dimensional movement."
    },
    {
      "source": "tianxia.subpath.qi.void_touched_cultivator.feature.empty_palm",
      "name": "Empty Palm",
      "text": "CL6 — Empty Palm\nAction\nRange: Touch\nCost: 3 Qi\nAttack: Melee Cultivation Attack\nOn a hit, deal:\n4d8 + your Qi Cultivation key ability modifier\nForce or Void damage.\nThe target gains 1 Void Mark.\nThen choose one Empty Palm operation.\nUnravel Manifestation\nChoose one active effect on the target or one active effect whose Anchor, manifestation, or origin you are touching.\nEligible effects include:\n- A Path or Subpath transformation.\n- An Aspect talent.\n- A Recorded Art.\n- A Forged Technique.\n- A Domain Armament manifestation.\n- A Qi field.\n- A summoned or projected Cultivation Asset.\n- A temporary barrier.\n- A talisman, seal, ward, or Formation function.\n- A temporary item property.\n- A possession tether.\n- A curse or condition with an active supernatural structure.\nResolve as follows:\n- Source CL lower than yours and not Secret, Immortal, artifact, or explicitly absolute: suppress the chosen effect until the start of your next turn.\n- Source CL equal to yours: make a Cultivation Check against the effect’s save DC. On success, suppress it until the start of your next turn.\n- Source CL higher than yours: the target or effect first makes its normal resistance if one exists, then you must succeed on a Cultivation Check against its save DC. On success, suppress it until the end of the current turn.\nSuppression:\n- Does not refund costs.\n- Does not end the effect’s duration.\n- Disables only the selected active effect unless it is the sole Anchor sustaining a larger effect.\n- Does not permanently destroy an artifact, Foundation, Method, Golden Core, Nascent Soul, or complete Path at CL6.\nEmpty the Meridian\nThe target makes a Constitution saving throw.\nFailed Save:\n- Lose Qi or another current Cultivation Point resource equal to your Proficiency Bonus.\n- It cannot regain Cultivation Points until the start of its next turn.\nSuccessful Save:\n- Lose 1 Cultivation Point, if it has any.\nA creature with no Cultivation Points instead takes additional Force damage equal to twice your Proficiency Bonus.\nHollow the Weapon\nChoose one weapon, shield, implement, or Domain Armament the target is wielding, carrying, or actively controlling.\nThe target makes a Charisma saving throw.\nFailed Save:\n- The item’s cultivated properties are suppressed until the start of your next turn.\n- A floating Domain Armament immediately falls or becomes inert in its current space.\nSuccessful Save:\n- One named active property is suppressed until the end of the current turn.\nThe physical item remains present and is not duplicated or destroyed."
    }
  ],
  "Void Pressure": [
    {
      "source": "insight.void-ward-adept",
      "name": "Void Ward Adept",
      "text": "Void Ward Adept\nRequires: Void Ward · Ability Bonus (+1): Wisdom, Intelligence, Charisma\nAbility Increase (Level Selection): Increase your Wisdom, Intelligence, or Charisma score by 1, to the maximum allowed by your current Realm.\nWhen Void Ward reduces damage to 0, you may apply one Void Pressure from Void Needle to the source if it is within 60 feet.\nUse this once per round."
    },
    {
      "source": "TAL_VOID_VOID_NEEDLE",
      "name": "Void Needle",
      "text": "Void Needle\nAction\nRange: 60 ft\nCost: 0 CP\nFire a silent splinter of absence at one creature, object, or temporary Barrier (ranged Cultivation Attack):\n- Mortal (CL 1–4): 1d8 + key mod · Foundation: 2d8 + key mod · Core: 3d8 + key mod · Nascent: 4d8 + key mod (default Void type).\n- Void Pressure (On Hit, choose 1 until start of your next turn):\n - Empty Vitality: Target cannot gain Temporary HP.\n - Cost Lock: Target cannot reduce CP/Stamina technique costs.\n - Unsettle Invisibility: Target cannot turn Invisible via temporary effects.\n - Fray Barrier: Deal +PB bonus damage to a temporary Barrier."
    }
  ],
  "Vow Mark": [
    {
      "source": "tianxia.tradition.spirit.heartbinder.feature.vow_mark",
      "name": "Vow Mark",
      "text": "CL3 — Vow Mark\nYou gain the Vow Mark and Devotion rules above.\nHeart-Sense\nAs a Bonus Action, choose one Vow-Marked creature within 1 mile and spend 1 Resonance. Until the end of your next turn:\n- you know its direction and whether it is conscious;\n- you know whether its current strongest surface emotion is fear, grief, anger, loyalty, despair, hope, love, hatred, or confusion;\n- if it is willing, you may exchange one brief emotional image or sentence regardless of language;\n- if it is affected by possession, charm, fear, grief, despair, or emotional corruption, you learn that category.\nHeart-Sense does not reveal thoughts, exact location, hidden facts, or memories.\nStand Together\nWhen you or a Vow-Marked ally within 30 feet places a Resonance Mark on a hostile creature, you may spend 1 Devotion to grant one marked ally within 30 feet Temporary Hit Points equal to Wisdom modifier + Proficiency Bonus.\nA creature can receive these Temporary Hit Points only once per round."
    }
  ],
  "Waking Dream": [
    {
      "source": "tianxia.talent.dreams.lucid_escape_waking_dream_passage_dreamwalk",
      "name": "Lucid Escape, Waking Dream Passage & Dreamwalk",
      "text": "Lucid Escape, Waking Dream Passage & Dreamwalk\nRequires: CL 10+\n- Lucid Escape (Reaction, 5 CP, 1/SR): Trigger: Fail a save vs Charmed, Frightened, Dream Sleep, Illusion, mental control, or Psychic damage. Choose one: succeed instead, reduce the Psychic damage to 0, end one Dreams/Illusion effect on you, or shift 15 feet freely.\n- Waking Dream Passage (Bonus Action, CL 12+, 60 ft, 4 CP): Teleport into any visible space inside your Dreamscape, Dreams Domain, adjacent to a sleeping ally, or a dream-road anchor.\n- Dreamwalk (Rite, 10 min, Conc 1 hour, 6 CP): Enter a sleeping target's dream (via touch, personal token, or within 1 mile) to converse or observe symbolic truth."
    },
    {
      "source": "tianxia.tradition.spirit.dreamweaver.feature.waking_dream_revision",
      "name": "Waking Dream Revision",
      "text": "CL10 — Waking Dream Revision\nYou can revise a moment by forcing the soul to rehearse a different dream-version of it. This is not Fate alteration; the revision must pass through one of your Dream Threads.\nReaction\nTrigger: You, an ally you can perceive, or a creature bearing your Dream Thread within 60 feet completes a d20 Test.\nCost: 3 Resonance\nLimit: Once per round\nChoose one of the following:\n- Rehearse Success: If the Test was made by you or an ally, reroll it. The new roll must be used.\n- Rehearse Failure: If the Test was made by a hostile creature bearing your Dream Thread, force it to reroll. The new roll must be used.\n- Change the Symbol: Do not reroll. Instead, move your Dream Thread from the creature involved in the Test to another creature you can perceive within 30 feet of it. The new creature makes a Wisdom saving throw, receiving the Thread on a failure.\nYou must use Waking Dream Revision before the Test’s consequences produce a new independent roll, damage instance, movement, or another completed activation. It cannot reroll a natural 20 where an explicit rule makes that result unalterable, and it cannot modify breakthrough, training, forging, or tribulation resolution unless a Source Rule explicitly permits dream intervention.\nLucid Resistance\nYou have Advantage on saving throws against sleep, dream intrusion, nightmare effects, and memory alterations that occur through dreams. When you succeed on such a save, you may spend 1 Resonance to identify the effect’s direction, dream-symbol, or spiritual signature if its Source CL does not exceed yours. Equal or higher authority can require a Cultivation Check."
    }
  ],
  "Waning Mark": [
    {
      "source": "TAL_YIN_SPENDING_A_WANING_MARK",
      "name": "Spending a Waning Mark",
      "text": "- Spending a Waning Mark (No Action, 1/round, 2/round in Sovereign Form): When a marked creature acts, spend its mark for one Diminishing Response:\n - Diminish Force: Reduce 1 damage roll by 1d6 + key mod (2d6 CL 5, 3d6 CL 10, 4d6 CL 15).\n - Diminish Aim: Subtract 1d4 (1d6 CL 10) from an attack roll, OR add +1d4 (+1d6 CL 10) to 1 ally's save against it.\n - Diminish Step: Cut the marked creature's movement this turn by 10 feet (15 ft CL 10).\n - Diminish Power: Reduce 1 temporary buff's duration/bonus (or cut Temp HP gained by PB + key mod).\n - Diminish Recovery: Cut 1 healing instance the marked foe receives by 1d6 + key mod (2d6 CL 5, 3d6 CL 10, 4d6 CL 15).\n - Diminish Readiness: When the marked creature takes a Reaction or would gain Advantage on a roll, either prevent it from taking Reactions until the start of its next turn or cancel the triggering Advantage for that roll."
    },
    {
      "source": "tianxia.talent.yin.seal_the_repetition_borrowed_consequence_yin_step#stillness_has_teeth",
      "name": "Stillness Has Teeth",
      "text": "- Stillness Has Teeth (1 CP when spending Waning Mark): Deal PB + key mod Cold or Necrotic chill-snap (+1d8 at CL 10)."
    }
  ],
  "Warm Drop": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Warm Drop",
      "text": "- Name: Warm Drop\n- Maximum: 1\n- Starting: 0\n- Gain: After a hostile creature damages you or you deal Fire damage to a hostile creature with a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Leave a Print\n - Melt Round the Edge\n - Cast in Your Place"
    }
  ],
  "Wax Seal": [
    {
      "source": "tianxia.treasure.wondrous.685.hat_of_the_beekeeper_who_said_sorry#sting",
      "name": "The Nearest",
      "text": "The Nearest. At the end of each of your turns every swarm flies to the nearest creature within 30 feet that isn't wearing your Wax Seal, friend or enemy, you too, and stings it for 2d6 Poison damage. Your friends will do well to accept a seal."
    },
    {
      "source": "tianxia.tradition.spirit.candlemaker.feature.feed_the_wick",
      "name": "Feed the Wick",
      "text": "CL23 — Feed the Wick\nAfter Candle Against the Dark resolves, you may consume one Soul-Wick Mark on the hostile source in place of choosing Burn Bright or Take the Soot. Restore half the Soul Candle’s maximum Hit Points and give the protected creature a Black-Wax Seal even if its reroll failed."
    }
  ],
  "Witness Note": [
    {
      "source": "tianxia.tradition.spirit.choir_of_the_unopened_eye.feature.witness_note",
      "name": "Witness Note",
      "text": "CL3 — Witness Note\nWhen you use Spiritual Sense, Soul Gaze, or another legal diagnostic procedure on a creature or effect, you may spend 1 Resonance to place a Witness Note on one observed subject.\nChoose one Notation:\nFace Notation\nOrdinary invisibility, mundane disguise, and ordinary illusion cannot prevent you from identifying the subject as the same spiritual presence while it remains within 60 feet. This does not reveal a new body behind total cover or defeat higher-authority transformation automatically.\nVoice Notation\nWhile the subject is within 60 feet and you can hear it, you know when it knowingly contradicts a statement it made while bearing the Note. You do not automatically learn which statement was false or the complete truth.\nWound Notation\nYou know when the subject gains or loses Hit Points, Temporary Hit Points, a possession effect, a spiritual contamination, or a Resonance Mark while within 60 feet.\nThreshold Notation\nPlace the Note on a doorway, boundary, object, corpse, shrine, or 5-foot space. You know when a spiritually perceptible creature crosses, possesses, activates, removes, or meaningfully alters the subject while you are within 300 feet on the same plane.\nChorus Recognition\nOnce per turn when a hostile creature bearing your Witness Note becomes Resonance Marked by you, you may impose Revealed Disturbance as its ordinary Spiritual Pressure effect without additional cost."
    }
  ],
  "Woken Edge": [
    {
      "source": "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md",
      "name": "Woken Edge",
      "text": "- Name: Woken Edge\n- Maximum: 1\n- Starting: 0\n- Gain: After you hit a hostile creature with a weapon or spend CP on a technique of this Foundation.\n- Timing: after the trigger resolves\n- Frequency: once per round\n- Expiry: end of your next turn\n- Same Event: Cannot be spent on the same event that generated it.\n- Spends:\n - Old Steel\n - Crossed Guards\n - Leave the Weapon"
    }
  ],
  "CL": [
    {
      "source": "authority/bible/01_cultivators_handbook/01_welcome_and_core_rules.md",
      "name": "CL",
      "text": "CL (Cultivation Level): Your overall power level, equal to your highest attained Path level."
    }
  ]
});
