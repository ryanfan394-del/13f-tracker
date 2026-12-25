const TABS = {overview: "Overview", positions: "Positions", changes: "Changes", history: "History", source: "Source"};

// Plain sentences built from numbers Python already worked out. Facts only: no guesses about why.
function insights(now, before, rows) {
  const shares = rows.filter(r => r.kind === "shares"), out = [];
  const held = shares.filter(r => r.status !== "sold");
  out.push(`The 10 biggest stocks make up <b>${percent(now.top10)}</b> of its reported shares${before ? `, compared with ${percent(before.top10)} a quarter earlier` : ""}.`);
  if (now.compared) {
    out.push(`It opened ${plural(now.new, "position")}, added to ${now.added}, trimmed ${now.trimmed} and sold out of ${now.sold}.`);
    const moves = shares.filter(r => r.trade && !["held", "first"].includes(r.status));
    const buy = moves.filter(r => r.trade > 0).sort((a, b) => b.trade - a.trade)[0];
    const sale = moves.filter(r => r.trade < 0).sort((a, b) => a.trade - b.trade)[0];
    if (buy) out.push(`Its biggest purchase was ${stockLink(buy)}, about ${money(buy.trade)} at the quarter-end price.`);
    if (sale) out.push(`Its biggest sale was ${stockLink(sale)}, about ${money(sale.trade)}.`);
  } else {
    out.push("There is no earlier quarter to compare with, so nothing is marked as bought or sold.");
  }
  const longest = Math.max(0, ...held.map(r => r.held));
  if (longest >= 4) {
    const names = held.filter(r => r.held === longest);
    out.push(`Held longest: ${names.slice(0, 3).map(stockLink).join(", ")}${names.length > 3 ? ` and ${names.length - 3} more` : ""}, for at least ${longest} quarters in a row.`);
  }
  if (now.unusual?.length) out.push(`Unusually large for this fund: ${now.unusual.map(c => stockLink(rows.find(r => r.cusip === c && r.kind === "shares"))).join(", ")}.`);
  if (now.options) out.push(`It also reported options covering ${money(now.options)} of stock. That is the value of the stock, not what the options cost.`);
  if (held.some(r => r.own)) out.push("Its own stock is included, so the other weights look smaller than they would without it.");
  return out;
}

// The address says which fund and tab to show: fund.html#appaloosa-changes
function readAddress() {
  const [, id, tab] = location.hash.slice(1).match(/^(.*?)(?:-(overview|positions|changes|history|source))?$/);
  return {id, tab: tab ?? "overview"};
}

