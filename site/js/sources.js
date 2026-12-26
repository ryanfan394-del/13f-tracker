start(async () => {
  const [s, funds] = await Promise.all([getJSON("sources.json"), getFunds()]), fundName = i => funds[i]?.name ?? "A fund";
  $("stats").innerHTML = [[count(s.filings), "SEC filings used"], [s.filings ? percent(s.exact / s.filings) : "–", "add up to the fund's own total exactly"], [count(s.compared), "prices compared between funds"]].map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`).join("");
  $("how").textContent = meta.sample ? `For this starter version, Claude read each filing on sec.gov on ${dateName(s.collected)}. On GitHub, a script downloads the SEC's quarterly files.`
    : `A script downloads the SEC's quarterly files and keeps the tracked funds. It last checked on ${dateName(meta.checked ?? meta.built)}.`;
  $("chosen").innerHTML = s.rule ? `Advisers tell the SEC about every private fund they run. Of ${count(s.rule.advisers)} advisers with private funds, ${count(s.rule.passed)} pass the $1 billion hedge fund rule, and ${count(s.rule.with_filings)} of those also file a 13F. Checked ${dateName(s.rule.date)}. <a href="method.html">See the rule</a>`
    : `This starter version has funds picked by hand. The full list comes from what advisers tell the SEC about the hedge funds they run. <a href="method.html">See the rule</a>`;

  quarterPicker($("quarter"), meta.quarters, latest, show);
  async function show(q) {
    const rows = (await getJSON(`sources/${q}.json`)).map(([n, form, filed, total, exact, corrected, cik, accession]) => ({name: fundName(n), form, filed, total, exact: exact == null ? "No total" : exact ? "Exactly" : "No", corrected, link: `https://www.sec.gov/Archives/edgar/data/${cik}/${accession.replaceAll("-", "")}/`}));
    sortTable($("filings"), [
      {key: "name", label: "Fund", html: f => `<a href="${esc(f.link)}">${esc(f.name)}</a><small>${esc(f.form)}${f.form.endsWith("/A") ? ", amendment" : ""}${f.corrected ? ", units corrected" : ""}</small>`},
      {key: "filed", label: "Filed", html: f => shortDate(f.filed)}, {key: "total", label: "Total", html: f => money(f.total)}, {key: "exact", label: "Adds up", html: f => f.exact}], rows, "total");
  }
  await show(latest);

  const list = items => items.length ? `<ul>${items.join("")}</ul>` : "<p>None in the quarters loaded so far.</p>", more = (all, shown) => all > shown ? `<p class="note" style="margin-top:10px">${count(all - shown)} more not listed.</p>` : "";
  $("more").innerHTML =
    (meta.sample ? `<span id="missing"></span>` + fold("What's missing from the starter data", `<p>${meta.waiting.length ? `${meta.waiting.map(esc).join(" and ")} have no filings loaded yet. ` : ""}The full fund list, 10 years of history and most tickers arrive with the first SEC download on GitHub.</p>`, true) : "") +
    fold("Checked by hand", list([noteList(s.notes)]), !meta.sample) +
    fold("Do the funds agree on prices?", `<p>A stock has one price at quarter end, so funds that own it should report the same value per share. That was checked ${count(s.compared)} times, and ${plural(s.gap_count, "price")} differed by more than 1%${s.gaps.length ? `, for example ${s.gaps.slice(0, 5).map(g => esc(`${fundName(g.fund)}'s ${g.name} in ${quarterName(g.quarter)}`)).join(", ")}` : ""}.</p>`) +
    fold("Needs a second look", list(s.warnings.map(w => `<li>${esc(w)}</li>`)) + more(s.warning_count, s.warnings.length)) +
    fold("Stock splits found", list(s.splits.map(([q, cusip, name, k]) => `<li><a href="stock.html?s=${esc(cusip)}">${esc(name)}</a>, ${quarterName(q)}: ${k >= 1 ? `${k} for 1` : `1 for ${Math.round(1 / k)}`}</li>`)) + more(s.split_count, s.splits.length)) +
    fold("Fund backgrounds", `<p>Founding year, home city and approach aren't in 13F filings. They come from these pages, which anyone can edit, so treat them as a starting point.</p>${list(Object.entries(s.profiles).map(([id, p]) => `<li>${esc(funds.find(f => f.id === id)?.name ?? id)}: <a href="${esc(p.url)}">${esc(p.source)}</a>, read ${dateName(p.checked)}</li>`))}`) +
    fold("Outside sources", `<ul><li><a href="https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets">SEC Form 13F data sets</a>, for holdings</li><li><a href="https://adviserinfo.sec.gov/adv">SEC Form ADV data</a>, for which firms run hedge funds and how big they are</li><li><a href="https://www.sec.gov/rules-regulations/staff-guidance/frequently-asked-questions-about-form-13f">SEC questions and answers on Form 13F</a>, for the rules and deadlines</li><li><a href="https://www.openfigi.com">OpenFIGI</a>, for matching ID numbers to tickers</li></ul>`);
  if (location.hash === "#missing") $("missing")?.scrollIntoView();
});
