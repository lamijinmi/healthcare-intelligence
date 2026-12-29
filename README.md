# Healthcare Intelligence

**[Open the live site](https://healthcare-intelligence-production.up.railway.app)**

Compare any two U.S. counties on diabetes, smoking, insurance and more, then look into hospital ratings, Medicare
spending and clinical trials. The data comes from CDC, CMS and ClinicalTrials.gov, and each chart names its dataset and
when the agency last updated it. If a source is down, the app keeps the last good copy and says so.

![Two Georgia counties side by side, each drawn like a nutrition label](docs/screenshots/web/desktop/01_landing.png)

| Screen | What it answers |
|---|---|
| Overview | How does one state compare with the country? |
| Public health | Which counties have the highest rates, and how certain are those estimates? |
| Hospitals & Medicare | How does Medicare rate each hospital, and what does it spend per person? |
| Clinical trials | Which registered studies match a condition, place and phase? |
| Data science lab | Which measures move together, and can one be predicted from the others? |
| Sources | Where did the numbers come from, and what is missing? |

## Run it

You need Python 3.12 or newer and Node.js 24, or 22.13 and later in version 22. No API keys. These commands are for
Windows. On macOS or Linux, use `python3` instead of `py`, and `.venv/bin/python` instead of
`.venv\Scripts\python.exe`.

**1. Set up Python and download the data.** The download is about 450,000 rows and takes 5 to 8 minutes.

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

For development, `npm run dev` replaces the last two commands. API docs are at http://127.0.0.1:8000/api/docs.

There is also an older Streamlit version, which is the only place the AI assistant has a screen:

```bash
.venv\Scripts\python.exe scripts\run_app.py
```

Everything in `.env` is optional. Copy `.env.example` if you want to change something:

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Written answers from the assistant. Its guided analyses work without a key. |
| `SOCRATA_APP_TOKEN` | Higher rate limits from data.cdc.gov. |
| `DATABASE_URL` | Another SQLAlchemy database. The default is SQLite in `data/hci.sqlite`. |
| `HCI_READ_ONLY` | Set to `true` on a public copy. Turns off refreshing, new trial searches and the assistant. |
| `HCI_ENABLE_MIMIC`, `MIMIC_DATA_DIR` | Adapter for MIMIC-IV files you already have credentialed access to. Off by default. |

## Put it online

The [`Dockerfile`](Dockerfile) builds one container with both servers, downloads fresh data and turns on read-only mode.
It has been built on Railway, and any host that builds a Dockerfile from GitHub should work. Give it at least 1 GB of
memory, and redeploy to update the data. On Railway, `railway.json` keeps the old version up until the new one answers.

## How the Lab scores a prediction

![The Lab's Prediction tab](docs/screenshots/web/desktop/09_lab_prediction.png)

The first version trained on one split and showed one R². For uninsured adults nationwide that number was 0.17. Across
200 splits the typical score is 0.53, so the single split was misleading. The Lab now works like this
([`services/analysis.py`](services/analysis.py)):

1. **Many splits.** Ridge regression is scored on 200 splits and random forest on 20, because a forest takes about 20
   times longer to fit. The screen shows the median and the range that holds the middle 95% of splits.
2. **Whole states held back.** Neighboring counties resemble each other, so a random split leaks information. National
   models hide entire states. Within one state that isn't possible, and the results warn that the score can run high.
3. **A baseline on the same split.** Each model is compared with guessing the training average. The warning counts the
   splits where guessing did as well or better. It doesn't use "R² is below zero", because when whole states are hidden
   guessing the average scores below zero too.
4. **Built-in overlap is called out.** CDC models all county rates from the same survey and Census data, CMS builds star
   ratings from quality scores, and the two Medicare payment measures count the same spending. The results say so when
   a prediction uses one of those overlaps ([`services/lab.py`](services/lab.py)).

Results from the copy downloaded in December 2026, with age-adjusted rates. "Suggested" means the six other measures the
Lab picks by default:

| Predicting | From | Model | Typical R² | Middle 95% of splits | Guessing did as well |
|---|---|---|---|---|---|
| Uninsured adults, U.S. counties | Suggested | Ridge | 0.53 | 0.11 to 0.70 | 1 of 200 |
| Uninsured adults, U.S. counties | Suggested | Random forest | 0.57 | -0.21 to 0.73 | 0 of 20 |
| Medicare Advantage share | Diabetes, obesity, inactivity, high blood pressure, smoking | Ridge | -0.01 | -0.63 to 0.20 | 64 of 200 |
| Medicare payment per person | Its standardized version | Ridge | 0.80 | 0.57 to 0.91 | 0 of 200, but circular |

These are exploratory. None of them shows that one measure causes another.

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

Datasets are joined on county FIPS codes with matching years, or on CMS hospital numbers. Names are never used to join.

## How it fits together

```
web/        Next.js 16, React 19, TypeScript, Tailwind 4. Design rules are in DESIGN.md.
api/        FastAPI. Responses with figures carry their data sources.
services/   Download, validation, statistics, exports and the assistant.
data/       Database schema and queries. Downloads go in raw/, clean/ and reference/.
pages/      The older Streamlit screens. app/ holds their shared pieces and the settings loader.
scripts/    Set up, download, run, and take screenshots.
tests/      Python tests. Web tests sit next to the code they cover.
```

The browser only talks to Next.js, which passes `/api/*` on to FastAPI, so keys stay on the server. A download is
validated before it replaces anything, and each run is logged with its row counts, dropped rows and errors.

## Tests

The tests never touch the network.

```bash
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m ruff check .
cd web
npm test
npm run lint
npm run typecheck
```

`scripts\capture_web_screenshots.py` opens each screen at four sizes and fails if one shows an error or scrolls sideways.

## Known limitations

**The data**

- PLACES county rates are modeled, not counted, and CDC says not to compare them across years. State trends use a
  different dataset.
- CDC published no estimates for some states, such as Kentucky and Pennsylvania for most measures. The screens name them.
- The landing page and Overview show the actual share of adults. Public health opens on age-adjusted rates, which are
  fairer for comparing places, so its figures differ.
- Nothing is broken down by race, age or sex.
- Medicare spending covers Original Medicare only, not Medicare Advantage. It isn't adjusted for how sick patients are.
- CMS lists some hospitals as having no emergency department while they report emergency wait times. The app counts a
  hospital if either says it has one.
- The current CMS files don't say how each hospital's death and readmission rates compare with the country, so the app
  doesn't either.

**The Lab**

- The range describes how much the score moves between splits. It isn't a confidence interval, and with 20 splits the
  forest's range is rough.
- Correlation p-values treat counties as independent. They aren't, so the p-values look more certain than they should.
- Models are fitted inside the request. On a two-core laptop the largest one, a forest on 30 measures, takes about 7
  seconds. Four at once took 29.6 seconds, and the web app gives up at 30, so only two run at a time and
  anyone else is asked to try again in a minute.

**The app**

- There are no accounts and no limit per visitor. Turn on `HCI_READ_ONLY` before you put it on a public address. When
  you run it yourself, both servers accept connections from your computer only.
- On a two-core laptop, 25 visitors at once waited under a second for the landing page and 50 waited about 6 seconds.
- Only SQLite has been tested.
- The assistant tries to block questions that contain personal identifiers, but it can miss some. Never paste patient
  information into it.

The app holds public, aggregated data only, with no patient records. It isn't medical advice.

## License

[MIT](LICENSE)
