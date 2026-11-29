"""Sprint 8 hardening tests: Custom passcode exclusivity, login/roster separation, mandatory QR token, and production mode."""

import json
import os
import unittest
from unittest.mock import patch

import tornado.testing

from app.main import ApplicationContext, create_app


class TestSprint8AuthRosterAndQRHardening(tornado.testing.AsyncHTTPTestCase):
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

    def test_custom_lecturer_passcode_disables_all_builtin_demo_codes(self) -> None:
        with patch.dict(os.environ, {"LECTURER_PASSCODE": "CustomAriel99"}):
            for built_in in ("1234", "ariel", "ariel2026", "admin"):
                code, _, _ = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode=built_in, is_lecturer=True)
                self.assertEqual(code, 401, f"Built-in code {built_in!r} must be rejected when custom passcode is set")

            code_ok, data_ok, _ = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="CustomAriel99", is_lecturer=True)
            self.assertEqual(code_ok, 200)
            self.assertEqual(data_ok["user"]["role"], "lecturer")

    def test_student_login_never_auto_enrolls_into_course_roster_and_blocks_stranger_checkin(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        before_count = len(self.ctx.roster_service.get_roster())

        # New guest student logs in — MUST NOT modify official course roster
        code, guest_data, guest_h = self._login("אורח", "חיצוני", "guest.stranger@example.com")
        self.assertEqual(code, 200)
        self.assertFalse(guest_data["user"]["in_roster"])
        self.assertEqual(len(self.ctx.roster_service.get_roster()), before_count)

        # Open attendance and try checking in as the unlisted guest -> 403 Forbidden
        self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": True}))
        r_chk = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=guest_h,
            body=json.dumps({
                "claimed_box_id": 1,
                "session_id": self.ctx.attendance_service.session_id,
                "session_token": self.ctx.attendance_service.session_token,
            }),
        )
        self.assertEqual(r_chk.code, 403)
        self.assertTrue(json.loads(r_chk.body.decode("utf-8")).get("not_in_roster"))

        # Guest can still post a course question (features 2-5 remain accessible)
        r_cmt = self.fetch(
            "/api/comments",
            method="POST",
            headers=guest_h,
            body=json.dumps({"text": "שאלת אורח על הקורס"}),
        )
        self.assertEqual(r_cmt.code, 200)

    def test_checkin_strictly_requires_active_qr_session_id_and_token(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": True}))

        # Omitting session_id / session_token completely must be rejected (400)
        r_missing = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({"claimed_box_id": 1}),
        )
        self.assertEqual(r_missing.code, 400)

        # Sending wrong token must be rejected (400)
        r_wrong = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({
                "claimed_box_id": 1,
                "session_id": self.ctx.attendance_service.session_id,
                "session_token": "WRONG999",
            }),
        )
        self.assertEqual(r_wrong.code, 400)

        # Sending active QR session_id + session_token succeeds (200)
        r_ok = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_h,
            body=json.dumps({
                "claimed_box_id": 1,
                "session_id": self.ctx.attendance_service.session_id,
                "session_token": self.ctx.attendance_service.session_token,
            }),
        )
        self.assertEqual(r_ok.code, 200)


class TestSprint8ProductionCleanMode(tornado.testing.AsyncHTTPTestCase):
    def get_app(self):
        self.ctx = ApplicationContext(initial_open=False, db_path=None, demo_mode=False)
        return create_app(self.ctx)

    def test_production_mode_starts_clean_blocks_demo_passcode_and_disables_simulate(self) -> None:
        # Zero demo data loaded
        self.assertEqual(len(self.ctx.roster_service.get_roster()), 0)
        self.assertIsNone(self.ctx.attendance_service.photo_headcount)
        self.assertEqual(len(self.ctx.engagement_service.list_comments()), 0)
        self.assertEqual(len(self.ctx.llm_service.list_summaries()), 0)
        self.assertEqual(self.ctx.llm_service.compare_repositories()["count"], 0)

        # Default demo code '1234' rejected when LECTURER_PASSCODE is unset in production mode
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LECTURER_PASSCODE", None)
            r_no_pass = self.fetch(
                "/api/auth/login",
                method="POST",
                headers={"Content-Type": "application/json"},
                body=json.dumps({
                    "first_name": "בועז",
                    "last_name": "בן-משה",
                    "email": "boaz@ariel.ac.il",
                    "passcode": "1234",
                    "is_lecturer_login": True,
                }),
            )
            self.assertEqual(r_no_pass.code, 401)

        # With explicit LECTURER_PASSCODE, lecturer logs in, and /api/attendance/simulate is disabled (403)
        with patch.dict(os.environ, {"LECTURER_PASSCODE": "ProdOnly77"}):
            r_login = self.fetch(
                "/api/auth/login",
                method="POST",
                headers={"Content-Type": "application/json"},
                body=json.dumps({
                    "first_name": "בועז",
                    "last_name": "בן-משה",
                    "email": "boaz@ariel.ac.il",
                    "passcode": "ProdOnly77",
                    "is_lecturer_login": True,
                }),
            )
            self.assertEqual(r_login.code, 200)
            tok = json.loads(r_login.body.decode("utf-8"))["session_token"]
            r_sim = self.fetch(
                "/api/attendance/simulate",
                method="POST",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"},
                body=json.dumps({"scenario": "match"}),
            )
            self.assertEqual(r_sim.code, 403)

    def test_runtime_db_path_isolates_clean_prod_mode_from_demo_db(self) -> None:
        from app.main import resolve_runtime_db_path

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SMARTCLASS_DB_PATH", None)
            demo_db = resolve_runtime_db_path(demo_mode=True)
            prod_db = resolve_runtime_db_path(demo_mode=False)
            self.assertNotEqual(demo_db, prod_db)
            self.assertEqual(prod_db.name, "teaching_tool_prod.db")

        with patch.dict(os.environ, {"SMARTCLASS_DB_PATH": "custom_course.db"}):
            self.assertEqual(resolve_runtime_db_path(demo_mode=False).name, "custom_course.db")


if __name__ == "__main__":
    unittest.main()
