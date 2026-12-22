"""Plug-in documentation regressions (MGR-T15 Soul Vessel F6): public source-only checks."""

from tests.hook_docs import catalogue
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_hook_catalogue_documents_concentration_hooks_and_shared_helper_is_labelled():
    """Architecture-guard regression (F6): hooks used by plug-ins are named in the ext/__init__ docstring,
    and the ash_garden helper imported by foundations3 is labelled shared."""
    import ast
    init_doc = catalogue()
    for name in ('concentration_save_sources(engine, subject)', 'concentration_save_resolved(engine, subject, roll, dc, maintained, sources)'):
        assert name in init_doc
    garden = ast.get_docstring(ast.parse((ROOT / 'combat/ext/ash_garden.py').read_text(encoding='utf-8'))) or ''
    assert 'shared' in garden.lower() and 'owns_zero_drop' in garden


def test_hook_catalogue_documents_the_general_passage_queries():
    """F11R F-B: the Dust guide points at the general opening and transit queries,
    and the ext catalog carries their name, arguments and default-inert text."""
    import ast
    init_doc = catalogue()
    opening_doc = ast.get_docstring(ast.parse((ROOT / 'combat/opening_passage.py').read_text(encoding='utf-8'))) or ''
    # Check each complete contract locally: unrelated hook text must not satisfy
    # a missing return type, movement scope or default-inert guarantee.
    names = ('movement_opening_width(engine, actor)', 'transit_stop_allowed(engine, actor)')
    opening, transit = init_doc.split(names[0], 1)[1].split(names[1], 1)
    transit = transit.split('attack_target_interception(', 1)[0]
    for catalog, provider in (
        (opening, opening_doc.split(names[0], 1)[1].split(names[1], 1)[0]),
        (transit, opening_doc.split(names[1], 1)[1].split('Both queries', 1)[0]),
    ):
        # The provider docstring is the canonical name/args/return/default contract.
        assert ' '.join(provider.split()) in ' '.join(catalog.split())
        assert 'Default-inert' in catalog
        assert 'pure opt-in' in catalog
        assert 'must gate actual live state' in catalog
    assert 'Needs at least one True and no False answer' in transit
    guide = (ROOT.parent / 'docs/rules/DUST_CULTIVATOR_NATIVE.md').read_text(encoding='utf-8')
    assert 'movement_opening_width' in guide and 'transit_stop_allowed' in guide


def test_source_fact_admission_hooks_are_documented_in_the_ext_contract():
    """Fact-admission hooks have explicit signatures, return contracts, and inert defaults."""
    import re

    init_doc = catalogue()
    hooks = {
        'fact_admission_schema': 'fact_admission_schema(session, source, subject, kind)',
        'fact_admission_validate': 'fact_admission_validate(session, source, subject, kind, value)',
        'fact_admitted': 'fact_admitted(session, record)',
        'combat_fact_admission_allowed': 'combat_fact_admission_allowed(session, source, subject, kind)',
    }
    for name, signature in hooks.items():
        assert signature in init_doc, f'Document {name} with its arguments'
        assert re.search(re.escape(signature) + r'\s*->', init_doc), f'Document the return value of {name}'
    assert 'No schema/admission subscriber rejects input with no mechanical change' in init_doc
    source = (ROOT / 'combat/ext/__init__.py').read_text(encoding='utf-8')
    assert '# fact_admission_schema(' not in source, 'Keep the hook contract in the module docstring'

