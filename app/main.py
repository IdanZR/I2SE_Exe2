"""Main Web Application Server (Tornado REST API + Executive Academic Teaching Portal)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Dict, Optional

import tornado.ioloop
import tornado.web

from app.attendance_service import AttendanceService
from app.engagement_service import EngagementService
from app.headcount_service import HeadcountService
from app.llm_service import LLMService
from app.network_guard import NetworkAccessError, NetworkGuard
from app.roster_service import RosterService

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
STATIC_DIR = Path(__file__).resolve().parent / "static"


class ApplicationContext:
    """Dependency container holding all domain services for the web application."""

    def __init__(self, initial_open: bool = False) -> None:
        self.network_guard = NetworkGuard()
        self.roster_service = RosterService(course_name="תכנות מונחה עצמים והנדסת תוכנה (OOP)")
        self.headcount_service = HeadcountService()
        self.attendance_service = AttendanceService(
            roster_service=self.roster_service,
            network_guard=self.network_guard,
            initial_open=initial_open,
        )
        self.engagement_service = EngagementService()
        self.llm_service = LLMService()
        self.latest_raw_photo_bytes: bytes = b""
        self._load_initial_demo_assets(initial_open=initial_open)

    def _load_initial_demo_assets(self, initial_open: bool = False) -> None:
        roster_path = DATA_DIR / "sample_roster_oop.csv"
        if roster_path.exists():
            self.roster_service.load_from_csv_text(
                roster_path.read_text(encoding="utf-8"),
                course_name="תכנות מונחה עצמים והנדסת תוכנה (כיתת אריאל)",
            )
        photo_path = DATA_DIR / "classroom_photo.jpg"
        if photo_path.exists():
            raw_bytes = photo_path.read_bytes()
            self.latest_raw_photo_bytes = raw_bytes
            count, boxes, _ = self.headcount_service.detect_and_annotate(raw_bytes)
            b64_img = "data:image/jpeg;base64," + base64.b64encode(raw_bytes).decode("ascii")
            self.attendance_service.record_photo_headcount(
                count=count,
                boxes=boxes,
                annotated_b64=b64_img,
                auto_open=initial_open,
            )


class BaseAPIHandler(tornado.web.RequestHandler):
    """Base JSON handler with CORS, client IP, and RBAC identity extraction."""

    def initialize(self, ctx: ApplicationContext) -> None:
        self.ctx = ctx

    def set_default_headers(self) -> None:
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header(
            "Access-Control-Allow-Headers",
            "Content-Type, X-Simulated-IP, X-Network-Mode, X-User-Email, X-User-Role",
        )
        self.set_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")

    def options(self, *args: Any, **kwargs: Any) -> None:
        self.set_status(204)
        self.finish()

    def get_client_ip(self) -> str:
        sim_ip = self.request.headers.get("X-Simulated-IP", "").strip()
        if sim_ip:
            return sim_ip
        xff = self.request.headers.get("X-Forwarded-For", "").strip()
        if xff:
            return xff.split(",")[0].strip()
        return self.request.remote_ip or "127.0.0.1"

    def get_viewer_email(self) -> str:
        return (
            self.request.headers.get("X-User-Email", "")
            or self.get_argument("viewer_email", default="")
        ).strip().lower()

    def get_viewer_role(self) -> str:
        return (
            self.request.headers.get("X-User-Role", "")
            or self.get_argument("viewer_role", default="student")
        ).strip().lower()

    def require_lecturer(self) -> bool:
        if self.get_viewer_role() != "lecturer":
            self.write_json({"ok": False, "error": "פעולה זו זמינה למרצה הקורס בלבד."}, status=403)
            return False
        return True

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
    LECTURER_EMAILS = {
        "boaz@ariel.ac.il",
        "lecturer@ariel.ac.il",
        "admin@ariel.ac.il",
        "prof@ariel.ac.il",
        "בועז@ariel.ac.il",
    }
    LECTURER_PASSCODES = {"1234", "ariel", "ariel2026", "admin"}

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
        is_lecturer_email = email in self.LECTURER_EMAILS or email.startswith("lecturer@") or email.startswith("boaz@")

        if wants_lecturer or is_lecturer_email:
            if passcode and passcode not in self.LECTURER_PASSCODES:
                self.write_json({"ok": False, "error": "קוד מרצה שגוי (קוד הדגמה: 1234)."}, status=401)
                return
            if wants_lecturer and not is_lecturer_email and passcode not in self.LECTURER_PASSCODES:
                self.write_json(
                    {"ok": False, "error": "כניסת מרצה דורשת אימייל מרצה או קוד אימות תקין (1234)."},
                    status=401,
                )
                return

            self.write_json({
                "ok": True,
                "user": {
                    "first_name": first_name,
                    "last_name": last_name,
                    "full_name": full_name,
                    "email": email,
                    "role": "lecturer",
                    "title": "מרצה הקורס",
                },
            })
            return

        roster_by_name = {s.name: s for s in self.ctx.roster_service.get_roster()}
        if full_name not in roster_by_name:
            student_rec = self.ctx.roster_service.add_student(name=full_name, group="קבוצה א", email=email)
        else:
            student_rec = roster_by_name[full_name]
            student_rec.email = email

        self.write_json({
            "ok": True,
            "user": {
                "first_name": first_name,
                "last_name": last_name,
                "full_name": full_name,
                "email": email,
                "student_id": student_rec.student_id,
                "group": student_rec.group,
                "role": "student",
                "title": f"סטודנט/ית ({student_rec.group})",
            },
        })


class LecturerAuthHandler(BaseAPIHandler):
    LECTURER_PASSCODES = {"1234", "ariel", "ariel2026", "admin"}

    def post(self) -> None:
        body = self.get_json_body()
        code = str(body.get("passcode", "")).strip().lower()
        if code in self.LECTURER_PASSCODES:
            self.write_json({"ok": True, "role": "lecturer", "token": "LECTURER-AUTH-OK"})
        else:
            self.write_json({"ok": False, "error": "קוד מרצה שגוי! (לקוד הדגמה הקש: 1234)"}, status=401)


# =====================================================================
# GLOBAL STATE HANDLER
# =====================================================================

class StateHandler(BaseAPIHandler):
    def get(self) -> None:
        client_ip = self.get_client_ip()
        viewer_email = self.get_viewer_email()
        viewer_role = self.get_viewer_role()
        qr_host_override = self.get_argument("qr_host", default="").strip()
        host_header = self.request.host or ""
        ips = self.ctx.network_guard.detect_host_lan_ips()
        pref_ip = ips.get("preferred_qr_ip", ips["lan_ip"])

        if qr_host_override:
            effective_host = qr_host_override if ":" in qr_host_override else f"{qr_host_override}:8000"
        elif not host_header or host_header.startswith("127.") or host_header.startswith("localhost"):
            effective_host = f"{pref_ip}:8000"
        else:
            effective_host = host_header

        base_url = f"{self.request.protocol}://{effective_host}/?session={self.ctx.attendance_service.session_id}"
        self.write_json({
            "client_ip": client_ip,
            "is_classroom_network": self.ctx.network_guard.is_classroom_network(client_ip),
            "attendance": self.ctx.attendance_service.get_session_state(base_url=base_url),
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


# =====================================================================
# MODULE 1: ROSTER & ATTENDANCE HANDLERS
# =====================================================================

class RosterUploadHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        preset = body.get("preset", "").strip()
        course_name = body.get("course_name", "").strip()
        csv_text = body.get("csv_text", "")
        try:
            if preset == "oop":
                csv_text = (DATA_DIR / "sample_roster_oop.csv").read_text(encoding="utf-8")
                course_name = course_name or "תכנות מונחה עצמים והנדסת תוכנה (36 סטודנטים)"
            elif preset == "algorithms":
                csv_text = (DATA_DIR / "sample_roster_algorithms.csv").read_text(encoding="utf-8")
                course_name = course_name or "אלגוריתמים ומבני נתונים (10 סטודנטים)"

            students = self.ctx.roster_service.load_from_csv_text(
                csv_text=csv_text, course_name=course_name or None
            )
            self.ctx.attendance_service.check_ins.clear()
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
        body = self.get_json_body()
        try:
            record = self.ctx.roster_service.add_student(
                name=body.get("name", ""),
                student_id=body.get("student_id", ""),
                group=body.get("group", "Main"),
                email=body.get("email", ""),
            )
            self.write_json({
                "ok": True,
                "student": record.to_dict(),
                "attendance": self.ctx.attendance_service.get_session_state(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class RosterRemoveStudentHandler(BaseAPIHandler):
    """POST /api/roster/remove — Lecturer removes a student from the active dynamic roster."""

    def post(self) -> None:
        if not self.require_lecturer():
            return
        body = self.get_json_body()
        name = body.get("student_name", "")
        removed = self.ctx.attendance_service.remove_student_and_checkin(name)
        if not removed:
            self.write_json({"ok": False, "error": "הסטודנט לא נמצא ברשימה."}, status=404)
            return
        self.write_json({
            "ok": True,
            "attendance": self.ctx.attendance_service.get_session_state(),
        })


class AttendanceStartHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        course_name = body.get("course_name", "")
        state = self.ctx.attendance_service.start_session(course_name=course_name)
        self.write_json({"ok": True, "attendance": state})


class AttendanceToggleOpenHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        target = bool(body["is_open"]) if "is_open" in body else (not self.ctx.attendance_service.is_open)
        state = self.ctx.attendance_service.set_session_open(target)
        self.write_json({"ok": True, "is_open": state["is_open"], "attendance": state})


class AttendancePhotoHandler(BaseAPIHandler):
    def post(self) -> None:
        try:
            image_bytes: Optional[bytes] = None
            if "photo" in self.request.files and self.request.files["photo"]:
                image_bytes = self.request.files["photo"][0]["body"]
            else:
                body = self.get_json_body()
                if body.get("use_demo_photo"):
                    image_bytes = (DATA_DIR / "classroom_photo.jpg").read_bytes()
                elif body.get("image_b64"):
                    image_bytes = base64.b64decode(body["image_b64"].split(",")[-1])

            if not image_bytes:
                raise ValueError("לא נבחרה תמונת כיתה להעלאה.")

            count, boxes, _ = self.ctx.headcount_service.detect_and_annotate(image_bytes)
            b64_img = "data:image/jpeg;base64," + base64.b64encode(image_bytes).decode("ascii")
            state = self.ctx.attendance_service.record_photo_headcount(
                count=count, boxes=boxes, annotated_b64=b64_img, auto_open=True
            )
            self.write_json({"ok": True, "photo_headcount": count, "attendance": state})
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendanceCheckInHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        student_name = body.get("student_name", "")
        student_email = body.get("student_email", "") or self.get_viewer_email()
        claimed_box_id = body.get("claimed_box_id")
        network_mode = body.get("network_mode", "auto")
        client_ip = body.get("simulated_ip") or self.get_client_ip()

        try:
            box_num = int(claimed_box_id) if claimed_box_id not in (None, "", 0, "0") else None
            record = self.ctx.attendance_service.check_in(
                student_name=student_name,
                client_ip=client_ip,
                claimed_box_id=box_num,
                network_mode=network_mode,
                student_email=student_email,
            )
            self.write_json({
                "ok": True,
                "check_in": record.to_dict(),
                "attendance": self.ctx.attendance_service.get_session_state(),
            })
        except NetworkAccessError as net_err:
            self.write_json({
                "ok": False,
                "blocked_by_network_guard": True,
                "error": str(net_err),
                "attendance": self.ctx.attendance_service.get_session_state(),
            }, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendanceRevokeHandler(BaseAPIHandler):
    """POST /api/attendance/revoke — Lecturer revokes a student's check-in."""

    def post(self) -> None:
        if not self.require_lecturer():
            return
        body = self.get_json_body()
        name = body.get("student_name", "")
        revoked = self.ctx.attendance_service.revoke_check_in(name)
        if not revoked:
            self.write_json({"ok": False, "error": "לא נמצא דיווח נוכחות עבור סטודנט זה."}, status=404)
            return
        self.write_json({
            "ok": True,
            "attendance": self.ctx.attendance_service.get_session_state(),
        })