start(async () => {
  const fund = await getJSON(`funds/${readAddress().id}/index.json`), quarters = fund.history.map(h => h.quarter);
  document.title = `${fund.name} | 13F Tracker`;
  let quarter = quarters.at(-1), filter = "all", measure = "value";
  const stats = list => `<div class="stats">${list.map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`).join("")}</div>`;

  // Each tab is one function. It fills `box` with what that tab shows.
  const draw = {
    overview(box, {now, before, rows, held, notes}) {
      box.innerHTML = `${stats([[money(now.value), "US shares reported"], [now.positions.toLocaleString("en-US"), "stocks"], [percent(now.top10), "in the top 10"], [percent(now.turnover), "turnover this quarter"]])}
        <div class="tall">${strip(held.slice(0, 60), held.slice(60).reduce((sum, r) => sum + r.weight, 0))}</div>
        <p class="read note" id="read" aria-live="polite">Each block is a stock. Tap one to see it.<span class="tag"><span class="dot buy"></span>Bought</span><span class="tag"><span class="dot sell"></span>Sold some</span><span class="tag held"><span class="dot"></span>No change</span></p>
        <section><h2>What stands out</h2><ul class="points">${insights(now, before, rows).map(x => `<li>${x}</li>`).join("")}${noteList(notes)}</ul></section>
        ${fund.profile ? `<section><h2>About the fund</h2><p style="max-width:65ch">${esc(fund.profile.approach)} Founded in ${fund.profile.founded}, based in ${esc(fund.profile.base)}. <a href="${esc(fund.profile.url)}">${esc(fund.profile.source)}</a></p></section>` : ""}`;
      box.querySelector(".tall").onclick = e => {
        const c = e.target.closest("button.cell"), r = c && held.find(x => x.cusip === c.dataset.cusip);
        if (r) $("read").innerHTML = `${stockLink(r)}, ${percent(r.weight)} of the fund, ${money(r.value)}.${changeTag(r)}`;
      };
    },

    positions(box, {held, other}) {
      const most = held[0]?.weight || 1;
      box.innerHTML = `<div id="list"></div>${other.length ? `<section><h2>Options and debt</h2><p class="note">Kept apart from shares. An option's value here is the full value of the stock it covers.</p><div id="other"></div></section>` : ""}`;
      sortTable($("list"), [
        {key: "name", label: "Stock", html: r => `${stockLink(r)}<small>${[r.class !== "COM" && esc(r.class), r.own && "Its own stock", r.held > 1 && `Held ${r.held} quarters`].filter(Boolean).join(". ")}</small>`},
        {key: "weight", label: "Weight", html: r => `<i class="weight" style="width:${r.weight / most * 120}px"></i>${percent(r.weight)}`},
        {key: "value", label: "Value", html: r => money(r.value)},
        {key: "amount", label: "Shares", html: r => r.amount.toLocaleString("en-US")}], held, "weight");
      if (other.length) sortTable($("other"), [{key: "name", label: "On", html: r => esc(r.name)}, {key: "kind", label: "Type", html: r => r.kind}, {key: "value", label: "Value", html: r => money(r.value)}], other, "value");
    },

    changes(box, {now, rows}) {
      if (!now.compared) return void (box.innerHTML = "<p>There is no earlier quarter to compare with, so changes can't be shown.</p>");
      const moves = rows.filter(r => r.kind === "shares" && !["held", "first"].includes(r.status)).map(r => ({...r, size: Math.abs(r.trade)}));
      const names = {all: "All", new: "New", added: "Added", trimmed: "Trimmed", sold: "Sold"}, some = k => k === "all" ? moves : moves.filter(r => r.status === k);
      box.innerHTML = `<div class="controls"><div id="kinds"></div></div><div id="list"></div><p class="note" style="margin-top:14px">Size is an estimate that uses the quarter-end price.</p>`;
      const list = () => sortTable($("list"), [
        {key: "name", label: "Stock", html: r => `${stockLink(r)}<small>${!r.same_issuer ? "" : r.status === "new" ? "Owned last quarter under another ID, so this may not be a real purchase" : "Still owned under another ID, so this may not be a real sale"}</small>`},
        {key: "change", label: "Change", html: changeTag}, {key: "size", label: "Size", html: r => money(r.size)},
        {key: "weight", label: "Weight", html: r => r.status === "sold" ? "–" : percent(r.weight)}], some(filter), "size");
      segmented($("kinds"), Object.fromEntries(Object.entries(names).filter(([k]) => some(k).length).map(([k, t]) => [k, `${t} ${some(k).length}`])), filter, v => { filter = v; list(); });
      list();
    },

    history(box) {
      const M = {value: ["Size", money], positions: ["Stocks", n => n.toLocaleString("en-US")], top10: ["Top 10", percent], turnover: ["Turnover", percent]};
      box.innerHTML = `<div class="controls"><div id="kinds"></div></div><div class="bars" id="bars"></div><p class="ends"><span>${quarterName(quarters[0])}</span><span id="read" aria-live="polite"></span></p><div id="list"></div>`;
      const bars = () => {
        const [name, write] = M[measure], most = Math.max(...fund.history.map(h => h[measure] ?? 0)), say = h => `${quarterName(h.quarter)}: ${write(h[measure] ?? null)}`;
        $("bars").innerHTML = fund.history.map(h => `<button data-q="${h.quarter}" aria-pressed="${h.quarter === quarter}" title="${say(h)}" aria-label="${name}, ${say(h)}"><i style="height:${(h[measure] ?? 0) / most * 100}%"></i></button>`).join("");
        $("read").textContent = say(fund.history.find(h => h.quarter === quarter));
      };
      segmented($("kinds"), Object.fromEntries(Object.entries(M).map(([k, [t]]) => [k, t])), measure, v => { measure = v; bars(); });
      $("bars").onclick = e => { const b = e.target.closest("button"); if (b) { quarter = b.dataset.q; show(); } };
      bars();
      sortTable($("list"), [{key: "quarter", label: "Quarter", html: h => quarterName(h.quarter)}, ...Object.entries(M).map(([key, [label, write]]) => ({key, label, html: h => h[key] == null ? "–" : write(h[key])}))], fund.history, "quarter", true);
    },

    source(box, {now, notes}) {
      box.innerHTML = `<section style="margin-top:8px"><h2>${quarterName(quarter)} holdings</h2><ul class="points">
          <li>From the 13F filed on ${dateName(now.filed)}. <a href="${esc(now.link)}">Open the filing on sec.gov</a></li><li>SEC filing number ${esc(now.accession)}</li>
          ${now.notes.map(n => `<li>${esc(n)}</li>`).join("")}${noteList(notes)}</ul></section>
        ${fund.profile ? `<section><h2>Background</h2><p style="max-width:65ch">Founding year, city and approach come from <a href="${esc(fund.profile.url)}">${esc(fund.profile.source)}</a>, read on ${dateName(fund.profile.checked)}.</p></section>` : ""}
        <p class="go"><a href="sources.html">See every filing on this site</a></p>`;
    },
  };

  $("fund").innerHTML = `<div class="band">${seal(fund.id)}<div class="split"><div><h1>${esc(fund.name)}</h1><p class="lead">${esc(fund.manager)}</p></div><div id="quarter"></div></div></div><div class="page"><div class="controls"><nav class="seg" id="tabs" aria-label="${esc(fund.name)}"></nav></div><div id="box"></div></div>`;
  async function show() {
    const {tab} = readAddress(), i = quarters.indexOf(quarter), now = fund.history[i], rows = await getJSON(`funds/${fund.id}/${quarter}.json`);
    quarterPicker($("quarter"), quarters, quarter, q => { quarter = q; filter = "all"; show(); });
    $("tabs").innerHTML = Object.entries(TABS).map(([k, t]) => `<a href="#${fund.id}-${k}"${k === tab ? ' aria-current="page"' : ""}>${t}</a>`).join("");
    draw[tab]($("box"), {now, before: now.compared ? fund.history[i - 1] : null, rows, notes: fund.notes.filter(n => n.quarter === quarter),
      held: rows.filter(r => r.kind === "shares" && r.status !== "sold"), other: rows.filter(r => r.kind !== "shares" && r.status !== "sold")});
  }
  onhashchange = () => { if (readAddress().id !== fund.id) return location.reload(); filter = "all"; show(); };
  await show();
});
