"""Where should I move? Compare state laws and Census cost-of-living data side by side.

Run locally:  streamlit run app.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

import census

ROOT = Path(__file__).parent
DATA = ROOT / "data"
SNAPSHOT = DATA / "census_state_snapshot.csv"
COUNTY_GEOJSON = "https://raw.githubusercontent.com/plotly/datasets/master/geojson-counties-fips.json"
RAMP = ["#e3f1ee", "#b5dbd3", "#7fc0b4", "#4a9f92", "#257a6e", "#0e5248"]
HIGHLIGHT = "#f2b705"

st.set_page_config(page_title="Where should I move?", page_icon="🧭", layout="wide")

# ---------- Cost-of-living metric catalogue (from the Census) ----------
COSTS = {
    "housing_cost_index": ("Housing cost index (100 = typical state)", "idx",
                           "Average of median rent and median owner costs, relative to the median state. Housing only."),
    "gross_rent_mo": ("Median rent incl. utilities ($/mo)", "usd", "ACS B25064: contract rent plus utilities."),
    "owner_cost_mortgage_mo": ("Owner costs with a mortgage ($/mo)", "usd",
                               "ACS B25088: mortgage, property tax, insurance, utilities and fuel."),
    "utilities_mo": ("Electricity + gas + water ($/mo)", "usd", "Sum of the three utility medians below."),
    "electricity_mo": ("Electricity ($/mo)", "usd", "ACS B25132, median estimated from cost brackets."),
    "gas_mo": ("Gas ($/mo)", "usd", "ACS B25133, households that pay for gas; median estimated from brackets."),
    "water_sewer_mo": ("Water & sewer ($/mo)", "usd", "ACS B25134, reported yearly and converted to monthly."),
    "home_value": ("Median home value", "usd", "ACS B25077, owner-occupied homes."),
    "property_tax_yr": ("Median property tax paid ($/yr)", "usd", "ACS B25103."),
    "household_income_yr": ("Median household income ($/yr)", "usd", "ACS B19013."),
    "rent_pct_income": ("Rent as % of renters' income", "pct1", "ACS B25071, median gross rent as a share of income."),
    "mortgage_pct_income": ("Mortgage costs as % of median income", "pct1",
                            "Owner costs with a mortgage x 12, divided by median household income."),
    "price_to_income": ("Home price ÷ income", "x", "Median home value divided by median household income."),
}
GROUPS = ["Cost of living", "Taxes", "Work", "Housing", "Personal", "Family"]


# ---------- Formatting ----------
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
        return f"{v:.1f}×"
    if kind == "days_res":
        return _dur(v, "No minimum")
    if kind == "days_wait":
        return _dur(v, "None")
    return str(v)


# ---------- Data ----------
@st.cache_data
def load_laws():
    meta = json.loads((DATA / "law_columns.json").read_text())
    df = pd.read_csv(DATA / "state_laws.csv", keep_default_na=False, dtype=str)
    for c in meta["columns"]:
        if c["type"] == "num":
            df[c["key"]] = pd.to_numeric(df[c["key"]].replace("", None), errors="coerce")
    return df, meta


def _api_key():
    try:
        if "CENSUS_API_KEY" in st.secrets:
            return st.secrets["CENSUS_API_KEY"]
    except Exception:  # no secrets file
        pass
    return os.environ.get("CENSUS_API_KEY")


@st.cache_data(ttl=24 * 3600, show_spinner="Downloading Census cost-of-living data…")
def state_costs(api_key):
    try:
        df, year = census.load_costs("state", api_key=api_key)
        return df, year, f"live from the Census API (ACS 5-year {year - 4}–{year})", None
    except Exception as e:  # network trouble, rate limit, API change
        if SNAPSHOT.exists():
            snap = pd.read_csv(SNAPSHOT, dtype={"fips": str})
            year = int(snap["acs_year"].iloc[0]) if "acs_year" in snap else None
            return census.add_derived(snap), year, "from the saved snapshot in data/", str(e)
        return None, None, None, str(e)


@st.cache_data(ttl=24 * 3600, show_spinner="Downloading county data…")
def county_costs(state_fips, year, api_key):
    return census.load_costs("county", state_fips=state_fips, year=year, api_key=api_key)[0]


@st.cache_data(ttl=7 * 24 * 3600, show_spinner="Loading county shapes…")
def county_shapes():
    return requests.get(COUNTY_GEOJSON, timeout=120).json()


laws, meta = load_laws()
LAWCOLS = {c["key"]: c for c in meta["columns"]}
SOURCES = meta["sources"]
costs, acs_year, cost_source, cost_error = state_costs(_api_key())

df = laws.copy()
if costs is not None:
    df = df.merge(costs.drop(columns=["NAME", "fips"], errors="ignore"), on="id", how="left")
NAMES = dict(zip(df["id"], df["name"]))
ID_BY_NAME = {v: k for k, v in NAMES.items()}
N = len(df)


def law_display(c, row) -> str:
    v = row[c["key"]]
    out = fmt(c.get("fmt", ""), v, c["key"]) if c["type"] == "num" else str(v)
    extra = " · ".join(str(row[s]) for s in c.get("sub", []) if row.get(s) and row[s] != "None")
    return f"{out} ({extra})" if extra else out


def cost_rank(key, sid):
    s = df.set_index("id")[key]
    if s.isna().all() or pd.isna(s.get(sid)):
        return ""
    r = int(s.rank(ascending=False, method="min")[sid])
    return f"#{r} of {s.notna().sum()}"


# ---------- Header and sidebar ----------
st.title("🧭 Where should I move?")
st.caption(f"Compare 17 state laws and Census cost-of-living data for all 50 states and DC. "
           f"Laws current as of {meta['as_of']}. This is general information, not legal or tax advice.")

with st.sidebar:
    st.header("Your shortlist")
    default = [NAMES[s] for s in ("TX", "CO", "NC")]
    picked = st.multiselect("States to compare (up to 5)", sorted(NAMES.values()), default=default, max_selections=5)
    shortlist = [ID_BY_NAME[n] for n in picked]
    income = st.number_input("Your household income ($/yr)", min_value=0, value=85_000, step=5_000,
                             help="Used to show what typical housing costs would take from your income.")
    st.divider()
    if costs is not None:
        st.success(f"Cost data loaded {cost_source}.")
        if cost_error:
            st.caption(f"Live download failed: {cost_error[:150]}")
    else:
        st.error("Couldn't load Census data, so only the law comparison is available.")
        st.caption(cost_error[:300] if cost_error else "")
    st.caption("Optional: add a free Census API key as `CENSUS_API_KEY` in Streamlit secrets for higher rate limits.")

if costs is not None and shortlist:
    cols = st.columns(len(shortlist))
    for col, sid in zip(cols, shortlist):
        row = df.set_index("id").loc[sid]
        col.metric(NAMES[sid], f"{row['housing_cost_index']:.0f}", help="Housing cost index (100 = typical state)")
        col.caption(f"Rent {fmt('usd', row['gross_rent_mo'])}/mo · Owner {fmt('usd', row['owner_cost_mortgage_mo'])}/mo")

tab_map, tab_cmp, tab_all, tab_cty, tab_about = st.tabs(
    ["🗺️ Map", "⚖️ Compare", "📋 All states", "🏘️ Counties", "ℹ️ Sources"])


# ---------- Map ----------
def metric_options():
    opts = {}
    if costs is not None:
        for k, (label, _, _) in COSTS.items():
            opts[f"Cost · {label}"] = ("cost", k)
    for c in meta["columns"]:
        opts[f"{c['group']} · {c['label']}"] = ("law", c["key"])
    return opts


def outline_shortlist(fig):
    if shortlist:
        fig.add_trace(go.Choropleth(
            locations=shortlist, z=[1] * len(shortlist), locationmode="USA-states",
            colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], showscale=False,
            marker_line_color=HIGHLIGHT, marker_line_width=3, hoverinfo="skip"))
    return fig


with tab_map:
    opts = metric_options()
    choice = st.selectbox("Colour the map by", list(opts), index=0)
    kind, key = opts[choice]
    d = df.copy()
    if kind == "cost":
        label, f, note = COSTS[key]
        d["Value"] = d[key].map(lambda v: fmt(f, v))
        fig = px.choropleth(d, locations="id", locationmode="USA-states", scope="usa", color=key,
                            color_continuous_scale=RAMP, hover_name="name",
                            hover_data={"id": False, key: False, "Value": True}, labels={key: label})
    else:
        c = LAWCOLS[key]
        label, note = c["label"], c["note"]
        d["Value"] = d.apply(lambda r: law_display(c, r), axis=1)
        if c["type"] == "num":
            fig = px.choropleth(d, locations="id", locationmode="USA-states", scope="usa", color=key,
                                color_continuous_scale=RAMP, hover_name="name",
                                hover_data={"id": False, key: False, "Value": True}, labels={key: label})
        else:
            catkey = c.get("catKey", key)
            order = c["order"]
            idx = [round(i * (len(RAMP) - 1) / max(1, len(order) - 1)) for i in range(len(order))]
            cmap = {o: RAMP[i] for o, i in zip(order, idx)}
            fig = px.choropleth(d, locations="id", locationmode="USA-states", scope="usa", color=catkey,
                                category_orders={catkey: order}, color_discrete_map=cmap, hover_name="name",
                                hover_data={"id": False, catkey: False, "Value": True}, labels={catkey: label})
    fig.update_traces(marker_line_color="white", marker_line_width=0.6, selector=dict(type="choropleth"))
    outline_shortlist(fig)
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=520, legend_title_text="",
                      legend=dict(orientation="h", yanchor="top", y=-0.02))
    st.plotly_chart(fig, key="state_map")
    st.caption(f"**{label}.** {note} Your shortlist is outlined in gold.")


# ---------- Compare ----------
with tab_cmp:
    if not shortlist:
        st.info("Pick states in the sidebar to compare them.")
    else:
        idx = df.set_index("id")
        if costs is not None:
            st.subheader("Cost of living")
            rows = {}
            for k, (label, f, _) in COSTS.items():
                rows[label] = [f"{fmt(f, idx.at[s, k])}  ({cost_rank(k, s)})" for s in shortlist]
            if income:
                rows["Typical rent as % of YOUR income"] = [fmt("pct1", 100 * idx.at[s, "gross_rent_mo"] * 12 / income) for s in shortlist]
                rows["Typical mortgage costs as % of YOUR income"] = [fmt("pct1", 100 * idx.at[s, "owner_cost_mortgage_mo"] * 12 / income) for s in shortlist]
            st.dataframe(pd.DataFrame(rows, index=[NAMES[s] for s in shortlist]).T)
            st.caption("Rank: #1 = highest of the 50 states and DC. Rent and owner costs already include utilities.")

            bars = pd.DataFrame({
                "State": [NAMES[s] for s in shortlist for _ in range(3)],
                "Cost": ["Electricity", "Gas", "Water & sewer"] * len(shortlist),
                "$/month": [idx.at[s, k] for s in shortlist for k in ("electricity_mo", "gas_mo", "water_sewer_mo")],
            })
            c1, c2 = st.columns(2)
            c1.plotly_chart(px.bar(bars, x="State", y="$/month", color="Cost", title="Typical monthly utility bills",
                                   color_discrete_sequence=RAMP[2:]), key="util")
            housing = pd.DataFrame({
                "State": [NAMES[s] for s in shortlist for _ in range(2)],
                "Cost": ["Rent incl. utilities", "Owner costs with mortgage"] * len(shortlist),
                "$/month": [idx.at[s, k] for s in shortlist for k in ("gross_rent_mo", "owner_cost_mortgage_mo")],
            })
            c2.plotly_chart(px.bar(housing, x="State", y="$/month", color="Cost", barmode="group",
                                   title="Typical monthly housing costs", color_discrete_sequence=[RAMP[2], RAMP[5]]),
                            key="housing")

        for g in GROUPS[1:]:
            st.subheader(g)
            rows = {c["label"]: [law_display(c, idx.loc[s]) for s in shortlist] for c in meta["columns"] if c["group"] == g}
            st.dataframe(pd.DataFrame(rows, index=[NAMES[s] for s in shortlist]).T)


# ---------- All states ----------
with tab_all:
    groups = st.multiselect("Show", GROUPS, default=["Cost of living", "Taxes"] if costs is not None else ["Taxes"])
    q = st.text_input("Find a state", "")
    show = ["name"]
    cfg = {"name": st.column_config.TextColumn("State")}
    num_fmt = {"usd": "$%d", "usd2": "$%.2f", "pct": "%.2f%%", "pct1": "%.1f%%", "idx": "%d", "x": "%.1f×",
               "days_res": "%d days", "days_wait": "%d days"}
    if "Cost of living" in groups and costs is not None:
        for k, (label, f, _) in COSTS.items():
            show.append(k)
            cfg[k] = st.column_config.NumberColumn(label, format=num_fmt[f])
    for c in meta["columns"]:
        if c["group"] in groups:
            show.append(c["key"])
            cfg[c["key"]] = (st.column_config.NumberColumn(c["label"], format=num_fmt[c["fmt"]])
                             if c["type"] == "num" else st.column_config.TextColumn(c["label"]))
    table = df[show]
    if q:
        table = table[table["name"].str.contains(q, case=False, regex=False)]
    st.dataframe(table, column_config=cfg, hide_index=True, height=620)
    st.caption("Click a column heading to sort. Use the menu on the table to download it as CSV.")


# ---------- Counties ----------
with tab_cty:
    if costs is None or acs_year is None:
        st.info("County maps need the Census API, which couldn't be reached.")
    else:
        c1, c2 = st.columns(2)
        state_names = sorted(NAMES[s] for s in NAMES if s != "DC")
        start = picked[0] if picked and picked[0] in state_names else state_names[0]
        st_name = c1.selectbox("State", state_names, index=state_names.index(start))
        metric = c2.selectbox("Metric", list(COSTS), format_func=lambda k: COSTS[k][0], key="cty_metric")
        sid = ID_BY_NAME[st_name]
        try:
            cty = county_costs(census.ABBR_FIPS[sid], acs_year, _api_key())
            label, f, note = COSTS[metric]
            cty["Value"] = cty[metric].map(lambda v: fmt(f, v))
            cty["County"] = cty["NAME"].str.replace(f", {st_name}", "", regex=False)
            fig = px.choropleth(cty, geojson=county_shapes(), locations="fips", color=metric,
                                color_continuous_scale=RAMP, hover_name="County",
                                hover_data={"fips": False, metric: False, "Value": True}, labels={metric: label})
            fig.update_geos(fitbounds="locations", visible=False)
            fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=520)
            st.plotly_chart(fig, key="cty_map")
            st.caption(f"**{label}** by county, ACS {acs_year - 4}–{acs_year}. {note} "
                       "The housing cost index here is relative to the median county in this state.")
            st.dataframe(cty.sort_values(metric, ascending=False)[["County", metric, "population"]],
                         column_config={metric: st.column_config.NumberColumn(label, format=num_fmt[f]),
                                        "population": st.column_config.NumberColumn("Population", format="%d")},
                         hide_index=True)
        except Exception as e:
            st.error(f"Couldn't load county data for {st_name}: {e}")


# ---------- Sources ----------
with tab_about:
    st.subheader("Cost-of-living data")
    st.markdown(
        f"U.S. Census Bureau, American Community Survey 5-year estimates"
        f"{f' ({acs_year - 4}–{acs_year})' if acs_year else ''}, via the "
        "[Census Data API](https://www.census.gov/data/developers/data-sets/acs-5year.html). "
        "Medians are for all households in each state, in final-year dollars.\n\n"
        "- **Utility medians are estimates.** The ACS publishes utility costs only as dollar brackets, so the app "
        "interpolates within the bracket that holds the middle household.\n"
        "- **Don't add utilities on top of rent or owner costs.** Both already include them.\n"
        "- **5-year data** averages five years of surveys, so it can lag fast-moving markets. "
        "Check current listings (Zillow, Redfin) and utility rates (EIA) before deciding.")
    st.subheader("Law data")
    for c in meta["columns"]:
        s = SOURCES[c["src"]]
        st.markdown(f"- **{c['label']}:** [{s['name']}]({s['url']}) — {c['note']}")
    st.caption("Laws change often, and many vary by city or county (minimum wage, local taxes, rent rules). "
               "Divorce and custody outcomes depend on the facts; talk to a lawyer licensed in the state.")
