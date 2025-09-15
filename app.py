import json
import os
from datetime import datetime
from urllib.parse import urlparse
from flask import Flask, render_template_string, request, redirect, url_for, abort, make_response
from flask_socketio import SocketIO, emit

# Configuration
ADMIN_PASSCODE = os.environ.get("ADMIN_PASSCODE", "1234")
ACCESS_TOKEN = os.environ.get("ACCESS_TOKEN")  # if set, require QR token
DATA_FILE = os.path.join(os.path.dirname(__file__), "data.json")
CLASS_IDS = [
    # 1F
    *[f"1{str(i).zfill(2)}" for i in range(1, 9 + 1) if i != 9],  # 101~108
    # 2F
    *[f"2{str(i).zfill(2)}" for i in range(1, 9 + 1)],             # 201~209
    # 3F
    *[f"3{str(i).zfill(2)}" for i in range(1, 8 + 1)],             # 301~308
]
# Fix the exact required set based on problem statement
CLASS_IDS = [
    *[f"1{str(i).zfill(2)}" for i in range(1, 9) ],   # 101-108 (8 rooms)
    *[f"2{str(i).zfill(2)}" for i in range(1, 10)],   # 201-209 (9 rooms)
    *[f"3{str(i).zfill(2)}" for i in range(1, 9)],    # 301-308 (8 rooms)
]

DEFAULT_STATUS = {
    "level": "normal",  # normal | busy | very_busy | closed
    "count": 0,
    "updatedAt": None,
}

app = Flask(__name__)

# Choose async mode automatically: eventlet if installed, otherwise threading
try:
    import eventlet  # type: ignore  # noqa: F401
    _async_mode = "eventlet"
except Exception:
    _async_mode = "threading"

socketio = SocketIO(app, cors_allowed_origins="*", async_mode=_async_mode)


def load_data():
    if not os.path.exists(DATA_FILE):
        data = {room_id: {**DEFAULT_STATUS} for room_id in CLASS_IDS}
        save_data(data)
        return data
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            data = {room_id: {**DEFAULT_STATUS} for room_id in CLASS_IDS}
            save_data(data)
            return data


def save_data(data):
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DATA_FILE)


# --- Access control (QR token gate) ---
UNAUTHORIZED_TEMPLATE = """
<!doctype html>
<meta charset=\"utf-8\">
<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">
<title>アクセスできません</title>
<style>body{font-family:system-ui,-apple-system,Segoe UI,Roboto,Noto Sans JP,sans-serif;padding:24px;background:#0b132b;color:#e0e6ff}a{color:#7db9ff}</style>
<h1>アクセスできません</h1>
<p>このページは学校内限定公開です。配布されたQRコードからアクセスしてください。</p>
"""


def _has_access_cookie(req: "request") -> bool:
    if not ACCESS_TOKEN:
        return True
    return req.cookies.get("access_granted") == ACCESS_TOKEN


def _is_safe_next_path(next_path: str) -> bool:
    if not next_path:
        return False
    parsed = urlparse(next_path)
    # allow only same-site relative paths
    return (parsed.scheme == "" and parsed.netloc == "" and next_path.startswith("/"))


@app.before_request
def gate_by_qr_token():
    if not ACCESS_TOKEN:
        return None
    path = request.path
    # Public endpoints that must remain accessible
    public_paths = {"/access", "/manifest.webmanifest", "/sw.js", "/static/styles.css"}
    if path in public_paths:
        return None
    # Block everything else until cookie is set
    if not _has_access_cookie(request):
        # For socket.io polling, return 401 quickly
        if path.startswith("/socket.io/"):
            return ("Unauthorized", 401)
        # Normal pages: show message
        return UNAUTHORIZED_TEMPLATE, 403
    return None


