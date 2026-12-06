// Các trạm: lưới 12 thẻ, mỗi thẻ có PM2.5 hiện tại, dự báo, mức, MAE và tiến độ buffer.
import { api } from "../api.js";
import { icon } from "../icons.js";
import { esc, level, num, STATIONS } from "../ui.js";

const REQUIRED = 25;

export default {
  title: "Các trạm quan trắc",
  subtitle: "12 trạm tại Bắc Kinh · bấm vào một trạm để xem chi tiết",
  async render(view, ctx) {
    view.innerHTML = `<div class="stack"><div class="station-grid" id="grid"></div>
      <p class="sub">${icon("info", 14)} Mỗi trạm giữ buffer 48 giờ; cần ${REQUIRED} giờ mới có dự báo. Mức màu theo thang PM2.5 (AQI Mỹ rút gọn).</p></div>`;
    const grid = view.querySelector("#grid");
    grid.innerHTML = STATIONS.map(st => `<div class="card skeleton" style="height:150px"></div>`).join("");
    async function refresh() {
      const [latest, obs, status] = await Promise.all([api("/api/v1/forecasts/latest"), api("/api/v1/observations/latest"), api("/api/v1/status")]);
      if (!ctx.alive()) return;
      const f = Object.fromEntries(latest.forecasts.map(x => [x.station, x]));
      const o = Object.fromEntries(obs.observations.map(x => [x.station, x]));
      grid.innerHTML = STATIONS.map(st => {
        const fc = f[st], ob = o[st], lv = fc ? level(fc.predicted_pm25) : null;
        const pts = (status.buffer_points || {})[st] || 0;
        const diff = fc && ob && ob.pm25 !== null ? fc.predicted_pm25 - ob.pm25 : null;
        const mae = (status.recent_mae_by_station || {})[st];
        return `<div class="card st-card" data-st="${esc(st)}" tabindex="0">
          <div class="top"><span class="name">${esc(st)}</span>
            ${lv ? `<span class="badge" style="background:${lv.color}22;color:${lv.color}">${lv.label}</span>` : '<span class="badge neutral">warming up</span>'}</div>
          <div class="big">${num(fc ? fc.predicted_pm25 : null, 0)} <small>µg/m³ dự báo +1h</small></div>
          <div class="row"><span>Hiện tại</span><b>${num(ob ? ob.pm25 : null, 0)}</b></div>
          <div class="row"><span>Thay đổi</span><b class="${diff === null ? "" : diff > 0 ? "up" : "down"}">${diff === null ? "—" : (diff > 0 ? "+" : "") + diff.toFixed(0)}</b></div>
          <div class="row"><span>MAE gần đây</span><b>${num(mae, 1)}</b></div>
          <div class="progress" title="Buffer ${pts}/${REQUIRED} giờ"><i style="width:${Math.min(100, pts / REQUIRED * 100)}%"></i></div></div>`;
      }).join("");
    }
    grid.addEventListener("click", e => { const c = e.target.closest("[data-st]"); if (c) ctx.setStation(c.dataset.st); });
    grid.addEventListener("keydown", e => { if (e.key === "Enter") { const c = e.target.closest("[data-st]"); if (c) ctx.setStation(c.dataset.st); } });
    ctx.poll(refresh, 5000);
  },
};
