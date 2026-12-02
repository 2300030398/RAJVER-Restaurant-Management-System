/* Order builder - used by the customer menu, staff POS and "edit order" screens */
(function () {
  const cfg = JSON.parse(document.getElementById("cfg").textContent);
  const KEY = "rms-cart-v1";
  const byId = Object.fromEntries(cfg.menu.map((m) => [m.id, m]));
  let cart = {}; // item_id -> qty
  let type = "dine_in";

  if (cfg.editId) cfg.initial.forEach((l) => (cart[l.item_id] = l.quantity));
  else if (cfg.mode === "customer") { const saved = store(KEY); if (saved) Object.keys(saved).forEach((k) => byId[k] && (cart[k] = saved[k])); }
  const persist = () => { if (!cfg.editId && cfg.mode === "customer") store(KEY, cart); };

  const $ = (s) => document.querySelector(s);
  const list = $("#menu-list"), lines = $("#cart-lines"), totalEl = $("#cart-total"), countEl = $("#cart-count"), go = $("#place") || { addEventListener() {}, disabled: false }; // guests see a sign-in link instead
  let cat = "all", q = "", diet = "all";

  function qtyHtml(id) {
    const n = cart[id] || 0;
    if (!n) return `<button class="btn gold add" data-add="${id}">Add</button>`;
    return `<div class="qty"><button data-dec="${id}" aria-label="Remove one">−</button><span>${n}</span><button data-add="${id}" aria-label="Add one">+</button></div>`;
  }
  function renderMenu() {
    const items = cfg.menu.filter((m) => (cat === "all" || m.category === cat) && (diet === "all" || (diet === "veg") === m.veg) &&
      (!q || (m.name + " " + m.description).toLowerCase().includes(q)));
    if (!items.length) { list.innerHTML = '<div class="empty"><strong>No dishes match</strong>Try another category or clear the search.</div>'; return; }
    list.innerHTML = cfg.categories.map((c) => {
      const rows = items.filter((m) => m.category === c.key);
      if (!rows.length) return "";
      return `<section class="menu-sec"><h2>${esc(c.label)}</h2>` + rows.map((m) => {
        const out = m.stock !== null && m.stock <= 0;
        return `<div class="dish ${out ? "soldout" : ""}" data-row="${m.id}"><span class="em">${esc(m.emoji)}</span>
          <div><div class="nm"><b>${esc(m.name)}</b><span class="leader"></span><span class="pr">${money(m.price)}</span></div>
          <p>${esc(m.description)}</p>
          <div class="meta"><span class="veg-mark ${m.veg ? "" : "non"}" title="${m.veg ? "Vegetarian" : "Non-vegetarian"}"></span>${m.veg ? "Veg" : "Non-veg"}
            ${m.spice ? `<span class="chilli" title="Spice ${m.spice}/3">${"🌶".repeat(m.spice)}</span>` : ""}
            ${m.stock !== null && m.stock > 0 && m.stock <= 8 ? `<span style="color:var(--chili)">Only ${m.stock} left</span>` : ""}</div></div>
          <div class="act" data-act="${m.id}">${out ? '<span class="pill cancelled">Sold out</span>' : qtyHtml(m.id)}</div></div>`;
      }).join("") + "</section>";
    }).join("");
  }
  function renderCart() {
    const ids = Object.keys(cart).filter((k) => cart[k] > 0);
    let total = 0, count = 0;
    lines.innerHTML = ids.length ? ids.map((id) => {
      const m = byId[id]; total += m.price * cart[id]; count += cart[id];
      return `<div class="cline"><span class="n">${esc(m.name)}</span><div class="qty"><button data-dec="${id}" aria-label="Remove one">−</button><span>${cart[id]}</span><button data-add="${id}" aria-label="Add one">+</button></div><b>${money(m.price * cart[id])}</b></div>`;
    }).join("") : '<div class="empty"><strong>Nothing here yet</strong>Add dishes from the menu.</div>';
    totalEl.textContent = money(total);
    countEl.textContent = count; const mc = $("#mobile-count"); if (mc) { mc.textContent = count + " items · " + money(total); }
    go.disabled = !ids.length;
  }
  function refreshRow(id) {
    const slot = document.querySelector(`[data-act="${id}"]`);
    if (slot && !slot.querySelector(".pill")) slot.innerHTML = qtyHtml(id);
  }
  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-add]"), d = e.target.closest("[data-dec]");
    if (a || d) {
      const id = (a || d).dataset.add || (a || d).dataset.dec; const m = byId[id];
      cart[id] = Math.max(0, (cart[id] || 0) + (a ? 1 : -1));
      if (a && m.stock !== null && cart[id] > m.stock) { cart[id] = m.stock; toast(`Only ${m.stock} of ${m.name} available.`, true); }
      if (!cart[id]) delete cart[id];
      refreshRow(id); renderCart(); persist();
    }
    const c = e.target.closest("[data-cat]"); if (c) { cat = c.dataset.cat; document.querySelectorAll("[data-cat]").forEach((x) => x.classList.toggle("on", x === c)); renderMenu(); }
    const dv = e.target.closest("[data-diet]"); if (dv) { diet = dv.dataset.diet; document.querySelectorAll("[data-diet]").forEach((x) => x.classList.toggle("on", x === dv)); renderMenu(); }
  });
  $("#menu-search").addEventListener("input", (e) => { q = e.target.value.toLowerCase().trim(); renderMenu(); });

  document.querySelectorAll("[data-type]").forEach((b) => b.addEventListener("click", () => {
    type = b.dataset.type; document.querySelectorAll("[data-type]").forEach((x) => x.classList.toggle("on", x === b));
    const t = $("#table-wrap"); if (t) t.style.display = type === "dine_in" ? "" : "none";
  }));

  go.addEventListener("click", async () => {
    const payload = { lines: Object.entries(cart).map(([item_id, quantity]) => ({ item_id: +item_id, quantity })) };
    go.disabled = true;
    try {
      if (cfg.editId) { await api(`/api/orders/${cfg.editId}/modify/`, payload); toast("Order updated"); }
      else {
        payload.order_type = type; payload.notes = ($("#notes") || {}).value || "";
        const t = $("#table"); if (t && type === "dine_in") payload.table_id = t.value || null;
        const cn = $("#cust-name"); if (cn) payload.customer_name = cn.value;
        const o = await api("/api/orders/", payload); toast(`Order #${o.id} placed`);
        if (cfg.mode === "customer") store(KEY, {});
      }
      setTimeout(() => (location.href = cfg.done_url), 700);
    } catch (e) { toast(e.message, true); go.disabled = false; }
  });

  renderMenu(); renderCart();
})();
