"""Shared helpers: law data loading, formatting, colour scales and the shortlist picker."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).parent
DATA = ROOT / "data"
RAMP = ["#e3f1ee", "#b5dbd3", "#7fc0b4", "#4a9f92", "#257a6e", "#0e5248"]
DARK_TEXT_FROM = 3  # ramp index from which tile text turns white
HIGHLIGHT = "#f2b705"
DEFAULT_SHORTLIST = ("TX", "CO", "NC")

# Tile-grid map: (column, row) for each state on an 11 x 8 grid.
GRID = {
    "AK": (0, 0), "ME": (10, 0), "VT": (9, 1), "NH": (10, 1), "WA": (0, 2), "ID": (1, 2), "MT": (2, 2), "ND": (3, 2),
    "MN": (4, 2), "IL": (5, 2), "WI": (6, 2), "MI": (7, 2), "NY": (8, 2), "RI": (9, 2), "MA": (10, 2), "OR": (0, 3),
    "NV": (1, 3), "WY": (2, 3), "SD": (3, 3), "IA": (4, 3), "IN": (5, 3), "OH": (6, 3), "PA": (7, 3), "NJ": (8, 3),
    "CT": (9, 3), "CA": (0, 4), "UT": (1, 4), "CO": (2, 4), "NE": (3, 4), "MO": (4, 4), "KY": (5, 4), "WV": (6, 4),
    "VA": (7, 4), "MD": (8, 4), "DE": (9, 4), "AZ": (1, 5), "NM": (2, 5), "KS": (3, 5), "AR": (4, 5), "TN": (5, 5),
    "NC": (6, 5), "SC": (7, 5), "DC": (8, 5), "OK": (3, 6), "LA": (4, 6), "MS": (5, 6), "AL": (6, 6), "GA": (7, 6),
    "HI": (0, 7), "TX": (3, 7), "FL": (8, 7),
}


def _dur(d, zero):
    if pd.isna(d):
        return "n/a"
    d = int(d)
    if d == 0:
        return zero
    if d == 42:
        return "6 weeks"
    if d % 365 == 0:
        return f"{d // 365} year" + ("s" if d > 365 else "")
    return f"{d} days" if d < 150 else f"{round(d / 30.4)} months"


def fmt(kind: str, v, key: str = "") -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)) or v == "":
        return "n/a"
    if kind == "usd":
        return f"${v:,.0f}"
    if kind == "usd2":
        return f"${v:,.2f}"
    if kind == "pct":
        return "None" if v == 0 and key in ("inc", "sales") else f"{v:g}%"
    if kind == "pct1":
        return f"{v:.1f}%"
    if kind == "idx":
        return f"{v:.0f}"
    if kind == "x":
        return f"{v:.1f}x"
    if kind == "days_res":
        return _dur(v, "No minimum")
    if kind == "days_wait":
        return _dur(v, "None")
    return str(v)


@st.cache_data
def load_laws():
    meta = json.loads((DATA / "law_columns.json").read_text())
    df = pd.read_csv(DATA / "state_laws.csv", keep_default_na=False, dtype=str)
    for c in meta["columns"]:
        if c["type"] == "num":
            df[c["key"]] = pd.to_numeric(df[c["key"]].replace("", None), errors="coerce")
    return df, meta


def law_value(c, row) -> str:
    """Main value of one law for one state, without notes."""
    v = row[c["key"]]
    return fmt(c.get("fmt", ""), v, c["key"]) if c["type"] == "num" else str(v)


def law_notes(c, row) -> str:
    return " · ".join(str(row[s]) for s in c.get("sub", []) if row.get(s) and row[s] != "None")


def law_display(c, row) -> str:
    out, extra = law_value(c, row), law_notes(c, row)
    return f"{out} ({extra})" if extra else out


def bins_for(c, df: pd.DataFrame):
    """Colour bins for a law: list of dicts with label, color, dark (white text) and a boolean mask."""
    if c["type"] == "cat":
        key = c.get("catKey", c["key"])
        n = len(c["order"])
        out = []
        for i, o in enumerate(c["order"]):
            ri = round(i * (len(RAMP) - 1) / max(1, n - 1))
            out.append({"label": o, "color": RAMP[ri], "dark": ri >= DARK_TEXT_FROM, "mask": df[key] == o})
        return out
    s = df[c["key"]]
    vals = s.dropna().sort_values().to_numpy()
    q = lambda p: vals[min(len(vals) - 1, int(p * len(vals)))]
    cuts = sorted(set([q(.2), q(.4), q(.6), q(.8)]))
    edges = [vals[0], *cuts, float("inf")]
    out = []
    for i in range(len(edges) - 1):
        lo, hi, last = edges[i], edges[i + 1], i == len(edges) - 2
        ri = round(i * (len(RAMP) - 1) / max(1, len(edges) - 2))
        f = lambda v: fmt(c["fmt"], v, c["key"])
        label = f"{f(lo)} and up" if last else f"{f(lo)} to under {f(hi)}"
        mask = (s >= lo) & (True if last else (s < hi))
        out.append({"label": label, "color": RAMP[ri], "dark": ri >= DARK_TEXT_FROM, "mask": mask.fillna(False)})
    if s.isna().any():
        out.append({"label": "No data", "color": "#f3f6f6", "dark": False, "mask": s.isna()})
    return out


def shortlist_picker(names: dict, label="States to compare (up to 5)", max_n=5):
    """Sidebar multiselect whose choice is kept when switching pages."""
    by_name = {v: k for k, v in names.items()}
    saved = st.session_state.get("shortlist_saved", [names[s] for s in DEFAULT_SHORTLIST])
    picked = st.sidebar.multiselect(label, sorted(names.values()), default=[n for n in saved if n in by_name],
                                    max_selections=max_n)
    st.session_state["shortlist_saved"] = picked
    return picked, [by_name[n] for n in picked]