# Endpoint to set cookie via QR link: /access?t=TOKEN&next=/
@app.route("/access")
def access_via_qr():
    if not ACCESS_TOKEN:
        # If gating disabled, just go home
        return redirect(url_for('index'))
    token = request.args.get("t", "")
    next_url = request.args.get("next", "/")
    if token != ACCESS_TOKEN:
        return UNAUTHORIZED_TEMPLATE, 403
    if not _is_safe_next_path(next_url):
        next_url = "/"
    resp = make_response(redirect(next_url))
    # Session cookie (expires at browser session end). Set SameSite=Lax.
    resp.set_cookie("access_granted", ACCESS_TOKEN, samesite="Lax", secure=False, httponly=False)
    return resp


INDEX_TEMPLATE = """
<!doctype html>
<html lang=\"ja\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width,initial-scale=1\" />
  <meta name=\"theme-color\" content=\"#0b132b\" />
  <link rel=\"manifest\" href=\"/manifest.webmanifest\" />
  <link rel=\"apple-touch-icon\" href=\"/static/icon-192.png\" />
  <title>混み具合ダッシュボード</title>
  <link rel=\"stylesheet\" href=\"/static/styles.css\" />
  <script src=\"https://cdn.socket.io/4.7.5/socket.io.min.js\" crossorigin=\"anonymous\"></script>
  <script>
    if ('serviceWorker' in navigator) {
      window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js').catch(() => {});
      });
    }
  </script>
</head>
<body>
  <header>
    <h1>混み具合ダッシュボード</h1>
    <nav><a href=\"{{ url_for('admin') }}\">管理</a></nav>
  </header>
  <main>
    <div id=\"grid\" class=\"grid\"></div>
  </main>
  <footer>
    <small>最終更新: <span id=\"last-updated\">--</span></small>
  </footer>
  <script>
    const socket = io();
    const grid = document.getElementById('grid');
    const lastUpdated = document.getElementById('last-updated');

    const classIds = {{ class_ids | tojson }};

    function render(data) {
      grid.innerHTML = '';
      let last = 0;
      classIds.forEach((id) => {
        const item = data[id] || { level: 'normal', count: 0, updatedAt: null };
        const div = document.createElement('div');
        div.className = `card ${item.level}`;
        const time = item.updatedAt ? new Date(item.updatedAt).toLocaleTimeString() : '--';
        div.innerHTML = `
          <div class=\"room\">${id}</div>
          <div class=\"level\">${label(item.level)}</div>
          <div class=\"count\">人数: ${item.count}</div>
          <div class=\"time\">更新: ${time}</div>
        `;
        grid.appendChild(div);
        if (item.updatedAt) {
          last = Math.max(last, new Date(item.updatedAt).getTime());
        }
      });
      lastUpdated.textContent = last ? new Date(last).toLocaleString() : '--';
    }

    function label(level) {
      switch(level) {
        case 'normal': return '余裕あり';
        case 'busy': return 'やや混雑';
        case 'very_busy': return '混雑';
        case 'closed': return '閉室';
        default: return level;
      }
    }

    socket.on('connect', () => {
      socket.emit('request_state');
    });

    socket.on('state', (data) => {
      render(data);
    });

    socket.on('updated', (data) => {
      render(data);
    });
  </script>
</body>
</html>
"""


