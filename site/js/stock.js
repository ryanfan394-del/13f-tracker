if (!at.get("s") && location.hash) {     // old links
  leaving = true;
  location.replace(`stock.html?s=${encodeURIComponent(location.hash.slice(1))}`);
}

start(async () => {
  const id = at.get("s"), [stock, all] = await Promise.all([getJSON(`stocks/${id}.json`), getFunds()]);
  document.title = `${stock.name}, ${meta.site}`;
  const last = meta.quarters.length - 1;
  // One line per fund for this quarter, then one line per quarter for the stock.
  const funds = stock.now.map(([n, s, change, weight, value, amount, held]) => ({...all[n], status: STATUS[s], change, weight, value, amount, held}));
  const totals = stock.totals.map(([i, owners, buyers, sellers, value, price]) => ({i, quarter: meta.quarters[i], owners, buyers, sellers, value, price}));
  const now = totals.find(t => t.i === last), before = totals.find(t => t.i === last - 1), owners = funds.filter(f => f.status !== "sold");
  const dollars = p => `$${p.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
  const top = [[count(owners.length), `fund${owners.length === 1 ? "" : "s"} own${owners.length === 1 ? "s" : ""} it`], owners.length && [money(now.value), "held between them"],
    now && [`${now.buyers} to ${now.sellers}`, "buyers to sellers"], now?.price && [dollars(now.price), `price at the end of ${quarterName(latest)}`], before?.price && [dollars(before.price), "a quarter earlier, not adjusted for splits"]].filter(Boolean);
  let filter = "all", measure = "owners";

  $("stock").innerHTML = `<div class="head"><h1>${esc(stock.name)}</h1><p class="lead">${stock.ticker ? `${esc(stock.ticker)}. ` : ""}${quarterName(latest)} filings</p></div>
    <div class="stats">${top.map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`).join("")}</div>
    ${stock.notes.length ? `<ul class="points">${noteList(stock.notes)}</ul>` : ""}
    <section><div class="split" style="margin-bottom:16px"><h2>What each fund did</h2><div id="kinds"></div></div><div id="list"></div></section>
    ${totals.length > 1 ? `<section><div class="split" style="margin-bottom:16px"><h2>Over time</h2><div id="measures"></div></div><div id="bars"></div></section>` : ""}
    <section id="weights"><h2>Share of each fund over time</h2><div class="many" id="many"></div></section>`;

  // What each fund did this quarter
  const some = k => funds.filter(f => k === "all" || (k === "held" ? !SIDE[f.status] : SIDE[f.status] === k));
  const list = () => funds.length ? sortTable($("list"), [
    {key: "name", label: "Fund", html: f => `${fundLink(f)}<small>${f.heavy ? "Trading-heavy" : ""}</small>`}, {key: "change", label: "Change", html: changeTag},
    {key: "weight", label: "Weight", html: f => f.status === "sold" ? "–" : percent(f.weight)}, {key: "value", label: "Value", wide: true, html: f => f.status === "sold" ? "–" : money(f.value)},
    {key: "held", label: "Quarters held", wide: true, html: f => f.held || "–"}], some(filter), "weight") : $("list").innerHTML = `<p>No tracked fund reported this stock in ${quarterName(latest)}.</p>`;
  segmented($("kinds"), Object.fromEntries([["all", "All"], ["buy", "Bought"], ["sell", "Sold"], ["held", "No change"]].filter(([k]) => some(k).length).map(([k, t]) => [k, `${t} ${count(some(k).length)}`])), filter, v => { filter = v; list(); });
  list();

  // The stock itself, quarter by quarter
  if (totals.length > 1) {
    const M = {owners: ["Owners", n => plural(n, "fund")], value: ["Value held", money]}, by = Object.fromEntries(totals.map(t => [t.i, t]));
    const bars = () => timeline($("bars"), meta.quarters.map((q, i) => ({value: by[i]?.[measure], label: `${quarterName(q)}: ${by[i] ? M[measure][1](by[i][measure]) : "not held"}`})), last, `${M[measure][0]} by quarter`);
    segmented($("measures"), {owners: "Owners", value: "Value held"}, measure, v => { measure = v; bars(); });
    bars();
  }

  // How big it was inside each fund. For stocks with many owners this is a second file, loaded when you scroll near it.
  async function weights() {
    const history = stock.history ?? await getJSON(`stocks/${id}-history.json`);
    const lines = Object.entries(history).map(([n, l]) => { const w = Object.fromEntries(l.map(([i, weight]) => [i, weight / 1e4])); return {f: all[n], w, now: w[last] ?? 0, most: Math.max(...Object.values(w))}; })
      .sort((a, b) => b.now - a.now || b.most - a.most);
    const most = Math.max(...lines.slice(0, 24).map(l => l.most)) || 1, box = $("many");
    box.innerHTML = lines.slice(0, 24).map(({f, w, now}) => `<div><p class="ends" style="margin:0 0 6px">${fundLink(f)}<span>${now ? percent(now) : "Not held now"}</span></p>
      <div class="bars small" role="img" aria-label="${esc(f.name)}: ${now ? percent(now) : "not held"} in ${quarterName(latest)}">${meta.quarters.map((q, i) => `<span class="${i === last ? "last" : ""}" title="${quarterName(q)}: ${percent(w[i] ?? 0)}">${w[i] ? `<i style="height:${w[i] / most * 100}%"></i>` : ""}</span>`).join("")}</div></div>`).join("");
    box.insertAdjacentHTML("beforebegin", `<p class="note" style="margin-bottom:20px">${lines.length > 24 ? `The 24 funds with the most in it, out of ${count(lines.length)}. ` : ""}${quarterName(meta.quarters[0])} to ${quarterName(latest)}. All bars use the same scale, and the tallest is ${percent(most)}.</p>`);
  }
  if (stock.history) weights();
  else new IntersectionObserver((seen, watcher) => { if (seen.some(s => s.isIntersecting)) { watcher.disconnect(); weights(); } }, {rootMargin: "600px"}).observe($("weights"));
});
