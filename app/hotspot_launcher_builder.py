"""
Builds a self-contained, zero-dependency Windows `.bat` launcher (`SmartClass_Hotspot.bat`)
that a non-technical Lecturer can download directly from the Render portal and double-click.

Key properties:
- Requires NO GitHub repo clone and NO `pip install` (pure Python 3 standard library only!).
- Automatically pre-configured with the live Cloud Portal URL and shared HMAC-SHA256 secret.
- Strictly enforces Mobile Hotspot subnets (192.168.137.0/24, 172.20.10.0/24, 192.168.43.0/24)
  and rejects Campus/Home Wi-Fi (10.x.x.x, 192.168.1.x) with HTTP 403.
- Exposes loopback-only `/status` and `/shutdown` with Private Network Access CORS headers
  so the Render browser tab automatically unlocks "פתיחת רישום נוכחות" and shuts it down cleanly.
"""

from __future__ import annotations

import base64
import json


STANDALONE_GATEWAY_PY = r'''# -*- coding: utf-8 -*-
"""SmartClass Standalone Local Hotspot Verifier (Pure Python Stdlib - No pip install required)."""
import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

CLOUD_URL = __CLOUD_URL__
GATEWAY_SECRET = __GATEWAY_SECRET__
GATEWAY_PORT = __GATEWAY_PORT__
TICKET_TTL_SECONDS = 300

STRICT_HOTSPOT_SUBNETS = [
    ipaddress.IPv4Network("192.168.137.0/24"),  # Windows Mobile Hotspot
    ipaddress.IPv4Network("172.20.10.0/24"),    # iOS / macOS Hotspot
    ipaddress.IPv4Network("192.168.43.0/24"),   # Android Hotspot
    ipaddress.IPv4Network("192.168.42.0/24"),   # Android Tethering
]


def normalize_ip(raw_ip: str) -> str:
    if not raw_ip:
        return ""
    cleaned = raw_ip.split(",")[0].strip()
    if cleaned.startswith("::ffff:"):
        cleaned = cleaned.replace("::ffff:", "", 1)
    return cleaned


def is_loopback(ip: str) -> bool:
    return normalize_ip(ip) in ("127.0.0.1", "::1", "localhost")


def is_strict_hotspot_ip(ip: str) -> bool:
    cleaned = normalize_ip(ip)
    try:
        addr = ipaddress.IPv4Address(cleaned)
    except ValueError:
        return False
    return any(addr in net for net in STRICT_HOTSPOT_SUBNETS)


def detect_hotspot_ip() -> tuple[str, bool]:
    hotspot_ip = "192.168.137.1"
    active = False
    try:
        hostname = socket.gethostname()
        _, _, ips = socket.gethostbyname_ex(hostname)
        for ip in ips:
            if is_strict_hotspot_ip(ip):
                hotspot_ip = ip
                active = True
                break
    except Exception:
        pass
    return hotspot_ip, active


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def issue_ticket(session_id: str, session_token: str, client_ip: str) -> str:
    payload = {
        "sid": session_id.strip(),
        "tok": session_token.strip().upper(),
        "ip": client_ip.strip(),
        "nonce": secrets.token_hex(12),
        "exp": int(time.time() + TICKET_TTL_SECONDS),
    }
    payload_b64 = b64url(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(GATEWAY_SECRET.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{b64url(sig)}"


def is_allowed_target(target_url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(target_url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    host = (parsed.hostname or "").lower()
    cfg_host = (urllib.parse.urlparse(CLOUD_URL).hostname or "").lower()
    if cfg_host and host == cfg_host:
        return True
    if parsed.scheme == "https" and (host.endswith(".onrender.com") or host.endswith(".railway.app") or host.endswith(".fly.dev")):
        return True
    if host in ("127.0.0.1", "localhost"):
        return True
    return False


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class GatewayHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        pass

    def _cors_headers(self) -> None:
        origin = self.headers.get("Origin", "").strip()
        self.send_header("Access-Control-Allow-Origin", origin if origin else "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store")

    def _send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        client_ip = normalize_ip(self.client_address[0])

        if parsed.path == "/status":
            if not is_loopback(client_ip):
                self._send_json({"ok": False, "error": "Forbidden"}, status=403)
                return
            hotspot_ip, active = detect_hotspot_ip()
            self._send_json({
                "ok": True,
                "gateway_online": True,
                "hotspot_ip": hotspot_ip,
                "hotspot_active": active,
                "port": GATEWAY_PORT,
                "gateway_verify_url": f"http://{hotspot_ip}:{GATEWAY_PORT}/verify",
                "cloud_url": CLOUD_URL,
            })
            return

        if parsed.path == "/verify":
            if not is_strict_hotspot_ip(client_ip):
                html = f"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>גישה נחסמה — נדרש Hotspot המרצה</title>
<style>
  body {{ font-family: system-ui, sans-serif; background: #F6F8FB; color: #11233C; margin: 0; padding: 24px; }}
  .card {{ max-width: 480px; margin: 32px auto; background: #fff; border: 1px solid #d7e0ec; border-top: 4px solid #c62828; border-radius: 12px; padding: 24px; }}
  h1 {{ font-size: 21px; margin: 0 0 12px; color: #b71c1c; }}
  p {{ line-height: 1.6; font-size: 16px; margin: 0 0 12px; }}
  code {{ background: #f1f5f9; padding: 2px 6px; border-radius: 4px; direction: ltr; display: inline-block; }}
</style></head><body><div class="card">
  <h1>דיווח נוכחות חסום — אינך מחובר ל־Hotspot של המרצה</h1>
  <p>זוהתה התחברות מכתובת <code>{client_ip}</code> (Wi‑Fi אוניברסיטאי או רשת חיצונית), ולא מרשת ה־Hotspot של המרצה.</p>
  <p>התחבר ל־<strong>Hotspot של המרצה בכיתה</strong> וסרוק שוב את ה־QR מהמסך.</p>
</div></body></html>""".encode("utf-8")
                self.send_response(403)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            qs = urllib.parse.parse_qs(parsed.query)
            sid = (qs.get("session", [""])[0] or "").strip()
            tok = (qs.get("token", [""])[0] or "").strip()
            req_target = (qs.get("target", [""])[0] or "").strip().rstrip("/")
            if not sid or not tok:
                self._send_json({"ok": False, "error": "Missing session or token"}, status=400)
                return

            target_base = req_target if (req_target and is_allowed_target(req_target)) else CLOUD_URL.rstrip("/")
            ticket = issue_ticket(sid, tok, client_ip)
            redir_qs = urllib.parse.urlencode({"session": sid, "token": tok, "hotspot_ticket": ticket})
            final_url = f"{target_base}/?{redir_qs}"
            health_url = f"{target_base}/healthz"

            # Return an instant (<5ms) offline-capable verified page!
            # Works BOTH when the Hotspot has internet (auto-redirects in <1s)
            # AND when campus Wi-Fi causes "Connected without internet" (student disconnects from Hotspot & taps Continue!)
            page_html = f"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>חיבור ל-Hotspot אומת בהצלחה</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: system-ui, -apple-system, sans-serif; background: #F6F8FB; color: #11233C; margin: 0; padding: 20px; }}
  .card {{ max-width: 460px; margin: 20px auto; background: #fff; border: 1px solid #d7e0ec; border-top: 5px solid #15803d; border-radius: 14px; padding: 24px 20px; box-shadow: 0 8px 24px rgba(17,35,60,0.08); }}
  .badge {{ display: inline-block; background: #dcfce7; color: #166534; font-weight: 700; font-size: 13.5px; padding: 5px 12px; border-radius: 999px; margin-bottom: 12px; }}
  h1 {{ font-size: 22px; margin: 0 0 10px; color: #11233C; }}
  p {{ font-size: 15.5px; line-height: 1.6; margin: 0 0 14px; color: #334155; }}
  .cta {{ display: block; width: 100%; text-align: center; background: #1E4FAB; color: #fff; text-decoration: none; font-weight: 700; font-size: 17px; padding: 14px 18px; border-radius: 10px; margin: 16px 0 12px; }}
  .cta:active {{ background: #163b82; }}
  .hint {{ background: #fff8e1; border-right: 4px solid #d97706; border-radius: 8px; padding: 12px 14px; font-size: 14.5px; line-height: 1.55; color: #11233C; }}
  .status {{ font-size: 13.5px; color: #475569; text-align: center; margin-top: 10px; }}
  code {{ background: #f1f5f9; padding: 2px 6px; border-radius: 4px; direction: ltr; display: inline-block; }}
</style></head><body>
  <div class="card">
    <span class="badge">✓ חיבור ל־Hotspot המרצה אומת ({client_ip})</span>
    <h1>אומתת בהצלחה בכיתה!</h1>
    <p>אישור הנוכחות החד־פעמי שלך הונפק ונשמר בדף זה (תקף ל־5 דקות).</p>
    <a id="continueBtn" class="cta" href="{final_url}">המשך לפורטל ולבחירת מושב</a>
    <div class="hint">
      <strong>הטלפון מציג "מחובר ללא אינטרנט"?</strong><br/>
      1. <strong>התנתק עכשיו מה־Hotspot</strong> (כבה Wi‑Fi או חזור ל־Wi‑Fi רגיל / סלולר) — זה גם מפנה מקום לסטודנט הבא.<br/>
      2. לחץ על הכפתור הכחול <strong>"המשך לפורטל ולבחירת מושב"</strong> למעלה!
    </div>
    <div id="autoStatus" class="status">בודק אם יש אינטרנט ישיר דרך ה־Hotspot...</div>
  </div>
  <script>
    (function() {{
      var target = {json.dumps(final_url)};
      var statusEl = document.getElementById("autoStatus");
      var done = false;
      var ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
      var timer = setTimeout(function() {{
        if (done) return;
        done = true;
        if (ctrl) ctrl.abort();
        statusEl.textContent = "אין אינטרנט ישיר ב-Hotspot — התנתק ממנו עכשיו (חזור לסלולר/Wi-Fi) ולחץ על הכפתור הכחול למעלה.";
      }}, 2200);
      fetch({json.dumps(health_url)}, {{ mode: "no-cors", cache: "no-store", signal: ctrl ? ctrl.signal : undefined }})
        .then(function() {{
          if (done) return;
          done = true;
          clearTimeout(timer);
          statusEl.textContent = "יש אינטרנט — מעביר אותך אוטומטית לפורטל...";
          window.location.href = target;
        }})
        .catch(function() {{
          if (done) return;
          done = true;
          clearTimeout(timer);
          statusEl.textContent = "אין אינטרנט ישיר ב-Hotspot — התנתק ממנו עכשיו (חזור לסלולר/Wi-Fi) ולחץ על הכפתור הכחול למעלה.";
        }});
    }})();
  </script>
</body></html>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(page_html)))
            self.end_headers()
            self.wfile.write(page_html)
            return

        self._send_json({"ok": False, "error": "Not found"}, status=404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        client_ip = normalize_ip(self.client_address[0])
        if parsed.path == "/shutdown":
            if not is_loopback(client_ip):
                self._send_json({"ok": False, "error": "Forbidden"}, status=403)
                return
            self._send_json({"ok": True, "message": "רכיב אימות ה-Hotspot נסגר בהצלחה."})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        self._send_json({"ok": False, "error": "Not found"}, status=404)


def main() -> None:
    hotspot_ip, active = detect_hotspot_ip()
    server = ThreadingHTTPServer(("0.0.0.0", GATEWAY_PORT), GatewayHandler)
    print("======================================================================")
    print("  SmartClass - Classroom Hotspot Activator is RUNNING!")
    print(f"  * Hotspot Address : http://{hotspot_ip}:{GATEWAY_PORT} ({'ACTIVE' if active else 'Turn ON Windows Mobile Hotspot'})")
    print(f"  * Course Portal   : {CLOUD_URL}")
    print("  * Keep this window open during attendance.")
    print("  * Click 'Close & Stop' in your browser when done.")
    print("======================================================================", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print("Stopped cleanly.", flush=True)


if __name__ == "__main__":
    main()
'''


