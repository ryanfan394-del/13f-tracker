start(async () => {
  const first = await getJSON("stocks.json");
  let stocks = first.stocks.map(toStock), complete = stocks.length === first.total;
  const cols = [
    {key: "name", label: "Stock", html: stockLink}, {key: "owners", label: "Owners", html: s => s.owners || "–"},
    {key: "value", label: "Value", html: s => s.owners ? money(s.value) : "–"},
    {key: "buyers", label: "Buyers", html: s => s.buyers || "–"}, {key: "sellers", label: "Sellers", html: s => s.sellers || "–"},
  ];
  function show() {
    const words = $("search").value.trim().toLowerCase(), found = stocks.filter(s => s.words.includes(words));
    remember("stocks", $("search").value);
    $("count").textContent = complete ? plural(found.length, "stock") : `The ${stocks.length} most owned. Loading the rest.`;
    if (found.length) sortTable($("list"), cols, found, "owners");
    else $("list").innerHTML = complete ? "<p>No stock matches. Try part of the company's name.</p>" : "";
  }
  $("search").value = remember("stocks") ?? "";
  $("search").oninput = show;
  show();
  if (!complete) { stocks = stocks.concat((await getJSON("stocks-rest.json")).map(toStock)); complete = true; show(); }
});
