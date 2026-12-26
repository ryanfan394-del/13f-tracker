start(async () => {
  $("next").innerHTML = updateCard();
  const next = nextUpdate();
  $("table").innerHTML = meta.upcoming.filter(u => u.quarter >= next.quarter).slice(0, 4)
    .map(u => `<tr><td>${quarterName(u.quarter)}</td><td class="num">${shortDate(u.due)}</td><td class="num">${shortDate(u.file_closes)}</td><td class="num">${shortDate(u.first_check)}</td></tr>`).join("");
  $("often").innerHTML = [["Holdings, changes and rankings", "Every quarter, from the SEC's quarterly file. A new quarter is added and older ones stay."],
    ["Amended filings", "Every quarter. A fund can correct an old report, and that quarter is then rebuilt."], ["Tickers", "With each update. Only stocks we haven't matched before are looked up."],
    ["Splits and spin-offs", "Splits are found automatically every quarter, and unclear ones are listed for a person to check. Spin-offs have to be spotted by a person."],
    ["Which funds are tracked", "Once a year, when someone starts it. Advisers update their Form ADV every spring, so summer is a good time."], ["Fund backgrounds", "Once a year, by hand."]]
    .map(([t, b]) => fold(t, `<p>${b}</p>`)).join("");
});
