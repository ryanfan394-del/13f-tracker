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
from math import log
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


def scale_fix(holdings, typical_prices):
    """
    A second check on thousands and dollars, using the other funds. If a fund's prices are 1,000 times
    lower or higher than everyone else's for the same stocks, its values are in the wrong unit.
    Returns what to multiply the values by: 1, 1000 or 0.001.
    """
    ratios = [h["value"] / h["amount"] / typical_prices[cusip] for (cusip, kind), h in holdings.items()
              if kind == "shares" and h["amount"] > 0 and h["value"] > 0 and typical_prices.get(cusip)]
    if len(ratios) < 3:
        return 1
    typical = median(ratios)
    return 1000 if 0.0008 < typical < 0.00125 else 0.001 if 800 < typical < 1250 else 1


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

def note_split_signs(before, after, signs):
    """
    Add one fund's evidence to signs: {cusip: [(change in shares, change in price), one pair per fund]}.
    A 10-for-1 split shows up as shares x10 and price x0.1 at the same time.
    """
    for key, new in after.items():
        old = before.get(key)
        if key[1] == "shares" and old and min(old["amount"], new["amount"], old["value"], new["value"]) > 0:
            signs.setdefault(key[0], []).append(
                (new["amount"] / old["amount"], (new["value"] / new["amount"]) / (old["value"] / old["amount"])))


def split_in(pairs):
    """
    Did this stock split? pairs is every fund's (change in shares, change in price).
    Returns what to multiply old share counts by (4 for a 4-for-1, 0.1 for a 1-for-10), or None.

    The best clue is the funds that did nothing. In a normal quarter, even a terrible one, their share count
    stays where it was: x1. After a 4-for-1 split, the same quiet funds all sit at x4 and nobody is left at x1.
    The price has to agree too, by moving to about a quarter. Everyone sees the same price, so we take the middle one.
    """
    funds, shares, price = len(pairs), median(p[0] for p in pairs), median(p[1] for p in pairs)
    quiet = lambda level, room: sum(abs(p[0] / level - 1) < room for p in pairs)
    unmoved, found = quiet(1, 0.05), []
    for k in SPLIT_RATIOS:
        for factor in (k, 1 / k):
            fits = price * factor                                   # 1 means the price moved exactly as expected
            moved = quiet(factor, 0.05)
            if funds < 5:
                # Few funds, little evidence: most must land on the ratio exactly.
                ok = quiet(factor, 0.002) * 2 >= funds and (0.8 < fits < 1.25 if k < 4 else 0.5 < fits < 2)
            else:
                # The typical fund has to land near x k, quiet funds have to sit right on it, and hardly any may be left at x1.
                # Reverse splits nearly always get a new ID number, so one that keeps its ID needs twice the proof.
                proof = 2 if factor > 1 else 4
                close = 0.8 < shares / factor < 1.25 if k == 2 else 0.65 < shares / factor < 1.54
                window = (0.8, 1.2) if k == 2 else (0.7, 1.4) if k == 3 else (0.45, 2.2)
                ok = (close and window[0] < fits < window[1] and moved >= max(proof, funds * 0.02 * proof, proof * unmoved)
                      and quiet(factor, 0.01) >= max(1, funds * 0.01 * proof))
            if ok:
                found.append((quiet(factor, 0.02) * min(fits, 1 / fits), factor))
    return max(found)[1] if found else None


def find_splits(signs):
    """Every split in one quarter, as {cusip: what to multiply old share counts by}."""
    return {cusip: factor for cusip, pairs in signs.items() if (factor := split_in(pairs))}


def possible_missed_splits(signs, splits):
    """
    Stocks to check by hand: the price fell to 1/k and the typical holder's shares rose by roughly k,
    but there wasn't enough evidence to call it. It may be a split, or a real fall that funds bought. {cusip: k}
    """
    found = {}
    for cusip, pairs in signs.items():
        shares, price = median(p[0] for p in pairs), median(p[1] for p in pairs)
        k = next((k for k in SPLIT_RATIOS if 0.9 < price * k < 1.1 and 0.6 < shares / k < 1.4), None)
        if k and cusip not in splits:
            found[cusip] = k
    return found


# ---------- checking funds against each other ----------

def note_prices(prices, fund, holdings):
    """
    Value divided by shares should give the same quarter-end price in every fund's filing.
    Adds one fund's prices to `prices`, which is {cusip: {fund: price}}.
    """
    for (cusip, kind), h in holdings.items():
        if kind == "shares" and h["amount"] > 0 and h["value"] > 0:
            prices.setdefault(cusip, {})[fund] = h["value"] / h["amount"]


def price_disagreements(prices, limit=0.01):
    """Stocks where a fund's price is more than 1% from the typical one. Tiny prices are skipped: rounding."""
    out = []
    for cusip, by_fund in prices.items():
        if len(by_fund) < 2 or (middle := median(by_fund.values())) < 1:
            continue
        typical = middle if len(by_fund) > 2 else max(by_fund.values())
        for fund, p in by_fund.items():
            if abs(p / typical - 1) > limit:
                out.append({"cusip": cusip, "fund": fund, "price": p, "typical": typical})
    return out


