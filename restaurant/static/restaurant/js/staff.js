/* Staff screens: kitchen board, inventory, reservation slots, customer order tracking */
(function () {
  const board = document.getElementById("board");
  if (board) {
    async function refresh() {
      try {
        const html = await (await fetch("/staff/orders/?partial=1", { credentials: "same-origin" })).text();
        if (!document.hidden) board.innerHTML = html;
      } catch (e) { /* offline: keep stale board */ }
    }
    board.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-status]"); if (!b) return;
      b.disabled = true;
      try { await api(`/api/orders/${b.dataset.id}/status/`, { status: b.dataset.status }); await refresh(); toast("Order updated"); }
      catch (err) { toast(err.message, true); b.disabled = false; }
    });
    setInterval(refresh, 15000);
  }

  document.querySelectorAll("[data-stock-form]").forEach((f) => f.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const r = await api(`/api/inventory/${f.dataset.stockForm}/`, { delta: f.delta.value || null, level: f.level.value || null });
      toast("Stock updated"); setTimeout(() => location.reload(), 400);
    } catch (err) { toast(err.message, true); }
  }));

  // reservation slot suggestions
  document.querySelectorAll("[data-slots]").forEach((root) => {
    const date = root.querySelector("[name=date]"), guests = root.querySelector("[name=guests]"),
          when = root.querySelector("[name=when]"), box = root.querySelector(".slots");
    async function load() {
      if (!date.value) return;
      box.innerHTML = '<span class="muted"><span class="spinner"></span> Checking tables…</span>';
      try {
        const r = await api(`/api/reservations/slots/?date=${date.value}&guests=${guests.value || 2}`);
        box.innerHTML = r.slots.length ? r.slots.map((s) => `<button type="button" class="chip" data-v="${s.value}">${s.label}</button>`).join("")
          : '<span class="muted">No free tables that day for this party size. Try another date.</span>';
      } catch (e) { box.innerHTML = `<span class="muted">${esc(e.message)}</span>`; }
    }
    box.addEventListener("click", (e) => {
      const c = e.target.closest("[data-v]"); if (!c) return;
      when.value = c.dataset.v; box.querySelectorAll(".chip").forEach((x) => x.classList.toggle("on", x === c));
    });
    date.addEventListener("change", load); guests.addEventListener("change", load); load();
  });

  // live order tracking on "My orders"
  document.querySelectorAll("[data-track]").forEach((el) => {
    const id = el.dataset.track;
    setInterval(async () => {
      try {
        const s = await api(`/api/orders/${id}/state/`);
        if (s.status !== el.dataset.status) location.reload();
      } catch (e) {}
    }, 10000);
  });
  document.querySelectorAll("[data-cancel-order]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Cancel this order?")) return;
    try { await api(`/api/orders/${b.dataset.cancelOrder}/cancel/`, {}); location.reload(); } catch (e) { toast(e.message, true); }
  }));
})();
