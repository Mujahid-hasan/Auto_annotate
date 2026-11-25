"""Make scripts/ importable from tests without packaging the repo."""

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))


def run_script(script, *args, cwd=REPO):
    """Run a script as a CLI subprocess — the shared external seam."""
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True, text=True, cwd=cwd,
    )
