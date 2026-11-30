"""
Local Hotspot Attendance Gateway (Option 3 — Lightweight Classroom Verifier).

Runs ONLY on the Lecturer's laptop during class (double-click `start_hotspot_gateway.bat`)
while the main portal & database stay online 24/7 on Render (Cloud).

What it does:
1. Listens locally on port 8765 (`0.0.0.0:8765`).
2. `GET /verify?session=...&token=...&target=...`:
   - Strictly checks that the connecting phone has a Mobile Hotspot IP
     (`192.168.137.x` Windows, `172.20.10.x` iOS/macOS, `192.168.43.x` Android).
   - Rejects campus/home Wi-Fi (`10.x.x.x`, `192.168.1.x`) with HTTP 403!
   - Issues a single-use HMAC-SHA256 signed `hotspot_ticket` (120s TTL) and
     302-redirects the phone directly to the 24/7 Cloud Portal (`https://...onrender.com`).
3. `GET /status` (loopback 127.0.0.1 only): lets the Lecturer's Render browser tab detect
   automatically that the local gateway is online and build the Projector QR automatically.
4. `POST /shutdown` (loopback 127.0.0.1 only): lets the Lecturer cleanly shut down the
   gateway in 1 click from the Render UI after attendance finishes, while Render stays online 24/7!
"""

from __future__ import annotations

import json
import os
import urllib.parse
from typing import Any, Callable, Dict, Optional

import tornado.ioloop
import tornado.web

from app.hotspot_ticket import HotspotTicketManager, resolve_gateway_secret
from app.network_guard import NetworkGuard


DEFAULT_GATEWAY_PORT = 8765
DEFAULT_CLOUD_URL = "https://ariel-smartclass.onrender.com"


def _is_loopback(ip: str) -> bool:
    cleaned = NetworkGuard.normalize_ip(ip)
    return cleaned in ("127.0.0.1", "::1", "localhost")


