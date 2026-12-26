start(async () => {
  const home = await getJSON("home.json");
  const funds = home.funds.map(([n, id, name, value, net, heavy]) => ({n, id, name, value, net, heavy}));
  const box = $("swarm"), under = $("under");
  let group = "all", picked = null, moves = {}, dots = [], near = null, width = 0;

  // ---------- where each circle goes ----------
  // Left or right shows how much the fund sold or bought. Up and down means nothing: circles only move
  // apart so they don't overlap.
  function place(list, wide, high, range) {
    const left = 12, x = f => wide / 2 + Math.max(-1, Math.min(1, f.net / range)) * (wide / 2 - left - 26);
    const total = Math.sqrt(list.reduce((sum, f) => sum + f.value, 0));
    // Returns the circles in place, or null as soon as one doesn't fit.
    function tryScale(scale) {
      const done = [];
      for (const f of list) {                                    // biggest first, so they get the middle
        const r = Math.min(high * .2, Math.max(2.2, Math.sqrt(f.value) / total * scale)), cx = Math.max(r + 2, Math.min(wide - r - 2, x(f)));
        const close = done.filter(d => Math.abs(d.x - cx) < d.r + r + 1.5);
        // The free spots nearest the middle line are just above or below a circle already there.
        const spots = [0];
        for (const d of close) { const y = Math.sqrt((d.r + r + 1.5) ** 2 - (d.x - cx) ** 2); spots.push(d.y - y, d.y + y); }
        spots.sort((a, b) => Math.abs(a) - Math.abs(b));
        const y = spots.find(s => close.every(d => (d.x - cx) ** 2 + (d.y - s) ** 2 >= (d.r + r + 1.4) ** 2));
        if (Math.abs(y) + r > high / 2) return null;
        done.push({f, x: cx, y, r});
      }
      return done;
    }
    // Guess a size, then go halfway up or down depending on whether it fit. Six guesses get close enough.
    const biggest = Math.sqrt(wide * high * .5 / Math.PI);
    let best = tryScale(biggest), low = 0, top = best ? 0 : biggest;
    for (let i = 0; i < 6 && top; i++) { const middle = (low + top) / 2, found = tryScale(middle); if (found) { best = found; low = middle; } else top = middle; }
    return best ?? tryScale(0) ?? [];
  }

  const look = f => {
    if (picked) { const s = moves[f.n]; return s ? `lit ${{buy: "b", sell: "s"}[SIDE[s.status]] ?? "h"}` : ""; }
    return f.net >= .01 ? "b" : f.net <= -.01 ? "s" : "";
  };
  // Big circles have room for the fund's name, one word to a line.
  function label(d) {
    const words = d.f.name.split(" ").slice(0, Math.floor(d.r * 1.5 / 16)), top = high() / 2 - 17 + d.y - (words.length - 1) * 8 + 5;
    return `<text class="name ${look(d.f)}" text-anchor="middle">${words.map((w, i) => `<tspan x="${d.x.toFixed(1)}" y="${(top + i * 16).toFixed(1)}">${esc(w)}</tspan>`).join("")}</text>`;
  }
  const high = () => Math.max(340, Math.min(500, innerHeight * .52));
  function draw() {
    width = box.clientWidth;
    const list = funds.filter(f => group === "all" || !f.heavy).sort((a, b) => b.value - a.value);
    const tall = high(), sizes = funds.map(f => Math.abs(f.net)).sort((a, b) => a - b);
    const range = Math.max(.1, Math.ceil(sizes[Math.floor(sizes.length * .95)] * 10) / 10), middle = tall / 2 - 17;
    dots = place(list, width, tall - 40, range);
    const tick = (p, words, anchor = "middle") => `<text x="${p}" y="${tall - 8}" text-anchor="${anchor}">${words}</text>`;
    const edge = width / 2 - 38;
    box.innerHTML = `<svg viewBox="0 0 ${width} ${tall}" role="group" tabindex="0" aria-label="${plural(list.length, "fund")} as circles. Use the left and right arrow keys to move between them, and Enter to open one.">
      <line class="axis" x1="0" x2="${width}" y1="${tall - 30}" y2="${tall - 30}"/><line class="zero" x1="${width / 2}" x2="${width / 2}" y1="0" y2="${tall - 30}"/>
      ${tick(4, `Sold ${range * 100}%${width > 500 ? " or more" : "+"}`, "start")}${width > 700 ? tick(width / 2 - edge / 2, `Sold ${range * 50}%`) + tick(width / 2 + edge / 2, `Bought ${range * 50}%`) : ""}${tick(width / 2, "Even")}${tick(width - 4, `Bought ${range * 100}%${width > 500 ? " or more" : "+"}`, "end")}
      <g class="${picked ? "dim" : ""}">${dots.map((d, i) => `<circle data-i="${i}" cx="${d.x.toFixed(1)}" cy="${(middle + d.y).toFixed(1)}" r="${d.r.toFixed(1)}" class="${look(d.f)}"/>`).join("")}${picked ? "" : dots.filter(d => d.r > 24 && d.f.name.split(" ").every(w => w.length * 7.4 < d.r * 1.8)).map(label).join("")}</g></svg><div class="tip" hidden></div>`;
    dots.forEach(d => d.y += middle);
    near = null;
  }

  // ---------- pointing at a fund ----------
  function point(i) {
    const tip = box.querySelector(".tip"), circles = box.querySelectorAll("circle");
    if (near !== null) circles[near]?.classList.remove("at");
    near = i;
    tip.hidden = i === null;
    box.querySelector("svg").setAttribute("aria-describedby", "tip");
    if (i === null) return;
    const {f, x, y, r} = dots[i], move = picked && moves[f.n];
    circles[i].classList.add("at");
    tip.id = "tip";
    tip.innerHTML = `${esc(f.name)}<small>${money(f.value)} reported. ${Math.abs(f.net) < .01 ? "Bought and sold about the same" : `${f.net > 0 ? "Bought more than it sold" : "Sold more than it bought"}, by ${percent(Math.abs(f.net))} of its value`}.${move ? `<br>${esc(picked.name)}: ${changeWords(move)}` : ""}</small>`;
    tip.style.left = Math.max(0, Math.min(width - tip.offsetWidth, x - tip.offsetWidth / 2)) + "px";
    tip.style.top = (y - r - tip.offsetHeight - 8 < -40 ? y + r + 8 : y - r - tip.offsetHeight - 8) + "px";
  }
  // Small circles are hard to hit with a finger, so a tap picks the closest one within reach.
  function closest(e) {
    const b = box.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
    let best = null, least = 22;
    dots.forEach((d, i) => { const gap = Math.hypot(d.x - x, d.y - y) - d.r; if (gap < least) { least = gap; best = i; } });
    return best;
  }
  const openFund = i => location.href = `fund.html?f=${dots[i].f.id}`;
  box.onpointermove = e => { if (e.pointerType === "mouse") { const i = closest(e); if (i !== near) point(i); } };
  box.onpointerleave = e => { if (e.pointerType === "mouse" && near !== null) point(null); };
  // With a mouse, one click opens the fund. With a finger, the first tap names it and the second opens it.
  let finger = false;
  box.onpointerdown = e => finger = e.pointerType !== "mouse";
  box.onclick = e => { const i = closest(e); if (i === null) return near !== null && point(null); if (!finger || i === near) openFund(i); else point(i); };
  box.onkeydown = e => {
    const by = {ArrowRight: 1, ArrowLeft: -1}[e.key];
    if (e.key === "Enter" && near !== null) openFund(near);
    if (!by) return;
    e.preventDefault();
    const order = dots.map((d, i) => i).sort((a, b) => dots[a].x - dots[b].x), now = order.indexOf(near);
    point(order[now < 0 ? (by > 0 ? 0 : order.length - 1) : (now + by + order.length) % order.length]);
  };

  // ---------- following one stock ----------
  const owned = home.owned.map(toRanked).slice(0, 6);
  async function follow(cusip) {
    if (!cusip) { picked = null; moves = {}; draw(); return say(); }
    const stock = await getJSON(`stocks/${cusip}.json`);
    picked = {cusip, name: shortName(stock.name)};
    moves = Object.fromEntries(stock.now.map(([n, s, change]) => [n, {status: STATUS[s], change}]));
    draw(); say();
  }
  function say() {
    const chips = `<div class="chips">${owned.map(s => `<button data-s="${esc(s.cusip)}" aria-pressed="${s.cusip === picked?.cusip}">${esc(listName(s, owned))}</button>`).join("")}</div>`;
    if (!picked) return under.innerHTML = `<span>Follow a stock:</span>${chips}`;
    const list = Object.values(moves), some = side => list.filter(m => SIDE[m.status] === side).length;
    under.innerHTML = `${chips}<span class="mark buy">${some("buy")} bought</span><span class="mark sell">${some("sell")} sold</span><span class="mark">${some(undefined)} didn't change</span><a href="stock.html?s=${esc(picked.cusip)}">Open ${esc(picked.name)}</a>`;
  }
  under.onclick = e => { const b = e.target.closest("[data-s]"); if (b) follow(b.dataset.s === picked?.cusip ? null : b.dataset.s); };

  segmented($("kinds"), {all: "All funds", pickers: "Stock pickers"}, group, v => { group = v; draw(); });
  draw(); say();
  new ResizeObserver(() => { if (box.clientWidth !== width) draw(); }).observe(box);

  // ---------- the lists below ----------
  const pull = (id, list) => { const stocks = list.map(toRanked).slice(0, 6), most = longest(stocks); $(id).innerHTML = stocks.map(s => `<div class="pull"><span>${stockLink(s)}<small>${s.buyers} bought, ${s.sellers} sold</small></span>${tug(s, most)}</div>`).join("") || `<p class="note">None this quarter.</p>`; };
  pull("bought", home.bought); pull("sold", home.sold);
  $("who").textContent = `Counts ${plural(home.reported, "stock picker")}. Trading-heavy funds are left out.`;
  $("next").innerHTML = updateCard();
});
