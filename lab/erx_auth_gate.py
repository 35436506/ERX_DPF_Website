"""
ERX — Cổng đăng nhập Google cho demand.erx.vn (bản có duyệt tự động + trang quản trị)
====================================================================================

Chạy nội bộ ở cổng 8100 (do deploy/start.sh khởi động). Caddy hỏi cổng này trước MỌI
yêu cầu (forward_auth). Ai chưa đăng nhập, hoặc chưa được duyệt, không vào được website,
Lab hay API.

Ai được vào (kiểm tra theo thứ tự):
  1. Quản trị viên (ADMIN_EMAILS) — luôn được vào, vào được trang quản trị.
  2. Người bị "Khoá" trên trang quản trị — luôn bị chặn (trừ quản trị viên).
  3. Email trong ALLOWED_EMAILS hoặc thuộc tên miền ALLOWED_DOMAINS — tự được vào.
  4. Người đã được duyệt trên trang quản trị, hoặc đã nhập đúng mã lớp — được vào.
  5. Còn lại: thấy trang "Đang chờ duyệt" — nhập mã lớp, hoặc chờ quản trị viên duyệt.

Đường dẫn:
  /api/auth/google/login     → chuyển sang trang đăng nhập Google
  /api/auth/google/callback  → Google gửi người dùng quay lại đây
  /api/auth/access           → trang "chờ duyệt / nhập mã lớp"
  /api/auth/admin            → trang quản trị (chỉ ADMIN_EMAILS)
  /api/auth/logout           → đăng xuất
  /api/auth/me               → xem đang đăng nhập bằng email nào
  /auth/check                → chỉ Caddy gọi nội bộ

Biến môi trường (Railway → Variables):
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI, SESSION_SECRET   bắt buộc
  ADMIN_EMAILS        email quản trị viên, cách nhau dấu phẩy (nếu bỏ trống: dùng ALLOWED_EMAILS)
  ALLOWED_EMAILS      (tuỳ chọn) email luôn được vào
  ALLOWED_DOMAINS     (tuỳ chọn) tên miền email tự được vào, ví dụ erx.vn
  DATA_DIR            thư mục lưu dữ liệu, mặc định /data (gắn Railway Volume vào đây)
  SUPPORT_EMAIL       (tuỳ chọn) email liên hệ hiện cho người bị từ chối
  SESSION_HOURS       (tuỳ chọn) số giờ giữ đăng nhập, mặc định 12
  PUBLIC_PATHS        (tuỳ chọn) đường dẫn không cần đăng nhập, ví dụ /privacy.html,/terms.html
  AUTH_DISABLED       (tuỳ chọn) "true" để tạm tắt đăng nhập khi khẩn cấp
  TZ_OFFSET_HOURS     (tuỳ chọn) múi giờ hiển thị, mặc định 7 (Việt Nam)

Không cần cài thêm thư viện: chỉ dùng FastAPI + uvicorn + thư viện chuẩn Python (sqlite3).
"""

import base64
import csv
import hashlib
import hmac
import html
import io
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response


# ======================================================================
# Cấu hình
# ======================================================================

def _env(name, default=""):
    return os.environ.get(name, default).strip()


def _csv(name):
    return [x.strip().lower() for x in _env(name).split(",") if x.strip()]


CLIENT_ID = _env("GOOGLE_CLIENT_ID")
CLIENT_SECRET = _env("GOOGLE_CLIENT_SECRET")
REDIRECT_URI = _env("GOOGLE_REDIRECT_URI")
SESSION_SECRET = _env("SESSION_SECRET")
ALLOWED_EMAILS = set(_csv("ALLOWED_EMAILS"))
ALLOWED_DOMAINS = {d.lstrip("@") for d in _csv("ALLOWED_DOMAINS")}
ADMIN_EMAILS = set(_csv("ADMIN_EMAILS")) or set(ALLOWED_EMAILS)
SUPPORT_EMAIL = _env("SUPPORT_EMAIL") or (sorted(ADMIN_EMAILS)[0] if ADMIN_EMAILS else "")
SESSION_HOURS = float(_env("SESSION_HOURS", "12") or 12)
PUBLIC_PATHS = ["/healthz"] + [p.strip() for p in _env("PUBLIC_PATHS").split(",") if p.strip()]
AUTH_DISABLED = _env("AUTH_DISABLED").lower() in ("1", "true", "yes", "on")
LOCAL_TZ = timezone(timedelta(hours=float(_env("TZ_OFFSET_HOURS", "7") or 7)))

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = _env("GOOGLE_TOKEN_URL", "https://oauth2.googleapis.com/token")
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")

SESSION_COOKIE = "erx_session"
STATE_COOKIE = "erx_oauth_state"
SECURE_COOKIE = REDIRECT_URI.startswith("https://")
LOGIN_PATH = "/api/auth/google/login"
ACCESS_PATH = "/api/auth/access"
ADMIN_PATH = "/api/auth/admin"
EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,39}$")

if len(SESSION_SECRET) < 32:
    print("[auth] CẢNH BÁO: SESSION_SECRET thiếu hoặc ngắn hơn 32 ký tự — dùng khoá tạm; "
          "mọi người sẽ phải đăng nhập lại mỗi lần website khởi động lại.", flush=True)
    SESSION_SECRET = secrets.token_urlsafe(48)
