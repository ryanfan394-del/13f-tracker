# 13F Tracker

What hedge funds reported owning, what they changed each quarter, and which stocks they moved into or out of as a group. It reports facts from SEC filings and makes no predictions.

## Put it online

1. On GitHub, create a **public** repository called `13f-tracker`.
2. Upload everything in this folder, including the `.github` folder. On a Mac, press Cmd+Shift+. to see it.
3. Go to **Settings > Pages** and set **Source** to **GitHub Actions**.
4. Go to **Settings > Secrets and variables > Actions > New repository secret**. Name it `SEC_CONTACT_EMAIL` and enter your email. The SEC asks for a contact, and a secret keeps it out of the public code.
5. Go to **Actions > Update and publish > Run workflow**. The first run downloads 10 years of filings, about 2 to 3 GB. Later runs only fetch what is new.
6. Your site is at `https://YOUR-USERNAME.github.io/13f-tracker/`.

If step 5 says the SEC refused the request, run this on your own computer and upload the new files in `filings` and `tickers.json`:

    python scripts/update.py --contact you@example.com

## When it updates

New data comes **four times a year**. Filings are due 45 days after each quarter ends, and the SEC's file of them closes at the end of that month. The workflow checks on the 5th and 20th of every month. Those extra checks matter: GitHub turns off schedules in repositories with no activity for 60 days, and each check saves a date in `checked.json`. If a quarter is late, press **Run workflow**.

After each new quarter, spend ten minutes on the **Sources** page. Look at "Needs a second look", and add what you find to `splits.json` or `notes.json`.

## See it on your computer

    python scripts/update.py --build-only
    python -m http.server --directory site

Then open http://localhost:8000. You need Python 3.11 or newer and nothing else.

## How it fits together

| File | Job |
|---|---|
| `funds.json` | The funds to track. Add one here, then run the workflow. |
| `scripts/update.py` | Downloads SEC files, matches tickers, writes the site's data |
| `scripts/calc.py` | All the maths. No downloading, so it's easy to test. |
| `tests/` | Checks the maths, including against 17 real filings from 8 funds |
| `filings/` | Our funds' filings, saved so they are never downloaded twice |
| `site/` | The pages. JavaScript only displays numbers Python worked out. |
| `site/js/common.js` | Parts every page shares: header, search, sortable tables, quarter picker |
| `site/style.css` | The look. Every color is named once at the top. |
| `site/fonts/` | Schibsted Grotesk and Inter, free to use under the license in that folder |
| `splits.json` | Fixes for stock splits the script missed or got wrong |
| `notes.json` | Things a person checked, each with a source link |
| `profiles.json` | Each fund's background, with its source. Review it once a year. |

SEC file > `filings/` > `calc.py` > `site/data/` > the page

## Add a fund

Find its CIK number on sec.gov, copy a line in `funds.json`, and change the details. `name_contains` must match the filer's name in capitals, so a wrong CIK is rejected instead of showing another firm's holdings. List newer CIKs first if a fund has had more than one. Adding a fund makes the next run download all 10 years again.

## Fix a split

In `splits.json`, add `["2024Q2", "67066G104", 10]` to `confirmed` for a 10-for-1 split, or `["2024Q2", "67066G104"]` to `rejected` if the script was wrong.
