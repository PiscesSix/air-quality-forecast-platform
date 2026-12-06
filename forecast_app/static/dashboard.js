// AirScope dashboard: gọi Forecast API cùng origin (URL tương đối), polling mỗi 5 giây.
const POLL_MS = 5000;
const REQUIRED = 25;
const LEVELS = [
  { max: 12,       label: "Tốt",        color: "#2e9e5b", hint: "Không khí sạch" },
  { max: 35.4,     label: "Trung bình", color: "#d4a20a", hint: "Chấp nhận được" },
  { max: 55.4,     label: "Kém",        color: "#ef8a1c", hint: "Nhóm nhạy cảm nên hạn chế ra ngoài" },
  { max: 150.4,    label: "Xấu",        color: "#d1453b", hint: "Mọi người nên hạn chế ra ngoài" },
  { max: 250.4,    label: "Rất xấu",    color: "#8e44ad", hint: "Cảnh báo sức khỏe" },
  { max: Infinity, label: "Nguy hại",   color: "#7a1f2b", hint: "Khẩn cấp" },
];
// Vị trí tương đối (vĩ độ, kinh độ xấp xỉ) — chỉ để vẽ sơ đồ
const COORDS = {
  Aotizhongxin: [40.00, 116.40], Changping: [40.22, 116.23], Dingling: [40.29, 116.22],
  Dongsi: [39.93, 116.42], Guanyuan: [39.93, 116.36], Gucheng: [39.91, 116.18],
  Huairou: [40.33, 116.63], Nongzhanguan: [39.94, 116.46], Shunyi: [40.13, 116.65],
  Tiantan: [39.89, 116.41], Wanliu: [39.99, 116.29], Wanshouxigong: [39.88, 116.35],
};
const MODEL_NAMES = { baseline_lag1: "Baseline (pm25_lag_1)", persistence: "Persistence (PM2.5 tại t)",
  random_forest: "Random Forest", voting: "Voting (triển khai)", stacking: "Stacking" };
const level = (v) => LEVELS.find((l) => v <= l.max);
const $ = (id) => document.getElementById(id);
const fmt = (v, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? "--" : Number(v).toFixed(d));
const shortTime = (iso) => iso.slice(5, 16).replace("T", " ");
const STATIONS = Object.keys(COORDS);

let chart = null;
let selected = localStorage.getItem("station") || "Dongsi";
let lastForecasts = {};