ADMIN_TEMPLATE = """
<!doctype html>
<html lang=\"ja\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width,initial-scale=1\" />
  <meta name=\"theme-color\" content=\"#0b132b\" />
  <link rel=\"manifest\" href=\"/manifest.webmanifest\" />
  <link rel=\"apple-touch-icon\" href=\"/static/icon-192.png\" />
  <title>管理ページ</title>
  <link rel=\"stylesheet\" href=\"/static/styles.css\" />
  <script src=\"https://cdn.socket.io/4.7.5/socket.io.min.js\" crossorigin=\"anonymous\"></script>
  <script>
    if ('serviceWorker' in navigator) {
      window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js').catch(() => {});
      });
    }
  </script>
</head>
<body>
  <header>
    <h1>管理ページ</h1>
    <nav><a href=\"{{ url_for('index') }}\">戻る</a></nav>
  </header>
  <main>
    <form id=\"login-form\" class=\"card\" style=\"max-width:480px;margin:0 auto 16px;\">
      <label>パスコード: <input id=\"passcode\" type=\"password\" placeholder=\"1234\" /></label>
      <button type=\"submit\">ログイン</button>
      <small id=\"login-msg\"></small>
    </form>
    <div id=\"panel\" style=\"display:none;\">
      <div class=\"grid\" id=\"grid\"></div>
    </div>
  </main>
  <script>
    const socket = io();
    const loginForm = document.getElementById('login-form');
    const passInput = document.getElementById('passcode');
    const loginMsg = document.getElementById('login-msg');
    const panel = document.getElementById('panel');
    const grid = document.getElementById('grid');
    const classIds = {{ class_ids | tojson }};

    let authed = false;

    loginForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const code = passInput.value.trim();
      if (!code) return;
      socket.emit('admin_login', { passcode: code });
    });

    socket.on('admin_login_result', (ok) => {
      authed = ok;
      loginMsg.textContent = ok ? 'OK' : 'NG';
      if (ok) {
        loginForm.style.display = 'none';
        panel.style.display = 'block';
        socket.emit('request_state');
      }
    });

    socket.on('state', (data) => {
      if (!authed) return;
      renderAdmin(data);
    });

    socket.on('updated', (data) => {
      if (!authed) return;
      renderAdmin(data);
    });

    function renderAdmin(data) {
      grid.innerHTML = '';
      classIds.forEach((id) => {
        const item = data[id] || { level: 'normal', count: 0 };
        const div = document.createElement('div');
        div.className = `card ${item.level}`;
        div.innerHTML = `
          <div class=\"room\">${id}</div>
          <div class=\"controls\">
            <label>状態:
              <select data-room=\"${id}\" class=\"level\">
                <option value=\"normal\" ${item.level==='normal'?'selected':''}>余裕あり</option>
                <option value=\"busy\" ${item.level==='busy'?'selected':''}>やや混雑</option>
                <option value=\"very_busy\" ${item.level==='very_busy'?'selected':''}>混雑</option>
                <option value=\"closed\" ${item.level==='closed'?'selected':''}>閉室</option>
              </select>
            </label>
            <label>人数:
              <input type=\"number\" min=\"0\" value=\"${item.count}\" data-room=\"${id}\" class=\"count\" />
            </label>
            <button data-room=\"${id}\" class=\"save\">保存</button>
          </div>
        `;
        grid.appendChild(div);
      });

      Array.from(document.querySelectorAll('button.save')).forEach(btn => {
        btn.addEventListener('click', (e) => {
          const room = e.target.getAttribute('data-room');
          const level = document.querySelector(`select.level[data-room=\"${room}\"]`).value;
          const count = parseInt(document.querySelector(`input.count[data-room=\"${room}\"]`).value || '0', 10);
          socket.emit('update_room', { room, level, count });
        });
      });
    }
  </script>
</body>
</html>
"""


STYLES_CSS = """
:root { --gap: 10px; --card-radius: 12px; --bg: #0b132b; --fg: #e0e6ff; --muted:#a8b2d1; }
* { box-sizing: border-box; }
body { margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, Noto Sans JP, sans-serif; background: var(--bg); color: var(--fg); }
header { display:flex; align-items:center; justify-content:space-between; padding: 12px 16px; border-bottom: 1px solid #1c2541; }
header h1 { margin: 0; font-size: 20px; }
header a { color: #7db9ff; text-decoration: none; }
main { padding: 16px; }
.grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: var(--gap); }
.card { background:#1c2541; border-radius: var(--card-radius); padding: 12px; border:1px solid #243b55; }
.card .room { font-weight:bold; margin-bottom: 4px; }
.card .level { font-size: 14px; color: var(--muted); margin-bottom: 6px; }
.card .count { font-size: 14px; margin-bottom: 6px; }
.card .time { font-size: 12px; color: var(--muted); }
.card.normal { border-color:#2ecc71; }
.card.busy { border-color:#f1c40f; }
.card.very_busy { border-color:#e67e22; }
.card.closed { border-color:#e74c3c; opacity:0.7; }
.controls { display:flex; flex-direction:column; gap:6px; }
label { display:flex; align-items:center; justify-content:space-between; gap:8px; }
select, input, button { font: inherit; padding:6px 8px; border-radius:8px; border:1px solid #2a3f5f; background:#0a1628; color:var(--fg); }
button { cursor:pointer; background:#0b5ed7; border-color:#0b5ed7; }
button:hover { filter:brightness(1.1); }
footer { padding: 8px 16px; border-top: 1px solid #1c2541; color: var(--muted); }
"""


