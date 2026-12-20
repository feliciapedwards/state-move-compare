"""Download cost-of-living data from the U.S. Census Bureau's American Community Survey (ACS).

Works for states (all at once) or for the counties inside one state. Utility costs are
published by the ACS only as dollar brackets, so their medians are estimated by linear
interpolation inside the bracket that holds the middle household.

The Census API requires a free key: https://api.census.gov/data/key_signup.html
"""
from __future__ import annotations

import re
from datetime import date

import numpy as np
import pandas as pd
import requests

BASE = "https://api.census.gov/data"
DATASET = "acs/acs5"  # 5-year ACS covers every county; values are in final-year dollars

STATE_ABBR = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE", "11": "DC",
    "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT",
    "31": "NE", "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT",
    "50": "VT", "51": "VA", "53": "WA", "54": "WV", "55": "WI", "56": "WY",
}
ABBR_FIPS = {v: k for k, v in STATE_ABBR.items()}

# Census variable -> column name. These tables publish a median directly.
MEDIANS = {
    "B25088_002E": "owner_cost_mortgage_mo",   # median selected monthly owner costs, units with a mortgage
    "B25064_001E": "gross_rent_mo",            # median gross rent (rent + utilities)
    "B25077_001E": "home_value",               # median value, owner-occupied units
    "B25103_001E": "property_tax_yr",          # median real estate taxes paid
    "B19013_001E": "household_income_yr",      # median household income
    "B25071_001E": "rent_pct_income",          # median gross rent as % of household income
    "B01003_001E": "population",
}
# Utility tables published as dollar brackets.
UTILITIES = {"electricity_mo": "B25132", "gas_mo": "B25133", "water_sewer_mo": "B25134"}


KEY_SIGNUP = "https://api.census.gov/data/key_signup.html"


class CensusError(RuntimeError):
    pass


class MissingKeyError(CensusError):
    """The Census API refused the request because no (valid) API key was sent."""


def _json(r):
    """Parse a Census API response, turning its HTML error pages into clear errors."""
    try:
        return r.json()
    except ValueError:
        text = r.text or ""
        if "Missing Key" in text:
            raise MissingKeyError(f"The Census API requires a free API key. Get one at {KEY_SIGNUP}.") from None
        if "Invalid Key" in text:
            raise MissingKeyError(f"The Census API rejected the API key. Check it, or request a new one at {KEY_SIGNUP}. "
                                  "New keys must be activated from the email link first.") from None
        raise CensusError(f"The Census API returned something other than data: {text[:200]}") from None


def _params(extra: dict, api_key: str | None) -> dict:
    p = dict(extra)
    if api_key:
        p["key"] = api_key
    return p


def latest_year(dataset: str = DATASET, session=requests) -> int:
    """Newest year the API serves for this dataset."""
    for y in range(date.today().year, 2014, -1):
        try:
            r = session.get(f"{BASE}/{y}/{dataset}/variables/B19013_001E.json", timeout=30)
            if r.ok:
                return y
        except requests.RequestException:
            continue
    raise CensusError("Could not reach api.census.gov")


def census_get(variables, year: int, geo: str = "state", state_fips: str | None = None,
               dataset: str = DATASET, api_key: str | None = None, session=requests) -> pd.DataFrame:
    """Fetch variables for every state, or every county in one state (geo='county', state_fips='48')."""
    variables = list(dict.fromkeys(variables))
    geo_params = {"for": f"{geo}:*"}
    if geo == "county" and state_fips:
        geo_params["in"] = f"state:{state_fips}"
    frames = []
    for i in range(0, len(variables), 45):  # API limit is 50 variables per call
        chunk = variables[i:i + 45]
        r = session.get(f"{BASE}/{year}/{dataset}",
                        params=_params({"get": ",".join(["NAME"] + chunk), **geo_params}, api_key), timeout=180)
        if r.status_code != 200:
            raise CensusError(f"Census API error {r.status_code}: {r.text[:300]}")
        rows = _json(r)
        frames.append(pd.DataFrame(rows[1:], columns=rows[0]))
    df = frames[0]
    keys = [c for c in df.columns if c in ("NAME", "state", "county")]
    for f in frames[1:]:
        df = df.merge(f, on=keys)
    for v in variables:
        df[v] = pd.to_numeric(df[v], errors="coerce")
        df.loc[df[v] < -1e5, v] = np.nan  # e.g. -666666666 = not available
    df["fips"] = df["state"] + (df["county"] if "county" in df else "")
    return df


