"""Named inhabitants use the same creature and character builders as a dungeon watch."""
import json
from pathlib import Path

from combat.divinity import new, signs

COUNTRIES = json.loads(Path(__file__).with_name("labyrinth.json").read_text())


def resident(part, row, role):
    great = row["state"] == "Great"
    record = new(native=True, hollow=row.get("hollow", great or "animal" in row), part=part, state=row["state"],
                 gifts=row["gifts"], ruins=row["ruins"])
    if "vulnerability" in row:
        record["vulnerability"] = row["vulnerability"]
    foe = dict(name=row["name"], level=row["level"], seed=row["seed"], role=role,
              sign=signs(record), picture=row["picture"])
    if "hp_per_level" in row:
        foe["hp_per_level"] = row["hp_per_level"]
    if great:
        foe.update(plan=row["plan"], weakness=row["weakness"], court=row["court"], place=row["place"])
    else:
        foe["description"] = row["description"]
    if "animal" in row:
        foe.update(animal=row["animal"], build=dict(animal=row["animal"], name=row["name"], seed=row["seed"],
                   core="base", cl=row["level"], divinity=record))
    else:
        foe.update(path=row["path"], aspect=row.get("aspect"), trade=row["trade"], divinity=record)
    return foe


def keeper(part):
    return resident(part, COUNTRIES[part][0], "lord")


def place(part, level, foes, band):
    """A country has one court. Each other resident can take one place on this floor."""
    lord, *locals_ = COUNTRIES[part]
    if foes[0]["role"] == "lord" and abs(lord["level"] - level) <= 2:
        foes[0] = keeper(part)
    available = [r for r in locals_ if abs(r["level"] - level) <= 2 and r["name"] not in band["names"]]
    slots = [i for i, foe in enumerate(foes) if foe["role"] != "lord"]
    if available and slots:
        row = available[foes[slots[0]]["seed"] % len(available)]
        i = min(slots, key=lambda n: abs(foes[n]["level"] - row["level"]))
        visitor = resident(part, row, "hunter" if "animal" in row else "guard")
        if foes[i].get("rival"):
            visitor["rival"] = True
        foes[i] = visitor
        band["names"].add(visitor["name"])
        if companion := row.get("companion"):
            seed = visitor["seed"] + 100
            foes.append(dict(**companion, seed=seed, role="companion", level=1, rival=visitor.get("rival", False),
                             build=dict(**companion, core="base", seed=seed)))


def page(rules, foe):
    from combat import creatures
    from creation import sheet
    from dungeons.foes import draft
    if "build" in foe:
        return creatures.sheet(foe["build"])
    person = sheet.grown(rules, draft(rules, foe), str(foe["seed"]))[0]
    if "hp_per_level" in foe:
        record = foe["divinity"]
        hp = foe["hp_per_level"] * foe["level"]
        from combat.divinity import RUINS
        for name in record["ruins"]:
            hp //= RUINS[name].get("hp_divisor", 1)
        stats = person["ability_scores_and_statistics"]
        stats["hit_points"].update(maximum=hp, build_state_current=hp)
    return person
