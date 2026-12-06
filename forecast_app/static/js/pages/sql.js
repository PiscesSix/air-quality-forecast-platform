// Dữ liệu SQL: chỉ tài khoản admin. Xem bảng và chạy một câu SELECT chỉ đọc.
import { api } from "../api.js";
import { getAuth } from "../auth.js";
import { icon } from "../icons.js";
import { errorState, esc, int, loginPrompt } from "../ui.js";

const SAMPLE = "SELECT station, COUNT(*) AS so_du_bao, ROUND(AVG(abs_error), 2) AS mae\nFROM forecasts\nWHERE actual_pm25 IS NOT NULL\nGROUP BY station\nORDER BY station";

export default {
  title: "Dữ liệu SQL",
  subtitle: "Xem trực tiếp các bảng trong database (chỉ đọc, chỉ dành cho quản trị)",
  async render(view, ctx) {
    const auth = getAuth();
    if (!auth) { view.innerHTML = `<div class="card">${loginPrompt("Trang này chỉ mở cho tài khoản quản trị. Đăng nhập bằng tài khoản admin.")}</div>`; return; }
    if (!auth.user.is_admin) {
      view.innerHTML = `<div class="card"><div class="state error">${icon("triangle-alert", 34)}<b>Chỉ dành cho quản trị viên</b>
        <p>Bạn đang đăng nhập bằng <b>${esc(auth.user.username)}</b>. Đăng xuất rồi vào lại bằng tài khoản admin (mật khẩu là biến <code class="inl">ADMIN_PASSWORD</code> của service).</p></div></div>`;
      return;
    }
    view.innerHTML = `<div class="stack">
      <section class="card"><div class="card-head"><div><h2>Các bảng</h2><p class="sub" id="dbName">—</p></div></div>
        <div class="chips" id="tables" style="gap:8px"></div></section>
      <section class="card" id="viewer" hidden><div class="card-head"><div><h2 id="vTitle"></h2><p class="sub" id="vSub"></p></div>
        <div class="btn-row"><button class="btn ghost small" id="vPrev">${icon("chevron-left", 14)}Trước</button><button class="btn ghost small" id="vNext">Sau${icon("chevron-right", 14)}</button></div></div>
        <div class="table-wrap"><table class="data sql-data" id="vTable"></table></div></section>
      <section class="card"><div class="card-head"><div><h2>Câu lệnh SQL</h2><p class="sub">Một câu SELECT hoặc WITH · tối đa 500 dòng · không dùng được <code class="inl">password_hash</code></p></div></div>
        <textarea class="input" id="sql" rows="5" spellcheck="false">${esc(SAMPLE)}</textarea>
        <div class="btn-row" style="margin-top:10px"><button class="btn" id="run">${icon("terminal", 16)}Chạy</button><span class="sub" id="msg"></span></div>
        <div class="table-wrap" style="margin-top:12px"><table class="data sql-data" id="result"></table></div></section></div>`;
    const $ = s => view.querySelector(s);
    const grid = (table, d) => {
      table.innerHTML = `<thead><tr>${d.columns.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>`
        + d.rows.map(r => `<tr>${r.map(v => `<td>${v === null ? '<span class="sub">NULL</span>' : esc(v)}</td>`).join("")}</tr>`).join("") + "</tbody>";
    };
    const v = { name: null, offset: 0, total: 0, limit: 20 };

    async function openTable(name, offset = 0) {
      Object.assign(v, { name, offset });
      try {
        const d = await api(`/api/v1/sql/tables/${encodeURIComponent(name)}?limit=${v.limit}&offset=${offset}`, { auth: true });
        if (!ctx.alive()) return;
        v.total = d.total;
        $("#viewer").hidden = false;
        $("#vTitle").textContent = name;
        $("#vSub").textContent = `${int(d.total)} dòng · mới nhất trước · ${offset + 1}–${Math.min(offset + v.limit, d.total)}`;
        grid($("#vTable"), d);
        $("#vPrev").disabled = offset <= 0; $("#vNext").disabled = offset + v.limit >= d.total;
      } catch (err) { $("#msg").textContent = err.message; }
    }
    try {
      const d = await api("/api/v1/sql/tables", { auth: true });
      if (!ctx.alive()) return;
      $("#dbName").textContent = `Database: ${d.database}`;
      $("#tables").innerHTML = d.tables.map(t => `<button class="chip" data-t="${esc(t.name)}">${esc(t.name)} · ${int(t.rows)}</button>`).join("");
    } catch (err) { $("#tables").innerHTML = errorState(err.message); }
    $("#tables").addEventListener("click", e => { const b = e.target.closest("[data-t]"); if (b) openTable(b.dataset.t); });
    $("#vPrev").addEventListener("click", () => openTable(v.name, Math.max(0, v.offset - v.limit)));
    $("#vNext").addEventListener("click", () => openTable(v.name, v.offset + v.limit));
    async function run() {
      $("#msg").textContent = "Đang chạy…";
      try {
        const d = await api("/api/v1/sql/query", { method: "POST", auth: true, body: { sql: $("#sql").value } });
        grid($("#result"), d);
        $("#msg").textContent = `${d.rows.length} dòng${d.truncated ? " (đã cắt ở 500)" : ""} · ${d.elapsed_ms} ms`;
      } catch (err) { $("#result").innerHTML = ""; $("#msg").textContent = err.message; }
    }
    $("#run").addEventListener("click", run);
    $("#sql").addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") run(); });
  },
};
