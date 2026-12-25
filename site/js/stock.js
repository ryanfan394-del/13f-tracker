start(async meta => {
  const stock = await getJSON(`stocks/${location.hash.slice(1)}.json`);
  document.title = `${stock.name} | 13F Tracker`;
  const latest = meta.quarters.at(-1), previous = meta.quarters.at(-2), names = Object.fromEntries(meta.funds.map(f => [f.id, f.name]));
  // Each history entry is [quarter, shares, value, weight, status, change].
  const funds = Object.entries(stock.funds).map(([id, list]) => {
    const [q, amount, value, weight, status, change] = list.at(-1);
    return {id, name: names[id], list, amount, value, weight, status, change, now: q === latest, current: q === latest && status !== "sold"};
  }).sort((a, b) => b.weight - a.weight);
  const owners = funds.filter(f => f.current), top = Math.max(...funds.flatMap(f => f.list.map(x => x[3] ?? 0)), 0.0001);
  const price = q => stock.prices[q] ? `$${stock.prices[q].toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2})}` : null;
  const stats = [[owners.length, `tracked fund${owners.length === 1 ? "" : "s"} own it`], owners.length && [money(owners.reduce((sum, f) => sum + f.value, 0)), "held between them"],
    price(latest) && [price(latest), `price at the end of ${quarterName(latest)}`], previous && price(previous) && [price(previous), "a quarter earlier, not adjusted for splits"]].filter(Boolean);

  $("stock").innerHTML = `<div class="band">${seal(stock.cusip)}<h1>${esc(stock.name)}</h1><p class="lead">${stock.ticker ? `${esc(stock.ticker)}. ` : ""}${quarterName(latest)} filings</p></div><div class="page">
    <div class="stats" style="margin-bottom:40px">${stats.map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`).join("")}</div>
    ${stock.notes.length ? `<ul class="points">${noteList(stock.notes)}</ul>` : ""}
    <section><h2>What each fund did</h2><div id="list"></div></section>
    <section><h2>Share of each fund over time</h2><p class="note">All bars use the same scale. The tallest is ${percent(top)}.</p>
    ${funds.map(f => { const w = Object.fromEntries(f.list.map(x => [x[0], x[3] ?? 0])); return `<p class="ends" style="margin:20px 0 6px"><a href="fund.html#${f.id}">${esc(f.name)}</a><span>${f.current ? percent(f.weight) : "Not held now"}</span></p>
      <div class="bars small" role="img" aria-label="${esc(f.name)}: ${f.list.map(x => `${quarterName(x[0])} ${percent(x[3])}`).join(", ")}">${meta.quarters.map(q => `<span title="${quarterName(q)}: ${percent(w[q] ?? 0)}">${w[q] ? `<i style="height:${w[q] / top * 100}%"></i>` : ""}</span>`).join("")}</div>`; }).join("")}
    <p class="ends"><span>${quarterName(meta.quarters[0])} to ${quarterName(latest)}</span></p></section></div>`;
  sortTable($("list"), [
    {key: "name", label: "Fund", html: f => `<a href="fund.html#${f.id}">${esc(f.name)}</a>`},
    {key: "change", label: "Change", html: f => f.now ? changeTag(f) : `<span class="tag held">Sold earlier</span>`},
    {key: "weight", label: "Weight", html: f => f.current ? percent(f.weight) : "–"}, {key: "value", label: "Value", html: f => f.current ? money(f.value) : "–"}], funds, "weight");
});
onhashchange = () => location.reload();
