"""Hook-documentation checks cut from APP/tests/test_a2_athletics_grants_and_receipts.py (ENGINEIN1B)."""

from tests.hook_docs import catalogue


def test_dash_receipt_documentation_distinguishes_completion_from_grants():
    docs = catalogue()
    completion = docs.split("Dash-completion receipt seam", 1)[1].split("Map altitude ceiling", 1)[0]
    assert "without granting unused movement or a typed" in completion
    assert "never a replacement" in completion
    assert "records it for a Dash-bound teleport" not in completion
    rope = docs.split("Rope anchor point choice", 1)[1].split("\n\n", 1)[0]
    assert "An AI combatant automatically chooses the nearest legal square" in rope
