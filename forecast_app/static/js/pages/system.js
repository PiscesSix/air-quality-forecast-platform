// Hệ thống: trạng thái consumer, nguồn dữ liệu, database, nhật ký reset.
import { api } from "../api.js";
import { icon } from "../icons.js";
import { esc, int, kpi, localTime, shortTime } from "../ui.js";

export default {
  title: "Hệ thống",
  subtitle: "Consumer realtime, buffer, database và nhật ký reset",
  async render(view, ctx) {
    view.innerHTML = `<div class="stack"><div class="grid cols-4" id="k">
      ${kpi("radio-tower", "Consumer", "—", "", "kState")}${kpi("activity", "Sự kiện đã nhận", "—", "", "kEv")}
      ${kpi("refresh-cw", "Lần kết nối lại", "—", "", "kRe")}${kpi("database", "Database", "—", "", "kDb")}</div>
      <div class="grid cols-2">
        <section class="card"><div class="card-head"><h2>Phiên dữ liệu</h2></div><div class="kv" id="sess"></div></section>
        <section class="card"><div class="card-head"><h2>Buffer theo trạm</h2><span class="sub">cần ≥ 25 giờ để dự báo</span></div><div id="buf" class="stack" style="gap:10px"></div></section></div>
      <section class="card"><div class="card-head"><h2>Nhật ký reset gần đây</h2></div><div class="table-wrap"><table class="data"><thead><tr><th>Lúc</th><th>Lý do</th><th>Session</th></tr></thead><tbody id="resets"></tbody></table></div></section></div>`;
    const $ = s => view.querySelector(s);
    const set = (id, v, h) => { $("#" + id).querySelector(".value").innerHTML = v; $("#" + id).querySelector(".hint").textContent = h || ""; };
    const row = (ico, k, v) => `<div class="kv-row">${icon(ico, 18)}<div><div class="kv-label">${k}</div><div class="kv-value" style="word-break:break-all">${v}</div></div></div>`;
    ctx.poll(async () => {
      const s = await api("/api/v1/status");
      if (!ctx.alive()) return;
      set("kState", esc(s.consumer_state), s.last_error ? esc(s.last_error) : "không có lỗi");
      set("kEv", int(s.event_count), `sequence ${s.last_sequence}`);
      set("kRe", int(s.reconnect_count), "backoff lũy thừa, có trần");
      const db = s.database || {};
      set("kDb", esc(String(db.backend || "—").split("/")[0]), `${int(db.saved_events ?? 0)} event đã lưu · ${int(db.errors ?? 0)} lỗi ghi`);
      $("#sess").innerHTML = row("link", "session_id", esc(s.source_session_id || "—")) + row("calendar", "Thời điểm dữ liệu (giờ BK)", shortTime(s.source_datetime))
        + row("sprout", "Cycle của simulator", s.cycle ?? "—") + row("timer", "Dự báo gần nhất", localTime(s.latest_forecast_at));
      $("#buf").innerHTML = Object.entries(s.buffer_points).map(([st, n]) =>
        `<div><div class="bar-label"><span>${esc(st)}</span><span>${n}/${s.buffer_hours}</span></div><div class="progress"><i style="width:${n / s.buffer_hours * 100}%"></i></div></div>`).join("") || '<p class="sub">Chưa có dữ liệu.</p>';
      $("#resets").innerHTML = s.recent_resets.length ? [...s.recent_resets].reverse().map(r =>
        `<tr><td>${localTime(r.at)}</td><td>${esc(r.reason)}</td><td>${esc(r.session_id || "—")}</td></tr>`).join("")
        : '<tr><td colspan="3" class="sub">Chưa có lần reset nào.</td></tr>';
    }, 5000);
  },
};
