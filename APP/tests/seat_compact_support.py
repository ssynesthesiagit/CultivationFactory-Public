"""Shared seat-prompt fixtures moved out of tests/test_seat_compact.py.

That donor is slated for deletion in the ruthless test cut, but surviving
seat tests import ``large_fight`` (and ``frame``) from it. The definitions
below are verbatim copies of the donor's, so no survivor imports a test
module that is going away. The donor's own tests are not moved here.
"""
import json


def frame(prompt):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            assert key not in result, f"Duplicate prompt key: {key}"
            result[key] = value
        return result
    return json.loads(prompt.split("\n", 1)[1], object_pairs_hook=unique_object)


def large_fight():
    """Largest profile stress fixture: 100x100 observed map, 10,002 legal choices."""
    own = {"entity_id": "me", "display_name": "Fighter", "position": {"x": 50, "y": 50},
           "resources": {"Stamina": 7}, "action_available": True}
    nearby = {"entity_id": "near", "display_name": "Nearby foe", "position": {"x": 51, "y": 50},
              "hit_points": 20, "resources": {"private-secret": 99}}
    far = {"entity_id": "far", "display_name": "Distant foe", "position": {"x": 99, "y": 99}}
    view = {"fighter": "me", "round": 1, "actors": [own, nearby, far], "dao": {"role": ["Defender"]},
            "last_seen": [{"position": {"x": 90, "y": 90}, "round": 0}],
            "map": {"width": 100, "height": 100,
                    "terrain": [{"name": "Rough ground", "cells": [[x, y] for x in range(100) for y in range(100)]}],
                    "trees": [{"name": "Tree trunk: blocks movement and sight", "cells": [[49, 50], [90, 90]]}],
                    "walls": [{"points": [[49000, 50000], [50000, 50000]], "filled": False},
                              {"points": [[90000, 90000], [91000, 90000]], "filled": False}]}}
    legal = {f"move-{x}-{y}": {"action": "Move", "source": "Move", "targets": [],
                               "destination": {"x": x, "y": y}, "options": []}
             for x in range(100) for y in range(100)}
    legal.update(hit={"action": "Attack", "source": "weapon", "targets": ["near"],
                      "description": "Attack a creature in reach.", "cost_label": "No Stamina cost", "economy": "Action"},
                 end={"action": "End turn", "source": "End turn", "targets": []})
    return view, legal