if not (CLIENT_ID and CLIENT_SECRET and REDIRECT_URI):
    print("[auth] CẢNH BÁO: thiếu GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / GOOGLE_REDIRECT_URI.", flush=True)
if not ADMIN_EMAILS:
    print("[auth] CẢNH BÁO: chưa đặt ADMIN_EMAILS — không ai vào được trang quản trị.", flush=True)
if AUTH_DISABLED:
    print("[auth] CẢNH BÁO: AUTH_DISABLED=true — website đang MỞ cho mọi người.", flush=True)


# ======================================================================
# Lưu trữ (SQLite trên Railway Volume)
# ======================================================================

def _pick_data_dir():
    wanted = _env("DATA_DIR") or _env("RAILWAY_VOLUME_MOUNT_PATH") or "/data"
    try:
        os.makedirs(wanted, exist_ok=True)
        probe = os.path.join(wanted, ".write_test")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        return wanted, True
    except Exception:
        fallback = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".auth_data")
        os.makedirs(fallback, exist_ok=True)
        return fallback, False


DATA_DIR, DATA_DIR_OK = _pick_data_dir()
DB_PATH = os.path.join(DATA_DIR, "erx_auth.db")
# Trên Railway, /data chỉ là ổ bền khi đã gắn Volume. Biến RAILWAY_VOLUME_MOUNT_PATH do Railway tự đặt.
_ON_RAILWAY = any(_env(k) for k in ("RAILWAY_PROJECT_ID", "RAILWAY_ENVIRONMENT_NAME", "RAILWAY_ENVIRONMENT"))
_MOUNT = _env("RAILWAY_VOLUME_MOUNT_PATH").rstrip("/")
VOLUME_MOUNTED = (not _ON_RAILWAY) or bool(_MOUNT and (DATA_DIR + "/").startswith(_MOUNT + "/"))
if not DATA_DIR_OK:
    print(f"[auth] CẢNH BÁO: không ghi được vào DATA_DIR — tạm lưu ở {DATA_DIR}; "
          "dữ liệu duyệt sẽ MẤT khi deploy lại.", flush=True)
elif not VOLUME_MOUNTED:
    print("[auth] CẢNH BÁO: chưa gắn Railway Volume — dữ liệu duyệt sẽ MẤT khi deploy lại.", flush=True)

_db_lock = threading.Lock()
_db = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
_db.row_factory = sqlite3.Row
with _db_lock:
    _db.execute("PRAGMA journal_mode=WAL")
    _db.execute("""CREATE TABLE IF NOT EXISTS users (
        email TEXT PRIMARY KEY, name TEXT DEFAULT '', status TEXT NOT NULL,
        source TEXT DEFAULT '', note TEXT DEFAULT '', decided_by TEXT DEFAULT '',
        created_at INTEGER, updated_at INTEGER, last_login INTEGER)""")
    _db.execute("""CREATE TABLE IF NOT EXISTS codes (
        code TEXT PRIMARY KEY, label TEXT DEFAULT '', expires_on TEXT DEFAULT '',
        max_uses INTEGER, uses INTEGER DEFAULT 0, active INTEGER DEFAULT 1,
        created_by TEXT DEFAULT '', created_at INTEGER)""")
print(f"[auth] Sẵn sàng. Dữ liệu: {DB_PATH}. Quản trị viên: {len(ADMIN_EMAILS)}. "
      f"Email luôn được vào: {len(ALLOWED_EMAILS)}. Tên miền tự duyệt: {len(ALLOWED_DOMAINS)}.", flush=True)


def _q(sql, args=(), one=False):
    with _db_lock:
        cur = _db.execute(sql, args)
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def _now():
    return int(time.time())


def _fmt(ts):
    if not ts:
        return ""
    return datetime.fromtimestamp(int(ts), LOCAL_TZ).strftime("%d/%m/%Y %H:%M")


def _today_local():
    return datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")


def _get_user(email):
    return _q("SELECT * FROM users WHERE email=?", (email,), one=True)


def _set_status(email, status, source=None, decided_by="", name=None):
    now = _now()
    with _db_lock:
        row = _db.execute("SELECT email FROM users WHERE email=?", (email,)).fetchone()
        if row:
            sets, args = ["status=?", "updated_at=?", "decided_by=?"], [status, now, decided_by]
            if source is not None:
                sets.append("source=?"); args.append(source)
            if name:
                sets.append("name=?"); args.append(name)
            _db.execute(f"UPDATE users SET {', '.join(sets)} WHERE email=?", (*args, email))
        else:
            _db.execute("INSERT INTO users (email, name, status, source, decided_by, created_at, updated_at) "
                        "VALUES (?,?,?,?,?,?,?)", (email, name or "", status, source or "", decided_by, now, now))


def _record_login(email, name):
    now = _now()
    with _db_lock:
        row = _db.execute("SELECT email FROM users WHERE email=?", (email,)).fetchone()
        if row:
            _db.execute("UPDATE users SET last_login=?, name=CASE WHEN ?<>'' THEN ? ELSE name END WHERE email=?",
                        (now, name, name, email))
        else:
            _db.execute("INSERT INTO users (email, name, status, source, created_at, updated_at, last_login) "
                        "VALUES (?,?,?,?,?,?,?)", (email, name, "pending", "", now, now, now))


