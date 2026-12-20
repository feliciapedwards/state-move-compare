"""Offline tests for census.py using a fake Census API."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import census  # noqa: E402

GROUPS = {
    "B25132": ["Estimate!!Total:", "Estimate!!Total:!!Charged for electricity:",
               "Estimate!!Total:!!Charged for electricity:!!Less than $50",
               "Estimate!!Total:!!Charged for electricity:!!$50 to $99",
               "Estimate!!Total:!!Charged for electricity:!!$100 to $149",
               "Estimate!!Total:!!Charged for electricity:!!$150 to $199",
               "Estimate!!Total:!!Charged for electricity:!!$200 to $249",
               "Estimate!!Total:!!Charged for electricity:!!$250 or more",
               "Estimate!!Total:!!Electricity included in rent"],
    "B25133": ["Estimate!!Total:", "Estimate!!Total:!!Charged:!!Less than $25", "Estimate!!Total:!!Charged:!!$25 to $49",
               "Estimate!!Total:!!Charged:!!$50 to $74", "Estimate!!Total:!!Charged:!!$75 to $99",
               "Estimate!!Total:!!Charged:!!$100 to $149", "Estimate!!Total:!!Charged:!!$150 or more"],
    "B25134": ["Estimate!!Total:", "Estimate!!Total:!!Charged:!!Less than $125", "Estimate!!Total:!!Charged:!!$125 to $249",
               "Estimate!!Total:!!Charged:!!$250 to $499", "Estimate!!Total:!!Charged:!!$500 to $749",
               "Estimate!!Total:!!Charged:!!$750 to $999", "Estimate!!Total:!!Charged:!!$1,000 or more"],
}
GEOS = [("48", None), ("08", None), ("37", None)]


class Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code, self.ok, self.text = data, code, code == 200, str(data)[:100]

    def json(self):
        return self._d

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)


class FakeAPI:
    def __init__(self):
        self.rng = np.random.default_rng(0)

    def get(self, url, params=None, timeout=None):
        if "/variables/" in url:
            return Resp({}, 200 if "/2024/" in url else 404)
        if "/groups/" in url:
            t = url.rsplit("/", 1)[-1][:-5]
            concept = "Water and Sewer Costs in the Past 12 Months" if t == "B25134" else "Electricity"
            return Resp({"variables": {f"{t}_{i + 1:03d}E": {"label": l, "concept": concept}
                                       for i, l in enumerate(GROUPS[t])}})
        vs = params["get"].split(",")[1:]
        county = params["for"].startswith("county")
        header = ["NAME"] + vs + (["state", "county"] if county else ["state"])
        rows = [header]
        geos = [("48", "453"), ("48", "201")] if county else GEOS
        for s, c in geos:
            vals = [str(int(self.rng.integers(100, 90000))) for _ in vs]
            if "B25064_001E" in vs and s == "37":
                vals[vs.index("B25064_001E")] = "-666666666"
            rows.append([f"Place {s}{c or ''}"] + vals + ([s, c] if county else [s]))
        return Resp(rows)


def test_parse_bin():
    assert census.parse_bin("x!!$50 to $99") == (50, 100)
    assert census.parse_bin("x!!Less than $50") == (0, 50)
    assert census.parse_bin("x!!$1,000 or more") == (1000, None)
    assert census.parse_bin("x!!Charged:") is None


def test_binned_median():
    assert census.binned_median([0, 10, 10, 0], [(0, 50), (50, 100), (100, 150), (150, None)]) == pytest.approx(100)
    assert census.binned_median([0, 0, 1], [(0, 50), (50, 100), (100, None)]) == 100
    assert np.isnan(census.binned_median([0, 0], [(0, 50), (50, None)]))


def test_load_states():
    df, year = census.load_costs("state", session=FakeAPI())
    assert year == 2024
    assert list(df["id"]) == ["TX", "CO", "NC"]
    assert df["gross_rent_mo"].isna().sum() == 1  # sentinel converted to NaN
    assert df["water_sewer_mo"].max() < 1000 / 12 + 1  # yearly table converted to monthly
    for col in ["utilities_mo", "price_to_income", "mortgage_pct_income", "housing_cost_index"]:
        assert col in df


def test_load_counties():
    df, _ = census.load_costs("county", state_fips="48", year=2024, session=FakeAPI())
    assert list(df["fips"]) == ["48453", "48201"]
    assert "id" not in df


class KeylessAPI(FakeAPI):
    def get(self, url, params=None, timeout=None):
        if params and "get" in params:
            r = Resp(None)
            r.text = "<html><head><title>Missing Key</title></head></html>"
            r.json = lambda: (_ for _ in ()).throw(ValueError("not json"))
            return r
        return super().get(url, params, timeout)


def test_missing_key_is_reported_clearly():
    with pytest.raises(census.MissingKeyError, match="requires a free API key"):
        census.load_costs("state", year=2024, session=KeylessAPI())
