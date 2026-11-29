"""Integration tests for Dual-Surface Tornado Listeners (Classroom Hotspot vs Public/Tunnel)."""

import json
import os
import tempfile
from pathlib import Path
from unittest import mock

import tornado.httpserver
import tornado.netutil
import tornado.testing

from app.main import ApplicationContext, create_app, create_dual_apps, resolve_server_config


class TestDualSurfaceListeners(tornado.testing.AsyncTestCase):
    """Verify Classroom (:8000) and Public/Tunnel (:8001) listeners share state while isolating Attendance."""

    def setUp(self) -> None:
        super().setUp()
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "dual_surface_test.db"
        self.shared_ctx = ApplicationContext(
            initial_open=False,
            allow_test_ip_headers=True,
            db_path=db_path,
            demo_mode=True,
        )
        _, self.classroom_app, self.public_app = create_dual_apps(ctx=self.shared_ctx)

        # Bind both apps to ephemeral loopback ports inside the same Tornado IOLoop
        c_sockets = tornado.netutil.bind_sockets(0, address="127.0.0.1")
        p_sockets = tornado.netutil.bind_sockets(0, address="127.0.0.1")
        self.classroom_port = c_sockets[0].getsockname()[1]
        self.public_port = p_sockets[0].getsockname()[1]

        self.classroom_server = tornado.httpserver.HTTPServer(self.classroom_app)
        self.classroom_server.add_sockets(c_sockets)
        self.public_server = tornado.httpserver.HTTPServer(self.public_app)
        self.public_server.add_sockets(p_sockets)

        self.http_client = tornado.httpclient.AsyncHTTPClient()

    def tearDown(self) -> None:
        self.classroom_server.stop()
        self.public_server.stop()
        self.http_client.close()
        self.shared_ctx.executor.shutdown(wait=False)
        self._tmpdir.cleanup()
        super().tearDown()

    def _c_url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.classroom_port}{path}"

    def _p_url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.public_port}{path}"

    async def _login(self, base_fn, first: str, last: str, email: str, is_lecturer: bool = False, passcode: str = "") -> str:
        payload = {
            "first_name": first,
            "last_name": last,
            "email": email,
            "is_lecturer_login": is_lecturer,
            "passcode": passcode,
        }
        resp = await self.http_client.fetch(
            base_fn("/api/auth/login"),
            method="POST",
            body=json.dumps(payload),
            headers={"Content-Type": "application/json"},
            raise_error=False,
        )
        self.assertEqual(resp.code, 200, resp.body.decode("utf-8", errors="ignore"))
        return json.loads(resp.body.decode("utf-8"))["session_token"]

    @tornado.testing.gen_test
    async def test_public_surface_blocks_all_attendance_and_roster_endpoints_with_403_even_from_localhost(self) -> None:
        """Even though cloudflared connects from 127.0.0.1, ALL attendance & roster routes return 403."""
        lec_token = await self._login(self._p_url, "בועז", "בן-משה", "boaz@ariel.ac.il", is_lecturer=True, passcode="1234")
        stu_token = await self._login(self._p_url, "נועה", "לוי", "noa.levi@ariel.ac.il")

        # Open attendance on the classroom listener so session is genuinely open
        open_resp = await self.http_client.fetch(
            self._c_url("/api/attendance/toggle"),
            method="POST",
            body=json.dumps({"is_open": True}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {lec_token}"},
            raise_error=False,
        )
        self.assertEqual(open_resp.code, 200)

        # Every attendance & roster route on the public listener MUST return 403
        blocked_requests = [
            ("POST", "/api/attendance/checkin", stu_token, {
                "claimed_box_id": 5,
                "session_id": self.shared_ctx.attendance_service.session_id,
                "session_token": self.shared_ctx.attendance_service.session_token,
            }),
            ("GET", "/api/attendance/photo_image", lec_token, None),
            ("GET", "/api/attendance/photo_image", stu_token, None),
            ("POST", "/api/attendance/toggle", lec_token, {"is_open": False}),
            ("POST", "/api/attendance/start", lec_token, {}),
            ("POST", "/api/attendance/photo", lec_token, {"use_sample": True}),
            ("POST", "/api/attendance/simulate", lec_token, {"scenario": "match"}),
            ("POST", "/api/attendance/manual_mark", lec_token, {"student_id": "201"}),
            ("POST", "/api/attendance/revoke", lec_token, {"student_id": "201"}),
            ("POST", "/api/attendance/cancel_self", stu_token, {}),
            ("GET", "/api/attendance/export", lec_token, None),
            ("POST", "/api/roster/add", lec_token, {"name": "Test Student", "email": "t@ariel.ac.il"}),
            ("POST", "/api/roster/remove", lec_token, {"student_id": "201"}),
            ("POST", "/api/roster/upload", lec_token, {"preset": "oop"}),
        ]

        for method, path, tok, body in blocked_requests:
            headers = {"Authorization": f"Bearer {tok}"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            resp = await self.http_client.fetch(
                self._p_url(path),
                method=method,
                body=json.dumps(body) if body is not None else None,
                headers=headers,
                raise_error=False,
            )
            self.assertEqual(resp.code, 403, f"Expected 403 on public {method} {path}, got {resp.code}")
            data = json.loads(resp.body.decode("utf-8"))
            self.assertEqual(data.get("code"), "attendance_classroom_only")
            self.assertEqual(data.get("access_surface"), "public")

    @tornado.testing.gen_test
    async def test_public_state_redacts_photo_qr_token_and_forces_is_classroom_network_false(self) -> None:
        """GET /api/state on public listener never exposes classroom photo, QR, token, or roster PII."""
        lec_token = await self._login(self._c_url, "בועז", "בן-משה", "boaz@ariel.ac.il", is_lecturer=True, passcode="1234")
        stu_token = await self._login(self._p_url, "נועה", "לוי", "noa.levi@ariel.ac.il")

        # Open attendance on classroom listener
        await self.http_client.fetch(
            self._c_url("/api/attendance/toggle"),
            method="POST",
            body=json.dumps({"is_open": True}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {lec_token}"},
        )

        # Verify classroom state HAS photo, QR, token, and is_classroom_network=True
        c_state_resp = await self.http_client.fetch(
            self._c_url("/api/state"),
            headers={"Authorization": f"Bearer {lec_token}"},
        )
        c_state = json.loads(c_state_resp.body.decode("utf-8"))
        self.assertEqual(c_state["access_surface"], "classroom")
        self.assertTrue(c_state["is_classroom_network"])
        self.assertTrue(c_state["attendance"]["photo_url"])
        self.assertTrue(c_state["attendance"]["qr_svg"])
        self.assertTrue(c_state["attendance"]["session_token"])
        self.assertGreater(len(c_state["attendance"]["detected_boxes"]), 0)

        # Verify public state (for BOTH student AND lecturer via 127.0.0.1 tunnel) redacts everything sensitive
        for role_label, tok in [("student", stu_token), ("lecturer", lec_token)]:
            p_state_resp = await self.http_client.fetch(
                self._p_url("/api/state"),
                headers={"Authorization": f"Bearer {tok}"},
            )
            self.assertEqual(p_state_resp.code, 200)
            p_state = json.loads(p_state_resp.body.decode("utf-8"))
            self.assertEqual(p_state["access_surface"], "public", role_label)
            self.assertFalse(p_state["is_classroom_network"], f"{role_label}: 127.0.0.1 tunnel must NEVER look like classroom!")
            att = p_state["attendance"]
            self.assertTrue(att["attendance_blocked_public"])
            self.assertFalse(att["is_open"])
            self.assertEqual(att["photo_url"], "")
            self.assertEqual(att["qr_svg"], "")
            self.assertEqual(att["qr_url"], "")
            self.assertEqual(att["session_id"], "")
            self.assertEqual(att["session_token"], "")
            self.assertEqual(att["detected_boxes"], [])
            self.assertEqual(att["roster"], [])
            self.assertEqual(att["check_ins"], [])

    @tornado.testing.gen_test
    async def test_shared_context_syncs_live_poll_and_discussion_between_classroom_and_public_listeners(self) -> None:
        """
        Acceptance Demo Flow:
        - Lecturer opens a live poll & attendance on Classroom (:8000).
        - Remote/cellular student on Public (:8001) votes in the live poll & posts a comment,
          while Attendance check-in is blocked with 403.
        - Hotspot student on Classroom (:8000) scans QR and checks in on Seat #5.
        - Lecturer sees BOTH the remote vote/comment AND the in-class check-in immediately!
        """
        lec_token = await self._login(self._c_url, "בועז", "בן-משה", "boaz@ariel.ac.il", is_lecturer=True, passcode="1234")
        remote_student_token = await self._login(self._p_url, "נועה", "לוי", "noa.levi@ariel.ac.il")
        class_student_token = await self._login(self._c_url, "עידן", "כהן", "idan.cohen@ariel.ac.il")

        # 1. Lecturer creates a new live poll on Classroom listener
        poll_resp = await self.http_client.fetch(
            self._c_url("/api/polls"),
            method="POST",
            body=json.dumps({
                "question": "האם ארכיטקטורת שני המאזינים ברורה?",
                "options": ["ברור מאוד", "אשמח לדוגמה"],
            }),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {lec_token}"},
        )
        self.assertEqual(poll_resp.code, 200)
        poll_id = json.loads(poll_resp.body.decode("utf-8"))["active_poll"]["poll_id"]

        # 2. Remote student on Public listener sees the live poll immediately and votes + posts a comment
        p_state_resp = await self.http_client.fetch(
            self._p_url("/api/state"),
            headers={"Authorization": f"Bearer {remote_student_token}"},
        )
        p_state = json.loads(p_state_resp.body.decode("utf-8"))
        self.assertEqual(p_state["active_poll"]["poll_id"], poll_id)

        vote_resp = await self.http_client.fetch(
            self._p_url("/api/polls/vote"),
            method="POST",
            body=json.dumps({"poll_id": poll_id, "option": "ברור מאוד"}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {remote_student_token}"},
        )
        self.assertEqual(vote_resp.code, 200)

        comment_resp = await self.http_client.fetch(
            self._p_url("/api/comments"),
            method="POST",
            body=json.dumps({"text": "שאלה מהבית דרך Cloudflare Tunnel", "category": "general"}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {remote_student_token}"},
        )
        self.assertEqual(comment_resp.code, 200)

        # 3. Lecturer opens attendance on Classroom listener & Hotspot student checks in on Seat #5
        await self.http_client.fetch(
            self._c_url("/api/attendance/toggle"),
            method="POST",
            body=json.dumps({"is_open": True}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {lec_token}"},
        )
        checkin_resp = await self.http_client.fetch(
            self._c_url("/api/attendance/checkin"),
            method="POST",
            body=json.dumps({
                "claimed_box_id": 5,
                "session_id": self.shared_ctx.attendance_service.session_id,
                "session_token": self.shared_ctx.attendance_service.session_token,
            }),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {class_student_token}",
                "X-Simulated-IP": "192.168.137.42",
            },
        )
        self.assertEqual(checkin_resp.code, 200)

        # 4. Lecturer on Classroom listener sees BOTH remote poll vote/comment AND in-class check-in!
        c_state_resp = await self.http_client.fetch(
            self._c_url("/api/state"),
            headers={"Authorization": f"Bearer {lec_token}"},
        )
        c_state = json.loads(c_state_resp.body.decode("utf-8"))
        self.assertEqual(c_state["active_poll"]["total_votes"], 1)
        self.assertTrue(any("Cloudflare Tunnel" in c["text"] for c in c_state["comments"]))
        self.assertTrue(any(
            chk["claimed_box_id"] == 5 and chk["student_name"] == "עידן כהן"
            for chk in c_state["attendance"]["check_ins"]
        ))

    @tornado.testing.gen_test
    async def test_healthz_endpoint_reports_surface_on_both_listeners(self) -> None:
        """GET /healthz works without authentication on both classroom and public listeners."""
        c_resp = await self.http_client.fetch(self._c_url("/healthz"))
        p_resp = await self.http_client.fetch(self._p_url("/healthz"))
        self.assertEqual(c_resp.code, 200)
        self.assertEqual(p_resp.code, 200)
        c_data = json.loads(c_resp.body.decode("utf-8"))
        p_data = json.loads(p_resp.body.decode("utf-8"))
        self.assertTrue(c_data["ok"])
        self.assertEqual(c_data["surface"], "classroom")
        self.assertTrue(p_data["ok"])
        self.assertEqual(p_data["surface"], "public")

    def test_cloud_public_surface_config_and_lightweight_startup(self) -> None:
        """SMARTCLASS_SURFACE=public honors cloud $PORT and skips demo photo CV overhead."""
        with mock.patch.dict(os.environ, {"SMARTCLASS_SURFACE": "public", "PORT": "10000"}, clear=False):
            cfg = resolve_server_config()
            self.assertEqual(cfg["mode"], "public")
            self.assertEqual(cfg["bind_host"], "0.0.0.0")
            self.assertEqual(cfg["bind_port"], 10000)

        with tempfile.TemporaryDirectory() as tmp:
            ctx = ApplicationContext(
                initial_open=False,
                db_path=Path(tmp) / "cloud_pub.db",
                demo_mode=True,
                load_demo_photo=False,
            )
            try:
                self.assertEqual(ctx.latest_raw_photo_bytes, b"")
                self.assertIsNotNone(ctx.engagement_service.get_active_poll())
                self.assertGreater(len(ctx.llm_service.list_summaries()), 0)
            finally:
                ctx.executor.shutdown(wait=False)

    @tornado.testing.gen_test
    async def test_cloud_hotspot_ip_pinning_allows_hotspot_student_and_blocks_home_student(self) -> None:
        """
        1-URL Hosted Cloud Mode (SMARTCLASS_SURFACE=cloud on Render):
        - Lecturer turns on Hotspot and opens Attendance from the public HTTPS URL (NAT IP 84.108.50.10).
        - Server pins 84.108.50.10 and generates an HTTPS QR link for the public domain.
        - Student A on the Lecturer's Hotspot (same NAT IP 84.108.50.10) sees the photo & checks in (200).
        - Student B at home / own cellular (79.177.22.9) is blocked from photo (403) & check-in (403)
          even with the valid QR token, while Polls & Discussion still work (200)!
        """
        with tempfile.TemporaryDirectory() as tmp:
            cloud_ctx = ApplicationContext(
                initial_open=False,
                allow_test_ip_headers=False,  # Must use real CF-Connecting-IP / proxy headers, NOT test header!
                db_path=Path(tmp) / "cloud_hotspot.db",
                demo_mode=True,
            )
            cloud_app = create_app(ctx=cloud_ctx, surface="cloud")
            sockets = tornado.netutil.bind_sockets(0, address="127.0.0.1")
            port = sockets[0].getsockname()[1]
            server = tornado.httpserver.HTTPServer(cloud_app)
            server.add_sockets(sockets)

            def url(path: str) -> str:
                return f"http://127.0.0.1:{port}{path}"

            try:
                lec_tok = await self._login(url, "בועז", "בן-משה", "boaz@ariel.ac.il", is_lecturer=True, passcode="1234")
                hotspot_stu_tok = await self._login(url, "עידן", "כהן", "idan.cohen@ariel.ac.il")
                home_stu_tok = await self._login(url, "נועה", "לוי", "noa.levi@ariel.ac.il")

                # 1. Lecturer opens attendance from Hotspot NAT IP 84.108.50.10 behind Render HTTPS proxy
                open_resp = await self.http_client.fetch(
                    url("/api/attendance/toggle"),
                    method="POST",
                    body=json.dumps({"is_open": True}),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {lec_tok}",
                        "CF-Connecting-IP": "84.108.50.10",
                        "X-Forwarded-Proto": "https",
                        "Host": "ariel-smartclass.onrender.com",
                    },
                )
                self.assertEqual(open_resp.code, 200)
                self.assertEqual(cloud_ctx.attendance_service.authorized_classroom_ip, "84.108.50.10")

                # Lecturer state QR URL points to https://ariel-smartclass.onrender.com (NOT 192.168.137.1:8000!)
                lec_state_resp = await self.http_client.fetch(
                    url("/api/state"),
                    headers={
                        "Authorization": f"Bearer {lec_tok}",
                        "CF-Connecting-IP": "84.108.50.10",
                        "X-Forwarded-Proto": "https",
                        "Host": "ariel-smartclass.onrender.com",
                    },
                )
                lec_state = json.loads(lec_state_resp.body.decode("utf-8"))
                self.assertTrue(lec_state["attendance"]["qr_url"].startswith("https://ariel-smartclass.onrender.com/?session="))

                sid = cloud_ctx.attendance_service.session_id
                stok = cloud_ctx.attendance_service.session_token

                # 2. Student A on Lecturer's Hotspot (same NAT IP 84.108.50.10) -> sees photo & checks in!
                stu_a_state = json.loads((await self.http_client.fetch(
                    url("/api/state"),
                    headers={"Authorization": f"Bearer {hotspot_stu_tok}", "CF-Connecting-IP": "84.108.50.10"},
                )).body.decode("utf-8"))
                self.assertTrue(stu_a_state["is_classroom_network"])
                self.assertTrue(stu_a_state["attendance"]["photo_url"])

                stu_a_photo = await self.http_client.fetch(
                    url("/api/attendance/photo_image"),
                    headers={"Authorization": f"Bearer {hotspot_stu_tok}", "CF-Connecting-IP": "84.108.50.10"},
                    raise_error=False,
                )
                self.assertEqual(stu_a_photo.code, 200)

                stu_a_chk = await self.http_client.fetch(
                    url("/api/attendance/checkin"),
                    method="POST",
                    body=json.dumps({"claimed_box_id": 7, "session_id": sid, "session_token": stok}),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {hotspot_stu_tok}",
                        "CF-Connecting-IP": "84.108.50.10",
                    },
                    raise_error=False,
                )
                self.assertEqual(stu_a_chk.code, 200)

                # 3. Student B at home / cellular (different IP 79.177.22.9) -> Attendance blocked (403), Polls work (200)!
                stu_b_state = json.loads((await self.http_client.fetch(
                    url("/api/state"),
                    headers={"Authorization": f"Bearer {home_stu_tok}", "CF-Connecting-IP": "79.177.22.9"},
                )).body.decode("utf-8"))
                self.assertFalse(stu_b_state["is_classroom_network"])
                self.assertTrue(stu_b_state["attendance"]["attendance_blocked_public"])
                self.assertEqual(stu_b_state["attendance"]["photo_url"], "")
                self.assertEqual(stu_b_state["attendance"]["detected_boxes"], [])

                stu_b_photo = await self.http_client.fetch(
                    url("/api/attendance/photo_image"),
                    headers={"Authorization": f"Bearer {home_stu_tok}", "CF-Connecting-IP": "79.177.22.9"},
                    raise_error=False,
                )
                self.assertEqual(stu_b_photo.code, 403)

                stu_b_chk = await self.http_client.fetch(
                    url("/api/attendance/checkin"),
                    method="POST",
                    body=json.dumps({"claimed_box_id": 8, "session_id": sid, "session_token": stok}),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {home_stu_tok}",
                        "CF-Connecting-IP": "79.177.22.9",
                    },
                    raise_error=False,
                )
                self.assertEqual(stu_b_chk.code, 403)

                # Home student can still post a Q&A comment cleanly (200)
                stu_b_comment = await self.http_client.fetch(
                    url("/api/comments"),
                    method="POST",
                    body=json.dumps({"text": "שאלה מהבית בענן", "category": "general"}),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {home_stu_tok}",
                        "CF-Connecting-IP": "79.177.22.9",
                    },
                    raise_error=False,
                )
                self.assertEqual(stu_b_comment.code, 200)
            finally:
                server.stop()
                cloud_ctx.executor.shutdown(wait=False)
