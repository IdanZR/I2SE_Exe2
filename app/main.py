"""Main Web Application Server (Tornado REST API + Server-Side Session Auth & RBAC)."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import os
from pathlib import Path
import threading
from typing import Any, Callable, Dict, Optional

import tornado.ioloop
import tornado.web

from app.attendance_service import AttendanceService, PhotoReplaceConflictError
from app.auth import SessionManager, UserSession
from app.engagement_service import EngagementService
from app.headcount_service import HeadcountService
from app.hotspot_launcher_builder import build_windows_launcher_bat
from app.hotspot_ticket import HotspotTicketError, HotspotTicketManager
from app.llm_service import LLMService
from app.network_guard import NetworkAccessError, NetworkGuard
from app.roster_service import RosterService
from app.storage import SQLiteStore
import urllib.parse

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_DB_PATH = DATA_DIR / "runtime" / "teaching_tool.db"
DEFAULT_PROD_DB_PATH = DATA_DIR / "runtime" / "teaching_tool_prod.db"


def resolve_runtime_db_path(demo_mode: bool) -> Path:
    """
    Resolve the SQLite persistence file path:
    - Honors explicit SMARTCLASS_DB_PATH when set.
    - Otherwise isolates demo mode (teaching_tool.db) from clean production mode
      (teaching_tool_prod.db) so SMARTCLASS_DEMO_MODE=0 never loads old demo data.
    """
    custom = os.environ.get("SMARTCLASS_DB_PATH", "").strip()
    if custom:
        return Path(custom)
    return DEFAULT_DB_PATH if demo_mode else DEFAULT_PROD_DB_PATH


class ApplicationContext:
    """Dependency container holding all domain services and optional SQLite persistence."""

    def __init__(
        self,
        initial_open: bool = False,
        allow_test_ip_headers: bool = False,
        db_path: Optional[Path] = None,
        demo_mode: Optional[bool] = None,
        require_qr_token: bool = True,
        require_roster_membership: bool = True,
        classroom_port: int = 8000,
        load_demo_photo: bool = True,
        gateway_secret: Optional[str] = None,
    ) -> None:
        self.allow_test_ip_headers = allow_test_ip_headers
        self.classroom_port = int(classroom_port)
        self.load_demo_photo = bool(load_demo_photo)
        self.ticket_manager = HotspotTicketManager(secret=gateway_secret)
        if demo_mode is None:
            env_demo = os.environ.get("SMARTCLASS_DEMO_MODE", "1").strip().lower()
            self.demo_mode = env_demo not in ("0", "false", "no")
        else:
            self.demo_mode = bool(demo_mode)
        self.state_lock = threading.RLock()
        self.executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="smartclass-worker")
        self.store: Optional[SQLiteStore] = SQLiteStore(db_path) if db_path is not None else None
        self.session_manager = SessionManager()
        self.network_guard = NetworkGuard()
        self.roster_service = RosterService(
            course_name="תכנות מונחה עצמים והנדסת תוכנה (OOP)" if self.demo_mode else "קורס חדש (יש להעלות רשימת סטודנטים)"
        )
        self.headcount_service = HeadcountService()
        self.attendance_service = AttendanceService(
            roster_service=self.roster_service,
            network_guard=self.network_guard,
            initial_open=initial_open,
            require_qr_token=require_qr_token,
            require_roster_membership=require_roster_membership,
        )
        self.engagement_service = EngagementService(seed_demo=self.demo_mode)
        self.llm_service = LLMService(seed_demo=self.demo_mode)
        self.latest_raw_photo_bytes: bytes = b""
        if self.store is not None and self.store.has_persisted_state():
            self.store.load_context(self)
        elif self.demo_mode:
            self._load_initial_demo_assets(initial_open=initial_open)
            self.persist()

    def persist(self) -> None:
        """Save current domain state to SQLite safely under state_lock."""
        if self.store is not None:
            with self.state_lock:
                self.store.save_context(self)

    async def run_blocking(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Offload blocking network I/O or CPU work (GitHub API, Gemini, OpenCV YuNet) off the Tornado IOLoop."""
        loop = tornado.ioloop.IOLoop.current()
        bound = partial(fn, *args, **kwargs) if (args or kwargs) else fn
        return await loop.run_in_executor(self.executor, bound)

    def _load_initial_demo_assets(self, initial_open: bool = False) -> None:
        roster_path = DATA_DIR / "sample_roster_oop.csv"
        if roster_path.exists():
            self.roster_service.load_from_csv_text(
                roster_path.read_text(encoding="utf-8"),
                course_name="תכנות מונחה עצמים והנדסת תוכנה (כיתת אריאל)",
            )
        photo_path = DATA_DIR / "classroom_photo.jpg"
        if self.load_demo_photo and photo_path.exists():
            raw_bytes = photo_path.read_bytes()
            norm_bytes, img_w, img_h = self.headcount_service.normalize_photo(raw_bytes)
            self.latest_raw_photo_bytes = norm_bytes
            count, boxes, _ = self.headcount_service.detect_and_annotate(norm_bytes)
            self.attendance_service.record_photo_headcount(
                count=count,
                boxes=boxes,
                annotated_b64="",
                auto_open=initial_open,
                photo_width=img_w,
                photo_height=img_h,
            )


class BaseAPIHandler(tornado.web.RequestHandler):
    """Base JSON handler with server-authoritative session verification and strict surface/IP inspection."""

    SESSION_COOKIE_NAME = "smartclass_session"
    PUBLIC_ATTENDANCE_ERROR = (
        "דיווח וניהול נוכחות זמינים רק דרך רשת ה-Hotspot בכיתה. "
        "יש להתחבר ל-Hotspot הכיתתי ולסרוק את קוד ה-QR המוצג בכיתה."
    )

    def initialize(self, ctx: ApplicationContext, surface: str = "classroom") -> None:
        self.ctx = ctx
        self.surface = surface if surface in ("classroom", "public", "cloud", "gateway_cloud") else "classroom"

    @property
    def is_public_surface(self) -> bool:
        return self.surface == "public"

    @property
    def is_cloud_surface(self) -> bool:
        return self.surface == "cloud"

    @property
    def is_gateway_cloud_surface(self) -> bool:
        return self.surface == "gateway_cloud"

    def has_verified_gateway_ticket(self, session: Optional[UserSession]) -> bool:
        """True iff this student session redeemed a valid single-use Hotspot ticket for the active session."""
        if session is None:
            return False
        return (
            bool(session.hotspot_verified_ip)
            and session.hotspot_verified_session_id == self.ctx.attendance_service.session_id
        )

    def _trust_proxy_headers(self) -> bool:
        if self.is_cloud_surface or self.is_gateway_cloud_surface:
            return True
        return os.environ.get("SMARTCLASS_TRUST_PROXY", "0").strip().lower() in ("1", "true", "yes")

    def get_effective_protocol(self) -> str:
        if self._trust_proxy_headers():
            proto = self.request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
            if proto in ("http", "https"):
                return proto
        return self.request.protocol or "http"

    def check_classroom_network(self, client_ip: str) -> bool:
        """
        Verify classroom Hotspot access according to the active listener surface:
        - 'public' (local Cloudflare Tunnel): ALWAYS False.
        - 'cloud' (hosted 1-URL portal): Strict match against the lecturer's pinned Hotspot NAT IP.
        - 'classroom' (local Hotspot laptop): Standard local LAN/Hotspot subnets (or pinned IP).
        """
        if self.is_public_surface:
            return False
        pinned = self.ctx.attendance_service.authorized_classroom_ip
        return self.ctx.network_guard.is_classroom_network(
            client_ip,
            pinned_classroom_ip=pinned,
            allow_local_subnets=(not self.is_cloud_surface),
        )

    def require_classroom_surface(self) -> bool:
        """Strictly reject attendance/roster requests arriving via the public/tunnel listener."""
        if self.is_public_surface:
            self.write_json(
                {
                    "ok": False,
                    "code": "attendance_classroom_only",
                    "access_surface": "public",
                    "error": self.PUBLIC_ATTENDANCE_ERROR,
                },
                status=403,
            )
            return False
        return True

    def set_default_headers(self) -> None:
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.set_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")

    def options(self, *args: Any, **kwargs: Any) -> None:
        self.set_status(204)
        self.finish()

    def get_session_token(self) -> str:
        auth_header = self.request.headers.get("Authorization", "").strip()
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()
        cookie_val = self.get_cookie(self.SESSION_COOKIE_NAME, default="")
        return (cookie_val or "").strip()

    def get_current_session(self) -> Optional[UserSession]:
        """Resolve user identity strictly from server-side session token (never client headers)."""
        token = self.get_session_token()
        return self.ctx.session_manager.get_session(token)

    def require_auth(self) -> Optional[UserSession]:
        session = self.get_current_session()
        if session is None:
            self.write_json({"ok": False, "error": "נדרשת התחברות למערכת (401 Unauthorized)."}, status=401)
            return None
        return session

    def require_lecturer(self) -> Optional[UserSession]:
        session = self.require_auth()
        if session is None:
            return None
        if session.role != "lecturer":
            self.write_json({"ok": False, "error": "פעולה זו מותרת למרצה הקורס בלבד (403 Forbidden)."}, status=403)
            return None
        return session

    def get_client_ip(self) -> str:
        """
        Resolve client IP strictly:
        - In test mode (allow_test_ip_headers=True): honors X-Simulated-IP.
        - In Cloud mode / behind trusted proxy (Render/Cloudflare): reads edge-verified
          CF-Connecting-IP / True-Client-IP / X-Forwarded-For so students on the lecturer's
          Hotspot share the lecturer's exact outgoing NAT IP.
        - Otherwise (local LAN): uses socket peer remote_ip strictly (never spoofable headers).
        """
        if self.ctx.allow_test_ip_headers:
            sim_ip = self.request.headers.get("X-Simulated-IP", "").strip()
            if sim_ip:
                return self.ctx.network_guard.normalize_ip(sim_ip)
        if self._trust_proxy_headers():
            for header_name in ("CF-Connecting-IP", "True-Client-IP", "X-Forwarded-For"):
                val = self.request.headers.get(header_name, "").strip()
                if val:
                    return self.ctx.network_guard.normalize_ip(val)
        return self.ctx.network_guard.normalize_ip(self.request.remote_ip or "127.0.0.1")

    def get_json_body(self) -> Dict[str, Any]:
        if not self.request.body:
            return {}
        try:
            return json.loads(self.request.body.decode("utf-8"))
        except Exception:
            return {}

    def write_json(self, data: Dict[str, Any], status: int = 200) -> None:
        self.set_status(status)
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.finish(json.dumps(data, ensure_ascii=False))


