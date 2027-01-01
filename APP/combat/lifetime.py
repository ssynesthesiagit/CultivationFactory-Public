"""Project the dated marks kept with a character's owner items onto the table sheet."""
from . import table_advance


def choices(sheet, kind):
    from factory_authoring import path_access
    from non_aspect_authority import foundation_mechanics as fm
    from . import mythic
    from .spiritual_bodies import BODIES

    have = table_advance.known(sheet)
    if kind == "spiritual_body":
        return {key: row["name"] for key, row in BODIES.items()}
    if kind == "foundation":
        return {key: row["display_name"] for key, row in fm.verified_foundation_records().items()
                if key != (sheet.get("foundation") or {}).get("foundation_id")
                and any(fm.COMPACT_TO_CANONICAL[p] in have["paths"] for p in row["compatible_path_ids"])}
    if kind == "outside_aspect":
        return {key: key.split(".")[-1].replace("_", " ").title() for key in path_access.access()
                if key not in have["aspects"] and not path_access.can_learn(key, have["paths"], have["talents"], taught=True)}
    if kind in ("second_aspect", "dao_damage"):
        daos = mythic.daos(sheet, path_access._mechanics(), have["cl"])
        if kind == "dao_damage":
            return {t: t.title() for key in daos for t in mythic.damage_types(key)}
        return {key: key.split(".")[-1].title() for key in sorted(have["aspects"] - {next(iter(daos), None)})}
    return {}


def project(sheet, items):
    if sheet.get("lifetime_marks"):
        return sheet
    marks = [item for item in items if item["kind"] == "mark"]
    lodged = lodged_gate(items)
    if not marks and not lodged:
        return sheet
    out = {**sheet, "lifetime_marks": marks, "lodged_gate": lodged}
    for mark in marks:
        rule, value = mark["record"]["lifetime"], mark["choice"]
        kind = rule.get("choice")
        if kind == "outside_aspect":
            out = table_advance.apply(out, {"aspects": [{"id": value}]})
        elif kind == "spiritual_body":
            out["being"] = {**out.get("being", {}), "spiritual_body": value, "mastered": False}
        elif kind == "foundation":
            from non_aspect_authority import foundation_mechanics as fm
            state = fm.resolve_initial_foundation_state(fm.verified_foundation_records()[value], table_advance.known(sheet)["paths"])
            out["second_foundation"] = {**state, "stage": "Awakened"}
        elif kind == "second_aspect":
            out["extra_dao_aspect"] = value
        if rule.get("sense"):
            out["senses"] = [*out.get("senses", []), {"feature_id": mark["record"]["consumable_id"],
                             "sense": rule["sense"], "range_ft": rule["range_ft"], "when": "always"}]
        if rule.get("skip_tribulation"):
            from .realm_bands import REALMS
            out["skip_tribulation"] = next((level - 1 for _, level in REALMS if level > mark["cl"]), None)
        for key in ("immortal_art_slots", "places", "joined_moves", "linked_concentration"):
            if key in rule:
                out[key] = rule[key]
        if "age" in rule:
            out["identity"] = {**out["identity"], "age": rule["age"]}
    return out


def lodged_gate(items):
    """What the trade has done to a formation master: marks that no pill left. Each ground that kept itself has sent one gate
    home, and a flag may have been paid with warmth, for a year."""
    from .trades.formations import RULES

    f = next((item["record"].get("formations", {}) for item in items if item["kind"] == "trades"), {})
    home = {site.get("lodged") for site in f.get("sites", {}).values()}
    rows = [(f"{row['name']} lives in you", f"{row['gives']} {row['costs']}", row["fight"]) for row in RULES["lodged_gates"] if row["name"] in home]
    given = {p["ask"] for p in f.get("payments", ()) if f["day"] - p["day"] < 365}
    rows += [(row["name"], row["price"], row["fight"]) for i, row in enumerate(RULES["requests"], 1) if i in given and "fight" in row]
    return [{"kind": "mark", "choice": "", "record": {"consumable_id": "trade.formations." + name.lower().replace(" ", "_"), "name": name, "text": text, "lifetime": rule}}
            for name, text, rule in rows]


def powers(sheet, items):
    """Passive events and the one-use actions carried into this match."""
    marks = sheet.get("lifetime_marks", [])
    result = {}
    for item in [*marks, *sheet.get("lodged_gate", []), *(r for r in items if r["kind"] == "consumable")]:
        record = item["record"]
        rule = record.get("lifetime")
        if not rule:
            continue
        key = record["consumable_id"]
        if item["kind"] == "mark":
            effects = [{"type": "on_event", **event} for event in rule.get("events", [])]
            if not effects and "power" not in rule:
                continue
            economy = "passive"
        elif "action" in rule and len(marks) < 3 and not any(m["name"] == item["name"] for m in marks):
            effects, economy = [rule["action"]], "action"
        else:
            continue
        result[key] = {"mechanic_id": key, "kind": "treasure", "aspect_id": None, "name": record["name"],
                       "text": record["text"], "activation": {"economy": economy}, "range": {"kind": "self"},
                       "duration": {"kind": "instant"}, "cost": [], "effects": effects, **rule.get("power", {})}
    return result


def passives(sheet, numbers):
    from .d20_rewrite import compile_rows
    for mark in [*sheet.get("lifetime_marks", []), *sheet.get("lodged_gate", [])]:
        record = mark["record"]
        base = {"feature_id": record["consumable_id"], "name": record["name"]}
        rule = record["lifetime"]
        for row in rule.get("passives", []):
            yield {**base, **row}
        if rule.get("rewrite"):
            yield from compile_rows({"rules": [rule["rewrite"]]}, {**base, "block": "d20_rewrite"}, numbers, {})
        if rule.get("choice") == "dao_damage":
            defense = {**base, "block": "defense", "damage_types": [mark["choice"].upper()]}
            yield {**defense, "kind": "immunity"}
            yield {**defense, "kind": "ignore_resistance", "attack_kinds": [], "immunity_as_resistance": "ignored"}
        if "minimum_die" in rule:
            yield from compile_rows({"rules": [{"rolls": ["check"], "skills": [rule["skill"]], "op": "set",
                                                "value": rule["minimum_die"], "when": "below_value"}]},
                                    {**base, "block": "d20_rewrite"}, numbers, {})
        if rule.get("share_damage"):
            yield {**base, "block": "damage_bond", "other": mark["choice"], "divisor": rule["share_damage"]}


def partner(engine, actor):
    from .typed_reactions import _rows
    for row in _rows(engine, actor.entity_id, "damage_bond"):
        other = engine.state.actors.get("actor:factory." + row["other"])
        if other and other.active:
            return other, row


def share(engine, target, amount, kind, dealer, intent, depth):
    from .save_context import pick
    from .history_feed import note

    if not (pair := partner(engine, target)):
        return amount
    other, rule = pair
    flag = "damage_round_share"
    half = amount // rule["divisor"]
    if other.turn_flags.get(flag) == engine.state.round_number:
        return amount
    if not pick(engine, other, "share_damage", rule["name"], ["share"], subject=target, intent=intent,
                labels={"share": f"Take {half} damage for {target.display_name}"},
                automatic=other.current_hp > half and other.current_hp > target.current_hp):
        return amount
    other.turn_flags[flag] = target.turn_flags[flag] = engine.state.round_number
    note(engine, rule["feature_id"], other, f"{other.display_name} takes {half} damage for {target.display_name}.")
    engine._commit_damage(other, half, kind, rule["feature_id"], dealer, None,
                          reaction_depth=depth + 1, source_flags=("unreducible", "transferred"))
    return amount - half
