"""Scout tests reuse the fake internet from tests/tools_tests."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools_tests"))
