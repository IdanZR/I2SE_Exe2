"""End-to-end integration tests for Option 3: 24/7 Render Cloud Portal + Local Hotspot Attendance Gateway."""

import json
import tempfile
import urllib.parse
from pathlib import Path

import tornado.httpclient
import tornado.httpserver
import tornado.netutil
import tornado.testing

from app.hotspot_gateway import create_gateway_app
from app.hotspot_launcher_builder import build_standalone_gateway_python
from app.main import ApplicationContext, create_app


class TestOption3HotspotGatewayE2E(tornado.testing.AsyncTestCase):
    """
    Full E2E verification of Option 3:
    - Central Cloud Portal (`surface='gateway_cloud'`) stays online 24/7.
    - Local Hotspot Gateway (`app/hotspot_gateway.py`) runs ONLY on Lecturer's laptop during class,
      strictly allowing Mobile Hotspot subnets (192.168.137.x / 172.20.10.x / 192.168.43.x)
      and rejecting University/Home Wi-Fi (10.x.x.x / 192.168.1.x) with 403!
    """

    SHARED_SECRET = "e2e-test-hotspot-secret-2026"

    def setUp(self) -> None:
        super().setUp()
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "option3_cloud.db"

        # 1. Start Central 24/7 Cloud Portal (gateway_cloud)
        self.cloud_ctx = ApplicationContext(
            initial_open=False,
            allow_test_ip_headers=False,
            db_path=db_path,
            demo_mode=True,
            gateway_secret=self.SHARED_SECRET,
        )
        self.cloud_app = create_app(ctx=self.cloud_ctx, surface="gateway_cloud")
        c_sockets = tornado.netutil.bind_sockets(0, address="127.0.0.1")
        self.cloud_port = c_sockets[0].getsockname()[1]
        self.cloud_server = tornado.httpserver.HTTPServer(self.cloud_app)
        self.cloud_server.add_sockets(c_sockets)

        # 2. Start Local Lecturer Hotspot Gateway
        self.gateway_shutdown_called = False

        def _mark_shutdown() -> None:
            self.gateway_shutdown_called = True

        g_sockets = tornado.netutil.bind_sockets(0, address="127.0.0.1")
        self.gateway_port = g_sockets[0].getsockname()[1]
        self.gateway_app = create_gateway_app(
            cloud_url=f"http://127.0.0.1:{self.cloud_port}",
            port=self.gateway_port,
            secret=self.SHARED_SECRET,
            allow_test_ip_headers=True,
            on_shutdown=_mark_shutdown,
        )
        self.gateway_server = tornado.httpserver.HTTPServer(self.gateway_app)
        self.gateway_server.add_sockets(g_sockets)

        self.http_client = tornado.httpclient.AsyncHTTPClient()

    def tearDown(self) -> None:
        self.cloud_server.stop()
        self.gateway_server.stop()
        self.http_client.close()
        self.cloud_ctx.executor.shutdown(wait=False)
        self._tmpdir.cleanup()
        super().tearDown()

    def _cloud(self, path: str) -> str:
        return f"http://127.0.0.1:{self.cloud_port}{path}"

    def _gw(self, path: str) -> str:
        return f"http://127.0.0.1:{self.gateway_port}{path}"

    async def _login_cloud(self, first: str, last: str, email: str, is_lecturer: bool = False, passcode: str = "") -> str:
        resp = await self.http_client.fetch(
            self._cloud("/api/auth/login"),
            method="POST",
            body=json.dumps({
                "first_name": first,
                "last_name": last,
                "email": email,
                "is_lecturer_login": is_lecturer,
                "passcode": passcode,
            }),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(resp.code, 200)
        return json.loads(resp.body.decode("utf-8"))["session_token"]

    @tornado.testing.gen_test
    async def test_e2e_hotspot_student_passes_gateway_redeems_ticket_and_checks_in_while_wifi_blocked(self) -> None:
        """Hotspot client (192.168.137.42) succeeds end-to-end; University Wi-Fi (10.1.6.55) is blocked (403)."""
        lec_tok = await self._login_cloud("בועז", "בן-משה", "boaz@ariel.ac.il", is_lecturer=True, passcode="1234")
        stu_hotspot_tok = await self._login_cloud("עידן", "כהן", "idan.cohen@ariel.ac.il")
        stu_wifi_tok = await self._login_cloud("נועה", "לוי", "noa.levi@ariel.ac.il")

        # 1. Lecturer opens attendance on Cloud Portal & inspects QR pointing to Local Hotspot Gateway
        open_resp = await self.http_client.fetch(
            self._cloud("/api/attendance/toggle"),
            method="POST",
            body=json.dumps({"is_open": True}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {lec_tok}"},
        )
        self.assertEqual(open_resp.code, 200)

        lec_state = json.loads((await self.http_client.fetch(
            self._cloud("/api/state?gateway_url=" + urllib.parse.quote("http://192.168.137.1:8765/verify")),
            headers={
                "Authorization": f"Bearer {lec_tok}",
                "X-Forwarded-Proto": "https",
                "Host": "ariel-smartclass.onrender.com",
            },
        )).body.decode("utf-8"))
        qr_url = lec_state["attendance"]["qr_url"]
        self.assertTrue(qr_url.startswith("http://192.168.137.1:8765/verify?"), qr_url)

        sid = self.cloud_ctx.attendance_service.session_id
        stok = self.cloud_ctx.attendance_service.session_token

        # 2. Student A on Windows Mobile Hotspot (192.168.137.42) hits Local Gateway /verify
        gw_resp = await self.http_client.fetch(
            self._gw(f"/verify?session={sid}&token={stok}"),
            headers={"X-Simulated-IP": "192.168.137.42"},
            follow_redirects=False,
            raise_error=False,
        )
        self.assertEqual(gw_resp.code, 302)
        loc = gw_resp.headers["Location"]
        parsed = urllib.parse.urlparse(loc)
        qs = urllib.parse.parse_qs(parsed.query)
        signed_ticket = qs["hotspot_ticket"][0]
        self.assertEqual(qs["session"][0], sid)

        # Student A redeems signed ticket on Cloud Portal -> 200 OK
        redeem_resp = await self.http_client.fetch(
            self._cloud("/api/attendance/redeem_hotspot_ticket"),
            method="POST",
            body=json.dumps({"hotspot_ticket": signed_ticket}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {stu_hotspot_tok}"},
        )
        self.assertEqual(redeem_resp.code, 200)
        self.assertEqual(json.loads(redeem_resp.body.decode("utf-8"))["hotspot_ip"], "192.168.137.42")

        # Student A now sees classroom photo & checks in on Seat #9
        stu_a_state = json.loads((await self.http_client.fetch(
            self._cloud("/api/state"),
            headers={"Authorization": f"Bearer {stu_hotspot_tok}"},
        )).body.decode("utf-8"))
        self.assertTrue(stu_a_state["is_classroom_network"])
        self.assertTrue(stu_a_state["attendance"]["photo_url"])

        stu_a_photo = await self.http_client.fetch(
            self._cloud("/api/attendance/photo_image"),
            headers={"Authorization": f"Bearer {stu_hotspot_tok}"},
        )
        self.assertEqual(stu_a_photo.code, 200)

        stu_a_chk = await self.http_client.fetch(
            self._cloud("/api/attendance/checkin"),
            method="POST",
            body=json.dumps({"claimed_box_id": 9, "session_id": sid, "session_token": stok}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {stu_hotspot_tok}"},
        )
        self.assertEqual(stu_a_chk.code, 200)
        chk_data = json.loads(stu_a_chk.body.decode("utf-8"))["check_in"]
        self.assertEqual(chk_data["client_ip"], "192.168.137.42")
        self.assertEqual(chk_data["claimed_box_id"], 9)

        # 3. Student B on University Wi-Fi (10.1.6.55) or Home Wi-Fi (192.168.1.22) is STRICTLY BLOCKED!
        for wifi_ip in ("10.1.6.55", "192.168.1.22", "172.16.4.18", "84.108.50.10"):
            wifi_gw_resp = await self.http_client.fetch(
                self._gw(f"/verify?session={sid}&token={stok}"),
                headers={"X-Simulated-IP": wifi_ip},
                follow_redirects=False,
                raise_error=False,
            )
            self.assertEqual(wifi_gw_resp.code, 403, f"Gateway MUST reject non-hotspot IP {wifi_ip}!")

        # Student B on Cloud Portal without redeemed ticket -> photo & check-in blocked (403), Discussion works (200)
        stu_b_state = json.loads((await self.http_client.fetch(
            self._cloud("/api/state"),
            headers={"Authorization": f"Bearer {stu_wifi_tok}"},
        )).body.decode("utf-8"))
        self.assertFalse(stu_b_state["is_classroom_network"])
        self.assertTrue(stu_b_state["attendance"]["attendance_blocked_public"])
        self.assertEqual(stu_b_state["attendance"]["photo_url"], "")

        stu_b_photo = await self.http_client.fetch(
            self._cloud("/api/attendance/photo_image"),
            headers={"Authorization": f"Bearer {stu_wifi_tok}"},
            raise_error=False,
        )
        self.assertEqual(stu_b_photo.code, 403)

        stu_b_chk = await self.http_client.fetch(
            self._cloud("/api/attendance/checkin"),
            method="POST",
            body=json.dumps({"claimed_box_id": 10, "session_id": sid, "session_token": stok}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {stu_wifi_tok}"},
            raise_error=False,
        )
        self.assertEqual(stu_b_chk.code, 403)

        # Discussion & Polls remain 24/7 open for Student B
        stu_b_comment = await self.http_client.fetch(
            self._cloud("/api/comments"),
            method="POST",
            body=json.dumps({"text": "שאלה מהבית בזמן שהשער פעיל", "category": "general"}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {stu_wifi_tok}"},
        )
        self.assertEqual(stu_b_comment.code, 200)

    @tornado.testing.gen_test
    async def test_whatsapp_replay_and_forged_hotspot_tickets_are_blocked_with_403(self) -> None:
        """Single-use HMAC ticket cannot be replayed by another student over WhatsApp or forged."""
        stu1 = await self._login_cloud("עידן", "כהן", "idan.cohen@ariel.ac.il")
        stu2 = await self._login_cloud("נועה", "לוי", "noa.levi@ariel.ac.il")

        sid = self.cloud_ctx.attendance_service.session_id
        stok = self.cloud_ctx.attendance_service.session_token

        gw_resp = await self.http_client.fetch(
            self._gw(f"/verify?session={sid}&token={stok}"),
            headers={"X-Simulated-IP": "192.168.137.77"},
            follow_redirects=False,
            raise_error=False,
        )
        self.assertEqual(gw_resp.code, 302)
        ticket = urllib.parse.parse_qs(urllib.parse.urlparse(gw_resp.headers["Location"]).query)["hotspot_ticket"][0]

        # First redemption succeeds
        r1 = await self.http_client.fetch(
            self._cloud("/api/attendance/redeem_hotspot_ticket"),
            method="POST",
            body=json.dumps({"hotspot_ticket": ticket}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {stu1}"},
            raise_error=False,
        )
        self.assertEqual(r1.code, 200)

        # Replay attempt by Student 2 fails with 403!
        r2 = await self.http_client.fetch(
            self._cloud("/api/attendance/redeem_hotspot_ticket"),
            method="POST",
            body=json.dumps({"hotspot_ticket": ticket}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {stu2}"},
            raise_error=False,
        )
        self.assertEqual(r2.code, 403)
        self.assertEqual(json.loads(r2.body.decode("utf-8")).get("code"), "invalid_hotspot_ticket")

        # Forged/tampered ticket fails with 403!
        r3 = await self.http_client.fetch(
            self._cloud("/api/attendance/redeem_hotspot_ticket"),
            method="POST",
            body=json.dumps({"hotspot_ticket": ticket[:-4] + "AAAA"}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {stu2}"},
            raise_error=False,
        )
        self.assertEqual(r3.code, 403)

    @tornado.testing.gen_test
    async def test_gateway_shutdown_loopback_only_and_cloud_portal_stays_online_247(self) -> None:
        """Only Lecturer's loopback (127.0.0.1) can inspect /status or trigger /shutdown; Cloud stays live."""
        # Non-loopback student on Hotspot CANNOT call /status or /shutdown!
        st_block = await self.http_client.fetch(
            self._gw("/status"),
            headers={"X-Simulated-IP": "192.168.137.42"},
            raise_error=False,
        )
        self.assertEqual(st_block.code, 403)

        shut_block = await self.http_client.fetch(
            self._gw("/shutdown"),
            method="POST",
            body="",
            headers={"X-Simulated-IP": "192.168.137.42"},
            raise_error=False,
        )
        self.assertEqual(shut_block.code, 403)
        self.assertFalse(self.gateway_shutdown_called)

        # Lecturer on 127.0.0.1 CAN read /status (with PNA CORS header) and trigger /shutdown!
        st_ok = await self.http_client.fetch(
            self._gw("/status"),
            headers={"Origin": "https://ariel-smartclass.onrender.com"},
        )
        self.assertEqual(st_ok.code, 200)
        self.assertEqual(st_ok.headers.get("Access-Control-Allow-Private-Network"), "true")
        self.assertTrue(json.loads(st_ok.body.decode("utf-8"))["gateway_online"])

        shut_ok = await self.http_client.fetch(
            self._gw("/shutdown"),
            method="POST",
            body="",
            headers={"Origin": "https://ariel-smartclass.onrender.com"},
        )
        self.assertEqual(shut_ok.code, 200)

        # Cloud Portal stays 100% online 24/7 after gateway shutdown
        health = await self.http_client.fetch(self._cloud("/healthz"))
        self.assertEqual(health.code, 200)
        self.assertEqual(json.loads(health.body.decode("utf-8"))["surface"], "gateway_cloud")

    @tornado.testing.gen_test
    async def test_gateway_download_lecturer_only_and_standalone_script_issues_valid_hmac_ticket(self) -> None:
        """Lecturer can download standalone SmartClass_Hotspot.bat; Student gets 403; embedded script compiles & issues valid tickets."""
        lec_tok = await self._login_cloud("בועז", "בן-משה", "boaz@ariel.ac.il", is_lecturer=True, passcode="1234")
        stu_tok = await self._login_cloud("עידן", "כהן", "idan.cohen@ariel.ac.il")

        # Student MUST get 403 Forbidden (never leaks gateway secret!)
        stu_dl = await self.http_client.fetch(
            self._cloud("/api/gateway/download"),
            headers={"Authorization": f"Bearer {stu_tok}"},
            raise_error=False,
        )
        self.assertEqual(stu_dl.code, 403)

        # Lecturer gets 200 with SmartClass_Hotspot.bat attachment
        lec_dl = await self.http_client.fetch(
            self._cloud("/api/gateway/download"),
            headers={
                "Authorization": f"Bearer {lec_tok}",
                "X-Forwarded-Proto": "https",
                "Host": "ariel-smartclass.onrender.com",
            },
            raise_error=False,
        )
        self.assertEqual(lec_dl.code, 200)
        self.assertIn("SmartClass_Hotspot.bat", lec_dl.headers.get("Content-Disposition", ""))
        bat_text = lec_dl.body.decode("utf-8")
        self.assertIn("https://ariel-smartclass.onrender.com", bat_text)

        # Verify standalone stdlib Python script compiles cleanly and produces tickets accepted by Cloud TicketManager!
        py_src = build_standalone_gateway_python(
            cloud_url="https://ariel-smartclass.onrender.com",
            secret=self.SHARED_SECRET,
            port=8765,
        )
        ns = {}
        exec(compile(py_src, "<standalone_gateway>", "exec"), ns)
        self.assertTrue(ns["is_strict_hotspot_ip"]("192.168.137.50"))
        self.assertFalse(ns["is_strict_hotspot_ip"]("10.1.6.55"))
        sid = self.cloud_ctx.attendance_service.session_id
        stok = self.cloud_ctx.attendance_service.session_token
        standalone_ticket = ns["issue_ticket"](sid, stok, "192.168.137.50")

        # Redeem the standalone-issued ticket against the real Cloud Portal!
        redeem = await self.http_client.fetch(
            self._cloud("/api/attendance/redeem_hotspot_ticket"),
            method="POST",
            body=json.dumps({"hotspot_ticket": standalone_ticket}),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {stu_tok}"},
        )
        self.assertEqual(redeem.code, 200)
        self.assertEqual(json.loads(redeem.body.decode("utf-8"))["hotspot_ip"], "192.168.137.50")
