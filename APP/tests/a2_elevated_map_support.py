"""Raised-canopy map for the A2 height tests (copied from the reference
elevated_teleport_destinations helper body)."""


def elevated_map(height):
    # An authored tree uses a thin cross-shaped sight blocker but a solid
    # movement cell. Look diagonally at its clear top, not through either arm;
    # a full-cell crate instead hides its exact top from a viewer below it.
    # Rasterization must preserve the absolute BLOCKED span (20, 20 + height).
    return {
        "display_name": "Raised canopy",
        "width_squares": 12, "height_squares": 8, "walls": [],
        "trees": [{"x": 8, "y": 4, "size": 1, "height_ft": height,
                   "base_altitude_ft": 20, "occluder": "centerline"}],
        "starts": {"team1": [[1, 3]], "team2": [[10, 7]]},
    }
