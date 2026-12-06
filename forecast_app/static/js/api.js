// Gọi Forecast API cùng origin (URL tương đối). Lỗi trả về ApiError có thông điệp tiếng Việt.
import { clearAuth, token } from "./auth.js";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function detailMessage(body, status) {
  const detail = body && body.detail;
  if (Array.isArray(detail)) {
    return detail.map(d => `${d.loc ? d.loc.slice(-1)[0] + ": " : ""}${d.msg}`).join("; ");
  }
  if (typeof detail === "string") return detail;
  return `Máy chủ trả mã lỗi HTTP ${status}`;
}

export async function api(path, { method = "GET", body, auth = false, raw = false } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth) {
    const t = token();
    if (!t) throw new ApiError("Bạn cần đăng nhập để dùng chức năng này.", 401);
    headers.Authorization = `Bearer ${t}`;
  }
  let res;
  try {
    res = await fetch(path, { method, headers, cache: "no-store", body: body === undefined ? undefined : JSON.stringify(body) });
  } catch (_) {
    throw new ApiError("Không kết nối được tới Forecast API. Kiểm tra service đã chạy chưa.", 0);
  }
  if (!res.ok) {
    let data = null;
    try { data = await res.json(); } catch (_) { /* không phải JSON */ }
    if (res.status === 401 && auth) clearAuth();
    throw new ApiError(detailMessage(data, res.status), res.status);
  }
  return raw ? res : res.json();
}

export function query(params) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "" && v !== false) q.set(k, v); });
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** Tải file cần đăng nhập (Excel) và lưu theo tên server đặt. */
export async function download(path) {
  const res = await api(path, { auth: true, raw: true });
  const name = ((res.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/) || [])[1] || "export.xlsx";
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return name;
}
