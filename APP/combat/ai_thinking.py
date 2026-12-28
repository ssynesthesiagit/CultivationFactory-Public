"""What a computer-played fighter weighed, and why, in the words the table shows.

The controller's record of a decision scores every alternative by candidate id. `named_options` adds the names of the best
few to that record; `thinking` reads the last decisions of a fight back from its journal, newest first.
"""
import json
import re

OPTIONS = "OPTIONS"  # the code of the row `named_options` adds to a record's diagnostics
_BEST = 6
_TAIL_BYTES = 4 * 1024 * 1024

# A score's component, in a player's words. A component that is not here shows its own name.
_REASONS = {
    "harm": "Damage it should do",
    "arm": "Draws a weapon with enough reach",
    "body": "Strikes the body left behind",
    "return": "Returns to the body to fight",
    "pair": "Opens a second weapon strike",
    "habit": "Personal preference",
    "purpose": "What their Dao asks of them",
    "focus": "Follows a companion’s attack",
    "intercept": "Protects the group from a threat",
    "initiative": "Makes the enemy commit first",
    "pursuit": "Keeps after the same opponent",
    "reply": "Limits the next counterattack",
    "rescue": "May keep a fighter on their feet",
    "follow_up": "What it can still do this turn",
    "pivot": "Another plan if the first blow misses",
    "flank": "Gets behind an engaged enemy",
    "advance": "Closes the distance",
    "withdraw": "Steps out of counterattack range",
    "next_turn": "Sets up the next turn",
    "shade": "Light that suits its Dao",
    "dash": "Gets closer this turn",
    "guess": "Aims at the last sighting",
    "spread": "Catches several enemies",
    "footwork": "Preferred approach",
    "hazard": "Danger along the route",
    "crossfire": "Companions in harm’s way",
    "protected": "An enemy could step in",
    "reflection": "The enemy could reflect it",
    "block": "The enemy may absorb the blow",
    "counter": "Risks being struck before the attack lands",
    "draw_reply": "Draws out the enemy’s defense",
    "reserve": "Spends energy needed to block a hit",
    "spent": "Extra effect has no use now",
    "pierce": "Bypasses a resistance already seen",
    "restraint": "Avoids helping the enemy",
    "control": "Holds an enemy back",
    "command": "Its creatures join the fight",
    "setup": "Makes the next moves stronger",
    "scout": "Checks the approach to a recent sighting",
    "patrol": "Crosses back through the middle",
    "sightline": "Risks a worse shot next turn",
    "watch": "Guards the crossing",
    "help": "Healing and shelter",
    "guard": "Defends itself",
    "reach": "More can be done from there",
    "danger": "Enemies next to it",
    "ground": "Range, cover and light",
    "escape": "Leaves a harmful area",
    "risk": "Hazards and free attacks on the way",
    "stand": "Standing up first",
    "cost": "What it spends",
    "step": "The walk itself",
    "own_harm": "Hurts its user",
    "allies": "Allies caught in it",
    "wait": "Nothing better to do",
    "flight_support": "Safe place to land",
    "flight_expiry": "Flight is running out",
    "search_unknown_opponent": "Looking for an enemy",
    "free_preparation": "Free preparation",
    "bystander": "Staying out of danger",
    "bystander_safety": "Staying out of danger",
    "no_pacing_in_contact": "Already within reach",
    "placement_admission": "No good place for it",
    "repeated_setting": "Already done this turn",
    "observed_area_stay": "Stays in an area it can see",
    # A move outside its own ordinary turn is still weighed by the controller itself.
    "target": "Choice of target",
    "position": "Range and formation",
    "tactical_position": "Cover, and enemies next to it",
    "survival": "Staying alive",
    "avoidable_risk": "Hazards and free attacks on the way",
    "ally_support": "Help for an ally",
    "character_policy": "Fits this fighter's Dao",
    "policy_sequence": "The right moment for it",
    "defeat_prevention_or_finish": "Could finish a target",
    "immediate_effect": "Expected damage",
    "resource_use": "What it spends",
    "friendly_fire": "Allies caught in it",
    "self_harm": "Hurts its user",
    "rider_utility": "Extra effect",
    "flight_position": "Height and reach in the air",
    "posture": "Standing up first",
}
_SENTENCE = re.compile(r"Dao: (?P<dao>.*?)\. Chose (?P<rest>.*)", re.S)
_REACTION = re.compile(r"(USE|DECLINE) reaction for visible pending damage ([1-9]\d*)\.")


