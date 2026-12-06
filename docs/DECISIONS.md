# Các quyết định kỹ thuật (chỗ slide không nói hoặc phải thay đổi)

| # | Vấn đề | Quyết định | Lý do |
|---|---|---|---|
| 1 | Tên package | `forecast_app` (không dùng `app`) | Slide 34/44–46; tránh trùng module `app` của Dự án 3-0 |
| 2 | Cột `wd` (hướng gió dạng chữ) | **Bỏ** | Slide không dùng; `wind_speed` đã có; one-hot 16 hướng làm model nặng thêm mà ít lợi |
| 3 | Feature realtime | Một hàm `add_features` duy nhất trong `forecast_app/features.py`, train và serve cùng gọi | Slide trang 23 chỉ tính hour sin/cos → lệch dow/month so với train. Test parity so batch với realtime (`tests/test_features.py`) |
| 4 | Baseline | Báo cả `pm25_lag_1` (đúng slide) **và** persistence (`pm25` tại t) | Với target t+1, `pm25_lag_1` thực chất là dự báo 2 bước nên yếu giả tạo (MAE test 18.7). Persistence mới là baseline công bằng (11.4) |
| 5 | Múi giờ | Bỏ tz `+08:00` của simulator, giữ giờ địa phương | Dữ liệu UCI là giờ địa phương không tz; hour/dow/month phải tính trên giờ địa phương |
| 6 | Giá trị thiếu | ffill theo trạm, chỉ từ quá khứ, cả lúc train lẫn trong buffer; còn NaN (đầu chuỗi) thì không dự báo trạm đó giờ đó | Tránh leakage; không bịa dữ liệu. Train dropna 300 dòng đầu chuỗi |
| 7 | Target đã ffill | `pm25_target` lấy từ cột pm25 sau ffill | Giống slide; ~2% pm25 gốc bị thiếu nên một phần target là giá trị lấp |
| 8 | **Stacking** | Tự viết `TimeSeriesStackingRegressor` (`forecast_app/ensemble.py`) | `StackingRegressor(cv=TimeSeriesSplit)` của slide **lỗi** `cross_val_predict only works for partitions` (đã chạy thử). Lớp tự viết: dự báo out-of-fold bằng TimeSeriesSplit(3), Ridge học trên các dự báo đó, base model fit lại trên toàn bộ train |
| 9 | Stacking chạy trên subset | Chỉ train từ 2015-01-01 (105 120 dòng, 3 fold) | Tiết kiệm thời gian; vì vậy Stacking kém hơn một phần do ít dữ liệu hơn — ghi rõ trong bảng kết quả |
| 10 | **Kích thước model** | Hyperparam giảm: RF/ET 60 cây, `max_depth=14`, `min_samples_leaf=20`, HGB giữ 300 iter | Xem bảng bên dưới |
| 11 | Model deploy | **Voting** (RF 0.4 + ET 0.35 + HGB 0.25) | Đúng slide (`best_model = voting_pipeline`). Test MAE 10.69 so với RF 10.66 là gần như ngang nhau (valid cùng 8.55); chọn Voting vì theo slide và vì trung bình nhiều loại model thường ổn định hơn, chưa chứng minh bằng số liệu |
| 12 | Fit cuối | Fit trên train+valid (đến 2016-08-31), test giữ ngoài | Đúng slide. Hệ quả: simulator phát lại 2013–2017 nên đoạn 2013–08/2016 là **in-sample** với model deploy; MAE realtime trên dashboard lạc quan hơn test thật. Con số trung thực là metric test |
| 13 | Dự báo 1 luồng | Sau khi nạp: đặt `n_jobs=1` cho mọi estimator | `n_jobs=-1` lúc train làm predict 12 dòng mất ~2 000 ms (overhead thread pool); `n_jobs=1` ~60 ms cả feature + predict |
| 14 | Backfill | `GET /api/v1/live/events?after_sequence=` (chỉ BUFFER_HOURS gần nhất) | Simulator có endpoint này (không có trong slide) → dashboard có forecast ngay khi service khởi động thay vì chờ 50 giây |
| 15 | Mất liên tục thời gian | Nếu `source_datetime` mới ≠ cũ + 1 giờ → reset buffer | Simulator `loop: true`: hết 2017-02-28 quay về 2013-03-01 với **cùng session_id** và `cycle` tăng; hoặc mất event. Lag/rolling dựa vào các dòng liên tiếp nên không được trộn các đoạn |
| 16 | Trùng event | Bỏ mọi event có `sequence <= last_sequence` cùng session | Bao gồm cả `(session_id, sequence)` trùng khi WS gửi lại event đã backfill |
| 17 | Requirements | `requirements.txt` chỉ runtime (pin version); `requirements-dev.txt` thêm pyarrow, matplotlib, pytest | Build Render nhanh/nhẹ; slide gộp chung |
| 18 | Python | `.python-version` = 3.12 + `PYTHON_VERSION=3.12` trong render.yaml | Train bằng 3.12.13 / scikit-learn 1.9.1; Render chọn patch mới nhất của 3.12 |
| 19 | `.docx` | Xuất bằng pandoc (qua `pypandoc_binary`) từ `docs/TAI_LIEU_SAN_PHAM.md` | Máy không có pandoc hệ thống |
| 20 | Database | `forecast_app/db/`: SQLite mặc định, PostgreSQL khi có `DATABASE_URL` (cùng cơ chế dự án iris-svm-fastapi: pool psycopg, wrapper kiểu sqlite3, migration đánh số, bcrypt + JWT, Excel, trang SQL chỉ đọc) | Lịch sử không mất khi Render restart; demo được với giảng viên |
| 21 | Ghi DB best-effort | Lỗi DB chỉ log (`DbSink.errors`), không làm consumer dừng; dashboard realtime vẫn đọc RAM | Database là kho lưu, không phải đường chính của dự báo |
| 22 | Chống trùng | `UNIQUE (session_id, sequence, station[, horizon])` + `ON CONFLICT DO NOTHING` | Backfill/reconnect ghi lại event cũ không nhân đôi |
| 23 | Dung lượng | Dọn `observations`/`forecasts` cũ hơn `DB_RETENTION_HOURS` (72) mỗi 500 lần ghi | Simulator 2 s/event ≈ 1M dòng/ngày; Postgres free chỉ 1 GB |
| 24 | Trang SQL | Chỉ tài khoản `SQL_VIEWER_USERS` (admin, mật khẩu = `ADMIN_PASSWORD`), một câu SELECT, transaction READ ONLY, che `password_hash` | Tránh lộ/sửa dữ liệu qua giao diện |

