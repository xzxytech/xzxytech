#!/usr/bin/env python3
"""Run the tool without installing:  python3 leadlist.py raw.csv -o clean.csv"""

from b2b_lead_list.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