async function getJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url} → ${r.status}`);
  return r.json();
}

function selectStation(st) {
  selected = st; localStorage.setItem("station", st); $("stationSelect").value = st; refresh();
}

function showTab(name) {
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === "tab-" + name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  history.replaceState(null, "", "#" + name);
  if (name === "overview" && chart) chart.resize();
  document.dispatchEvent(new CustomEvent("tabchange", { detail: name }));
}

function renderStatus(s) {
  let state = "wait", text = "Đang kết nối…";
  if (s.consumer_state === "reconnecting") { state = "bad"; text = "Đang kết nối lại…"; }
  else if (s.consumer_state === "connected" && s.overall_status === "ready") { state = "ok"; text = "Realtime · đang nhận dữ liệu"; }
  else if (s.consumer_state === "connected") { state = "warm"; text = "Đang khởi động (warming up)"; }
  else if (s.consumer_state === "backfilling") { state = "warm"; text = "Đang nạp dữ liệu gần nhất…"; }
  $("statePill").dataset.s = state; $("stateText").textContent = text;
  $("sessionId").textContent = s.source_session_id ? s.source_session_id.slice(0, 8) : "--";
  $("sequence").textContent = s.last_sequence >= 0 ? s.last_sequence : "--";
  $("sourceTime").textContent = s.source_datetime ? shortTime(s.source_datetime) : "--";
  const warming = s.overall_status !== "ready";
  $("warmBanner").hidden = !warming;
  if (warming) {
    const pts = Object.values(s.buffer_points || {});
    const minPts = pts.length ? Math.min(...pts) : 0;
    $("warmBar").style.width = Math.min(100, (minPts / REQUIRED) * 100) + "%";
    $("warmText").textContent = `Đã có ${minPts}/${REQUIRED} giờ ở trạm ít dữ liệu nhất (${s.buffer_ready_stations}/12 trạm sẵn sàng).`;
  }
}

function renderTable(forecasts, observations, status) {
  const obs = Object.fromEntries(observations.map((o) => [o.station, o]));
  lastForecasts = Object.fromEntries(forecasts.map((f) => [f.station, f]));
  $("forecastTable").innerHTML = STATIONS.slice().sort().map((st) => {
    const f = lastForecasts[st], o = obs[st];
    const lv = f ? level(f.predicted_pm25) : null;
    const diff = f && o && o.pm25 !== null ? f.predicted_pm25 - o.pm25 : null;
    const dcls = diff === null ? "" : diff > 0 ? "up" : "down";
    return `<tr data-station="${st}" class="${st === selected ? "sel" : ""}">
      <td>${st}</td><td class="num">${fmt(o ? o.pm25 : null, 0)}</td>
      <td class="num"><b>${fmt(f ? f.predicted_pm25 : null, 0)}</b></td>
      <td class="num ${dcls}">${diff === null ? "--" : (diff > 0 ? "+" : "") + diff.toFixed(0)}</td>
      <td>${lv ? `<span class="dot" style="background:${lv.color}"></span>${lv.label}` : '<span class="muted">chờ dữ liệu</span>'}</td>
      <td class="num">${fmt((status.recent_mae_by_station || {})[st])}</td></tr>`;
  }).join("");
  drawMap();
}

function drawMap() {
  const lats = STATIONS.map((s) => COORDS[s][0]), lons = STATIONS.map((s) => COORDS[s][1]);
  const [la0, la1, lo0, lo1] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)];
  const x = (lon) => 30 + ((lon - lo0) / (lo1 - lo0)) * 260, y = (lat) => 190 - ((lat - la0) / (la1 - la0)) * 160;
  let svg = '<g stroke="#cbd6c9" stroke-width=".6" fill="none">';
  for (let i = 1; i < 6; i++) svg += `<path d="M${i * 53} 0V220M0 ${i * 37}H320"/>`;
  svg += '</g><text x="8" y="14">N ↑</text>';
  STATIONS.forEach((st) => {
    const f = lastForecasts[st], c = f ? level(f.predicted_pm25).color : "#9aa8a0", sel = st === selected;
    const px = x(COORDS[st][1]), py = y(COORDS[st][0]);
    svg += `<g class="st" data-station="${st}"><circle cx="${px}" cy="${py}" r="${sel ? 9 : 6}" fill="${c}" fill-opacity=".85" stroke="${sel ? "#192d25" : "#fff"}" stroke-width="${sel ? 2 : 1.2}"/>` +
      (sel ? `<text x="${px + 12}" y="${py + 4}" style="fill:#192d25;font-weight:600">${st}</text>` : `<title>${st}</title>`) + "</g>";
  });
  $("stationMap").innerHTML = svg;
}

function renderStation(d) {
  $("chartStation").textContent = "Trạm " + d.station;
  const latest = d.latest;
  $("observedPm25").textContent = latest ? fmt(latest.observed_pm25, 0) : "--";
  $("predictedPm25").textContent = latest ? fmt(latest.predicted_pm25, 0) : "--";
  $("forecastFor").textContent = latest ? `Cho ${shortTime(latest.forecast_time)}` : "Mô hình Voting";
  const card = $("aqiCard");
  if (latest) {
    const lv = level(latest.predicted_pm25);
    $("aqiLabel").textContent = lv.label; $("aqiLabel").style.color = lv.color; $("aqiHint").textContent = lv.hint;
  } else {
    $("aqiLabel").textContent = "--"; $("aqiLabel").style.color = "";
    $("aqiHint").textContent = d.status === "warming_up" ? `đang thu thập (${d.buffer_points}/${d.required_points} giờ)` : "chờ dữ liệu";
  }
  $("recentMae").textContent = fmt(d.recent_mae);
  $("maeHint").textContent = d.recent_mae === null ? "chưa đủ quan trắc để đối chiếu" : "24 giờ gần nhất";
  drawChart(d.history);
}

function drawChart(history) {
  if (!window.Chart) { $("chartNote").textContent = "Không tải được Chart.js (CDN) — biểu đồ tạm ẩn."; return; }
  const times = new Set();
  history.forEach((r) => { times.add(r.observation_time); times.add(r.forecast_time); });
  const axis = [...times].sort(), idx = Object.fromEntries(axis.map((t, i) => [t, i]));
  const observed = axis.map(() => null), predicted = axis.map(() => null);
  history.forEach((r) => {
    observed[idx[r.observation_time]] = r.observed_pm25;
    predicted[idx[r.forecast_time]] = r.predicted_pm25;
    if (r.actual_pm25 !== null) observed[idx[r.forecast_time]] = r.actual_pm25;
  });
  const data = { labels: axis.map(shortTime), datasets: [
    { label: "Quan trắc", data: observed, borderColor: "#186c56", backgroundColor: "rgba(24,108,86,.12)", fill: true, borderWidth: 2.2, pointRadius: 0, tension: .25, spanGaps: true },
    { label: "Dự báo +1 giờ", data: predicted, borderColor: "#a8532f", borderWidth: 2, borderDash: [4, 3], pointRadius: 0, tension: .25, spanGaps: true },
  ]};
  if (!chart) {
    chart = new Chart($("forecastChart"), { type: "line", data, options: {
      responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: "index", intersect: false },
      scales: { y: { beginAtZero: true, grid: { color: "#e3e9e1" }, border: { display: false } },
                x: { grid: { display: false }, ticks: { maxTicksLimit: 7, maxRotation: 0 } } },
      plugins: { legend: { position: "top", align: "start", labels: { usePointStyle: true, boxWidth: 24 } } } } });
  } else { chart.data = data; chart.update("none"); }
  $("chartNote").textContent = history.length ? "" : "Biểu đồ xuất hiện khi trạm có đủ 25 giờ dữ liệu.";
}

