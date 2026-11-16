"""Main Web Application Server (Tornado REST API + Responsive Lecturer/Student UI)."""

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

    def __init__(self) -> None:
        self.network_guard = NetworkGuard()
        self.roster_service = RosterService(course_name="תכנות מונחה עצמים והנדסת תוכנה (OOP)")
        self.headcount_service = HeadcountService()
        self.attendance_service = AttendanceService(
            roster_service=self.roster_service,
            network_guard=self.network_guard,
        )
        self.engagement_service = EngagementService()
        self.llm_service = LLMService()
        self.latest_raw_photo_bytes: bytes = b""
        self._load_initial_demo_assets()

    def _load_initial_demo_assets(self) -> None:
        """Load default dynamic roster CSV and pre-analyze the Ariel classroom photo."""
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
            count, boxes, annotated_bytes = self.headcount_service.detect_and_annotate(raw_bytes)
            b64_img = "data:image/jpeg;base64," + base64.b64encode(raw_bytes).decode("ascii")
            self.attendance_service.record_photo_headcount(
                count=count,
                boxes=boxes,
                annotated_b64=b64_img,
            )


class BaseAPIHandler(tornado.web.RequestHandler):
    """Base JSON handler with CORS and client IP extraction."""

    def initialize(self, ctx: ApplicationContext) -> None:
        self.ctx = ctx

    def set_default_headers(self) -> None:
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Headers", "Content-Type, X-Simulated-IP, X-Network-Mode")
        self.set_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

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


class StateHandler(BaseAPIHandler):
    """GET /api/state — Return complete application state for Lecturer and Student views."""

    def get(self) -> None:
        client_ip = self.get_client_ip()
        host_header = self.request.host or "192.168.137.1:8000"
        base_url = f"{self.request.protocol}://{host_header}/?session={self.ctx.attendance_service.session_id}"
        self.write_json({
            "client_ip": client_ip,
            "is_classroom_network": self.ctx.network_guard.is_classroom_network(client_ip),
            "attendance": self.ctx.attendance_service.get_session_state(base_url=base_url),
            "comments": self.ctx.engagement_service.list_comments(),
            "active_poll": self.ctx.engagement_service.get_active_poll(),
            "polls": self.ctx.engagement_service.list_polls(),
            "summaries": self.ctx.llm_service.list_summaries(),
            "homework_comparison": self.ctx.llm_service.compare_repositories(),
        })


