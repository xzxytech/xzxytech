#!/usr/bin/env python3
"""Run the fact-check workbook tool without installing anything.

    python3 factcheck.py examples/synthetic_ai_draft.md
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fact_check_workbook.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
