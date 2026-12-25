start(async () => {
  const show = (id, items) => $(id).innerHTML = items.map(([t, b], i) => fold(t, `<p>${b}</p>`, id === "leaves" && i === 0)).join("");
  show("leaves", [["Short positions", "A fund may be betting against a stock and you'd never see it here."],
    ["Cash, most bonds and most foreign stocks", "So this is never a fund's full portfolio."],
    ["What happened since", "Filings are due 45 days after the quarter ends. A fund may have sold by then."],
    ["Trades inside the quarter", "Only holdings on the last day are reported."],
    ["Positions kept private", "The SEC can let a fund hold back a position for a while. It shows up later in an amendment."]]);
  show("numbers", [["Size", "All reported shares added up. Options are left out because filings list them at the full value of the stock they cover, which makes them look far bigger than what the fund paid."],
    ["Weight", "One stock's value divided by the fund's size."],
    ["Added and trimmed", "Based on the number of shares, not their value. If a stock rises 30% and the fund does nothing, that isn't buying. Changes under 1% count as no change."],
    ["Size of a move", "Shares bought or sold, times the price at quarter end. It's an estimate, because filings don't give the trade price."],
    ["Quarter-end price", "Value divided by shares. No price feed is used. When several funds own a stock, their prices are checked against each other."],
    ["Turnover", "Half of everything bought and sold, divided by the fund's average size over the two quarters."],
    ["Most bought and most sold", "The number of funds buying minus the number selling. Each fund counts once, so one giant fund can't decide the list. Trading-heavy funds are left out unless you include them, because they open hundreds of positions a quarter."],
    ["Unusually large moves", "Bigger than 95% of that fund's own past moves, and at least 1% of its size. A fund needs 8 earlier quarters first."]]);
  show("fixes", [["Dollars and thousands", "Filings before January 3, 2023 reported values in thousands, and some funds still do. If prices look 1,000 times off, the values are corrected and the fund's page says so."],
    ["Amendments", "A restatement replaces the original filing. A new-holdings amendment is added to it."],
    ["Stock splits", "A split is spotted when a fund's share count changes by an exact multiple while the price moves the opposite way. If no tracked fund held steady through a split, it can be missed and look like a big purchase."],
    ["Changed ID numbers", "Filings identify stocks by CUSIP. When a company's CUSIP changes, it can look like one stock was sold and another bought. Likely cases are marked."],
    ["Spin-offs", "When a company splits off part of itself, its owners are handed shares in the new company. That can look like a purchase. Ones we have checked have a note."]]);
});
