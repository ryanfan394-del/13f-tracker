"""
Download 13F data from the SEC, pick out our funds, and write the files the website reads.

  python scripts/update.py --contact you@example.com    download new quarters, then build
  python scripts/update.py --build-only                 rebuild the site data without downloading

Steps
  1. download()   SEC bulk files  ->  filings/*.json   (only our funds, saved so we never re-download)
  2. tickers()    CUSIP numbers   ->  tickers.json     (via OpenFIGI)
  3. build()      filings/*.json  ->  site/data/*.json (uses the maths in calc.py)
"""
import argparse, csv, io, json, os, re, shutil, sys, time, urllib.error, urllib.request, zipfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).parent))
import calc

ROOT = Path(__file__).parent.parent
FILINGS, SITE_DATA, SAMPLE = ROOT / "filings", ROOT / "site" / "data", ROOT / "tests" / "real_filings"
CHECKED = ROOT / "checked.json"     # when we last looked at the SEC's page, even if nothing was new
SEC_PAGE = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
YEARS = 10
csv.field_size_limit(10_000_000)


def load(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":")))


def iso(text):
    """'16-NOV-2026' -> '2026-11-16'"""
    return datetime.strptime(text.strip().title(), "%d-%b-%Y").date().isoformat()


def quarter_of(iso_date):
    return f"{iso_date[:4]}Q{(int(iso_date[5:7]) + 2) // 3}"


# ---------- 1. SEC files ----------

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


def last_day_covered(name):
    """'2016q4_form13f.zip' -> 2016-12-31, '01sep2026-30nov2026_form13f.zip' -> 2026-11-30"""
    if m := re.match(r"(\d{4})q(\d)_", name):
        return f"{m[1]}-{int(m[2]) * 3:02d}-31"
    if m := re.match(r"\w+-(\d{2})([a-z]{3})(\d{4})_", name):
        return datetime.strptime("".join(m.groups()).title(), "%d%b%Y").date().isoformat()
    return None


def read_tables(open_table, ciks):
    """
    Read the SEC's tables and keep only filings by our funds.
    open_table(name) returns the lines of one table, from a zip or from a folder.
    """
    def table(name):
        return csv.DictReader(open_table(name), delimiter="\t", quoting=csv.QUOTE_NONE)

    filings = {}
    for r in table("SUBMISSION"):
        cik = r["CIK"].lstrip("0")
        if cik in ciks and r["SUBMISSIONTYPE"].startswith("13F-HR"):
            filings[r["ACCESSION_NUMBER"]] = {
                "accession": r["ACCESSION_NUMBER"], "cik": cik, "form": r["SUBMISSIONTYPE"],
                "filed": iso(r["FILING_DATE"]), "quarter": quarter_of(iso(r["PERIODOFREPORT"])),
                "amendment_type": "", "filer": "", "total": None, "rows": {}}
    for r in table("COVERPAGE"):
        if f := filings.get(r["ACCESSION_NUMBER"]):
            f["amendment_type"], f["filer"] = r["AMENDMENTTYPE"] or "", r["FILINGMANAGER_NAME"]
    for r in table("SUMMARYPAGE"):
        if f := filings.get(r["ACCESSION_NUMBER"]):
            f["total"] = int(r["TABLEVALUETOTAL"] or 0)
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


def read_zip(raw, ciks):
    z = zipfile.ZipFile(io.BytesIO(raw))
    names = {Path(n).stem.upper(): n for n in z.namelist() if n.lower().endswith(".tsv")}
    return read_tables(lambda t: io.TextIOWrapper(z.open(names[t]), encoding="utf-8", errors="replace", newline=""), ciks)


def read_folder(folder, ciks):
    return read_tables(lambda t: (folder / f"{t}.tsv").read_text().splitlines(), ciks)


def download(funds, contact):
    ciks = sorted(c for f in funds for c in f["ciks"])
    page = fetch(SEC_PAGE, contact).decode("utf-8", "replace")
    links = sorted(set(re.findall(r'href="([^"]+form13f\.zip)"', page)))
    if not links:
        sys.exit("Found no 13F files on the SEC page. Its layout may have changed.")
    today = date.today()
    oldest = f"{today.year - YEARS}-{today.month:02d}-01"
    todo = [(last_day_covered(u.rsplit("/", 1)[-1]), u) for u in links]
    for last_day, link in sorted((d, u) for d, u in todo if d and d >= oldest):
        name = link.rsplit("/", 1)[-1]
        out = FILINGS / name.replace("_form13f.zip", ".json")
        if (saved := load(out)) and set(ciks) <= set(saved["ciks"]):
            continue
        print(f"Downloading {name}")
        raw = fetch(link if link.startswith("http") else "https://www.sec.gov" + link, contact)
        found = read_zip(raw, set(ciks))
        save(out, {"source": name, "ciks": ciks, "filings": found})
        print(f"  {len(raw) / 1e6:.0f} MB, {len(found)} filings from our funds")
    save(CHECKED, {"date": today.isoformat()})