# =====================================================================
# AUTHENTICATION HANDLERS
# =====================================================================

class UserLoginHandler(BaseAPIHandler):
    """POST /api/auth/login — Authenticate Student or Lecturer and issue server-side session token."""

    LECTURER_EMAILS = {
        "boaz@ariel.ac.il",
        "lecturer@ariel.ac.il",
        "admin@ariel.ac.il",
        "prof@ariel.ac.il",
        "בועז@ariel.ac.il",
    }

    @staticmethod
    def _valid_lecturer_passcodes(demo_mode: bool = True) -> set[str]:
        """
        Strict lecturer passcode policy:
        - When LECTURER_PASSCODE env var is configured, ONLY that passcode is valid
          (all built-in demo passcodes are completely disabled!).
        - Otherwise, in demo_mode=True, only the single documented demo passcode '1234' is valid.
        - In production mode (demo_mode=False) without LECTURER_PASSCODE, lecturer login is blocked.
        """
        env_code = os.environ.get("LECTURER_PASSCODE", "").strip().lower()
        if env_code:
            return {env_code}
        if demo_mode:
            return {"1234"}
        return set()

    def post(self) -> None:
        body = self.get_json_body()
        first_name = str(body.get("first_name", "")).strip()
        last_name = str(body.get("last_name", "")).strip()
        email = str(body.get("email", "")).strip().lower()
        passcode = str(body.get("passcode", "")).strip().lower()
        wants_lecturer = bool(body.get("is_lecturer_login", False))

        if not first_name or not last_name or not email or "@" not in email:
            self.write_json(
                {"ok": False, "error": "נא למלא שם פרטי, שם משפחה וכתובת אימייל תקינה."},
                status=400,
            )
            return

        full_name = f"{first_name} {last_name}".strip()
        is_lecturer_email = (
            email in self.LECTURER_EMAILS
            or email.startswith("lecturer@")
            or email.startswith("boaz@")
        )

        # Lecturer role ALWAYS requires valid lecturer passcode (prevents email impersonation!)
        if wants_lecturer or is_lecturer_email:
            valid_codes = self._valid_lecturer_passcodes(demo_mode=self.ctx.demo_mode)
            if not valid_codes:
                self.write_json(
                    {
                        "ok": False,
                        "error": "במצב ייצור יש להגדיר משתנה סביבה LECTURER_PASSCODE לפני התחברות מרצה.",
                    },
                    status=401,
                )
                return
            if passcode not in valid_codes:
                hint = " (קוד הדגמה: 1234)" if (self.ctx.demo_mode and not os.environ.get("LECTURER_PASSCODE", "").strip()) else ""
                self.write_json(
                    {
                        "ok": False,
                        "error": f"כניסת מרצה דורשת קוד אימות מרצה תקין{hint}.",
                    },
                    status=401,
                )
                return

            session = self.ctx.session_manager.create_session(
                first_name=first_name,
                last_name=last_name,
                email=email,
                role="lecturer",
                title="מרצה הקורס",
                in_roster=True,
            )
            self.set_cookie(
                self.SESSION_COOKIE_NAME,
                session.token,
                httponly=True,
                samesite="Lax",
                path="/",
            )
            self.write_json({
                "ok": True,
                "session_token": session.token,
                "user": session.to_public_dict(),
            })
            return

        # Student login — decoupled from course roster (NEVER silently enrolls strangers into the official roster!)
        student_rec = self.ctx.roster_service.find_student(email=email, name=full_name)
        matched_in_roster = False
        if student_rec is not None:
            if not student_rec.email or student_rec.email.strip().lower() == email:
                matched_in_roster = True
            else:
                student_rec = None

        session = self.ctx.session_manager.create_session(
            first_name=first_name,
            last_name=last_name,
            email=email,
            role="student",
            student_id=student_rec.student_id if student_rec else "",
            group=student_rec.group if student_rec else "לא רשום ברשימת הקורס",
            title=(
                f"סטודנט/ית ({student_rec.group})"
                if student_rec
                else "סטודנט/ית (חשבון אורח — לא ברשימת הקורס)"
            ),
            in_roster=matched_in_roster,
        )
        self.set_cookie(
            self.SESSION_COOKIE_NAME,
            session.token,
            httponly=True,
            samesite="Lax",
            path="/",
        )
        self.write_json({
            "ok": True,
            "session_token": session.token,
            "user": session.to_public_dict(),
        })


