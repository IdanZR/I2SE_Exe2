"""Sprint 7 concurrency tests: Verify slow GitHub reviews and CV inference NEVER block other students."""

import asyncio
import base64
import io
import json
import time
from PIL import Image
import tornado.testing

from app.main import ApplicationContext, create_app


class TestSprint7AsyncNonBlockingServer(tornado.testing.AsyncHTTPTestCase):
    def get_app(self):
        self.ctx = ApplicationContext(initial_open=False, allow_test_ip_headers=True, db_path=None)
        return create_app(self.ctx)

    async def _login(self, first: str, last: str, email: str, passcode: str = "", is_lecturer: bool = False):
        resp = await self.http_client.fetch(
            self.get_url("/api/auth/login"),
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

    @tornado.testing.gen_test(timeout=15)
    async def test_slow_github_review_does_not_block_state_poll_or_checkin(self) -> None:
        lec_h = await self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        stu1_h = await self._login("עידן", "כהן", "idan@ariel.ac.il")
        stu2_h = await self._login("נועה", "לוי", "noa@ariel.ac.il")

        # Open attendance session & fetch active poll id
        await self.http_client.fetch(
            self.get_url("/api/attendance/toggle"),
            method="POST",
            headers=lec_h,
            body=json.dumps({"is_open": True}),
        )
        init_state = json.loads(
            (await self.http_client.fetch(self.get_url("/api/state"), headers=lec_h)).body.decode("utf-8")
        )
        poll_id = init_state["active_poll"]["poll_id"]
        poll_opt = init_state["active_poll"]["options"][0]

        # Simulate a slow 1.2s network GitHub fetch
        def slow_github_fetcher(owner: str, repo: str):
            time.sleep(1.2)
            return {
                "default_branch": "main",
                "description": "Slow repo",
                "language": "Python",
                "tree_paths": ["README.md", "app/main.py", "tests/test_app.py"],
                "file_contents": {
                    "README.md": "# Slow Repo\nTesting non-blocking Tornado executor.",
                    "app/main.py": "class AsyncDemo:\n    pass\n",
                    "tests/test_app.py": "def test_ok():\n    assert True\n",
                },
            }

        self.ctx.llm_service._github_fetcher = slow_github_fetcher

        # Kick off the 1.2s GitHub review asynchronously
        t_start = time.perf_counter()
        review_future = asyncio.ensure_future(
            self.http_client.fetch(
                self.get_url("/api/homework/review"),
                method="POST",
                headers=stu1_h,
                body=json.dumps({
                    "student_name": "עידן כהן",
                    "repo_url": "https://github.com/test-async/slow-repo",
                }),
            )
        )

        # Give Tornado 50ms so the slow worker thread is actively sleeping in GitHub I/O
        await asyncio.sleep(0.05)

        # Now another student refreshes /api/state, votes in poll, AND checks in attendance concurrently!
        t_state0 = time.perf_counter()
        state_resp = await self.http_client.fetch(self.get_url("/api/state"), headers=stu2_h)
        state_ms = (time.perf_counter() - t_state0) * 1000.0

        t_poll0 = time.perf_counter()
        poll_resp = await self.http_client.fetch(
            self.get_url("/api/polls/vote"),
            method="POST",
            headers=stu2_h,
            body=json.dumps({"poll_id": poll_id, "option": poll_opt}),
        )
        poll_ms = (time.perf_counter() - t_poll0) * 1000.0

        t_chk0 = time.perf_counter()
        chk_resp = await self.http_client.fetch(
            self.get_url("/api/attendance/checkin"),
            method="POST",
            headers=stu2_h,
            body=json.dumps({
                "claimed_box_id": 3,
                "session_id": self.ctx.attendance_service.session_id,
                "session_token": self.ctx.attendance_service.session_token,
            }),
        )
        chk_ms = (time.perf_counter() - t_chk0) * 1000.0

        self.assertEqual(state_resp.code, 200)
        self.assertEqual(poll_resp.code, 200)
        self.assertEqual(chk_resp.code, 200)

        # All 3 classroom real-time requests MUST finish in < 300ms while the 1.2s review is still running!
        self.assertLess(state_ms, 300.0, f"/api/state was blocked ({state_ms:.1f} ms)")
        self.assertLess(poll_ms, 300.0, f"/api/polls/vote was blocked ({poll_ms:.1f} ms)")
        self.assertLess(chk_ms, 300.0, f"/api/attendance/checkin was blocked ({chk_ms:.1f} ms)")
        self.assertFalse(review_future.done(), "Review should still be running in worker thread")

        # Wait for slow review to finish cleanly
        review_resp = await review_future
        total_s = time.perf_counter() - t_start
        self.assertEqual(review_resp.code, 200)
        self.assertGreaterEqual(total_s, 1.1)

    @tornado.testing.gen_test(timeout=15)
    async def test_slow_cv_photo_processing_does_not_block_concurrent_state(self) -> None:
        lec_h = await self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)
        stu_h = await self._login("עידן", "כהן", "idan@ariel.ac.il")

        orig_detect = self.ctx.headcount_service.detect_and_annotate

        def slow_detect(image_bytes: bytes):
            time.sleep(0.8)
            return orig_detect(image_bytes)

        self.ctx.headcount_service.detect_and_annotate = slow_detect

        gray = Image.new("RGB", (400, 300), color=(128, 128, 128))
        buf = io.BytesIO()
        gray.save(buf, format="JPEG")
        b64 = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

        photo_future = asyncio.ensure_future(
            self.http_client.fetch(
                self.get_url("/api/attendance/photo"),
                method="POST",
                headers=lec_h,
                body=json.dumps({"image_b64": b64}),
            )
        )
        await asyncio.sleep(0.05)

        t0 = time.perf_counter()
        state_resp = await self.http_client.fetch(self.get_url("/api/state"), headers=stu_h)
        state_ms = (time.perf_counter() - t0) * 1000.0

        self.assertEqual(state_resp.code, 200)
        self.assertLess(state_ms, 250.0, f"/api/state was blocked by CV ({state_ms:.1f} ms)")
        self.assertFalse(photo_future.done())

        photo_resp = await photo_future
        self.assertEqual(photo_resp.code, 200)

    @tornado.testing.gen_test(timeout=15)
    async def test_course_switch_during_inflight_photo_upload_rejects_stale_photo_with_409(self) -> None:
        """
        Exact regression test for the Course A -> Course B race condition:
        Start processing Course A's classroom photo, switch roster to Course B while CV is in flight,
        and verify Course A's completed CV result is rejected (409) and NEVER opens Course B!
        """
        lec_h = await self._login("בועז", "בן-משה", "boaz@ariel.ac.il", passcode="1234", is_lecturer=True)

        orig_detect = self.ctx.headcount_service.detect_and_annotate

        def slow_detect(image_bytes: bytes):
            time.sleep(0.6)
            return orig_detect(image_bytes)

        self.ctx.headcount_service.detect_and_annotate = slow_detect

        from pathlib import Path
        photo_bytes = (Path(__file__).resolve().parent.parent / "data" / "classroom_photo.jpg").read_bytes()
        b64 = "data:image/jpeg;base64," + base64.b64encode(photo_bytes).decode("ascii")

        # Launch photo upload in Course A (36 students)
        photo_future = asyncio.ensure_future(
            self.http_client.fetch(
                self.get_url("/api/attendance/photo"),
                method="POST",
                headers=lec_h,
                body=json.dumps({"image_b64": b64}),
                raise_error=False,
            )
        )
        await asyncio.sleep(0.08)

        # Switch to Course B (algorithms, 10 students) BEFORE Course A's CV finishes!
        switch_resp = await self.http_client.fetch(
            self.get_url("/api/roster/upload"),
            method="POST",
            headers=lec_h,
            body=json.dumps({"preset": "algorithms"}),
        )
        self.assertEqual(switch_resp.code, 200)

        # Wait for Course A's photo upload to finish -> MUST be rejected with 409 stale_session!
        photo_resp = await photo_future
        self.assertEqual(photo_resp.code, 409)
        photo_data = json.loads(photo_resp.body.decode("utf-8"))
        self.assertTrue(photo_data.get("stale_session"))

        # Verify Course B stayed strictly CLOSED with photo_headcount=None and 0 detected boxes!
        state_b = json.loads(
            (await self.http_client.fetch(self.get_url("/api/state"), headers=lec_h)).body.decode("utf-8")
        )["attendance"]
        self.assertEqual(len(state_b["roster"]), 10)
        self.assertFalse(state_b["is_open"])
        self.assertIsNone(state_b["photo_headcount"])
        self.assertEqual(state_b["detected_boxes"], [])


if __name__ == "__main__":
    unittest.main()
