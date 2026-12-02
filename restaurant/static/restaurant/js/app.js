/* Shared helpers + AI concierge widget */
const CUR = document.body.dataset.cur || "₹";
const csrf = () => document.querySelector('meta[name="csrf"]').content;
const money = (n) => CUR + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 0 });
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(url, body, method) {
  const opts = { method: method || (body === undefined ? "GET" : "POST"), headers: { "X-CSRFToken": csrf() } };
  if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(url, opts); } catch (e) { throw new Error("Network problem. Check your connection and try again."); }
  let data = {};
  try { data = await res.json(); } catch (e) { /* non-JSON */ }
  if (res.status === 401) { location.href = "/login/?next=" + encodeURIComponent(location.pathname + location.search); throw new Error("Please sign in."); }
  if (!res.ok) throw new Error(data.error || "Something went wrong. Try again.");
  return data;
}

let toastTimer;
function toast(msg, isErr) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.classList.toggle("err", !!isErr); t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 3200);
}
function store(key, val) {
  try { if (val === undefined) return JSON.parse(localStorage.getItem(key)); localStorage.setItem(key, JSON.stringify(val)); } catch (e) { return null; }
}

/* ---------- AI concierge chat ---------- */
(function () {
  const fab = document.getElementById("chat-fab"), panel = document.getElementById("chat-panel");
  if (!fab) return;
  const log = panel.querySelector(".chat-log"), form = panel.querySelector("form"), input = form.querySelector("input");
  const history = [];
  const add = (text, who) => { const d = document.createElement("div"); d.className = "msg " + who; d.textContent = text; log.appendChild(d); log.scrollTop = log.scrollHeight; return d; };
  const toggle = () => { panel.classList.toggle("open"); if (panel.classList.contains("open")) input.focus(); };
  fab.addEventListener("click", toggle);
  panel.querySelector("[data-close]").addEventListener("click", toggle);
  add("Namaste! I'm your AI concierge. Ask me what to order, what's spicy, vegetarian picks, or how to book a table.", "bot");
  async function send(text) {
    if (!text.trim()) return;
    add(text, "me"); input.value = "";
    const wait = add("Thinking…", "bot typing");
    try {
      const r = await api("/api/ai/chat/", { message: text, history });
      wait.className = "msg bot"; wait.textContent = r.reply;
      history.push({ role: "user", text }, { role: "bot", text: r.reply });
    } catch (e) { wait.className = "msg bot"; wait.textContent = e.message; }
    log.scrollTop = log.scrollHeight;
  }
  form.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
  panel.querySelectorAll("[data-q]").forEach((b) => b.addEventListener("click", () => send(b.dataset.q)));
  window.askConcierge = (q) => { if (!panel.classList.contains("open")) toggle(); send(q); };
})();

/* ---------- AI recommender (hero + planner page) ---------- */
function mountRecommender(root) {
  const out = root.querySelector("[data-picks]");
  const state = { diet: "any", spice: "any" };
  root.querySelectorAll("[data-pref]").forEach((c) => c.addEventListener("click", () => {
    const [k, v] = c.dataset.pref.split(":");
    state[k] = state[k] === v ? "any" : v;
    root.querySelectorAll(`[data-pref^="${k}:"]`).forEach((x) => x.classList.toggle("on", x.dataset.pref === `${k}:${state[k]}`));
  }));
  root.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target, btn = f.querySelector("button[type=submit]");
    btn.disabled = true; out.innerHTML = '<p class="muted"><span class="spinner"></span> Planning your meal…</p>';
    try {
      const r = await api("/api/ai/recommend/", {
        mood: f.mood.value, diet: state.diet, spice: state.spice,
        budget: f.budget ? f.budget.value : "", party: f.party ? f.party.value : 1,
      });
      out.innerHTML = (r.summary ? `<p>${esc(r.summary)}</p>` : "") + '<div class="picks">' + r.picks.map((p) =>
        `<div class="pick"><span class="em">${esc(p.emoji)}</span><div><b>${esc(p.name)}</b><small>${esc(p.reason)}</small></div><span class="pr">${money(p.price)}</span></div>`).join("") + "</div>" +
        `<div class="src"><span class="dot ${r.source === "gemini" ? "live" : ""}"></span>${r.source === "gemini" ? "Picked by Gemini AI" : "Smart suggestions (add a Gemini key for full AI)"}</div>` +
        `<p style="margin-top:12px"><a class="btn gold sm" href="/menu/">Order from the menu</a></p>`;
    } catch (err) { out.innerHTML = `<p class="muted">${esc(err.message)}</p>`; }
    btn.disabled = false;
  });
}
document.querySelectorAll("[data-recommender]").forEach(mountRecommender);
