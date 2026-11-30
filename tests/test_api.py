"""End-to-end HTTP REST API integration tests using real server-side sessions (Tornado AsyncHTTPTestCase)."""

import base64
import io
import json
from PIL import Image
import tornado.testing

from app.main import ApplicationContext, create_app


class TestWebTeachingAPI(tornado.testing.AsyncHTTPTestCase):
    def get_app(self):
        self.ctx = ApplicationContext(initial_open=False, allow_test_ip_headers=True)
        # Provide deterministic local repo fetcher for offline API tests
        self.ctx.llm_service._github_fetcher = lambda owner, repo: {
            "default_branch": "main",
            "description": f"Mocked repo {owner}/{repo}",
            "language": "Python",
            "tree_paths": ["README.md", "docs/SRS.md", "app/service.py", "tests/test_service.py"],
            "file_contents": {
                "README.md": "# Project\nOverview of the assignment solution and architecture.",
                "docs/SRS.md": "# Software Requirements Specification\n```mermaid\nclassDiagram\n```",
                "app/service.py": "class HomeworkService:\n    def run(self):\n        return True\n",
                "tests/test_service.py": "def test_run():\n    assert True\n",
            },
        }
        return create_app(self.ctx)

    def _login(self, first_name: str, last_name: str, email: str, passcode: str = "", is_lecturer: bool = False):
        resp = self.fetch(
            "/api/auth/login",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "first_name": first_name,
                "last_name": last_name,
                "email": email,
                "passcode": passcode,
                "is_lecturer_login": is_lecturer,
            }),
        )
        data = json.loads(resp.body.decode("utf-8"))
        token = data.get("session_token", "")
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return resp.code, data, headers

    def test_state_endpoint_starts_with_attendance_closed_until_lecturer_opens(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        resp = self.fetch("/api/state", headers=lec_h)
        self.assertEqual(resp.code, 200)
        payload = json.loads(resp.body.decode("utf-8"))
        self.assertGreaterEqual(payload["attendance"]["photo_headcount"], 30)
        self.assertEqual(len(payload["attendance"]["roster"]), 36)
        self.assertFalse(payload["attendance"]["is_open"])

        # Student trying to check in before lecturer opens session receives 400
        resp_early = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({"claimed_box_id": 1}),
        )
        self.assertEqual(resp_early.code, 400)

    def test_user_login_distinguishes_student_and_lecturer(self) -> None:
        code_s, stu_data, _ = self._login("עידן", "כהן", "idan@ariel.ac.il")
        self.assertEqual(code_s, 200)
        self.assertEqual(stu_data["user"]["role"], "student")
        self.assertEqual(stu_data["user"]["full_name"], "עידן כהן")

        # Lecturer email WITHOUT passcode must be rejected (401)
        code_bad, _, _ = self._login("בועז", "בן משה", "boaz@ariel.ac.il", passcode="")
        self.assertEqual(code_bad, 401)

        # Lecturer email WITH valid passcode succeeds (200)
        code_l, lec_data, _ = self._login("בועז", "בן משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        self.assertEqual(code_l, 200)
        self.assertEqual(lec_data["user"]["role"], "lecturer")

    def test_hotspot_student_checkin_succeeds_after_lecturer_opens_while_remote_blocked(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, idan_h = self._login("עידן", "כהן", "idan@ariel.ac.il")
        _, _, noa_h = self._login("נועה", "לוי", "noa@ariel.ac.il")

        resp_open = self.fetch(
            "/api/attendance/toggle",
            method="POST",
            headers=lec_h,
            body=json.dumps({"is_open": True}),
        )
        self.assertEqual(resp_open.code, 200)

        # 1. Student in class on Hotspot IP (192.168.137.42) with active QR succeeds
        h_hotspot = {**idan_h, "X-Simulated-IP": "192.168.137.42"}
        active_sid = self.ctx.attendance_service.session_id
        active_tok = self.ctx.attendance_service.session_token
        resp_ok = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=h_hotspot,
            body=json.dumps({
                "claimed_box_id": 1,
                "session_id": active_sid,
                "session_token": active_tok,
            }),
        )
        self.assertEqual(resp_ok.code, 200)
        data_ok = json.loads(resp_ok.body.decode("utf-8"))
        self.assertTrue(data_ok["ok"])
        self.assertEqual(data_ok["check_in"]["claimed_box_id"], 1)

        # 2. Student at home / cafeteria (84.108.22.91) is blocked with 403 Forbidden
        h_remote = {**noa_h, "X-Simulated-IP": "84.108.22.91"}
        resp_blocked = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=h_remote,
            body=json.dumps({
                "claimed_box_id": 2,
                "session_id": active_sid,
                "session_token": active_tok,
            }),
        )
        self.assertEqual(resp_blocked.code, 403)
        data_blocked = json.loads(resp_blocked.body.decode("utf-8"))
        self.assertTrue(data_blocked["blocked_by_network_guard"])

    def test_single_like_per_student_enforced_on_comments_api(self) -> None:
        _, _, idan_h = self._login("עידן", "כהן", "idan@ariel.ac.il")
        resp1 = self.fetch(
            "/api/comments/upvote",
            method="POST",
            headers=idan_h,
            body=json.dumps({"comment_id": "CMT-001", "strict": True}),
        )
        self.assertEqual(resp1.code, 200)

        resp2 = self.fetch(
            "/api/comments/upvote",
            method="POST",
            headers=idan_h,
            body=json.dumps({"comment_id": "CMT-001", "strict": True}),
        )
        self.assertEqual(resp2.code, 400)

    def test_remote_student_at_home_can_access_homework_review_and_offline_comments(self) -> None:
        _, _, stu_h = self._login("סטודנט", "מהבית", "home@ariel.ac.il")
        h_remote = {**stu_h, "X-Simulated-IP": "84.108.22.91"}

        resp_hw = self.fetch(
            "/api/homework/review",
            method="POST",
            headers=h_remote,
            body=json.dumps({"repo_url": "https://github.com/home-student/Ex2-Solution"}),
        )
        self.assertEqual(resp_hw.code, 200)

        resp_cmt = self.fetch(
            "/api/comments",
            method="POST",
            headers=h_remote,
            body=json.dumps({"text": "שאלה מהבית לגבי השוואת המטלות", "is_anonymous": False}),
        )
        self.assertEqual(resp_cmt.code, 200)
        self.assertEqual(json.loads(resp_cmt.body.decode("utf-8"))["comment"]["mode"], "offline")

    def test_spreadsheet_csv_export_endpoint(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        resp = self.fetch("/api/attendance/export", headers=lec_h)
        self.assertEqual(resp.code, 200)
        self.assertIn("text/csv", resp.headers.get("Content-Type", ""))
        csv_text = resp.body.decode("utf-8")
        self.assertIn("Student Name", csv_text)
        self.assertIn("עידן כהן", csv_text)

    def test_lecturer_passcode_authentication(self) -> None:
        resp_bad = self.fetch(
            "/api/auth/lecturer",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({"passcode": "wrong"}),
        )
        self.assertEqual(resp_bad.code, 401)

        resp_ok = self.fetch(
            "/api/auth/lecturer",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({"passcode": "1234"}),
        )
        self.assertEqual(resp_ok.code, 200)
        self.assertTrue(json.loads(resp_ok.body.decode("utf-8"))["ok"])

    def test_attendance_cancel_self_revoke_manual_mark_and_roster_remove(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": True}))

        r_chk = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({
                "claimed_box_id": 1,
                "session_id": self.ctx.attendance_service.session_id,
                "session_token": self.ctx.attendance_service.session_token,
            }),
        )
        self.assertEqual(r_chk.code, 200)
        r_cancel = self.fetch(
            "/api/attendance/cancel_self",
            method="POST",
            headers=stu_h,
            body=json.dumps({}),
        )
        self.assertEqual(r_cancel.code, 200)
        self.assertIsNone(json.loads(r_cancel.body.decode("utf-8"))["attendance"]["my_check_in"])

        r_man = self.fetch(
            "/api/attendance/manual_mark",
            method="POST",
            headers=lec_h,
            body=json.dumps({"student_name": "נועה לוי"}),
        )
        self.assertEqual(r_man.code, 200)
        self.assertEqual(json.loads(r_man.body.decode("utf-8"))["attendance"]["validation"]["reported_count"], 1)

        r_rev = self.fetch(
            "/api/attendance/revoke",
            method="POST",
            headers=lec_h,
            body=json.dumps({"student_name": "נועה לוי"}),
        )
        self.assertEqual(r_rev.code, 200)
        self.assertEqual(json.loads(r_rev.body.decode("utf-8"))["attendance"]["validation"]["reported_count"], 0)

        r_forbid = self.fetch("/api/roster/remove", method="POST", headers=stu_h, body=json.dumps({"student_name": "נועה לוי"}))
        self.assertEqual(r_forbid.code, 403)
        r_rem = self.fetch("/api/roster/remove", method="POST", headers=lec_h, body=json.dumps({"student_name": "נועה לוי"}))
        self.assertEqual(r_rem.code, 200)

    def test_comment_edit_and_delete_rbac_enforcement(self) -> None:
        _, _, idan_h = self._login("עידן", "כהן", "idan@ariel.ac.il")
        _, _, noa_h = self._login("נועה", "לוי", "noa@ariel.ac.il")

        r_add = self.fetch(
            "/api/comments",
            method="POST",
            headers=idan_h,
            body=json.dumps({"text": "שאלה מקורית"}),
        )
        cid = json.loads(r_add.body.decode("utf-8"))["comment"]["comment_id"]

        r_noa_del = self.fetch("/api/comments/delete", method="POST", headers=noa_h, body=json.dumps({"comment_id": cid}))
        self.assertEqual(r_noa_del.code, 403)

        r_edit = self.fetch("/api/comments/edit", method="POST", headers=idan_h, body=json.dumps({"comment_id": cid, "text": "שאלה מעודכנת"}))
        self.assertEqual(r_edit.code, 200)
        self.assertTrue(json.loads(r_edit.body.decode("utf-8"))["comment"]["edited"])

        r_del = self.fetch("/api/comments/delete", method="POST", headers=idan_h, body=json.dumps({"comment_id": cid}))
        self.assertEqual(r_del.code, 200)

    def test_poll_lifecycle_lock_reset_and_delete(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        state = json.loads(self.fetch("/api/state", headers=lec_h).body.decode("utf-8"))
        pid = state["active_poll"]["poll_id"]
        opt = state["active_poll"]["options"][0]

        self.assertEqual(self.fetch("/api/polls/vote", method="POST", headers=stu_h, body=json.dumps({"poll_id": pid, "option": opt})).code, 200)
        r_reset = self.fetch("/api/polls/reset", method="POST", headers=lec_h, body=json.dumps({"poll_id": pid}))
        self.assertEqual(r_reset.code, 200)
        self.assertEqual(json.loads(r_reset.body.decode("utf-8"))["active_poll"]["total_votes"], 0)

        r_lock = self.fetch("/api/polls/toggle_status", method="POST", headers=lec_h, body=json.dumps({"poll_id": pid, "activate": False}))
        self.assertEqual(r_lock.code, 200)
        self.assertFalse(json.loads(r_lock.body.decode("utf-8"))["active_poll"]["is_active"])

        r_vote_closed = self.fetch("/api/polls/vote", method="POST", headers=stu_h, body=json.dumps({"poll_id": pid, "option": opt}))
        self.assertEqual(r_vote_closed.code, 400)

        r_del_forbid = self.fetch("/api/polls/delete", method="POST", headers=stu_h, body=json.dumps({"poll_id": pid}))
        self.assertEqual(r_del_forbid.code, 403)
        r_del_ok = self.fetch("/api/polls/delete", method="POST", headers=lec_h, body=json.dumps({"poll_id": pid}))
        self.assertEqual(r_del_ok.code, 200)

    def test_summary_edit_delete_and_homework_batch_delete_export(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        state = json.loads(self.fetch("/api/state", headers=lec_h).body.decode("utf-8"))
        sid = state["summaries"][0]["summary_id"]
        self.assertEqual(self.fetch("/api/video/edit", method="POST", headers=lec_h, body=json.dumps({"summary_id": sid, "title": "כותרת מעודכנת"})).code, 200)
        self.assertEqual(self.fetch("/api/video/delete", method="POST", headers=stu_h, body=json.dumps({"summary_id": sid})).code, 403)
        self.assertEqual(self.fetch("/api/video/delete", method="POST", headers=lec_h, body=json.dumps({"summary_id": sid})).code, 200)

        r_batch = self.fetch("/api/homework/batch", method="POST", headers=lec_h, body=json.dumps({"use_sample_csv": True}))
        self.assertEqual(r_batch.code, 200)

        r_stu_rev = self.fetch("/api/homework/review", method="POST", headers=stu_h, body=json.dumps({"student_name": "עידן", "repo_url": "https://github.com/idan/my-ex2"}))
        self.assertEqual(r_stu_rev.code, 200)
        self.assertEqual(self.fetch("/api/homework/delete", method="POST", headers=stu_h, body=json.dumps({"repo_url": "https://github.com/idan/my-ex2"})).code, 200)

        r_exp = self.fetch("/api/homework/export", headers=lec_h)
        self.assertEqual(r_exp.code, 200)
        self.assertIn("GitHub Repo URL", r_exp.body.decode("utf-8"))

    def test_upload_blank_photo_returns_zero_keeps_session_closed_and_not_matched(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        gray = Image.new("RGB", (800, 600), color=(130, 130, 130))
        buf = io.BytesIO()
        gray.save(buf, format="JPEG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        resp = self.fetch(
            "/api/attendance/photo",
            method="POST",
            headers=lec_h,
            body=json.dumps({"image_b64": f"data:image/jpeg;base64,{b64}"}),
        )
        self.assertEqual(resp.code, 200)
        data = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(data["photo_headcount"], 0)
        self.assertFalse(data["attendance"]["is_open"])
        self.assertFalse(data["attendance"]["validation"]["is_count_matched"])
        self.assertNotIn("100%", data["attendance"]["validation"]["status"])

        r_sim = self.fetch(
            "/api/attendance/simulate",
            method="POST",
            headers=lec_h,
            body=json.dumps({"scenario": "match"}),
        )
        self.assertEqual(r_sim.code, 400)

    def test_lecturer_can_configure_and_clear_gemini_api_key_while_student_blocked(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", is_lecturer=True, passcode="1234")
        _, _, stu_h = self._login("נועה", "לוי", "noa@ariel.ac.il")

        # Student MUST get 403 Forbidden
        r_stu = self.fetch(
            "/api/ai/config",
            method="POST",
            headers=stu_h,
            body=json.dumps({"gemini_api_key": "AIzaStudentAttempt123456"}),
        )
        self.assertEqual(r_stu.code, 403)

        # Lecturer sets key -> 200 OK, masked in /api/state (never echoed raw)
        r_set = self.fetch(
            "/api/ai/config",
            method="POST",
            headers=lec_h,
            body=json.dumps({"gemini_api_key": "AIzaSyDemoTestKey987654"}),
        )
        self.assertEqual(r_set.code, 200)
        body = json.loads(r_set.body.decode("utf-8"))
        self.assertTrue(body["ai_status"]["gemini_configured"])
        self.assertEqual(body["ai_status"]["gemini_masked"], "AIza...7654")
        self.assertNotIn("AIzaSyDemoTestKey987654", r_set.body.decode("utf-8"))

        # Clear key -> returns to static mode
        r_clr = self.fetch(
            "/api/ai/config",
            method="POST",
            headers=lec_h,
            body=json.dumps({"clear_gemini_key": True}),
        )
        self.assertEqual(r_clr.code, 200)
        self.assertFalse(json.loads(r_clr.body.decode("utf-8"))["ai_status"]["gemini_configured"])
