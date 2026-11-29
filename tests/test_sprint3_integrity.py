"""Sprint 3 tests: QR session binding, explicit seat selection, same-name IDs, .xlsx import, roster reset, SQLite persistence, and poll validation."""

import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import tornado.testing

from app.main import ApplicationContext, create_app
from app.models import BoundingBox


def build_minimal_xlsx(rows: list[list[str]]) -> bytes:
    """Create a real, standards-compliant Office Open XML (.xlsx) workbook in memory."""
    shared_strings: list[str] = []
    ss_index: dict[str, int] = {}

    def get_ss(val: str) -> int:
        if val not in ss_index:
            ss_index[val] = len(shared_strings)
            shared_strings.append(val)
        return ss_index[val]

    def col_letter(idx: int) -> str:
        res = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(65 + rem) + res
        return res

    sheet_rows_xml = []
    for r_idx, row in enumerate(rows, start=1):
        cells = []
        for c_idx, val in enumerate(row):
            ref = f"{col_letter(c_idx)}{r_idx}"
            s_idx = get_ss(str(val))
            cells.append(f'<c r="{ref}" t="s"><v>{s_idx}</v></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

    ss_items = "".join(f"<si><t>{s}</t></si>" for s in shared_strings)
    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{ss_items}</sst>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData></worksheet>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", shared_xml.encode("utf-8"))
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))
    return buf.getvalue()


