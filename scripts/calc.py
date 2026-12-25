"""
All the maths for the tracker. Nothing in this file downloads or saves anything,
which is what makes it easy to test (see tests/test_calc.py).

Words used below
  filing    one 13F report, with its rows of holdings
  holding   {"cusip", "name", "class", "kind", "value", "amount"}
  kind      "shares", "call", "put" or "debt". Only "shares" counts toward a fund's size.
  key       (cusip, kind), so a stock and a put on that stock never get mixed together
"""
from datetime import date, timedelta
from statistics import median

BILLION = 1_000_000_000
DOLLARS_START = "2023-01-03"   # filings from this date report dollars, earlier ones thousands
SMALL_CHANGE = 0.01            # a share count moving less than 1% counts as "held"
SPLIT_RATIOS = [2, 3, 4, 5, 6, 7, 8, 10, 12, 15, 20, 25, 30, 40, 50]


# ---------- reading one filing correctly ----------

def kind_of(amount_type, put_call):
    """Options and debt are labelled in the filing. Everything else is shares."""
    option = (put_call or "").strip().lower()
    if option in ("put", "call"):
        return option
    return "debt" if (amount_type or "").strip().upper() == "PRN" else "shares"


def value_multiplier(filed, rows):
    """
    What to multiply reported values by to get dollars.

    The filing date gives the rule. Some filers got the switch wrong, so we also check
    the typical price per share: a normal US stock doesn't cost $0.05 or $50,000.
    Returns (multiplier, was_corrected).
    """
    multiplier = 1 if filed >= DOLLARS_START else 1000
    prices = [r["value"] * multiplier / r["amount"]
              for r in rows if r["kind"] == "shares" and r["amount"] > 0 and r["value"] > 0]
    if prices:
        typical = median(prices)
        if typical > 5000 and multiplier == 1000:
            return 1, True
        if typical < 0.5 and multiplier == 1:
            return 1000, True
    return multiplier, False


def combine_filings(filings):
    """
    Turn every filing a fund made for ONE quarter into one set of holdings.

    - the original (13F-HR) is the starting point
    - a RESTATEMENT amendment replaces everything before it
    - a NEW HOLDINGS amendment adds rows
    Returns None if there is no usable original.
    """
    holdings, notes, main = {}, [], None
    for f in sorted(filings, key=lambda f: (f["filed"], f["accession"])):
        is_amendment = f["form"].endswith("/A")
        adds_rows = is_amendment and "NEW" in (f["amendment_type"] or "").upper()
        if adds_rows and main is None:
            continue
        multiplier, corrected = value_multiplier(f["filed"], f["rows"])
        if not adds_rows:
            holdings, main = {}, f
        for r in f["rows"]:
            key = (r["cusip"], r["kind"])
            h = holdings.setdefault(key, {**r, "value": 0, "amount": 0})
            h["value"] += r["value"] * multiplier
            h["amount"] += r["amount"]
        if corrected:
            wrong, right = ("thousands", "dollars") if multiplier == 1000 else ("dollars", "thousands")
            notes.append(f"The filing from {f['filed']} gave values in {wrong} instead of {right}. They were converted.")
        if is_amendment:
            what = f"added {len(f['rows'])} holding(s)" if adds_rows else "replaced the original"
            notes.append(f"Amended on {f['filed']}: {what}.")
    if main is None:
        return None
    return {"holdings": holdings, "filed": main["filed"], "accession": main["accession"],
            "cik": main["cik"], "notes": notes}


def shares_total(holdings):
    """Reported US share value. Leaves out options and debt."""
    return sum(h["value"] for h in holdings.values() if h["kind"] == "shares")


# ---------- quarters ----------

def previous_quarter(q):
    year, n = int(q[:4]), int(q[5])
    return f"{year - 1}Q4" if n == 1 else f"{year}Q{n - 1}"


def next_quarter(q):
    year, n = int(q[:4]), int(q[5])
    return f"{year + 1}Q1" if n == 4 else f"{year}Q{n + 1}"


def due_date(q):
    """
    When a quarter's 13F filings are due: 45 days after it ends, or the next business day.
    The only federal holiday that can get in the way is Presidents' Day, the third Monday of February.
    """
    year, n = int(q[:4]), int(q[5])
    first_day_after = date(year + 1, 1, 1) if n == 4 else date(year, n * 3 + 1, 1)
    day = first_day_after - timedelta(days=1) + timedelta(days=45)
    def closed(d):
        return d.weekday() >= 5 or (d.month == 2 and d.weekday() == 0 and 15 <= d.day <= 21)
    while closed(day):
        day += timedelta(days=1)
    return day


