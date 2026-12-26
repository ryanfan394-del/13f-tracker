"""
Decide which hedge funds to track, using what they told the SEC.

Every registered adviser files Form ADV. In it they list each private fund they run, say what type
it is, and give its gross assets. So we never have to guess who is a hedge fund. The rule:

  1. Its hedge funds hold at least $1 billion between them (feeder funds left out, because the
     master fund already counts the same money).
  2. Hedge funds are at least a quarter of everything it manages. This leaves out big banks and index
     giants, which run hedge funds but whose 13F mostly shows other clients' money.
  3. It files a 13F. That part is checked later, when the filings are read.

A firm that passed the rule in any filing since January 2025 stays on the list, marked if it has shrunk.
"""
import csv, io, re, zipfile

BILLION = 1_000_000_000


def digits(text):
    return re.sub(r"\D", "", text or "").lstrip("0")


def dollars(text):
    try:
        return int(float(re.sub(r"[$,\s]", "", text or "") or 0))
    except ValueError:
        return 0


def plain_name(name):
    """'Appaloosa LP' and 'APPALOOSA, L.P.' both become 'APPALOOSA LP'."""
    return " ".join(re.sub(r"[^A-Z0-9 ]", " ", (name or "").upper().replace(".", "")).split())


def read_table(archive, table, wanted):
    """
    Read one table, keeping only the columns we want. `wanted` is {our name: [names the SEC might use]}.
    Upper case, spaces and punctuation are ignored when matching names, so small changes don't break us.
    Rows with the wrong number of cells are skipped: a stray quote mark has shifted them.
    """
    file = next((n for n in archive.namelist() if re.fullmatch(rf"{table}(_\d+)*\.csv", n.split("/")[-1], re.I)), None)
    if not file:
        raise SystemExit(f"The adviser file has no {table} table. It has: {archive.namelist()[:20]}")
    raw = archive.read(file)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    rows = csv.reader(io.StringIO(text, newline=""))
    header = next(rows, [])
    simple = lambda name: re.sub(r"[^a-z0-9]", "", name.lower())
    place = {simple(h): i for i, h in enumerate(header)}
    where = {ours: next((place[simple(t)] for t in theirs if simple(t) in place), None) for ours, theirs in wanted.items()}
    skipped = 0
    for r in rows:
        if len(r) == len(header):
            yield {ours: r[i].strip() if i is not None else "" for ours, i in where.items()}
        else:
            skipped += 1
    if skipped:
        print(f"  {table}: skipped {skipped} rows with stray quote marks")


ENDINGS = {"LP", "LLP", "LLC", "INC", "LTD", "LIMITED", "CORP", "CORPORATION", "PLC", "PARTNERSHIP", "LLLP"}


def core_name(name):
    """The name without its legal ending: 'D. E. SHAW & CO., L.P.' and 'D. E. Shaw & Co., Inc.' are one firm."""
    words = plain_name(name).split()
    while len(words) > 1 and words[-1] in ENDINGS:
        words.pop()
    return " ".join(words)


def newest_first(when):
    """'3/28/2026 10:15:00 AM' -> (2026, 3, 28), so dates can be compared."""
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", when)
    if m:
        return int(m[3]), int(m[1]), int(m[2])
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", when)
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def read_month(raw, advisers):
    """Read one month of Form ADV filings into `advisers`. A firm's later filing replaces its earlier one."""
    archive = zipfile.ZipFile(io.BytesIO(raw))
    hedge, ciks, types = {}, {}, set()
    for r in read_table(archive, "IA_Schedule_D_7B1", {"filing": ["FilingID"], "type": ["Fund Type", "Type of Fund"],
                                                       "assets": ["Gross Asset Value"], "feeder": ["Feeder Fund"]}):
        types.add(r["type"].lower())
        h = hedge.setdefault(r["filing"], [0, 0])
        if r["type"].lower().startswith("hedge") and r["feeder"].upper()[:1] != "Y":
            h[0] += dollars(r["assets"])
            h[1] += 1
    if hedge and not any(t.startswith("hedge") for t in types):
        raise SystemExit(f"No fund is called a hedge fund any more. The types are: {sorted(types)[:12]}")
    for r in read_table(archive, "IA_1D3_CIK", {"filing": ["FilingID"], "cik": ["CIK Number", "CIK", "1D3", "1D3 CIK", "CIKNumber"]}):
        if digits(r["cik"]):
            ciks.setdefault(r["filing"], set()).add(digits(r["cik"]))
    for r in read_table(archive, "IA_ADV_Base_A", {
            "filing": ["FilingID"], "date": ["DateSubmitted"], "crd": ["1E1", "1E"], "legal": ["1A"], "name": ["1B1", "1B"],
            "managed": ["5F2c"], "city": ["1F1-City"], "state": ["1F1-State"], "country": ["1F1-Country"]}):
        crd = digits(r["crd"])
        if r["filing"] not in hedge or not crd:
            continue
        (assets, count), old, order = hedge[r["filing"]], advisers.get(crd), newest_first(r["date"])
        passed = passes(assets, dollars(r["managed"])) or bool(old and old["passed"])
        known = sorted(ciks.get(r["filing"], set()) | set(old["ciks"] if old else []))
        if old and tuple(old["order"]) > order:
            old.update(passed=passed, ciks=known)
        else:
            advisers[crd] = {"crd": crd, "legal": r["legal"], "name": r["name"] or r["legal"], "assets": assets, "funds": count,
                             "managed": dollars(r["managed"]), "city": r["city"], "state": r["state"], "country": r["country"],
                             "filed": "{}-{:02d}-{:02d}".format(*order), "order": order, "ciks": known, "passed": passed}


