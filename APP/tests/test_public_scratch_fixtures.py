"""Publication privacy and browser-free GM sheet fixture contracts."""
from pathlib import Path
import shutil
import subprocess

import pytest


TESTS = Path(__file__).resolve().parent


@pytest.mark.parametrize("script", ["gm_sheet_renderer_dom.test.mjs", "gm_sheet_view_model.test.mjs"])
def test_scratch_gm_sheet_node_contracts(script):
    node = shutil.which("node")
    assert node is not None, "Node is required to verify the public Scratch sheet contracts"
    subprocess.run([node, "--test", str(TESTS / script)], cwd=TESTS.parent, check=True)