# ---------- 2. tickers ----------

def tickers(filings, funds):
    """
    Filings only give CUSIP numbers. OpenFIGI turns them into tickers, free and without a key.
    Without a key it is slow, so we skip stocks held only by trading-heavy funds. Anything we
    can't match keeps its name and shows no ticker. We never guess.
    """
    known, key = load(ROOT / "tickers.json", {}), os.environ.get("OPENFIGI_KEY", "")
    pickers = {c for f in funds if f["style"] == "stock-picker" for c in f["ciks"]}
    wanted = sorted({r["cusip"] for f in filings if key or f["cik"] in pickers for r in f["rows"]} - set(known))
    size, wait = (100, 0.3) if key else (10, 2.6)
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
        if i % 500 == 0:
            save(ROOT / "tickers.json", known)
        time.sleep(wait)
    save(ROOT / "tickers.json", known)


# ---------- 3. website data ----------

KEEP_UPPER = {"GE", "ATI", "BCE", "UBS", "TIC", "API", "SK", "CVS", "CME", "ASML", "MSCI", "ETF", "ADR", "USA", "AI", "AG", "SA", "NV", "LP", "LLC", "PLC", "AT&T", "IBM", "II", "III"}


def tidy(name):
    """'AMAZON COM INC' -> 'Amazon Com Inc'. Only the capitals change, never the words."""
    small = {"MTRS", "MKTS", "FGHT", "CMNTYS", "HLTH", "SVCS", "RLTY", "PPTY", "LTD", "MFG", "HLDNGS", "HLDG", "HLDGS", "TECHN", "MATLS", "MGMT", "GRP", "INTL", "ENTMT", "RUBR", "FDS", "TR"}
    def word(w):
        bare = w.strip(".,")
        if "&" in bare or bare.upper() in KEEP_UPPER or (bare.upper() not in small and not re.search("[AEIOUY]", bare.upper())):
            return w.upper()
        return w.capitalize()
    return " ".join(word(w) for w in name.split())


def filing_link(f):
    return f"https://www.sec.gov/Archives/edgar/data/{f['cik']}/{f['accession'].replace('-', '')}/"


