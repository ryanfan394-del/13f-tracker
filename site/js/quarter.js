start(async () => {
  const LISTS = {bought: "Bought", sold: "Sold", owned: "Owned", new: "New"};
  let quarter = meta.quarters.includes(at.get("q")) ? at.get("q") : latest, list = remember("list") ?? "bought", g;

  function draw() {
    const stocks = g[list].map(toRanked), most = longest(stocks);
    const words = s => list === "owned" ? plural(s.owners, "owner") : list === "new" ? plural(s.opened, "new owner") : `${s.buyers} bought, ${s.sellers} sold`;
    $("list").innerHTML = stocks.length ? stocks.map(s => `<details data-cusip="${esc(s.cusip)}"><summary><span>${esc(s.name)}${s.ticker ? " " + esc(s.ticker) : ""}</span>${tug(s, most)}<span class="count">${words(s)}</span>${icon("down")}</summary><div></div></details>`).join("")
      : `<p class="note">${g.compared || list === "owned" ? "None this quarter." : "This is the first quarter here, so there is nothing to compare it with."}</p>`;
  }

  // Opening a row loads what each fund did with that stock.
  $("list").addEventListener("toggle", async e => {
    const row = e.target, box = row.lastElementChild;
    if (!row.open || box.innerHTML) return;
    const [stock, funds] = await Promise.all([getJSON(`stocks/${row.dataset.cusip}.json`), getFunds()]), here = meta.quarters.indexOf(quarter);
    const history = stock.history ?? await getJSON(`stocks/${row.dataset.cusip}-history.json`);
    const moves = Object.entries(history).flatMap(([n, l]) => l.filter(x => x[0] === here).map(([, weight, s, change]) => ({f: funds[n], weight: weight / 1e4, status: STATUS[s], change})))
      .filter(m => $("all").checked || !m.f.heavy).sort((a, b) => b.weight - a.weight);
    const line = m => `<li>${fundLink(m.f)}${changeTag(m)}<span>${m.status === "sold" ? "–" : percent(m.weight)}</span></li>`;
    box.innerHTML = `<ul class="who">${moves.slice(0, 60).map(line).join("")}</ul><p class="note" style="margin-top:12px">${moves.length > 60 ? `The 60 funds with the most in it, out of ${count(moves.length)}. ` : ""}The last number is the stock's share of that fund. <a href="stock.html?s=${esc(stock.cusip)}">Open ${esc(shortName(stock.name))}</a></p>`;
  }, true);

  async function show() {
    g = (await getJSON(`quarters/${quarter}.json`))[$("all").checked ? "all" : "pickers"];
    // Only name a winner when it leads by at least three funds and nobody ties with it.
    const top = l => l.slice(0, 2).map(toRanked).map(s => Math.abs(s.buyers - s.sellers)), clear = l => { const [a = 0, b = 0] = top(l); return a > 2 && a > b; };
    $("headline").textContent = clear(g.bought) ? `${shortName(g.bought[0][1])} drew the most buyers` : clear(g.sold) ? `${shortName(g.sold[0][1])} drew the most sellers` : `What hedge funds did in ${quarterName(quarter)}`;
    $("intro").textContent = `${quarterName(quarter)} filings from ${count(g.reported)} of ${count(g.tracked)} ${$("all").checked ? "funds" : "stock pickers"}. Each fund counts once, whatever its size.`;
    draw();
  }
  quarterPicker($("quarter"), meta.quarters, quarter, q => { quarter = q; history.replaceState(null, "", `?q=${q}`); show(); });
  segmented($("lists"), LISTS, list, v => { list = v; remember("list", v); draw(); });
  $("all").onchange = show;
  await show();
});