function renderModel(m) {
  const meta = m.meta || {}, t = m.test_metrics || {}, b = (m.baseline_metrics || {}).persistence || {};
  $("perfList").innerHTML = [["MAE kiểm thử", `${fmt(t.mae, 2)} µg/m³`], ["RMSE kiểm thử", `${fmt(t.rmse, 2)} µg/m³`],
    ["R² kiểm thử", fmt(t.r2, 3)], ["MAE baseline", `${fmt(b.mae, 2)} µg/m³`]]
    .map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
  const all = m.all_test_metrics || {};
  $("compareTable").innerHTML = Object.keys(MODEL_NAMES).filter((k) => all[k]).map((k) =>
    `<tr${k === m.model_type ? ' class="sel"' : ""}><td>${MODEL_NAMES[k]}</td><td class="num">${fmt(all[k].mae, 2)}</td><td class="num">${fmt(all[k].rmse, 2)}</td><td class="num">${fmt(all[k].r2, 3)}</td></tr>`).join("");
  const hp = meta.hyperparameters || {}, rf = hp.rf || {}, et = hp.et || {}, hgb = hp.hgb || {};
  $("modelInfo").innerHTML = [["Phiên bản", m.model_version], ["Loại", m.model_type],
    ["Random Forest", rf.n_estimators ? `${rf.n_estimators} cây · depth ${rf.max_depth} · w 0.40` : "--"],
    ["Extra Trees", et.n_estimators ? `${et.n_estimators} cây · depth ${et.max_depth} · w 0.35` : "--"],
    ["HistGradientBoosting", hgb.max_iter ? `${hgb.max_iter} vòng · w 0.25` : "--"],
    ["Dữ liệu train", meta.train_range ? `${meta.train_range[0].slice(0, 10)} → ${meta.train_range[1].slice(0, 10)}` : "--"],
    ["Kích thước file", meta.joblib_mb ? `${meta.joblib_mb} MB` : "--"], ["scikit-learn", meta.sklearn_version || "--"],
    ["Ngày train", meta.trained_at || "--"]].map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
  const cols = m.feature_columns || [];
  $("featureCount").textContent = `${cols.length} đặc trưng · lag/rolling chỉ dùng dữ liệu quá khứ`;
  $("featureChips").innerHTML = cols.map((c) => `<span>${c}</span>`).join("");
}

async function refresh() {
  try {
    const [status, latest, obs, station] = await Promise.all([
      getJSON("/api/v1/status"), getJSON("/api/v1/forecasts/latest"),
      getJSON("/api/v1/observations/latest"), getJSON(`/api/v1/forecasts/${encodeURIComponent(selected)}`),
    ]);
    renderStatus(status); renderTable(latest.forecasts, obs.observations, status); renderStation(station);
    $("updatedAt").textContent = "Cập nhật " + new Date().toLocaleTimeString("vi-VN");
  } catch (e) {
    $("statePill").dataset.s = "bad"; $("stateText").textContent = "Mất kết nối tới Forecast API — đang thử lại…";
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const select = $("stationSelect");
  if (!STATIONS.includes(selected)) selected = "Dongsi";
  select.value = selected;
  select.addEventListener("change", () => selectStation(select.value));
  $("forecastTable").addEventListener("click", (e) => { const tr = e.target.closest("tr[data-station]"); if (tr) selectStation(tr.dataset.station); });
  $("stationMap").addEventListener("click", (e) => { const g = e.target.closest("[data-station]"); if (g) selectStation(g.dataset.station); });
  document.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  document.querySelectorAll("[data-goto]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); showTab(a.dataset.goto); }));
  const h = location.hash.slice(1); if (["overview", "model", "data", "report"].includes(h)) showTab(h);
  try { renderModel(await getJSON("/api/v1/model")); } catch (e) { $("perfList").innerHTML = "<dt>Chưa tải được thông tin model</dt><dd></dd>"; }
  refresh(); setInterval(refresh, POLL_MS);
});
