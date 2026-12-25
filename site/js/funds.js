start(async meta => {
  const picture = Object.fromEntries((await getJSON("picture.json")).map(f => [f.id, f]));
  const label = {small: "Below $1B", stopped: "No recent filing"};
  const cols = [
    {key: "name", label: "Fund", html: f => `<a href="fund.html#${f.id}">${esc(f.name)}</a><small>${esc(f.manager)}${f.style === "trading-heavy" ? ", trading-heavy" : ""}${label[f.status] ? `. ${label[f.status]}` : ""}</small>`},
    {label: "What it holds", wide: true, html: f => picture[f.id] ? strip(picture[f.id].stocks, picture[f.id].rest, false) : ""},
    {key: "value", label: "Size", html: f => money(f.value)},
    {key: "positions", label: "Stocks", wide: true, html: f => f.positions.toLocaleString("en-US")},
    {key: "top10", label: "Top 10", html: f => percent(f.top10)},
    {key: "turnover", label: "Turnover", html: f => percent(f.turnover)},
  ];
  function show() {
    const words = $("search").value.trim().toLowerCase();
    remember("funds", $("search").value);
    const found = meta.funds.filter(f => f.status !== "waiting" && ($("small").checked || f.status === "active") && `${f.name} ${f.manager}`.toLowerCase().includes(words));
    if (found.length) sortTable($("list"), cols, found, "value");
    else $("list").innerHTML = "<p>No fund matches. Try a shorter search, or include smaller funds.</p>";
  }
  const waiting = meta.funds.filter(f => f.status === "waiting").map(f => f.name);
  $("waiting").textContent = waiting.length ? `Waiting for the first SEC download: ${waiting.join(", ")}.` : "";
  $("search").value = remember("funds") ?? "";
  $("search").oninput = $("small").onchange = show;
  show();
});
