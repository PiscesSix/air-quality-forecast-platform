// Tổng quan: KPI của trạm đang chọn, biểu đồ quan trắc vs dự báo, sơ đồ 12 trạm, bảng so sánh trạm.
import { api } from "../api.js";
import { chart } from "../charts.js";
import { icon } from "../icons.js";
import { COORDS, esc, int, kpi, level, num, shortTime, STATIONS } from "../ui.js";

const REQUIRED = 25;

export default {
  title: "Không khí Bắc Kinh",
  subtitle: "PM2.5 realtime tại 12 trạm và dự báo cho giờ tiếp theo",
  async render(view, ctx) {
    view.innerHTML = `
    <div class="stack">
      <div class="notice info" id="warm" hidden>${icon("timer", 18)}<div style="flex:1">
        <b>Đang khởi động dữ liệu.</b> <span id="warmText"></span>
        <div class="progress" style="margin-top:8px"><i id="warmBar" style="width:0"></i></div></div></div>
      <section class="card" id="sim">
        <div class="card-head"><div><h2>Nguồn dữ liệu: simulator của giảng viên</h2>
          <p class="sub">beijing-observation-simulator.onrender.com · backfill HTTP rồi nhận realtime qua WebSocket (wss)</p></div>
          <span class="badge neutral" id="simState">—</span></div>
        <div class="grid cols-4">
          <div><div class="kv-label">Session</div><div class="kv-value" id="simSess" style="font-size:12.5px;word-break:break-all">—</div></div>
          <div><div class="kv-label">Sequence mới nhất</div><div class="kv-value" id="simSeq">—</div></div>
          <div><div class="kv-label">Thời điểm dữ liệu (giờ BK)</div><div class="kv-value" id="simTime">—</div></div>
          <div><div class="kv-label">Sự kiện đã nhận · cycle</div><div class="kv-value" id="simEv">—</div></div>
        </div></section>
      <div class="grid cols-4" id="kpis">
        ${kpi("wind", "PM2.5 hiện tại", "—", "Quan trắc gần nhất", "kObs")}
        ${kpi("trending-up", "Dự báo +1 giờ", "—", "Mô hình Voting", "kPred")}
        ${kpi("gauge", "Mức chất lượng (dự báo)", "—", "chờ dữ liệu", "kLvl")}
        ${kpi("target", "MAE gần đây", "—", "trạm đang chọn", "kMae")}
      </div>
      <div class="split">
        <section class="card">
          <div class="card-head"><div><h2>Diễn biến PM2.5 · <span id="chStation">${esc(ctx.station)}</span></h2>
            <p class="sub">Nồng độ (µg/m³): quan trắc thật và dự báo +1 giờ</p></div>
            <span class="badge neutral" id="srcBadge">simulator</span></div>
          <div class="chart-box tall"><canvas id="chart"></canvas></div>
          <p class="sub" id="chNote"></p>
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Mạng lưới quan trắc</h2><p class="sub">Màu theo mức dự báo · bấm để chọn trạm</p></div></div>
          <svg id="stationMap" viewBox="0 0 320 220" role="img" aria-label="Sơ đồ 12 trạm"></svg>
        </section>
      </div>
      <div class="split">
        <section class="card">
          <div class="card-head"><div><h2>So sánh các trạm</h2><p class="sub">PM2.5 thật từ simulator · µg/m³</p></div></div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>Trạm</th><th class="num">Hiện tại</th><th class="num">Dự báo +1h</th><th class="num">Thay đổi</th><th>Mức</th><th class="num">MAE</th></tr></thead>
            <tbody id="rows"></tbody></table></div>
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Hiệu năng mô hình</h2><p class="sub">Tập kiểm thử 2016-09 → 2017-02</p></div></div>
          <div class="kv" id="perf"><div class="skeleton sk-line"></div><div class="skeleton sk-line"></div></div>
          <p style="margin:12px 0 0"><a class="btn ghost small" href="#/so-sanh">${icon("chart-column", 14)}So sánh các mô hình</a></p>
        </section>
      </div>
    </div>`;
    const $ = id => view.querySelector("#" + id);
    let lastLatest = {};
    let lineChart = null;

    // Số liệu mô hình: tải một lần
    api("/api/v1/model").then(m => {
      if (!ctx.alive()) return;
      const t = m.test_metrics || {}, b = (m.baseline_metrics || {}).persistence || {};
      const row = (ico, k, v) => `<div class="kv-row">${icon(ico, 18)}<div><div class="kv-label">${k}</div><div class="kv-value">${v}</div></div></div>`;
      $("perf").innerHTML = row("target", "MAE kiểm thử", `${num(t.mae)} µg/m³`) + row("sigma", "RMSE kiểm thử", `${num(t.rmse)} µg/m³`)
        + row("gauge", "R² kiểm thử", num(t.r2, 3)) + row("trophy", "MAE persistence (baseline)", `${num(b.mae)} µg/m³`);
    }).catch(() => { $("perf").innerHTML = '<p class="sub">Chưa tải được thông tin mô hình.</p>'; });

    function drawMap() {
      const lats = STATIONS.map(s => COORDS[s][0]), lons = STATIONS.map(s => COORDS[s][1]);
      const [la0, la1, lo0, lo1] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)];
      const x = lon => 30 + ((lon - lo0) / (lo1 - lo0)) * 260, y = lat => 190 - ((lat - la0) / (la1 - la0)) * 160;
      let svg = '<g stroke="#E4E7F2" stroke-width=".7" fill="none">';
      for (let i = 1; i < 6; i++) svg += `<path d="M${i * 53} 0V220M0 ${i * 37}H320"/>`;
      svg += '</g><text x="8" y="14">N ↑</text>';
      STATIONS.forEach(st => {
        const f = lastLatest[st], c = f ? level(f.predicted_pm25).color : "#B8BED0", sel = st === ctx.station;
        const px = x(COORDS[st][1]), py = y(COORDS[st][0]);
        svg += `<g class="st" data-st="${st}"><circle cx="${px}" cy="${py}" r="${sel ? 9 : 6}" fill="${c}" fill-opacity=".9" stroke="${sel ? "#1E2A5A" : "#fff"}" stroke-width="${sel ? 2 : 1.2}"/>`
          + (sel ? `<text x="${px + 12}" y="${py + 4}" style="fill:#1E2A5A;font-weight:600">${st}</text>` : `<title>${st}</title>`) + "</g>";
      });
      $("stationMap").innerHTML = svg;
    }

    function drawChart(history) {
      const times = new Set();
      history.forEach(r => { times.add(r.observation_time); times.add(r.forecast_time); });
      const axis = [...times].sort(), idx = Object.fromEntries(axis.map((t, i) => [t, i]));
      const observed = axis.map(() => null), predicted = axis.map(() => null);
      history.forEach(r => {
        observed[idx[r.observation_time]] = r.observed_pm25;
        predicted[idx[r.forecast_time]] = r.predicted_pm25;
        if (r.actual_pm25 !== null) observed[idx[r.forecast_time]] = r.actual_pm25;
      });
      const data = { labels: axis.map(shortTime), datasets: [
        { label: "Quan trắc", data: observed, borderColor: "#6C5CE7", backgroundColor: "rgba(108,92,231,.10)", fill: true, borderWidth: 2.2, pointRadius: 0, tension: .25, spanGaps: true },
        { label: "Dự báo +1 giờ", data: predicted, borderColor: "#F4A261", borderWidth: 2, borderDash: [5, 3], pointRadius: 0, tension: .25, spanGaps: true },
      ] };
      if (!lineChart) {
        lineChart = chart($("chart"), { type: "line", data, options: {
          interaction: { mode: "index", intersect: false },
          scales: { y: { beginAtZero: true, grid: { color: "#EEF0F7" }, border: { display: false } },
                    x: { grid: { display: false }, ticks: { maxTicksLimit: 8, maxRotation: 0 } } },
          plugins: { legend: { position: "top", align: "start" } }, animation: false } });
      } else { lineChart.data = data; lineChart.update("none"); }
      $("chNote").textContent = history.length ? "" : `Biểu đồ xuất hiện khi trạm có đủ ${REQUIRED} giờ dữ liệu.`;
    }

    function renderTable(forecasts, observations, status) {
      const obs = Object.fromEntries(observations.map(o => [o.station, o]));
      $("rows").innerHTML = STATIONS.map(st => {
        const f = lastLatest[st], o = obs[st], lv = f ? level(f.predicted_pm25) : null;
        const diff = f && o && o.pm25 !== null ? f.predicted_pm25 - o.pm25 : null;
        return `<tr class="clickable${st === ctx.station ? " sel" : ""}" data-st="${st}"><td>${st}</td>
          <td class="num">${num(o ? o.pm25 : null, 0)}</td><td class="num"><b>${num(f ? f.predicted_pm25 : null, 0)}</b></td>
          <td class="num ${diff === null ? "" : diff > 0 ? "up" : "down"}">${diff === null ? "—" : (diff > 0 ? "+" : "") + diff.toFixed(0)}</td>
          <td>${lv ? `<span class="lvl" style="background:${lv.color};margin-right:6px"></span>${lv.label}` : '<span class="sub">chờ dữ liệu</span>'}</td>
          <td class="num">${num((status.recent_mae_by_station || {})[st], 1)}</td></tr>`;
      }).join("");
    }

    async function refresh() {
      const [status, latest, obs, st] = await Promise.all([
        api("/api/v1/status"), api("/api/v1/forecasts/latest"), api("/api/v1/observations/latest"),
        api(`/api/v1/forecasts/${encodeURIComponent(ctx.station)}`)]);
      if (!ctx.alive()) return;
      lastLatest = Object.fromEntries(latest.forecasts.map(f => [f.station, f]));
      $("simState").textContent = status.consumer_state;
      $("simSess").textContent = status.source_session_id || "—";
      $("simSeq").textContent = int(status.last_sequence);
      $("simTime").textContent = shortTime(status.source_datetime);
      $("simEv").textContent = `${int(status.event_count)} · cycle ${status.cycle ?? "—"}`;
      const warming = status.overall_status !== "ready";
      $("warm").hidden = !warming;
      if (warming) {
        const pts = Object.values(status.buffer_points || {});
        const min = pts.length ? Math.min(...pts) : 0;
        $("warmBar").style.width = Math.min(100, (min / REQUIRED) * 100) + "%";
        $("warmText").textContent = `Đã có ${min}/${REQUIRED} giờ ở trạm ít dữ liệu nhất (${status.buffer_ready_stations}/12 trạm sẵn sàng). Simulator phát 1 giờ mỗi 2 giây nên mất khoảng 1 phút.`;
      }
      const L = st.latest;
      const setV = (id, html, hint) => { const c = $(id); c.querySelector(".value").innerHTML = html; if (hint !== undefined) c.querySelector(".hint").textContent = hint; };
      setV("kObs", L ? `${num(L.observed_pm25, 0)} <small>µg/m³</small>` : "—");
      setV("kPred", L ? `${num(L.predicted_pm25, 0)} <small>µg/m³</small>` : "—", L ? `Cho ${shortTime(L.forecast_time)}` : "Mô hình Voting");
      if (L) {
        const lv = level(L.predicted_pm25);
        $("kLvl").querySelector(".value").innerHTML = `<span style="color:${lv.color}">${lv.label}</span>`;
        $("kLvl").querySelector(".hint").textContent = lv.hint;
      } else {
        $("kLvl").querySelector(".value").textContent = "—";
        $("kLvl").querySelector(".hint").textContent = st.status === "insufficient_data" ? "thiếu số liệu PM2.5 ở trạm này, chờ giờ kế" : st.status === "warming_up" ? `đang thu thập (${st.buffer_points}/${st.required_points} giờ)` : "chờ dữ liệu";
      }
      setV("kMae", st.recent_mae === null ? "—" : `${num(st.recent_mae, 1)} <small>µg/m³</small>`,
        st.recent_mae === null ? "chưa đủ quan trắc để đối chiếu" : "24 giờ gần nhất");
      drawChart(st.history);
      renderTable(latest.forecasts, obs.observations, status);
      drawMap();
    }

    view.addEventListener("click", e => {
      const el = e.target.closest("[data-st]");
      if (el) ctx.setStation(el.dataset.st);
    });
    drawMap();
    ctx.poll(refresh, 5000);
  },
};
