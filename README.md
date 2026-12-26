# The Long Book

A 13F only shows the long side of a fund's book: what it owns, never what it bets against. Hence the name. To change it, edit `NAME` in `scripts/publish.py`.

What hedge funds reported owning, what they changed each quarter, and which stocks they moved into or out of as a group. It reports facts from SEC filings and makes no predictions.

## Put it online

1. On GitHub, create a **public** repository called `13f-tracker`.
2. Upload everything in this folder, including the `.github` folder. On a Mac, press Cmd+Shift+. to see it.
3. Go to **Settings > Pages** and set **Source** to **GitHub Actions**.
4. Go to **Settings > Secrets and variables > Actions > New repository secret**. Name it `SEC_CONTACT_EMAIL` and enter your email. The SEC asks for a contact, and a secret keeps it out of the public code.
5. Go to **Actions > Update and publish > Run workflow**. Tick **Look up every $1 billion hedge fund first**, then run it. The first run downloads 10 years of filings, about 2 to 3 GB. Later runs only fetch what is new.
6. Your site is at `https://YOUR-USERNAME.github.io/13f-tracker/`.

If step 5 says the SEC refused the request, run this on your own computer and upload the new files in `filings`, `hedge_funds.json` and `tickers.json`:

    python scripts/update.py --contact you@example.com --find-funds

## Which funds

The SEC knows which firms run hedge funds, because every registered adviser lists its private funds on Form ADV. `scripts/find_funds.py` reads those filings and keeps a firm when:

- its hedge funds hold at least $1 billion between them, and
- hedge funds are at least a quarter of all the money it manages, which leaves out big banks.

Only the firms that also file a 13F get a page. The Sources page says how many passed and how many had filings. Tick the box again once a year, in summer, after firms have sent in their spring updates.

## When it updates

New data comes **four times a year**. Filings are due 45 days after each quarter ends, and the SEC's file of them closes at the end of that month. The workflow checks on the 5th and 20th of every month. Those extra checks matter: GitHub turns off schedules in repositories with no activity for 60 days, and each check saves a date in `checked.json`. If a quarter is late, press **Run workflow**.

After each new quarter, spend ten minutes on the **Sources** page. Look at "Needs a second look", and add what you find to `splits.json` or `notes.json`.

## See it on your computer

    python scripts/update.py --build-only
    python -m http.server --directory public

Then open http://localhost:8000. You need Python 3.11 or newer and nothing else.

## How it fits together

| File | Job |
|---|---|
| `scripts/update.py` | The one command to run. It calls the others in order. |
| `scripts/find_funds.py` | Decides which hedge funds to track, and matches filings to them |
| `scripts/download.py` | Everything that comes from the internet: funds, filings, tickers |
| `scripts/calc.py` | All the maths. No downloading, so it's easy to test. |
| `scripts/build.py` | Turns saved filings into the small files the site reads |
| `scripts/publish.py` | Turns `site/` into the finished, faster site in `public/` |
| `tests/` | Checks the maths, including against 17 real filings from 8 funds |
| `funds.json` | Ten funds checked by hand. Their names and details win over the automatic list. |
| `hedge_funds.json` | The full list, made by `--find-funds` |
| `filings/` | Our funds' filings, saved so they are never downloaded twice |
| `site/` | The pages, styles and scripts you edit. `frame.html` is the part every page shares. |
| `splits.json` | Fixes for stock splits the script missed or got wrong |
| `notes.json` | Things a person checked, each with a source link |
| `profiles.json` | Background on the ten hand-checked funds, with sources |

SEC files > `filings/` > `build.py` and `calc.py` > `site/data/` > `publish.py` > `public/`

## Why it's fast

- **One trip.** Styles and each page's own data are written into the HTML, so the page can show itself after a single download.
- **Small files.** Each quarter of each fund is its own file, and only the one you look at is downloaded.
- **Short tables.** Fifty rows are drawn at a time, so a fund with 4,000 stocks opens as fast as one with 10.
- **A head start.** When you point at a link, Chrome loads that page in the background.
- **No libraries.** No framework, no trackers, and one 14 KB typeface.

## Add a fund

The automatic list covers most funds. To add one by hand, find its CIK number on sec.gov, copy a line in `funds.json`, and change the details. `name_contains` must match the filer's name in capitals, so a wrong CIK is rejected instead of showing another firm's holdings. List newer CIKs first if a fund has had more than one. Adding a fund makes the next run download all 10 years again.

## Fix a split

In `splits.json`, add `["2024Q2", "67066G104", 10]` to `confirmed` for a 10-for-1 split, or `["2024Q2", "67066G104"]` to `rejected` if the script was wrong.