class RosterUploadHandler(BaseAPIHandler):
    """POST /api/roster/upload — Dynamically load any course roster CSV or preset."""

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
                course_name = course_name or "אלגוריתמים ומבני נתונים (10 סטודנטים — רשימה דינמית)"

            students = self.ctx.roster_service.load_from_csv_text(
                csv_text=csv_text,
                course_name=course_name or None,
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
    """POST /api/roster/add — Dynamically add a single student to the active course roster."""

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


class AttendanceStartHandler(BaseAPIHandler):
    """POST /api/attendance/start — Start/reset an attendance session and generate QR code."""

    def post(self) -> None:
        body = self.get_json_body()
        course_name = body.get("course_name", "")
        state = self.ctx.attendance_service.start_session(course_name=course_name)
        self.write_json({"ok": True, "attendance": state})


class AttendancePhotoHandler(BaseAPIHandler):
    """POST /api/attendance/photo — Upload classroom photo & run automated AI headcount."""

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
                    raw_b64 = body["image_b64"].split(",")[-1]
                    image_bytes = base64.b64decode(raw_b64)

            if not image_bytes:
                raise ValueError("לא נבחרה תמונת כיתה להעלאה (No classroom photo provided).")

            count, boxes, _ = self.ctx.headcount_service.detect_and_annotate(image_bytes)
            b64_img = "data:image/jpeg;base64," + base64.b64encode(image_bytes).decode("ascii")
            state = self.ctx.attendance_service.record_photo_headcount(
                count=count,
                boxes=boxes,
                annotated_b64=b64_img,
            )
            self.write_json({
                "ok": True,
                "photo_headcount": count,
                "attendance": state,
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class AttendanceCheckInHandler(BaseAPIHandler):
    """POST /api/attendance/checkin — Student self-report check-in + seat box claim (Hotspot-gated)."""

    def post(self) -> None:
        body = self.get_json_body()
        student_name = body.get("student_name", "")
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


class AttendanceSimulateHandler(BaseAPIHandler):
    """POST /api/attendance/simulate — Demo helper to simulate full matching check-in or seat collision."""

    def post(self) -> None:
        body = self.get_json_body()
        scenario = body.get("scenario", "match")
        roster = self.ctx.roster_service.get_roster()
        target_count = self.ctx.attendance_service.photo_headcount or len(roster)

        self.ctx.attendance_service.check_ins.clear()
        if scenario == "match":
            for idx, student in enumerate(roster[:target_count], start=1):
                self.ctx.attendance_service.check_in(
                    student_name=student.name,
                    client_ip=f"192.168.137.{10 + idx}",
                    claimed_box_id=idx,
                    network_mode="hotspot",
                )
        elif scenario == "collision":
            for idx, student in enumerate(roster[: min(6, len(roster))], start=1):
                # Force two students to claim Seat Box #5
                box_id = 5 if idx in (5, 6) else idx
                self.ctx.attendance_service.check_in(
                    student_name=student.name,
                    client_ip=f"192.168.137.{10 + idx}",
                    claimed_box_id=box_id,
                    network_mode="hotspot",
                )

        self.write_json({
            "ok": True,
            "scenario": scenario,
            "attendance": self.ctx.attendance_service.get_session_state(),
        })


class AttendanceExportHandler(BaseAPIHandler):
    """GET /api/attendance/export — Download verified attendance spreadsheet (.csv)."""

    def get(self) -> None:
        csv_content = self.ctx.attendance_service.export_csv()
        filename = f"attendance_{self.ctx.attendance_service.session_id}.csv"
        self.set_header("Content-Type", "text/csv; charset=utf-8")
        self.set_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.finish(csv_content.encode("utf-8"))


class CommentsHandler(BaseAPIHandler):
    """GET / POST /api/comments — Real-time & offline student comments/suggestions (Feature 2)."""

    def get(self) -> None:
        self.write_json({"ok": True, "comments": self.ctx.engagement_service.list_comments()})

    def post(self) -> None:
        body = self.get_json_body()
        try:
            item = self.ctx.engagement_service.add_comment(
                author=body.get("author", "סטודנט"),
                text=body.get("text", ""),
                is_anonymous=bool(body.get("is_anonymous", False)),
                mode=body.get("mode", "live"),
            )
            self.write_json({
                "ok": True,
                "comment": item.to_dict(),
                "comments": self.ctx.engagement_service.list_comments(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentUpvoteHandler(BaseAPIHandler):
    """POST /api/comments/upvote — +1 upvote a comment."""

    def post(self) -> None:
        body = self.get_json_body()
        try:
            item = self.ctx.engagement_service.upvote_comment(
                comment_id=body.get("comment_id", ""),
                voter_key=body.get("voter_key", ""),
            )
            self.write_json({
                "ok": True,
                "comment": item.to_dict(),
                "comments": self.ctx.engagement_service.list_comments(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class CommentResolveHandler(BaseAPIHandler):
    """POST /api/comments/resolve — Mark a comment resolved by lecturer."""

    def post(self) -> None:
        body = self.get_json_body()
        try:
            item = self.ctx.engagement_service.resolve_comment(
                comment_id=body.get("comment_id", ""),
                lecturer_reply=body.get("lecturer_reply", ""),
            )
            self.write_json({
                "ok": True,
                "comment": item.to_dict(),
                "comments": self.ctx.engagement_service.list_comments(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollsHandler(BaseAPIHandler):
    """POST /api/polls — Create a custom or preset KISS poll inside the web app (Feature 3)."""

    def post(self) -> None:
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
            self.write_json({
                "ok": True,
                "active_poll": poll.to_dict(),
                "polls": self.ctx.engagement_service.list_polls(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class PollVoteHandler(BaseAPIHandler):
    """POST /api/polls/vote — Submit a student vote in the active in-app KISS poll."""

    def post(self) -> None:
        body = self.get_json_body()
        try:
            poll = self.ctx.engagement_service.vote_poll(
                poll_id=body.get("poll_id", ""),
                option=body.get("option", ""),
                voter_key=body.get("voter_key", ""),
            )
            self.write_json({
                "ok": True,
                "active_poll": poll.to_dict(),
                "polls": self.ctx.engagement_service.list_polls(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class VideoSummaryHandler(BaseAPIHandler):
    """POST /api/video/summarize — Generate structured ML/LLM summary for class video transcript (Feature 4)."""

    def post(self) -> None:
        body = self.get_json_body()
        try:
            title = body.get("title", "הרצאה מוקלטת (Zoom / Classroom)")
            transcript_text = body.get("transcript_text", "")
            if body.get("use_sample_transcript"):
                transcript_text = (DATA_DIR / "sample_zoom_transcript.txt").read_text(encoding="utf-8")
            summary = self.ctx.llm_service.summarize_transcript(
                title=title,
                transcript_text=transcript_text,
            )
            self.write_json({
                "ok": True,
                "summary": summary.to_dict(),
                "summaries": self.ctx.llm_service.list_summaries(),
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class HomeworkReviewHandler(BaseAPIHandler):
    """POST /api/homework/review — Deep LLM homework review & peer comparison (Feature 5, open from home!)."""

    def post(self) -> None:
        body = self.get_json_body()
        try:
            review = self.ctx.llm_service.review_repository(
                repo_url=body.get("repo_url", ""),
                student_name=body.get("student_name", ""),
                metadata=body.get("metadata"),
            )
            comparison = self.ctx.llm_service.compare_repositories()
            self.write_json({
                "ok": True,
                "review": review.to_dict(),
                "homework_comparison": comparison,
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=400)


class LecturerAuthHandler(BaseAPIHandler):
    """POST /api/auth/lecturer — Verify lecturer passcode to unlock Lecturer Dashboard."""

    LECTURER_PASSCODES = {"1234", "ariel", "ariel2026", "admin"}

    def post(self) -> None:
        body = self.get_json_body()
        code = str(body.get("passcode", "")).strip().lower()
        if code in self.LECTURER_PASSCODES:
            self.write_json({
                "ok": True,
                "role": "lecturer",
                "token": "LECTURER-AUTH-OK",
            })
        else:
            self.write_json(
                {"ok": False, "error": "קוד מרצה שגוי! (לקוד הדגמה במטלה הקש: 1234)"},
                status=401,
            )


def create_app(ctx: Optional[ApplicationContext] = None) -> tornado.web.Application:
    """Create and configure the Tornado web application instance."""
    app_ctx = ctx or ApplicationContext()
    return tornado.web.Application([
        (r"/api/state", StateHandler, {"ctx": app_ctx}),
        (r"/api/auth/lecturer", LecturerAuthHandler, {"ctx": app_ctx}),
        (r"/api/roster/upload", RosterUploadHandler, {"ctx": app_ctx}),
        (r"/api/roster/add", RosterAddStudentHandler, {"ctx": app_ctx}),
        (r"/api/attendance/start", AttendanceStartHandler, {"ctx": app_ctx}),
        (r"/api/attendance/photo", AttendancePhotoHandler, {"ctx": app_ctx}),
        (r"/api/attendance/checkin", AttendanceCheckInHandler, {"ctx": app_ctx}),
        (r"/api/attendance/simulate", AttendanceSimulateHandler, {"ctx": app_ctx}),
        (r"/api/attendance/export", AttendanceExportHandler, {"ctx": app_ctx}),
        (r"/api/comments", CommentsHandler, {"ctx": app_ctx}),
        (r"/api/comments/upvote", CommentUpvoteHandler, {"ctx": app_ctx}),
        (r"/api/comments/resolve", CommentResolveHandler, {"ctx": app_ctx}),
        (r"/api/polls", PollsHandler, {"ctx": app_ctx}),
        (r"/api/polls/vote", PollVoteHandler, {"ctx": app_ctx}),
        (r"/api/video/summarize", VideoSummaryHandler, {"ctx": app_ctx}),
        (r"/api/homework/review", HomeworkReviewHandler, {"ctx": app_ctx}),
        (
            r"/(.*)",
            tornado.web.StaticFileHandler,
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
