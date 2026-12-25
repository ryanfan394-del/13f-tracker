start(async meta => {
  const s = await getJSON("sources.json"), names = Object.fromEntries(meta.funds.map(f => [f.id, f.name]));
  const count = s.compared.toLocaleString("en-US"), missing = meta.funds.filter(f => f.status === "waiting").map(f => f.name);
  $("stats").innerHTML = [[s.filings.length, "SEC filings used"], [s.filings.filter(f => f.matches).length, "match the fund's own total exactly"], [count, "prices compared between funds"]].map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`).join("");
  $("how").textContent = meta.sample ? `For this starter version, Claude read each filing on sec.gov on ${dateName(s.collected)}. On GitHub, a script downloads the SEC's quarterly files.`
    : `A script downloads the SEC's quarterly files and keeps our funds. It last checked on ${dateName(meta.checked ?? meta.built)}.`;

  quarterPicker($("quarter"), meta.quarters, meta.quarters.at(-1), show);
  function show(q) {
    sortTable($("filings"), [
      {key: "name", label: "Fund", html: f => `<a href="${esc(f.link)}">${esc(f.name)}</a><small>${esc(f.form)}${f.form.endsWith("/A") ? ", amendment" : ""}${f.corrected ? ", in thousands" : ""}</small>`},
      {key: "filed", label: "Filed", html: f => shortDate(f.filed)}, {key: "total", label: "Total", html: f => money(f.total)},
      {key: "matches", label: "Adds up", html: f => f.matches == null ? "No total" : f.matches ? "Exactly" : "No"}], s.filings.filter(f => f.quarter === q).map(f => ({...f, name: names[f.fund]})), "total");
  }
  show(meta.quarters.at(-1));

  const list = items => items.length ? `<ul>${items.join("")}</ul>` : "<p>None in the quarters loaded so far.</p>";
  $("more").innerHTML =
    (meta.sample ? `<span id="missing"></span>` + fold("What's missing from the starter data", `<p>${missing.length ? `${missing.join(" and ")} have no filings loaded yet. ` : ""}The full 10 years and most tickers arrive with the first SEC download on GitHub.</p>`, true) : "") +
    fold("Checked by hand", list([noteList(s.notes)]), !meta.sample) +
    fold("Do the funds agree on prices?", `<p>A stock has one price at quarter end, so two funds that own it should report the same value per share. That was checked ${count} times, and ${s.gaps.length ? `${plural(s.gaps.length, "price")} differed by more than 1%: ${s.gaps.slice(0, 5).map(g => esc(`${names[g.fund]}'s ${g.name} in ${quarterName(g.quarter)}`)).join(", ")}${s.gaps.length > 5 ? ` and ${s.gaps.length - 5} more` : ""}.` : "none differed by more than 1%."}</p>`) +
    fold("Needs a second look", list(s.warnings.map(w => `<li>${esc(w)}</li>`))) +
    fold("Stock splits found", list(s.splits.map(x => `<li><a href="stock.html#${esc(x.cusip)}">${esc(x.name)}</a>, ${quarterName(x.quarter)}: ${x.factor >= 1 ? `${x.factor} for 1` : `1 for ${Math.round(1 / x.factor)}`}</li>`))) +
    fold("Fund backgrounds", `<p>Founding year, home city and approach aren't in 13F filings. They come from these pages, which anyone can edit, so treat them as a starting point.</p>${list(Object.entries(s.profiles).map(([id, p]) => `<li>${esc(names[id])}: <a href="${esc(p.url)}">${esc(p.source)}</a>, read ${dateName(p.checked)}</li>`))}`) +
    fold("Outside sources", `<ul><li><a href="https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets">SEC Form 13F data sets</a>, for holdings</li><li><a href="https://www.sec.gov/rules-regulations/staff-guidance/frequently-asked-questions-about-form-13f">SEC questions and answers on Form 13F</a>, for the rules and deadlines</li><li><a href="https://www.openfigi.com">OpenFIGI</a>, for matching ID numbers to tickers</li></ul>`);
  if (location.hash === "#missing") $("missing")?.scrollIntoView();
});