def passes(hedge_assets, everything):
    return hedge_assets >= BILLION and (not everything or hedge_assets >= everything / 4)


def make_list(advisers, chosen):
    """
    Turn the advisers that pass into our fund list. `chosen` is funds.json, the funds checked by hand,
    whose names and details always win.
    """
    funds, taken, facts_for = [], {f["id"] for f in chosen}, {}
    owner = {cik: f["id"] for f in chosen for cik in f["ciks"]}
    for a in sorted(advisers.values(), key=lambda a: (-a["assets"], a["crd"])):
        if not a["passed"]:
            continue
        state = a["state"] if len(a["state"]) == 2 else short(a["state"])
        facts = {"crd": a["crd"], "legal": a["legal"], "assets": a["assets"], "hedge_funds": a["funds"], "adv_filed": a["filed"],
                 "place": ", ".join(x for x in (short(a["city"]), state or short(a["country"])) if x)}
        ours = next((owner[c] for c in a["ciks"] if c in owner), None)
        # Some firms leave their CIK off Form ADV, so also compare names with the funds checked by hand.
        ours = ours or next((f["id"] for f in chosen if f"{plain_name(a['legal'])} ".startswith(f["name_contains"] + " ")), None)
        if ours in {f["id"] for f in chosen}:
            facts_for.setdefault(ours, facts)
            continue
        ciks = [c for c in a["ciks"] if c not in owner]     # two related firms can list the same ID: the bigger one keeps it
        name = short(a["name"])
        fund_id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "adviser"
        if fund_id in taken or fund_id.split("-")[-1] in ("overview", "positions", "changes", "history", "source"):
            fund_id += "-" + a["crd"]
        taken.add(fund_id)
        owner.update({c: fund_id for c in ciks})
        funds.append({"id": fund_id, "name": name, "manager": "", "ciks": ciks, "own_stock": [], **facts})
    return [{**f, **facts_for.get(f["id"], {})} for f in chosen] + funds


# Funds that file their 13F under a parent company with a different name. Each one checked by hand.
PARENTS = {"VALUEACT CAPITAL MANAGEMENT": "VALUEACT HOLDINGS", "FIG": "FORTRESS INVESTMENT GROUP", "WINTON CAPITAL MANAGEMENT": "WINTON GROUP"}


def matcher(funds):
    """
    Returns a function that says which fund a 13F belongs to, or None.
    First by SEC filer ID (CIK), then by adviser ID (CRD), then by the firm's name if only one fund has it.
    """
    by_cik = {c: f["id"] for f in funds for c in f["ciks"]}
    by_crd = {f["crd"]: f["id"] for f in funds if f.get("crd")}
    names = {}
    for f in funds:
        if f.get("legal"):
            core = core_name(f["legal"])
            for name in {core, PARENTS.get(core, core)}:
                names.setdefault(name, set()).add(f["id"])
    must_contain = {f["id"]: f["name_contains"] for f in funds if f.get("name_contains")}

    def match(cik, crd, filer):
        found = by_cik.get(cik) or by_crd.get(digits(crd))
        if not found and len(same := names.get(core_name(filer), ())) == 1:
            found = next(iter(same))
        # Funds checked by hand also say what name to expect, in case an ID was typed wrong.
        return found if found and must_contain.get(found, "") in filer.upper() else None
    return match


SMALL_WORDS = set("AND OF THE FOR CO INC LTD NEW OLD BAY OAK SKY SUN RED KEY ONE TWO SIX TEN ART ELM ASH FIR FOX SEA ST LA DE EL BIG TOP VAN DEL SAN RAY LEE ICE IVY JET RAM CAP PAR ROW WAY LOW TOWN ALL AIR EAR OPS PTY OWL LAW JAY LAKE FUND".split())
CAPITALS = {"AQR", "HBK", "TCI", "TPG", "BNP", "USA", "PIMCO", "OCIO", "PAAMCO", "CIBC", "PGIM", "CBRE"}


def short(name):
    """'VIKING GLOBAL INVESTORS LP' -> 'Viking Global Investors'. Drops the legal ending and fixes capitals."""
    name = re.sub(r"[,\s]+(L\.?L\.?C\.?|L\.?P\.?|L\.?L\.?P\.?|INC\.?|LTD\.?|LIMITED|LIMITED PARTNERSHIP|CORP\.?)$", "", (name or "").strip(), flags=re.I).rstrip(", ")
    def word(w):
        bare = re.sub(r"[^A-Z]", "", w.upper())
        if bare in CAPITALS or re.search(r"\d", w) or (w.isupper() and bare not in SMALL_WORDS and (len(bare) <= 3 or (len(bare) == 4 and not re.search("[AEIOUY]", bare)))):
            return w.upper()
        if not (w.isupper() or w.islower()):
            return w
        return re.sub(r"[A-Za-z]+('S)?", lambda m: m[0].capitalize(), w)
    return " ".join(word(w) for w in name.split())
