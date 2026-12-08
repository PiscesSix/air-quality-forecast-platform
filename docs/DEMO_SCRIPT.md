# Kịch bản demo 3 phút

## Chuẩn bị (trước giờ demo ~3 phút) — bắt buộc vì cold start
1. Mở `https://beijing-observation-simulator.onrender.com/health` → đợi trả `{"status":"ok"...}` (có thể 30–60 giây).
2. Mở `https://air-quality-forecast-platform-uus0.onrender.com/health` (URL service của nhóm) → đợi `model_loaded: true`.
3. Mở dashboard `/`, chọn trạm **Dongsi**, đợi thanh trạng thái chuyển sang xanh "Realtime · đang nhận dữ liệu".
4. Mở sẵn tab `/docs` (Swagger) và `docs/figures/model_comparison.png`.

## Kịch bản
| Thời gian | Làm gì | Nói gì |
|---|---|---|
| 0:00–0:20 | Thanh trạng thái dashboard | "Service kết nối WebSocket tới simulator, session `…`, sequence đang tăng mỗi 2 giây — mỗi event là 1 giờ dữ liệu của 12 trạm." |
| 0:20–0:50 | KPI cards + biểu đồ | "PM2.5 hiện tại, dự báo +1 giờ, mức chất lượng theo màu. Đường đen là quan trắc, nét đứt xanh là dự báo; hai đường bám sát nhau." |
| 0:50–1:20 | Đổi sang trạm khác; bảng 12 trạm | "Một mô hình chung cho 12 trạm, có feature trạm. Bảng cho thấy dự báo và MAE gần đây từng trạm." |
| 1:20–1:50 | Nhấn `/api/v1/status` và `/health` | "Buffer 48 giờ/trạm, cần 25 điểm mới dự báo; `buffer_ready_stations = 12`. Event trùng bị bỏ theo (session, sequence)." |
| 1:50–2:30 | Mở `model_comparison.png` + khối thông tin model | "So sánh RF, Voting, Stacking với baseline trên tập test chia theo thời gian. Voting MAE 10.7 µg/m³, tốt hơn persistence 11.4; file 19 MB chạy được trên Render free." |
| 2:30–3:00 | Nói về khởi động nguội | "Nếu service ngủ, dashboard hiện *đang khởi động* ~1 phút để gom đủ 25 giờ rồi mới có dự báo; mất kết nối sẽ tự reconnect với backoff." |

## Nếu có sự cố
- Trạng thái đỏ "đang kết nối lại": simulator đang ngủ → đợi 30–60 giây, **không** refresh liên tục.
- Chưa có dự báo: xem `/api/v1/status` → `buffer_points` đang tăng là bình thường.
- Backup: `docs/figures/dashboard.png`.
