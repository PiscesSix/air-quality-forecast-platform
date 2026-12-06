// Khung SPA: router theo hash, sidebar (trang + 12 trạm), pill trạng thái realtime, menu người dùng.
import { api } from "./api.js";
import { clearAuth, getAuth, onAuthChange } from "./auth.js";
import { destroyAll } from "./charts.js";
import { icon } from "./icons.js";
import { esc, level, STATIONS, toast } from "./ui.js";

const ROUTES = {
  "tong-quan": { module: "./pages/overview.js", label: "Tổng quan", icon: "layout-dashboard", group: "main" },
  "cac-tram": { module: "./pages/stations.js", label: "Các trạm", icon: "map-pin", group: "main" },
  "so-sanh": { module: "./pages/compare.js", label: "So sánh mô hình", icon: "chart-column", group: "main" },
  "lich-su": { module: "./pages/history.js", label: "Lịch sử dự báo", icon: "history", group: "main" },
  "du-lieu-sql": { module: "./pages/sql.js", label: "Dữ liệu SQL", icon: "database", group: "main" },
  "he-thong": { module: "./pages/system.js", label: "Hệ thống", icon: "server", group: "main" },
  "phan-tich": { module: "./pages/analysis.js", label: "Phân tích nâng cao", icon: "chart-scatter", group: "highlight" },
  "bao-cao": { module: "./pages/report.js", label: "Báo cáo DA3", icon: "book-open", group: "highlight" },
  "dang-nhap": { module: "./pages/login.js", label: "Đăng nhập", icon: "log-in", group: "hidden" },
};
const DEFAULT_ROUTE = "tong-quan";
const STATION_KEY = "airscope-station";
const GLOBAL_MS = 5000;

const view = document.getElementById("view");
const state = { station: readStation() || "Dongsi", pinned: !!readStation(), route: null, renderId: 0, status: null, latest: {}, timers: [] };

