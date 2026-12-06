// Phân tích nâng cao: phân bố sai số, thật vs dự báo, MAE theo giờ — tính từ các dự báo đã đối chiếu trong database.
import { api, query } from "../api.js";
import { chart } from "../charts.js";
import { icon } from "../icons.js";
import { emptyState, errorState, num, onClick, skeleton, STATIONS } from "../ui.js";

export default {
  title: "Phân tích nâng cao",
  subtitle: "Sai số của mô hình trên các dự báo đã có quan trắc thật",
  async render(view, ctx) {
    view.innerHTML = `<div class="stack">
      <section class="card"><div class="seg-row"><label class="field">Trạm<select class="input" id="st"><option value="">Tất cả 12 trạm</option>${STATIONS.map(s => `<option>${s}</option>`).join("")}</select></label>
        <span class="sub" id="meta"></span></div></section>
      <div id="body"><div class="card">${skeleton({ lines: 4, block: true })}</div></div></div>`;
    const $ = s => view.querySelector(s);
    async function load() {
      const body = $("#body");
      try {
        const d = await api("/api/v1/db/analysis" + query({ station: $("#st").value }));
        if (!ctx.alive()) return;
        $("#meta").textContent = `${d.n.toLocaleString("vi-VN")} dự báo đã đối chiếu`;
        if (!d.n) { body.innerHTML = `<div class="card">${emptyState("Chưa có dữ liệu để phân tích", "Cần vài dự báo đã có quan trắc thật của giờ kế tiếp. Chờ khoảng 1–2 phút sau khi service nhận dữ liệu.")}</div>`; return; }
        const biasTxt = d.bias > 0.5 ? "dự báo thấp hơn thực tế một chút (thật − dự báo > 0)" : d.bias < -0.5 ? "dự báo cao hơn thực tế một chút" : "gần như không lệch hệ thống";
        body.innerHTML = `<div class="stack">
          <div class="grid cols-3">
            <div class="card kpi"><div class="ico">${icon("target", 20)}</div><div><div class="label">MAE</div><div class="value">${num(d.mae)} <small>µg/m³</small></div></div></div>
            <div class="card kpi"><div class="ico">${icon("scale", 20)}</div><div><div class="label">Độ lệch trung bình (bias)</div><div class="value">${num(d.bias)} <small>µg/m³</small></div><div class="hint">${biasTxt}</div></div></div>
            <div class="card kpi"><div class="ico">${icon("sigma", 20)}</div><div><div class="label">Số mẫu</div><div class="value">${d.n.toLocaleString("vi-VN")}</div></div></div></div>
          <div class="grid cols-2">
            <section class="card"><div class="card-head"><div><h2>Phân bố sai số</h2><p class="sub">Thật − dự báo (µg/m³) · cột cao quanh 0 là tốt</p></div></div><div class="chart-box"><canvas id="cHist"></canvas></div></section>
            <section class="card"><div class="card-head"><div><h2>Thật so với dự báo</h2><p class="sub">Điểm càng gần đường chéo càng chính xác</p></div></div><div class="chart-box"><canvas id="cScatter"></canvas></div></section></div>
          <section class="card"><div class="card-head"><div><h2>MAE theo giờ trong ngày</h2><p class="sub">Giờ của thời điểm được dự báo (giờ Bắc Kinh)</p></div></div><div class="chart-box short"><canvas id="cHour"></canvas></div></section></div>`;
        chart($("#cHist"), { type: "bar", data: { labels: d.histogram.labels, datasets: [{ data: d.histogram.counts, backgroundColor: "#6C5CE7", borderRadius: 6 }] },
          options: { plugins: { legend: { display: false } }, scales: { x: { ticks: { font: { size: 10 }, maxRotation: 50 } }, y: { beginAtZero: true } } } });
        const max = Math.max(10, ...d.scatter.map(p => Math.max(p.x, p.y)));
        chart($("#cScatter"), { type: "scatter", data: { datasets: [
          { label: "Dự báo", data: d.scatter, backgroundColor: "rgba(108,92,231,.45)", pointRadius: 3 },
          { label: "Lý tưởng", type: "line", data: [{ x: 0, y: 0 }, { x: max, y: max }], borderColor: "#F4A261", borderDash: [5, 3], pointRadius: 0, borderWidth: 1.5 }] },
          options: { scales: { x: { title: { display: true, text: "Thực tế (µg/m³)" }, min: 0, max }, y: { title: { display: true, text: "Dự báo (µg/m³)" }, min: 0, max } } } });
        chart($("#cHour"), { type: "line", data: { labels: d.mae_by_hour.map(h => h.hour + "h"), datasets: [{ label: "MAE", data: d.mae_by_hour.map(h => h.mae), borderColor: "#6C5CE7", backgroundColor: "rgba(108,92,231,.12)", fill: true, tension: .3, pointRadius: 3 }] },
          options: { plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } } });
      } catch (err) {
        body.innerHTML = `<div class="card">${errorState(err.message, "retry")}</div>`;
        onClick(body, "#retry", load);
      }
    }
    $("#st").addEventListener("change", load);
    load();
  },
};
