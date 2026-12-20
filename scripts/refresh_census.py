"""Save a snapshot of state-level Census cost data to data/census_state_snapshot.csv.

The app downloads live data on startup and only falls back to this snapshot when the
Census API can't be reached, so refreshing it is optional (once a year after the ACS release).

Usage:  python scripts/refresh_census.py [--key YOUR_CENSUS_API_KEY]
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import census  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default=os.environ.get("CENSUS_API_KEY"))
    ap.add_argument("--year", type=int, default=None)
    args = ap.parse_args()
    df, year = census.load_costs("state", year=args.year, api_key=args.key)
    df["acs_year"] = year
    out = ROOT / "data" / "census_state_snapshot.csv"
    df.to_csv(out, index=False)
    print(f"Saved {len(df)} rows of ACS {year - 4}-{year} data to {out}")
