from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("EMBEDDING_PROVIDER", "deterministic_test")
os.environ.setdefault("REQUIRE_EMBEDDING_SERVICE", "false")
os.environ.setdefault("ENABLE_DEV_AUTH", "true")
