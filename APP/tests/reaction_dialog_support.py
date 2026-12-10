"""Drive the shipped table's own reaction dialog from a Python test.

tests/reaction_dialog_harness.mjs imports the complete static/tabletop/tabletop.js entry point -- the module that owns
askReaction -- with browser layout and HTTP transport stubbed, and answers the prompt through the real #ttReaction
controls. That is how these checks read the dialog's text without cutting tabletop.js at source markers.
"""
import json
from pathlib import Path
import subprocess

APP = Path(__file__).resolve().parents[1]
HARNESS = APP / "tests/reaction_dialog_harness.mjs"
MARKER = "REACTION_DIALOG "


def answer_dialog(prompt, option, tmp_path):
    """Answer one reaction prompt; returns the rendered words and the reactions body the table posts.

    The option is the id of the choice to take, or None to press Pass.
    """
    fixture = tmp_path / "reaction-dialog.json"
    fixture.write_text(json.dumps({"prompt": prompt, "option": option}))
    done = subprocess.run(["node", str(HARNESS), "--print", str(fixture)],
                          cwd=APP, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    line = next(row for row in done.stdout.splitlines() if row.startswith(MARKER))
    return json.loads(line[len(MARKER):])


def replies(shown):
    """The reactions body as (selection, option_ids) pairs, the two fields a reader's answer always decides."""
    return [(row["selection"], row.get("option_ids")) for row in shown["reactions"]]
