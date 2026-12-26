// Helpers and parts that every page shares. Python did the maths about funds.
// The only sums here are simple ones, like value / total, that would make the downloads bigger.

const $ = id => document.getElementById(id);
const meta = JSON.parse($("meta").textContent), latest = meta.quarters.at(-1), at = new URLSearchParams(location.search);

// Data can come from three places: written into this page, already on its way (see "early" in publish.py), or a download.
const kept = {};
function getJSON(path) {
  return kept[path] ??= (async () => {
    const inside = document.querySelector(`[data-file="${path}"]`);
    if (inside) return JSON.parse(inside.textContent);
    const answer = await ((typeof early === "object" && early[path]) || fetch(`data/${path}?v=${meta.v}`));
    if (!answer.ok) throw new Error(path);
    return answer.json();
  })();
}

// Text from filings goes through esc() so it can never be read as HTML.
const esc = text => String(text ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

// ---------- turning short rows back into named things ----------

const STATUS = ["first", "new", "added", "trimmed", "sold", "held"], KIND = ["shares", "put", "call", "debt"], STATE = ["active", "small", "stopped", "waiting"];
let fundList;
const getFunds = async () => fundList ??= (await getJSON("funds.json")).map(([id, name, who, heavy, state, quarter, value, positions, top10, turnover, net, assets]) =>
  ({id, name, who, heavy: !!heavy, state: STATE[state], quarter, value, positions, top10, turnover, net, assets, words: `${name} ${who}`.toLowerCase()}));
const toStock = ([cusip, name, ticker, owners, buyers, sellers, value]) => ({cusip, name, ticker, owners, buyers, sellers, value, words: `${name} ${ticker ?? ""}`.toLowerCase()});
const toRanked = ([cusip, name, ticker, buyers, sellers, owners, opened]) => ({cusip, name, ticker, buyers, sellers, owners, opened});

// ---------- writing numbers and dates ----------

const count = n => n.toLocaleString("en-US");
const money = n => {
  const a = Math.abs(n);
  if (a >= 1e12) return "$" + (a / 1e12).toFixed(2) + "T";
  if (a >= 1e9) return "$" + (a / 1e9).toFixed(a >= 1e10 ? 1 : 2) + "B";
  if (a >= 1e6) return "$" + (a / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M";
  return "$" + count(Math.round(a));
};
const percent = n => n == null ? "–" : (n * 100).toFixed(1) + "%";
const signed = n => n == null ? "–" : (n > 0 ? "+" : n < 0 ? "−" : "") + percent(Math.abs(n));
const quarterName = q => `Q${q[5]} ${q.slice(0, 4)}`;
const day = d => new Date(d + "T12:00:00");
const dateName = d => day(d).toLocaleDateString("en-US", {year: "numeric", month: "long", day: "numeric"});
const shortDate = d => day(d).toLocaleDateString("en-US", {year: "2-digit", month: "short", day: "numeric"});
const plural = (n, word) => `${count(n)} ${word}${n === 1 ? "" : "s"}`;
const shortName = name => name.replace(/ \(.*\)$/, "").replace(/ (Inc\.?|Corp|Corporation|Ltd|Com Inc|Com|Manufac)$/, "");

// Alphabet has two kinds of stock. When a list has both, add the letter that tells them apart.
const listName = (s, all) => { const name = shortName(s.name), letter = s.name.match(/CL ([A-Z])\b/)?.[1]; return letter && all.filter(x => shortName(x.name) === name).length > 1 ? `${name} ${letter}` : name; };

// ---------- small pieces of the page ----------

const PATHS = {
  home: "M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z", quarter: "M5 20V11M12 20V4M19 20v-6", funds: "M4 21V8l8-5 8 5v13zM9 21v-6h6v6",
  stocks: "M4 6h16M4 12h16M4 18h9", more: "M5 12h.01M12 12h.01M19 12h.01", search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
  left: "M15 5l-7 7 7 7", right: "M9 5l7 7-7 7", down: "M6 9l6 6 6-6", close: "M6 6l12 12M18 6 6 18",
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${PATHS[name]}"/></svg>`;
const fundLink = f => `<a href="fund.html?f=${f.id}">${esc(f.name)}</a>`;
const stockLink = s => `<a href="stock.html?s=${esc(s.cusip)}">${esc(s.name)}</a>${s.ticker ? " " + esc(s.ticker) : ""}`;

// How a change is shown: a blue triangle up for bought, an orange one down for sold, a dash for neither.
const SIDE = {new: "buy", added: "buy", trimmed: "sell", sold: "sell"};
const changeWords = r => ({
  new: "New", sold: "Sold all", held: "No change", first: "First quarter",
  added: `Added ${r.change >= 10 ? count(Math.round(r.change + 1)) + "x" : Math.round(r.change * 100) + "%"}`,
  trimmed: `Trimmed ${Math.round(-r.change * 100)}%`,
})[r.status];
const changeTag = r => `<span class="tag ${SIDE[r.status] ?? "held"}">${changeWords(r)}</span>`;

// Sellers pull left, buyers pull right. `most` is the longest bar in the list.
const tug = (s, most) => `<span class="tug" role="img" aria-label="${plural(s.buyers, "fund")} bought, ${plural(s.sellers, "fund")} sold"><i style="width:${s.sellers / most * 100}%"></i><i style="width:${s.buyers / most * 100}%"></i></span>`;
const longest = stocks => Math.max(1, ...stocks.flatMap(s => [s.buyers, s.sellers]));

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

// Bars over time, with a slider under them. Forty bars are too thin to tap on a phone, so the slider does that job.
// bars is [{label, value}], where label is what to say when it is chosen.
function timeline(el, bars, chosen, name, onPick) {
  const most = Math.max(...bars.map(b => b.value ?? 0)) || 1;
  el.innerHTML = `<div class="bars" aria-hidden="true">${bars.map(b => `<span title="${esc(b.label)}"><i style="height:${(b.value ?? 0) / most * 100}%"></i></span>`).join("")}</div>
    <input class="slide" type="range" min="0" max="${bars.length - 1}" value="${chosen}" aria-label="${name}"><p class="ends"><b aria-live="polite"></b></p>`;
  const [box, slider, words] = el.children;
  const mark = i => { [...box.children].forEach((b, n) => b.classList.toggle("last", n === i)); words.firstChild.textContent = bars[i].label; slider.setAttribute("aria-valuetext", bars[i].label); slider.value = i; };
  slider.oninput = () => mark(+slider.value);
  slider.onchange = () => onPick?.(+slider.value);
  box.onclick = e => { const i = [...box.children].indexOf(e.target.closest("span")); if (i >= 0) { mark(i); onPick?.(i); } };
  mark(chosen);
}

// A table you can sort by tapping a heading. Numbers start biggest first, names start at A.
// It only draws 50 rows at a time, so a fund with 4,000 stocks opens as fast as one with 10.
// cols is [{key, label, html}], and the first column is the name.
function sortTable(el, cols, rows, sort, down = sort !== cols[0].key) {
  let shown = 50;
  const compare = (a, b) => typeof (a[sort] ?? b[sort]) === "string" ? String(a[sort]).localeCompare(String(b[sort])) : (a[sort] ?? -Infinity) - (b[sort] ?? -Infinity);
  const cell = (c, i, tag, inner, more = "") => `<${tag} class="${i ? "num" : ""}${c.wide ? " wide-only" : ""}"${more}>${inner}</${tag}>`;
  const line = r => `<tr>${cols.map((c, i) => cell(c, i, "td", c.html(r))).join("")}</tr>`;
  let sorted;
  const moreButton = () => sorted.length > shown ? `Show more (${count(sorted.length - shown)} left)` : "";
  function draw(focus) {
    sorted = [...rows].sort((a, b) => down ? compare(b, a) : compare(a, b));
    el.innerHTML = `<table><thead><tr>${cols.map((c, i) => cell(c, i, "th", `<button data-k="${c.key}">${c.label}${c.key === sort ? icon("down") : ""}</button>`, ` scope="col"${c.key === sort ? ` aria-sort="${down ? "descending" : "ascending"}"` : ""}`)).join("")}</tr></thead><tbody>${sorted.slice(0, shown).map(line).join("")}</tbody></table>${moreButton() && `<button class="more">${moreButton()}</button>`}`;
    if (focus) el.querySelector(`[data-k="${focus}"]`)?.focus();
  }
  el.onclick = e => {
    const k = e.target.closest("[data-k]")?.dataset.k, more = e.target.closest(".more");
    if (k) { down = k === sort ? !down : k !== cols[0].key; sort = k; shown = 50; draw(k); }
    if (more) {
      el.querySelector("tbody").insertAdjacentHTML("beforeend", sorted.slice(shown, shown + 200).map(line).join(""));
      shown += 200;
      if (moreButton()) more.textContent = moreButton(); else more.remove();
    }
  };
  draw();
}

const fold = (title, body, open = false) => `<details${open ? " open" : ""}><summary>${title}${icon("down")}</summary><div>${body}</div></details>`;
const noteList = notes => notes.map(n => `<li>${esc(n.text)} <a href="${esc(n.url)}">${esc(n.source)}</a></li>`).join("");

// Remembers a search or a choice while this browser tab is open, so Back returns you to it.
const remember = (key, value) => { try { return value === undefined ? sessionStorage.getItem(key) : sessionStorage.setItem(key, value); } catch { return null; } };

// ---------- the next update ----------

// Python worked out the dates. The browser only picks the first set that hasn't passed.
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const nextUpdate = () => meta.upcoming.find(u => u.first_check >= today()) ?? meta.upcoming.at(-1);
function updateCard() {
  const u = nextUpdate(), days = Math.round((day(u.due) - day(today())) / 864e5);
  const steps = [[u.ends, `${quarterName(u.quarter)} ends`, "Holdings on this day get reported."], [u.due, "Filings are due", "Most funds wait until the last few days."],
    [u.file_closes, "The SEC's file closes", "It gathers three months of filings."], [u.first_check, "This site checks", "Then again on the 5th and 20th of each month."]];
  const next = steps.findIndex(([d]) => d >= today());
  return `${days > 0 ? `<p class="big">${plural(days, "day")}</p><p class="lead">until ${quarterName(u.quarter)} filings are due</p>` : `<p class="big">${quarterName(u.quarter)}</p><p class="lead">filings are in, and this site picks them up next</p>`}
    <ol class="dates">${steps.map(([d, title, text], i) => `<li class="${i < next ? "done" : i === next ? "next" : ""}"><b>${title}</b><span>${dateName(d)}</span><small>${text}</small></li>`).join("")}</ol>`;
}

// ---------- menu and search ----------

{
  const menu = $("menu"), find = $("find"), text = $("findText"), hits = $("hits");
  for (const box of [menu, find]) box.onclick = e => { if (e.target === box || e.target.closest(".x, a")) box.close(); };

  // Searching starts with every fund and the 500 most owned stocks. The rest of the stocks load while you type.
  let all = [], chosen = 0;
  const asHit = s => ({link: `stock.html?s=${s.cusip}`, name: s.name, about: `${s.ticker ? s.ticker + ", " : ""}${s.owners ? plural(s.owners, "fund") : "not held now"}`, words: s.words});
  function show() {
    const words = text.value.trim().toLowerCase(), starts = x => x.words.startsWith(words) || x.words.endsWith(" " + words);
    const found = words ? all.filter(x => x.words.includes(words)).sort((a, b) => starts(b) - starts(a)).slice(0, 30) : all.slice(0, 12);
    chosen = 0;
    hits.innerHTML = found.length ? found.map((x, i) => `<a href="${x.link}"${i ? "" : ' class="at"'}>${esc(x.name)}<small>${esc(x.about)}</small></a>`).join("") : "<p>Nothing matches. Try part of the name.</p>";
  }
  async function open() {
    find.showModal();
    if (all.length) return;
    const [funds, stocks] = await Promise.all([getFunds(), getJSON("stocks.json")]);
    all = [...funds.filter(f => f.state !== "waiting").map(f => ({link: `fund.html?f=${f.id}`, name: f.name, about: f.who, words: f.words})), ...stocks.stocks.map(toStock).map(asHit)];
    show();
    if (stocks.total > stocks.stocks.length) text.addEventListener("input", async () => { all.push(...(await getJSON("stocks-rest.json")).map(toStock).map(asHit)); show(); }, {once: true});
  }
  text.oninput = show;
  text.onkeydown = e => {
    const links = [...hits.querySelectorAll("a")], by = {ArrowDown: 1, ArrowUp: -1}[e.key];
    if (e.key === "Enter") links[chosen]?.click();
    if (!by || !links.length) return;
    e.preventDefault();
    links[chosen].classList.remove("at");
    chosen = (chosen + by + links.length) % links.length;
    links[chosen].classList.add("at");
    links[chosen].scrollIntoView({block: "nearest"});
  };
  addEventListener("click", e => { if (e.target.closest("[data-find]")) open(); if (e.target.closest("[data-menu]")) menu.showModal(); });
  addEventListener("keydown", e => { if (e.key === "/" && !e.target.closest("input, select, dialog")) { e.preventDefault(); open(); } });
}

// Old addresses set this to true while the browser moves to the new one.
let leaving = false;

// Runs a page, and explains itself if the data is missing.
async function start(page) {
  if (leaving) return;
  try { await page(); } catch (error) {
    console.error(error);
    $("main").innerHTML = `<div class="head"><h1>This page has no data</h1><p class="lead">The link may be wrong, or the data hasn't been built yet.</p><p><a class="button" href="funds.html">See all funds</a></p></div>`;
  }
}
