"""Candidate picker shared by the radiance light test modules.

Copied verbatim from the donor test module moved to reference/addons/tests.
Used by the radiance halo-light and radiance light-sources test modules.
"""


def pick(combat, mid, prefix, *, target=None):
    """The candidate whose published name starts with ``prefix`` (a talent prints several sub-abilities)."""
    engine = combat._load_session(mid).engine
    for row in engine.legal_candidates():
        name = getattr(engine.action_catalog.get(row.source_definition_id), 'display_name', None) or ''
        if (name == prefix or name.startswith(prefix + ':')) and (target is None or row.target_ids == (target,)):
            return row
    raise AssertionError(f'no legal candidate for {prefix!r} (target={target})')
