start(async meta => {
  const latest = meta.quarters.at(-1), names = Object.fromEntries(meta.funds.map(f => [f.id, f.name]));
  const [picture, groups] = await Promise.all([getJSON("picture.json"), getJSON(`home/${latest}.json`)]);
  const g = groups.pickers, funds = $("funds"), card = $("card");

  funds.innerHTML = picture.map(f => `<div class="fund"><a href="fund.html#${f.id}">${esc(f.name)}<small>${money(f.value)}</small></a>${strip(f.stocks, f.rest)}</div>`).join("");

  // Two ways to light up blocks: by kind of change, or by one stock across every fund.
  let picked = null, side = "all";
  function light() {
    funds.classList.toggle("dim", !!picked || side !== "all");
    funds.querySelectorAll("button.cell").forEach(c => c.classList.toggle("on", picked ? c.dataset.cusip === picked : c.classList.contains(side)));
  }
  const kinds = {all: "All", buy: `<span class="dot buy"></span>Bought`, sell: `<span class="dot sell"></span>Sold some`, held: `<span class="dot"></span>No change`};
  const drawKinds = () => segmented($("kinds"), kinds, side, v => { side = v; if (picked) pick(null); light(); });

  async function pick(cusip) {
    picked = cusip;
    card.classList.toggle("picked", !!cusip);
    if (!cusip) {
      card.innerHTML = `${seal("13F")}<h2>Follow one stock</h2><p>See which funds own it and what each one did.</p>
        <div class="chips">${g.owned.slice(0, 6).map(s => `<button data-cusip="${esc(s.cusip)}">${esc(shortName(s.name))}<small>${plural(s.holders.length, "fund")}</small></button>`).join("")}</div>`;
    } else {
      side = "all"; drawKinds();
      const stock = await getJSON(`stocks/${cusip}.json`);
      if (picked !== cusip) return;                       // another stock was picked while this one loaded
      const now = Object.entries(stock.funds).map(([id, list]) => [id, list.at(-1)]).filter(([, x]) => x[0] === latest)
        .map(([id, [, , , weight, status, change]]) => ({id, weight, status, change})).sort((a, b) => b.weight - a.weight);
      const owners = now.filter(x => x.status !== "sold").length;
      card.innerHTML = `${seal(cusip)}<h2>${esc(shortName(stock.name))}</h2><p>${owners ? `Owned by ${plural(owners, "fund")}` : "No tracked fund owns it now"}</p>
        <ul>${now.map(x => `<li><span>${esc(names[x.id])}</span>${changeTag(x)}</li>`).join("")}</ul>
        <div class="foot"><a href="stock.html#${esc(cusip)}">Open stock</a><button class="plain" id="clear">Clear</button></div>`;
    }
    light();
  }
  funds.onclick = e => { const c = e.target.closest("button.cell"); if (c) pick(c.dataset.cusip === picked ? null : c.dataset.cusip); };
  card.onclick = e => { const b = e.target.closest("[data-cusip]"); if (b) pick(b.dataset.cusip); if (e.target.id === "clear") pick(null); };
  addEventListener("keydown", e => { if (e.key === "Escape" && picked && !document.querySelector("dialog[open]")) pick(null); });
  drawKinds(); await pick(null);

  $("when").textContent = quarterName(latest);
  const list = stocks => { const most = Math.max(...stocks.flatMap(x => [x.buyers.length, x.sellers.length])); return stocks.map(x => `<tr><td>${stockLink(x)}<small>${x.buyers.length} bought, ${x.sellers.length} sold</small></td><td style="width:45%">${tug(x.buyers.length, x.sellers.length, most)}</td></tr>`).join(""); };
  $("bought").innerHTML = list(g.bought.slice(0, 5));
  $("sold").innerHTML = list(g.sold.slice(0, 5));
  $("next").innerHTML = updateCard(meta);
});
