"""Bind new-fight exploration policy in the existing genesis event."""
from ..ai_search import KEY, VERSION, saved_policy


def record_search_policy(engine):
    for event in engine.events:
        if event.event_type == 'MATCH_CREATED':
            event.payload[KEY] = VERSION
            return


def renew_search_observations(engine):
    """Search orders sightings against travel, including an unchanged square."""
    return True if saved_policy(engine.events) == VERSION else None
