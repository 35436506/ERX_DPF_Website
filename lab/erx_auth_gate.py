"""
ERX — Cổng đăng nhập Google cho demand.erx.vn
=============================================

Chạy nội bộ ở cổng 8100 (do deploy/start.sh khởi động). Caddy hỏi cổng này
trước MỌI yêu cầu (forward_auth). Người chưa đăng nhập, hoặc email không có
trong danh sách được phép, sẽ không vào được website, Lab hay API.

Đường dẫn:
  /api/auth/google/login     → chuyển sang trang đăng nhập Google
  /api/auth/google/callback  → Google gửi người dùng quay lại đây (khai báo trong Google Cloud)
  /api/auth/logout           → đăng xuất
  /api/auth/me               → xem đang đăng nhập bằng email nào
  /auth/check                → chỉ Caddy gọi nội bộ, không mở ra ngoài

Biến môi trường (đặt trong Railway → Variables):
  GOOGLE_CLIENT_ID       bắt buộc
  GOOGLE_CLIENT_SECRET   bắt buộc
  GOOGLE_REDIRECT_URI    bắt buộc, ví dụ https://demand.erx.vn/api/auth/google/callback
  SESSION_SECRET         bắt buộc, chuỗi ngẫu nhiên ≥ 32 ký tự
  ALLOWED_EMAILS         email được vào, cách nhau bằng dấu phẩy
  ALLOWED_DOMAINS        (tuỳ chọn) cho cả tên miền email vào, ví dụ erx.vn
  SESSION_HOURS          (tuỳ chọn) số giờ giữ đăng nhập, mặc định 12
  PUBLIC_PATHS           (tuỳ chọn) đường dẫn không cần đăng nhập, ví dụ /api/v1/
  AUTH_DISABLED          (tuỳ chọn) đặt "true" để tạm tắt đăng nhập khi khẩn cấp

Không cần cài thêm thư viện: chỉ dùng FastAPI + uvicorn (đã có trong lab/requirements.txt).
"""

import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response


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
SESSION_HOURS = float(_env("SESSION_HOURS", "12") or 12)
PUBLIC_PATHS = ["/healthz"] + [p for p in _env("PUBLIC_PATHS").split(",") if p.strip()]
PUBLIC_PATHS = [p.strip() for p in PUBLIC_PATHS]
AUTH_DISABLED = _env("AUTH_DISABLED").lower() in ("1", "true", "yes", "on")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = _env("GOOGLE_TOKEN_URL", "https://oauth2.googleapis.com/token")
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")

SESSION_COOKIE = "erx_session"
STATE_COOKIE = "erx_oauth_state"
SECURE_COOKIE = REDIRECT_URI.startswith("https://")
LOGIN_PATH = "/api/auth/google/login"

if len(SESSION_SECRET) < 32:
    print("[auth] CẢNH BÁO: SESSION_SECRET thiếu hoặc ngắn hơn 32 ký tự — dùng khoá tạm; "
          "mọi người sẽ phải đăng nhập lại mỗi lần website khởi động lại.", flush=True)
    SESSION_SECRET = secrets.token_urlsafe(48)
if not (CLIENT_ID and CLIENT_SECRET and REDIRECT_URI):
    print("[auth] CẢNH BÁO: thiếu GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / GOOGLE_REDIRECT_URI.", flush=True)
if not (ALLOWED_EMAILS or ALLOWED_DOMAINS):
    print("[auth] CẢNH BÁO: chưa đặt ALLOWED_EMAILS hoặc ALLOWED_DOMAINS — không ai vào được.", flush=True)
if AUTH_DISABLED:
    print("[auth] CẢNH BÁO: AUTH_DISABLED=true — website đang MỞ cho mọi người.", flush=True)
print(f"[auth] Sẵn sàng. {len(ALLOWED_EMAILS)} email, {len(ALLOWED_DOMAINS)} tên miền được phép.", flush=True)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


# ---------- Ký và kiểm tra cookie (HMAC-SHA256, không cần thư viện ngoài) ----------

