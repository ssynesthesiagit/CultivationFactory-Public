"""The public fight catalog: sides and maps, with no built-in fighters."""
PRACTICE_ENCOUNTER_ID = 'encounter:practice.duel'


def public_catalog(payload: dict) -> dict:
    """Filter a caller-owned catalog copy; never alter the historical catalog."""
    payload['projections'] = []
    for battlefield in payload['battlefields']:
        battlefield['starting_positions'] = {}
    for index, team in enumerate(payload['teams'], 1):
        team['participant_ids'] = []
        team['display_name'] = f'Side {index}'
    for encounter in payload['encounters']:
        encounter['stable_id'] = PRACTICE_ENCOUNTER_ID
        encounter['display_name'] = 'Standard fight'
        for team in encounter['teams']:
            team['participant_ids'] = []
    payload['known_limitations'] = [line for line in payload['known_limitations'] if '2v2' not in line]
    return payload
