"""pytest configuration: make the core package and the experiment helpers importable.

These tests check software behaviour (unit and integration). They are separate from
the scientific evaluation in experiments/ and never read datasets/eval/."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "experiments"))
