# Tài liệu sản phẩm — Dự án 3: Dự báo chất lượng không khí realtime

*Random Forest, Ensemble Learning, FastAPI Dashboard và triển khai trên Render*

## 1. Bài toán

Bụi mịn PM2.5 ảnh hưởng trực tiếp đến sức khỏe, nên việc biết trước mức PM2.5 của giờ kế tiếp giúp người dân và cơ quan quản lý chủ động hơn. Với mỗi trạm quan trắc, nhóm dự báo PM2.5 tại thời điểm *t + 1 giờ* từ dữ liệu đến thời điểm *t* (lookback 24 giờ). Dùng **một mô hình chung cho 12 trạm** (có feature `station`) và đánh giá cả tổng thể lẫn theo từng trạm.

Mục tiêu sản phẩm: (1) huấn luyện và so sánh Random Forest với các mô hình ensemble; (2) xây Forecast API bằng FastAPI tự nhận dữ liệu realtime từ simulator; (3) dashboard hiển thị quan trắc, dự báo và sai số; (4) triển khai trên một Web Service Render free.

## 2. Dữ liệu

Bộ **Beijing Multi-Site Air Quality** (UCI): 12 trạm, 35 064 giờ mỗi trạm (2013-03-01 → 2017-02-28), tổng 420 768 dòng. Nhóm dùng 6 chất ô nhiễm (PM2.5, PM10, SO₂, NO₂, CO, O₃) và 5 biến khí tượng (nhiệt độ, áp suất, điểm sương, mưa, tốc độ gió). Cột hướng gió dạng chữ (`wd`) bị bỏ vì wind_speed đã mang thông tin chính và one-hot 16 hướng làm mô hình nặng hơn mà ít lợi ích. Tỉ lệ thiếu: PM2.5 2.1%, CO 4.9%, các cột khác 0.1–3.2%.

Nguồn realtime là *Observation Simulator* của giảng viên: phát 1 giờ dữ liệu của 12 trạm mỗi 2 giây, lặp lại khi hết dữ liệu. Schema thật được ghi trong `docs/SIMULATOR_SCHEMA.md`.

## 3. Tiền xử lý và chia tập

Chia **theo thời gian**, không random:

| Tập | Khoảng thời gian | Số dòng |
|---|---|---|
| Train | 2013-03-01 → 2015-12-31 | 298 080 |
| Validation | 2016-01-01 → 2016-08-31 | 70 272 |
| Test | 2016-09-01 → 2017-02-28 | 52 116 |

Giá trị thiếu được lấp bằng *forward fill* trong từng trạm — chỉ dùng giá trị quá khứ nên không rò rỉ tương lai. Mô hình cuối được fit lại trên train + validation.

## 4. Đặc trưng và chống data leakage

32 feature: thời gian (hour/day-of-week/month dạng sin-cos), 6 chất ô nhiễm và 5 biến khí tượng tại *t*, `pm25_lag_{1,2,3,6,12,24}`, rolling mean/std của PM2.5 theo cửa sổ {3,6,12,24}, và `station` (one-hot qua `ColumnTransformer`). Target `pm25_target` = PM2.5 giờ kế tiếp.

Chống leakage:
- Lag và rolling chỉ nhìn quá khứ: rolling được tính **sau khi `shift(1)`**, nên không bao gồm PM2.5 hiện tại.
- Mọi phép dịch/rolling thực hiện theo từng trạm.
- Chia tập theo thời gian; `OneHotEncoder` fit trên train.
- Test tự động kiểm tra: đổi dữ liệu tương lai không làm đổi feature tại *t*.

**Feature parity**: lỗi hay gặp là feature lúc chạy realtime khác lúc train (slide chỉ tính giờ sin/cos ở realtime, thiếu thứ và tháng). Nhóm viết **một hàm duy nhất** `add_features` trong `forecast_app/features.py`; training gọi trên cả bộ dữ liệu, serving gọi trên buffer từng trạm rồi lấy dòng cuối. Test so sánh hai đường trên cùng đoạn 30 giờ của một trạm và yêu cầu bằng nhau (`assert_allclose`).

## 5. Các mô hình

| Mô hình | Mô tả |
|---|---|
| Baseline `pm25_lag_1` | Theo slide (thực chất là dự báo 2 bước nên yếu) |
| Persistence | Dự báo = PM2.5 hiện tại (baseline công bằng) |
| Random Forest | 60 cây, max_depth 14, min_samples_leaf 20, max_features 0.5 |
| Voting | RF + ExtraTrees + HistGradientBoosting, trọng số 0.4 / 0.35 / 0.25 |
| Stacking | Base như Voting, meta-model Ridge, out-of-fold bằng TimeSeriesSplit; chạy trên subset từ 2015-01 |

Hai điểm cần nói rõ. (1) `StackingRegressor(cv=TimeSeriesSplit)` của scikit-learn báo lỗi *cross_val_predict only works for partitions* nên nhóm tự cài `TimeSeriesStackingRegressor` đúng tinh thần slide. (2) Hyperparameter trong slide (300 cây, depth 24) tạo file joblib **462 MB** — vượt giới hạn 100 MB của GitHub và RAM 512 MB của Render. Cấu hình gọn hơn 25 lần cho MAE tương đương (xem mục 6).

