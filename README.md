# Air Quality Forecast Platform — Dự án 3

Dự báo PM2.5 **1 giờ tới** cho 12 trạm quan trắc Bắc Kinh, nhận dữ liệu realtime từ simulator của giảng viên, hiển thị trên dashboard. Một Web Service FastAPI duy nhất (API + dashboard), triển khai trên Render free.

- Mô hình: Random Forest / Voting (RF + ExtraTrees + HistGradientBoosting) / Stacking; deploy **Voting** (file 18.7 MB).
- Test (2016-09 → 2017-02): **MAE 10.69 µg/m³**, RMSE 21.65, R² 0.952 (baseline persistence: MAE 11.36).
- Chi tiết kết quả: [`docs/results.md`](docs/results.md); quyết định kỹ thuật: [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Kiến trúc

```mermaid
flowchart LR
  S["Simulator (Dự án 3-0)<br/>GET /api/v1/live · WS /ws/v1/live"] --> C["Consumer<br/>backfill + reconnect"]
  C --> B["Buffer RAM<br/>12 trạm × 48 giờ"]
  B --> F["features.py<br/>(dùng chung với training)"]
  F --> M["Model Voting<br/>RF + ET + HGB"]
  M --> A["FastAPI<br/>/api/v1/*"]
  A --> D["Dashboard<br/>Jinja2 + Chart.js"]
```

```
forecast_app/   config.py features.py model_service.py consumer.py state.py schemas.py ensemble.py main.py
                templates/dashboard.html  static/{styles.css,dashboard.js}
training/       build_observations.py prepare_training_data.py train_models.py evaluate.py
artifacts/      model.joblib feature_columns.json metrics.json model_meta.json
tests/  docs/
```

## Cài đặt

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt                   # chỉ chạy service thì dùng requirements.txt
cp .env.example .env                                  # mặc định đã trỏ tới simulator của giảng viên
```

## Train (local)

```bash
# tải https://archive.ics.uci.edu/ml/machine-learning-databases/00501/PRSA2017_Data_20130301-20170228.zip
# giải nén vào data/raw/ rồi:
export PYTHONPATH=.
python training/build_observations.py        # 12 CSV → data/observations.parquet
python training/prepare_training_data.py     # → data/training_features.parquet
python training/train_models.py --profile deploy --deploy-model voting   # ~6 phút / 4 core
python training/evaluate.py deploy voting    # docs/results.md + docs/figures/*.png
```

Train xong sinh `artifacts/{model.joblib, feature_columns.json, metrics.json, model_meta.json}`.

## Chạy local

```bash
uvicorn forecast_app.main:app --port 8100
# mở http://127.0.0.1:8100/
```

Simulator trên Render free có thể đang ngủ: lần kết nối đầu mất 30–60 giây, dashboard hiển thị trạng thái *đang khởi động* (warming up) thay vì báo lỗi.

## Test

```bash
python -m compileall -q forecast_app training tests
python -m pytest -q
```

Gồm: lag/rolling không leak, feature parity batch↔realtime, nạp model + predict batch, event trùng, session mới reset buffer, mất liên tục thời gian, reconnect/backfill, API health/latest/station, dashboard.

## Endpoint

| Endpoint | Mô tả |
|---|---|
| `GET /` | Dashboard |
| `GET /health` | `model_loaded`, `consumer_connected`, `source_session_id`, `last_sequence`, `buffer_ready_stations`, `latest_forecast_at` (luôn 200, kể cả khi đang reconnect) |
| `GET /api/v1/model` | version, metrics test, train range, danh sách feature |
| `GET /api/v1/forecasts/latest` | Dự báo mới nhất của 12 trạm |
| `GET /api/v1/forecasts/{station}` | Lịch sử dự báo + sai số của một trạm |
| `GET /api/v1/observations/latest` | Quan trắc gần nhất |
| `GET /api/v1/status` | session, sequence, trạng thái consumer, buffer, MAE gần đây |
| `GET /docs` | OpenAPI |

Biến môi trường: `OBSERVATION_HTTP_URL`, `OBSERVATION_WS_URL`, `MODEL_PATH`, `FEATURE_COLUMNS_PATH`, `METRICS_PATH`, `BUFFER_HOURS`, `FORECAST_HORIZON`, `MODEL_VERSION` (xem `.env.example`).

## Database

Service ghi mọi quan trắc, dự báo và sai số thực tế (khi quan trắc giờ t+1 tới) vào database:

| Bảng | Nội dung |
|---|---|
| `observations` | quan trắc từng trạm theo `(session_id, sequence, station)` |
| `forecasts` | dự báo +1h, kèm `actual_pm25`, `abs_error` khi đã đối chiếu |
| `model_runs`, `model_metrics` | bảng đánh giá mô hình (seed từ `artifacts/` lúc khởi động) |
| `users` | tài khoản (bcrypt) |

- **Backend**: không đặt `DATABASE_URL` → SQLite `data/app.db`; đặt → PostgreSQL (Render Postgres, tự gắn trong `render.yaml`).
- **Migration**: `forecast_app/db/migrations/*.sql` (SQLite) và `migrations/postgres/*.sql`, chạy một lần lúc khởi động; đổi schema bằng file mới, không sửa file cũ.
- **Endpoint**: `GET /api/v1/db/forecasts|summary|model-runs` (công khai), `POST /api/v1/auth/register|login`, `GET /api/v1/auth/me`, `GET /api/v1/export/forecasts.xlsx` (cần đăng nhập), `/api/v1/sql/*` (chỉ `admin`, chỉ đọc).
- **Giao diện** (SPA nhiều trang): Tổng quan, Các trạm, So sánh mô hình, Lịch sử dự báo (xuất Excel), Dữ liệu SQL (admin), Hệ thống, Phân tích nâng cao, Báo cáo DA3, Đăng nhập.
- **Test trên PostgreSQL**: `TEST_DATABASE_URL=postgresql://user@localhost/db python -m pytest -q` (DB rỗng).
- Dữ liệu cũ hơn `DB_RETENTION_HOURS` (72) tự bị dọn để không đầy gói free 1 GB.

## Deploy lên Render (free)

1. Đẩy repo lên GitHub (có `artifacts/`; không cần train trên Render).
2. Render Dashboard → **New +** → **Blueprint** → chọn repo → Render đọc `render.yaml` → **Apply**.
   *(hoặc **New + → Web Service**, Runtime Python 3, Build `pip install -r requirements.txt`, Start `uvicorn forecast_app.main:app --host 0.0.0.0 --port $PORT`, Health Check Path `/health`, Instance Type Free, thêm các biến môi trường như trong `render.yaml`)*
3. Đợi build (~3–5 phút). Mở `https://<tên-service>.onrender.com/`.
4. Trước khi demo: mở `https://beijing-observation-simulator.onrender.com/health` và URL service của mình để đánh thức cả hai (cold start 30–60 giây).

RAM: tiến trình ≈ 300–350 MB khi chạy (giới hạn 512 MB).

## Lưu ý

- Simulator phát lại dữ liệu 2013–2017 (1 giờ/2 giây, lặp vòng). Model deploy được fit đến 2016-08 nên phần phát lại trước đó là *in-sample*; đánh giá trung thực dựa vào metric test.
- Chỉ nạp `model.joblib` do chính nhóm train (joblib/pickle không an toàn với file lạ).
