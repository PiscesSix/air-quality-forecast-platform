// Dashboard: gọi Forecast API cùng origin (URL tương đối), polling mỗi 5 giây.
const POLL_MS = 5000;
const REQUIRED = 25;
const LEVELS = [
  { max: 12,    label: "Tốt",              color: "#2e9e5b", hint: "Không khí sạch" },
  { max: 35.4,  label: "Trung bình",       color: "#e0b400", hint: "Chấp nhận được" },
  { max: 55.4,  label: "Kém",              color: "#ef8a1c", hint: "Nhóm nhạy cảm nên hạn chế ra ngoài" },
  { max: 150.4, label: "Xấu",              color: "#e0453a", hint: "Ai cũng nên hạn chế ra ngoài" },
  { max: 250.4, label: "Rất xấu",          color: "#8e44ad", hint: "Cảnh báo sức khỏe" },
  { max: Infinity, label: "Nguy hại",      color: "#7a1f2b", hint: "Khẩn cấp" },
];
const level = (v) => LEVELS.find((l) => v <= l.max);
const $ = (id) => document.getElementById(id);
const fmt = (v, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? "--" : Number(v).toFixed(d));
const shortTime = (iso) => iso.slice(5, 16).replace("T", " ");

let chart = null;
let selected = localStorage.getItem("station") || "Dongsi";
let model = null;

