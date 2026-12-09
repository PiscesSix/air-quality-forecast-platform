// Login state: the JWT from the Forecast API, kept in localStorage.
const KEY = "airscope-auth";
const listeners = new Set();
const HUB_PORTAL = window.HUB_PORTAL_URL || "https://psix-hub-portal.onrender.com";
const HUB_AUTH = window.HUB_AUTH_URL || "https://psix-hub-auth.onrender.com"; // dịch vụ đăng nhập độc lập

// Đăng nhập chung: portal chuyển về kèm #hub_token=<JWT>. Lưu token rồi xoá khỏi URL.
(function takeHubToken() {
  const m = /[#&?]hub_token=([^&]+)/.exec(location.hash);
  if (!m) return;
  try {
    const token = decodeURIComponent(m[1]);
    const p = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    localStorage.setItem(KEY, JSON.stringify({
      token, user: { id: Number(p.sub) || 0, username: p.name || p.username || "hub" }, expiresAt: p.exp * 1000,
    }));
  } catch (_) { /* token lỗi: bỏ qua */ }
  history.replaceState(null, "", location.pathname + location.search + "#/");
})();

export function hubLoginUrl() {
  return `${HUB_AUTH}/dang-nhap?return=${encodeURIComponent(location.origin + location.pathname)}`;
}

function read() {
  try {
    const data = JSON.parse(localStorage.getItem(KEY) || "null");
    if (data && data.expiresAt && Date.now() > data.expiresAt) return null;
    return data;
  } catch (_) {
    return null;
  }
}

export function getAuth() {
  return read();
}

export function token() {
  return read()?.token || null;
}

export function setAuth(response) {
  const data = {
    token: response.access_token,
    user: response.user,
    expiresAt: Date.now() + (response.expires_in || 0) * 1000,
  };
  try { localStorage.setItem(KEY, JSON.stringify(data)); } catch (_) { /* storage blocked */ }
  listeners.forEach(fn => fn(data));
}

export function clearAuth() {
  try { localStorage.removeItem(KEY); } catch (_) { /* storage blocked */ }
  listeners.forEach(fn => fn(null));
}

export function onAuthChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