class AuthMeHandler(BaseAPIHandler):
    """GET /api/auth/me — Verify current server-side session."""

    def get(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        self.write_json({"ok": True, "user": session.to_public_dict()})


class UserLogoutHandler(BaseAPIHandler):
    """POST /api/auth/logout — Revoke server-side session token and clear cookie."""

    def post(self) -> None:
        token = self.get_session_token()
        if token:
            self.ctx.session_manager.revoke_session(token)
        self.clear_cookie(self.SESSION_COOKIE_NAME, path="/")
        self.write_json({"ok": True})


class LecturerAuthHandler(BaseAPIHandler):
    """POST /api/auth/lecturer — Verify lecturer passcode and issue a lecturer session token."""

    def post(self) -> None:
        body = self.get_json_body()
        code = str(body.get("passcode", "")).strip().lower()
        valid_codes = UserLoginHandler._valid_lecturer_passcodes(demo_mode=self.ctx.demo_mode)
        if valid_codes and code in valid_codes:
            session = self.ctx.session_manager.create_session(
                first_name='ד"ר בועז',
                last_name="בן-משה",
                email="boaz@ariel.ac.il",
                role="lecturer",
                title="מרצה הקורס",
            )
            self.set_cookie(
                self.SESSION_COOKIE_NAME,
                session.token,
                httponly=True,
                samesite="Lax",
                path="/",
            )
            self.write_json({
                "ok": True,
                "role": "lecturer",
                "session_token": session.token,
                "user": session.to_public_dict(),
            })
        else:
            self.write_json(
                {"ok": False, "error": "קוד מרצה שגוי! (לקוד הדגמה הקש: 1234)"},
                status=401,
            )


# =====================================================================
# GLOBAL STATE & CACHED PHOTO IMAGE HANDLERS
# =====================================================================

class HealthCheckHandler(BaseAPIHandler):
    """GET /healthz — Lightweight unauthenticated health probe for Render/Railway/load balancers."""

    def get(self) -> None:
        self.write_json({
            "ok": True,
            "surface": self.surface,
            "demo_mode": self.ctx.demo_mode,
        })


class PublicAttendanceBlockedHandler(BaseAPIHandler):
    """Dedicated 403 guard mounted on all attendance & roster routes of the public/tunnel listener."""

    def get(self, *args: Any, **kwargs: Any) -> None:
        self.require_classroom_surface()

    def post(self, *args: Any, **kwargs: Any) -> None:
        self.require_classroom_surface()

    def put(self, *args: Any, **kwargs: Any) -> None:
        self.require_classroom_surface()

    def delete(self, *args: Any, **kwargs: Any) -> None:
        self.require_classroom_surface()


class StateHandler(BaseAPIHandler):
    """
    GET /api/state — Return lightweight role-scoped state (< 4 KB; no embedded base64 photo).
    - Classroom listener: full Lecturer state or privacy-scoped Student state.
    - Public/Tunnel listener: ALWAYS marks is_classroom_network=False (never trusts tunnel 127.0.0.1)
      and strips classroom photo, face boxes, QR code, session token, and roster PII, while keeping
      Discussion, Polls, Lecture Summaries, and Homework Reviews live and synchronized!
    """

    def get(self) -> None:
        session = self.require_auth()
        if session is None:
            return

        client_ip = self.get_client_ip()
        viewer_email = session.email
        viewer_role = session.role

        if self.is_public_surface:
            attendance_payload = {
                "access_surface": "public",
                "attendance_blocked_public": True,
                "course_name": self.ctx.roster_service.course_name,
                "is_open": False,
                "photo_url": "",
                "detected_boxes": [],
                "qr_svg": "",
                "qr_url": "",
                "session_id": "",
                "session_token": "",
                "roster": [],
                "check_ins": [],
                "public_notice": self.PUBLIC_ATTENDANCE_ERROR,
            }
            is_classroom_net = False
        elif viewer_role == "lecturer":
            qr_host_override = self.get_argument("qr_host", default="").strip()
            gateway_url_arg = self.get_argument("gateway_url", default="").strip().rstrip("/")
            host_header = self.request.host or ""
            proto = self.get_effective_protocol()
            sid = self.ctx.attendance_service.session_id
            tok = self.ctx.attendance_service.session_token

            if self.is_gateway_cloud_surface:
                # QR points to the Lecturer's local Hotspot Gateway (192.168.137.1:8765/verify)
                gw_verify = "http://192.168.137.1:8765/verify"
                if gateway_url_arg:
                    try:
                        parsed_gw = urllib.parse.urlparse(gateway_url_arg)
                        gw_host = (parsed_gw.hostname or "").strip()
                        if parsed_gw.scheme == "http" and (
                            self.ctx.network_guard.is_strict_hotspot_client(gw_host, allow_loopback=True)
                        ):
                            gw_verify = gateway_url_arg
                    except Exception:
                        pass
                target_origin = f"{proto}://{host_header}" if host_header else ""
                qs = urllib.parse.urlencode(
                    {"session": sid, "token": tok, "target": target_origin}
                    if target_origin
                    else {"session": sid, "token": tok}
                )
                base_url = f"{gw_verify}?{qs}"
            elif self.is_cloud_surface:
                effective_host = qr_host_override or host_header or "localhost:8000"
                base_url = f"{proto}://{effective_host}/?session={sid}&token={tok}"
            else:
                ips = self.ctx.network_guard.detect_host_lan_ips()
                pref_ip = ips.get("preferred_qr_ip", ips["lan_ip"])
                c_port = self.ctx.classroom_port
                if qr_host_override:
                    effective_host = (
                        qr_host_override if ":" in qr_host_override else f"{qr_host_override}:{c_port}"
                    )
                elif not host_header or host_header.startswith("127.") or host_header.startswith("localhost"):
                    effective_host = f"{pref_ip}:{c_port}"
                else:
                    effective_host = host_header
                base_url = f"{proto}://{effective_host}/?session={sid}&token={tok}"

            attendance_payload = self.ctx.attendance_service.get_session_state(base_url=base_url)
            is_classroom_net = (
                True
                if (self.is_cloud_surface or self.is_gateway_cloud_surface)
                else self.check_classroom_network(client_ip)
            )
        else:
            if self.is_gateway_cloud_surface:
                is_classroom_net = self.has_verified_gateway_ticket(session)
                if is_classroom_net:
                    client_ip = session.hotspot_verified_ip
                    attendance_payload = self.ctx.attendance_service.get_student_session_state(
                        student_name=session.full_name,
                        student_email=session.email,
                        student_id=session.student_id,
                    )
                else:
                    attendance_payload = {
                        "access_surface": "gateway_cloud",
                        "attendance_blocked_public": True,
                        "course_name": self.ctx.roster_service.course_name,
                        "is_open": False,
                        "photo_url": "",
                        "detected_boxes": [],
                        "qr_svg": "",
                        "qr_url": "",
                        "session_id": "",
                        "session_token": "",
                        "roster": [],
                        "check_ins": [],
                        "public_notice": (
                            "דיווח נוכחות דורש חיבור ל-Hotspot של המרצה בכיתה וסריקת קוד ה-QR מהמסך "
                            "(חיבור דרך Wi-Fi של האוניברסיטה או מהבית חסום לנוכחות). "
                            "דיון, סקרים, סיכומי הרצאות וסקירת מטלות זמינים כאן 24/7."
                        ),
                    }
            else:
                is_classroom_net = self.check_classroom_network(client_ip)
                if self.is_cloud_surface and not is_classroom_net:
                    attendance_payload = {
                        "access_surface": "cloud",
                        "attendance_blocked_public": True,
                        "course_name": self.ctx.roster_service.course_name,
                        "is_open": False,
                        "photo_url": "",
                        "detected_boxes": [],
                        "qr_svg": "",
                        "qr_url": "",
                        "session_id": "",
                        "session_token": "",
                        "roster": [],
                        "check_ins": [],
                        "public_notice": (
                            "אתם מחוברים מרחוק (מהבית או מסלולר — כתובת הרשת אינה תואמת ל-Hotspot של המרצה). "
                            "דיון, סקרים, סיכומי הרצאות וסקירת מטלות זמינים כאן כרגיל. "
                            "לסימון נוכחות יש להתחבר ל-Hotspot של המרצה בכיתה ולסרוק את קוד ה-QR."
                        ),
                    }
                else:
                    attendance_payload = self.ctx.attendance_service.get_student_session_state(
                        student_name=session.full_name,
                        student_email=session.email,
                        student_id=session.student_id,
                    )

        def _mask_key(raw: str) -> str:
            val = (raw or "").strip()
            if not val:
                return ""
            return f"{val[:4]}...{val[-4:]}" if len(val) >= 10 else "****"

        self.write_json({
            "demo_mode": self.ctx.demo_mode,
            "access_surface": self.surface,
            "client_ip": "public-tunnel" if self.is_public_surface else client_ip,
            "is_classroom_network": is_classroom_net,
            "ai_status": {
                "gemini_configured": bool(self.ctx.llm_service.api_key),
                "gemini_masked": _mask_key(self.ctx.llm_service.api_key) if viewer_role == "lecturer" else "",
                "github_token_configured": bool(self.ctx.llm_service.github_token),
            },
            "attendance": attendance_payload,
            "comments": self.ctx.engagement_service.list_comments(
                viewer_email=viewer_email, viewer_role=viewer_role
            ),
            "active_poll": self.ctx.engagement_service.get_active_poll(viewer_email=viewer_email),
            "polls": self.ctx.engagement_service.list_polls(viewer_email=viewer_email),
            "summaries": self.ctx.llm_service.list_summaries(),
            "homework_comparison": self.ctx.llm_service.compare_repositories(
                viewer_email=viewer_email, viewer_role=viewer_role
            ),
        })


class AttendancePhotoImageHandler(BaseAPIHandler):
    """
    GET /api/attendance/photo_image — Stream the classroom JPEG separately with HTTP caching.
    Blocked on the public/tunnel surface. On classroom surface: Students may only fetch while OPEN.
    """

    def get(self) -> None:
        if not self.require_classroom_surface():
            return
        session = self.require_auth()
        if session is None:
            return
        if session.role != "lecturer" and not self.ctx.attendance_service.is_open:
            self.write_json(
                {"ok": False, "error": "תמונת הכיתה זמינה לצפייה רק כאשר סבב הנוכחות פתוח."},
                status=403,
            )
            return
        if self.is_cloud_surface and session.role != "lecturer" and not self.check_classroom_network(self.get_client_ip()):
            self.write_json(
                {"ok": False, "error": "תמונת הכיתה זמינה לצפייה רק בחיבור ל-Hotspot של המרצה בכיתה."},
                status=403,
            )
            return
        if self.is_gateway_cloud_surface and session.role != "lecturer" and not self.has_verified_gateway_ticket(session):
            self.write_json(
                {"ok": False, "error": "תמונת הכיתה זמינה לצפייה רק לאחר אימות דרך שער ה-Hotspot של המרצה בכיתה."},
                status=403,
            )
            return
        if not self.ctx.latest_raw_photo_bytes:
            self.write_json({"ok": False, "error": "טרם הועלתה תמונת כיתה."}, status=404)
            return

        etag = f'"photo-{self.ctx.attendance_service.session_id}-v{self.ctx.attendance_service.photo_version}"'
        if self.request.headers.get("If-None-Match") == etag:
            self.set_status(304)
            self.finish()
            return

        self.set_header("Content-Type", "image/jpeg")
        self.set_header("ETag", etag)
        self.set_header("Cache-Control", "private, max-age=120")
        self.finish(self.ctx.latest_raw_photo_bytes)


# =====================================================================
# MODULE 1: ROSTER & ATTENDANCE HANDLERS (STRICT LECTURER RBAC)
# =====================================================================

class RosterUploadHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        try:
            students = None
            if "file" in self.request.files and self.request.files["file"]:
                uploaded = self.request.files["file"][0]
                filename = (uploaded.get("filename") or "roster").strip()
                raw_bytes = uploaded["body"]
                course_name = (
                    self.get_body_argument("course_name", default="").strip()
                    or f"קורס ({filename})"
                )
                if filename.lower().endswith(".xlsx"):
                    students = self.ctx.roster_service.load_from_xlsx_bytes(
                        xlsx_bytes=raw_bytes, course_name=course_name
                    )
                else:
                    csv_text = raw_bytes.decode("utf-8-sig", errors="replace")
                    students = self.ctx.roster_service.load_from_csv_text(
                        csv_text=csv_text, course_name=course_name
                    )
            else:
                body = self.get_json_body()
                preset = str(body.get("preset", "")).strip()
                course_name = str(body.get("course_name", "")).strip()
                csv_text = str(body.get("csv_text", ""))
                xlsx_b64 = str(body.get("xlsx_b64", "")).strip()

                if xlsx_b64:
                    raw_xlsx = base64.b64decode(xlsx_b64.split(",")[-1])
                    students = self.ctx.roster_service.load_from_xlsx_bytes(
                        xlsx_bytes=raw_xlsx, course_name=course_name or None
                    )
                else:
                    if preset == "oop":
                        csv_text = (DATA_DIR / "sample_roster_oop.csv").read_text(encoding="utf-8")
                        course_name = course_name or "תכנות מונחה עצמים והנדסת תוכנה (36 סטודנטים)"
                    elif preset == "algorithms":
                        csv_text = (DATA_DIR / "sample_roster_algorithms.csv").read_text(encoding="utf-8")
                        course_name = course_name or "אלגוריתמים ומבני נתונים (10 סטודנטים)"

                    students = self.ctx.roster_service.load_from_csv_text(
                        csv_text=csv_text, course_name=course_name or None
                    )

            # Switching rosters closes the session, clears check-ins, and clears stale photo headcount
            with self.ctx.state_lock:
                self.ctx.attendance_service.reset_for_new_roster()
                self.ctx.latest_raw_photo_bytes = b""
                self.ctx.persist()

            self.write_json({
                "ok": True,
                "course_name": self.ctx.roster_service.course_name,
                "roster_count": len(students),
                "attendance": self.ctx.attendance_service.get_session_state(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class RosterAddStudentHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        try:
            record = self.ctx.roster_service.add_student(
                name=body.get("name", ""),
                student_id=body.get("student_id", ""),
                group=body.get("group", "Main"),
                email=body.get("email", ""),
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "student": record.to_dict(),
                "attendance": self.ctx.attendance_service.get_session_state(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class RosterRemoveStudentHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        identifier = body.get("student_id") or body.get("student_name") or ""
        removed = self.ctx.attendance_service.remove_student_and_checkin(identifier)
        if not removed:
            self.write_json({"ok": False, "error": "הסטודנט לא נמצא ברשימה."}, status=404)
            return
        self.ctx.persist()
        self.write_json({"ok": True, "attendance": self.ctx.attendance_service.get_session_state()})


class AttendanceStartHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        course_name = body.get("course_name", "")
        with self.ctx.state_lock:
            if self.is_cloud_surface:
                self.ctx.attendance_service.pin_classroom_ip(self.get_client_ip())
            state = self.ctx.attendance_service.start_session(course_name=course_name)
            self.ctx.persist()
        self.write_json({"ok": True, "attendance": state})


class AttendanceToggleOpenHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        target = (
            bool(body["is_open"])
            if "is_open" in body
            else (not self.ctx.attendance_service.is_open)
        )
        try:
            if self.is_cloud_surface and target:
                self.ctx.attendance_service.pin_classroom_ip(self.get_client_ip())
            state = self.ctx.attendance_service.set_session_open(target)
            self.ctx.persist()
            self.write_json({"ok": True, "is_open": state["is_open"], "attendance": state})
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendancePhotoHandler(BaseAPIHandler):
    async def post(self) -> None:
        if self.require_lecturer() is None:
            return
        try:
            image_bytes: Optional[bytes] = None
            reset_session = False
            expected_session_id = ""
            if "photo" in self.request.files and self.request.files["photo"]:
                image_bytes = self.request.files["photo"][0]["body"]
                reset_flag = self.get_body_argument("reset_session", default="").strip().lower()
                reset_session = reset_flag in ("1", "true", "yes")
                expected_session_id = self.get_body_argument("expected_session_id", default="").strip()
            else:
                body = self.get_json_body()
                reset_session = bool(body.get("reset_session", False))
                expected_session_id = str(body.get("expected_session_id", "")).strip()
                if body.get("use_demo_photo"):
                    image_bytes = (DATA_DIR / "classroom_photo.jpg").read_bytes()
                elif body.get("image_b64"):
                    image_bytes = base64.b64decode(body["image_b64"].split(",")[-1])

            if not image_bytes:
                raise ValueError("לא נבחרה תמונת כיתה להעלאה.")

            with self.ctx.state_lock:
                current_sid = self.ctx.attendance_service.session_id
                if expected_session_id and expected_session_id != current_sid:
                    self.write_json(
                        {
                            "ok": False,
                            "stale_session": True,
                            "error": (
                                f"הסבב או הקורס התחלפו לפני העלאת התמונה "
                                f"({expected_session_id} -> {current_sid}). יש להעלות את התמונה מחדש בקורס הפעיל."
                            ),
                        },
                        status=409,
                    )
                    return
                target_session_id = current_sid
                existing_count = len(self.ctx.attendance_service.check_ins)
                if existing_count > 0 and not reset_session:
                    self.write_json(
                        {
                            "ok": False,
                            "requires_reset": True,
                            "existing_checkins": existing_count,
                            "session_id": current_sid,
                            "error": (
                                f"קיימים כבר {existing_count} דיווחי נוכחות בסבב הנוכחי "
                                f"({current_sid}). "
                                "החלפת תמונת הכיתה מחייבת פתיחת סבב חדש ואיפוס שיוכי המושבים."
                            ),
                        },
                        status=409,
                    )
                    return

            # Normalize EXIF orientation & run OpenCV YuNet multi-scale inference off the Tornado event loop
            def _normalize_and_detect(raw: bytes):
                norm_bytes, img_w, img_h = self.ctx.headcount_service.normalize_photo(raw)
                cnt, det_boxes, _ = self.ctx.headcount_service.detect_and_annotate(norm_bytes)
                return norm_bytes, img_w, img_h, cnt, det_boxes

            normalized_bytes, photo_w, photo_h, count, boxes = await self.ctx.run_blocking(
                _normalize_and_detect, image_bytes
            )

            # Optimistic concurrency guard: discard result if course/session changed while CV was running!
            with self.ctx.state_lock:
                if self.ctx.attendance_service.session_id != target_session_id:
                    self.write_json(
                        {
                            "ok": False,
                            "stale_session": True,
                            "error": (
                                f"הסבב או הקורס התחלפו בזמן עיבוד התמונה "
                                f"({target_session_id} -> {self.ctx.attendance_service.session_id}). "
                                "תוצאת העיבוד נדחתה כדי למנוע פתיחת נוכחות בקורס הלא נכון."
                            ),
                        },
                        status=409,
                    )
                    return
                had_checkins = len(self.ctx.attendance_service.check_ins) > 0
                if self.is_cloud_surface and count > 0:
                    self.ctx.attendance_service.pin_classroom_ip(self.get_client_ip())
                state = self.ctx.attendance_service.record_photo_headcount(
                    count=count,
                    boxes=boxes,
                    annotated_b64="",
                    auto_open=(count > 0),
                    reset_session=reset_session,
                    photo_width=photo_w,
                    photo_height=photo_h,
                )
                self.ctx.latest_raw_photo_bytes = normalized_bytes
                self.ctx.persist()
            self.write_json({
                "ok": True,
                "photo_headcount": count,
                "session_reset": bool(had_checkins and reset_session),
                "attendance": state,
            })
        except PhotoReplaceConflictError as conflict_err:
            self.write_json(
                {
                    "ok": False,
                    "requires_reset": True,
                    "existing_checkins": len(self.ctx.attendance_service.check_ins),
                    "session_id": self.ctx.attendance_service.session_id,
                    "error": str(conflict_err),
                },
                status=409,
            )
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class GatewayDownloadHandler(BaseAPIHandler):
    """
    GET /api/gateway/download — Lecturer-only download of the self-contained Windows Hotspot Activator
    (`SmartClass_Hotspot.bat`), automatically pre-configured with this server's URL and HMAC secret.
    """

    def get(self) -> None:
        if self.require_lecturer() is None:
            return
        proto = self.get_effective_protocol()
        host = self.request.host or "ariel-smartclass.onrender.com"
        cloud_url = f"{proto}://{host}"
        bat_bytes = build_windows_launcher_bat(
            cloud_url=cloud_url,
            secret=self.ctx.ticket_manager.secret,
            port=int(os.environ.get("SMARTCLASS_GATEWAY_PORT", "8765")),
        )
        self.set_header("Content-Type", "application/octet-stream")
        self.set_header("Content-Disposition", 'attachment; filename="SmartClass_Hotspot.bat"')
        self.set_header("Cache-Control", "no-store")
        self.finish(bat_bytes)


class AttendanceRedeemHotspotTicketHandler(BaseAPIHandler):
    """
    POST /api/attendance/redeem_hotspot_ticket — Redeem a single-use HMAC-SHA256 Hotspot ticket
    issued by the Lecturer's local Hotspot Gateway (192.168.137.1:8765/verify).
    """

    def post(self) -> None:
        if not self.require_classroom_surface():
            return
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        raw_ticket = str(body.get("hotspot_ticket", "")).strip()
        if not raw_ticket:
            self.write_json({"ok": False, "error": "חסר אישור חיבור ל-Hotspot (hotspot_ticket)."}, status=400)
            return
        try:
            verified = self.ctx.ticket_manager.verify_and_consume(
                ticket=raw_ticket,
                expected_session_id=self.ctx.attendance_service.session_id,
                expected_session_token=self.ctx.attendance_service.session_token,
            )
            session.hotspot_verified_session_id = verified["session_id"]
            session.hotspot_verified_ip = verified["hotspot_ip"]
            self.write_json({
                "ok": True,
                "hotspot_ip": verified["hotspot_ip"],
                "session_id": verified["session_id"],
            })
        except HotspotTicketError as err:
            self.ctx.attendance_service.unverified_ip_attempts += 1
            self.write_json({"ok": False, "error": str(err), "code": "invalid_hotspot_ticket"}, status=403)


class AttendanceCheckInHandler(BaseAPIHandler):
    """
    POST /api/attendance/checkin — Authenticated student self-check-in.
    Identity comes strictly from server session; network verified strictly from socket peer IP
    (or redeemed single-use Hotspot Gateway ticket in gateway_cloud mode);
    QR session_id & session_token bound strictly to the active session.
    """

    def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        claimed_box_id = body.get("claimed_box_id")
        client_ip = self.get_client_ip()
        qr_session_id = str(body.get("session_id", "")).strip()
        qr_session_token = str(body.get("session_token", "")).strip()

        # In gateway_cloud mode, students MUST hold a redeemed single-use Hotspot Gateway ticket!
        if self.is_gateway_cloud_surface and session.role != "lecturer":
            if not self.has_verified_gateway_ticket(session):
                self.ctx.attendance_service.unverified_ip_attempts += 1
                self.ctx.persist()
                self.write_json(
                    {
                        "ok": False,
                        "blocked_by_network_guard": True,
                        "error": (
                            "דיווח נוכחות נחסם (403): יש להתחבר ל-Hotspot של המרצה בכיתה "
                            "ולסרוק את קוד ה-QR מהמסך (חיבור דרך Wi-Fi אוניברסיטאי או מהבית אינו מאושר)."
                        ),
                    },
                    status=403,
                )
                return
            client_ip = session.hotspot_verified_ip

        # Identity is server-authoritative: students can only check in themselves
        if session.role == "lecturer" and (body.get("student_name") or body.get("student_id")):
            student_name = str(body.get("student_name", "")).strip()
            student_email = str(body.get("student_email", "")).strip().lower()
            student_id = str(body.get("student_id", "")).strip()
        else:
            student_name = session.full_name
            student_email = session.email
            student_id = session.student_id

        try:
            box_num = int(claimed_box_id) if claimed_box_id not in (None, "", 0, "0") else None
            record = self.ctx.attendance_service.check_in(
                student_name=student_name,
                client_ip=client_ip,
                claimed_box_id=box_num,
                network_mode="auto",
                student_email=student_email,
                student_id=student_id,
                session_id=qr_session_id,
                session_token=qr_session_token,
                allow_local_subnets=(not self.is_cloud_surface),
            )
            self.ctx.persist()
            att_view = (
                self.ctx.attendance_service.get_session_state()
                if session.role == "lecturer"
                else self.ctx.attendance_service.get_student_session_state(
                    student_name=session.full_name,
                    student_email=session.email,
                    student_id=session.student_id,
                )
            )
            self.write_json({"ok": True, "check_in": record.to_dict(), "attendance": att_view})
        except NetworkAccessError as net_err:
            self.ctx.persist()
            self.write_json(
                {
                    "ok": False,
                    "blocked_by_network_guard": True,
                    "error": str(net_err),
                },
                status=403,
            )
        except PermissionError as perm_err:
            self.write_json(
                {
                    "ok": False,
                    "not_in_roster": True,
                    "error": str(perm_err),
                },
                status=403,
            )
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendanceRevokeHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        identifier = body.get("student_id") or body.get("student_name") or ""
        revoked = self.ctx.attendance_service.revoke_check_in(identifier)
        if not revoked:
            self.write_json({"ok": False, "error": "לא נמצא דיווח נוכחות עבור סטודנט זה."}, status=404)
            return
        self.ctx.persist()
        self.write_json({"ok": True, "attendance": self.ctx.attendance_service.get_session_state()})


class AttendanceCancelSelfHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        try:
            canceled = self.ctx.attendance_service.cancel_self_check_in(
                student_name=session.full_name,
                student_email=session.email,
                student_id=session.student_id,
            )
            if not canceled:
                self.write_json({"ok": False, "error": "לא קיים דיווח נוכחות פעיל לביטול."}, status=404)
                return
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "attendance": self.ctx.attendance_service.get_student_session_state(
                    student_name=session.full_name,
                    student_email=session.email,
                    student_id=session.student_id,
                ),
            })
        except PermissionError as perm_err:
            self.write_json({"ok": False, "error": str(perm_err)}, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendanceManualMarkHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        try:
            rec = self.ctx.attendance_service.manual_mark_present(
                student_name=body.get("student_name", ""),
                claimed_box_id=body.get("claimed_box_id"),
                student_id=body.get("student_id", ""),
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "check_in": rec.to_dict(),
                "attendance": self.ctx.attendance_service.get_session_state(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendanceSimulateHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        if not self.ctx.demo_mode:
            self.write_json(
                {"ok": False, "error": "הדמיות נוכחות מושבתות במצב ייצור (SMARTCLASS_DEMO_MODE=0)."},
                status=403,
            )
            return
        body = self.get_json_body()
        scenario = body.get("scenario", "match")
        roster = self.ctx.roster_service.get_roster()
        if self.ctx.attendance_service.photo_headcount == 0:
            self.write_json(
                {"ok": False, "error": "לא ניתן לדמות נוכחות כאשר זוהו 0 סטודנטים בתמונה."},
                status=400,
            )
            return
        target_count = self.ctx.attendance_service.photo_headcount or len(roster)

        self.ctx.attendance_service.set_session_open(True)
        self.ctx.attendance_service.check_ins.clear()
        active_sid = self.ctx.attendance_service.session_id
        active_tok = self.ctx.attendance_service.session_token
        if scenario == "match":
            for idx, student in enumerate(roster[:target_count], start=1):
                self.ctx.attendance_service.check_in(
                    student_name=student.name,
                    client_ip=f"192.168.137.{10 + idx}",
                    claimed_box_id=idx,
                    network_mode="hotspot",
                    student_email=student.email,
                    student_id=student.student_id,
                    session_id=active_sid,
                    session_token=active_tok,
                )
        elif scenario == "collision":
            for idx, student in enumerate(roster[: min(6, len(roster))], start=1):
                box_id = 5 if idx in (5, 6) else idx
                self.ctx.attendance_service.check_in(
                    student_name=student.name,
                    client_ip=f"192.168.137.{10 + idx}",
                    claimed_box_id=box_id,
                    network_mode="hotspot",
                    student_email=student.email,
                    student_id=student.student_id,
                    session_id=active_sid,
                    session_token=active_tok,
                )
        self.ctx.persist()
        self.write_json({
            "ok": True,
            "scenario": scenario,
            "attendance": self.ctx.attendance_service.get_session_state(),
        })


class AttendanceExportHandler(BaseAPIHandler):
    def get(self) -> None:
        if self.require_lecturer() is None:
            return
        csv_content = self.ctx.attendance_service.export_csv()
        filename = f"attendance_{self.ctx.attendance_service.session_id}.csv"
        self.set_header("Content-Type", "text/csv; charset=utf-8")
        self.set_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.finish(csv_content.encode("utf-8"))


# =====================================================================
# MODULE 2: CLASSROOM Q&A FORUM HANDLERS (SERVER-SESSION RBAC)
# =====================================================================

class CommentsHandler(BaseAPIHandler):
    def get(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        self.write_json({
            "ok": True,
            "comments": self.ctx.engagement_service.list_comments(
                viewer_email=session.email, viewer_role=session.role
            ),
        })

    def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        try:
            item = self.ctx.engagement_service.add_comment(
                author=session.full_name,
                author_email=session.email,
                text=body.get("text", ""),
                category=body.get("category", "שאלה על החומר"),
                is_anonymous=bool(body.get("is_anonymous", False)),
                mode="live" if self.ctx.network_guard.is_classroom_network(self.get_client_ip()) else "offline",
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "comment": item.to_dict(viewer_email=session.email, viewer_role=session.role),
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=session.email, viewer_role=session.role
                ),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentUpvoteHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        toggle = not bool(body.get("strict", False))
        try:
            item = self.ctx.engagement_service.upvote_comment(
                comment_id=body.get("comment_id", ""),
                voter_key=session.email,
                toggle=toggle,
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "comment": item.to_dict(viewer_email=session.email, viewer_role=session.role),
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=session.email, viewer_role=session.role
                ),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentEditHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        try:
            item = self.ctx.engagement_service.edit_comment(
                comment_id=body.get("comment_id", ""),
                new_text=body.get("text", ""),
                new_category=body.get("category"),
                requester_email=session.email,
                requester_role=session.role,
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "comment": item.to_dict(viewer_email=session.email, viewer_role=session.role),
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=session.email, viewer_role=session.role
                ),
            })
        except PermissionError as perm_err:
            self.write_json({"ok": False, "error": str(perm_err)}, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentDeleteHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        try:
            self.ctx.engagement_service.delete_comment(
                comment_id=body.get("comment_id", ""),
                requester_email=session.email,
                requester_role=session.role,
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=session.email, viewer_role=session.role
                ),
            })
        except PermissionError as perm_err:
            self.write_json({"ok": False, "error": str(perm_err)}, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentResolveHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_lecturer()
        if session is None:
            return
        body = self.get_json_body()
        try:
            item = self.ctx.engagement_service.resolve_comment(
                comment_id=body.get("comment_id", ""),
                lecturer_reply=body.get("lecturer_reply", ""),
                toggle_pin=bool(body.get("toggle_pin", False)),
                clear_reply=bool(body.get("clear_reply", False)),
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "comment": item.to_dict(viewer_email=session.email, viewer_role=session.role),
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=session.email, viewer_role=session.role
                ),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


# =====================================================================
# MODULE 3: LIVE POLLS HANDLERS
# =====================================================================

class PollsHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_lecturer()
        if session is None:
            return
        body = self.get_json_body()
        preset_key = body.get("preset_key", "").strip()
        try:
            if preset_key:
                poll = self.ctx.engagement_service.create_preset_poll(preset_key)
            else:
                poll = self.ctx.engagement_service.create_poll(
                    question=body.get("question", ""),
                    options=body.get("options", []),
                )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "active_poll": poll.to_dict(viewer_email=session.email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=session.email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollVoteHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        option = None if body.get("cancel") else body.get("option", "")
        try:
            poll = self.ctx.engagement_service.vote_poll(
                poll_id=body.get("poll_id", ""),
                option=option,
                voter_key=session.email,
                allow_toggle_or_change=True,
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "active_poll": poll.to_dict(viewer_email=session.email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=session.email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollToggleStatusHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_lecturer()
        if session is None:
            return
        body = self.get_json_body()
        try:
            activate = body.get("activate") if "activate" in body else None
            self.ctx.engagement_service.toggle_poll_status(
                poll_id=body.get("poll_id", ""), activate=activate
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "active_poll": self.ctx.engagement_service.get_active_poll(viewer_email=session.email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=session.email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollResetHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_lecturer()
        if session is None:
            return
        body = self.get_json_body()
        try:
            self.ctx.engagement_service.reset_poll_votes(poll_id=body.get("poll_id", ""))
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "active_poll": self.ctx.engagement_service.get_active_poll(viewer_email=session.email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=session.email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollDeleteHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_lecturer()
        if session is None:
            return
        body = self.get_json_body()
        try:
            self.ctx.engagement_service.delete_poll(poll_id=body.get("poll_id", ""))
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "active_poll": self.ctx.engagement_service.get_active_poll(viewer_email=session.email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=session.email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


# =====================================================================
# MODULE 4: LECTURE SUMMARIES HANDLERS (LECTURER CRUD)
# =====================================================================

class VideoSummaryHandler(BaseAPIHandler):
    async def post(self) -> None:
        if self.require_lecturer() is None:
            return
        try:
            # Offload Gemini text/multimodal summarization off the Tornado event loop
            uploaded_list = self.request.files.get("media") or self.request.files.get("file")
            if uploaded_list:
                uploaded = uploaded_list[0]
                filename = (uploaded.get("filename") or "recording").strip()
                raw_bytes = uploaded["body"]
                content_type = (uploaded.get("content_type") or "").strip()
                title = self.get_body_argument("title", default="").strip() or filename.rsplit(".", 1)[0]
                if filename.lower().endswith((".txt", ".vtt", ".srt")):
                    text = raw_bytes.decode("utf-8-sig", errors="replace")
                    summary = await self.ctx.run_blocking(
                        self.ctx.llm_service.summarize_transcript, title=title, transcript_text=text
                    )
                else:
                    summary = await self.ctx.run_blocking(
                        self.ctx.llm_service.summarize_media,
                        title=title,
                        media_bytes=raw_bytes,
                        mime_type=content_type,
                        filename=filename,
                    )
            else:
                body = self.get_json_body()
                title = body.get("title", "הרצאה מוקלטת (Zoom / Classroom)")
                transcript_text = body.get("transcript_text", "")
                if body.get("use_sample_transcript"):
                    transcript_text = (DATA_DIR / "sample_zoom_transcript.txt").read_text(encoding="utf-8")
                summary = await self.ctx.run_blocking(
                    self.ctx.llm_service.summarize_transcript,
                    title=title,
                    transcript_text=transcript_text,
                )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "summary": summary.to_dict(),
                "summaries": self.ctx.llm_service.list_summaries(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class VideoSummaryEditHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        try:
            summary = self.ctx.llm_service.edit_summary(
                summary_id=body.get("summary_id", ""),
                title=body.get("title"),
                overview=body.get("overview"),
                key_concepts=body.get("key_concepts"),
                action_items=body.get("action_items"),
            )
            self.ctx.persist()
            self.write_json({
                "ok": True,
                "summary": summary.to_dict(),
                "summaries": self.ctx.llm_service.list_summaries(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class VideoSummaryDeleteHandler(BaseAPIHandler):
    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        try:
            self.ctx.llm_service.delete_summary(summary_id=body.get("summary_id", ""))
            self.ctx.persist()
            self.write_json({"ok": True, "summaries": self.ctx.llm_service.list_summaries()})
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


# =====================================================================
# MODULE 5: HOMEWORK DEEP REVIEW & COHORT COMPARISON
# =====================================================================

class HomeworkReviewHandler(BaseAPIHandler):
    async def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        try:
            student_name = (
                str(body.get("student_name", "")).strip()
                if session.role == "lecturer"
                else (str(body.get("student_name", "")).strip() or session.full_name)
            )
            # Run GitHub REST API + raw file parallel downloads + AST + Gemini off the event loop
            review = await self.ctx.run_blocking(
                self.ctx.llm_service.review_repository,
                repo_url=body.get("repo_url", ""),
                student_name=student_name,
                metadata=body.get("metadata"),
                submitted_by_email=session.email,
            )
            self.ctx.persist()
            comparison = self.ctx.llm_service.compare_repositories(
                viewer_email=session.email, viewer_role=session.role
            )
            self.write_json({
                "ok": True,
                "review": review.to_dict(viewer_email=session.email, viewer_role=session.role),
                "homework_comparison": comparison,
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class HomeworkDeleteHandler(BaseAPIHandler):
    def post(self) -> None:
        session = self.require_auth()
        if session is None:
            return
        body = self.get_json_body()
        try:
            self.ctx.llm_service.delete_review(
                repo_url=body.get("repo_url", ""),
                requester_email=session.email,
                requester_role=session.role,
            )
            self.ctx.persist()
            comparison = self.ctx.llm_service.compare_repositories(
                viewer_email=session.email, viewer_role=session.role
            )
            self.write_json({"ok": True, "homework_comparison": comparison})
        except PermissionError as perm_err:
            self.write_json({"ok": False, "error": str(perm_err)}, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class HomeworkBatchHandler(BaseAPIHandler):
    async def post(self) -> None:
        session = self.require_lecturer()
        if session is None:
            return
        body = self.get_json_body()
        try:
            csv_text = body.get("csv_text", "")
            if body.get("use_sample_csv"):
                csv_text = (DATA_DIR / "sample_homework_repos.csv").read_text(encoding="utf-8")
            results = await self.ctx.run_blocking(
                self.ctx.llm_service.batch_review_csv,
                csv_text=csv_text,
                submitted_by_email=session.email,
            )
            self.ctx.persist()
            comparison = self.ctx.llm_service.compare_repositories(
                viewer_email=session.email, viewer_role=session.role
            )
            self.write_json({
                "ok": True,
                "added_count": len(results),
                "homework_comparison": comparison,
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AIConfigHandler(BaseAPIHandler):
    """
    POST /api/ai/config — Lecturer-only live configuration of Gemini API Key (and optional GitHub Token).
    Takes effect immediately across Homework Deep Reviews and Lecture Summaries (text/video/audio).
    Raw secrets are never echoed back in responses.
    """

    @staticmethod
    def _mask(raw: str) -> str:
        val = (raw or "").strip()
        if not val:
            return ""
        return f"{val[:4]}...{val[-4:]}" if len(val) >= 10 else "****"

    def post(self) -> None:
        if self.require_lecturer() is None:
            return
        body = self.get_json_body()
        if body.get("clear_gemini_key"):
            self.ctx.llm_service.api_key = ""
        elif "gemini_api_key" in body:
            raw_key = str(body.get("gemini_api_key") or "").strip()
            if len(raw_key) < 10:
                self.write_json(
                    {"ok": False, "error": "מפתח Gemini API נראה קצר מדי או לא תקין."},
                    status=400,
                )
                return
            self.ctx.llm_service.api_key = raw_key

        if body.get("clear_github_token"):
            self.ctx.llm_service.github_token = ""
        elif "github_token" in body:
            raw_gh = str(body.get("github_token") or "").strip()
            if raw_gh:
                self.ctx.llm_service.github_token = raw_gh

        self.write_json({
            "ok": True,
            "ai_status": {
                "gemini_configured": bool(self.ctx.llm_service.api_key),
                "gemini_masked": self._mask(self.ctx.llm_service.api_key),
                "github_token_configured": bool(self.ctx.llm_service.github_token),
            },
        })


class HomeworkExportHandler(BaseAPIHandler):
    def get(self) -> None:
        if self.require_lecturer() is None:
            return
        csv_content = self.ctx.llm_service.export_comparison_csv()
        self.set_header("Content-Type", "text/csv; charset=utf-8")
        self.set_header("Content-Disposition", 'attachment; filename="homework_comparison.csv"')
        self.finish(csv_content.encode("utf-8"))


class NoCacheStaticFileHandler(tornado.web.StaticFileHandler):
    def set_extra_headers(self, path: str) -> None:
        self.set_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.set_header("Pragma", "no-cache")
        self.set_header("Expires", "0")


def create_app(
    ctx: Optional[ApplicationContext] = None,
    surface: str = "classroom",
) -> tornado.web.Application:
    """
    Build a Tornado Application bound to one of three surfaces:
    - surface='classroom': Local classroom/Hotspot listener (Attendance + QR + Roster + Course Modules)
    - surface='public': Local Cloudflare Tunnel listener (Discussion, Polls, Summaries, Homework ONLY;
      all Attendance/Roster routes return 403 and /api/state omits classroom photo, QR, and roster PII).
    - surface='cloud': Hosted 1-URL portal (Render/Railway): Lecturer opens Attendance directly in the
      browser (no local server needed), which pins the Lecturer's outgoing Hotspot NAT IP so students
      on the Lecturer's Hotspot can check in while home/cellular students are blocked (403) from
      attendance but still access Polls, Discussion, Summaries & Homework 24/7.
    """
    if surface not in ("classroom", "public", "cloud", "gateway_cloud"):
        raise ValueError(f"Unsupported surface: {surface!r}")

    if ctx is None:
        env_demo = os.environ.get("SMARTCLASS_DEMO_MODE", "1").strip().lower()
        is_demo = env_demo not in ("0", "false", "no")
        classroom_port = int(os.environ.get("SMARTCLASS_CLASSROOM_PORT", "8000"))
        app_ctx = ApplicationContext(
            initial_open=False,
            db_path=resolve_runtime_db_path(demo_mode=is_demo),
            demo_mode=is_demo,
            classroom_port=classroom_port,
        )
    else:
        app_ctx = ctx

    handler_kwargs = {"ctx": app_ctx, "surface": surface}
    is_public = surface == "public"

    def att_route(pattern: str, classroom_handler: Any) -> tuple[str, Any, Dict[str, Any]]:
        target = PublicAttendanceBlockedHandler if is_public else classroom_handler
        return (pattern, target, handler_kwargs)

    return tornado.web.Application([
        (r"/healthz", HealthCheckHandler, handler_kwargs),
        (r"/api/state", StateHandler, handler_kwargs),
        (r"/api/auth/login", UserLoginHandler, handler_kwargs),
        (r"/api/auth/me", AuthMeHandler, handler_kwargs),
        (r"/api/auth/logout", UserLogoutHandler, handler_kwargs),
        (r"/api/auth/lecturer", LecturerAuthHandler, handler_kwargs),
        att_route(r"/api/roster/upload", RosterUploadHandler),
        att_route(r"/api/roster/add", RosterAddStudentHandler),
        att_route(r"/api/roster/remove", RosterRemoveStudentHandler),
        att_route(r"/api/attendance/start", AttendanceStartHandler),
        att_route(r"/api/attendance/toggle", AttendanceToggleOpenHandler),
        att_route(r"/api/attendance/photo", AttendancePhotoHandler),
        att_route(r"/api/attendance/photo_image", AttendancePhotoImageHandler),
        att_route(r"/api/attendance/redeem_hotspot_ticket", AttendanceRedeemHotspotTicketHandler),
        (r"/api/gateway/download", GatewayDownloadHandler, handler_kwargs),
        att_route(r"/api/attendance/checkin", AttendanceCheckInHandler),
        att_route(r"/api/attendance/revoke", AttendanceRevokeHandler),
        att_route(r"/api/attendance/cancel_self", AttendanceCancelSelfHandler),
        att_route(r"/api/attendance/manual_mark", AttendanceManualMarkHandler),
        att_route(r"/api/attendance/simulate", AttendanceSimulateHandler),
        att_route(r"/api/attendance/export", AttendanceExportHandler),
        (r"/api/comments", CommentsHandler, handler_kwargs),
        (r"/api/comments/upvote", CommentUpvoteHandler, handler_kwargs),
        (r"/api/comments/edit", CommentEditHandler, handler_kwargs),
        (r"/api/comments/delete", CommentDeleteHandler, handler_kwargs),
        (r"/api/comments/resolve", CommentResolveHandler, handler_kwargs),
        (r"/api/polls", PollsHandler, handler_kwargs),
        (r"/api/polls/vote", PollVoteHandler, handler_kwargs),
        (r"/api/polls/toggle_status", PollToggleStatusHandler, handler_kwargs),
        (r"/api/polls/reset", PollResetHandler, handler_kwargs),
        (r"/api/polls/delete", PollDeleteHandler, handler_kwargs),
        (r"/api/video/summarize", VideoSummaryHandler, handler_kwargs),
        (r"/api/video/edit", VideoSummaryEditHandler, handler_kwargs),
        (r"/api/video/delete", VideoSummaryDeleteHandler, handler_kwargs),
        (r"/api/homework/review", HomeworkReviewHandler, handler_kwargs),
        (r"/api/homework/delete", HomeworkDeleteHandler, handler_kwargs),
        (r"/api/homework/batch", HomeworkBatchHandler, handler_kwargs),
        (r"/api/homework/export", HomeworkExportHandler, handler_kwargs),
        (r"/api/ai/config", AIConfigHandler, handler_kwargs),
        (
            r"/(.*)",
            NoCacheStaticFileHandler,
            {"path": str(STATIC_DIR), "default_filename": "index.html"},
        ),
    ])


def create_dual_apps(
    ctx: Optional[ApplicationContext] = None,
) -> tuple[ApplicationContext, tornado.web.Application, tornado.web.Application]:
    """Create both Classroom and Public Tornado applications sharing ONE ApplicationContext & SQLite DB."""
    if ctx is None:
        env_demo = os.environ.get("SMARTCLASS_DEMO_MODE", "1").strip().lower()
        is_demo = env_demo not in ("0", "false", "no")
        classroom_port = int(os.environ.get("SMARTCLASS_CLASSROOM_PORT", "8000"))
        shared_ctx = ApplicationContext(
            initial_open=False,
            db_path=resolve_runtime_db_path(demo_mode=is_demo),
            demo_mode=is_demo,
            classroom_port=classroom_port,
        )
    else:
        shared_ctx = ctx

    classroom_app = create_app(ctx=shared_ctx, surface="classroom")
    public_app = create_app(ctx=shared_ctx, surface="public")
    return shared_ctx, classroom_app, public_app


def resolve_server_config(
    port: Optional[int] = None,
    public_port: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Resolve runtime listener topology from environment variables:
    - SMARTCLASS_SURFACE=public    -> Single cloud listener on 0.0.0.0:$PORT (Render/Railway/Fly.io),
                                      Attendance/Roster blocked (403), Discussion/Polls/Summaries/Homework open 24/7.
    - SMARTCLASS_SURFACE=classroom -> Single classroom listener on 0.0.0.0:$PORT.
    - SMARTCLASS_SURFACE=dual      -> Default local mode: Classroom (:8000) + Public Tunnel Origin (127.0.0.1:8001).
    """
    raw_mode = os.environ.get("SMARTCLASS_SURFACE", "dual").strip().lower()
    mode = raw_mode if raw_mode in ("dual", "public", "classroom", "cloud", "gateway_cloud") else "dual"
    cloud_port_env = os.environ.get("PORT", "").strip()

    if mode in ("public", "classroom", "cloud", "gateway_cloud"):
        bind_port = int(
            port
            if port is not None
            else (cloud_port_env or os.environ.get("SMARTCLASS_PUBLIC_PORT" if mode == "public" else "SMARTCLASS_CLASSROOM_PORT", "8000"))
        )
        bind_host = os.environ.get("SMARTCLASS_BIND_HOST", "0.0.0.0").strip() or "0.0.0.0"
        return {
            "mode": mode,
            "bind_host": bind_host,
            "bind_port": bind_port,
            "classroom_host": bind_host,
            "classroom_port": bind_port,
            "public_host": bind_host,
            "public_port": bind_port,
            "disable_public": False,
        }

    classroom_host = os.environ.get("SMARTCLASS_CLASSROOM_HOST", "0.0.0.0").strip() or "0.0.0.0"
    classroom_port = int(port if port is not None else os.environ.get("SMARTCLASS_CLASSROOM_PORT", "8000"))
    pub_host = os.environ.get("SMARTCLASS_PUBLIC_HOST", "127.0.0.1").strip() or "127.0.0.1"
    pub_port = int(public_port if public_port is not None else os.environ.get("SMARTCLASS_PUBLIC_PORT", "8001"))
    disable_public = os.environ.get("SMARTCLASS_DISABLE_PUBLIC_LISTENER", "0").strip().lower() in ("1", "true", "yes")
    return {
        "mode": "dual",
        "classroom_host": classroom_host,
        "classroom_port": classroom_port,
        "public_host": pub_host,
        "public_port": pub_port,
        "disable_public": disable_public,
    }


def main(
    port: Optional[int] = None,
    public_port: Optional[int] = None,
) -> None:
    cfg = resolve_server_config(port=port, public_port=public_port)
    env_demo = os.environ.get("SMARTCLASS_DEMO_MODE", "1").strip().lower()
    is_demo = env_demo not in ("0", "false", "no")

    shared_ctx = ApplicationContext(
        initial_open=False,
        db_path=resolve_runtime_db_path(demo_mode=is_demo),
        demo_mode=is_demo,
        classroom_port=cfg["classroom_port"],
        load_demo_photo=(cfg["mode"] != "public"),
    )

    if cfg["mode"] in ("public", "classroom", "cloud", "gateway_cloud"):
        single_app = create_app(ctx=shared_ctx, surface=cfg["mode"])
        single_app.listen(cfg["bind_port"], address=cfg["bind_host"])
        print("=" * 72, flush=True)
        print(f"[OK] I2SE Ex2 - KISS Web-Based Teaching Tool is RUNNING ({cfg['mode'].upper()} Cloud Mode)!", flush=True)
        print(f"   * Listening Address        : http://{cfg['bind_host']}:{cfg['bind_port']}", flush=True)
        print(f"   * Health Check Endpoint    : /healthz", flush=True)
        if cfg["mode"] == "public":
            print("   * Attendance / Roster APIs : BLOCKED (403 - Hotspot classroom only)", flush=True)
        elif cfg["mode"] == "cloud":
            print("   * Attendance Mode          : Cloud Hotspot-IP Pinning (pins Lecturer's Hotspot NAT IP)", flush=True)
        elif cfg["mode"] == "gateway_cloud":
            print("   * Attendance Mode          : Option 3 — Local Hotspot Gateway + 24/7 Cloud Portal", flush=True)
        print("=" * 72, flush=True)
        tornado.ioloop.IOLoop.current().start()
        return

    _, classroom_app, public_app = create_dual_apps(ctx=shared_ctx)
    classroom_app.listen(cfg["classroom_port"], address=cfg["classroom_host"])
    if not cfg["disable_public"]:
        public_app.listen(cfg["public_port"], address=cfg["public_host"])

    ips = NetworkGuard.detect_host_lan_ips()
    print("=" * 72, flush=True)
    print("[OK] I2SE Ex2 - KISS Web-Based Teaching Tool is RUNNING (Dual-Surface)!", flush=True)
    print(f"   * Classroom Lecturer Local : http://127.0.0.1:{cfg['classroom_port']}", flush=True)
    print(f"   * Classroom Hotspot (QR)   : http://{ips['hotspot_ip']}:{cfg['classroom_port']}", flush=True)
    print(f"   * Classroom LAN URL        : http://{ips['lan_ip']}:{cfg['classroom_port']}", flush=True)
    if not cfg["disable_public"]:
        print(f"   * Public / Remote Origin   : http://{cfg['public_host']}:{cfg['public_port']} (Attendance blocked -> 403)", flush=True)
        print(f"   * Cloudflare Quick Tunnel  : cloudflared tunnel --url http://{cfg['public_host']}:{cfg['public_port']}", flush=True)
    print("=" * 72, flush=True)
    tornado.ioloop.IOLoop.current().start()


if __name__ == "__main__":
    main()