# ======================================================================
# Quy tắc quyền truy cập
# ======================================================================

def _is_admin(email):
    return (email or "").lower() in ADMIN_EMAILS


def _env_allowed(email):
    email = (email or "").lower()
    return email in ALLOWED_EMAILS or email.rsplit("@", 1)[-1] in ALLOWED_DOMAINS


def _access(email):
    """Trả về (được_vào: bool, trạng_thái: str)."""
    email = (email or "").lower()
    if not email:
        return False, "none"
    if _is_admin(email):
        return True, "admin"
    row = _get_user(email)
    status = row["status"] if row else "none"
    if status == "blocked":
        return False, "blocked"
    if _env_allowed(email):
        return True, "rule"
    if status == "approved":
        return True, "approved"
    return False, status


def _is_public(path):
    for p in PUBLIC_PATHS:
        if p.endswith("/") or p.endswith("*"):
            if path.startswith(p.rstrip("*")):
                return True
        elif path == p:
            return True
    return False


def _safe_next(target):
    """Chỉ cho quay về đường dẫn trong chính website (chặn chuyển hướng sang trang lạ)."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    if target.startswith("/api/auth/"):
        return "/"
    return target


# ---- Mã lớp ----

_code_fail = {}  # email -> [thời điểm nhập sai]
CODE_MAX_FAILS, CODE_FAIL_WINDOW = 8, 3600


def _code_rate_limited(email):
    recent = [t for t in _code_fail.get(email, []) if t > time.time() - CODE_FAIL_WINDOW]
    _code_fail[email] = recent
    return len(recent) >= CODE_MAX_FAILS


def _redeem_code(email, raw_code):
    """Trả về (thành_công, thông_báo_lỗi)."""
    code = (raw_code or "").strip().upper()
    if _code_rate_limited(email):
        return False, "Bạn đã nhập sai quá nhiều lần. Vui lòng thử lại sau 1 giờ."
    with _db_lock:
        row = _db.execute("SELECT * FROM codes WHERE code=?", (code,)).fetchone()
        reason = ""
        if not row or not row["active"]:
            reason = "Mã lớp không đúng hoặc đã bị tắt."
        elif row["expires_on"] and _today_local() > row["expires_on"]:
            reason = "Mã lớp đã hết hạn."
        elif row["max_uses"] is not None and row["uses"] >= row["max_uses"]:
            reason = "Mã lớp đã dùng hết số lượt."
        if not reason:
            _db.execute("UPDATE codes SET uses = uses + 1 WHERE code=?", (code,))
    if reason:
        _code_fail.setdefault(email, []).append(time.time())
        print(f"[auth] Mã sai: {email} nhập '{code[:40]}' — {reason}", flush=True)
        return False, reason
    _set_status(email, "approved", source=f"mã lớp {code}", decided_by="tự động")
    print(f"[auth] DUYỆT TỰ ĐỘNG bằng mã {code}: {email}", flush=True)
    return True, ""


# ======================================================================
# Cookie ký bảo mật (HMAC-SHA256) + chống CSRF
# ======================================================================

def _b64e(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hmac(msg):
    return _b64e(hmac.new(SESSION_SECRET.encode(), msg.encode(), hashlib.sha256).digest())


def _sign(data, ttl_seconds):
    data = dict(data, exp=int(time.time()) + int(ttl_seconds))
    body = _b64e(json.dumps(data, separators=(",", ":")).encode())
    return f"{body}.{_hmac(body)}"


def _verify(token):
    try:
        body, sig = (token or "").split(".", 1)
        if not hmac.compare_digest(sig, _hmac(body)):
            return None
        data = json.loads(_b64d(body))
        return data if data.get("exp", 0) > time.time() else None
    except Exception:
        return None


def _session(request):
    s = _verify(request.cookies.get(SESSION_COOKIE))
    return s if s and s.get("email") else None


def _csrf_token(email):
    return _hmac(f"csrf:{email}")[:32]


def _csrf_ok(email, token):
    return bool(token) and hmac.compare_digest(_csrf_token(email), token)


async def _form(request):
    body = (await request.body()).decode("utf-8", errors="replace")
    return {k: v[0] for k, v in urllib.parse.parse_qs(body, keep_blank_values=True).items()}


# ======================================================================
# Giao diện
# ======================================================================

CSS = """
body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#f4f7f5;color:#1d2b24;margin:0}
.wrap{display:flex;min-height:100vh;align-items:center;justify-content:center;padding:16px}
.card{background:#fff;border-radius:14px;box-shadow:0 4px 24px rgba(0,0,0,.08);padding:30px 26px;max-width:460px;width:100%}
h1{font-size:1.25rem;margin:0 0 12px} h2{font-size:1.05rem;margin:28px 0 10px}
p{line-height:1.55;margin:0 0 14px}
.btn,button{display:inline-block;background:#0b7a4b;color:#fff;text-decoration:none;padding:9px 16px;border-radius:8px;
 border:0;font:inherit;cursor:pointer}
.btn.ghost,button.ghost{background:#fff;color:#0b7a4b;border:1px solid #0b7a4b}
button.danger{background:#b3261e} button.small{padding:5px 10px;font-size:.85rem}
input,textarea{font:inherit;padding:9px 11px;border:1px solid #c9d4ce;border-radius:8px;width:100%;box-sizing:border-box}
label{display:block;font-size:.9rem;margin:0 0 6px;color:#3d4a43}
.muted{color:#5d6b64;font-size:.9rem} .err{background:#fdecea;color:#8a1c14;padding:10px 12px;border-radius:8px}
.ok{background:#e6f4ec;color:#0b5a37;padding:10px 12px;border-radius:8px}
.warn{background:#fff4e0;color:#7a4b00;padding:10px 12px;border-radius:8px}
.row{display:flex;gap:8px;align-items:center} .row input{flex:1}
.admin{max-width:1100px;margin:0 auto;padding:24px 16px 60px}
table{border-collapse:collapse;width:100%;background:#fff;border-radius:10px;overflow:hidden;font-size:.9rem}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #e6ece8;vertical-align:top}
th{background:#eef4f0;font-weight:600}
td form{display:inline} .pill{font-size:.8rem;padding:2px 8px;border-radius:99px;background:#eef4f0}
.pill.pending{background:#fff4e0} .pill.blocked,.pill.rejected{background:#fdecea}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;align-items:end}
.top{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px}
"""


def _html(title, body, status=200, wide=False):
    inner = f'<div class="admin">{body}</div>' if wide else f'<div class="wrap"><div class="card">{body}</div></div>'
    doc = (f'<!doctype html><html lang="vi"><head><meta charset="utf-8">'
           f'<meta name="viewport" content="width=device-width,initial-scale=1">'
           f'<title>{html.escape(title)} · ERX</title><style>{CSS}</style></head><body>{inner}</body></html>')
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-store"})


def _page(title, message, link_href="", link_text="", status=200):
    link = (f'<p><a class="btn" href="{html.escape(link_href)}">{html.escape(link_text)}</a></p>'
            if link_href else "")
    return _html(title, f'<h1>{html.escape(title)}</h1><p>{message}</p>{link}'
                        f'<p class="muted">ERX · Demand Planning &amp; Forecasting</p>', status)


def _login_url(next_path):
    return f"{LOGIN_PATH}?next={urllib.parse.quote(next_path, safe='')}"


def _access_url(next_path):
    return f"{ACCESS_PATH}?next={urllib.parse.quote(next_path, safe='')}"


def _e(x):
    return html.escape(str(x if x is not None else ""))


# ======================================================================
# Caddy hỏi trước mỗi yêu cầu
# ======================================================================

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/auth/check")
def check(request: Request):
    uri = request.headers.get("x-forwarded-uri", "/")
    method = request.headers.get("x-forwarded-method", "GET").upper()
    path = urllib.parse.urlsplit(uri).path or "/"

    if AUTH_DISABLED or _is_public(path):
        return Response(status_code=200)

    session = _session(request)
    if session:
        ok, _ = _access(session["email"])
        if ok:
            return Response(status_code=200, headers={"X-Auth-User-Email": session["email"]})
        target = _access_url(_safe_next(uri))
    else:
        target = _login_url(_safe_next(uri))

    if method in ("GET", "HEAD"):
        return RedirectResponse(target, status_code=302, headers={"Cache-Control": "no-store"})
    return JSONResponse({"error": "access_required", "url": target}, status_code=401)


# ======================================================================
# Đăng nhập Google
# ======================================================================

@app.get("/api/auth/google/login")
def login(next: str = "/"):
    if not (CLIENT_ID and CLIENT_SECRET and REDIRECT_URI):
        return _page("Chưa cấu hình đăng nhập",
                     "Quản trị viên chưa đặt đủ biến GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET và "
                     "GOOGLE_REDIRECT_URI trong Railway.", status=500)
    state = secrets.token_urlsafe(24)
    params = {"client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "response_type": "code",
              "scope": "openid email profile", "state": state, "prompt": "select_account",
              "access_type": "online"}
    resp = RedirectResponse(f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}", status_code=302)
    resp.set_cookie(STATE_COOKIE, _sign({"s": state, "n": _safe_next(next)}, 600), max_age=600,
                    path="/api/auth", httponly=True, secure=SECURE_COOKIE, samesite="lax")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/auth/google/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    retry = (LOGIN_PATH, "Đăng nhập lại")
    if error:
        return _page("Chưa đăng nhập được", f"Google trả về: {_e(error)}.", *retry, status=400)

    saved = _verify(request.cookies.get(STATE_COOKIE))
    if not saved or not code or not hmac.compare_digest(str(saved.get("s", "")), state):
        return _page("Phiên đăng nhập đã hết hạn",
                     "Vui lòng bấm đăng nhập lại (mỗi lần đăng nhập cần hoàn tất trong 10 phút).",
                     *retry, status=400)

    form = urllib.parse.urlencode({"code": code, "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
                                   "redirect_uri": REDIRECT_URI, "grant_type": "authorization_code"}).encode()
    try:
        req = urllib.request.Request(GOOGLE_TOKEN_URL, data=form, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=15) as r:
            tokens = json.loads(r.read())
        claims = json.loads(_b64d(tokens["id_token"].split(".")[1]))
    except urllib.error.HTTPError as e:
        print(f"[auth] Lỗi đổi mã với Google: {e.code} {e.read().decode(errors='replace')[:300]}", flush=True)
        return _page("Chưa đăng nhập được",
                     "Google từ chối yêu cầu. Thường do GOOGLE_CLIENT_SECRET hoặc GOOGLE_REDIRECT_URI "
                     "trong Railway chưa khớp với Google Cloud.", *retry, status=502)
    except Exception as e:
        print(f"[auth] Lỗi đổi mã với Google: {e!r}", flush=True)
        return _page("Chưa đăng nhập được", "Không kết nối được tới Google. Vui lòng thử lại.", *retry, status=502)

    email = str(claims.get("email", "")).lower()
    name = str(claims.get("name", ""))[:120]
    valid = (claims.get("aud") == CLIENT_ID and claims.get("iss") in GOOGLE_ISSUERS
             and float(claims.get("exp", 0)) > time.time()
             and claims.get("email_verified") in (True, "true") and email)
    if not valid:
        print(f"[auth] Thông tin đăng nhập không hợp lệ: aud={claims.get('aud')} email={email}", flush=True)
        return _page("Chưa đăng nhập được", "Thông tin đăng nhập từ Google không hợp lệ.", *retry, status=400)

    _record_login(email, name)
    ok, why = _access(email)
    if ok and why in ("rule", "admin"):
        row = _get_user(email)
        if row and row["status"] != "approved":
            src = "quản trị viên (ADMIN_EMAILS)" if why == "admin" else "quy tắc tên miền / ALLOWED_EMAILS"
            _set_status(email, "approved", source=src, decided_by="tự động")
    print(f"[auth] Đăng nhập: {email} ({why})", flush=True)

    next_path = _safe_next(saved.get("n"))
    resp = RedirectResponse(next_path if ok else _access_url(next_path), status_code=302)
    resp.set_cookie(SESSION_COOKIE, _sign({"email": email, "name": name}, int(SESSION_HOURS * 3600)),
                    max_age=int(SESSION_HOURS * 3600), path="/", httponly=True,
                    secure=SECURE_COOKIE, samesite="lax")
    resp.delete_cookie(STATE_COOKIE, path="/api/auth")
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ======================================================================
# Trang "chờ duyệt / nhập mã lớp"
# ======================================================================

def _access_page(email, next_path, error="", notice=""):
    ok, status = _access(email)
    row = _get_user(email)
    csrf = _csrf_token(email)
    nxt = _e(next_path)
    head = f'<p class="muted">Đang đăng nhập: <b>{_e(email)}</b></p>'
    other = (f'<p class="muted"><a href="/api/auth/logout?switch=1">Dùng tài khoản Google khác</a></p>')
    msg = (f'<p class="err">{_e(error)}</p>' if error else "") + (f'<p class="ok">{_e(notice)}</p>' if notice else "")

    if status in ("blocked", "rejected"):
        contact = (f' Liên hệ <a href="mailto:{_e(SUPPORT_EMAIL)}">{_e(SUPPORT_EMAIL)}</a> nếu cần hỗ trợ.'
                   if SUPPORT_EMAIL else "")
        word = "đã bị khoá" if status == "blocked" else "chưa được chấp thuận"
        return _html("Không có quyền truy cập",
                     f"<h1>Không có quyền truy cập</h1>{head}<p>Tài khoản này {word} trên website ERX.{contact}</p>{other}",
                     status=403)

    note = _e(row["note"]) if row and row["note"] else ""
    sent = row and row["note"]
    body = f"""
<h1>Tài khoản đang chờ duyệt</h1>{head}{msg}
<p>Bạn đã đăng nhập thành công nhưng tài khoản chưa được cấp quyền vào khoá học.</p>
<h2>Có mã lớp?</h2>
<form method="post" action="/api/auth/redeem">
  <input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="next" value="{nxt}">
  <div class="row"><input name="code" placeholder="Ví dụ: DPF-K1-2026" autocomplete="off" required maxlength="40">
  <button type="submit">Vào học</button></div>
</form>
<h2>Chưa có mã?</h2>
<p class="muted">Yêu cầu của bạn đã được ghi nhận. Quản trị viên sẽ duyệt và bạn chỉ cần tải lại trang này.
{"Bạn có thể để lại lời nhắn (họ tên, lớp, số điện thoại)." if not sent else "Lời nhắn đã gửi:"}</p>
<form method="post" action="/api/auth/request">
  <input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="next" value="{nxt}">
  <textarea name="note" rows="3" maxlength="500" placeholder="Ví dụ: Nguyễn Văn A, lớp DPF K1, 09xx...">{note}</textarea>
  <p style="margin-top:8px"><button class="ghost" type="submit">{"Cập nhật lời nhắn" if sent else "Gửi lời nhắn"}</button>
  <a class="btn ghost" href="{nxt}">Tải lại</a></p>
</form>
{other}<p class="muted">ERX · Demand Planning &amp; Forecasting</p>"""
    return _html("Chờ duyệt", body)


@app.get("/api/auth/access")
def access(request: Request, next: str = "/"):
    session = _session(request)
    next_path = _safe_next(next)
    if not session:
        return RedirectResponse(_login_url(next_path), status_code=302)
    ok, _ = _access(session["email"])
    if ok:
        return RedirectResponse(next_path, status_code=302)
    return _access_page(session["email"], next_path)


@app.post("/api/auth/redeem")
async def redeem(request: Request):
    session = _session(request)
    f = await _form(request)
    next_path = _safe_next(f.get("next"))
    if not session:
        return RedirectResponse(_login_url(next_path), status_code=303)
    email = session["email"]
    if not _csrf_ok(email, f.get("csrf")):
        return _access_page(email, next_path, error="Phiên làm việc hết hạn, vui lòng thử lại.")
    ok, status = _access(email)
    if ok:
        return RedirectResponse(next_path, status_code=303)
    if status in ("blocked", "rejected"):
        return _access_page(email, next_path)
    success, err = _redeem_code(email, f.get("code", ""))
    if success:
        return RedirectResponse(next_path, status_code=303)
    return _access_page(email, next_path, error=err)


@app.post("/api/auth/request")
async def request_access(request: Request):
    session = _session(request)
    f = await _form(request)
    next_path = _safe_next(f.get("next"))
    if not session:
        return RedirectResponse(_login_url(next_path), status_code=303)
    email = session["email"]
    if not _csrf_ok(email, f.get("csrf")):
        return _access_page(email, next_path, error="Phiên làm việc hết hạn, vui lòng thử lại.")
    note = (f.get("note") or "").strip()[:500]
    row = _get_user(email)
    if row and row["status"] == "pending":
        _q("UPDATE users SET note=?, updated_at=? WHERE email=?", (note, _now(), email))
        print(f"[auth] Lời nhắn chờ duyệt từ {email}", flush=True)
    return _access_page(email, next_path, notice="Đã gửi lời nhắn tới quản trị viên." if note else "")


# ======================================================================
# Trang quản trị
# ======================================================================

def _admin_guard(request):
    s = _session(request)
    if not s:
        return None, RedirectResponse(_login_url(ADMIN_PATH), status_code=302)
    if not _is_admin(s["email"]):
        return None, _page("Không có quyền", "Trang này chỉ dành cho quản trị viên.", "/", "Về trang chủ", 403)
    return s["email"], None


def _btn(csrf, action, label, cls="small", **fields):
    hidden = "".join(f'<input type="hidden" name="{_e(k)}" value="{_e(v)}">' for k, v in fields.items())
    confirm = ' onclick="return confirm(\'Chắc chắn?\')"' if "danger" in cls else ""
    return (f'<form method="post" action="{ADMIN_PATH}/action"><input type="hidden" name="csrf" value="{csrf}">'
            f'<input type="hidden" name="action" value="{action}">{hidden}'
            f'<button class="{cls}" type="submit"{confirm}>{label}</button></form>')


STATUS_VI = {"approved": "Đã duyệt", "pending": "Chờ duyệt", "rejected": "Từ chối", "blocked": "Đã khoá"}


@app.get("/api/auth/admin")
def admin(request: Request, msg: str = "", err: str = ""):
    admin_email, deny = _admin_guard(request)
    if deny:
        return deny
    csrf = _csrf_token(admin_email)

    pending = _q("SELECT * FROM users WHERE status='pending' ORDER BY updated_at DESC")
    others = _q("SELECT * FROM users WHERE status<>'pending' ORDER BY "
                "CASE status WHEN 'approved' THEN 0 ELSE 1 END, updated_at DESC")
    codes = _q("SELECT * FROM codes ORDER BY active DESC, created_at DESC")
    today = _today_local()

    banner = ""
    if not DATA_DIR_OK or not VOLUME_MOUNTED:
        banner = ('<p class="warn"><b>Chưa gắn Railway Volume.</b> Danh sách duyệt và mã lớp sẽ mất mỗi lần '
                  'deploy lại. Gắn Volume vào service trên Railway (Mount path: /data) rồi deploy lại.</p>')
    flash = (f'<p class="ok">{_e(msg)}</p>' if msg else "") + (f'<p class="err">{_e(err)}</p>' if err else "")

    if pending:
        prow = "".join(
            f"<tr><td><b>{_e(u['email'])}</b><br><span class='muted'>{_e(u['name'])}</span></td>"
            f"<td>{_e(u['note'])}</td><td>{_fmt(u['created_at'])}</td>"
            f"<td>{_btn(csrf, 'approve', 'Duyệt', email=u['email'])} "
            f"{_btn(csrf, 'reject', 'Từ chối', 'small ghost', email=u['email'])}</td></tr>" for u in pending)
        ptable = (f"<table><tr><th>Email</th><th>Lời nhắn</th><th>Đăng nhập lần đầu</th><th></th></tr>{prow}</table>"
                  f"<p style='margin-top:8px'>{_btn(csrf, 'approve_all', f'Duyệt tất cả ({len(pending)})', 'small ghost')}</p>")
    else:
        ptable = '<p class="muted">Không có ai đang chờ.</p>'

    def code_state(c):
        if not c["active"]:
            return '<span class="pill blocked">Đã tắt</span>'
        if c["expires_on"] and today > c["expires_on"]:
            return '<span class="pill blocked">Hết hạn</span>'
        if c["max_uses"] is not None and c["uses"] >= c["max_uses"]:
            return '<span class="pill blocked">Hết lượt</span>'
        return '<span class="pill">Đang dùng</span>'

    crow = "".join(
        f"<tr><td><b>{_e(c['code'])}</b><br><span class='muted'>{_e(c['label'])}</span></td>"
        f"<td>{_e(datetime.strptime(c['expires_on'], '%Y-%m-%d').strftime('%d/%m/%Y')) if c['expires_on'] else 'Không giới hạn'}</td>"
        f"<td>{c['uses']} / {c['max_uses'] if c['max_uses'] is not None else '∞'}</td><td>{code_state(c)}</td>"
        f"<td>{_btn(csrf, 'toggle_code', 'Tắt' if c['active'] else 'Bật', 'small ghost', code=c['code'])} "
        f"{_btn(csrf, 'delete_code', 'Xoá', 'small danger', code=c['code'])}</td></tr>" for c in codes)
    ctable = (f"<table><tr><th>Mã</th><th>Hết hạn sau ngày</th><th>Đã dùng</th><th>Trạng thái</th><th></th></tr>{crow}</table>"
              if codes else '<p class="muted">Chưa có mã lớp nào.</p>')
    suggested = "DPF-" + secrets.token_hex(3).upper()

    def user_actions(u):
        e = u["email"]
        if _is_admin(e):
            return '<span class="muted">Quản trị viên</span>'
        if u["status"] == "approved":
            return _btn(csrf, "block", "Khoá", "small danger", email=e)
        return (_btn(csrf, "approve", "Duyệt", "small", email=e) + " " +
                _btn(csrf, "delete_user", "Xoá", "small ghost", email=e))

    urow = "".join(
        f"<tr data-q='{_e((u['email'] + ' ' + (u['name'] or '')).lower())}'>"
        f"<td><b>{_e(u['email'])}</b><br><span class='muted'>{_e(u['name'])}</span></td>"
        f"<td><span class='pill {u['status']}'>{STATUS_VI.get(u['status'], u['status'])}</span></td>"
        f"<td>{_e(u['source'])}<br><span class='muted'>{_e(u['decided_by'])}</span></td>"
        f"<td>{_fmt(u['updated_at'])}</td><td>{_fmt(u['last_login'])}</td><td>{user_actions(u)}</td></tr>"
        for u in others)
    utable = (f"<input id='q' placeholder='Tìm email hoặc tên…' style='max-width:320px;margin-bottom:8px' "
              f"oninput=\"for(const r of document.querySelectorAll('tr[data-q]'))r.style.display="
              f"r.dataset.q.includes(this.value.toLowerCase())?'':'none'\">"
              f"<table><tr><th>Email</th><th>Trạng thái</th><th>Cách duyệt</th><th>Cập nhật</th>"
              f"<th>Đăng nhập gần nhất</th><th></th></tr>{urow}</table>"
              if others else '<p class="muted">Chưa có ai.</p>')

    rules = (f"<p class='muted'>Quản trị viên (ADMIN_EMAILS): {_e(', '.join(sorted(ADMIN_EMAILS)) or '—')}<br>"
             f"Luôn được vào (ALLOWED_EMAILS): {_e(', '.join(sorted(ALLOWED_EMAILS)) or '—')}<br>"
             f"Tên miền tự duyệt (ALLOWED_DOMAINS): {_e(', '.join(sorted(ALLOWED_DOMAINS)) or '—')}<br>"
             f"Các quy tắc này sửa trong Railway → Variables.</p>")

    body = f"""
<div class="top"><h1>Quản trị truy cập · ERX Demand Planning</h1>
<span class="muted">{_e(admin_email)} · <a href="/">Về website</a> · <a href="{ADMIN_PATH}/export.csv">Tải CSV</a> ·
<a href="/api/auth/logout">Đăng xuất</a></span></div>
{banner}{flash}
<h2>Chờ duyệt ({len(pending)})</h2>{ptable}

<h2>Mã lớp (tự duyệt)</h2>
<p class="muted">Người chưa được duyệt nhập đúng mã sẽ vào học ngay. Bỏ trống ngày hết hạn hoặc số lượt nếu không giới hạn.</p>
{ctable}
<form method="post" action="{ADMIN_PATH}/action" style="margin-top:12px">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="action" value="add_code">
<div class="grid">
<div><label>Mã (chữ, số, - _)</label><input name="code" value="{suggested}" required maxlength="40"></div>
<div><label>Ghi chú</label><input name="label" placeholder="Ví dụ: Lớp DPF K1" maxlength="80"></div>
<div><label>Hết hạn sau ngày</label><input type="date" name="expires_on"></div>
<div><label>Số lượt tối đa</label><input type="number" name="max_uses" min="1" placeholder="Không giới hạn"></div>
<div><button type="submit">Tạo mã</button></div></div></form>

<h2>Thêm email được duyệt sẵn</h2>
<form method="post" action="{ADMIN_PATH}/action">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="action" value="add_emails">
<textarea name="emails" rows="3" placeholder="Mỗi dòng một email, hoặc cách nhau bằng dấu phẩy"></textarea>
<p style="margin-top:8px"><button type="submit">Duyệt các email này</button></p></form>

<h2>Người dùng ({len(others)})</h2>{utable}

<h2>Quy tắc cố định</h2>{rules}
<p class="muted">Dữ liệu lưu tại {_e(DB_PATH)}</p>"""
    return _html("Quản trị", body, wide=True)


@app.post("/api/auth/admin/action")
async def admin_action(request: Request):
    admin_email, deny = _admin_guard(request)
    if deny:
        return deny
    f = await _form(request)
    if not _csrf_ok(admin_email, f.get("csrf")):
        return RedirectResponse(f"{ADMIN_PATH}?err=" + urllib.parse.quote("Phiên hết hạn, thử lại."), status_code=303)

    act = f.get("action", "")
    email = (f.get("email") or "").strip().lower()
    code = (f.get("code") or "").strip().upper()
    msg, err = "", ""

    if act in ("approve", "reject", "block") and EMAIL_RE.match(email):
        status = {"approve": "approved", "reject": "rejected", "block": "blocked"}[act]
        _set_status(email, status, source="quản trị viên" if act == "approve" else None, decided_by=admin_email)
        msg = f"{STATUS_VI[status]}: {email}"
    elif act == "approve_all":
        rows = _q("SELECT email FROM users WHERE status='pending'")
        for r in rows:
            _set_status(r["email"], "approved", source="quản trị viên", decided_by=admin_email)
        msg = f"Đã duyệt {len(rows)} người."
    elif act == "delete_user" and email:
        _q("DELETE FROM users WHERE email=?", (email,))
        msg = f"Đã xoá {email} khỏi danh sách."
    elif act == "add_emails":
        raw = re.split(r"[\s,;]+", f.get("emails", ""))
        good = sorted({e.strip().lower() for e in raw if EMAIL_RE.match(e.strip())})
        bad = [e for e in raw if e.strip() and not EMAIL_RE.match(e.strip())]
        for e in good:
            _set_status(e, "approved", source="quản trị viên thêm sẵn", decided_by=admin_email)
        msg = f"Đã duyệt {len(good)} email." if good else ""
        err = f"Bỏ qua (không phải email): {', '.join(bad[:10])}" if bad else ""
    elif act == "add_code":
        if not CODE_RE.match(code):
            err = "Mã phải dài 3–40 ký tự, chỉ gồm chữ không dấu, số, - và _."
        elif _q("SELECT code FROM codes WHERE code=?", (code,), one=True):
            err = f"Mã {code} đã tồn tại."
        else:
            exp = (f.get("expires_on") or "").strip()
            if exp and not re.match(r"^\d{4}-\d{2}-\d{2}$", exp):
                exp = ""
            mu = (f.get("max_uses") or "").strip()
            max_uses = int(mu) if mu.isdigit() and int(mu) > 0 else None
            _q("INSERT INTO codes (code, label, expires_on, max_uses, uses, active, created_by, created_at) "
               "VALUES (?,?,?,?,0,1,?,?)", (code, (f.get("label") or "")[:80], exp, max_uses, admin_email, _now()))
            msg = f"Đã tạo mã {code}."
    elif act == "toggle_code" and code:
        _q("UPDATE codes SET active = 1 - active WHERE code=?", (code,))
        msg = f"Đã đổi trạng thái mã {code}."
    elif act == "delete_code" and code:
        _q("DELETE FROM codes WHERE code=?", (code,))
        msg = f"Đã xoá mã {code}."
    else:
        err = "Thao tác không hợp lệ."

    if msg:
        print(f"[auth] ADMIN {admin_email}: {msg}", flush=True)
    qs = urllib.parse.urlencode({k: v for k, v in (("msg", msg), ("err", err)) if v})
    return RedirectResponse(f"{ADMIN_PATH}?{qs}" if qs else ADMIN_PATH, status_code=303)


@app.get("/api/auth/admin/export.csv")
def admin_export(request: Request):
    admin_email, deny = _admin_guard(request)
    if deny:
        return deny
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["email", "name", "status", "source", "decided_by", "note", "created", "updated", "last_login"])
    for u in _q("SELECT * FROM users ORDER BY email"):
        w.writerow([u["email"], u["name"], u["status"], u["source"], u["decided_by"], u["note"],
                    _fmt(u["created_at"]), _fmt(u["updated_at"]), _fmt(u["last_login"])])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=erx_users.csv",
                             "Cache-Control": "no-store"})


# ======================================================================
# Đăng xuất, thông tin
# ======================================================================

@app.get("/api/auth/logout")
def logout(switch: str = ""):
    if switch:
        resp = RedirectResponse(LOGIN_PATH, status_code=302)
    else:
        resp = _page("Đã đăng xuất", "Bạn đã đăng xuất khỏi website ERX.", LOGIN_PATH, "Đăng nhập lại")
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


@app.get("/api/auth/me")
def me(request: Request):
    session = _session(request)
    if not session:
        return JSONResponse({"logged_in": False}, status_code=401)
    ok, status = _access(session["email"])
    return {"logged_in": True, "email": session["email"], "name": session.get("name", ""),
            "access": ok, "status": status, "admin": _is_admin(session["email"])}
