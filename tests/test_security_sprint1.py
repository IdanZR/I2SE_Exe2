"""Sprint 1 Security, RBAC, Privacy & Payload-Slimming Verification Tests."""

import json
import tornado.testing

from app.main import ApplicationContext, create_app


class TestSprint1SecurityAndPrivacy(tornado.testing.AsyncHTTPTestCase):
    def get_app(self):
        # Production mode: allow_test_ip_headers=False (never trust client IP spoofing headers)
        self.ctx = ApplicationContext(initial_open=False, allow_test_ip_headers=False)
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

    def test_unauthenticated_requests_rejected_with_401(self) -> None:
        self.assertEqual(self.fetch("/api/state").code, 401)
        self.assertEqual(self.fetch("/api/attendance/photo_image").code, 401)
        self.assertEqual(self.fetch("/api/attendance/export").code, 401)
        self.assertEqual(self.fetch("/api/homework/export").code, 401)

    def test_student_forging_role_header_blocked_on_all_lecturer_endpoints(self) -> None:
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")
        forged_headers = {
            **stu_h,
            "X-User-Role": "lecturer",
            "X-User-Email": "boaz@ariel.ac.il",
        }

        lecturer_post_endpoints = [
            ("/api/attendance/toggle", {"is_open": True}),
            ("/api/attendance/start", {}),
            ("/api/attendance/photo", {"use_demo_photo": True}),
            ("/api/attendance/simulate", {"scenario": "match"}),
            ("/api/attendance/revoke", {"student_name": "עידן כהן"}),
            ("/api/attendance/manual_mark", {"student_name": "עידן כהן"}),
            ("/api/roster/upload", {"preset": "algorithms"}),
            ("/api/roster/add", {"name": "חבר מזויף"}),
            ("/api/roster/remove", {"student_name": "נועה לוי"}),
            ("/api/comments/resolve", {"comment_id": "CMT-001"}),
            ("/api/polls", {"preset_key": "pace"}),
            ("/api/polls/toggle_status", {"poll_id": "POLL-1"}),
            ("/api/polls/reset", {"poll_id": "POLL-1"}),
            ("/api/polls/delete", {"poll_id": "POLL-1"}),
            ("/api/video/summarize", {"title": "fake", "transcript_text": "hello"}),
            ("/api/video/edit", {"summary_id": "SUM-1", "title": "hacked"}),
            ("/api/video/delete", {"summary_id": "SUM-1"}),
            ("/api/homework/batch", {"use_sample_csv": True}),
        ]
        for path, payload in lecturer_post_endpoints:
            resp = self.fetch(path, method="POST", headers=forged_headers, body=json.dumps(payload))
            self.assertEqual(resp.code, 403, f"Expected 403 on {path} when student forges X-User-Role")

        self.assertEqual(self.fetch("/api/attendance/export", headers=forged_headers).code, 403)
        self.assertEqual(self.fetch("/api/homework/export", headers=forged_headers).code, 403)

    def test_student_state_does_not_leak_roster_pii_or_base64_photo(self) -> None:
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")
        resp = self.fetch("/api/state", headers=stu_h)
        self.assertEqual(resp.code, 200)
        raw_bytes = resp.body
        # Must be lightweight (< 15 KB, down from 479 KB!)
        self.assertLess(len(raw_bytes), 15000, "Student /api/state payload should not embed base64 images")

        data = json.loads(raw_bytes.decode("utf-8"))
        att = data["attendance"]
        # Must NOT expose full roster, student emails, student IDs, or check_ins of peers
        self.assertNotIn("roster", att)
        self.assertNotIn("check_ins", att)
        self.assertNotIn("annotated_photo_b64", att)
        # While closed, photo_url and detected_boxes must be empty
        self.assertEqual(att["photo_url"], "")
        self.assertEqual(att["detected_boxes"], [])

        # Student cannot fetch classroom photo directly while closed (403)
        self.assertEqual(self.fetch("/api/attendance/photo_image", headers=stu_h).code, 403)

    def test_photo_image_stream_and_etag_cache_after_lecturer_opens(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        _, _, stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        # Lecturer opens session
        self.assertEqual(
            self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": True})).code,
            200,
        )

        # Now student receives photo_url and can fetch cached JPEG
        resp_img = self.fetch("/api/attendance/photo_image", headers=stu_h)
        self.assertEqual(resp_img.code, 200)
        self.assertEqual(resp_img.headers.get("Content-Type"), "image/jpeg")
        etag = resp_img.headers.get("ETag")
        self.assertTrue(etag)

        # Conditional ETag request returns 304 Not Modified (0 bytes image transfer!)
        resp_304 = self.fetch("/api/attendance/photo_image", headers={**stu_h, "If-None-Match": etag})
        self.assertEqual(resp_304.code, 304)

    def test_logout_revokes_server_session_token(self) -> None:
        _, _, lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        self.assertEqual(self.fetch("/api/auth/me", headers=lec_h).code, 200)
        self.assertEqual(self.fetch("/api/auth/logout", method="POST", headers=lec_h, body="{}").code, 200)
        # Same token is immediately rejected after logout
        self.assertEqual(self.fetch("/api/auth/me", headers=lec_h).code, 401)
