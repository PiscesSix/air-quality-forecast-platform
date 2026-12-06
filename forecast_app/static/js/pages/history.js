// Lịch sử dự báo đã lưu trong database: lọc theo trạm/ngày, phân trang, xuất Excel (cần đăng nhập).
import { api, download, query } from "../api.js";
import { getAuth } from "../auth.js";
import { icon } from "../icons.js";
import { errorState, esc, int, kpi, localTime, num, onClick, shortTime, STATIONS, toast } from "../ui.js";

export default {
  title: "Lịch sử dự báo",
  subtitle: "Mọi dự báo được lưu vào database kèm quan trắc thật và sai số",
  async render(view, ctx) {
    const f = { station: "", scored_only: false, date_from: "", date_to: "", page: 1 };
    const auth = getAuth();
    view.innerHTML = `<div class="stack">
      <div class="grid cols-4" id="sum">
        ${kpi("database", "Quan trắc đã lưu", "—", "dòng · mỗi trạm mỗi giờ", "sObs")}
        ${kpi("trending-up", "Dự báo đã lưu", "—", "—", "sFc")}
        ${kpi("target", "MAE thực tế", "—", "µg/m³ · dự báo đã đối chiếu", "sMae")}
        ${kpi("sigma", "RMSE thực tế", "—", "µg/m³", "sRmse")}
      </div>
      <section class="card">
        <div class="card-head"><div><h2>Bộ lọc</h2><p class="sub">Ngày tính theo giờ Việt Nam (UTC+7) lúc dự báo được ghi</p></div>
          <div class="btn-row"><button class="btn ghost small" id="reset">Xóa lọc</button>
            <button class="btn small" id="xls" ${auth ? "" : "disabled"} title="${auth ? "Xuất các dòng đang lọc" : "Đăng nhập để xuất Excel"}">${icon("download", 14)}Xuất Excel</button></div></div>
        <div class="seg-row">
          <label class="field">Trạm<select class="input" id="fStation"><option value="">Tất cả</option>${STATIONS.map(s => `<option>${s}</option>`).join("")}</select></label>
          <label class="field">Từ ngày<input class="input" type="date" id="fFrom"></label>
          <label class="field">Đến ngày<input class="input" type="date" id="fTo"></label>
          <label class="check"><input type="checkbox" id="fScored"> chỉ dòng đã có quan trắc thật</label>
        </div>
        ${auth ? "" : `<p class="sub" style="margin-top:10px">${icon("info", 13)} Muốn xuất Excel hãy <a href="#/dang-nhap">đăng nhập</a>.</p>`}
      </section>
      <section class="card">
        <div class="table-wrap"><table class="data"><thead><tr><th>Trạm</th><th>Dự báo cho (giờ BK)</th><th class="num">PM2.5 lúc dự báo</th>
          <th class="num">Dự báo +1h</th><th class="num">Thực tế</th><th class="num">Sai số</th><th>Model</th><th>Ghi lúc</th></tr></thead>
          <tbody id="rows"><tr><td colspan="8"><div class="skeleton sk-line"></div></td></tr></tbody></table></div>
        <div class="pager"><span id="info"></span><div class="btn-row"><button class="btn ghost small" id="prev">${icon("chevron-left", 14)}Trước</button>
          <span id="pg"></span><button class="btn ghost small" id="next">Sau${icon("chevron-right", 14)}</button></div></div>
      </section></div>`;
    const $ = s => view.querySelector(s);
    const params = () => query({ station: f.station, scored_only: f.scored_only, date_from: f.date_from, date_to: f.date_to });

    async function summary() {
      const s = await api("/api/v1/db/summary");
      if (!ctx.alive()) return;
      const set = (id, v, h) => { $("#" + id).querySelector(".value").textContent = v; if (h) $("#" + id).querySelector(".hint").textContent = h; };
      set("sObs", int(s.counts.observations)); set("sFc", int(s.counts.forecasts), `${int(s.scored_forecasts)} dòng đã có quan trắc thật`);
      set("sMae", num(s.overall_mae)); set("sRmse", num(s.overall_rmse));
    }
    async function load() {
      try {
        const d = await api(`/api/v1/db/forecasts${query({ station: f.station, scored_only: f.scored_only, date_from: f.date_from, date_to: f.date_to, page: f.page, page_size: 15 })}`);
        if (!ctx.alive()) return;
        $("#rows").innerHTML = d.items.length ? d.items.map(r => `<tr><td>${esc(r.station)}</td><td>${shortTime(r.forecast_time)}</td>
          <td class="num">${num(r.observed_pm25, 0)}</td><td class="num"><b>${num(r.predicted_pm25, 0)}</b></td>
          <td class="num">${num(r.actual_pm25, 0)}</td><td class="num">${r.abs_error === null ? '<span class="badge neutral">chờ</span>' : num(r.abs_error, 1)}</td>
          <td>${esc(r.model_version)}</td><td>${localTime(r.created_at)}</td></tr>`).join("")
          : `<tr><td colspan="8"><div class="state">${icon("inbox", 30)}<b>Không có dòng nào</b><p>Chưa có dự báo khớp bộ lọc — chờ vài phút sau khi service nhận quan trắc.</p></div></td></tr>`;
        $("#info").textContent = `${int(d.total)} dòng`;
        $("#pg").textContent = `Trang ${d.page}/${d.pages}`;
        $("#prev").disabled = d.page <= 1; $("#next").disabled = d.page >= d.pages;
        f.pages = d.pages;
      } catch (err) {
        $("#rows").innerHTML = `<tr><td colspan="8">${errorState(err.message)}</td></tr>`;
      }
    }
    const refilter = () => { f.page = 1; load(); };
    $("#fStation").addEventListener("change", e => { f.station = e.target.value; refilter(); });
    $("#fFrom").addEventListener("change", e => { f.date_from = e.target.value; refilter(); });
    $("#fTo").addEventListener("change", e => { f.date_to = e.target.value; refilter(); });
    $("#fScored").addEventListener("change", e => { f.scored_only = e.target.checked; refilter(); });
    $("#reset").addEventListener("click", () => {
      Object.assign(f, { station: "", scored_only: false, date_from: "", date_to: "", page: 1 });
      $("#fStation").value = ""; $("#fFrom").value = ""; $("#fTo").value = ""; $("#fScored").checked = false; load();
    });
    $("#prev").addEventListener("click", () => { if (f.page > 1) { f.page--; load(); } });
    $("#next").addEventListener("click", () => { if (f.page < (f.pages || 1)) { f.page++; load(); } });
    onClick(view, "#xls", async () => {
      const b = $("#xls"); b.disabled = true;
      try { toast(`Đã tải ${await download("/api/v1/export/forecasts.xlsx" + params())}`); }
      catch (err) { toast(err.message); }
      b.disabled = !getAuth();
    });
    summary().catch(() => {});
    load();
    ctx.poll(summary, 15000);
  },
};
