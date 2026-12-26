const TABS = {overview: "Overview", positions: "Positions", changes: "Changes", history: "History", source: "Source"};

// Old links looked like fund.html#appaloosa-changes. Send them to fund.html?f=appaloosa#changes
if (!at.get("f") && location.hash) {
  const [, id, tab] = location.hash.slice(1).match(/^(.*?)(?:-(overview|positions|changes|history|source))?$/);
  leaving = true;
  location.replace(`fund.html?f=${encodeURIComponent(id)}${tab ? "#" + tab : ""}`);
}

// A row is [stock number, kind, status, shares, value, shares before (adjusted for splits), quarters held, flags].
// Zeros at the end are left out. For something sold, the value is what it was worth a quarter earlier.
function readRow([n, kind, status = 0, amount = 0, value = 0, before = 0, held = 0, flags = 0], stocks, total) {
  const [cusip, name, ticker, type] = stocks[n], s = STATUS[status], sold = s === "sold";
  return {n, cusip, name, ticker, class: type, kind: KIND[kind], status: s, amount, held, own: !!(flags & 1), same_issuer: !!(flags & 2),
    value: sold ? 0 : value, weight: kind ? null : sold ? 0 : value / total,
    change: s === "new" || s === "first" || !before ? null : amount / before - 1,
    trade: sold ? -value : s === "new" ? value : s === "first" || !amount ? 0 : (amount - before) * value / amount};
}

// Plain sentences built from the numbers. Facts only: no guesses about why.
function insights(now, before, rows) {
  const shares = rows.filter(r => r.kind === "shares"), out = [];
  const held = shares.filter(r => r.status !== "sold");
  out.push(`The 10 biggest stocks make up <b>${percent(now.top10)}</b> of its reported shares${before ? `, compared with ${percent(before.top10)} a quarter earlier` : ""}.`);
  if (now.compared) {
    out.push(`It opened ${plural(now.new, "position")}, added to ${count(now.added)}, trimmed ${count(now.trimmed)} and sold out of ${count(now.sold)}.`);
    const moves = shares.filter(r => r.trade && !["held", "first"].includes(r.status)).sort((a, b) => b.trade - a.trade), buy = moves[0], sale = moves.at(-1);
    if (buy?.trade > 0) out.push(`Its biggest purchase was ${stockLink(buy)}, about ${money(buy.trade)} at the quarter-end price.`);
    if (sale?.trade < 0) out.push(`Its biggest sale was ${stockLink(sale)}, about ${money(sale.trade)}.`);
  } else {
    out.push("There is no earlier quarter to compare with, so nothing is marked as bought or sold.");
  }
  const longest = held.reduce((most, r) => Math.max(most, r.held), 0);
  if (longest >= 4) {
    const names = held.filter(r => r.held === longest);
    out.push(`Held longest: ${names.slice(0, 3).map(stockLink).join(", ")}${names.length > 3 ? ` and ${count(names.length - 3)} more` : ""}, for at least ${longest} quarters in a row.`);
  }
  const unusual = (now.unusual ?? []).map(n => shares.find(r => r.n === n)).filter(Boolean);
  if (unusual.length) out.push(`Unusually large for this fund: ${unusual.slice(0, 5).map(stockLink).join(", ")}${unusual.length > 5 ? ` and ${unusual.length - 5} more` : ""}.`);
  if (now.options) out.push(`It also reported options covering ${money(now.options)} of stock. That is the value of the stock, not what the options cost.`);
  if (held.some(r => r.own)) out.push("Its own stock is included, so the other weights look smaller than they would without it.");
  return out;
}

