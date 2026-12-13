"""Lets any test run on its own (`python tests/test_x.py`): puts backend/ (the server modules) and the repository root (pipeline/, run_pipeline.py)
on sys.path right after tests/ itself, and eval/ last (a few tests check the eval harnesses). Every test file imports this first."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "backend"):
    if str(_p) not in sys.path:
        sys.path.insert(1, str(_p))
if str(ROOT / "eval") not in sys.path:
    sys.path.append(str(ROOT / "eval"))
