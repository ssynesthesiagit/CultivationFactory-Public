"""Optional package guidance and policy enrichment shared by Factory/inventory.

Core loaders retain Aspect policy authority. Optional guidance never invalidates
that policy, and providers keep their own activation gates.
"""
import json
import zipfile


def enrich_policy(policy, sheet, package):
    """Return an enriched copy; missing/malformed optional JSON is neutral."""
    from .target_knowledge import policy_goal
    guidance = dict(sheet)
    try:
        with zipfile.ZipFile(package) as archive:
            profile = json.loads(archive.read('Dao_IChing_Combat_Profile.json'))
        if (isinstance(profile, dict) and profile
                and isinstance(profile.get('dao_i_ching', profile), dict)):
            guidance['dao_i_ching'] = profile
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        pass
    result = dict(policy)
    result.update(policy_goal(dict(policy), guidance) or {})
    return result
