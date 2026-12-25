start(async meta => {
  const names = Object.fromEntries(meta.funds.map(f => [f.id, f.name]));
  const LISTS = {bought: "Bought", sold: "Sold", owned: "Owned", new: "New"};
  // Ranked by how many funds acted, not by dollars.
  let quarter = meta.quarters.at(-1), list = remember("list") ?? "bought", g;

  function draw() {
    const stocks = g[list], most = Math.max(1, ...stocks.flatMap(x => [x.buyers.length, x.sellers.length]));
    const count = x => list === "owned" ? `${plural(x.holders.length, "owner")}` : list === "new" ? `${plural(x.new.length, "new owner")}` : `${x.buyers.length} bought, ${x.sellers.length} sold`;
    $("list").innerHTML = stocks.length ? stocks.map(x => `<details data-cusip="${esc(x.cusip)}"><summary><span>${esc(x.name)}${x.ticker ? " " + esc(x.ticker) : ""}</span>${tug(x.buyers.length, x.sellers.length, most)}<span class="count">${count(x)}</span>${icon("down")}</summary><div></div></details>`).join("")
      : `<p class="note">${g.compared || list === "owned" ? "None this quarter." : "This is the first quarter we have, so there is nothing to compare it with."}</p>`;
  }

  // Opening a row loads what each fund did with that stock.
  $("list").addEventListener("toggle", async e => {
    const row = e.target, box = row.lastElementChild;
    if (!row.open || box.innerHTML) return;
    const stock = await getJSON(`stocks/${row.dataset.cusip}.json`);
    const moves = Object.entries(stock.funds).flatMap(([id, l]) => l.filter(x => x[0] === quarter).map(([, , , weight, status, change]) => ({id, weight, status, change}))).sort((a, b) => b.weight - a.weight);
    box.innerHTML = `<ul class="who">${moves.map(m => `<li><a href="fund.html#${m.id}">${esc(names[m.id])}</a>${changeTag(m)}<span>${m.status === "sold" ? "–" : percent(m.weight)}</span></li>`).join("")}</ul><p class="note">The last number is the stock's share of that fund. <a href="stock.html#${esc(stock.cusip)}">Open ${esc(shortName(stock.name))}</a></p>`;
  }, true);

  async function show() {
    g = (await getJSON(`home/${quarter}.json`))[$("all").checked ? "all" : "pickers"];
    // Only name a winner when it leads by at least three funds and nobody ties with it.
    const net = x => x ? Math.abs(x.buyers.length - x.sellers.length) : 0;
    const clear = l => net(l[0]) > 2 && net(l[0]) > net(l[1]);
    $("headline").textContent = clear(g.bought) ? `${shortName(g.bought[0].name)} drew the most buyers` : clear(g.sold) ? `${shortName(g.sold[0].name)} drew the most sellers` : `What hedge funds did in ${quarterName(quarter)}`;
    $("intro").textContent = `${quarterName(quarter)} filings from ${g.reported} of ${g.tracked} funds. Each fund counts once, whatever its size.`;
    draw();
  }
  quarterPicker($("quarter"), meta.quarters, quarter, q => { quarter = q; show(); });
  segmented($("lists"), LISTS, list, v => { list = v; remember("list", v); draw(); });
  $("all").onchange = show;
  await show();
});
