// Helpers and parts that every page shares. No maths about funds happens here: Python did all of that.

const $ = id => document.getElementById(id);
const getJSON = async path => {
  const answer = await fetch("data/" + path);
  if (!answer.ok) throw new Error(path);
  return answer.json();
};

// Text from filings goes through esc() so it can never be read as HTML.
const esc = text => String(text ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

// ---------- writing numbers and dates ----------

const money = n => {
  const a = Math.abs(n);
  if (a >= 1e9) return "$" + (a / 1e9).toFixed(a >= 1e10 ? 1 : 2) + "B";
  if (a >= 1e6) return "$" + (a / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M";
  return "$" + Math.round(a).toLocaleString("en-US");
};
const percent = n => n == null ? "–" : (n * 100).toFixed(1) + "%";
const quarterName = q => `Q${q[5]} ${q.slice(0, 4)}`;
const dateName = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", {year: "numeric", month: "long", day: "numeric"});
const shortDate = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", {year: "2-digit", month: "short", day: "numeric"});
const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
const shortName = name => name.replace(/ \(.*\)$/, "").replace(/ (Inc\.?|Corp|Corporation|Ltd|Com Inc|Manufac)$/, "").replace(/ Com$/, "");

// ---------- small pieces of the page ----------

const PATHS = {
  home: "M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z", quarter: "M5 20V11M12 20V4M19 20v-6", funds: "M4 21V8l8-5 8 5v13zM9 21v-6h6v6",
  stocks: "M4 6h16M4 12h16M4 18h9", more: "M5 12h.01M12 12h.01M19 12h.01", search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
  left: "M15 5l-7 7 7 7", right: "M9 5l7 7-7 7", down: "M6 9l6 6 6-6", close: "M6 6l12 12M18 6 6 18",
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${PATHS[name]}"/></svg>`;

const stockLink = s => `<a href="stock.html#${esc(s.cusip)}">${esc(s.name)}</a>${s.ticker ? " " + esc(s.ticker) : ""}`;

// How a change is drawn: solid green for bought, hollow for sold, pale for neither.
const SIDE = {new: "buy", added: "buy", trimmed: "sell", sold: "sell"};
const changeWords = r => ({
  new: "New", sold: "Sold all", held: "No change", first: "First quarter",
  added: `Added ${r.change >= 10 ? Math.round(r.change + 1) + "x" : Math.round(r.change * 100) + "%"}`,
  trimmed: `Trimmed ${Math.round(-r.change * 100)}%`,
})[r.status];
const changeTag = r => `<span class="tag ${SIDE[r.status] ?? "held"}"><span class="dot ${SIDE[r.status] ?? ""}"></span>${changeWords(r)}</span>`;

// An engraved seal, like the ones on old stock certificates. Each ring is one wavy circle drawn
// 12 times, turned a little each time. The ID number picks how many waves each ring has, so
// every stock and fund gets its own pattern, and always the same one.
function seal(id) {
  let n = [...String(id)].reduce((sum, c) => (sum * 31 + c.charCodeAt(0)) >>> 0, 7);
  const pick = (from, to) => { n = (n * 1103515245 + 12345) >>> 0; return from + (n >>> 8) % (to - from + 1); };
  const rings = [[78, 17, pick(9, 16)], [50, 22, pick(5, 10)], [22, 14, pick(3, 7)]];      // [size, wave height, waves]
  const path = rings.map(([size, height, waves]) => Array.from({length: 12}, (_, turn) => Array.from({length: 181}, (_, i) => {
    const angle = i / 180 * 2 * Math.PI, r = size + height * Math.sin(waves * angle + turn / 12 * 2 * Math.PI) * (.75 + .25 * Math.cos(waves * 2 * angle));
    return `${i ? "L" : "M"}${(100 + r * Math.cos(angle)).toFixed(1)} ${(100 + r * Math.sin(angle)).toFixed(1)}`;
  }).join("") + "Z").join("")).join("");
  return `<svg class="seal" viewBox="0 0 200 200" aria-hidden="true"><path d="${path}"/></svg>`;
}

// Sellers pull left, buyers pull right. `most` is the longest bar in the list.
const tug = (buyers, sellers, most) => `<span class="tug" role="img" aria-label="${plural(buyers, "fund")} bought, ${plural(sellers, "fund")} sold"><i style="width:${sellers / most * 100}%"></i><i style="width:${buyers / most * 100}%"></i></span>`;

// One strip: every block is a stock, and flex-grow makes a 20% position 20% of the width.
const strip = (stocks, rest = 0, clickable = true) => `<span class="strip">${stocks.map((s, i) => {
  const look = `class="cell ${SIDE[s.status] ?? "held"}" style="flex-grow:${s.weight * 1000}" title="${esc(`${s.name}, ${percent(s.weight)}, ${changeWords(s)}`)}"`;
  return clickable ? `<button ${look} data-cusip="${esc(s.cusip)}" tabindex="${i ? -1 : 0}" aria-label="${esc(`${s.name}, ${percent(s.weight)}, ${changeWords(s)}`)}"><span>${esc(shortName(s.name))}</span></button>` : `<span ${look}></span>`;
}).join("")}${rest > 0.001 ? `<span class="cell rest" style="flex-grow:${rest * 1000}" title="${percent(rest)} in smaller positions"></span>` : ""}</span>`;

// Tab reaches each strip once. The arrow keys then move from block to block.
addEventListener("keydown", e => {
  const cell = e.target.closest?.("button.cell"), next = {ArrowRight: "nextElementSibling", ArrowLeft: "previousElementSibling"}[e.key];
  if (cell && next && cell[next]?.matches("button")) { e.preventDefault(); cell.tabIndex = -1; cell[next].tabIndex = 0; cell[next].focus(); }
});

// A row of buttons where one is always chosen. options is {value: label}.
function segmented(el, options, chosen, onPick) {
  el.className = "seg";
  el.innerHTML = Object.entries(options).map(([k, t]) => `<button data-v="${k}" aria-pressed="${k === chosen}">${t}</button>`).join("");
  el.onclick = e => {
    const b = e.target.closest("button");
    if (!b) return;
    el.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", x === b));
    onPick(b.dataset.v);
  };
}

// Back and forward arrows around a normal drop-down.
function quarterPicker(el, quarters, chosen, onPick) {
  el.className = "step";
  el.innerHTML = `<button aria-label="Earlier quarter">${icon("left")}</button><select aria-label="Quarter">${[...quarters].reverse().map(q => `<option value="${q}">${quarterName(q)}</option>`).join("")}</select><button aria-label="Later quarter">${icon("right")}</button>`;
  const [back, select, forward] = el.children;
  const set = q => { select.value = q; back.disabled = q === quarters[0]; forward.disabled = q === quarters.at(-1); };
  const move = by => { set(quarters[quarters.indexOf(select.value) + by]); onPick(select.value); };
  back.onclick = () => move(-1); forward.onclick = () => move(1);
  select.onchange = () => { set(select.value); onPick(select.value); };
  set(chosen);
}

// A table you can sort by tapping a heading. Numbers start biggest first, names start at A.
// cols is [{key, label, html}], and the first column is the name.
function sortTable(el, cols, rows, sort, down = sort !== cols[0].key) {
  let shown = 50;
  const compare = (a, b) => typeof (a[sort] ?? b[sort]) === "string" ? String(a[sort]).localeCompare(String(b[sort])) : (a[sort] ?? -Infinity) - (b[sort] ?? -Infinity);
  function draw(focus) {
    const sorted = [...rows].sort((a, b) => down ? compare(b, a) : compare(a, b));
    el.innerHTML = `<table><thead><tr>${cols.map((c, i) => `<th scope="col" class="${i ? "num" : ""} ${c.wide ? "wide-only" : ""}"${c.key === sort ? ` aria-sort="${down ? "descending" : "ascending"}"` : ""}>${
      c.key ? `<button data-k="${c.key}">${c.label}${c.key === sort ? icon("down") : ""}</button>` : `<span class="note">${c.label}</span>`}</th>`).join("")}</tr></thead><tbody>${
      sorted.slice(0, shown).map(r => `<tr>${cols.map((c, i) => `<td class="${i ? "num" : ""} ${c.wide ? "wide-only" : ""}">${c.html(r)}</td>`).join("")}</tr>`).join("")}</tbody></table>${
      sorted.length > shown ? `<button class="more">Show more (${(sorted.length - shown).toLocaleString("en-US")} left)</button>` : ""}`;
    if (focus) el.querySelector(`[data-k="${focus}"]`)?.focus();
  }
  el.onclick = e => {
    const k = e.target.closest("[data-k]")?.dataset.k;
    if (k) { down = k === sort ? !down : k !== cols[0].key; sort = k; draw(k); }
    if (e.target.closest(".more")) { shown += 200; draw(); }
  };
  draw();
}

const fold = (title, body, open = false) => `<details${open ? " open" : ""}><summary>${title}${icon("down")}</summary><div>${body}</div></details>`;
const noteList = notes => notes.map(n => `<li>${esc(n.text)} <a href="${esc(n.url)}">${esc(n.source)}</a></li>`).join("");

// Remembers a search or a chosen tab while this browser tab is open, so Back returns you to it.
const remember = (key, value) => { try { return value === undefined ? sessionStorage.getItem(key) : sessionStorage.setItem(key, value); } catch { return null; } };

// ---------- the next update ----------

// Python worked out the dates. The browser only picks the first set that hasn't passed.
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const daysTo = d => Math.round((new Date(d + "T12:00:00") - new Date(today() + "T12:00:00")) / 864e5);
const nextUpdate = meta => meta.upcoming.find(u => u.first_check >= today()) ?? meta.upcoming.at(-1);
function updateCard(meta) {
  const u = nextUpdate(meta), days = daysTo(u.due);
  const steps = [[u.ends, `${quarterName(u.quarter)} ends`, "Holdings on this day get reported."], [u.due, "Filings are due", "Most funds wait until the last few days."],
    [u.file_closes, "The SEC's file closes", "It gathers three months of filings."], [u.first_check, "This site checks", "Then again on the 5th and 20th of each month."]];
  return `${days > 0 ? `<p class="big">${days}</p><p>day${days === 1 ? "" : "s"} until ${quarterName(u.quarter)} filings are due</p>` : `<p class="big">${quarterName(u.quarter)}</p><p>filings are in, and this site picks them up next</p>`}
    <ol class="dates">${steps.map(([d, title, text]) => `<li${d < today() ? ' class="done"' : ""}><b>${title}</b><span>${dateName(d)}</span><small>${text}</small></li>`).join("")}</ol>`;
}

// ---------- header, phone bar, menu and search ----------

const MAIN = [["index.html", "Home", "home"], ["quarter.html", "Quarter", "quarter"], ["funds.html", "Funds", "funds"], ["stocks.html", "Stocks", "stocks"]];
const DATA = [["sources.html", "Sources", "Where every number comes from"], ["updates.html", "Updates", "When new filings arrive"], ["method.html", "Method", "How each number is worked out"]];
{
  const file = location.pathname.split("/").pop() || "index.html";
  const here = {"fund.html": "funds.html", "stock.html": "stocks.html"}[file] ?? (/\.html$/.test(file) ? file : "index.html");
  const now = f => f === here ? ' aria-current="page"' : "";
  $("top").innerHTML = `<a class="logo" href="index.html">13F Tracker</a>
    <nav aria-label="Main">${MAIN.map(([f, t]) => `<a href="${f}"${now(f)}>${t}</a>`).join("")}</nav>
    <nav class="second" aria-label="About the data">${DATA.map(([f, t]) => `<a href="${f}"${now(f)}>${t}</a>`).join("")}</nav>
    <button class="find" id="findButton" aria-label="Search funds and stocks">${icon("search")}<span>Search</span></button>
    <button id="menuButton" aria-label="More pages">${icon("more")}</button>`;
  document.body.insertAdjacentHTML("beforeend", `
    <footer><p>13F filings show US-listed holdings only, up to 45 days late. They leave out short positions, cash and most foreign stocks. Nothing here is investment advice.</p></footer>
    <nav class="bar" aria-label="Main">${MAIN.map(([f, t, i]) => `<a href="${f}"${now(f)}>${icon(i)}${t}</a>`).join("")}<button id="barMore"${DATA.some(([f]) => f === here) ? ' aria-current="true"' : ""}>${icon("more")}More</button></nav>
    <dialog id="menu" aria-label="More pages"><div class="row"><b>About the data</b><button class="x" aria-label="Close">${icon("close")}</button></div><div class="hits">${DATA.map(([f, t, s]) => `<a href="${f}">${t}<small>${s}</small></a>`).join("")}</div></dialog>
    <dialog id="find" aria-label="Search"><div class="row"><label class="field">${icon("search")}<span class="hide">Search funds and stocks</span><input id="findText" type="search" placeholder="Fund, manager or company" autocomplete="off"></label><button class="x" aria-label="Close">${icon("close")}</button></div><div class="hits" id="hits" aria-live="polite"></div></dialog>`);

  for (const box of [$("menu"), $("find")]) box.onclick = e => { if (e.target === box || e.target.closest(".x, a")) box.close(); };
  $("menuButton").onclick = $("barMore").onclick = () => $("menu").showModal();

  let all;
  const showHits = () => {
    const words = $("findText").value.trim().toLowerCase();
    const found = all.filter(x => x.text.includes(words)).slice(0, 30);
    $("hits").innerHTML = found.length ? found.map(x => `<a href="${x.link}">${esc(x.name)}<small>${esc(x.about)}</small></a>`).join("") : "<p>Nothing matches. Try part of the name.</p>";
  };
  async function openSearch() {
    $("find").showModal();
    if (!all) {
      const [meta, stocks] = await Promise.all([getJSON("meta.json"), getJSON("stocks.json")]);
      all = [...meta.funds.filter(f => f.status !== "waiting").map(f => ({link: `fund.html#${f.id}`, name: f.name, about: f.manager, text: `${f.name} ${f.manager}`.toLowerCase()})),
        ...stocks.map(s => ({link: `stock.html#${s.cusip}`, name: s.name, about: s.owners ? plural(s.owners, "fund") : "Not held now", text: `${s.name} ${s.ticker ?? ""}`.toLowerCase()}))];
    }
    showHits();
  }
  $("findButton").onclick = openSearch;
  $("findText").oninput = () => all && showHits();
  $("findText").onkeydown = e => { if (e.key === "Enter") $("hits").querySelector("a")?.click(); };
  addEventListener("keydown", e => { if (e.key === "/" && !e.target.closest("input, select, dialog")) { e.preventDefault(); openSearch(); } });
}

document.querySelectorAll("[data-seal]").forEach(el => el.outerHTML = seal(el.dataset.seal));

// Runs a page, and explains itself if the data is missing.
async function start(page) {
  try {
    const meta = await getJSON("meta.json");
    if (meta.sample) {
      $("notice").hidden = false;
      $("notice").innerHTML = `Starter data: ${meta.funds.filter(f => f.status !== "waiting").length} funds, ${plural(meta.quarters.length, "quarter")}, all from real filings. <a href="sources.html#missing">What's missing</a>`;
    }
    await page(meta);
  } catch (error) {
    console.error(error);
    $("main").innerHTML = `<div class="band"><h1>This page has no data</h1><p class="lead">The link may be wrong, or the data hasn't been built yet.</p><p class="go"><a class="button" href="funds.html">See all funds</a></p></div>`;
  }
}
