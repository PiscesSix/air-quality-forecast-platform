// Tab "Dữ liệu": đọc lịch sử đã lưu trong database, đăng nhập, xuất Excel, trang SQL (admin).
(() => {
  const $ = (id) => document.getElementById(id);
  const fmt = (v, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? "--" : Number(v).toFixed(d));
  const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const PAGE = 15;
  let page = 1, pages = 1, timer = null, user = null;
  let token = sessionStorage.getItem("token");

  const headers = () => (token ? { Authorization: "Bearer " + token } : {});
  async function api(url, opts = {}) {
    const r = await fetch(url, { cache: "no-store", ...opts, headers: { ...(opts.headers || {}), ...headers() } });
    if (!r.ok) {
      let msg = r.status + "";
      try { const b = await r.json(); msg = typeof b.detail === "string" ? b.detail : msg; } catch (e) { /* không có JSON */ }
      const err = new Error(msg); err.status = r.status; throw err;
    }
    return r;
  }

  async function loadSummary() {
    const s = await (await api("/api/v1/db/summary")).json();
    $("dbBackend").textContent = s.database;
    $("dbObs").textContent = s.counts.observations.toLocaleString("vi-VN");
    $("dbFc").textContent = s.counts.forecasts.toLocaleString("vi-VN");
    $("dbScored").textContent = `${s.scored_forecasts.toLocaleString("vi-VN")} dòng đã có quan trắc thật`;
    $("dbMae").textContent = fmt(s.overall_mae, 2);
    $("dbRmse").textContent = fmt(s.overall_rmse, 2);
    $("dbSpan").textContent = s.first_saved_at ? `từ ${s.first_saved_at.slice(0, 16).replace("T", " ")} UTC` : "chưa có dữ liệu";
    $("dbByStation").innerHTML = s.by_station.length
      ? s.by_station.map((r) => `<dt>${esc(r.station)} <span class="muted">(${r.n})</span></dt><dd>${fmt(r.mae, 2)}</dd>`).join("")
      : "<dt>Chưa có dự báo nào được đối chiếu</dt><dd></dd>";
  }

  async function loadRows() {
    const q = new URLSearchParams({ page, page_size: PAGE });
    if ($("dbStation").value) q.set("station", $("dbStation").value);
    if ($("dbScoredOnly").checked) q.set("scored_only", "true");
    const d = await (await api("/api/v1/db/forecasts?" + q)).json();
    pages = d.pages; page = Math.min(page, pages);
    $("dbPage").textContent = `${d.page}/${d.pages}`;
    $("dbPrev").disabled = d.page <= 1; $("dbNext").disabled = d.page >= d.pages;
    $("dbRows").innerHTML = d.items.length ? d.items.map((r) => `<tr><td>${esc(r.station)}</td>
      <td>${esc(r.forecast_time.slice(5, 16).replace("T", " "))}</td><td class="num"><b>${fmt(r.predicted_pm25, 0)}</b></td>
      <td class="num">${fmt(r.actual_pm25, 0)}</td><td class="num">${fmt(r.abs_error, 1)}</td></tr>`).join("")
      : '<tr><td colspan="5" class="muted">Chưa có dữ liệu — chờ vài phút sau khi service nhận quan trắc.</td></tr>';
  }

  async function reload() {
    try { await Promise.all([loadSummary(), loadRows()]); }
    catch (e) { $("dbRows").innerHTML = `<tr><td colspan="5" class="muted">Chưa đọc được database (${esc(e.message)})</td></tr>`; }
  }

  function setUser(u) {
    user = u;
    $("authForm").hidden = !!u; $("userPanel").hidden = !u;
    $("whoami").textContent = u ? u.username + (u.is_admin ? " (quản trị)" : "") : "";
    $("sqlPanel").hidden = !(u && u.is_admin);
    if (u && u.is_admin) loadTables();
  }

  async function auth(path) {
    $("authMsg").textContent = ""; $("authMsg").classList.remove("err");
    try {
      const r = await (await api("/api/v1/auth/" + path, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("authUser").value.trim(), password: $("authPass").value }) })).json();
      token = r.access_token; sessionStorage.setItem("token", token);
      $("authPass").value = ""; setUser(r.user);
    } catch (e) {
      $("authMsg").textContent = e.status === 422 ? "Tên 3–32 ký tự (chữ, số, _ . -), mật khẩu 6–72 ký tự." : e.message;
      $("authMsg").classList.add("err");
    }
  }

  async function restoreSession() {
    if (!token) return setUser(null);
    try { setUser(await (await api("/api/v1/auth/me")).json()); }
    catch (e) { token = null; sessionStorage.removeItem("token"); setUser(null); }
  }

  async function exportExcel() {
    $("exportBtn").disabled = true;
    try {
      const q = new URLSearchParams();
      if ($("dbStation").value) q.set("station", $("dbStation").value);
      if ($("dbScoredOnly").checked) q.set("scored_only", "true");
      const r = await api("/api/v1/export/forecasts.xlsx?" + q);
      const url = URL.createObjectURL(await r.blob());
      const a = Object.assign(document.createElement("a"), { href: url, download: "du_bao.xlsx" });
      document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    } catch (e) { $("authMsg").textContent = "Không xuất được: " + e.message; $("authMsg").classList.add("err"); }
    $("exportBtn").disabled = false;
  }

  async function loadTables() {
    try {
      const d = await (await api("/api/v1/sql/tables")).json();
      $("sqlTables").innerHTML = d.tables.map((t) => `<span style="cursor:pointer" data-table="${esc(t.name)}">${esc(t.name)} · ${t.rows}</span>`).join("");
    } catch (e) { $("sqlMsg").textContent = e.message; }
  }

  function showResult(d) {
    $("sqlResult").innerHTML = `<thead><tr>${d.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>` +
      d.rows.map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("") + "</tbody>";
  }

  async function runSql() {
    $("sqlMsg").classList.remove("err"); $("sqlMsg").textContent = "Đang chạy…";
    try {
      const d = await (await api("/api/v1/sql/query", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sql: $("sqlText").value }) })).json();
      showResult(d);
      $("sqlMsg").textContent = `${d.rows.length} dòng${d.truncated ? " (đã cắt ở 500)" : ""} · ${d.elapsed_ms} ms`;
    } catch (e) { $("sqlMsg").textContent = e.message; $("sqlMsg").classList.add("err"); }
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("dbStation").addEventListener("change", () => { page = 1; loadRows().catch(() => {}); });
    $("dbScoredOnly").addEventListener("change", () => { page = 1; loadRows().catch(() => {}); });
    $("dbPrev").addEventListener("click", () => { if (page > 1) { page--; loadRows().catch(() => {}); } });
    $("dbNext").addEventListener("click", () => { if (page < pages) { page++; loadRows().catch(() => {}); } });
    $("authForm").addEventListener("submit", (e) => { e.preventDefault(); auth("login"); });
    $("registerBtn").addEventListener("click", () => { if ($("authForm").reportValidity()) auth("register"); });
    $("logoutBtn").addEventListener("click", () => { token = null; sessionStorage.removeItem("token"); setUser(null); });
    $("exportBtn").addEventListener("click", exportExcel);
    $("sqlRun").addEventListener("click", runSql);
    $("sqlTables").addEventListener("click", (e) => {
      const t = e.target.closest("[data-table]"); if (!t) return;
      $("sqlText").value = `SELECT * FROM ${t.dataset.table} ORDER BY id DESC LIMIT 20`; runSql();
    });
    restoreSession();
    if (location.hash === "#data") reload();
  });

  document.addEventListener("tabchange", (e) => {
    clearInterval(timer);
    if (e.detail === "data") { reload(); timer = setInterval(reload, 15000); }
  });
})();
