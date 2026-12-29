# Healthcare Intelligence

**[Open the live site](https://healthcare-intelligence-production.up.railway.app)**

Two counties can sit side by side and have very different health. In Georgia, CDC estimates that 16.2% of adults in
Clayton County have diagnosed diabetes. Next door in Fayette it's 12.6%. Adjust for age and the gap gets wider: 16.1%
against 10.0%.

Numbers like that are public, but they're spread across big government files. This site puts them on a label you
already know how to read. Pick two counties and compare them, then look up hospital ratings, Medicare spending and
clinical trials. Every chart tells you where its numbers came from.

![Health Facts labels for Clayton and Fayette counties, drawn like nutrition labels](docs/screenshots/web/clayton-fayette-labels.png)

| Screen | What you can find out |
|---|---|
| Overview | How your state compares with the country |
| Public health | Which counties have the highest rates, and how sure CDC is |
| Hospitals & Medicare | How Medicare rates each hospital, and what it spends per person |
| Clinical trials | Which studies match a condition, place and phase |
| Data science lab | Which measures move together, and whether some can predict another |
| Sources | Where the numbers came from, and what's missing |

## Run it

You'll need Python 3.12 or newer and Node.js 24 (22.13 or later in version 22 also works). You don't need any API keys.

These commands are for Windows. On a Mac or Linux, use `python3` instead of `py`, and `.venv/bin/python` instead of
`.venv\Scripts\python.exe`.

**1. Set up Python and get the data.** It downloads about 450,000 rows, so give it 5 to 8 minutes.

```bash
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m scripts.init_db
.venv\Scripts\python.exe -m scripts.ingest
```

**2. Start the API** and leave it running.

```bash
.venv\Scripts\python.exe scripts\run_api.py
```

**3. Start the web app** in a second terminal, then open http://localhost:3000.

```bash
cd web
npm ci
npm run build
npm start
```

If you're changing the code, use `npm run dev` instead of the last two commands. The API docs are at
http://127.0.0.1:8000/api/docs.

There's also an older version built with Streamlit. It's the only one with a screen for asking questions about the data:

```bash
.venv\Scripts\python.exe scripts\run_app.py
```

You don't have to set anything up in `.env`. If you want to change something, copy `.env.example` and edit it:

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Written answers on the question screen. The guided questions work without it. |
| `SOCRATA_APP_TOKEN` | Higher rate limits from data.cdc.gov. |
| `DATABASE_URL` | Another SQLAlchemy database. The default is SQLite in `data/hci.sqlite`. |
| `HCI_READ_ONLY` | Set to `true` on a public copy. Turns off refreshing, new trial searches and the question screen's API. |
| `HCI_ENABLE_MIMIC`, `MIMIC_DATA_DIR` | Adapter for MIMIC-IV files you already have credentialed access to. Off by default. |

## Put it online

The [`Dockerfile`](Dockerfile) puts both servers in one container, downloads fresh data and makes the site read-only.
The live site runs on Railway, but any host that builds a Dockerfile from GitHub should work. Give it at least 1 GB of
memory.

To update the data, redeploy. Expect a few seconds of errors while Railway switches to the new version.

## How the Lab scores a prediction

![The Lab's Prediction tab](docs/screenshots/web/desktop/09_lab_prediction.png)

The first version of the Lab split the data once and showed one score. For uninsured adults across the country, that
score (R²) was 0.17. Over 200 different splits, the typical score is 0.53. That one split was just a bad draw, and
showing it alone was misleading.

So the Lab now does four things ([`services/analysis.py`](services/analysis.py)):

1. **It tries many splits.** Ridge regression gets 200. Random forest gets 20, because each one takes about 20 times
   longer. You see the typical score and the range that covers the middle 95%.
2. **It hides whole states.** Neighboring counties look alike, so a random split gives the model hints. National models
   are tested on states they've never seen. You can't do that inside one state, so the results warn you that the score
   may run high.
3. **It compares every score with a simple guess.** The guess is the average of the training data. If guessing did as
   well on some splits, the Lab tells you how many. Checking whether R² is below zero isn't enough, because with whole
   states hidden, the guess scores below zero too.
4. **It tells you when a good score is partly built in.** CDC models all its county rates from the same survey and
   Census data. CMS builds star ratings from quality scores. The two Medicare payment measures count the same spending
   ([`services/lab.py`](services/lab.py)).

These results are from data downloaded in December 2026, using age-adjusted rates. "Suggested" means the six measures
the Lab picks for you:

| Predicting | From | Model | Typical R² | Middle 95% of splits | Guessing did as well |
|---|---|---|---|---|---|
| Uninsured adults, U.S. counties | Suggested | Ridge | 0.53 | 0.11 to 0.70 | 1 of 200 |
| Uninsured adults, U.S. counties | Suggested | Random forest | 0.57 | -0.21 to 0.73 | 0 of 20 |
| Medicare Advantage share | Diabetes, obesity, inactivity, high blood pressure, smoking | Ridge | -0.01 | -0.63 to 0.20 | 64 of 200 |
| Medicare payment per person | Its standardized version | Ridge | 0.80 | 0.57 to 0.91 | 0 of 200, but circular |

These show patterns. None of them proves that one thing causes another.

## Where the data comes from

| Source | Dataset | ID | Used for |
|---|---|---|---|
| CDC | PLACES County Data, 2025 release | `swc5-untb` | 40 modeled county rates |
| CDC | PLACES Data Dictionary | `m35w-spkz` | Measure definitions |
| CDC | U.S. Chronic Disease Indicators | `hksd-2xuw` | State trends, 2019 to 2023 |
| CMS | Hospital General Information | `xubh-q36u` | Hospitals and star ratings |
| CMS | Complications and Deaths | `ynj2-r877` | Mortality and safety measures |
| CMS | Unplanned Hospital Visits | `632h-zaca` | Readmissions |
| CMS | Medicare Spending Per Beneficiary | `rrqw-56er` | Hospital spending ratio |
| CMS | Timely and Effective Care (OP-18b only) | `yv7e-xc69` | Emergency wait times |
| CMS | Medicare Geographic Variation, 2014 to 2024 | `6219697b-…` | State and county spending |
| CMS | Medicare Inpatient Hospitals by Provider, 2024 | `ee6fb1a5-…` | Discharges and payments |
| ClinicalTrials.gov | API v2 | | Live searches, cached for 24 hours |
| Census | TIGERweb | | County boundaries |

Counties are matched by FIPS code and year, and hospitals by their CMS number. Nothing is matched by name.

## How the code is organized

```
web/        Next.js 16, React 19, TypeScript, Tailwind 4. Design rules are in DESIGN.md.
api/        FastAPI. Responses with figures carry their data sources.
services/   Download, validation, statistics, exports and answers to questions.
data/       Database schema and queries. Downloads go in raw/, clean/ and reference/.
pages/      The older Streamlit screens. app/ holds their shared pieces and the settings loader.
scripts/    Set up, download, run, and take screenshots.
tests/      Python tests. Web tests sit next to the code they cover.
```

Your browser only talks to Next.js, which passes `/api/*` requests to FastAPI. That keeps any keys on the server. New
downloads are checked before they replace the old data, and if a source is down, the app keeps the last good copy and
says so.

## Tests

You can run these offline.

```bash
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m ruff check .
cd web
npm test
npm run lint
npm run typecheck
```

`scripts\capture_web_screenshots.py` opens every screen at four sizes. It fails if one shows an error or scrolls
sideways.

## What to watch out for

**The data**

- CDC's county rates are estimates from a model, not counts. CDC says not to compare them from year to year, so the
  state trends use a different dataset.
- Some states are missing. Kentucky and Pennsylvania have no estimates for most measures, and the screens say so.
- The home page and Overview show the actual share of adults. Public health opens on age-adjusted rates, which are
  fairer for comparing places. That's why the numbers differ.
- There's no breakdown by race, age or sex.
- Medicare spending covers Original Medicare only, not Medicare Advantage. It doesn't account for how sick patients are.
- Some hospitals are listed as having no emergency department but still report emergency wait times. If either one says
  there is an emergency department, the app counts it.
- The current CMS files don't say how each hospital's death and readmission rates compare with the country, so the app
  doesn't either.

**The Lab**

- The range shows how much the score moves between splits. It isn't a confidence interval, and with only 20 splits the
  random forest's range is rough.
- The correlation p-values treat every county as independent. They aren't, so the results look more certain than they are.
- Big models are slow. The largest takes about 7 seconds on a two-core laptop, and four at once took 29.6 seconds. The
  web app gives up at 30, so only two run at a time and everyone else is asked to try again in a minute.

**The app**

- There are no accounts and no limit per visitor. Set `HCI_READ_ONLY` to `true` before you put it on a public address.
  On your own computer, nobody else can connect to it.
- On a two-core laptop, 25 visitors at once waited under a second for the home page. With 50, it was about 6 seconds.
- It has only been tested with SQLite.
- The question screen tries to block personal details, but it can miss some. Never paste patient information into it.

Everything here is public, grouped data. There are no patient records, and none of it is medical advice.

## License

[MIT](LICENSE)
