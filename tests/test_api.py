"""End-to-end HTTP REST API integration tests using Tornado AsyncHTTPTestCase."""

import json
import tornado.testing

from app.main import ApplicationContext, create_app


class TestWebTeachingAPI(tornado.testing.AsyncHTTPTestCase):
    def get_app(self):
        self.ctx = ApplicationContext()
        return create_app(self.ctx)

    def test_state_endpoint_returns_initial_classroom_state(self) -> None:
        resp = self.fetch("/api/state")
        self.assertEqual(resp.code, 200)
        payload = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(payload["attendance"]["photo_headcount"], 36)
        self.assertEqual(len(payload["attendance"]["roster"]), 36)

    def test_hotspot_student_checkin_succeeds_while_remote_student_blocked(self) -> None:
        # 1. Student in class on Hotspot (192.168.137.42) succeeds
        body_ok = json.dumps({
            "student_name": "עידן כהן",
            "claimed_box_id": 1,
            "network_mode": "hotspot",
            "simulated_ip": "192.168.137.42",
        })
        resp_ok = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=body_ok,
        )
        self.assertEqual(resp_ok.code, 200)
        data_ok = json.loads(resp_ok.body.decode("utf-8"))
        self.assertTrue(data_ok["ok"])
        self.assertEqual(data_ok["check_in"]["claimed_box_id"], 1)

        # 2. Student at home / cafeteria (84.108.22.91) is blocked with 403 Forbidden
        body_remote = json.dumps({
            "student_name": "נועה לוי",
            "claimed_box_id": 2,
            "network_mode": "remote",
            "simulated_ip": "84.108.22.91",
        })
        resp_blocked = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=body_remote,
        )
        self.assertEqual(resp_blocked.code, 403)
        data_blocked = json.loads(resp_blocked.body.decode("utf-8"))
        self.assertTrue(data_blocked["blocked_by_network_guard"])

    def test_remote_student_at_home_can_access_homework_review_and_offline_comments(self) -> None:
        # Even with X-Simulated-IP = 84.108.22.91 (at home), Homework Review & Offline Comments work!
        hw_body = json.dumps({
            "student_name": "סטודנט מהבית",
            "repo_url": "https://github.com/home-student/Ex2-Solution",
        })
        resp_hw = self.fetch(
            "/api/homework/review",
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Simulated-IP": "84.108.22.91",
            },
            body=hw_body,
        )
        self.assertEqual(resp_hw.code, 200)
        hw_data = json.loads(resp_hw.body.decode("utf-8"))
        self.assertTrue(hw_data["ok"])

        cmt_body = json.dumps({
            "author": "סטודנט מהבית",
            "text": "שאלה מהבית לגבי השוואת המטלות",
            "is_anonymous": False,
            "mode": "offline",
        })
        resp_cmt = self.fetch(
            "/api/comments",
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Simulated-IP": "84.108.22.91",
            },
            body=cmt_body,
        )
        self.assertEqual(resp_cmt.code, 200)

    def test_spreadsheet_csv_export_endpoint(self) -> None:
        resp = self.fetch("/api/attendance/export")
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

