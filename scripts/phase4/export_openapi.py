"""Export the standalone API contract without network or database access."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from apps.api.standalone import create_app

if __name__ == "__main__":
    target = ROOT / "docs/phase4/openapi.json"
    target.write_text(json.dumps(create_app().openapi(), ensure_ascii=False, sort_keys=True, indent=2) + "\n")
