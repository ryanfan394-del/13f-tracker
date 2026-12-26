"""
The last step: turn the pages in site/ into the finished site in public/.

Why not publish site/ as it is? Speed. A page normally asks for its HTML, then its styles, then its scripts,
then its data, and each trip takes time on a phone. Here the styles and the page's own data are written straight
into the HTML, so the first download already has everything needed to show the page.

Each page in site/ starts with one line:  <!-- title | description | data files to include -->
"""
import hashlib, html, json, re, shutil
from pathlib import Path

ROOT = Path(__file__).parent.parent
SITE, PUBLIC = ROOT / "site", ROOT / "public"
NAME = "The Long Book"      # the site's name. Change it here and it changes everywhere.
MAIN = [("index.html", "Home", "home"), ("quarter.html", "Quarter", "quarter"), ("funds.html", "Funds", "funds"), ("stocks.html", "Stocks", "stocks")]
DATA = [("sources.html", "Sources", "Where every number comes from"), ("updates.html", "Updates", "When new filings arrive"), ("method.html", "Method", "How each number is worked out")]
PARENT = {"fund.html": "funds.html", "stock.html": "stocks.html"}
# Pages whose data depends on the address. This starts the download before the scripts have even arrived.
EARLY = {"fund.html": ("f", "funds"), "stock.html": ("s", "stocks")}


def smaller(text):
    """Drop comments and indents. Browsers don't need them."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("//"))


def icons():
    """The icons are drawn in common.js. Read them from there so they exist in one place."""
    found = re.search(r"const PATHS = \{(.*?)\};", (SITE / "js" / "common.js").read_text(), re.S)[1]
    return {name: f'<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="{d}"/></svg>' for name, d in re.findall(r'(\w+): "([^"]+)"', found)}


def inside(data_file):
    """A data file written into the page. '</' is escaped so text from a filing can never end the script tag."""
    text = (SITE / "data" / data_file).read_text().replace("</", "<\\/")
    return f'<script type="application/json" data-file="{data_file}">{text}</script>'


def headline(top):
    """Only name a winner when it leads by at least three funds and nobody ties with it."""
    net = lambda s: abs(s[3] - s[4]) if s else 0
    first, second = lambda name: next(iter(top[name]), None), lambda name: next(iter(top[name][1:]), None)
    for name, word in (("bought", "buyers"), ("sold", "sellers")):
        s = first(name)
        if net(s) > 2 and net(s) > net(second(name)):
            return f"{short(s[1])} drew the most {word}", f"{s[3] or 'No'} stock picker{'' if s[3] == 1 else 's'} bought it and {s[4] or 'none'} sold it"
    return "What hedge funds just bought and sold", "No single stock stood out"


def short(name):
    return re.sub(r" (Inc\.?|Corp|Corporation|Ltd|Com Inc|Com)$", "", re.sub(r" \(.*\)$", "", name))


def publish():
    if PUBLIC.exists():
        shutil.rmtree(PUBLIC)
    PUBLIC.mkdir()
    # Hard links take no extra space. They matter with 50,000 data files.
    shutil.copytree(SITE / "data", PUBLIC / "data", copy_function=lambda a, b: Path(b).hardlink_to(a))
    shutil.copytree(SITE / "fonts", PUBLIC / "fonts")
    (PUBLIC / "js").mkdir()
    scripts = {}
    for path in (SITE / "js").glob("*.js"):
        text = smaller(path.read_text())
        # The name changes when the code does, so nobody is left with an old copy.
        scripts[path.stem] = f"js/{path.stem}-{hashlib.sha256(text.encode()).hexdigest()[:8]}.js"
        (PUBLIC / scripts[path.stem]).write_text(text)

    frame, style, icon = (SITE / "frame.html").read_text(), smaller((SITE / "style.css").read_text()), icons()
    meta = json.loads((SITE / "data" / "meta.json").read_text())
    meta["site"] = NAME
    meta["v"] = hashlib.sha256((SITE / "data" / "home.json").read_bytes() + (SITE / "data" / "funds.json").read_bytes()).hexdigest()[:8]
    home = json.loads((SITE / "data" / "home.json").read_text())
    title, detail = headline(home)
    q = meta["quarters"][-1]
    words = {"headline": title, "detail": detail, "quarter": f"Q{q[5]} {q[:4]}", "reported": f"{home['everyone']:,}", "tracked": f"{meta['tracked']:,}", "active": f"{meta['active']:,}", "stocks": f"{meta['stocks']:,}", "years": max(1, round((len(meta["quarters"]) - 1) / 4))}
    notice = f'<p id="notice">Starter data: {meta["tracked"]} funds and {len(meta["quarters"])} quarters, all from real filings. <a href="sources.html#missing">What\'s missing</a></p>\n' if meta["sample"] else ""

    for page in SITE.glob("*.html"):
        if page.name == "frame.html":
            continue
        first, body = page.read_text().split("\n", 1)
        name, about, files = [x.strip() for x in first.removeprefix("<!--").removesuffix("-->").split("|")]
        here = PARENT.get(page.name, page.name)
        now = lambda f: ' aria-current="page"' if f == here else ""
        links = lambda items, inner: "".join(f'<a href="{f}"{now(f)}>{inner(f, t, x)}</a>' for f, t, x in items)
        early = ""
        if page.name in EARLY:
            key, folder = EARLY[page.name]
            early = f'<script>{{const id=new URLSearchParams(location.search).get("{key}");if(/^[\\w-]+$/.test(id))early={{["{folder}/"+id+".json"]:fetch("data/{folder}/"+id+".json?v={meta["v"]}")}}}}</script>\n'
        parts = {"site": NAME, "title": name.replace("{site}", NAME), "about": html.escape(about), "style": style, "early": early, "meta": json.dumps(meta, separators=(",", ":")).replace("</", "<\\/"),
                 "scripts": "\n".join(f'<script defer src="{scripts[s]}"></script>' for s in ("common", page.stem) if s in scripts),
                 "name": page.stem, "main_links": links(MAIN, lambda f, t, x: t), "data_links": links(DATA, lambda f, t, x: t),
                 "bar_links": links(MAIN, lambda f, t, x: icon[x] + t), "menu_links": links(DATA, lambda f, t, x: f"{t}<small>{x}</small>"),
                 "more_now": ' aria-current="true"' if here in [d[0] for d in DATA] else "", "notice": notice,
                 "search_icon": icon["search"], "more_icon": icon["more"], "close_icon": icon["close"], "data": "\n".join(inside(f) for f in files.split())}
        for key, value in words.items():
            body = body.replace("{" + key + "}", html.escape(str(value)))
        body = body.replace("{search_icon}", icon["search"])
        # One pass, so a filing that happens to contain "{title}" is left alone.
        text = re.sub(r"\{(\w+)\}", lambda m: str({**parts, "body": body}.get(m[1], m[0])), frame)
        (PUBLIC / page.name).write_text(text)
    print(f"Published {sum(1 for p in PUBLIC.rglob('*') if p.is_file()):,} files to public/")