def group_meta(table: str, year: int, dataset: str = DATASET, session=requests):
    """Variable labels and table concept for one ACS table, read from the API."""
    r = session.get(f"{BASE}/{year}/{dataset}/groups/{table}.json", timeout=60)
    r.raise_for_status()
    meta = _json(r)["variables"]
    est = {k: v for k, v in meta.items() if k.startswith(table + "_") and k.endswith("E")}
    concept = (next(iter(est.values())).get("concept") or "") if est else ""
    return {k: v["label"] for k, v in est.items()}, concept


_MONEY = r"\$([\d,]+)"


def parse_bin(label: str):
    """'...!!$50 to $99' -> (50, 100); 'Less than $50' -> (0, 50); '$250 or more' -> (250, None)."""
    last = label.split("!!")[-1]
    nums = [float(x.replace(",", "")) for x in re.findall(_MONEY, last)]
    low = last.lower()
    if not nums:
        return None
    if "less than" in low:
        return (0.0, nums[0])
    if "or more" in low or "and over" in low or "or above" in low:
        return (nums[0], None)
    if " to " in low and len(nums) == 2:
        return (nums[0], nums[1] + 1)
    return None


def binned_median(counts, bins):
    """Median by linear interpolation inside the bracket holding the middle household."""
    counts = np.nan_to_num(np.asarray(counts, float))
    total = counts.sum()
    if total <= 0:
        return np.nan
    half, cum = total / 2, 0.0
    for c, (lo, hi) in zip(counts, bins):
        if cum + c >= half:
            if hi is None:  # open-ended top bracket: report its lower bound
                return lo
            return lo + (half - cum) / c * (hi - lo) if c > 0 else lo
        cum += c
    return np.nan


def utility_median(table: str, year: int, geo="state", state_fips=None, api_key=None, session=requests):
    """Median monthly cost for one utility table, indexed by FIPS."""
    labels, concept = group_meta(table, year, session=session)
    bins = {v: parse_bin(l) for v, l in labels.items()}
    bins = {v: b for v, b in bins.items() if b is not None}
    if not bins:
        raise CensusError(f"No cost brackets found in {table}")
    order = sorted(bins, key=lambda v: bins[v][0])
    tops = [b[0] for b in bins.values() if b[1] is None]
    is_annual = ("12 MONTHS" in concept.upper()) or bool(tops and max(tops) >= 500)
    raw = census_get(order, year, geo, state_fips, api_key=api_key, session=session)
    med = raw[order].apply(lambda row: binned_median(row.values, [bins[v] for v in order]), axis=1)
    med = pd.Series(med.values, index=raw["fips"])
    return med / 12 if is_annual else med


def load_costs(geo: str = "state", state_fips: str | None = None, year: int | None = None,
               api_key: str | None = None, session=requests):
    """All cost-of-living metrics for states, or for the counties of one state. Returns (df, year)."""
    year = year or latest_year(session=session)
    df = census_get(list(MEDIANS), year, geo, state_fips, api_key=api_key, session=session).rename(columns=MEDIANS)
    df = df[["fips", "NAME"] + list(MEDIANS.values())].set_index("fips")
    for col, table in UTILITIES.items():
        df[col] = utility_median(table, year, geo, state_fips, api_key, session)
    return add_derived(df.reset_index()), year


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["utilities_mo"] = df[["electricity_mo", "gas_mo", "water_sewer_mo"]].sum(axis=1, min_count=1)
    df["price_to_income"] = df["home_value"] / df["household_income_yr"]
    df["mortgage_pct_income"] = 100 * df["owner_cost_mortgage_mo"] * 12 / df["household_income_yr"]
    # Housing cost index: 100 = median of the areas loaded; averages renter and owner costs.
    rent_rel = df["gross_rent_mo"] / df["gross_rent_mo"].median()
    own_rel = df["owner_cost_mortgage_mo"] / df["owner_cost_mortgage_mo"].median()
    df["housing_cost_index"] = 100 * pd.concat([rent_rel, own_rel], axis=1).mean(axis=1)
    if df["fips"].str.len().eq(2).all():
        df["id"] = df["fips"].map(STATE_ABBR)
    return df
