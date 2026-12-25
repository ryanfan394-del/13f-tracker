start(async meta => {
  const stocks = await getJSON("stocks.json");
  $("intro").textContent = `${plural(stocks.length, "stock")} reported by the tracked funds. Numbers are for ${quarterName(meta.quarters.at(-1))}.`;
  const cols = [
    {key: "name", label: "Stock", html: stockLink},
    {key: "owners", label: "Owners", html: s => s.owners || "–"},
    {key: "value", label: "Value", html: s => s.owners ? money(s.value) : "–"},
    {key: "buyers", label: "Buys", html: s => s.buyers || "–"},
    {key: "sellers", label: "Sells", html: s => s.sellers || "–"},
  ];
  function show() {
    const words = $("search").value.trim().toLowerCase();
    remember("stocks", $("search").value);
    const found = stocks.filter(s => `${s.name} ${s.ticker ?? ""}`.toLowerCase().includes(words));
    if (found.length) sortTable($("list"), cols, found, "owners");
    else $("list").innerHTML = "<p>No stock matches. Try part of the company's name.</p>";
  }
  $("search").value = remember("stocks") ?? "";
  $("search").oninput = show;
  show();
});
