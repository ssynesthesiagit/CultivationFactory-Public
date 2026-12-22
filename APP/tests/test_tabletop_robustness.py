"""Run the page coordination regressions against its real function bodies."""
import subprocess
from pathlib import Path



def test_page_coordination():
    subprocess.run(["node", str(Path(__file__).with_name("tabletop_robustness.cjs"))], check=True)
