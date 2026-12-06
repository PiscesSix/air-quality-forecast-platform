// Báo cáo DA3: bài toán, kiến trúc realtime, chống leakage, endpoint và liên kết nộp bài.
import { icon } from "../icons.js";

const ENDPOINTS = [
  ["GET", "/health", "Trạng thái service, model, consumer, database"],
  ["GET", "/api/v1/status", "Consumer, buffer, MAE gần đây, nhật ký reset"],
  ["GET", "/api/v1/model", "Phiên bản, metrics và đặc trưng của model"],
  ["GET", "/api/v1/forecasts/latest", "Dự báo mới nhất của 12 trạm"],
  ["GET", "/api/v1/forecasts/{station}", "Dự báo + lịch sử 1 trạm"],
  ["GET", "/api/v1/observations/latest", "Quan trắc mới nhất"],
  ["GET", "/api/v1/db/forecasts", "Dự báo đã lưu (lọc, phân trang)"],
  ["GET", "/api/v1/export/forecasts.xlsx", "Xuất Excel (cần đăng nhập)"],
  ["POST", "/api/v1/sql/query", "SELECT chỉ đọc (admin)"],
];

export default {
  title: "Báo cáo DA3",
  subtitle: "Dự báo chất lượng không khí realtime · Random Forest và Ensemble Learning",
  icon: "book-open",
  render(view) {
    view.innerHTML = `<div class="stack">
      <section class="card"><div class="card-head"><h2>Bài toán</h2></div>
        <p style="margin:0">Dự báo nồng độ <b>PM2.5 một giờ tới</b> cho 12 trạm quan trắc Bắc Kinh, từ luồng dữ liệu realtime của simulator do giảng viên cung cấp. Mô hình: Random Forest, ensemble Voting (RF + ExtraTrees + HistGradientBoosting) và Stacking, so với baseline <code class="inl">pm25_lag_1</code> và persistence.</p></section>
      <section class="card"><div class="card-head"><h2>Kiến trúc realtime</h2></div>
        <div class="flow"><span class="node">Simulator</span><span class="arr">→</span><span class="node">Consumer (HTTP backfill + WebSocket)</span><span class="arr">→</span>
          <span class="node">Buffer 48 giờ/trạm</span><span class="arr">→</span><span class="node hl">features.py dùng chung</span><span class="arr">→</span>
          <span class="node">Model Voting</span><span class="arr">→</span><span class="node">API + Database</span><span class="arr">→</span><span class="node">Giao diện</span></div></section>
      <div class="grid cols-2">
        <section class="card"><div class="card-head"><h2>Chống rò rỉ dữ liệu</h2></div><ol class="steps">
          <li><div><b>Chia theo thời gian</b><br>Train 2013-03 → 2015-12, valid 2016-01 → 08, test 2016-09 → 2017-02. Không random split.</div></li>
          <li><div><b>Lag/rolling chỉ nhìn quá khứ</b><br>Rolling tính trên chuỗi đã <code class="inl">shift(1)</code>; ffill theo từng trạm.</div></li>
          <li><div><b>Một module đặc trưng</b><br><code class="inl">forecast_app/features.py</code> dùng cho cả train lẫn serving, có test so khớp batch và realtime.</div></li></ol></section>
        <section class="card"><div class="card-head"><h2>Độ bền khi chạy realtime</h2></div><ol class="steps">
          <li><div><b>Bỏ event trùng</b><br>Theo (session_id, sequence); đổi session hoặc gián đoạn thời gian thì reset buffer.</div></li>
          <li><div><b>Kết nối lại</b><br>Backoff lũy thừa có trần, backfill từ <code class="inl">/api/v1/live/events</code>.</div></li>
          <li><div><b>Lưu database</b><br>Ghi không chặn luồng dự báo; lỗi DB chỉ được đếm, không làm sập service.</div></li></ol></section></div>
      <section class="card"><div class="card-head"><h2>API</h2><a class="btn ghost small" href="/docs" target="_blank" rel="noopener">${icon("link", 14)}Swagger /docs</a></div>
        <div class="table-wrap"><table class="data"><thead><tr><th>Method</th><th>Đường dẫn</th><th>Mô tả</th></tr></thead><tbody>
        ${ENDPOINTS.map(([m, p, d]) => `<tr><td><span class="badge ${m === "GET" ? "fast" : "medium"}">${m}</span></td><td><code class="inl">${p}</code></td><td>${d}</td></tr>`).join("")}</tbody></table></div></section>
      <section class="card"><div class="card-head"><h2>Liên kết</h2></div><ul class="links">
        <li><a href="https://github.com/PiscesSix/air-quality-forecast-platform" target="_blank" rel="noopener">Mã nguồn trên GitHub</a></li>
        <li><a href="https://beijing-observation-simulator.onrender.com/docs" target="_blank" rel="noopener">Tài liệu simulator của giảng viên</a></li></ul></section></div>`;
  },
};