def update_steps(q):
    """The dates that matter for one quarter. The SEC's bulk file closes at the end of the due month."""
    due, year, n = due_date(q), int(q[:4]), int(q[5])
    ends = date(year, n * 3, 31 if n in (1, 4) else 30)
    file_closes = (due.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return {"quarter": q, "ends": ends.isoformat(),
            "due": due.isoformat(), "file_closes": file_closes.isoformat(),
            "first_check": (file_closes + timedelta(days=5)).isoformat()}


# ---------- stock splits ----------

def find_splits(pairs):
    """
    Spot splits between two quarters without a price feed.

    pairs is a list of (before, after) holdings, one per fund. In a 10-for-1 split a fund that
    didn't trade ends up with exactly 10 times the shares, while the price falls to about a tenth.
    We need BOTH signs. Reverse splits are the same thing upside down.
    Returns {cusip: factor to multiply old share counts by}.
    """
    found = {}
    for before, after in pairs:
        for key, new in after.items():
            old = before.get(key)
            cusip, kind = key
            if kind != "shares" or not old or cusip in found:
                continue
            if min(old["amount"], new["amount"], old["value"], new["value"]) <= 0:
                continue
            share_ratio = new["amount"] / old["amount"]
            price_ratio = (new["value"] / new["amount"]) / (old["value"] / old["amount"])
            for k in SPLIT_RATIOS:
                low, high = (0.7, 1.35) if k < 4 else (0.5, 2.0)
                if abs(share_ratio / k - 1) < 0.002 and low < price_ratio * k < high:
                    found[cusip] = k
                elif abs(share_ratio * k - 1) < 0.002 and low < price_ratio / k < high:
                    found[cusip] = 1 / k
    return found


def possible_missed_splits(pairs, splits):
    """
    Stocks to check by hand: the price fell to about 1/k while a fund's shares rose by roughly k,
    but not exactly, so find_splits() didn't count it. It may be a split, or a real fall that a fund bought.
    """
    found = {}
    for before, after in pairs:
        for key, new in after.items():
            old = before.get(key)
            if key[1] != "shares" or not old or key[0] in splits:
                continue
            if min(old["amount"], new["amount"], old["value"], new["value"]) <= 0:
                continue
            share_ratio = new["amount"] / old["amount"]
            price_ratio = (new["value"] / new["amount"]) / (old["value"] / old["amount"])
            for k in SPLIT_RATIOS:
                if 0.9 < price_ratio * k < 1.1 and 0.6 < share_ratio / k < 1.4:
                    found[key[0]] = k
                    break
    return found


# ---------- checking funds against each other ----------

def implied_prices(books):
    """
    Value divided by shares should give the same quarter-end price in every fund's filing.
    books is {fund_id: holdings}. Returns {cusip: {fund_id: price}}.
    """
    prices = {}
    for fund, holdings in books.items():
        for (cusip, kind), h in holdings.items():
            if kind == "shares" and h["amount"] > 0 and h["value"] > 0:
                prices.setdefault(cusip, {})[fund] = h["value"] / h["amount"]
    return prices


def price_disagreements(prices, limit=0.01):
    """Stocks where a fund's price is more than 1% from the typical one. Tiny prices are skipped: rounding."""
    out = []
    for cusip, by_fund in prices.items():
        if len(by_fund) < 2 or median(by_fund.values()) < 1:
            continue
        typical = median(by_fund.values()) if len(by_fund) > 2 else max(by_fund.values())
        for fund, p in by_fund.items():
            if abs(p / typical - 1) > limit:
                out.append({"cusip": cusip, "fund": fund, "price": p, "typical": typical})
    return out


# ---------- what changed ----------

def same_company(h, holdings):
    """Is this company's stock also in `holdings`? The ID can change completely, so check the name too."""
    return any(o["kind"] == "shares" and (o["cusip"][:6] == h["cusip"][:6] or o["name"].upper() == h["name"].upper())
               for o in holdings.values())


def compare(before, after, splits=None):
    """
    List every position in `after`, plus the ones sold since `before`.
    `before` is None when there is no earlier quarter, so nothing can be called new.
    """
    splits = splits or {}
    total = shares_total(after)
    rows = []
    for key, h in after.items():
        price = h["value"] / h["amount"] if h["amount"] else None
        row = {**h, "price": price, "weight": h["value"] / total if total and h["kind"] == "shares" else None,
               "status": "first", "change": None, "trade": None, "same_issuer": False}
        if before is not None:
            old = before.get(key)
            if old is None:
                row.update(status="new", trade=h["value"], same_issuer=h["kind"] == "shares" and same_company(h, before))
            else:
                old_amount = old["amount"] * splits.get(h["cusip"], 1)
                moved = h["amount"] - old_amount
                change = moved / old_amount if old_amount else None
                status = "held"
                if change is not None and abs(change) >= SMALL_CHANGE:
                    status = "added" if change > 0 else "trimmed"
                row.update(status=status, change=change, trade=moved * price if price else None)
        rows.append(row)

    for key, old in (before or {}).items():
        if key not in after:
            price = old["value"] / old["amount"] if old["amount"] else None
            rows.append({**old, "value": 0, "amount": 0, "price": price, "weight": 0 if old["kind"] == "shares" else None,
                         "status": "sold", "change": -1, "trade": -old["value"],
                         "same_issuer": old["kind"] == "shares" and same_company(old, after)})
    rows.sort(key=lambda r: (-r["value"], r["trade"] or 0))
    return rows


# ---------- facts about one fund ----------

def top_share(holdings, n=10):
    """How much of the reported share value sits in the n biggest stocks."""
    values = sorted((h["value"] for h in holdings.values() if h["kind"] == "shares"), reverse=True)
    return sum(values[:n]) / sum(values) if sum(values) else None


def turnover(rows, value_before, value_now):
    """Half of everything bought plus sold, divided by the average size of the two quarters."""
    traded = sum(abs(r["trade"]) for r in rows if r["kind"] == "shares" and r["trade"] and r["status"] != "held")
    average = (value_before + value_now) / 2
    return traded / 2 / average if average else None


def quarters_held(quarter, cusip, by_quarter):
    """How many quarters in a row, counting back from `quarter`, this stock was reported."""
    count = 0
    while quarter in by_quarter and (cusip, "shares") in by_quarter[quarter]["holdings"]:
        count += 1
        quarter = previous_quarter(quarter)
    return count


def percentile(values, p):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(p * len(ordered)))]