def _is_allowed_redirect_target(target_url: str, configured_cloud_url: str) -> bool:
    """Prevent open redirects: allow only the configured cloud URL, *.onrender.com, or loopback test URLs."""
    try:
        parsed = urllib.parse.urlparse(target_url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    host = (parsed.hostname or "").lower()
    cfg_host = (urllib.parse.urlparse(configured_cloud_url).hostname or "").lower()
    if cfg_host and host == cfg_host:
        return True
    if parsed.scheme == "https" and (host.endswith(".onrender.com") or host.endswith(".railway.app") or host.endswith(".fly.dev")):
        return True
    if host in ("127.0.0.1", "localhost"):
        return True
    return False


class _BaseGatewayHandler(tornado.web.RequestHandler):
    def initialize(
        self,
        network_guard: NetworkGuard,
        ticket_manager: HotspotTicketManager,
        cloud_url: str,
        port: int,
        allow_test_ip_headers: bool = False,
        on_shutdown: Optional[Callable[[], None]] = None,
    ) -> None:
        self.network_guard = network_guard
        self.ticket_manager = ticket_manager
        self.cloud_url = cloud_url.rstrip("/")
        self.port = int(port)
        self.allow_test_ip_headers = allow_test_ip_headers
        self.on_shutdown = on_shutdown

    def set_default_headers(self) -> None:
        # Allow the Lecturer's HTTPS Render page to call local 127.0.0.1:8765 /status & /shutdown
        origin = self.request.headers.get("Origin", "").strip()
        self.set_header("Access-Control-Allow-Origin", origin if origin else "*")
        self.set_header("Access-Control-Allow-Headers", "Content-Type")
        self.set_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.set_header("Access-Control-Allow-Private-Network", "true")
        self.set_header("Cache-Control", "no-store")

    def options(self, *args: Any, **kwargs: Any) -> None:
        self.set_status(204)
        self.finish()

    def get_client_ip(self) -> str:
        if self.allow_test_ip_headers:
            sim_ip = self.request.headers.get("X-Simulated-IP", "").strip()
            if sim_ip:
                return self.network_guard.normalize_ip(sim_ip)
        return self.network_guard.normalize_ip(self.request.remote_ip or "127.0.0.1")

    def write_json(self, data: Dict[str, Any], status: int = 200) -> None:
        self.set_status(status)
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.finish(json.dumps(data, ensure_ascii=False))


class GatewayStatusHandler(_BaseGatewayHandler):
    """GET /status — Loopback-only probe used by the Lecturer's Render tab to detect the local gateway."""

    def get(self) -> None:
        client_ip = self.get_client_ip()
        if not _is_loopback(client_ip):
            self.write_json({"ok": False, "error": "גישה לסטטוס השער מותרת ממחשב המרצה בלבד (403)."}, status=403)
            return

        ips = self.network_guard.detect_host_lan_ips()
        hotspot_ip = ips.get("hotspot_ip", "192.168.137.1")
        hotspot_active = ips.get("preferred_qr_ip", "") == hotspot_ip and self.network_guard.is_strict_hotspot_client(hotspot_ip)

        self.write_json({
            "ok": True,
            "gateway_online": True,
            "hotspot_ip": hotspot_ip,
            "hotspot_active": hotspot_active,
            "port": self.port,
            "gateway_verify_url": f"http://{hotspot_ip}:{self.port}/verify",
            "cloud_url": self.cloud_url,
        })


class GatewayVerifyHandler(_BaseGatewayHandler):
    """
    GET /verify?session=<sid>&token=<tok>&target=<optional_cloud_url>
    Strictly verifies that the student phone arrived over a real Mobile Hotspot subnet,
    issues a short-lived single-use HMAC ticket, and 302-redirects to the Cloud Portal.
    """

    def get(self) -> None:
        client_ip = self.get_client_ip()
        if not self.network_guard.is_strict_hotspot_client(client_ip, allow_loopback=False):
            self.set_status(403)
            self.set_header("Content-Type", "text/html; charset=utf-8")
            html = f"""<!DOCTYPE html>
<html lang="he" dir="rtl">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>גישה נחסמה — נדרש חיבור ל-Hotspot המרצה</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; background: #F6F8FB; color: #11233C; margin: 0; padding: 24px; }}
  .card {{ max-width: 480px; margin: 32px auto; background: #fff; border: 1px solid #d7e0ec; border-top: 4px solid #c62828; border-radius: 12px; padding: 24px; }}
  h1 {{ font-size: 21px; margin: 0 0 12px; color: #b71c1c; }}
  p {{ line-height: 1.6; font-size: 16px; margin: 0 0 12px; }}
  code {{ background: #f1f5f9; padding: 2px 6px; border-radius: 4px; direction: ltr; display: inline-block; }}
</style>
</head>
<body>
  <div class="card">
    <h1>דיווח נוכחות חסום — אינך מחובר ל־Hotspot של המרצה</h1>
    <p>זוהתה התחברות מכתובת רשת <code>{client_ip}</code> (למשל Wi‑Fi אוניברסיטאי או רשת ביתית), ולא מרשת ה־Hotspot של המרצה.</p>
    <p>התחבר ל־<strong>Hotspot של המרצה בכיתה</strong> וסרוק שוב את קוד ה־QR מהמסך.</p>
  </div>
</body>
</html>"""
            self.finish(html)
            return

        session_id = self.get_argument("session", default="").strip()
        session_token = self.get_argument("token", default="").strip()
        if not session_id or not session_token:
            self.write_json({"ok": False, "error": "חסרים מזהי סבב נוכחות (session ו-token)."}, status=400)
            return

        requested_target = self.get_argument("target", default="").strip().rstrip("/")
        target_base = (
            requested_target
            if requested_target and _is_allowed_redirect_target(requested_target, self.cloud_url)
            else self.cloud_url
        )

        ticket = self.ticket_manager.issue_ticket(
            session_id=session_id,
            session_token=session_token,
            client_ip=client_ip,
        )
        qs = urllib.parse.urlencode({
            "session": session_id,
            "token": session_token,
            "hotspot_ticket": ticket,
        })
        redirect_url = f"{target_base}/?{qs}"
        self.redirect(redirect_url, permanent=False)


class GatewayShutdownHandler(_BaseGatewayHandler):
    """POST /shutdown — Loopback-only clean shutdown triggered from the Lecturer's Render UI."""

    def post(self) -> None:
        client_ip = self.get_client_ip()
        if not _is_loopback(client_ip):
            self.write_json(
                {"ok": False, "error": "כיבוי שער ה-Hotspot מותר ממחשב המרצה בלבד (403 Forbidden)."},
                status=403,
            )
            return

        self.write_json({
            "ok": True,
            "message": "שער ה-Hotspot המקומי נסגר בצורה מסודרת. האתר בענן ממשיך לעבוד 24/7.",
        })
        if self.on_shutdown is not None:
            tornado.ioloop.IOLoop.current().call_later(0.25, self.on_shutdown)


def create_gateway_app(
    cloud_url: Optional[str] = None,
    port: int = DEFAULT_GATEWAY_PORT,
    secret: Optional[str] = None,
    allow_test_ip_headers: bool = False,
    on_shutdown: Optional[Callable[[], None]] = None,
) -> tornado.web.Application:
    resolved_cloud = (cloud_url or os.environ.get("SMARTCLASS_CLOUD_URL", "").strip() or DEFAULT_CLOUD_URL).rstrip("/")
    guard = NetworkGuard()
    ticket_mgr = HotspotTicketManager(secret=resolve_gateway_secret(secret))
    kwargs = {
        "network_guard": guard,
        "ticket_manager": ticket_mgr,
        "cloud_url": resolved_cloud,
        "port": port,
        "allow_test_ip_headers": allow_test_ip_headers,
        "on_shutdown": on_shutdown,
    }
    return tornado.web.Application([
        (r"/status", GatewayStatusHandler, kwargs),
        (r"/verify", GatewayVerifyHandler, kwargs),
        (r"/shutdown", GatewayShutdownHandler, kwargs),
    ])


def main() -> None:
    port = int(os.environ.get("SMARTCLASS_GATEWAY_PORT", str(DEFAULT_GATEWAY_PORT)))
    cloud_url = os.environ.get("SMARTCLASS_CLOUD_URL", "").strip() or DEFAULT_CLOUD_URL

    def _stop_loop() -> None:
        print("[OK] Local Hotspot Gateway stopped cleanly by Lecturer.", flush=True)
        tornado.ioloop.IOLoop.current().stop()

    app = create_gateway_app(cloud_url=cloud_url, port=port, on_shutdown=_stop_loop)
    app.listen(port, address="0.0.0.0")
    ips = NetworkGuard.detect_host_lan_ips()
    print("=" * 72, flush=True)
    print("[OK] SmartClass Local Hotspot Attendance Gateway is RUNNING!", flush=True)
    print(f"   * Hotspot Verify URL   : http://{ips['hotspot_ip']}:{port}/verify", flush=True)
    print(f"   * Local Lecturer Probe : http://127.0.0.1:{port}/status", flush=True)
    print(f"   * Cloud Portal Target  : {cloud_url}", flush=True)
    print("   * Campus/Home Wi-Fi    : STRICTLY BLOCKED (403) — Hotspot subnets ONLY!", flush=True)
    print("   * To stop cleanly      : Click 'סגירת נוכחות וכיבוי שער Hotspot' in browser", flush=True)
    print("=" * 72, flush=True)
    tornado.ioloop.IOLoop.current().start()


if __name__ == "__main__":
    main()