const stats = list => `<div class="stats">${list.map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`).join("")}</div>`;

// The fund as one bar. flex-grow makes a 20% position 20% of the width. Small ones share the last block.
function strip(held) {
  const shown = held.filter((r, i) => i < 60 && r.weight > .003), rest = held.slice(shown.length), left = rest.reduce((sum, r) => sum + r.weight, 0);
  return `<div class="strip" id="strip">${shown.map((r, i) => `<button class="cell ${SIDE[r.status] ?? "held"}" style="flex-grow:${r.weight * 1000}" data-n="${r.n}" tabindex="${i ? -1 : 0}" aria-pressed="false" aria-label="${esc(`${r.name}, ${percent(r.weight)}, ${changeWords(r)}`)}"><span>${esc(shortName(r.name))}</span></button>`).join("")}${rest.length ? `<span class="cell rest held" style="flex-grow:${left * 1000}"><span>${count(rest.length)} smaller</span></span>` : ""}</div>`;
}

start(async () => {
  const fund = await getJSON(`funds/${at.get("f")}.json`), quarters = fund.history.map(h => h.quarter);
  document.title = `${fund.name}, ${meta.site}`;
  if (!quarters.length) {
    $("fund").innerHTML = `<div class="head"><h1>${esc(fund.name)}</h1><p class="lead">No filings loaded yet. They arrive with the first SEC download.</p></div>`;
    return;
  }
  let quarter = quarters.at(-1), filter = "all", measure = "value", stocks = fund.stocks;

  // The newest quarter came with the page. Older ones are separate, and may use stocks the fund no longer owns.
  async function getRows(q) {
    if (q === quarters.at(-1)) return fund.rows;
    const [rows, names] = await Promise.all([getJSON(`funds/${fund.id}/${q}.json`), fund.more ? getJSON(`funds/${fund.id}/names.json`) : []]);
    if (stocks === fund.stocks) stocks = fund.stocks.concat(names);
    return rows;
  }

  // Each tab is one function. It fills `box` with what that tab shows.
  const draw = {
    overview(box, {now, before, rows, held, notes}) {
      const p = fund.profile, facts = [
        fund.assets && `Its hedge funds held ${money(fund.assets)} in gross assets when it filed Form ADV on ${dateName(fund.adv_filed)}. That includes borrowed money. <a href="https://adviserinfo.sec.gov/firm/summary/${esc(fund.crd)}">See the firm on the SEC's site</a>`,
        p && `${esc(p.approach)} Founded in ${p.founded}, based in ${esc(p.base)}. <a href="${esc(p.url)}">${esc(p.source)}</a>`].filter(Boolean);
      box.innerHTML = `${stats([[money(now.value), "in US shares reported"], [count(now.positions), now.positions === 1 ? "stock" : "stocks"], [percent(now.top10), "in the 10 biggest"], [now.net == null ? "–" : signed(now.net), "bought minus sold"], [percent(now.turnover), "turnover"]])}
        ${strip(held)}
        <p class="read" id="read" aria-live="polite"><span>Each block is a stock. Tap one.</span><span class="mark buy">Bought</span><span class="mark sell">Sold some</span><span class="mark">No change</span></p>
        <div class="two"><section><h2>What stands out</h2><ul class="points">${insights(now, before, rows).map(x => `<li>${x}</li>`).join("")}${noteList(notes)}</ul></section>
        ${facts.length ? `<section><h2>About the fund</h2><ul class="points">${facts.map(x => `<li>${x}</li>`).join("")}</ul></section>` : ""}</div>`;
      const bar = $("strip"), pick = cell => {
        const r = held.find(x => x.n === +cell.dataset.n);
        bar.querySelectorAll("button").forEach(c => { c.setAttribute("aria-pressed", c === cell); c.tabIndex = c === cell ? 0 : -1; });
        $("read").innerHTML = `<span>${stockLink(r)}</span><span>${percent(r.weight)} of the fund</span><span>${money(r.value)}</span>${changeTag(r)}`;
      };
      bar.onclick = e => { const c = e.target.closest("button"); if (c) pick(c); };
      // Tab reaches the bar once. The arrow keys then move from block to block.
      bar.onkeydown = e => {
        const next = {ArrowRight: "nextElementSibling", ArrowLeft: "previousElementSibling"}[e.key], c = next && e.target[next];
        if (c?.matches("button")) { e.preventDefault(); pick(c); c.focus(); }
      };
    },

    positions(box, {held, other}) {
      const most = held[0]?.weight || 1;
      box.innerHTML = `<div id="list"></div>${other.length ? `<section><h2>Options and debt</h2><p class="note">Kept apart from shares. An option's value here is the full value of the stock it covers.</p><div id="other"></div></section>` : ""}`;
      sortTable($("list"), [
        {key: "name", label: "Stock", html: r => `${stockLink(r)}<small>${[r.class !== "COM" && esc(r.class), r.own && "Its own stock"].filter(Boolean).join(". ")}</small>`},
        {key: "weight", label: "Weight", html: r => `<i class="weight" style="width:${r.weight / most * 140}px"></i>${percent(r.weight)}`},
        {key: "value", label: "Value", html: r => money(r.value)},
        {key: "amount", label: "Shares", wide: true, html: r => count(r.amount)},
        {key: "held", label: "Quarters held", wide: true, html: r => r.held}], held, "weight");
      if (other.length) sortTable($("other"), [{key: "name", label: "On", html: r => esc(r.name)}, {key: "kind", label: "Type", html: r => r.kind}, {key: "value", label: "Value", html: r => money(r.value)}], other, "value");
    },

    changes(box, {now, rows}) {
      if (!now.compared) return void (box.innerHTML = "<p>There is no earlier quarter to compare with, so changes can't be shown.</p>");
      const moves = rows.filter(r => r.kind === "shares" && !["held", "first"].includes(r.status)).map(r => ({...r, size: Math.abs(r.trade)}));
      const names = {all: "All", new: "New", added: "Added", trimmed: "Trimmed", sold: "Sold"}, some = k => k === "all" ? moves : moves.filter(r => r.status === k);
      if (!some(filter).length) filter = "all";
      box.innerHTML = `<div class="controls"><div id="kinds"></div></div><div id="list"></div><p class="note" style="margin-top:14px">Size is an estimate that uses the quarter-end price.</p>`;
      const list = () => sortTable($("list"), [
        {key: "name", label: "Stock", html: r => `${stockLink(r)}<small>${!r.same_issuer ? "" : r.status === "new" ? "Owned last quarter under another ID, so this may not be a real purchase" : "Still owned under another ID, so this may not be a real sale"}</small>`},
        {key: "change", label: "Change", html: changeTag}, {key: "size", label: "Size", html: r => money(r.size)},
        {key: "weight", label: "Weight now", wide: true, html: r => r.status === "sold" ? "–" : percent(r.weight)}], some(filter), "size");
      segmented($("kinds"), Object.fromEntries(Object.entries(names).filter(([k]) => some(k).length).map(([k, t]) => [k, `${t} ${count(some(k).length)}`])), filter, v => { filter = v; list(); });
      list();
    },

    history(box) {
      const M = {value: ["Reported", money], positions: ["Stocks", count], top10: ["Top 10", percent], turnover: ["Turnover", percent]};
      box.innerHTML = `<div class="controls"><div id="kinds"></div></div><div id="bars"></div><section><div id="list"></div></section>`;
      const bars = () => {
        const [name, write] = M[measure];
        timeline($("bars"), fund.history.map(h => ({value: h[measure], label: `${quarterName(h.quarter)}: ${h[measure] == null ? "–" : write(h[measure])}`})), quarters.indexOf(quarter), `${name} by quarter`,
          i => { quarter = quarters[i]; show(); });
      };
      segmented($("kinds"), Object.fromEntries(Object.entries(M).map(([k, [t]]) => [k, t])), measure, v => { measure = v; bars(); });
      bars();
      sortTable($("list"), [{key: "quarter", label: "Quarter", html: h => quarterName(h.quarter)}, ...Object.entries(M).map(([key, [label, write]]) => ({key, label, wide: key === "top10", html: h => h[key] == null ? "–" : write(h[key])}))], fund.history, "quarter", true);
    },

    source(box, {now, notes}) {
      const link = `https://www.sec.gov/Archives/edgar/data/${now.cik}/${now.accession.replaceAll("-", "")}/`;
      box.innerHTML = `<div class="two"><section style="margin-top:12px"><h2>${quarterName(quarter)} holdings</h2><ul class="points">
          <li>From the 13F filed on ${dateName(now.filed)}. <a href="${esc(link)}">Open the filing on sec.gov</a></li><li>SEC filing number ${esc(now.accession)}</li>
          ${now.notes.map(n => `<li>${esc(n)}</li>`).join("")}${noteList(notes)}</ul></section>
        ${fund.profile || fund.adv_filed ? `<section style="margin-top:12px"><h2>Background</h2><ul class="points">${fund.adv_filed ? `<li>Fund assets come from the firm's Form ADV, filed ${dateName(fund.adv_filed)}. <a href="https://adviserinfo.sec.gov/firm/summary/${esc(fund.crd)}">Open it on the SEC's site</a></li>` : ""}${fund.profile ? `<li>Founding year, city and approach come from <a href="${esc(fund.profile.url)}">${esc(fund.profile.source)}</a>, read on ${dateName(fund.profile.checked)}.</li>` : ""}</ul></section>` : ""}</div>
        <p class="go"><a href="sources.html">See every filing on this site</a></p>`;
    },
  };

  const state = {small: "Below $1 billion now", stopped: `No filing for ${quarterName(latest)}`}[fund.status];
  $("fund").innerHTML = `<div class="head row"><div style="display:grid;gap:12px"><h1>${esc(fund.name)}</h1><p class="lead">${[fund.manager, fund.place ?? fund.profile?.base, fund.style === "trading-heavy" ? "Trading-heavy" : "Stock picker", state].filter(Boolean).map(esc).join(". ")}</p></div><div id="quarter"></div></div>
    <div class="controls"><nav class="seg" id="tabs" aria-label="${esc(fund.name)}"></nav></div><div id="box"></div>`;
  async function show() {
    const tab = TABS[location.hash.slice(1)] ? location.hash.slice(1) : "overview", q = quarter, i = quarters.indexOf(q), now = fund.history[i];
    const raw = await getRows(q);
    if (q !== quarter) return;                              // another quarter was picked while this one loaded
    const rows = raw.map(r => readRow(r, stocks, now.value));
    quarterPicker($("quarter"), quarters, quarter, next => { quarter = next; filter = "all"; show(); });
    $("tabs").innerHTML = Object.entries(TABS).map(([k, t]) => `<a href="#${k}"${k === tab ? ' aria-current="page"' : ""}>${t}</a>`).join("");
    draw[tab]($("box"), {now, before: now.compared ? fund.history[i - 1] : null, rows, notes: fund.notes.filter(n => n.quarter === quarter),
      held: rows.filter(r => r.kind === "shares" && r.status !== "sold"), other: rows.filter(r => r.kind !== "shares" && r.status !== "sold")});
  }
  onhashchange = () => { filter = "all"; show(); };
  await show();
});