async function getJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url} → ${r.status}`);
  return r.json();
}

function renderStatus(s) {
  const pill = $("statePill");
  let cls = "pill-wait", text = "Đang kết nối…";
  if (s.consumer_state === "reconnecting") { cls = "pill-bad"; text = "Đang kết nối lại…"; }
  else if (s.consumer_state === "connected" && s.overall_status === "ready") { cls = "pill-ok"; text = "Realtime · đang nhận dữ liệu"; }
  else if (s.consumer_state === "connected") { cls = "pill-warm"; text = "Đang khởi động (warming up)"; }
  else if (s.consumer_state === "backfilling") { cls = "pill-warm"; text = "Đang nạp dữ liệu gần nhất…"; }
  pill.className = "pill " + cls;
  $("stateText").textContent = text;
  $("sessionId").textContent = s.source_session_id ? s.source_session_id.slice(0, 8) : "--";
  $("sequence").textContent = s.last_sequence >= 0 ? s.last_sequence : "--";
  $("sourceTime").textContent = s.source_datetime ? shortTime(s.source_datetime) : "--";

  const warming = s.overall_status !== "ready";
  $("warmBanner").hidden = !warming;
  if (warming) {
    const pts = Object.values(s.buffer_points || {});
    const minPts = pts.length ? Math.min(...pts) : 0;
    $("warmBar").style.width = Math.min(100, (minPts / REQUIRED) * 100) + "%";
    $("warmText").textContent = `Đã có ${minPts}/${REQUIRED} giờ quan trắc ở trạm ít dữ liệu nhất ` +
      `(${s.buffer_ready_stations}/12 trạm sẵn sàng).`;
  }
}

function renderTable(forecasts, observations, status) {
  const obs = Object.fromEntries(observations.map((o) => [o.station, o]));
  const fc = Object.fromEntries(forecasts.map((f) => [f.station, f]));
  const rows = [...document.querySelectorAll("#stationSelect option")].map((o) => o.value).map((st) => {
    const f = fc[st], o = obs[st];
    const lv = f ? level(f.predicted_pm25) : null;
    const mae = fmt((status.recent_mae_by_station || {})[st]);
    return `<tr data-station="${st}" class="${st === selected ? "sel" : ""}">
      <td>${st}</td><td>${fmt(o ? o.pm25 : null)}</td><td><b>${fmt(f ? f.predicted_pm25 : null)}</b></td>
      <td>${lv ? `<span class="dot" style="background:${lv.color}"></span>${lv.label}` : '<span class="muted">chờ dữ liệu</span>'}</td>
      <td>${mae}</td></tr>`;
  });
  $("forecastTable").innerHTML = rows.join("");
}

function renderStation(d) {
  $("chartStation").textContent = d.station;
  const latest = d.latest;
  $("observedPm25").textContent = latest ? fmt(latest.observed_pm25) : "--";
  $("predictedPm25").textContent = latest ? fmt(latest.predicted_pm25) : "--";
  $("forecastFor").textContent = latest ? `µg/m³ · lúc ${shortTime(latest.forecast_time)}` : "µg/m³";
  const card = $("aqiCard");
  if (latest) {
    const lv = level(latest.predicted_pm25);
    $("aqiLabel").textContent = lv.label; $("aqiLabel").style.color = lv.color;
    $("aqiHint").textContent = lv.hint; card.style.borderTopColor = lv.color;
  } else {
    $("aqiLabel").textContent = "--"; $("aqiLabel").style.color = "";
    $("aqiHint").textContent = d.status === "warming_up"
      ? `đang thu thập dữ liệu (${d.buffer_points}/${d.required_points} giờ)` : "chờ dữ liệu";
    card.style.borderTopColor = "";
  }
  $("recentMae").textContent = fmt(d.recent_mae);
  $("maeHint").textContent = d.recent_mae === null ? "chưa có đủ quan trắc để đối chiếu" : "µg/m³ · 24 giờ gần nhất";
  drawChart(d.history);
}

function drawChart(history) {
  if (!window.Chart) { $("chartNote").textContent = "Không tải được Chart.js (CDN) — biểu đồ tạm ẩn."; return; }
  const label = (iso) => shortTime(iso);
  const times = new Set();
  history.forEach((r) => { times.add(r.observation_time); times.add(r.forecast_time); });
  const axis = [...times].sort();
  const idx = Object.fromEntries(axis.map((t, i) => [t, i]));
  const observed = axis.map(() => null), predicted = axis.map(() => null);
  history.forEach((r) => {
    observed[idx[r.observation_time]] = r.observed_pm25;
    predicted[idx[r.forecast_time]] = r.predicted_pm25;
    if (r.actual_pm25 !== null) observed[idx[r.forecast_time]] = r.actual_pm25;
  });
  const data = { labels: axis.map(label), datasets: [
    { label: "Quan trắc", data: observed, borderColor: "#17202b", backgroundColor: "#17202b", borderWidth: 2, pointRadius: 0, tension: .25, spanGaps: true },
    { label: "Dự báo (+1h)", data: predicted, borderColor: "#2563eb", backgroundColor: "#2563eb", borderWidth: 2, borderDash: [6, 3], pointRadius: 0, tension: .25, spanGaps: true },
  ]};
  if (!chart) {
    chart = new Chart($("forecastChart"), { type: "line", data, options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: "index", intersect: false },
      scales: { y: { beginAtZero: true, title: { display: true, text: "PM2.5 (µg/m³)" } },
                x: { ticks: { maxTicksLimit: 8, maxRotation: 0 } } },
      plugins: { legend: { position: "bottom" } } } });
  } else { chart.data = data; chart.update("none"); }
  $("chartNote").textContent = history.length ? "" : "Biểu đồ sẽ xuất hiện khi trạm có đủ 25 giờ dữ liệu.";
}

function renderModel(m) {
  const t = m.test_metrics || {}, meta = m.meta || {};
  const b = (m.baseline_metrics || {}).persistence || {};
  const rows = [
    ["Phiên bản", m.model_version], ["Loại", m.model_type],
    ["Train", meta.train_range ? `${meta.train_range[0].slice(0, 10)} → ${meta.train_range[1].slice(0, 10)}` : "--"],
    ["MAE test", t.mae !== undefined ? fmt(t.mae, 2) : "--"], ["RMSE test", t.rmse !== undefined ? fmt(t.rmse, 2) : "--"],
    ["R² test", t.r2 !== undefined ? fmt(t.r2, 3) : "--"], ["MAE baseline*", b.mae !== undefined ? fmt(b.mae, 2) : "--"],
    ["Số feature", meta.n_features || "--"], ["Ngày train", meta.trained_at || "--"],
  ];
  $("modelInfo").innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("") +
    `<dt class="muted" style="grid-column:1/-1;font-size:12px">*baseline persistence: dự báo = PM2.5 hiện tại</dt>`;
}

async function refresh() {
  try {
    const [status, latest, obs, station] = await Promise.all([
      getJSON("/api/v1/status"), getJSON("/api/v1/forecasts/latest"),
      getJSON("/api/v1/observations/latest"), getJSON(`/api/v1/forecasts/${encodeURIComponent(selected)}`),
    ]);
    renderStatus(status);
    renderTable(latest.forecasts, obs.observations, status);
    renderStation(station);
    $("updatedAt").textContent = "Cập nhật " + new Date().toLocaleTimeString("vi-VN");
  } catch (e) {
    $("statePill").className = "pill pill-bad";
    $("stateText").textContent = "Mất kết nối tới Forecast API — đang thử lại…";
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const select = $("stationSelect");
  if ([...select.options].some((o) => o.value === selected)) select.value = selected; else selected = select.value;
  select.addEventListener("change", () => { selected = select.value; localStorage.setItem("station", selected); refresh(); });
  $("forecastTable").addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-station]");
    if (tr) { select.value = selected = tr.dataset.station; localStorage.setItem("station", selected); refresh(); }
  });
  try { model = await getJSON("/api/v1/model"); renderModel(model); } catch (e) { $("modelInfo").innerHTML = "<dt>Chưa tải được thông tin model</dt><dd></dd>"; }
  refresh();
  setInterval(refresh, POLL_MS);
});
