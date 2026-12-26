"""
Everything that comes from the internet. Each step saves what it gets, so nothing is downloaded twice.

  find_funds()  the SEC's adviser filings  ->  hedge_funds.json     (which funds to track, once a year)
  filings()     the SEC's 13F files        ->  filings/*.json.gz    (only our funds)
  tickers()     OpenFIGI                   ->  tickers.json         (ID numbers to tickers)
"""
import csv, gzip, io, json, os, re, sys, time, urllib.error, urllib.request, zipfile
from datetime import date, datetime
from pathlib import Path

import calc, find_funds as finder

ROOT = Path(__file__).parent.parent
FILINGS, CHECKED, FOUND = ROOT / "filings", ROOT / "checked.json", ROOT / "hedge_funds.json"
SEC_PAGE = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
ADVISERS = "https://reports.adviserinfo.sec.gov/reports/foia"
YEARS = 10
csv.field_size_limit(10_000_000)


def load(path, default=None):
    if not path.exists():
        return default
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_text())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    path.write_bytes(gzip.compress(text.encode(), 9, mtime=0)) if path.suffix == ".gz" else path.write_text(text)


def fetch(url, contact):
    """The SEC allows 10 requests a second and wants a contact in the User-Agent. We go far slower."""
    for attempt in range(4):
        time.sleep(0.5 + attempt * 10)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": f"13F Tracker student project {contact}"})
            with urllib.request.urlopen(request, timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 403:
                sys.exit("The SEC refused this request (403). It may be blocking this server, or the contact "
                         "email is missing. Try running this script on your own computer.")
            print(f"  HTTP {e.code}, trying again")
        except OSError as e:
            print(f"  {e}, trying again")
    sys.exit(f"Could not download {url}")


# ---------- 1. which funds ----------

def find_funds(contact, chosen):
    """Read every adviser's Form ADV since January 2025 and keep the ones that pass the rule in find_funds.py."""
    index = json.loads(fetch(f"{ADVISERS}/reports_metadata.json", contact))["advFilingData"]
    # Next to the years there are a few plain words, such as a title for the section. Only the years hold files.
    years = [y for y in index.values() if isinstance(y, dict) and isinstance(y.get("files"), list)]
    files = sorted((f for y in years for f in y["files"]), key=lambda f: (str(f["year"]), f["fileName"]))
    if not files:
        sys.exit(f"Found no adviser files. The list now looks like this: {json.dumps(index)[:600]}")
    print(f"{len(files)} months of adviser filings, for example {json.dumps(files[-1])}")
    advisers = {}
    for f in files:
        print(f"Reading {f['fileName']}")
        finder.read_month(fetch(f"{ADVISERS}/advFilingData/{f['year']}/{f['fileName']}", contact), advisers)
    funds = finder.make_list(advisers, chosen)
    if len(funds) < 200:
        sys.exit(f"Only {len(funds)} funds passed, which can't be right. Keeping the old list.")
    # A fund never leaves the list, even if the SEC stops publishing the older months that mentioned it.
    still_here = {f["id"] for f in funds} | {f.get("crd") for f in funds}
    funds += [f for f in load(FOUND, {"funds": []})["funds"] if f["id"] not in still_here and f.get("crd") not in still_here]
    save(FOUND, {"date": date.today().isoformat(), "advisers": len(advisers), "months": len(files), "funds": funds})
    print(f"{sum('crd' in f for f in funds)} funds pass the $1 billion rule, out of {len(advisers)} advisers that run private funds")


def list_is_old():
    """Once we have a list, look for new funds again every 11 months, without anyone having to ask."""
    found = load(FOUND)
    return bool(found) and (date.today() - date.fromisoformat(found["date"])).days > 330


# ---------- 2. their 13F filings ----------

def iso(text):
    """'16-NOV-2026' -> '2026-11-16'"""
    return datetime.strptime(text.strip().title(), "%d-%b-%Y").date().isoformat()


def quarter_of(iso_date):
    return f"{iso_date[:4]}Q{(int(iso_date[5:7]) + 2) // 3}"


def last_day_covered(name):
    """'2016q4_form13f.zip' -> 2016-12-31, '01sep2026-30nov2026_form13f.zip' -> 2026-11-30"""
    if m := re.match(r"(\d{4})q(\d)_", name):
        return f"{m[1]}-{int(m[2]) * 3:02d}-31"
    if m := re.match(r"\w+-(\d{2})([a-z]{3})(\d{4})_", name):
        return datetime.strptime("".join(m.groups()).title(), "%d%b%Y").date().isoformat()
    return None


def read_tables(open_table, match):
    """
    Read the SEC's tables and keep only filings by our funds.
    open_table(name) returns the lines of one table. match(cik, crd, name) says which fund filed, or None.
    """
    def table(name):
        return csv.DictReader(open_table(name), delimiter="\t", quoting=csv.QUOTE_NONE)

    sent = {r["ACCESSION_NUMBER"]: r for r in table("SUBMISSION") if r["SUBMISSIONTYPE"].startswith("13F-HR")}
    filings = {}
    for r in table("COVERPAGE"):
        s = sent.get(r["ACCESSION_NUMBER"])
        if s and match(s["CIK"].lstrip("0"), r.get("CRDNUMBER") or "", r["FILINGMANAGER_NAME"]):
            filings[r["ACCESSION_NUMBER"]] = {
                "accession": r["ACCESSION_NUMBER"], "cik": s["CIK"].lstrip("0"), "crd": finder.digits(r.get("CRDNUMBER")),
                "filer": r["FILINGMANAGER_NAME"], "form": s["SUBMISSIONTYPE"], "filed": iso(s["FILING_DATE"]),
                "quarter": quarter_of(iso(s["PERIODOFREPORT"])), "amendment_type": r["AMENDMENTTYPE"] or "", "total": None, "rows": {}}
    for r in table("SUMMARYPAGE"):
        if f := filings.get(r["ACCESSION_NUMBER"]):
            f["total"] = int(float(r["TABLEVALUETOTAL"] or 0))
    for r in table("INFOTABLE"):
        if f := filings.get(r["ACCESSION_NUMBER"]):
            cusip, kind = r["CUSIP"].strip().upper().zfill(9), calc.kind_of(r["SSHPRNAMTTYPE"], r["PUTCALL"])
            # A fund can list one stock on several lines (different accounts), so add them together.
            h = f["rows"].setdefault((cusip, kind), {"cusip": cusip, "kind": kind, "name": r["NAMEOFISSUER"].strip(),
                                                     "class": r["TITLEOFCLASS"].strip(), "value": 0, "amount": 0})
            h["value"] += int(float(r["VALUE"] or 0))
            h["amount"] += int(float(r["SSHPRNAMT"] or 0))
    for f in filings.values():
        f["rows"] = list(f["rows"].values())
    return list(filings.values())


def read_zip(raw, match):
    z = zipfile.ZipFile(io.BytesIO(raw))
    names = {Path(n).stem.upper(): n for n in z.namelist() if n.lower().endswith(".tsv")}
    return read_tables(lambda t: io.TextIOWrapper(z.open(names[t]), encoding="utf-8", errors="replace", newline=""), match)


def read_folder(folder, match):
    return read_tables(lambda t: (folder / f"{t}.tsv").read_text().splitlines(), match)


COLUMNS = ("cusip", "kind", "name", "class", "value", "amount")


def pack(filings):
    """Rows as plain lists, which take half the space of {"cusip": ..., "kind": ...} repeated 9 million times."""
    return [{**f, "rows": [[h[c] for c in COLUMNS] for h in f["rows"]]} for f in filings]


def unpack(filings):
    return [{**f, "rows": [dict(zip(COLUMNS, r)) for r in f["rows"]]} for f in filings]


def filings(funds, contact):
    page = fetch(SEC_PAGE, contact).decode("utf-8", "replace")
    links = sorted(set(re.findall(r'href="([^"]+form13f\.zip)"', page)))
    if not links:
        sys.exit("Found no 13F files on the SEC page. Its layout may have changed.")
    today, ids, match = date.today(), sorted(f["id"] for f in funds), finder.matcher(funds)
    oldest = f"{today.year - YEARS}-{today.month:02d}-01"
    todo = [(last_day_covered(u.rsplit("/", 1)[-1]), u) for u in links]
    for last_day, link in sorted((d, u) for d, u in todo if d and d >= oldest):
        name = link.rsplit("/", 1)[-1]
        out = FILINGS / name.replace("_form13f.zip", ".json.gz")
        if (saved := load(out)) and set(ids) <= set(saved["funds"]):
            continue
        print(f"Downloading {name}")
        raw = fetch(link if link.startswith("http") else "https://www.sec.gov" + link, contact)
        found = read_zip(raw, match)
        save(out, {"source": name, "funds": ids, "filings": pack(found)})
        print(f"  {len(raw) / 1e6:.0f} MB, {len(found)} filings from our funds")
    save(CHECKED, {"date": today.isoformat()})


# ---------- 3. tickers ----------

def tickers(cusips):
    """
    Filings only give CUSIP numbers. OpenFIGI turns them into tickers, free and without a key.
    `cusips` comes sorted with the most widely owned first, because without a key it is slow and may run
    out of time. The rest get done on the next run. Anything it can't match shows no ticker. We never guess.
    """
    known, key = load(ROOT / "tickers.json", {}), os.environ.get("OPENFIGI_KEY", "")
    wanted = [c for c in cusips if c not in known]
    size, wait = (100, 0.3) if key else (10, 2.6)
    wanted, stop = wanted[:size * 1500], time.time() + 25 * 60
    print(f"Looking up {len(wanted)} tickers")
    for i in range(0, len(wanted), size):
        batch = wanted[i:i + size]
        body = json.dumps([{"idType": "ID_CUSIP", "idValue": c, "exchCode": "US"} for c in batch]).encode()
        headers = {"Content-Type": "application/json", **({"X-OPENFIGI-APIKEY": key} if key else {})}
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    "https://api.openfigi.com/v3/mapping", body, headers), timeout=60) as r:
                for cusip, answer in zip(batch, json.load(r)):
                    known[cusip] = answer["data"][0].get("ticker") if answer.get("data") else None
        except OSError as e:
            print(f"  Ticker lookup stopped: {e}. The rest will be tried next time.")
            break
        if time.time() > stop:
            break
        time.sleep(wait)
    save(ROOT / "tickers.json", known)
