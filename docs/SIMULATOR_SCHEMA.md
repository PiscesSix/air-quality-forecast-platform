# Schema thật của Observation Simulator (Dự án 3-0)

Nguồn: `https://beijing-observation-simulator.onrender.com` (OpenAPI: `/openapi.json`, mẫu response ở `docs/simulator_samples/`). Đã kiểm tra thực tế ngày 2026-12-05.

## Endpoint
| Endpoint | Mô tả |
|---|---|
| `GET /health` | `{status, service, version, shared_session_available, dataset_rows}` |
| `GET /api/v1/schema` | `{schema_version:"1.0", event_type:"air_quality.observation", timezone:"Asia/Shanghai"}` |
| `GET /api/v1/dataset` | 420 768 dòng, 12 trạm, 35 064 mốc giờ, 2013-03-01T00:00+08:00 → 2017-02-28T23:00+08:00 |
| `GET /api/v1/stations` | danh sách 12 trạm |
| `GET /api/v1/live` | trạng thái session dùng chung (`SessionPublicState`) |
| `GET /api/v1/live/latest` | event mới nhất (`ObservationEvent`) |
| `GET /api/v1/live/events?after_sequence=-1&limit=500` | backfill: `{session_id, after_sequence, count, events[]}` |
| `WS /ws/v1/live` | stream; frame đầu là `stream.connected`, sau đó mỗi 1 `air_quality.observation` / `speed_seconds` |

## SessionPublicState (`/api/v1/live`)
`session_id` (str), `shared` (bool), `status` ("running"), `start_datetime`, `end_datetime` (null), `speed_seconds` (2.0 — 1 giờ dữ liệu / 2 giây), `loop` (true), `current_sequence`, `current_index`, `current_source_datetime`, `cycle`, `event_count`, `websocket_url`, `events_url`, `created_at`.

## ObservationEvent
```
event_type, schema_version, event_id ("<session_id>-<sequence 8 chữ số>"),
session_id, sequence (int, bắt đầu 0), source_datetime (ISO, +08:00),
emitted_at (UTC), speed_seconds, cycle (int), observations: [12 × Observation]
```
Frame `stream.connected` của WebSocket: `{event_type, schema_version, shared, session:{SessionPublicState}}` — **không có** `observations`.

## Observation (mỗi trạm)
| Field simulator | Kiểu | Cột trong train | Đơn vị |
|---|---|---|---|
| `station` | str | `station` | — |
| `pm25`, `pm10`, `so2`, `no2`, `o3` | float \| null | cùng tên | µg/m³ |
| `co` | float \| null | `co` | µg/m³ |
| `temperature` | float \| null | `temperature` | °C |
| `pressure` | float \| null | `pressure` | hPa |
| `dew_point` | float \| null | `dew_point` | °C |
| `rain` | float \| null | `rain` | mm |
| `wind_direction` | str \| null (NW, NNE…) | bỏ (`wd` trong UCI) | — |
| `wind_speed` | float \| null | `wind_speed` | m/s |

Thời gian nằm ở cấp event (`source_datetime`), không nằm trong từng observation → consumer ghép vào mỗi dòng.

12 trạm: Aotizhongxin, Changping, Dingling, Dongsi, Guanyuan, Gucheng, Huairou, Nongzhanguan, Shunyi, Tiantan, Wanliu, Wanshouxigong.

## Điểm cần chú ý cho consumer
1. Tên field đã khớp tên cột train, chỉ khác `wind_direction` (bỏ).
2. Giá trị thiếu là `null` (nhiều trạm thiếu `co`/`o3`/`no2` ở các giờ đầu) → ffill theo trạm trong buffer.
3. `source_datetime` có timezone `+08:00`; dữ liệu train là giờ địa phương không tz → bỏ tz (giữ giờ địa phương) trước khi tính hour/dow/month.
4. `loop: true` → hết dataset (2017-02-28) simulator quay lại 2013-03-01 với `cycle` tăng, **cùng session_id**, sequence vẫn tăng. Thời gian bị nhảy lùi → consumer phải coi `cycle` đổi (hoặc thời gian lùi) như một đoạn mới: reset buffer.
5. WebSocket có thể gửi lại event đã backfill → khử trùng theo `(session_id, sequence)`.
6. Backfill: `GET /api/v1/live/events?after_sequence=<seq>&limit=500` (hợp lệ khi session_id không đổi).
7. Service Render free ngủ khi nhàn rỗi: request đầu có thể mất 30–60 s.
