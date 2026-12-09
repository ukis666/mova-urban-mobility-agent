import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Tests always run the simulation in fixed-seed Test Mode (also inherited by spawned MCP servers).
import os  # noqa: E402

os.environ["MOVA_SIM_MODE"] = "test"
os.environ.pop("MOVA_SIM_RESUME", None)
TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