class AttendanceCancelSelfHandler(BaseAPIHandler):
    """POST /api/attendance/cancel_self — Student cancels their own check-in while session is open."""

    def post(self) -> None:
        body = self.get_json_body()
        student_name = body.get("student_name", "")
        student_email = body.get("student_email", "") or self.get_viewer_email()
        try:
            canceled = self.ctx.attendance_service.cancel_self_check_in(
                student_name=student_name, student_email=student_email
            )
            if not canceled:
                self.write_json({"ok": False, "error": "לא קיים דיווח נוכחות פעיל לביטול."}, status=404)
                return
            self.write_json({
                "ok": True,
                "attendance": self.ctx.attendance_service.get_session_state(),
            })
        except PermissionError as perm_err:
            self.write_json({"ok": False, "error": str(perm_err)}, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendanceManualMarkHandler(BaseAPIHandler):
    """POST /api/attendance/manual_mark — Lecturer manually marks a student as present."""

    def post(self) -> None:
        if not self.require_lecturer():
            return
        body = self.get_json_body()
        try:
            rec = self.ctx.attendance_service.manual_mark_present(
                student_name=body.get("student_name", ""),
                claimed_box_id=body.get("claimed_box_id"),
            )
            self.write_json({
                "ok": True,
                "check_in": rec.to_dict(),
                "attendance": self.ctx.attendance_service.get_session_state(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendanceSimulateHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        scenario = body.get("scenario", "match")
        roster = self.ctx.roster_service.get_roster()
        target_count = self.ctx.attendance_service.photo_headcount or len(roster)

        self.ctx.attendance_service.set_session_open(True)
        self.ctx.attendance_service.check_ins.clear()
        if scenario == "match":
            for idx, student in enumerate(roster[:target_count], start=1):
                self.ctx.attendance_service.check_in(
                    student_name=student.name,
                    client_ip=f"192.168.137.{10 + idx}",
                    claimed_box_id=idx,
                    network_mode="hotspot",
                    student_email=student.email,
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
                )

        self.write_json({
            "ok": True,
            "scenario": scenario,
            "attendance": self.ctx.attendance_service.get_session_state(),
        })


class AttendanceExportHandler(BaseAPIHandler):
    def get(self) -> None:
        csv_content = self.ctx.attendance_service.export_csv()
        filename = f"attendance_{self.ctx.attendance_service.session_id}.csv"
        self.set_header("Content-Type", "text/csv; charset=utf-8")
        self.set_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.finish(csv_content.encode("utf-8"))


# =====================================================================
# MODULE 2: CLASSROOM Q&A FORUM HANDLERS (FULL CRUD + RBAC)
# =====================================================================

class CommentsHandler(BaseAPIHandler):
    def get(self) -> None:
        self.write_json({
            "ok": True,
            "comments": self.ctx.engagement_service.list_comments(
                viewer_email=self.get_viewer_email(), viewer_role=self.get_viewer_role()
            ),
        })

    def post(self) -> None:
        body = self.get_json_body()
        viewer_email = body.get("author_email", "") or self.get_viewer_email()
        viewer_role = self.get_viewer_role()
        try:
            item = self.ctx.engagement_service.add_comment(
                author=body.get("author", "סטודנט"),
                author_email=viewer_email,
                text=body.get("text", ""),
                category=body.get("category", "שאלה על החומר"),
                is_anonymous=bool(body.get("is_anonymous", False)),
                mode=body.get("mode", "live"),
            )
            self.write_json({
                "ok": True,
                "comment": item.to_dict(viewer_email=viewer_email, viewer_role=viewer_role),
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=viewer_email, viewer_role=viewer_role
                ),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentUpvoteHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        voter_key = (body.get("voter_key", "") or self.get_viewer_email()).strip().lower()
        viewer_role = self.get_viewer_role()
        toggle = not bool(body.get("strict", False))
        try:
            item = self.ctx.engagement_service.upvote_comment(
                comment_id=body.get("comment_id", ""),
                voter_key=voter_key,
                toggle=toggle,
            )
            self.write_json({
                "ok": True,
                "comment": item.to_dict(viewer_email=voter_key, viewer_role=viewer_role),
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=voter_key, viewer_role=viewer_role
                ),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentEditHandler(BaseAPIHandler):
    """POST /api/comments/edit — Author or Lecturer edits a question."""

    def post(self) -> None:
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        viewer_role = self.get_viewer_role()
        try:
            item = self.ctx.engagement_service.edit_comment(
                comment_id=body.get("comment_id", ""),
                new_text=body.get("text", ""),
                new_category=body.get("category"),
                requester_email=viewer_email,
                requester_role=viewer_role,
            )
            self.write_json({
                "ok": True,
                "comment": item.to_dict(viewer_email=viewer_email, viewer_role=viewer_role),
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=viewer_email, viewer_role=viewer_role
                ),
            })
        except PermissionError as perm_err:
            self.write_json({"ok": False, "error": str(perm_err)}, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentDeleteHandler(BaseAPIHandler):
    """POST /api/comments/delete — Author or Lecturer deletes a question."""

    def post(self) -> None:
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        viewer_role = self.get_viewer_role()
        try:
            self.ctx.engagement_service.delete_comment(
                comment_id=body.get("comment_id", ""),
                requester_email=viewer_email,
                requester_role=viewer_role,
            )
            self.write_json({
                "ok": True,
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=viewer_email, viewer_role=viewer_role
                ),
            })
        except PermissionError as perm_err:
            self.write_json({"ok": False, "error": str(perm_err)}, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentResolveHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        viewer_role = self.get_viewer_role()
        try:
            item = self.ctx.engagement_service.resolve_comment(
                comment_id=body.get("comment_id", ""),
                lecturer_reply=body.get("lecturer_reply", ""),
                toggle_pin=bool(body.get("toggle_pin", False)),
                clear_reply=bool(body.get("clear_reply", False)),
            )
            self.write_json({
                "ok": True,
                "comment": item.to_dict(viewer_email=viewer_email, viewer_role=viewer_role),
                "comments": self.ctx.engagement_service.list_comments(
                    viewer_email=viewer_email, viewer_role=viewer_role
                ),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


# =====================================================================
# MODULE 3: LIVE POLLS HANDLERS (FULL LIFECYCLE)
# =====================================================================

class PollsHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        preset_key = body.get("preset_key", "").strip()
        viewer_email = self.get_viewer_email()
        try:
            if preset_key:
                poll = self.ctx.engagement_service.create_preset_poll(preset_key)
            else:
                poll = self.ctx.engagement_service.create_poll(
                    question=body.get("question", ""),
                    options=body.get("options", []),
                )
            self.write_json({
                "ok": True,
                "active_poll": poll.to_dict(viewer_email=viewer_email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=viewer_email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollVoteHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        voter_key = (body.get("voter_key", "") or self.get_viewer_email()).strip().lower()
        option = None if body.get("cancel") else body.get("option", "")
        try:
            poll = self.ctx.engagement_service.vote_poll(
                poll_id=body.get("poll_id", ""),
                option=option,
                voter_key=voter_key,
                allow_toggle_or_change=True,
            )
            self.write_json({
                "ok": True,
                "active_poll": poll.to_dict(viewer_email=voter_key),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=voter_key),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollToggleStatusHandler(BaseAPIHandler):
    """POST /api/polls/toggle_status — Lecturer locks/closes or reopens/reactivates a poll."""

    def post(self) -> None:
        if not self.require_lecturer():
            return
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        try:
            activate = body.get("activate") if "activate" in body else None
            self.ctx.engagement_service.toggle_poll_status(
                poll_id=body.get("poll_id", ""), activate=activate
            )
            self.write_json({
                "ok": True,
                "active_poll": self.ctx.engagement_service.get_active_poll(viewer_email=viewer_email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=viewer_email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollResetHandler(BaseAPIHandler):
    """POST /api/polls/reset — Lecturer resets all votes on a poll to zero."""

    def post(self) -> None:
        if not self.require_lecturer():
            return
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        try:
            self.ctx.engagement_service.reset_poll_votes(poll_id=body.get("poll_id", ""))
            self.write_json({
                "ok": True,
                "active_poll": self.ctx.engagement_service.get_active_poll(viewer_email=viewer_email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=viewer_email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollDeleteHandler(BaseAPIHandler):
    """POST /api/polls/delete — Lecturer permanently deletes a poll."""

    def post(self) -> None:
        if not self.require_lecturer():
            return
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        try:
            self.ctx.engagement_service.delete_poll(poll_id=body.get("poll_id", ""))
            self.write_json({
                "ok": True,
                "active_poll": self.ctx.engagement_service.get_active_poll(viewer_email=viewer_email),
                "polls": self.ctx.engagement_service.list_polls(viewer_email=viewer_email),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


# =====================================================================
# MODULE 4: LECTURE SUMMARIES HANDLERS (CREATE, EDIT, DELETE)
# =====================================================================

class VideoSummaryHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        try:
            title = body.get("title", "הרצאה מוקלטת (Zoom / Classroom)")
            transcript_text = body.get("transcript_text", "")
            if body.get("use_sample_transcript"):
                transcript_text = (DATA_DIR / "sample_zoom_transcript.txt").read_text(encoding="utf-8")
            summary = self.ctx.llm_service.summarize_transcript(
                title=title, transcript_text=transcript_text
            )
            self.write_json({
                "ok": True,
                "summary": summary.to_dict(),
                "summaries": self.ctx.llm_service.list_summaries(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class VideoSummaryEditHandler(BaseAPIHandler):
    """POST /api/video/edit — Lecturer edits an existing AI lecture summary."""

    def post(self) -> None:
        if not self.require_lecturer():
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
            self.write_json({
                "ok": True,
                "summary": summary.to_dict(),
                "summaries": self.ctx.llm_service.list_summaries(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class VideoSummaryDeleteHandler(BaseAPIHandler):
    """POST /api/video/delete — Lecturer deletes a lecture summary."""

    def post(self) -> None:
        if not self.require_lecturer():
            return
        body = self.get_json_body()
        try:
            self.ctx.llm_service.delete_summary(summary_id=body.get("summary_id", ""))
            self.write_json({"ok": True, "summaries": self.ctx.llm_service.list_summaries()})
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


# =====================================================================
# MODULE 5: HOMEWORK DEEP REVIEW & COHORT COMPARISON (CRUD + BATCH + EXPORT)
# =====================================================================

class HomeworkReviewHandler(BaseAPIHandler):
    def post(self) -> None:
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        viewer_role = self.get_viewer_role()
        try:
            review = self.ctx.llm_service.review_repository(
                repo_url=body.get("repo_url", ""),
                student_name=body.get("student_name", ""),
                metadata=body.get("metadata"),
                submitted_by_email=viewer_email,
            )
            comparison = self.ctx.llm_service.compare_repositories(
                viewer_email=viewer_email, viewer_role=viewer_role
            )
            self.write_json({
                "ok": True,
                "review": review.to_dict(viewer_email=viewer_email, viewer_role=viewer_role),
                "homework_comparison": comparison,
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class HomeworkDeleteHandler(BaseAPIHandler):
    """POST /api/homework/delete — Owner student or Lecturer removes a repo review."""

    def post(self) -> None:
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        viewer_role = self.get_viewer_role()
        try:
            self.ctx.llm_service.delete_review(
                repo_url=body.get("repo_url", ""),
                requester_email=viewer_email,
                requester_role=viewer_role,
            )
            comparison = self.ctx.llm_service.compare_repositories(
                viewer_email=viewer_email, viewer_role=viewer_role
            )
            self.write_json({"ok": True, "homework_comparison": comparison})
        except PermissionError as perm_err:
            self.write_json({"ok": False, "error": str(perm_err)}, status=403)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class HomeworkBatchHandler(BaseAPIHandler):
    """POST /api/homework/batch — Lecturer batch-analyzes a CSV list of student repositories."""

    def post(self) -> None:
        if not self.require_lecturer():
            return
        body = self.get_json_body()
        viewer_email = self.get_viewer_email()
        viewer_role = self.get_viewer_role()
        try:
            csv_text = body.get("csv_text", "")
            if body.get("use_sample_csv"):
                csv_text = (DATA_DIR / "sample_homework_repos.csv").read_text(encoding="utf-8")
            results = self.ctx.llm_service.batch_review_csv(
                csv_text=csv_text, submitted_by_email=viewer_email
            )
            comparison = self.ctx.llm_service.compare_repositories(
                viewer_email=viewer_email, viewer_role=viewer_role
            )
            self.write_json({
                "ok": True,
                "added_count": len(results),
                "homework_comparison": comparison,
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class HomeworkExportHandler(BaseAPIHandler):
    """GET /api/homework/export — Download ranked homework comparison CSV."""

    def get(self) -> None:
        csv_content = self.ctx.llm_service.export_comparison_csv()
        self.set_header("Content-Type", "text/csv; charset=utf-8")
        self.set_header("Content-Disposition", 'attachment; filename="homework_comparison.csv"')
        self.finish(csv_content.encode("utf-8"))


class NoCacheStaticFileHandler(tornado.web.StaticFileHandler):
    def set_extra_headers(self, path: str) -> None:
        self.set_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.set_header("Pragma", "no-cache")
        self.set_header("Expires", "0")


def create_app(ctx: Optional[ApplicationContext] = None) -> tornado.web.Application:
    app_ctx = ctx or ApplicationContext(initial_open=False)
    return tornado.web.Application([
        (r"/api/state", StateHandler, {"ctx": app_ctx}),
        (r"/api/auth/login", UserLoginHandler, {"ctx": app_ctx}),
        (r"/api/auth/lecturer", LecturerAuthHandler, {"ctx": app_ctx}),
        (r"/api/roster/upload", RosterUploadHandler, {"ctx": app_ctx}),
        (r"/api/roster/add", RosterAddStudentHandler, {"ctx": app_ctx}),
        (r"/api/roster/remove", RosterRemoveStudentHandler, {"ctx": app_ctx}),
        (r"/api/attendance/start", AttendanceStartHandler, {"ctx": app_ctx}),
        (r"/api/attendance/toggle", AttendanceToggleOpenHandler, {"ctx": app_ctx}),
        (r"/api/attendance/photo", AttendancePhotoHandler, {"ctx": app_ctx}),
        (r"/api/attendance/checkin", AttendanceCheckInHandler, {"ctx": app_ctx}),
        (r"/api/attendance/revoke", AttendanceRevokeHandler, {"ctx": app_ctx}),
        (r"/api/attendance/cancel_self", AttendanceCancelSelfHandler, {"ctx": app_ctx}),
        (r"/api/attendance/manual_mark", AttendanceManualMarkHandler, {"ctx": app_ctx}),
        (r"/api/attendance/simulate", AttendanceSimulateHandler, {"ctx": app_ctx}),
        (r"/api/attendance/export", AttendanceExportHandler, {"ctx": app_ctx}),
        (r"/api/comments", CommentsHandler, {"ctx": app_ctx}),
        (r"/api/comments/upvote", CommentUpvoteHandler, {"ctx": app_ctx}),
        (r"/api/comments/edit", CommentEditHandler, {"ctx": app_ctx}),
        (r"/api/comments/delete", CommentDeleteHandler, {"ctx": app_ctx}),
        (r"/api/comments/resolve", CommentResolveHandler, {"ctx": app_ctx}),
        (r"/api/polls", PollsHandler, {"ctx": app_ctx}),
        (r"/api/polls/vote", PollVoteHandler, {"ctx": app_ctx}),
        (r"/api/polls/toggle_status", PollToggleStatusHandler, {"ctx": app_ctx}),
        (r"/api/polls/reset", PollResetHandler, {"ctx": app_ctx}),
        (r"/api/polls/delete", PollDeleteHandler, {"ctx": app_ctx}),
        (r"/api/video/summarize", VideoSummaryHandler, {"ctx": app_ctx}),
        (r"/api/video/edit", VideoSummaryEditHandler, {"ctx": app_ctx}),
        (r"/api/video/delete", VideoSummaryDeleteHandler, {"ctx": app_ctx}),
        (r"/api/homework/review", HomeworkReviewHandler, {"ctx": app_ctx}),
        (r"/api/homework/delete", HomeworkDeleteHandler, {"ctx": app_ctx}),
        (r"/api/homework/batch", HomeworkBatchHandler, {"ctx": app_ctx}),
        (r"/api/homework/export", HomeworkExportHandler, {"ctx": app_ctx}),
        (
            r"/(.*)",
            NoCacheStaticFileHandler,
            {"path": str(STATIC_DIR), "default_filename": "index.html"},
        ),
    ])


def main(port: int = 8000) -> None:
    app = create_app()
    app.listen(port, address="0.0.0.0")
    ips = NetworkGuard.detect_host_lan_ips()
    print("=" * 68, flush=True)
    print("[OK] I2SE Ex2 - KISS Web-Based Teaching Tool is RUNNING!", flush=True)
    print(f"   * Local Lecturer Dashboard : http://127.0.0.1:{port}", flush=True)
    print(f"   * Classroom Hotspot URL    : http://{ips['hotspot_ip']}:{port}", flush=True)
    print(f"   * Local Network URL        : http://{ips['lan_ip']}:{port}", flush=True)
    print("=" * 68, flush=True)
    tornado.ioloop.IOLoop.current().start()


if __name__ == "__main__":
    main()
