start(async meta => {
  $("intro").textContent = `The newest holdings here are from ${quarterName(meta.quarters.at(-1))}.`;
  $("next").innerHTML = updateCard(meta);
  const next = nextUpdate(meta);
  $("table").innerHTML = meta.upcoming.filter(u => u.quarter >= next.quarter).slice(0, 4)
    .map(u => `<tr><td>${quarterName(u.quarter)}</td><td class="num">${shortDate(u.due)}</td><td class="num">${shortDate(u.file_closes)}</td><td class="num">${shortDate(u.first_check)}</td></tr>`).join("");
  $("often").innerHTML = [["Holdings, changes and rankings", "Every quarter, from the SEC's quarterly file. A new quarter is added and older ones stay."],
    ["Amended filings", "Every quarter. A fund can correct an old report, and that quarter is then rebuilt."], ["Tickers", "With each update. Only stocks we haven't matched before are looked up."],
    ["Splits and spin-offs", "Every quarter, by hand. The script flags likely splits, and a person confirms them. Spin-offs have to be spotted by a person."], ["Fund list and backgrounds", "Once a year, by hand. Funds close, rename themselves or change their filer ID."]]
    .map(([t, b]) => fold(t, `<p>${b}</p>`)).join("");
});
