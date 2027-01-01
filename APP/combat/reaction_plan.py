"""Which of a fighter's reactions are asked about, which answer by themselves and which are never used: the one place
that decides it.

A plan is {"all": setting, "each": {ability: setting}}. A setting is "ask" (the player is asked while playing this
fighter), "auto" (the fighter decides) or "off". ``all`` is the switch on top, ``each`` the abilities set otherwise. A
fighter the computer plays is always on auto.

The plan marks the rows with ``ask`` or ``held_back``. A character is compiled with its saved plan. A plan saved during a
fight is kept in the fight's metadata beside who controls each fighter, and :func:`apply` marks the running engine's rows
again. Recorded steps are read, not played again, so an older step never changes.

A player can also pass on what a question offered "until my turn": {fighter: {"turn": how many turns it had begun, "since":
{ability: the event from which on}}}, kept beside the plans. It holds until the fighter's next turn begins.
"""
from __future__ import annotations

from typing import Any

ASK = {"all": "ask"}  # a character whose player has saved nothing
AUTO = {"all": "auto"}
CHARGES = ("save_charge", "resist_charge", "on_release", "charged_weapons")  # answers with a charged item (combat/item_charges.py)
REACTIONS = ("generic", "opportunity", "hit_ac", "damage_soak", "damage_reduction", "save_rescue", "d20_rewrite")


def player_decision(row: dict[str, Any]) -> bool:
    """Whether using this reaction row is up to the player: it takes the Reaction, has a price or is optional.
    A free trigger just happens; a count of uses is a limit, not a price."""
    if row.get("block") == "d20_rewrite":
        return bool(any(row["ways"]) or row.get("reaction") or row.get("optional") or row.get("limit") not in (None, "target_turn"))
    if row.get("block") == "on_event":
        return bool(row.get("optional")) or row.get("free") is False
    if row.get("free") or row.get("block") == "save_rescue" and not row.get("reaction", True):
        return bool(row.get("optional") or row.get("cost")
                    or any(cost["amount"] and not cost["resource_id"].startswith("resource:uses.") for cost in row.get("costs") or ()))
    return True


def governed(row: dict[str, Any]) -> bool:
    """Whether the row has a setting: a reaction, a trigger or a change of a roll that is up to the player."""
    return (row["block"] in REACTIONS or row["block"] == "on_event" or row["block"] == "path_rider" and row["kind"] in CHARGES) \
        and player_decision(row)


def setting(plan: dict[str, Any], key: str) -> str:
    """What the plan says about one ability: ask, auto or off."""
    return (plan.get("each") or {}).get(key) or plan["all"]


def off(engine: Any, actor_id: str, row: dict[str, Any]) -> bool:
    """Whether the fighter's player has set this row to off."""
    return bool(row.get("held_back")) and actor_id in (getattr(engine, "typed_ask_reactors", None) or ())


def by_itself(engine: Any, actor_id: str, row: dict[str, Any]) -> bool:
    """Whether a player's fighter uses this row without asking."""
    return actor_id in (getattr(engine, "typed_ask_reactors", None) or ()) and not row.get("ask")


def for_chooser(engine: Any, reactor: Any, row: dict[str, Any]) -> dict[str, Any]:
    """A row of somebody else's ability that takes ``reactor``'s Reaction, under this fighter's own settings."""
    return mark([row], (getattr(engine, "reaction_plans", None) or {}).get(reactor.entity_id) or ASK)[0]


def quiet(engine: Any, reactor: Any) -> Any:
    """The abilities this fighter's player passes on until its next turn begins: each from the question on in which they said so,
    because a step is played again from its start after every answer."""
    kept = (getattr(engine, "reaction_quiet", None) or {}).get(reactor.entity_id)
    if not kept or kept["turn"] != reactor.turns_started:
        return ()
    return [ability for ability, since in kept["since"].items() if since < engine.state.event_sequence]


def mark(rows: list[dict[str, Any]], plan: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows with the plan's marks, in place of any earlier plan's. The rows given are left as they are."""
    def marked(row: dict[str, Any]) -> dict[str, Any]:
        chosen = setting(plan, row["feature_id"])
        row = {name: value for name, value in row.items() if name not in ("ask", "held_back")}
        if chosen != "auto":
            row["ask" if chosen == "ask" else "held_back"] = True
        return row

    return [marked(row) if governed(row) else row for row in rows]


def apply(engine: Any, plans: dict[str, dict[str, Any]], passed: dict[str, dict[str, Any]]) -> None:
    """The plans saved during this fight, on the running engine, and what is passed on until the fighter's turn. A summoned
    creature follows its owner's switch on top."""
    engine.reaction_quiet = passed
    if plans == getattr(engine, "reaction_plans", {}):
        return
    engine.reaction_plans = plans
    for rows in (engine.typed_reaction_rows, engine.typed_passive_rows):
        for actor_id in list(rows):
            owner = (engine.summon_records.get(actor_id) or {}).get("owner")
            if plan := plans.get(owner or actor_id):
                rows[actor_id] = mark(rows[actor_id], {"all": plan["all"]} if owner else plan)


def shown(rows: list[dict[str, Any]], plan: dict[str, Any], mechanics: dict[str, Any]) -> dict[str, Any]:
    """The plan as the sheet shows it: the switch on top, and each ability that has a setting with its price and its moment."""
    from . import paying, reaction_words
    from .typed_reactions import _uses_reaction

    mine: dict[str, list[dict[str, Any]]] = {}
    for row in filter(governed, rows):
        mine.setdefault(row["feature_id"], []).append(row)
    choices = []
    for key, parts in mine.items():
        record = mechanics.get(key) or {}
        prices = {reaction_words.price(part) for part in parts}
        choices.append({"id": key, "name": record.get("name") or parts[0].get("name") or key.rsplit(".", 1)[-1].replace("_", " ").title(),
                        "when": reaction_words.when(parts, (record.get("activation") or {}).get("trigger") or ""),
                        "takes_reaction": any(map(_uses_reaction, parts)), "price": " or ".join(sorted(prices - {""})),
                        "setting": setting(plan, key), "paid_by": next(filter(None, map(paying.shown, parts)), None)})
    # What has no setting and is priced, such as the riders of a hit: only which pool pays is the player's (combat/paying.py).
    by_itself = {row["feature_id"]: {"id": row["feature_id"], "name": row["name"], "paid_by": paid_by} for row in rows
                 if row["feature_id"] not in mine and (paid_by := paying.shown(row)) and paid_by["key"] == f"reaction:typed.{row['feature_id']}"}
    return {"all": plan["all"], "each": plan.get("each") or {}, "choices": choices, "by_itself": list(by_itself.values())}