@app.route("/")
def index():
    data = load_data()
    return render_template_string(INDEX_TEMPLATE, class_ids=CLASS_IDS)


@app.route("/admin")
def admin():
    return render_template_string(ADMIN_TEMPLATE, class_ids=CLASS_IDS)


@app.route('/static/styles.css')
def styles():
    return STYLES_CSS, 200, {"Content-Type": "text/css; charset=utf-8"}


# --- PWA endpoints ---
@app.route('/manifest.webmanifest')
def manifest():
    manifest = {
        "name": "混み具合ダッシュボード",
        "short_name": "混み具合",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b132b",
        "theme_color": "#0b132b",
        "icons": [
            {
                "src": "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='512' height='512'><rect width='100%' height='100%' fill='%230b132b'/><text x='50%' y='55%' dominant-baseline='middle' text-anchor='middle' font-size='220' fill='%23e0e6ff'>F</text></svg>",
                "sizes": "512x512",
                "type": "image/svg+xml",
                "purpose": "any maskable"
            }
        ]
    }
    return json.dumps(manifest, ensure_ascii=False), 200, {"Content-Type": "application/manifest+json; charset=utf-8"}


@app.route('/sw.js')
def service_worker():
    sw = """
self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open('v1').then((cache) => cache.addAll([
    '/', '/admin', '/static/styles.css', '/manifest.webmanifest'
  ])));
});
self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith('/socket.io/')) {
    return; // don't cache socket.io
  }
  if (event.request.method !== 'GET') return;
  event.respondWith(
    caches.match(event.request).then((cached) => {
      const fetchPromise = fetch(event.request).then((response) => {
        const copy = response.clone();
        caches.open('v1').then((cache) => cache.put(event.request, copy));
        return response;
      }).catch(() => cached);
      return cached || fetchPromise;
    })
  );
});
"""
    return sw, 200, {"Content-Type": "application/javascript; charset=utf-8", "Service-Worker-Allowed": "/"}


# --- Socket.IO events ---
@socketio.on('connect')
def on_connect():
    # Reject socket connection if QR cookie missing
    if ACCESS_TOKEN and not _has_access_cookie(request):
        return False


@socketio.on('request_state')
def handle_request_state():
    emit('state', load_data())


@socketio.on('admin_login')
def handle_admin_login(payload):
    ok = isinstance(payload, dict) and payload.get('passcode') == ADMIN_PASSCODE
    emit('admin_login_result', bool(ok))


@socketio.on('update_room')
def handle_update_room(payload):
    if not isinstance(payload, dict):
        return
    # Optionally block updates if no QR cookie (same as view)
    if ACCESS_TOKEN and not _has_access_cookie(request):
        return
    room = payload.get('room')
    level = payload.get('level')
    count = payload.get('count')

    if room not in CLASS_IDS:
        return
    if level not in {"normal", "busy", "very_busy", "closed"}:
        return
    try:
        count = int(count)
        if count < 0:
            count = 0
    except Exception:
        count = 0

    data = load_data()
    data[room] = {
        "level": level,
        "count": count,
        "updatedAt": datetime.utcnow().isoformat() + "Z",
    }
    save_data(data)
    socketio.emit('updated', data)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    socketio.run(app, host="0.0.0.0", port=port)
