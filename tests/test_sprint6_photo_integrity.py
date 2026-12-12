"""Sprint 6 regression tests: Photo replacement conflict guard & elimination of orphaned seat claims."""

import base64
import io
import json
from pathlib import Path
from PIL import Image
import tornado.testing

from app.main import ApplicationContext, create_app


class TestSprint6PhotoReplacementIntegrity(tornado.testing.AsyncHTTPTestCase):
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
        return headers

    @staticmethod
    def _left_half_photo_b64() -> str:
        photo_path = Path(__file__).resolve().parent.parent / "data" / "classroom_photo.jpg"
        img = Image.open(photo_path).convert("RGB")
        w, h = img.size
        cropped = img.crop((0, 0, w // 2, h))
        buf = io.BytesIO()
        cropped.save(buf, format="JPEG", quality=90)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    def test_replacing_photo_after_checkins_requires_explicit_reset_and_clears_orphaned_seats(self) -> None:
        lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        s1_h = self._login("עידן", "כהן", "idan@ariel.ac.il")
        s2_h = self._login("נועה", "לוי", "noa@ariel.ac.il")

        # Open session (34 seats on classroom_photo.jpg)
        self.assertEqual(
            self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": True})).code,
            200,
        )
        state_before = json.loads(self.fetch("/api/state", headers=lec_h).body.decode("utf-8"))["attendance"]
        old_sid = state_before["session_id"]
        old_tok = state_before["session_token"]
        max_seat = state_before["photo_headcount"]
        self.assertGreaterEqual(max_seat, 30)

        # Two students both claim the highest seat (#34)
        self.assertEqual(
            self.fetch(
                "/api/attendance/checkin",
                method="POST",
                headers=s1_h,
                body=json.dumps({"claimed_box_id": max_seat, "session_id": old_sid, "session_token": old_tok}),
            ).code,
            200,
        )
        self.assertEqual(
            self.fetch(
                "/api/attendance/checkin",
                method="POST",
                headers=s2_h,
                body=json.dumps({"claimed_box_id": max_seat, "session_id": old_sid, "session_token": old_tok}),
            ).code,
            200,
        )

        # Lecturer closes the session
        self.assertEqual(
            self.fetch("/api/attendance/toggle", method="POST", headers=lec_h, body=json.dumps({"is_open": False})).code,
            200,
        )

        # Exact audit scenario: upload cropped 14-seat photo WITHOUT reset_session -> MUST fail 409!
        cropped_b64 = self._left_half_photo_b64()
        r_conflict = self.fetch(
            "/api/attendance/photo",
            method="POST",
            headers=lec_h,
            body=json.dumps({"image_b64": cropped_b64}),
        )
        self.assertEqual(r_conflict.code, 409)
        conflict_data = json.loads(r_conflict.body.decode("utf-8"))
        self.assertTrue(conflict_data["requires_reset"])
        self.assertEqual(conflict_data["existing_checkins"], 2)

        # Verify NOTHING was corrupted: session is still CLOSED, headcount still 34, check-ins preserved
        state_still = json.loads(self.fetch("/api/state", headers=lec_h).body.decode("utf-8"))["attendance"]
        self.assertFalse(state_still["is_open"])
        self.assertEqual(state_still["session_id"], old_sid)
        self.assertEqual(state_still["photo_headcount"], max_seat)
        self.assertEqual(len(state_still["check_ins"]), 2)

        # Now upload with EXPLICIT reset_session=True -> opens fresh session with 0 orphaned check-ins!
        r_reset = self.fetch(
            "/api/attendance/photo",
            method="POST",
            headers=lec_h,
            body=json.dumps({"image_b64": cropped_b64, "reset_session": True}),
        )
        self.assertEqual(r_reset.code, 200)
        reset_data = json.loads(r_reset.body.decode("utf-8"))
        self.assertTrue(reset_data["session_reset"])
        att_new = reset_data["attendance"]
        self.assertLess(att_new["photo_headcount"], max_seat)
        self.assertGreater(att_new["photo_headcount"], 5)
        self.assertTrue(att_new["is_open"])
        self.assertEqual(len(att_new["check_ins"]), 0)
        self.assertNotEqual(att_new["session_id"], old_sid)
        self.assertNotEqual(att_new["session_token"], old_tok)

        # Old QR session link must be rejected on the newly reset session
        r_old_qr = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=s1_h,
            body=json.dumps({"claimed_box_id": 1, "session_id": old_sid, "session_token": old_tok}),
        )
        self.assertEqual(r_old_qr.code, 400)

    def test_replacing_photo_with_zero_checkins_succeeds_without_reset_flag(self) -> None:
        lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        cropped_b64 = self._left_half_photo_b64()
        r_ok = self.fetch(
            "/api/attendance/photo",
            method="POST",
            headers=lec_h,
            body=json.dumps({"image_b64": cropped_b64}),
        )
        self.assertEqual(r_ok.code, 200)
        data = json.loads(r_ok.body.decode("utf-8"))
        self.assertFalse(data["session_reset"])
        self.assertGreater(data["photo_headcount"], 5)

    def test_non_2000x1500_and_exif_rotated_photo_reports_exact_dimensions_for_pin_alignment(self) -> None:
        """
        Regression test for pin misalignment on uploaded photos with arbitrary dimensions
        or smartphone EXIF orientation tags:
        - API must return exact upright photo_width & photo_height (never hardcoded 2000x1500)
        - /api/attendance/photo_image must serve a physically upright JPEG matching (photo_width, photo_height)
        - All detected_boxes must lie strictly inside [0, photo_width) x [0, photo_height).
        """
        lec_h = self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")

        photo_path = Path(__file__).resolve().parent.parent / "data" / "classroom_photo.jpg"
        upright = Image.open(photo_path).convert("RGB").resize((960, 720))
        sideways = upright.rotate(90, expand=True)  # 720x960 stored sideways
        exif = sideways.getexif()
        exif[0x0112] = 6  # Rotate 90 CW
        buf = io.BytesIO()
        sideways.save(buf, format="JPEG", quality=92, exif=exif)
        b64 = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

        r_up = self.fetch(
            "/api/attendance/photo",
            method="POST",
            headers=lec_h,
            body=json.dumps({"image_b64": b64}),
        )
        self.assertEqual(r_up.code, 200)
        up_data = json.loads(r_up.body.decode("utf-8"))
        att = up_data["attendance"]
        self.assertGreater(att["photo_headcount"], 5)
        self.assertEqual(att["photo_width"], 960)
        self.assertEqual(att["photo_height"], 720)
        for box in att["detected_boxes"]:
            self.assertGreaterEqual(box["x1"], 0)
            self.assertGreaterEqual(box["y1"], 0)
            self.assertLess(box["x2"], 960)
            self.assertLess(box["y2"], 720)

        # Student state must also include exact photo_width & photo_height while session is open
        stu_state = json.loads(self.fetch("/api/state", headers=stu_h).body.decode("utf-8"))["attendance"]
        self.assertEqual(stu_state["photo_width"], 960)
        self.assertEqual(stu_state["photo_height"], 720)

        # Served /api/attendance/photo_image must match exact upright (960, 720) pixel dimensions
        img_resp = self.fetch(att["photo_url"], headers=lec_h)
        self.assertEqual(img_resp.code, 200)
        served_img = Image.open(io.BytesIO(img_resp.body))
        self.assertEqual(served_img.size, (960, 720))


if __name__ == "__main__":
    unittest.main()