## Trade-off kích thước model (tập test, PM2.5 +1h)

| Cấu hình | Model | MAE test | RMSE test | File joblib | RAM khi nạp | Ghi chú |
|---|---|---|---|---|---|---|
| Slide (300 cây, depth 24, leaf 2) | RF | 10.83 | 22.13 | **462 MB** | > 2 GB | Vượt GitHub 100 MB và RAM Render; fit 481 s; **còn tệ hơn** do overfit |
| medium (100 cây, depth 16, leaf 10) | RF | 10.64 | 21.34 | 27 MB | ~200 MB | |
| medium | Voting | 10.62 | 21.47 | 62 MB | ~450 MB (đo: RSS 561 MB cả tiến trình) | File đạt <80 MB nhưng RAM vượt ngưỡng → bỏ |
| **deploy (60 cây, depth 14, leaf 20)** | **Voting** | **10.69** | **21.65** | **17 MB (fit train) / 18.7 MB (train+valid)** | **RSS tiến trình ≈ 300–310 MB (gồm ~115 MB của Python+pandas+sklearn)** | **Được deploy** |

Kết luận: giảm cỡ model ~25 lần chỉ làm MAE thay đổi < 0.1 µg/m³ (thậm chí tốt hơn cấu hình slide), vì tín hiệu chủ yếu nằm ở `pm25` hiện tại và lag/rolling gần nhất (xem `docs/figures/feature_importance.png`).
