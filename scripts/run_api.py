"""Launch the FastAPI service from any working directory.

python scripts/run_api.py        # http://127.0.0.1:8000  (docs: /api/docs)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    from api.main import main as run

    run()


if __name__ == "__main__":
    main()
