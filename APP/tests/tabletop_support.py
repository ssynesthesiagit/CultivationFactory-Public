"""Shared courtyard map for APP tabletop tests (REFHELPB3).

Verbatim from the donor test module moved to reference/addons/tests/;
used by test_tabletop_speed.py and test_sysv2_objects.py.
"""
MAP = {
    "display_name": "Courtyard", "width_squares": 16, "height_squares": 10,
    "walls": [
        {"shape": "rect", "points": [[6, 2], [8, 5]], "filled": True},
        {"shape": "circle", "points": [[12, 5], [13.2, 5]], "filled": True, "blocks": "sight"},
        {"shape": "line", "points": [[2.5, 8.5], [5.5, 8.5], [6.5, 9.5]]},
    ],
    "starts": {"team1": [[1, 4], [1, 6]], "team2": [[14, 4], [14, 6]]},
}
