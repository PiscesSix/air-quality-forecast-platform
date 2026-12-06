# Nội dung slide Canva (9 slide)

Màu gợi ý: nền trắng, xanh đậm `#0f1b2d`, nhấn xanh `#2563eb`, xanh lá `#27ae60`. Font: Inter / Be Vietnam Pro.

---

## Slide 1 — Dự báo chất lượng không khí realtime
- Dự án 3: Random Forest, Ensemble và FastAPI Dashboard
- Dự báo PM2.5 một giờ tới cho 12 trạm Bắc Kinh
- Nhóm: [tên nhóm / thành viên]
- Giảng viên: [tên]

**Hình:** `docs/figures/dashboard.png`
**Ghi chú:** Em xin trình bày hệ thống dự báo PM2.5 realtime cho 12 trạm Bắc Kinh. Hệ thống gồm mô hình ensemble và dashboard chạy trực tuyến trên Render.

---

## Slide 2 — Bài toán và mục tiêu
- Dự báo PM2.5 tại t+1 giờ từ 24 giờ trước
- Một mô hình chung cho 12 trạm
- Nhận dữ liệu realtime từ simulator
- Dashboard hiển thị dự báo và sai số

**Hình:** sơ đồ mermaid trong README (xuất ảnh) hoặc `docs/figures/dashboard.png`
**Ghi chú:** PM2.5 ảnh hưởng sức khỏe nên biết trước giờ sau rất hữu ích. Bài toán là hồi quy chuỗi thời gian, đánh giá theo thời gian và theo từng trạm.

---

## Slide 3 — Dữ liệu và chia tập theo thời gian
- UCI Beijing: 12 trạm, 420 768 dòng, 2013–2017
- Train 2013–2015, valid 2016-01→08, test 2016-09→2017-02
- Không random split, tránh nhìn trước tương lai
- Thiếu dữ liệu: forward fill theo từng trạm

**Hình:** bảng chia tập (tự vẽ timeline 3 đoạn màu)
**Ghi chú:** Chuỗi thời gian nên phải chia theo thời gian. Test là nửa mùa đông cuối cùng, mô hình chưa từng thấy khi chọn tham số.

---

## Slide 4 — Feature và chống leakage
- 32 feature: thời gian sin-cos, 11 chỉ số, lag, rolling
- Lag 1–24 giờ; rolling mean/std tính sau shift(1)
- Một hàm feature dùng chung train và realtime
- Test parity: batch và realtime phải bằng nhau

**Hình:** `docs/figures/feature_importance.png`
**Ghi chú:** Lỗi hay gặp là feature lúc chạy khác lúc train. Chúng em gom về một module duy nhất và có test so sánh hai đường.

---

## Slide 5 — Mô hình RF, Voting, Stacking
- Random Forest: 60 cây, depth 14
- Voting: RF + ExtraTrees + HistGradientBoosting
- Stacking: Ridge học trên dự báo out-of-fold
- Baseline: persistence và pm25_lag_1

**Hình:** sơ đồ 3 base model → Voting / Stacking (tự vẽ)
**Ghi chú:** Slide gốc dùng StackingRegressor với TimeSeriesSplit nhưng bị lỗi, nên chúng em tự cài bản đúng tinh thần. Hyperparameter slide tạo file 462 MB nên đã thu gọn.

---

## Slide 6 — Kết quả so sánh
- Voting: MAE 10.69, RMSE 21.65, R² 0.952
- Persistence: MAE 11.36; lag_1: MAE 18.74
- Cây nhỏ 18.7 MB, ngang model 462 MB
- Dingling kém persistence; 11 trạm còn lại tốt hơn

**Hình:** `docs/figures/model_comparison.png` (thêm `docs/figures/mae_by_station.png` nếu còn chỗ)
**Ghi chú:** Mô hình cây tốt hơn persistence khoảng 6%. Quan trọng là giảm kích thước 25 lần mà sai số gần như không đổi nên deploy được trên Render free.

---

## Slide 7 — Kiến trúc realtime
- Simulator → Consumer → Buffer → Model → API → Dashboard
- WebSocket wss, backfill, reconnect backoff
- Bỏ event trùng; đổi session thì reset buffer
- Đủ 25 giờ mới dự báo, trước đó warming_up
- Lưu quan trắc và dự báo vào PostgreSQL

**Hình:** sơ đồ mermaid trong `README.md` (xuất PNG)
**Ghi chú:** Service giữ buffer 48 giờ cho mỗi trạm trong RAM. Mỗi event mới sinh feature, dự báo, rồi ghi vào database; khi giờ kế tiếp tới thì điền quan trắc thật và sai số vào đúng dòng dự báo.

---

## Slide 8 — Dashboard và demo
- Khối simulator: session, sequence, thời điểm dữ liệu
- KPI: PM2.5 hiện tại, dự báo +1h, mức AQI
- Biểu đồ quan trắc và dự báo, sơ đồ 12 trạm
- 9 trang: so sánh mô hình, lịch sử, phân tích
- Đăng nhập, xuất Excel, trang SQL chỉ đọc

**Hình:** `docs/figures/dashboard.png` và `docs/figures/dashboard_history.png`
**Ghi chú:** Demo trực tiếp: chọn trạm, xem đường dự báo bám quan trắc, mở trang Lịch sử dự báo để thấy số bản ghi tăng và MAE tính từ database, mở /api/v1/status. Lưu ý đánh thức simulator trước khi demo.

---

## Slide 9 — Kết luận và hướng phát triển
- Hoàn thành pipeline train, API, dashboard, deploy
- Voting 18.7 MB, MAE test 10.69 µg/m³
- Hạn chế: dữ liệu phát lại, chỉ dự báo 1 giờ
- Tiếp theo: nhiều horizon, quan hệ giữa các trạm

**Hình:** `docs/figures/actual_vs_predicted.png`
**Ghi chú:** Hệ thống chạy end-to-end với dữ liệu simulator thật. Bước tiếp theo là dự báo nhiều mức giờ và tận dụng quan hệ không gian giữa các trạm. Em xin cảm ơn.
