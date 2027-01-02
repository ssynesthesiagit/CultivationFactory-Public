# One line is one Gun

Each page file `gun/<page>.jsonl` starts with its family, `{"family": "Fire", "line": "one plain sentence: what its Gun do in a fight and outside"}`. Every other line is one Gun, one JSON object on one line. `tools/gun_lines.py` turns the line into the typed record and the printed entry in Book 8. The writer chooses what the Gun does; the numbers come from `gun/table.json` by rank and role, so a line never prints a number the table can give.

## Always
| Key | What |
|---|---|
| `id` | the name in small letters with underscores, unique in the whole book |
| `name` | its name without the word Gun |
| `rank` | 1 to 9 |
| `role` | gives the price and the scene limit: strike, heavy, blast, zone, call, bind, curse, guard, heal, boost, move, hide, sense, craft |
| `look` | one or two short sentences: what the creature looks like and does when left alone |
| `eats` | what it eats, a few words |

## Exactly one way to work
| Key | What | Example |
|---|---|---|
| `hit` | a Cultivation Attack; items on a hit | `"hit":["deal strike fire","push"]` |
| `save` + `fail` (+ `pass`) | the targets save; half damage on a success comes by itself | `"save":"con","fail":["deal blast cold","slow"]` |
| `zone` | an area that stays 1 minute | `"zone":{"rough":true,"save":"str","do":["deal tick cold","restrained"]}` |
| `do` | it simply happens | `"to":"self","do":["fly","ac"]` |
| `call` | bodies appear | `"call":{"as":"Ghost Soldier","build":"troop","type":"necrotic"}` |
| `worn` | holds as long as the Gun is awake | `"worn":["ac 1","resist fire"]` |
| `on` | happens by itself while the Gun is awake | `"on":{"struck":["deal thorns fire"]}` |
| `outside` | no use in a fight: one to three sentences with clear limits (how much, how long, how often) | `"outside":"Ten Spirit Stones a month ..."` |

`hit` or `save` may be joined with `do` for a small extra. `worn` may be joined with `on`. `outside` stands alone, or beside any other way as one more use outside a fight.

## Who, where, when
| Key | Values (default first) |
|---|---|
| `act` | `action`, `bonus_action`. A Gun with `when` is a Reaction |
| `when` | `hit`, `melee_hit`, `ranged_hit`, `missed`, `damaged`, `targeted` (before the roll counts), `dying`, `save_failed`, `ally_damaged`, `falls` (another creature drops to 0) |
| `to` | `enemy`, `ally`, `self`, `ally_or_self`. With `when`, `enemy` is the attacker |
| `range` | feet; default from the table. `melee: true` is 5 feet |
| `area` | `true` (radius from the table) or feet. Centred on a point, or on the keeper with `"around": true` |
| `targets` | `true` (number from the table) or a number |
| `uses` | `turn`, `scene`, `twice`, `rest`. Heavy things of high rank are once per scene by themselves |
| `cost` | only if the table is wrong for this one Gun |
| `how` | `Called`, `Waiting`, `Worn` come by themselves. Write `Held` (lasts and is upheld), `Set out` (put on a place), `Spent` (dies when it acts: may be one size stronger), `Grown in` (becomes part of the body for good, takes no Place) |
| `part` | what it adds to another Gun's call, one or two items; left out, its role gives one |
| `body` | `true`: the keeper wears an undead body; a new one ends the old |
| `raw` + `say` | for the few Gun no word below fits: the typed record itself and the sentence the book prints for it |
| `next` | id of the next form of the same Gun |
| `unique` | `true` from rank 6 on: only one in the world |

## Items
`verb [size] [number] [names] [for how long]`. In front `me ` for the keeper instead of the target. Sizes: strike (one enemy by attack, cheap), heavy (one enemy, dear), blast (an area), small, tick, extra, heal, regen, temp, ward, thorns, part. How long: `for round` (until your next turn), `for turn` (until the end of its next turn), `for minute`, `for hour`, `for scene`, `for save` (1 minute, new save each turn). Each verb has a sensible time by itself.