def build(funds, filings, is_sample):
    if SITE_DATA.exists():
        shutil.rmtree(SITE_DATA)
    known, manual = load(ROOT / "tickers.json", {}), load(ROOT / "splits.json", {"confirmed": [], "rejected": []})
    profiles, reviewed = load(ROOT / "profiles.json", {}), load(ROOT / "notes.json", [])
    warnings, names, classes, by_fund, sources = [], {}, {}, {}, []

    # Sort filings by fund and quarter, checking each one belongs to who we think it does.
    for fund in funds:
        ours = [f for f in filings if f["cik"] in fund["ciks"]]
        for f in ours:
            if fund["name_contains"] not in f["filer"].upper():
                warnings.append(f"{fund['name']}: skipped {f['accession']}, the filer is '{f['filer']}'.")
            total = sum(r["value"] for r in f["rows"])
            if f["total"] and abs(total / f["total"] - 1) > 0.001:
                warnings.append(f"{fund['name']}: rows in {f['accession']} add up to {total:,}, but the filing says {f['total']:,}.")
        ours = [f for f in ours if fund["name_contains"] in f["filer"].upper()]
        for f in ours:
            scale, corrected = calc.value_multiplier(f["filed"], f["rows"])
            sources.append({"fund": fund["id"], "quarter": f["quarter"], "form": f["form"], "filed": f["filed"],
                            "accession": f["accession"], "link": filing_link(f), "total": sum(r["value"] for r in f["rows"]) * scale,
                            "matches": f["total"] == sum(r["value"] for r in f["rows"]) if f["total"] else None,
                            "units": "thousands" if scale == 1000 else "dollars", "corrected": corrected})
        quarters = {}
        for q in {f["quarter"] for f in ours}:
            # If a fund's old and new filer IDs both reported, use one of them, never both.
            for cik in fund["ciks"]:
                if combined := calc.combine_filings([f for f in ours if f["quarter"] == q and f["cik"] == cik]):
                    quarters[q] = combined
                    break
        by_fund[fund["id"]] = quarters

    everything = sorted({q for quarters in by_fund.values() for q in quarters})
    if not everything:
        sys.exit("No filings to build from.")
    everything = everything[-(YEARS * 4 + 1):]
    newest = everything[-1]
    for quarters in by_fund.values():
        for q in [q for q in quarters if q not in everything]:
            del quarters[q]
        for q in sorted(quarters):
            for (cusip, _), h in quarters[q]["holdings"].items():
                # An ETF's company name is only "iShares Inc", so add which fund it is.
                names[cusip] = tidy(f"{h['name']} {h['class']}" if "ETF" in h["class"].upper() else h["name"])
                classes[cusip] = h["class"]

    # Two share classes of one company, like Alphabet A and C, need telling apart.
    repeated = Counter(names.values())
    names = {c: f"{n} ({classes[c]})" if repeated[n] > 1 else n for c, n in names.items()}

    # Splits first, because "added" and "trimmed" depend on them.
    splits, split_list = {}, []
    for q in everything:
        before = calc.previous_quarter(q)
        pairs = [(f[before]["holdings"], f[q]["holdings"]) for f in by_fund.values() if q in f and before in f]
        found = calc.find_splits(pairs)
        found = {c: k for c, k in found.items() if [q, c] not in manual["rejected"]}
        found.update({c: k for mq, c, k in manual["confirmed"] if mq == q})
        splits[q] = found
        for c, k in calc.possible_missed_splits(pairs, found).items():
            if not any(n["cusip"] == c and n["quarter"] == q for n in reviewed) and [q, c] not in manual["rejected"]:
                warnings.append(f"{names[c]}, {q}: the price moved like a {k}-for-1 split, but no split was confirmed.")
        split_list += [{"quarter": q, "cusip": c, "name": names.get(c, c), "factor": k} for c, k in found.items()]

    # One fund at a time.
    all_rows, stocks, listing = {q: {} for q in everything}, {}, []
    for fund in funds:
        quarters, history, past_sizes, past_quarters = by_fund[fund["id"]], [], [], 0
        for q in sorted(quarters):
            now, before = quarters[q], quarters.get(calc.previous_quarter(q))
            rows = calc.compare(before and before["holdings"], now["holdings"], splits[q])
            value = calc.shares_total(now["holdings"])
            moves = [r for r in rows if r["kind"] == "shares" and r["status"] in ("new", "added", "trimmed", "sold")]
            unusual = calc.unusual_moves(rows, value, past_sizes, past_quarters)
            if before and value:
                past_sizes += [abs(r["trade"] or 0) / value for r in moves]
                past_quarters += 1
            all_rows[q][fund["id"]] = rows
            held = [r for r in rows if r["kind"] == "shares" and r["status"] != "sold"]
            streaks = {r["cusip"]: calc.quarters_held(q, r["cusip"], quarters) for r in held}
            for r in rows:
                r["held"], r["own"] = streaks.get(r["cusip"], 0), r["cusip"] in fund["own_stock"]
                if r["kind"] == "shares":
                    s = stocks.setdefault(r["cusip"], {})
                    s.setdefault(fund["id"], []).append([q, r["amount"], r["value"], r["weight"], r["status"], r["change"]])
            count = lambda status: sum(r["status"] == status for r in moves)
            history.append({
                "quarter": q, "filed": now["filed"], "value": value, "positions": len(held),
                "options": sum(r["value"] for r in rows if r["kind"] in ("put", "call")),
                "top10": calc.top_share(now["holdings"]),
                "turnover": calc.turnover(rows, calc.shares_total(before["holdings"]), value) if before else None,
                "new": count("new"), "added": count("added"), "trimmed": count("trimmed"), "sold": count("sold"),
                "compared": bool(before), "notes": now["notes"],
                "unusual": None if unusual is None else [r["cusip"] for r in unusual],
                "accession": now["accession"], "link": filing_link(now)})
            save(SITE_DATA / "funds" / fund["id"] / f"{q}.json", [{
                "cusip": r["cusip"], "name": names[r["cusip"]], "ticker": known.get(r["cusip"]), "class": r["class"],
                "kind": r["kind"], "amount": r["amount"], "value": r["value"], "weight": r["weight"], "status": r["status"],
                "change": r["change"], "trade": r["trade"], "held": r["held"], "own": r["own"],
                "same_issuer": r.get("same_issuer", False)} for r in rows])
        last = history[-1] if history else None
        status = ("waiting" if not last else "stopped" if last["quarter"] != newest
                  else "active" if last["value"] >= calc.BILLION else "small")
        info = {k: fund[k] for k in ("id", "name", "manager", "style")}
        save(SITE_DATA / "funds" / fund["id"] / "index.json", {
            **info, "status": status, "history": history, "profile": profiles.get(fund["id"]),
            "notes": [n for n in reviewed if fund["id"] in n["funds"]]})
        listing.append({**info, "status": status, **({k: last[k] for k in
                        ("quarter", "value", "positions", "top10", "turnover")} if last else {})})

    # The group, one quarter at a time.
    styles = {f["id"]: f["style"] for f in funds}
    for q in everything:
        groups = {}
        for group, wanted in (("pickers", {"stock-picker"}), ("all", set(styles.values()))):
            chosen = {i: rows for i, rows in all_rows[q].items() if styles[i] in wanted}
            ranking = calc.group_rankings(chosen)
            for rows in ranking.values():
                for s in rows:
                    s.pop("size", None)      # the same stock can be in several lists
                    s.update(name=names[s["cusip"]], ticker=known.get(s["cusip"]))
            groups[group] = {**ranking, "reported": len(chosen), "tracked": sum(s in wanted for s in styles.values()),
                             "compared": sum(any(r["status"] != "first" for r in rows) for rows in chosen.values())}
        save(SITE_DATA / "home" / f"{q}.json", groups)

    # Stocks: one file each, plus a short list for the search page.
    prices = {q: calc.implied_prices({i: f[q]["holdings"] for i, f in by_fund.items() if q in f}) for q in everything}
    search = []
    for cusip, owners in stocks.items():
        info = {"cusip": cusip, "name": names[cusip], "ticker": known.get(cusip)}
        now = [h[-1] for h in owners.values() if h[-1][0] == newest]
        count = lambda *wanted: sum(x[4] in wanted for x in now)
        search.append({**info, "class": classes[cusip], "owners": len(now) - count("sold"), "buyers": count("new", "added"),
                       "sellers": count("trimmed", "sold"), "value": sum(x[2] for x in now)})
        save(SITE_DATA / "stocks" / f"{cusip}.json", {
            **info, "class": classes[cusip], "funds": owners, "notes": [n for n in reviewed if n["cusip"] == cusip],
            "prices": {q: median(p[cusip].values()) for q, p in prices.items() if cusip in p}})
    save(SITE_DATA / "stocks.json", sorted(search, key=lambda s: (-s["owners"], -s["value"], s["name"])))

    # The picture on the home page: each stock picker's newest positions, biggest first.
    picture = []
    for f in listing:
        if f["style"] == "stock-picker" and f.get("quarter") == newest:
            held = [r for r in all_rows[newest][f["id"]] if r["kind"] == "shares" and r["status"] != "sold"]
            picture.append({"id": f["id"], "name": f["name"], "value": f["value"], "stocks": [
                {"cusip": r["cusip"], "name": names[r["cusip"]], "weight": r["weight"], "status": r["status"], "change": r["change"]} for r in held[:40]],
                "rest": sum(r["weight"] for r in held[40:])})
    save(SITE_DATA / "picture.json", sorted(picture, key=lambda f: -f["value"]))

    # Where everything came from.
    gaps = [{**d, "quarter": q, "name": names[d["cusip"]]} for q in everything for d in calc.price_disagreements(prices[q])]
    save(SITE_DATA / "sources.json", {
        "filings": sorted(sources, key=lambda s: (s["quarter"], s["filed"], s["fund"]), reverse=True),
        "compared": sum(len(p) > 1 for q in everything for p in prices[q].values()), "gaps": gaps,
        "collected": "2026-12-25", "profiles": profiles, "notes": reviewed, "splits": split_list, "warnings": warnings})

    upcoming, q = [], newest
    for _ in range(8):
        q = calc.next_quarter(q)
        upcoming.append(calc.update_steps(q))
    save(SITE_DATA / "meta.json", {"built": date.today().isoformat(), "checked": (load(CHECKED) or {}).get("date"),
                                   "sample": is_sample, "quarters": everything, "funds": listing, "upcoming": upcoming})
    print(f"Built {len(everything)} quarters, {len(stocks)} stocks, {sum(bool(q) for q in by_fund.values())} funds with data")
    for w in warnings:
        print("  Check:", w)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--contact", default=os.environ.get("SEC_CONTACT_EMAIL", ""))
    p.add_argument("--build-only", action="store_true")
    a = p.parse_args()
    funds = json.loads((ROOT / "funds.json").read_text())
    if not a.build_only:
        if "@" not in a.contact:
            sys.exit("The SEC asks for a contact email. Add --contact you@example.com, or set SEC_CONTACT_EMAIL.")
        download(funds, a.contact)
    saved = [load(p) for p in sorted(FILINGS.glob("*.json"))]
    ciks = {c for f in funds for c in f["ciks"]}
    filings = [f for s in saved for f in s["filings"] if f["cik"] in ciks] or read_folder(SAMPLE, ciks)
    if not a.build_only:
        tickers(filings, funds)
    build(funds, filings, is_sample=not saved)


if __name__ == "__main__":
    main()
