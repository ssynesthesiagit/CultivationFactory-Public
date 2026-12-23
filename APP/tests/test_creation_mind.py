"""The local AI designs a character: whatever it writes inside the shape it is given becomes a whole, legal draft."""
import json
import random
import re

import pytest

from app.api import create_app
from creation import mind
from creation.walk import Walk


def writer(rng):
    """Stands in for the model: writes at random whatever the shape allows."""
    def ways(tokens, at):
        found = [[]]
        while at < len(tokens) and tokens[at] != ")":
            if tokens[at] == "|":
                found.append([])
                at += 1
                continue
            node, at = ways(tokens, at + 1) if tokens[at] == "(" else (tokens[at], at)
            found[-1].append(node)
            at += 1
        return found, at

    def ask(row, system, talk, heard, *, limit, shape):
        rules = dict(re.fullmatch(r"(\w+) ::= (.*)", line).groups() for line in shape.strip().split("\n"))
        plain = {"said": "A plain sentence.", "told": "A plain sentence. And one more.", "title": "Old Oar"}
        trees = {name: ways(re.findall(r'"(?:[^"\\]|\\.)*"|[()|]|\w+', rule), 0)[0] for name, rule in rules.items() if name not in plain}

        def write(node):
            if isinstance(node, list):
                return "".join(map(write, rng.choice(node)))
            return json.loads(node) if node[0] == '"' else plain.get(node) or write(trees[node])

        answer = write(trees["root"])
        heard(answer)
        return answer
    return ask


def test_what_the_ai_designs_is_legal_whole_and_leaves_alone_what_the_player_keeps(catalog_environment, monkeypatch):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    for seed, (level, power) in enumerate([(1, "heroic"), (8, "rival/boss"), (20, "supporting")]):
        random.seed(seed)
        monkeypatch.setattr(mind.models, "ask", writer(random.Random(seed)))
        draft = {"id": "x", "level": level, "power": power, "idea": "a ferryman who fights with his oar", "name": "", "title": "", "story": {}, "choices": {}, "kept": []}
        heard = []
        made = mind.imagine(rules, draft, heard.append)
        walk = Walk(rules, rules.menus, made)
        assert not walk.missing and not walk.dropped
        assert made["name"] and made["title"] and made["story"].keys() == {"concept", "fights", "looks", "manner", "past"}
        told = {slot: picks for event in heard for slot, picks in event["choices"].items()}
        assert told == made["choices"]  # the page has heard of every choice

        made["kept"] = ["aspect", "background", "name", "concept"]
        other = mind.imagine(rules, made, heard.append, wish="older, and sly")
        assert not Walk(rules, rules.menus, other).missing
        assert all(other["choices"][slot] == made["choices"][slot] for slot in ("aspect", "background"))
        assert other["name"] == made["name"] and other["story"]["concept"] == made["story"]["concept"]

        person = mind.imagine(rules, made, heard.append, chapters=["person"])
        assert {slot for slot, picks in person["choices"].items() if picks != made["choices"][slot]} == set()
