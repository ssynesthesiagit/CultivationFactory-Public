"""Hook-documentation checks cut from APP/tests/test_a2_r11_review_fixes.py (ENGINEIN1B)."""

from tests.hook_docs import catalogue


def test_damage_inheritance_contract_documented():
    from pathlib import Path
    import combat.ext
    text = catalogue()
    assert 'inherit_damage_type (boolean, default false)' in text