class TestSprint3IntegrityAndPersistence(tornado.testing.AsyncHTTPTestCase):
    def get_app(self):
        self.ctx = ApplicationContext(initial_open=False, allow_test_ip_headers=True, db_path=None)
        return create_app(self.ctx)

    def _login(self, first: str, last: str, email: str, passcode: str = "", is_lecturer: bool = False):
        resp = self.fetch(
            "/api/auth/login",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "first_name": first,
                "last_name": last,
                "email": email,
                "passcode": passcode,
                "is_lecturer_login": is_lecturer,
            }),
        )
        data = json.loads(resp.body.decode("utf-8"))
        headers = {"Content-Type": "application/json"}
        if data.get("session_token"):
            headers["Authorization"] = f"Bearer {data['session_token']}"
        return resp.code, data, headers

    def test_stale_qr_session_id_and_token_rejected_after_new_session(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        # Start Session 1
        r1 = self.fetch("/api/attendance/start", method="POST", headers=lec_h, body=json.dumps({}))
        att1 = json.loads(r1.body.decode("utf-8"))["attendance"]
        old_sid, old_tok = att1["session_id"], att1["session_token"]

        # Start Session 2 (invalidates old QR)
        r2 = self.fetch("/api/attendance/start", method="POST", headers=lec_h, body=json.dumps({}))
        att2 = json.loads(r2.body.decode("utf-8"))["attendance"]
        new_sid, new_tok = att2["session_id"], att2["session_token"]
        self.assertNotEqual(old_sid, new_sid)

        # Check-in using old QR session_id/token must be rejected with 400
        r_stale = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({
                "claimed_box_id": 1,
                "session_id": old_sid,
                "session_token": old_tok,
            }),
        )
        self.assertEqual(r_stale.code, 400)

        # Check-in using current Session 2 QR succeeds
        r_valid = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({
                "claimed_box_id": 1,
                "session_id": new_sid,
                "session_token": new_tok,
            }),
        )
        self.assertEqual(r_valid.code, 200)

    def test_explicit_seat_selection_required_when_photo_loaded(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": True}))

        # Attempting to submit without selecting a seat must fail with 400
        r_no_seat = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({"claimed_box_id": None}),
        )
        self.assertEqual(r_no_seat.code, 400)

    def test_seat_collision_persists_as_conflict_after_session_closed(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, s1_h = self._login("עידן", "כהן", "idan@ariel.ac.il")
        _, _, s2_h = self._login("נועה", "לוי", "noa@ariel.ac.il")

        self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": True}))
        sid = self.ctx.attendance_service.session_id
        tok = self.ctx.attendance_service.session_token
        self.assertEqual(
            self.fetch(
                "/api/attendance/checkin",
                method="POST",
                headers=s1_h,
                body=json.dumps({"claimed_box_id": 2, "session_id": sid, "session_token": tok}),
            ).code,
            200,
        )
        self.assertEqual(
            self.fetch(
                "/api/attendance/checkin",
                method="POST",
                headers=s2_h,
                body=json.dumps({"claimed_box_id": 2, "session_id": sid, "session_token": tok}),
            ).code,
            200,
        )

        # Lecturer closes session
        self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": False}))

        # Both students must see my_collision == True even after session close
        for stu_h in (s1_h, s2_h):
            st = json.loads(self.fetch("/api/state", headers=stu_h).body.decode("utf-8"))
            self.assertFalse(st["attendance"]["is_open"])
            self.assertTrue(st["attendance"]["my_collision"])

    def test_same_name_students_with_different_ids_do_not_overwrite_each_other(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        csv_text = (
            "student_id,name,group,email\n"
            "201001,דניאל כהן,קבוצה א,d1@ariel.ac.il\n"
            "201002,דניאל כהן,קבוצה ב,d2@ariel.ac.il\n"
        )
        r_up = self.fetch(
            "/api/roster/upload",
            method="POST",
            headers=lec_h,
            body=json.dumps({"course_name": "קורס שמות זהים", "csv_text": csv_text}),
        )
        self.assertEqual(r_up.code, 200)
        up_data = json.loads(r_up.body.decode("utf-8"))
        self.assertEqual(up_data["roster_count"], 2)

        # Attach 2 detected boxes and open session
        self.ctx.attendance_service.record_photo_headcount(
            count=2,
            boxes=[
                BoundingBox(box_id=1, x1=10, y1=10, x2=50, y2=50),
                BoundingBox(box_id=2, x1=60, y1=10, x2=100, y2=50),
            ],
            auto_open=True,
        )

        _, _, d1_h = self._login("דניאל", "כהן", "d1@ariel.ac.il")
        _, _, d2_h = self._login("דניאל", "כהן", "d2@ariel.ac.il")
        sid = self.ctx.attendance_service.session_id
        tok = self.ctx.attendance_service.session_token

        self.assertEqual(
            self.fetch(
                "/api/attendance/checkin",
                method="POST",
                headers=d1_h,
                body=json.dumps({"claimed_box_id": 1, "session_id": sid, "session_token": tok}),
            ).code,
            200,
        )
        self.assertEqual(
            self.fetch(
                "/api/attendance/checkin",
                method="POST",
                headers=d2_h,
                body=json.dumps({"claimed_box_id": 2, "session_id": sid, "session_token": tok}),
            ).code,
            200,
        )

        csv_out = self.fetch("/api/attendance/export", headers=lec_h).body.decode("utf-8")
        self.assertIn("201001", csv_out)
        self.assertIn("201002", csv_out)
        self.assertEqual(csv_out.count("Present - Verified"), 2)

    def test_roster_switch_closes_session_and_clears_stale_photo_headcount(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": True}))
        old_sid = self.ctx.attendance_service.session_id
        old_tok = self.ctx.attendance_service.session_token
        self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({"claimed_box_id": 1, "session_id": old_sid, "session_token": old_tok}),
        )

        # Switch from 36-student OOP roster to 10-student Algorithms roster
        r_sw = self.fetch(
            "/api/roster/upload",
            method="POST",
            headers=lec_h,
            body=json.dumps({"preset": "algorithms"}),
        )
        self.assertEqual(r_sw.code, 200)
        att = json.loads(r_sw.body.decode("utf-8"))["attendance"]
        self.assertEqual(len(att["roster"]), 10)
        self.assertFalse(att["is_open"])
        self.assertIsNone(att["photo_headcount"])
        self.assertEqual(att["detected_boxes"], [])
        self.assertEqual(att["check_ins"], [])
        self.assertNotEqual(att["session_id"], old_sid)

    def test_xlsx_excel_roster_upload_supported(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        xlsx_bytes = build_minimal_xlsx([
            ["student_id", "name", "group", "email"],
            ["301001", "איתי ברק", "אקסל א", "itai@ariel.ac.il"],
            ["301002", "שירה גל", "אקסל ב", "shira@ariel.ac.il"],
            ["301003", "איתי ברק", "אקסל ב", "itai2@ariel.ac.il"],
        ])
        b64 = base64.b64encode(xlsx_bytes).decode("ascii")

        r = self.fetch(
            "/api/roster/upload",
            method="POST",
            headers=lec_h,
            body=json.dumps({"course_name": "קורס אקסל", "xlsx_b64": b64}),
        )
        self.assertEqual(r.code, 200)
        data = json.loads(r.body.decode("utf-8"))
        self.assertEqual(data["roster_count"], 3)
        ids = {s["student_id"] for s in data["attendance"]["roster"]}
        self.assertEqual(ids, {"301001", "301002", "301003"})

    def test_poll_creation_rejects_duplicate_options(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        r_dup = self.fetch(
            "/api/polls",
            method="POST",
            headers=lec_h,
            body=json.dumps({"question": "בדיקת כפילות?", "options": ["כן", "כן", "לא"]}),
        )
        self.assertEqual(r_dup.code, 400)
        self.assertIn("כפולות", json.loads(r_dup.body.decode("utf-8"))["error"])


class TestSQLitePersistenceAcrossRestart(unittest.TestCase):
    def test_state_persists_across_server_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "teaching_tool.db"

            # Boot #1: mutate roster, attendance, comments, polls, and summaries
            ctx1 = ApplicationContext(initial_open=False, db_path=db_file)
            ctx1.roster_service.load_from_csv_text(
                "student_id,name,group,email\n9001,מאיה שפירא,קבוצה א,maya@ariel.ac.il\n",
                course_name="קורס התמדה SQLite",
            )
            ctx1.attendance_service.reset_for_new_roster()
            ctx1.attendance_service.record_photo_headcount(
                count=1,
                boxes=[BoundingBox(box_id=1, x1=10, y1=10, x2=50, y2=50)],
                auto_open=True,
            )
            ctx1.attendance_service.check_in(
                student_name="מאיה שפירא",
                student_id="9001",
                student_email="maya@ariel.ac.il",
                client_ip="192.168.137.55",
                claimed_box_id=1,
                session_id=ctx1.attendance_service.session_id,
                session_token=ctx1.attendance_service.session_token,
            )
            ctx1.engagement_service.add_comment(
                author="מאיה שפירא",
                author_email="maya@ariel.ac.il",
                text="שאלה שחייבת להישמר אחרי אתחול שרת",
            )
            p = ctx1.engagement_service.create_poll("סקר התמדה?", ["אופציה א", "אופציה ב"])
            ctx1.engagement_service.vote_poll(p.poll_id, "אופציה א", "maya@ariel.ac.il")
            ctx1.llm_service.summarize_transcript(
                title="סיכום שנשמר ב-SQLite",
                transcript_text="הרצאה על בסיסי נתונים והתמדת מידע ב-SQLite.",
            )
            ctx1.persist()

            # Boot #2: completely fresh ApplicationContext loading from the same SQLite DB
            ctx2 = ApplicationContext(initial_open=False, db_path=db_file)
            self.assertEqual(ctx2.roster_service.course_name, "קורס התמדה SQLite")
            self.assertEqual(len(ctx2.roster_service.get_roster()), 1)
            self.assertEqual(ctx2.roster_service.get_roster()[0].student_id, "9001")
            self.assertIn("9001", ctx2.attendance_service.check_ins)
            self.assertTrue(ctx2.attendance_service.is_open)
            self.assertEqual(ctx2.attendance_service.photo_headcount, 1)

            comment_texts = [c["text"] for c in ctx2.engagement_service.list_comments()]
            self.assertIn("שאלה שחייבת להישמר אחרי אתחול שרת", comment_texts)

            active_poll = ctx2.engagement_service.get_active_poll()
            self.assertEqual(active_poll["question"], "סקר התמדה?")
            self.assertEqual(active_poll["votes"]["אופציה א"], 1)

            summary_titles = [s["title"] for s in ctx2.llm_service.list_summaries()]
            self.assertIn("סיכום שנשמר ב-SQLite", summary_titles)


if __name__ == "__main__":
    unittest.main()
