"""State laws at a glance: tile map, summary figures, shortlist comparison and full table."""
from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from lawdata import GRID, HIGHLIGHT, bins_for, law_display, law_notes, law_value, load_laws, shortlist_picker

laws, meta = load_laws()
COLS = meta["columns"]
SOURCES = meta["sources"]
NAMES = dict(zip(laws["id"], laws["name"]))
GROUPS = ["Taxes", "Work", "Housing", "Personal", "Family"]

st.title("State laws to compare before you move")
st.caption(f"{len(COLS)} laws that change your budget, family and daily life, for all 50 states and DC. "
           f"Current as of {meta['as_of']}. General information, not legal or tax advice.")

with st.sidebar:
    st.header("Your shortlist")
    picked, shortlist = shortlist_picker(NAMES)

# ---------- Summary figures ----------
states_only = laws[laws["id"] != "DC"]
m = st.columns(2) + st.columns(2)
m[0].metric("States with no wage income tax", int((states_only["inc"] == 0).sum()), help="States with no tax on wages")
m[1].metric("States at the $7.25 minimum wage", int((states_only["mw"] == 7.25).sum()), help="States using the federal minimum")
m[2].metric("States with paid family leave", int((states_only["pfl"] == "Yes").sum()), help="States with a program, plus DC")
m[3].metric("States with estate/inheritance tax", int((states_only["estateCat"] != "None").sum()), help="States with one, plus DC")
st.caption("Washington, DC also has paid family leave and an estate tax.")

# ---------- Tile map ----------
options = {f"{c['group']} · {c['label']}": c for c in COLS}
choice = st.selectbox("Law shown on the map", list(options))
col = options[choice]
bins = bins_for(col, laws)


def tile_map_html() -> str:
    idx = laws.set_index("id")
    tiles = []
    for b in bins:
        for sid in laws.loc[b["mask"].values, "id"]:
            x, y = GRID[sid]
            row = idx.loc[sid]
            tip = f"{row['name']}: {law_display(col, row)}"
            ring = f"box-shadow:0 0 0 3px {HIGHLIGHT},0 0 0 5px #101418;z-index:1;" if sid in shortlist else ""
            tiles.append(
                f'<div title="{escape(tip)}" style="grid-column:{x + 1};grid-row:{y + 1};background:{b["color"]};'
                f'color:{"#fff" if b["dark"] else "#101418"};{ring}border-radius:6px;display:flex;align-items:center;'
                f'justify-content:center;font:700 clamp(9px,1.3vw,14px) sans-serif;position:relative">{sid}</div>')
    return ('<div style="display:grid;grid-template-columns:repeat(11,minmax(0,1fr));gap:4px;'
            'aspect-ratio:11/8.3;width:100%">' + "".join(tiles) + "</div>")


def legend_html() -> str:
    items = "".join(
        f'<li style="display:flex;gap:10px;align-items:center;margin:4px 0">'
        f'<span style="width:22px;height:16px;border-radius:4px;background:{b["color"]};border:1px solid #d8dee2;flex:none"></span>'
        f'{escape(b["label"])}<span style="margin-left:auto;color:#5b6670">{int(b["mask"].sum())}</span></li>'
        for b in bins)
    return f'<ul style="list-style:none;padding:0;margin:0;font-size:14px">{items}</ul>'


left, right = st.columns([3, 2], gap="large")
with left:
    st.markdown(tile_map_html(), unsafe_allow_html=True)
    st.caption("Hover over a state for its value. Your shortlist is outlined in gold.")
with right:
    st.subheader(col["label"])
    st.caption(col["note"])
    st.markdown(legend_html(), unsafe_allow_html=True)
    src = SOURCES[col["src"]]
    st.markdown(f"Source: [{src['name']}]({src['url']})")

# ---------- Shortlist comparison ----------
st.subheader("Your shortlist")
if not shortlist:
    st.info("Pick states in the sidebar to compare them side by side.")
else:
    idx = laws.set_index("id")
    for g in GROUPS:
        rows = {c["label"]: [law_display(c, idx.loc[s]) for s in shortlist] for c in COLS if c["group"] == g}
        st.markdown(f"**{g}**")
        st.dataframe(pd.DataFrame(rows, index=picked).T)

# ---------- Full table ----------
st.subheader("Every state, every law")
f1, f2 = st.columns([2, 1])
groups = f1.multiselect("Show", GROUPS, default=GROUPS)
q = f2.text_input("Find a state", "")
shown = [c for c in COLS if c["group"] in groups]
table = pd.DataFrame({"State": laws["name"]})
for c in shown:
    table[c["label"]] = [law_value(c, r) for _, r in laws.iterrows()]
    if c.get("sub"):
        table[c["label"] + " (notes)"] = [law_notes(c, r) for _, r in laws.iterrows()]
if q:
    table = table[table["State"].str.contains(q, case=False, regex=False)]
st.dataframe(table, hide_index=True, height=620)
st.caption("Click a column heading to sort. Use the menu on the table to download it as CSV. "
           "Laws change often, and many vary by city or county. Check the state's official site before deciding.")
