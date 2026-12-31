"""The facts of the player’s life before play."""


def settled(one: dict) -> list[str]:
    """What stands about the life a character had before the story, for whoever writes on."""
    data = one["data"]
    return [f"From {data['home']}. {data['reason']}",
            *([f"Their family, and there is nobody else; whoever is not said to be dead is alive: {data['kin']}"] if data.get("kin") else []),  # whoever was born before families were on the slip has none there
            *([f"In the player's own words, which are true wherever the lines above say otherwise: {data['who']}"] if data.get("who") else [])]