def named_options(state, candidates, scored):
    """The best alternatives of one decision by name: one of each action and target, and one place to move to."""
    by_id = {candidate.candidate_id: candidate for candidate in candidates}
    options = {}
    for score in scored:
        candidate = by_id[score.candidate_id]
        move = candidate.kind == "MOVE"
        key = "MOVE" if move else (candidate.source_definition_id, candidate.target_ids)
        if key in options:
            continue
        options[key] = {
            "candidate_id": candidate.candidate_id, "option_ids": list(score.option_ids), "move": move,
            "name": f"{candidate.display_name.partition(' to ')[0]} {candidate.movement_cost_ft} ft" if move else candidate.display_name,
            "targets": [state.actors[i].display_name for i in candidate.target_ids if i != candidate.actor_id and i in state.actors],
        }
        if len(options) == _BEST:
            break
    return {"code": OPTIONS, "round": state.round_number, "weighed": len(scored), "options": list(options.values())}


def _capital(text):
    return text[:1].upper() + text[1:]


def _decision(record, named):
    scores = {(row["candidate_id"], tuple(row["option_ids"])): row for row in record["scored_alternatives"]}
    options = []
    for option in named["options"]:
        score = scores[option["candidate_id"], tuple(option["option_ids"])]
        reasons = sorted((part for part in score["components"] if part["value"]), key=lambda part: -abs(part["value"]))
        options.append({
            "name": option["name"], "targets": option["targets"], "score": score["total"], "chosen": not options,
            "reasons": [{"text": _REASONS.get(part["component"]) or _capital(part["component"].replace("_", " ")),
                         "value": part["value"]} for part in reasons]})
    said = _SENTENCE.match(record["explanation"])
    dao = said["dao"]
    return {"round": named["round"], "dao": "" if dao.startswith("no Aspect profile") else dao,
            "why": _capital(said["rest"].rpartition(": ")[2]), "weighed": named.get("weighed", len(scores)), "options": options}


def _model_decision(row):
    chosen = [option["action"] for option in row.get("chosen_menu") or ()]
    built_in = (row.get("built_in_menu") or {}).get("action")
    return {"id": f"model:{row['recorded_at']}:{row.get('decision_id')}", "state_version": row.get("state_version"),
            "round": row.get("round"), "actor_id": row.get("actor_id"), "text": row["text"], "model": row.get("model"),
            "failed": bool(row.get("fallback") or row["kind"] == "ERROR"), "seconds": round(row.get("latency_ms", 0) / 1000, 1),
            "instead": built_in if chosen and chosen[0] != built_in else None}


def thinking(match_dir, model_rows, *, since=0, actors=(), limit=30):
    """The last decisions of the computer's fighters, newest first: the built-in AI's from the journal, a model's from its log.

    `since` is a state version: decisions made there or later.
    """
    path = match_dir / "ControllerJournal.ndjson"
    lines = []
    if path.exists():
        with path.open("rb") as stream:
            start = stream.seek(max(0, stream.seek(0, 2) - _TAIL_BYTES))
            lines = stream.read().splitlines()[1 if start else 0:]
    wanted = set(actors)
    found = []

    def add(record, decision):
        if not wanted or record["actor_id"] in wanted:
            found.append({"id": record["decision_id"], "state_version": record["state_version"],
                          "actor_id": record["actor_id"], **decision})

    for line in reversed(lines):
        if len(found) >= limit:
            break
        if b"pending damage" in line:
            for record in reversed(json.loads(line).get("reaction_decision_records") or ()):
                said = _REACTION.search(record["explanation"])
                if said and record["state_version"] >= since:
                    add(record, {"text": f"Used a reaction against {said[2]} damage." if said[1] == "USE"
                                 else f"Let {said[2]} damage through and kept the reaction."})
        elif b'"OPTIONS"' in line:
            record = json.loads(line)["primary_decision_record"]
            if record["state_version"] < since:
                break
            add(record, _decision(record, next(row for row in record["diagnostics"] if row.get("code") == OPTIONS)))
    # A model's stop message belongs to no moment of the fight: it stands where it was written.
    version = 0
    for row in model_rows:
        version = row.get("state_version", version)
        if row["kind"] != "STEP" and version >= since and (not wanted or row.get("actor_id") in wanted):
            found.append({**_model_decision(row), "state_version": version})
    return sorted(found, key=lambda row: row["state_version"], reverse=True)[:limit]