## 6. Kết quả

Đơn vị µg/m³; fit trên train, đánh giá trên tập test (chưa từng dùng để chọn tham số):

| Mô hình | MAE | RMSE | R² |
|---|---|---|---|
| Baseline `pm25_lag_1` | 18.74 | 36.16 | 0.867 |
| Persistence | 11.36 | 22.92 | 0.947 |
| Random Forest | 10.66 | 21.35 | 0.954 |
| **Voting (deploy)** | 10.69 | 21.65 | 0.952 |
| Stacking (subset) | 11.10 | 21.96 | 0.951 |

![So sánh mô hình](figures/model_comparison.png)

Nhận xét: các mô hình cây tốt hơn persistence khoảng 6% MAE và tốt hơn baseline `pm25_lag_1` rất nhiều. Random Forest và Voting gần như ngang nhau; Stacking kém hơn do chỉ train trên một phần dữ liệu. Dự báo 1 giờ chủ yếu dựa vào PM2.5 hiện tại và vài lag gần nhất (feature importance: `pm25` 0.53, `pm25_lag_1` 0.24, `pm25_roll_mean_3` 0.12), nên chênh lệch giữa các thuật toán không lớn. Trạm Dingling có MAE cao hơn persistence (11.1 so với 9.2) — đây là trạm ngoại ô, ít biến động nên quán tính đã rất tốt.

![MAE theo trạm](figures/mae_by_station.png)
![Feature importance](figures/feature_importance.png)
![Thực tế và dự báo](figures/actual_vs_predicted.png)

Bảng đầy đủ (valid, test, theo từng trạm) ở `docs/results.md`. Trade-off kích thước model ở `docs/DECISIONS.md`.

Model deploy: **Voting**, file `model.joblib` 18.7 MB (compress=3), tiến trình ~300–350 MB RAM, dự báo 12 trạm ~60 ms.

## 7. Kiến trúc realtime

`Simulator → Consumer → Buffer RAM → Feature → Model → API → Dashboard`

- **Consumer** (chạy nền trong `lifespan` của FastAPI): `GET /api/v1/live` lấy session → backfill 48 giờ gần nhất qua `/api/v1/live/events` → mở `wss://…/ws/v1/live` → nhận event. Mất kết nối thì reconnect với exponential backoff (1 s → tối đa 60 s, có jitter).
- **Buffer**: mỗi trạm một `deque(maxlen=48)`. Cần ≥ 25 điểm mới dự báo; chưa đủ thì trạng thái `warming_up`.
- **Chống lỗi dữ liệu**: bỏ event trùng theo `(session_id, sequence)`; đổi `session_id` hoặc thời gian không liên tục (simulator quay vòng, mất event) thì reset buffer để lag/rolling không trộn hai đoạn.
- **Đối chiếu sai số**: mỗi dự báo được lưu; khi quan trắc của giờ *t+1* tới thì tính sai số tuyệt đối, dashboard hiển thị MAE 24 giờ gần nhất.

## 8. API

`GET /health`, `/api/v1/model`, `/api/v1/forecasts/latest`, `/api/v1/forecasts/{station}`, `/api/v1/observations/latest`, `/api/v1/status` và `GET /` (dashboard). `/health` luôn trả 200 kể cả khi đang reconnect, kèm trạng thái chi tiết (xem README).

## 9. Dashboard

Trang Jinja2 + HTML/CSS/JavaScript + Chart.js, phục vụ cùng origin (không cần CORS), polling 5 giây. Gồm thanh trạng thái (kết nối / đang kết nối lại / warming up, session, sequence), chọn trạm, 4 KPI (PM2.5 hiện tại, dự báo +1h, mức chất lượng theo màu, MAE gần đây), biểu đồ quan trắc và dự báo, bảng so sánh 12 trạm và khối thông tin mô hình. Trạng thái warming up hiển thị bằng thanh tiến độ thân thiện thay vì báo lỗi.

![Dashboard](figures/dashboard.png)

## 10. Triển khai

Một Web Service Render free: build `pip install -r requirements.txt`, start `uvicorn forecast_app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`. Không train khi khởi động: artifact đã commit và chỉ nạp lúc start. Version Python/scikit-learn/numpy/pandas được pin khớp lúc train. Các bước chi tiết trong README.

## 11. Hạn chế và hướng phát triển

- Simulator phát lại dữ liệu đã dùng để train (đến 2016-08), nên MAE realtime trong phần phát lại đó lạc quan; số liệu trung thực là metric test.
- Chỉ dự báo horizon 1 giờ; có thể mở rộng 3/6/24 giờ.
- Chưa dùng dữ liệu thời tiết dự báo; chưa tận dụng quan hệ không gian giữa các trạm (PM2.5 trạm lân cận).
- Buffer và lịch sử nằm trong RAM nên mất khi service khởi động lại (đã có backfill nên khôi phục nhanh).
- Render free ngủ khi nhàn rỗi → cold start 30–60 giây.
- Hướng phát triển: tối ưu bằng gradient boosting/LightGBM, khoảng tin cậy dự báo (quantile), cảnh báo ngưỡng AQI, lưu lịch sử vào cơ sở dữ liệu.