def build_standalone_gateway_python(cloud_url: str, secret: str, port: int = 8765) -> str:
    """Render the self-contained stdlib-only Python gateway script with pre-configured URL & HMAC secret."""
    clean_url = (cloud_url or "https://ariel-smartclass.onrender.com").strip().rstrip("/")
    return (
        STANDALONE_GATEWAY_PY
        .replace("__CLOUD_URL__", json.dumps(clean_url))
        .replace("__GATEWAY_SECRET__", json.dumps(secret))
        .replace("__GATEWAY_PORT__", str(int(port)))
    )


def build_windows_launcher_bat(cloud_url: str, secret: str, port: int = 8765) -> bytes:
    """
    Build a 1-double-click Windows `.bat` file that extracts the embedded pure-Python gateway
    to `%TEMP%\\smartclass_hotspot_verifier.py` and launches it automatically — zero repo needed!
    """
    py_source = build_standalone_gateway_python(cloud_url=cloud_url, secret=secret, port=port)
    py_b64 = base64.b64encode(py_source.encode("utf-8")).decode("ascii")
    clean_url = (cloud_url or "https://ariel-smartclass.onrender.com").strip().rstrip("/")

    # Split base64 into clean 76-char lines for safe Windows batch decoding via certutil / PowerShell
    lines = [py_b64[i:i + 76] for i in range(0, len(py_b64), 76)]
    b64_echo_block = "\r\n".join(f"  echo {line}" for line in lines)

    bat = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "title SmartClass - Classroom Hotspot Activator\r\n"
        "echo ======================================================================\r\n"
        "echo   SmartClass - Classroom Hotspot Activator (Lecturer)\r\n"
        "echo ======================================================================\r\n"
        "echo.\r\n"
        "where python >nul 2>nul\r\n"
        "if errorlevel 1 (\r\n"
        "  where py >nul 2>nul\r\n"
        "  if errorlevel 1 (\r\n"
        "    echo [!] Python 3 was not found on this computer.\r\n"
        "    echo     Opening Python download page - install once and run this file again.\r\n"
        "    start \"\" \"https://www.python.org/downloads/windows/\"\r\n"
        "    pause\r\n"
        "    exit /b 1\r\n"
        "  )\r\n"
        "  set PYCMD=py -3\r\n"
        ") else (\r\n"
        "  set PYCMD=python\r\n"
        ")\r\n"
        "\r\n"
        "set \"B64FILE=%TEMP%\\smartclass_hotspot_verifier.b64\"\r\n"
        "set \"PYFILE=%TEMP%\\smartclass_hotspot_verifier.py\"\r\n"
        "(\r\n"
        f"{b64_echo_block}\r\n"
        ") > \"%B64FILE%\"\r\n"
        "powershell -NoProfile -Command \"[IO.File]::WriteAllBytes('%PYFILE%', [Convert]::FromBase64String((Get-Content -Raw '%B64FILE%')))\" >nul 2>nul\r\n"
        "if not exist \"%PYFILE%\" (\r\n"
        "  certutil -f -decode \"%B64FILE%\" \"%PYFILE%\" >nul 2>nul\r\n"
        ")\r\n"
        "del /q \"%B64FILE%\" >nul 2>nul\r\n"
        "\r\n"
        f"echo Opening Course Portal: {clean_url}\r\n"
        "echo Make sure Windows Mobile Hotspot is turned ON!\r\n"
        "echo.\r\n"
        "%PYCMD% \"%PYFILE%\"\r\n"
    )
    return bat.encode("utf-8")
