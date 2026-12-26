start(async () => {
  const funds = await getFunds(), label = {small: "Below $1B", stopped: "No recent filing"};
  let style = remember("style") ?? "all";
  const cols = [
    {key: "name", label: "Fund", html: f => `${fundLink(f)}<small>${[esc(f.who), f.heavy && "Trading-heavy", label[f.state]].filter(Boolean).join(". ")}</small>`},
    {key: "value", label: "Reported", html: f => money(f.value)},
    ...(funds.some(f => f.assets) ? [{key: "assets", label: "Fund assets", wide: true, html: f => f.assets ? money(f.assets) : "–"}] : []),
    {key: "net", label: "Bought or sold", html: f => f.net == null ? "–" : `<span class="mark ${f.net >= .01 ? "buy" : f.net <= -.01 ? "sell" : ""}">${percent(Math.abs(f.net))}</span>`},
    {key: "positions", label: "Stocks", wide: true, html: f => count(f.positions)},
    {key: "top10", label: "Top 10", wide: true, html: f => percent(f.top10)},
    {key: "turnover", label: "Turnover", wide: true, html: f => percent(f.turnover)},
  ];
  function show() {
    const words = $("search").value.trim().toLowerCase();
    remember("funds", $("search").value); remember("style", style);
    const found = funds.filter(f => f.state !== "waiting" && ($("small").checked || f.state === "active") && (style === "all" || f.heavy === (style === "heavy")) && f.words.includes(words));
    $("count").textContent = plural(found.length, "fund");
    if (found.length) sortTable($("list"), cols, found, "value");
    else $("list").innerHTML = "<p>No fund matches. Try a shorter search, or include shrunk and closed funds.</p>";
  }
  $("waiting").textContent = meta.waiting.length ? `Waiting for the first SEC download: ${meta.waiting.join(", ")}.` : "";
  segmented($("styles"), {all: "All", pickers: "Stock pickers", heavy: "Trading-heavy"}, style, v => { style = v; show(); });
  $("search").value = remember("funds") ?? "";
  $("search").oninput = $("small").onchange = show;
  show();
});
