// Hằng số và hàm hiển thị dùng chung: trạm, mức AQI, định dạng số, trạng thái rỗng/lỗi.
import { icon } from "./icons.js";

export const STATIONS = ["Aotizhongxin", "Changping", "Dingling", "Dongsi", "Guanyuan", "Gucheng",
  "Huairou", "Nongzhanguan", "Shunyi", "Tiantan", "Wanliu", "Wanshouxigong"];
// Vị trí tương đối (vĩ độ, kinh độ xấp xỉ) — chỉ để vẽ sơ đồ
export const COORDS = {
  Aotizhongxin: [40.00, 116.40], Changping: [40.22, 116.23], Dingling: [40.29, 116.22],
  Dongsi: [39.93, 116.42], Guanyuan: [39.93, 116.36], Gucheng: [39.91, 116.18],
  Huairou: [40.33, 116.63], Nongzhanguan: [39.94, 116.46], Shunyi: [40.13, 116.65],
  Tiantan: [39.89, 116.41], Wanliu: [39.99, 116.29], Wanshouxigong: [39.88, 116.35],
};
export const LEVELS = [
  { max: 12, label: "Tốt", color: "#2e9e5b", hint: "Không khí sạch" },
  { max: 35.4, label: "Trung bình", color: "#d4a20a", hint: "Chấp nhận được" },
  { max: 55.4, label: "Kém", color: "#ef8a1c", hint: "Nhóm nhạy cảm nên hạn chế ra ngoài" },
  { max: 150.4, label: "Xấu", color: "#d1453b", hint: "Mọi người nên hạn chế ra ngoài" },
  { max: 250.4, label: "Rất xấu", color: "#8e44ad", hint: "Cảnh báo sức khỏe" },
  { max: Infinity, label: "Nguy hại", color: "#7a1f2b", hint: "Khẩn cấp" },
];
export const level = v => LEVELS.find(l => v <= l.max);
export const MODEL_NAMES = {
  baseline_lag1: "Baseline (pm25_lag_1)", persistence: "Persistence (PM2.5 tại t)",
  random_forest: "Random Forest", voting: "Voting (triển khai)", stacking: "Stacking",
};
export const MODEL_COLORS = { baseline_lag1: "#B38BFA", persistence: "#6FA8DC", random_forest: "#5CB85C",
  voting: "#6C63FF", stacking: "#F4A261" };
export const PALETTE = ["#6C63FF", "#B38BFA", "#5CB85C", "#6FA8DC", "#F4A261"];

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
export function num(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return Number(value).toLocaleString("vi-VN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
export const int = v => (v === null || v === undefined ? "—" : Number(v).toLocaleString("vi-VN"));
/** '2013-03-01T03:00:00+08:00' -> '03-01 03:00' (giờ Bắc Kinh, như simulator) */
export const shortTime = iso => (iso ? String(iso).slice(5, 16).replace("T", " ") : "—");
export function localTime(utcIso) {
  if (!utcIso) return "—";
  return new Date(utcIso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "medium" });
}

export function skeleton({ lines = 3, block = false } = {}) {
  const rows = Array.from({ length: lines }, (_, i) =>
    `<div class="skeleton sk-line" style="width:${90 - i * 12}%"></div>`).join("");
  return `${block ? '<div class="skeleton sk-block"></div>' : ""}${rows}`;
}
export function emptyState(title, text, action = "") {
  return `<div class="state">${icon("inbox", 34)}<b>${esc(title)}</b><p>${text}</p>${action}</div>`;
}
export function errorState(message, retryId = "") {
  const retry = retryId ? `<button class="btn ghost small" id="${retryId}">${icon("refresh-cw", 14)}Thử lại</button>` : "";
  return `<div class="state error">${icon("circle-alert", 34)}<b>Không tải được dữ liệu</b><p>${esc(message)}</p>${retry}</div>`;
}
export function loginPrompt(text) {
  return emptyState("Cần đăng nhập", text, `<a class="btn" href="#/dang-nhap">${icon("log-in", 16)}Đăng nhập / Đăng ký</a>`);
}
let toastTimer;
export function toast(message) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}
export function onClick(root, selector, fn) {
  const el = root.querySelector(selector);
  if (el) el.addEventListener("click", fn);
  return el;
}
/** Thẻ KPI: icon + nhãn + giá trị + ghi chú. */
export function kpi(ico, label, value, hint = "", id = "") {
  return `<div class="card kpi"${id ? ` id="${id}"` : ""}><div class="ico">${icon(ico, 20)}</div>
    <div><div class="label">${esc(label)}</div><div class="value">${value}</div><div class="hint">${hint}</div></div></div>`;
}
