// So sánh mô hình: bảng valid/test, biểu đồ MAE, MAE theo trạm, cấu hình triển khai và đánh đổi kích thước.
import { api } from "../api.js";
import { chart } from "../charts.js";
import { icon } from "../icons.js";
import { errorState, esc, MODEL_COLORS, MODEL_NAMES, num, onClick, skeleton, STATIONS } from "../ui.js";

export default {
  title: "So sánh mô hình",
  subtitle: "Baseline, Random Forest, Voting và Stacking trên tập chia theo thời gian",
  async render(view, ctx) {
    view.innerHTML = `<div class="stack"><div class="card">${skeleton({ lines: 5, block: true })}</div></div>`;
    let model, metrics;
    try {
      [model, metrics] = await Promise.all([api("/api/v1/model"), api("/api/v1/metrics")]);
    } catch (err) {
      view.innerHTML = `<div class="card">${errorState(err.message, "retry")}</div>`;
      onClick(view, "#retry", () => this.render(view, ctx));
      return;
    }
    if (!ctx.alive()) return;
    const meta = model.meta || {}, hp = meta.hyperparameters || {};
    const deployed = model.model_type;
    let split = "test";

    view.innerHTML = `<div class="stack">
      <section class="card">
        <div class="card-head"><div><h2>Bảng so sánh</h2><p class="sub">PM2.5 +1 giờ · µg/m³ · fit trên train (2013-03 → 2015-12)</p></div>
          <div class="segmented" id="seg"><button data-s="test" class="active">Kiểm thử</button><button data-s="valid">Validation</button></div></div>
        <div class="table-wrap"><table class="data"><thead><tr><th>Mô hình</th><th class="num">MAE</th><th class="num">RMSE</th><th class="num">R²</th><th></th></tr></thead>
          <tbody id="rows"></tbody></table></div>
        <p class="sub">Persistence = dự báo bằng PM2.5 hiện tại. <code class="inl">pm25_lag_1</code> là baseline theo slide hướng dẫn.</p>
      </section>
      <div class="grid cols-2">
        <section class="card"><div class="card-head"><div><h2>MAE theo mô hình</h2><p class="sub">Càng thấp càng tốt</p></div></div>
          <div class="chart-box"><canvas id="cModels"></canvas></div></section>
        <section class="card"><div class="card-head"><div><h2>MAE theo trạm</h2><p class="sub">${esc(MODEL_NAMES[deployed] || deployed)} so với persistence (kiểm thử)</p></div></div>
          <div class="chart-box"><canvas id="cStations"></canvas></div></section>
      </div>
      <div class="grid cols-2">
        <section class="card"><div class="card-head"><div><h2>Cấu hình triển khai</h2><p class="sub">Voting = 0.40 RF + 0.35 ExtraTrees + 0.25 HistGB</p></div></div>
          <div class="kv">
            ${kv("layers", "Random Forest", hp.rf ? `${hp.rf.n_estimators} cây · depth ${hp.rf.max_depth} · leaf ${hp.rf.min_samples_leaf}` : "—")}
            ${kv("layers", "Extra Trees", hp.et ? `${hp.et.n_estimators} cây · depth ${hp.et.max_depth} · leaf ${hp.et.min_samples_leaf}` : "—")}
            ${kv("zap", "HistGradientBoosting", hp.hgb ? `${hp.hgb.max_iter} vòng · lr ${hp.hgb.learning_rate}` : "—")}
            ${kv("calendar", "Dữ liệu train (fit cuối)", meta.train_range ? `${meta.train_range[0].slice(0, 10)} → ${meta.train_range[1].slice(0, 10)}` : "—")}
            ${kv("save", "Kích thước file", meta.joblib_mb ? `${meta.joblib_mb} MB` : "—")}
            ${kv("cpu", "scikit-learn / Python", `${meta.sklearn_version || "—"} / ${meta.python_version || "—"}`)}
          </div></section>
        <section class="card"><div class="card-head"><div><h2>Đánh đổi kích thước</h2><p class="sub">Render free: 512 MB RAM, GitHub chặn file &gt; 100 MB</p></div></div>
          <div class="table-wrap"><table class="data"><thead><tr><th>Cấu hình</th><th class="num">MAE test</th><th class="num">File</th></tr></thead><tbody>
            <tr><td>Slide (300 cây, depth 24) · RF</td><td class="num">10,83</td><td class="num">462 MB</td></tr>
            <tr><td>Medium (100 cây) · Voting</td><td class="num">10,62</td><td class="num">62 MB</td></tr>
            <tr class="best"><td><b>Deploy (60 cây, depth 14)</b> · Voting</td><td class="num">10,69</td><td class="num">18,7 MB</td></tr></tbody></table></div>
          <div class="insight">${icon("lightbulb", 16)}<p>Giảm kích thước khoảng 25 lần chỉ làm MAE đổi dưới 0,1 µg/m³: tín hiệu chính nằm ở PM2.5 hiện tại và các lag/rolling gần nhất.</p></div></section>
      </div>
      <div class="grid cols-2">
        <section class="card"><div class="card-head"><div><h2>Mức độ quan trọng của đặc trưng</h2><p class="sub">Random Forest · báo cáo huấn luyện</p></div></div>
          <img class="figure" src="/static/img/feature_importance.png" alt="Feature importance" loading="lazy"></section>
        <section class="card"><div class="card-head"><div><h2>Đặc trưng đầu vào</h2><p class="sub">${(model.feature_columns || []).length} cột · lag/rolling chỉ dùng quá khứ (shift 1)</p></div></div>
          <div class="chips">${(model.feature_columns || []).map(c => `<span>${esc(c)}</span>`).join("")}</div></section>
      </div>
    </div>`;
    const $ = s => view.querySelector(s);

    function table() {
      const all = metrics.overall[split] || {};
      const best = Object.keys(all).reduce((a, b) => (all[a].mae <= all[b].mae ? a : b));
      $("#rows").innerHTML = Object.keys(MODEL_NAMES).filter(k => all[k]).map(k => `<tr${k === deployed ? ' class="best"' : ""}>
        <td><span style="display:inline-block;width:10px;height:10px;border-radius:3px;background:${MODEL_COLORS[k]};margin-right:8px"></span>${MODEL_NAMES[k]}</td>
        <td class="num">${num(all[k].mae)}</td><td class="num">${num(all[k].rmse)}</td><td class="num">${num(all[k].r2, 3)}</td>
        <td>${k === deployed ? '<span class="badge best">Triển khai</span> ' : ""}${k === best ? '<span class="badge fast">MAE thấp nhất</span>' : ""}</td></tr>`).join("");
      const keys = Object.keys(MODEL_NAMES).filter(k => all[k]);
      chart($("#cModels"), { type: "bar", data: { labels: keys.map(k => MODEL_NAMES[k].split(" (")[0]),
        datasets: [{ label: "MAE", data: keys.map(k => all[k].mae), backgroundColor: keys.map(k => MODEL_COLORS[k]), borderRadius: 8 }] },
        options: { plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } } });
    }
    function stationChart() {
      const by = (metrics.by_station || {}).test || {};
      const a = by[deployed] || {}, b = by.persistence || {};
      chart($("#cStations"), { type: "bar", data: { labels: STATIONS,
        datasets: [{ label: MODEL_NAMES[deployed]?.split(" (")[0] || deployed, data: STATIONS.map(s => (a[s] || {}).mae), backgroundColor: MODEL_COLORS[deployed], borderRadius: 4 },
                   { label: "Persistence", data: STATIONS.map(s => (b[s] || {}).mae), backgroundColor: MODEL_COLORS.persistence, borderRadius: 4 }] },
        options: { scales: { x: { ticks: { maxRotation: 60, minRotation: 45, font: { size: 10 } } }, y: { beginAtZero: true } },
          plugins: { legend: { position: "top", align: "start" } } } });
    }
    $("#seg").addEventListener("click", e => {
      const b = e.target.closest("button"); if (!b) return;
      split = b.dataset.s;
      $("#seg").querySelectorAll("button").forEach(x => x.classList.toggle("active", x === b));
      table();
    });
    table();
    stationChart();
  },
};

function kv(ico, label, value) {
  return `<div class="kv-row">${icon(ico, 18)}<div><div class="kv-label">${label}</div><div class="kv-value">${esc(value)}</div></div></div>`;
}