# ---------- what changed ----------

def company_marks(holdings, others):
    """
    What identifies the companies in `holdings` that are not in `others`. The first 6 characters of a stock's
    ID name the company. IDs can change, so keep names too.
    """
    return {mark for key, h in holdings.items() if h["kind"] == "shares" and key not in others for mark in (h["cusip"][:6], h["name"].upper())}


def same_company(h, marks):
    return h["kind"] == "shares" and (h["cusip"][:6] in marks or h["name"].upper() in marks)


def compare(before, after, splits=None):
    """
    List every position in `after`, plus the ones sold since `before`.
    `before` is None when there is no earlier quarter, so nothing can be called new.
    """
    splits = splits or {}
    total = shares_total(after)
    gone, came = company_marks(before or {}, after), company_marks(after, before or {})
    rows = []
    for key, h in after.items():
        price = h["value"] / h["amount"] if h["amount"] else None
        row = {**h, "price": price, "weight": h["value"] / total if total and h["kind"] == "shares" else None,
               "status": "first", "change": None, "trade": None, "before": 0, "same_issuer": False}
        if before is not None:
            old = before.get(key)
            if old is None:
                row.update(status="new", trade=h["value"], same_issuer=same_company(h, gone))
            else:
                old_amount = old["amount"] * splits.get(h["cusip"], 1)
                moved = h["amount"] - old_amount
                change = moved / old_amount if old_amount else None
                status = "held"
                if change is not None and abs(change) >= SMALL_CHANGE:
                    status = "added" if change > 0 else "trimmed"
                row.update(status=status, change=change, before=old_amount, trade=moved * price if price else None)
        rows.append(row)

    for key, old in (before or {}).items():
        if key not in after:
            price = old["value"] / old["amount"] if old["amount"] else None
            rows.append({**old, "value": 0, "amount": 0, "price": price, "weight": 0 if old["kind"] == "shares" else None,
                         "status": "sold", "change": -1, "trade": -old["value"], "before": old["amount"],
                         "same_issuer": same_company(old, came)})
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


def next_streaks(streaks, holdings):
    """How many quarters in a row each stock has been held. Pass {} after a missing quarter to start again."""
    return {cusip: streaks.get(cusip, 0) + 1 for cusip, kind in holdings if kind == "shares"}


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

def count_fund(tally, rows):
    """
    Add one fund's quarter to the group's tally, which is {cusip: counts}.
    We count funds one at a time, so we never need all 600 in memory together.
    """
    for r in rows:
        if r["kind"] != "shares":
            continue
        t = tally.setdefault(r["cusip"], {"buyers": 0, "sellers": 0, "new": 0, "owners": 0, "value": 0, "size": 0})
        t["owners"] += r["status"] != "sold"
        t["value"] += r["value"]
        if r["same_issuer"]:
            continue                    # the stock's ID changed, so nobody really bought or sold
        t["buyers"] += r["status"] in ("new", "added")
        t["sellers"] += r["status"] in ("trimmed", "sold")
        t["new"] += r["status"] == "new"
        t["size"] += abs(r["trade"] or 0) if r["status"] not in ("held", "first") else 0


def rankings(tally, skip=(), limit=15):
    """
    Rank stocks by HOW MANY FUNDS acted, not by dollars, so one giant fund can't decide the list.
    "Bought" and "sold" use buyers minus sellers: 3 buyers and 4 sellers is not a popular purchase.
    `skip` holds spin-offs: funds were handed those shares, they didn't buy them.
    """
    def ranked(score):
        chosen = [(c, t) for c, t in tally.items() if score(t) > 0 and c not in skip]
        return [c for c, t in sorted(chosen, key=lambda x: (-score(x[1]), -x[1]["size"], x[0]))[:limit]]

    net = lambda t: t["buyers"] - t["sellers"]
    return {"bought": ranked(net), "sold": ranked(lambda t: -net(t)),
            "owned": ranked(lambda t: t["owners"]), "new": ranked(lambda t: t["new"])}


def net_bought(rows, value_before, value_now):
    """Everything bought minus everything sold, as a share of the fund's average size. +0.1 means it added 10%."""
    average = (value_before + value_now) / 2
    return sum(r["trade"] or 0 for r in rows if r["kind"] == "shares") / average if average else None


def style_of(positions, turnovers):
    """
    Stock pickers hold few stocks and keep most of them. Trading-heavy funds hold hundreds, or replace
    more than half of what they own in a normal quarter, so their moves say little about any one stock.
    One busy quarter proves nothing, so turnover only counts once there are four to look at.
    """
    if positions >= 150 or (len(turnovers) >= 4 and median(turnovers) > 0.5):
        return "trading-heavy"
    return "stock-picker"