**Harm:** `deal SIZE TYPE` · `bleed TYPE` (each turn) · `restrained`, `frightened`, `blinded`, `poisoned`, `stunned`, `silenced`, `charmed`, `deafened`, `paralyzed`, `incapacitated`, `unconscious` · `prone` · `push [feet]` · `pull [feet]` · `disarm` · `slow [feet]` · `stop` (Speed 0) · `noreact` · `noheal` · `noteleport` · `ground` (cannot fly) · `reveal` (cannot hide) · `expose` (attacked with Advantage) · `break` (Concentration) · `drain` (its energy) · `lock` (one ability it used) · `banish` (gone from the world) · `weak attacks|saves|checks [next] [names]`
**Help:** `heal` · `temp` · `ward [TYPES]` (next harm) · `block` (this harm, Reaction) · `negate` (this attack misses, with `when` targeted) · `survive` (with `dying`) · `succeed` (with `save_failed`) · `raise` (the newly dead) · `regen` · `thorns TYPE` · `extra TYPE` (first hit each turn) · `ac` · `resist TYPES` · `immune TYPES or conditions` · `cleanse CONDITIONS` · `hide` · `veil` (attacked with Disadvantage) · `ghost` (walk through creatures) · `pierce TYPES` · `sure attacks|saves|checks [next] [names]` · `nectar` · `hurt small` (price in blood) · `together N [kin]` (up to N other Gun that call bodies do it at once, each for its own price)
**Moving, seeing, shape:** `speed` · `fly` · `climb` · `swim` · `burrow` · `move [fly]` · `teleport` · `swap` (places) · `sense darkvision|blindsight|tremorsense|truesight` · `read hp,ac,saves,speeds,conditions,defenses,cl,current_cp` · `size large|huge|small|tiny`
**In `worn`:** `ac [n]` · `resist TYPES` · `immune CONDITIONS` · `steady frightened,charmed,poisoned,prone,forced_movement…` · `saves str,con` · `skill Perception` · `sense …` · `speed` · `fly` · `climb` · `swim` · `burrow` · `deep` (more Nectar, from the table) · `honey N` · `places N` · `hp N`
**In `on`:** `hit`, `melee_hit`, `start`, `bloodied_start`, `struck`, `hurt`, `missed`, `kill`, `initiative`

Names in a list are joined with commas and no space: `resist fire,cold`.

## Called bodies
`call`: `as` (its name), `build` brute (one strong), beast (one quick), pack (many small), troop (soldiers), phantom (a shape that strikes), shade (ghost, flies), servant (does not fight), `type` of its damage, `strike` (name of its blow), `hit` (items on its hit), `kind` Construct, Undead, Beast, Spirit, Plant …, `fly`, `range` or `reach`, `size` Large, `resist_damage`, `immune_damage`, `immune_conditions` (lists), `count`, `speed`, `swim_speed_ft`, `kin` (phantom, pack …: what other calls name it by). With `"to":"self"` the body appears beside the keeper.

## Examples
```json
{"id":"ember_needle","name":"Ember Needle","rank":2,"role":"strike","look":"A red wasp without wings. It draws its sting over stone until it glows.","eats":"Lamp oil","hit":["deal strike fire","bleed small fire for round"]}
{"id":"moon_fall","name":"Moon Fall","rank":4,"role":"blast","look":"A round white moth. Its dust falls upward.","eats":"Dew from a night with a full moon","area":true,"save":"dex","fail":["deal blast radiant","blinded for turn"]}
{"id":"iron_skin","name":"Iron Skin","rank":2,"role":"guard","look":"A flat grey louse that rings when it is struck.","eats":"Filings","worn":["ac 1","resist slashing","steady prone,forced_movement"]}
{"id":"cloud_step","name":"Cloud Step","rank":3,"role":"move","act":"bonus_action","to":"self","look":"A tuft of white down with six legs.","eats":"Morning fog","do":["move fly","ac for round"]}
{"id":"ash_mend","name":"Ash Mend","rank":3,"role":"heal","to":"ally_or_self","look":"A grey beetle that buries itself in cold hearths.","eats":"Ash of a good fire","do":["heal"]}
{"id":"host","name":"Ghost Host","rank":5,"role":"call","look":"A black beetle with a helmet of bone.","eats":"Rust from old swords","call":{"as":"Ghost Soldier","build":"troop","type":"necrotic","fly":true,"kind":"Undead","resist_damage":["bludgeoning","slashing"]}}
{"id":"rice_pot","name":"Rice Pot","rank":1,"role":"craft","look":"A round brown beetle, always warm.","eats":"One raw egg","outside":"Once a day it fills a pot with cooked rice for ten people. The rice keeps for one day."}
```

## Written moves
`moves.json` holds the moves of several Gun, in the same words as a line, with `needs`: the Gun that must be awake, each an id, `{"family"|"kin"|"of": …, "count": n}`. Two words are theirs alone: `gather` (all called bodies of a kin come together and are used up; the dice are rolled once for each) and `command` (the group of called bodies that strikes at once).

## Recipes
`recipes.json`: id of the Gun that is made: the ids of the Gun that go in, an id as often as it is needed. A fitting material always comes on top. A Gun that simply grows into its next form has `next` in its own line and no recipe.