def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(data: dict, ttl_seconds: int) -> str:
    data = dict(data, exp=int(time.time()) + int(ttl_seconds))
    body = _b64e(json.dumps(data, separators=(",", ":")).encode())
    sig = _b64e(hmac.new(SESSION_SECRET.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def _verify(token):
    try:
        body, sig = (token or "").split(".", 1)
        good = _b64e(hmac.new(SESSION_SECRET.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(_b64d(body))
        return data if data.get("exp", 0) > time.time() else None
    except Exception:
        return None


# ---------- Quy tắc ----------

def _is_allowed(email: str) -> bool:
    email = (email or "").lower()
    return email in ALLOWED_EMAILS or email.rsplit("@", 1)[-1] in ALLOWED_DOMAINS


def _is_public(path: str) -> bool:
    for p in PUBLIC_PATHS:
        if p.endswith("/") or p.endswith("*"):
            if path.startswith(p.rstrip("*")):
                return True
        elif path == p:
            return True
    return False


def _safe_next(target) -> str:
    """Chỉ cho quay về đường dẫn trong chính website (chặn chuyển hướng sang trang lạ)."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    if target.startswith("/api/auth/"):
        return "/"
    return target


def _page(title: str, message: str, link_href: str = "", link_text: str = "", status: int = 200):
    link = (f'<p><a class="btn" href="{html.escape(link_href)}">{html.escape(link_text)}</a></p>'
            if link_href else "")
    doc = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)} · ERX</title>
<style>
body{{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#f4f7f5;color:#1d2b24;
display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0;padding:16px}}
.card{{background:#fff;border-radius:14px;box-shadow:0 4px 24px rgba(0,0,0,.08);padding:32px 28px;max-width:440px;width:100%}}
h1{{font-size:1.25rem;margin:0 0 12px}} p{{line-height:1.55;margin:0 0 14px}}
.btn{{display:inline-block;background:#0b7a4b;color:#fff;text-decoration:none;padding:10px 18px;border-radius:8px}}
.muted{{color:#5d6b64;font-size:.9rem}}
</style></head><body><div class="card"><h1>{html.escape(title)}</h1><p>{message}</p>{link}
<p class="muted">ERX · Demand Planning &amp; Forecasting</p></div></body></html>"""
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-store"})


def _login_url(next_path: str) -> str:
    return f"{LOGIN_PATH}?next={urllib.parse.quote(next_path, safe='')}"


# ---------- Caddy hỏi trước mỗi yêu cầu ----------

@app.get("/auth/check")
def check(request: Request):
    uri = request.headers.get("x-forwarded-uri", "/")
    method = request.headers.get("x-forwarded-method", "GET").upper()
    path = urllib.parse.urlsplit(uri).path or "/"

    if AUTH_DISABLED or _is_public(path):
        return Response(status_code=200)

    session = _verify(request.cookies.get(SESSION_COOKIE))
    if session and _is_allowed(session.get("email", "")):
        # Kiểm tra lại danh sách mỗi lần: xoá email khỏi ALLOWED_EMAILS là người đó bị chặn ngay.
        return Response(status_code=200, headers={"X-Auth-User-Email": session["email"]})

    if method in ("GET", "HEAD"):
        return RedirectResponse(_login_url(_safe_next(uri)), status_code=302,
                                headers={"Cache-Control": "no-store"})
    return JSONResponse({"error": "login_required", "login": LOGIN_PATH}, status_code=401)


# ---------- Đăng nhập Google ----------

@app.get("/api/auth/google/login")
def login(next: str = "/"):
    if not (CLIENT_ID and CLIENT_SECRET and REDIRECT_URI):
        return _page("Chưa cấu hình đăng nhập",
                     "Quản trị viên chưa đặt đủ biến GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET và "
                     "GOOGLE_REDIRECT_URI trong Railway.", status=500)
    state = secrets.token_urlsafe(24)
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
        "access_type": "online",
    }
    resp = RedirectResponse(f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}", status_code=302)
    resp.set_cookie(STATE_COOKIE, _sign({"s": state, "n": _safe_next(next)}, 600), max_age=600,
                    path="/api/auth", httponly=True, secure=SECURE_COOKIE, samesite="lax")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/auth/google/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    retry = (LOGIN_PATH, "Đăng nhập lại")
    if error:
        return _page("Chưa đăng nhập được", f"Google trả về: {html.escape(error)}.", *retry, status=400)

    saved = _verify(request.cookies.get(STATE_COOKIE))
    if not saved or not code or not hmac.compare_digest(str(saved.get("s", "")), state):
        return _page("Phiên đăng nhập đã hết hạn",
                     "Vui lòng bấm đăng nhập lại (mỗi lần đăng nhập cần hoàn tất trong 10 phút).",
                     *retry, status=400)

    # Đổi mã (code) lấy thông tin người dùng, gọi thẳng tới Google qua HTTPS bằng client secret.
    form = urllib.parse.urlencode({
        "code": code,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code",
    }).encode()
    try:
        req = urllib.request.Request(GOOGLE_TOKEN_URL, data=form, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=15) as r:
            tokens = json.loads(r.read())
        claims = json.loads(_b64d(tokens["id_token"].split(".")[1]))
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        print(f"[auth] Lỗi đổi mã với Google: {e.code} {detail}", flush=True)
        return _page("Chưa đăng nhập được",
                     "Google từ chối yêu cầu. Thường do GOOGLE_CLIENT_SECRET hoặc GOOGLE_REDIRECT_URI "
                     "trong Railway chưa khớp với Google Cloud.", *retry, status=502)
    except Exception as e:
        print(f"[auth] Lỗi đổi mã với Google: {e!r}", flush=True)
        return _page("Chưa đăng nhập được", "Không kết nối được tới Google. Vui lòng thử lại.",
                     *retry, status=502)

    email = str(claims.get("email", "")).lower()
    valid = (claims.get("aud") == CLIENT_ID
             and claims.get("iss") in GOOGLE_ISSUERS
             and float(claims.get("exp", 0)) > time.time()
             and claims.get("email_verified") in (True, "true")
             and email)
    if not valid:
        print(f"[auth] Thông tin đăng nhập không hợp lệ: aud={claims.get('aud')} email={email}", flush=True)
        return _page("Chưa đăng nhập được", "Thông tin đăng nhập từ Google không hợp lệ.", *retry, status=400)

    if not _is_allowed(email):
        print(f"[auth] TỪ CHỐI: {email}", flush=True)
        resp = _page("Tài khoản chưa được cấp quyền",
                     f"Tài khoản <b>{html.escape(email)}</b> chưa có quyền vào website này. "
                     "Hãy liên hệ ERX để được cấp quyền, hoặc đăng nhập bằng tài khoản khác.",
                     LOGIN_PATH, "Dùng tài khoản khác", status=403)
        resp.delete_cookie(STATE_COOKIE, path="/api/auth")
        return resp

    print(f"[auth] Đăng nhập: {email}", flush=True)
    resp = RedirectResponse(_safe_next(saved.get("n")), status_code=302)
    resp.set_cookie(SESSION_COOKIE,
                    _sign({"email": email, "name": claims.get("name", "")}, int(SESSION_HOURS * 3600)),
                    max_age=int(SESSION_HOURS * 3600), path="/", httponly=True,
                    secure=SECURE_COOKIE, samesite="lax")
    resp.delete_cookie(STATE_COOKIE, path="/api/auth")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/auth/logout")
def logout():
    resp = _page("Đã đăng xuất", "Chị/anh đã đăng xuất khỏi website ERX.", LOGIN_PATH, "Đăng nhập lại")
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


@app.get("/api/auth/me")
def me(request: Request):
    session = _verify(request.cookies.get(SESSION_COOKIE))
    if not session or not _is_allowed(session.get("email", "")):
        return JSONResponse({"logged_in": False}, status_code=401)
    return {"logged_in": True, "email": session["email"], "name": session.get("name", "")}
