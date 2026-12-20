# Where should I move?

A Streamlit app for comparing U.S. states before a move. It puts two things side by side:

- **Cost of living from the U.S. Census Bureau.** The app pulls American Community Survey (ACS) 5-year data live from the Census API: electricity, gas, and water/sewer bills, rent, owner costs with a mortgage, home values, property taxes, income, affordability ratios, and a housing cost index. It covers every state, with county-level maps inside any state.
- **17 state laws**, current as of November 29, 2026:
  - **Taxes:** income, sales, property, estate/inheritance, Social Security
  - **Work:** minimum wage, paid family leave, right-to-work
  - **Housing:** rent control
  - **Personal:** marijuana, abortion, permitless carry
  - **Family:** divorce grounds, marital property, divorce residency and waiting periods, custody presumptions

## Pages

**State laws at a glance** (opens first)
- Summary figures, plus a tile map of all 50 states and DC that you can color by any of the 17 laws
- Shortlist comparison, grouped by Taxes, Work, Housing, Personal and Family
- Full table of every law for every state, sortable, searchable and downloadable as CSV

**Cost of living and laws**

| Tab | What it does |
|---|---|
| Map | Color the U.S. by any cost metric or law. States on your shortlist are outlined in gold. |
| Compare | Your shortlist side by side, with national ranks, utility and housing cost charts, and housing costs as a share of *your* income |
| All states | Sortable and searchable table, filtered by topic |
| Counties | County-level cost map and table for any state |
| Sources | Where every number comes from, plus caveats |

Pick your shortlist in the sidebar on either page. It carries over when you switch pages.

## Run it locally

```bash
git clone <this repo>
cd state-move-compare
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

The first load takes about 30 to 60 seconds while it downloads Census data. After that it's cached for 24 hours.

### Census API key (required)

The Census API now requires a free key. Without one it returns a "Missing Key" page instead of data, and the app shows only the law comparison.

1. Request a key at https://api.census.gov/data/key_signup.html, then click the activation link in the email.
2. Create `.streamlit/secrets.toml` in the project folder with this line:
   ```toml
   CENSUS_API_KEY = "paste-your-key-here"
   ```
   You can also set a `CENSUS_API_KEY` environment variable instead. `secrets.toml` is in `.gitignore`, so the key won't be committed.
3. Restart the app.

## Deploy free on Streamlit Community Cloud

1. Go to https://share.streamlit.io and sign in with GitHub.
2. Click **Create app**, pick this repo, and set the main file to `app.py`.
3. Under **Advanced settings → Secrets**, add `CENSUS_API_KEY = "your-key"`.

## Project layout

```
app.py                       Entry point and page navigation
views/laws.py                State laws at a glance page
views/explorer.py            Cost of living and laws page
lawdata.py                   Shared law data loading, formatting and color scales
census.py                    Census API client and cost calculations
data/state_laws.csv          The 17 laws for 50 states + DC
data/law_columns.json        Labels, categories, notes and sources for each law
scripts/refresh_census.py    Optional: save an offline snapshot of state cost data
tests/test_census.py         Offline tests (pytest)
```

If the Census API can't be reached, the app falls back to `data/census_state_snapshot.csv` when that file exists. Create the snapshot with `python scripts/refresh_census.py`.

## Updating the laws

Edit `data/state_laws.csv`. Each row is a state, and the column keys are described in `data/law_columns.json`. For a categorical law, a new value must also be added to that column's `order` list, or the map won't know how to color it.

## Caveats

- This is general information, not legal or tax advice. Laws change often, and many vary by city or county.
- **Utility medians are estimates.** The ACS publishes utility costs only as dollar brackets, so the app interpolates within the bracket that holds the middle household.
- **Don't double count.** Rent and owner costs already include utilities.
- **ACS 5-year data can lag fast-moving housing markets.** Check current listings and utility rates before deciding.

## Data sources

Census: [ACS 5-year estimates via the Census Data API](https://www.census.gov/data/developers/data-sets/acs-5year.html). Laws: Tax Foundation, Ballotpedia, AARP, Mercer, National Apartment Association, Pew Research Center, KFF, USCCA, FindLaw, Hello Divorce, LegalZoom, and the ABA Family Law Quarterly. `data/law_columns.json` has the link for each law.
