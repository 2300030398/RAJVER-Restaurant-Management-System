/* Manager: AI description generator + reports charts + AI insights */
(function () {
  const gen = document.getElementById("ai-desc");
  if (gen) gen.addEventListener("click", async () => {
    const g = (n) => document.getElementById("id_" + n);
    if (!g("item_name").value.trim()) { toast("Enter the dish name first.", true); return; }
    gen.disabled = true; const old = gen.textContent; gen.innerHTML = '<span class="spinner"></span> Writing…';
    try {
      const r = await api("/api/ai/describe/", { name: g("item_name").value, category: g("category").value,
        vegetarian: g("is_vegetarian").checked, spice: g("spice_level").value });
      g("description").value = r.description; toast(r.source === "gemini" ? "Description written by Gemini" : "Draft description added");
    } catch (e) { toast(e.message, true); }
    gen.disabled = false; gen.textContent = old;
  });

  const dataEl = document.getElementById("report-data");
  if (!dataEl) return;
  const d = JSON.parse(dataEl.textContent);

  // revenue columns (inline SVG)
  const W = 620, H = 220, pad = 28, max = Math.max(1, ...d.daily.map((x) => x.revenue)) * 1.1, bw = (W - pad * 2) / d.daily.length;
  document.getElementById("chart-daily").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Revenue for the last 7 days">` +
    [0, .5, 1].map((t) => `<line x1="${pad}" x2="${W - pad}" y1="${H - 30 - t * (H - 60)}" y2="${H - 30 - t * (H - 60)}" stroke="#D9E1D8"/>` +
      `<text x="0" y="${H - 26 - t * (H - 60)}" font-size="10" fill="#5F7273">${t ? money(max * t / 1.1 / 1000 * 1000) : ""}</text>`).join("") +
    d.daily.map((x, i) => { const h = (x.revenue / max) * (H - 60), bx = pad + i * bw + bw * .18, last = i === d.daily.length - 1;
      return `<rect x="${bx}" y="${H - 30 - h}" width="${bw * .64}" height="${h}" rx="5" fill="${last ? "#F0A30A" : "#14505A"}"><title>${x.label}: ${money(x.revenue)} (${x.orders} orders)</title></rect>` +
        `<text x="${bx + bw * .32}" y="${H - 12}" text-anchor="middle" font-size="11" fill="#5F7273">${esc(x.label)}</text>`; }).join("") + "</svg>";

  const pmax = Math.max(1, ...d.popular.map((p) => p.qty));
  document.getElementById("chart-popular").innerHTML = d.popular.length ? d.popular.map((p) =>
    `<div class="hbar"><span>${esc(p.emoji)} ${esc(p.name)}</span><div class="track"><i style="width:${p.qty / pmax * 100}%"></i></div><b>${p.qty}</b></div>`).join("")
    : '<div class="empty"><strong>No sales yet</strong>Paid orders will show up here.</div>';

  const labels = { starter: "Starters", main: "Main course", bread: "Breads & rice", dessert: "Desserts", beverage: "Beverages" };
  const cmax = Math.max(1, ...d.categories.map((c) => +c.revenue));
  document.getElementById("chart-cat").innerHTML = d.categories.map((c) =>
    `<div class="hbar"><span>${labels[c.category] || c.category}</span><div class="track"><i style="width:${c.revenue / cmax * 100}%"></i></div><b>${money(c.revenue / 1000)}k</b></div>`).join("");

  const forecastBtn = document.getElementById("get-forecast");
  if (forecastBtn) forecastBtn.addEventListener("click", async () => {
    forecastBtn.disabled = true;
    const old = forecastBtn.textContent;
    forecastBtn.textContent = "Forecasting…";
    try {
      const r = await api("/api/ai/forecast/", {});
      document.getElementById("forecast-summary").textContent = r.summary;
      document.getElementById("forecast-values").innerHTML = r.forecast.map((x) =>
        `<div class="hbar"><span>Day ${x.day}</span><div class="track"><i style="width:${Math.min(100, x.revenue / Math.max(1, ...r.forecast.map(y => y.revenue)) * 100)}%"></i></div><b>${money(x.revenue)}</b></div>`).join("");
      document.getElementById("forecast-src").textContent = r.source === "gemini"
        ? "Gemini AI explanation + local trend calculation"
        : "Local trend model (works without a Gemini API key)";
    } catch (e) { toast(e.message, true); }
    forecastBtn.disabled = false;
    forecastBtn.textContent = old;
  });

  const btn = document.getElementById("get-insights");
  btn.addEventListener("click", async () => {
    btn.disabled = true; const old = btn.textContent; btn.innerHTML = '<span class="spinner"></span> Analysing…';
    try {
      const r = await api("/api/ai/insights/", {});
      document.getElementById("insights").textContent = r.insights;
      document.getElementById("insight-src").innerHTML = `<span class="dot ${r.source === "gemini" ? "live" : ""}"></span>${r.source === "gemini" ? "Analysed by Gemini AI" : "Rule-based summary (add a Gemini key for full AI analysis)"}`;
    } catch (e) { toast(e.message, true); }
    btn.disabled = false; btn.textContent = old;
  });
})();