function readStation() {
  try {
    const s = localStorage.getItem(STATION_KEY);
    return STATIONS.includes(s) ? s : null;
  } catch (_) {
    return null;
  }
}
const currentRoute = () => {
  const name = location.hash.replace(/^#\/?/, "").split("?")[0];
  return ROUTES[name] ? name : null;
};

// ------------------------------------------------------------------ sidebar
const LINEART = `
<svg class="lineart" viewBox="0 0 180 90" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" aria-hidden="true">
  <path d="M6 88V52h14V38h12v50M32 60h10v28M42 88V30h16v58M58 44h12v44M70 88V18h14v70M84 52h14v36M98 88V40h12v48M110 56h14v32M124 88V26h12v62M136 48h14v40M150 88V58h16v30"/>
  <path d="M10 60h6M10 70h6M48 40h4M48 52h4M48 64h4M75 28h4M75 40h4M75 52h4M129 36h3M129 48h3"/>
  <path d="M4 20c10-6 18-6 28 0M120 12c10-6 20-6 30 0M60 8c6-4 12-4 18 0"/>
</svg>`;

function navItem(name) {
  const r = ROUTES[name];
  const active = state.route === name ? " active" : "";
  return `<a class="nav-item${active}" href="#/${name}">${icon(r.icon, 18)}<span>${esc(r.label)}</span></a>`;
}

function renderSidebar() {
  const stations = STATIONS.map(st => {
    const f = state.latest[st];
    const active = state.station === st && state.route === "tong-quan" ? " active" : "";
    return `<button class="nav-item${active}" type="button" data-station="${st}"><span class="lvl" data-lvl="${st}"></span>
      <span>${st}</span><span class="nv" data-nv="${st}">${f ? Math.round(f.predicted_pm25) : ""}</span></button>`;
  }).join("");
  document.getElementById("sidebar").innerHTML = `
    <div class="side-group"><div class="side-title">Trang</div>
      ${Object.keys(ROUTES).filter(n => ROUTES[n].group === "main").map(navItem).join("")}</div>
    <div class="side-group"><div class="side-title"><span class="star">${icon("sparkles", 14)}</span>Điểm nổi bật</div>
      ${Object.keys(ROUTES).filter(n => ROUTES[n].group === "highlight").map(navItem).join("")}</div>
    <div class="side-group"><div class="side-title">Trạm quan trắc <span class="sub" style="margin:0 0 0 auto">dự báo +1h</span></div>
      <div class="side-scroll">${stations}</div></div>
    <div class="side-foot">${LINEART}
      <p class="quote">Biết trước không khí hôm nay để chủ động hơn ngày mai.</p>
      <div class="student">Dự án 3<b>Dự báo chất lượng không khí realtime</b>Random Forest · Ensemble Learning</div></div>`;
  document.querySelectorAll("[data-station]").forEach(btn =>
    btn.addEventListener("click", () => setStation(btn.dataset.station)));
  paintDots();
}

function paintDots() {
  STATIONS.forEach(st => {
    const f = state.latest[st];
    const dot = document.querySelector(`[data-lvl="${st}"]`);
    const nv = document.querySelector(`[data-nv="${st}"]`);
    if (dot) dot.style.background = f ? level(f.predicted_pm25).color : "#CBD0DD";
    if (nv) nv.textContent = f ? Math.round(f.predicted_pm25) : "";
  });
}

function setStation(st) {
  state.station = st;
  state.pinned = true;
  try { localStorage.setItem(STATION_KEY, st); } catch (_) { /* storage bị chặn */ }
  renderPill();
  if (state.route === "tong-quan") render();
  else location.hash = "#/tong-quan";
}

function renderPill() {
  document.getElementById("viewingPill").innerHTML =
    `${icon("map-pin", 16)}<span>Trạm đang xem: <b>${esc(state.station)}</b></span>`;
}

function renderLive(failed = false) {
  const el = document.getElementById("livePill");
  const s = state.status;
  let cls = "wait", text = "Đang kết nối…";
  if (failed || !s) { cls = "bad"; text = "Mất kết nối Forecast API"; }
  else if (s.consumer_state === "reconnecting") { cls = "bad"; text = "Đang kết nối lại simulator…"; }
  else if (s.consumer_state === "connected" && s.overall_status === "ready") { cls = "ok"; text = "Realtime · đang nhận dữ liệu"; }
  else if (s.consumer_state === "connected") { cls = "warn"; text = "Đang khởi động (warming up)"; }
  else if (s.consumer_state === "backfilling") { cls = "warn"; text = "Đang nạp dữ liệu gần nhất…"; }
  el.className = `pill live ${cls}`;
  el.innerHTML = `<span>${esc(text)}</span>`;
}

async function refreshGlobal() {
  try {
    const [s, l] = await Promise.all([api("/api/v1/status"), api("/api/v1/forecasts/latest")]);
    state.status = s;
    state.latest = Object.fromEntries(l.forecasts.map(f => [f.station, f]));
    // Chưa chọn trạm nào và trạm mặc định đang thiếu số liệu: tạm chuyển sang trạm đầu tiên có dự báo
    if (!state.pinned && !state.latest[state.station] && l.forecasts.length) {
      state.station = l.forecasts[0].station;
      renderPill();
      if (state.route === "tong-quan") render();
    }
    renderLive();
    paintDots();
  } catch (_) {
    state.status = null;
    renderLive(true);
  }
}

// ------------------------------------------------------------------ user menu
function renderUserMenu() {
  const auth = getAuth();
  const box = document.getElementById("userMenu");
  if (!auth) {
    box.innerHTML = `<a class="btn ghost small" href="#/dang-nhap">${icon("log-in", 16)}Đăng nhập</a>`;
    return;
  }
  const name = auth.user.username;
  box.innerHTML = `
    <button class="user-btn" type="button" aria-haspopup="true" aria-expanded="false">
      <span class="avatar">${esc(name.charAt(0).toUpperCase())}</span><span>${esc(name)}</span>
    </button>
    <div class="menu" role="menu">
      <div class="meta">Đã đăng nhập bằng JWT${auth.user.is_admin ? " · quản trị" : ""}</div>
      <a href="#/lich-su" role="menuitem">${icon("history", 16)}Lịch sử dự báo</a>
      ${auth.user.is_admin ? `<a href="#/du-lieu-sql" role="menuitem">${icon("database", 16)}Dữ liệu SQL</a>` : ""}
      <button type="button" data-logout role="menuitem">${icon("log-out", 16)}Đăng xuất</button>
    </div>`;
  const btn = box.querySelector(".user-btn");
  const menu = box.querySelector(".menu");
  btn.addEventListener("click", e => {
    e.stopPropagation();
    btn.setAttribute("aria-expanded", String(menu.classList.toggle("open")));
  });
  box.querySelector("[data-logout]").addEventListener("click", () => { clearAuth(); toast("Đã đăng xuất"); });
}
document.addEventListener("click", () => document.querySelectorAll(".menu.open").forEach(m => m.classList.remove("open")));

// ------------------------------------------------------------------ routing
function clearTimers() {
  state.timers.forEach(clearInterval);
  state.timers = [];
}

async function render() {
  const name = currentRoute() || DEFAULT_ROUTE;
  state.route = name;
  const id = ++state.renderId;
  clearTimers();
  destroyAll();
  renderSidebar();
  renderPill();

  const route = ROUTES[name];
  let page;
  try {
    page = (await import(route.module)).default;
  } catch (err) {
    view.innerHTML = `<div class="card"><div class="state error">${icon("circle-alert", 34)}<b>Lỗi tải trang</b><p>${esc(err.message)}</p></div></div>`;
    return;
  }
  if (id !== state.renderId) return;

  document.getElementById("pageIcon").innerHTML = icon(page.icon || route.icon, 28);
  document.getElementById("pageTitle").textContent = page.title;
  document.getElementById("pageSub").textContent = page.subtitle;
  document.title = `${page.title} · AirScope`;

  const ctx = {
    station: state.station,
    setStation,
    status: () => state.status,
    alive: () => id === state.renderId,
    /** Chạy fn ngay rồi lặp lại mỗi `ms`; tự dừng khi chuyển trang. */
    poll(fn, ms = GLOBAL_MS) {
      const run = () => { if (id === state.renderId) Promise.resolve(fn()).catch(() => {}); };
      run();
      state.timers.push(setInterval(run, ms));
    },
  };
  view.innerHTML = "";
  try {
    await page.render(view, ctx);
  } catch (err) {
    if (ctx.alive()) {
      view.innerHTML = `<div class="card"><div class="state error">${icon("circle-alert", 34)}<b>Có lỗi khi hiển thị trang</b><p>${esc(err.message)}</p></div></div>`;
    }
  }
}

window.addEventListener("hashchange", render);
onAuthChange(() => { renderUserMenu(); render(); });
renderUserMenu();
renderLive();
render();
refreshGlobal();
setInterval(refreshGlobal, GLOBAL_MS);