def unusual_moves(rows, value_now, past_sizes, past_quarters):
    """
    Moves that are big FOR THIS FUND: larger than 95% of its own past moves, and at least 1% of its
    reported value. Needs 8 earlier quarters, otherwise there is no "normal" to compare with.
    """
    if past_quarters < 8 or not past_sizes or not value_now:
        return None
    bar = max(percentile(past_sizes, 0.95), 0.01)
    return [r for r in rows if r["kind"] == "shares" and r["status"] in ("new", "added", "trimmed", "sold")
            and abs(r["trade"] or 0) / value_now >= bar]


# ---------- facts about the whole group ----------

def group_rankings(fund_rows, limit=15):
    """
    Rank stocks by HOW MANY FUNDS acted, not by dollars, so one giant fund can't decide the list.
    "Bought" and "sold" use buyers minus sellers: 3 buyers and 4 sellers is not a popular purchase.
    fund_rows is {fund_id: rows from compare()}.
    """
    stocks = {}
    for fund, rows in fund_rows.items():
        for r in rows:
            if r["kind"] != "shares":
                continue
            s = stocks.setdefault(r["cusip"], {"cusip": r["cusip"], "name": r["name"], "buyers": [],
                                               "sellers": [], "new": [], "holders": [], "size": 0})
            s["size"] += abs(r["trade"] or 0) if r["status"] not in ("held", "first") else 0
            if r["status"] != "sold":
                s["holders"].append(fund)
            if r["status"] in ("new", "added"):
                s["buyers"].append(fund)
            if r["status"] == "new":
                s["new"].append(fund)
            if r["status"] in ("trimmed", "sold"):
                s["sellers"].append(fund)

    def ranked(score):
        chosen = [s for s in stocks.values() if score(s) > 0]
        return sorted(chosen, key=lambda s: (-score(s), -s["size"], s["name"]))[:limit]

    net = lambda s: len(s["buyers"]) - len(s["sellers"])
    return {"bought": ranked(net), "sold": ranked(lambda s: -net(s)),
            "owned": ranked(lambda s: len(s["holders"])), "new": ranked(lambda s: len(s["new"]))}
