"""End-to-end HTTP REST API integration tests using Tornado AsyncHTTPTestCase."""

import json
import tornado.testing

from app.main import ApplicationContext, create_app


class TestWebTeachingAPI(tornado.testing.AsyncHTTPTestCase):
    def get_app(self):
        self.ctx = ApplicationContext(initial_open=False)
        return create_app(self.ctx)

    def test_state_endpoint_starts_with_attendance_closed_until_lecturer_opens(self) -> None:
        resp = self.fetch("/api/state")
        self.assertEqual(resp.code, 200)
        payload = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(payload["attendance"]["photo_headcount"], 36)
        self.assertEqual(len(payload["attendance"]["roster"]), 36)
        # Attendance must be closed by default until lecturer opens it
        self.assertFalse(payload["attendance"]["is_open"])

        # Student trying to check in before lecturer opens session receives 400
        body_early = json.dumps({
            "student_name": "עידן כהן",
            "claimed_box_id": 1,
            "network_mode": "hotspot",
        })
        resp_early = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=body_early,
        )
        self.assertEqual(resp_early.code, 400)

    def test_user_login_distinguishes_student_and_lecturer(self) -> None:
        # Student login
        resp_stu = self.fetch(
            "/api/auth/login",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "first_name": "עידן",
                "last_name": "כהן",
                "email": "idan@ariel.ac.il",
            }),
        )
        self.assertEqual(resp_stu.code, 200)
        stu_data = json.loads(resp_stu.body.decode("utf-8"))
        self.assertEqual(stu_data["user"]["role"], "student")
        self.assertEqual(stu_data["user"]["full_name"], "עידן כהן")

        # Automatic Lecturer recognition by lecturer email
        resp_lec = self.fetch(
            "/api/auth/login",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "first_name": "בועז",
                "last_name": "בן משה",
                "email": "boaz@ariel.ac.il",
            }),
        )
        self.assertEqual(resp_lec.code, 200)
        lec_data = json.loads(resp_lec.body.decode("utf-8"))
        self.assertEqual(lec_data["user"]["role"], "lecturer")

    def test_hotspot_student_checkin_succeeds_after_lecturer_opens_while_remote_blocked(self) -> None:
        # Lecturer opens the attendance session
        resp_open = self.fetch(
            "/api/attendance/toggle",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({"is_open": True}),
        )
        self.assertEqual(resp_open.code, 200)

        # 1. Student in class on Hotspot (192.168.137.42) succeeds
        body_ok = json.dumps({
            "student_name": "עידן כהן",
            "student_email": "idan@ariel.ac.il",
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

    def test_single_like_per_student_enforced_on_comments_api(self) -> None:
        # First like from idan@ariel.ac.il succeeds
        resp1 = self.fetch(
            "/api/comments/upvote",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "comment_id": "CMT-001",
                "voter_key": "idan@ariel.ac.il",
                "strict": True,
            }),
        )
        self.assertEqual(resp1.code, 200)

        # Second like on same comment from idan@ariel.ac.il is rejected (400)
        resp2 = self.fetch(
            "/api/comments/upvote",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "comment_id": "CMT-001",
                "voter_key": "idan@ariel.ac.il",
                "strict": True,
            }),
        )
        self.assertEqual(resp2.code, 400)

    def test_remote_student_at_home_can_access_homework_review_and_offline_comments(self) -> None:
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

        cmt_body = json.dumps({
            "author": "סטודנט מהבית",
            "author_email": "home@ariel.ac.il",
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

    def test_attendance_cancel_self_revoke_manual_mark_and_roster_remove(self) -> None:
        lec_headers = {"Content-Type": "application/json", "X-User-Role": "lecturer", "X-User-Email": "boaz@ariel.ac.il"}
        stu_headers = {"Content-Type": "application/json", "X-User-Role": "student", "X-User-Email": "idan@ariel.ac.il"}

        # Open session
        self.fetch("/api/attendance/toggle", method="POST", headers=lec_headers, body=json.dumps({"is_open": True}))

        # Student checks in then cancels self check-in
        r_chk = self.fetch(
            "/api/attendance/checkin",
            method="POST",
            headers=stu_headers,
            body=json.dumps({"student_name": "עידן כהן", "student_email": "idan@ariel.ac.il", "claimed_box_id": 1, "network_mode": "hotspot"}),
        )
        self.assertEqual(r_chk.code, 200)
        r_cancel = self.fetch(
            "/api/attendance/cancel_self",
            method="POST",
            headers=stu_headers,
            body=json.dumps({"student_name": "עידן כהן", "student_email": "idan@ariel.ac.il"}),
        )
        self.assertEqual(r_cancel.code, 200)
        self.assertEqual(json.loads(r_cancel.body.decode("utf-8"))["attendance"]["validation"]["reported_count"], 0)

        # Lecturer manual mark + revoke
        r_man = self.fetch(
            "/api/attendance/manual_mark",
            method="POST",
            headers=lec_headers,
            body=json.dumps({"student_name": "נועה לוי"}),
        )
        self.assertEqual(r_man.code, 200)
        self.assertEqual(json.loads(r_man.body.decode("utf-8"))["attendance"]["validation"]["reported_count"], 1)

        r_rev = self.fetch(
            "/api/attendance/revoke",
            method="POST",
            headers=lec_headers,
            body=json.dumps({"student_name": "נועה לוי"}),
        )
        self.assertEqual(r_rev.code, 200)
        self.assertEqual(json.loads(r_rev.body.decode("utf-8"))["attendance"]["validation"]["reported_count"], 0)

        # Student cannot remove from roster (403); Lecturer can (200)
        r_forbid = self.fetch("/api/roster/remove", method="POST", headers=stu_headers, body=json.dumps({"student_name": "נועה לוי"}))
        self.assertEqual(r_forbid.code, 403)
        r_rem = self.fetch("/api/roster/remove", method="POST", headers=lec_headers, body=json.dumps({"student_name": "נועה לוי"}))
        self.assertEqual(r_rem.code, 200)

    def test_comment_edit_and_delete_rbac_enforcement(self) -> None:
        idan_h = {"Content-Type": "application/json", "X-User-Role": "student", "X-User-Email": "idan@ariel.ac.il"}
        noa_h = {"Content-Type": "application/json", "X-User-Role": "student", "X-User-Email": "noa@ariel.ac.il"}

        r_add = self.fetch(
            "/api/comments",
            method="POST",
            headers=idan_h,
            body=json.dumps({"author": "עידן כהן", "author_email": "idan@ariel.ac.il", "text": "שאלה מקורית"}),
        )
        cid = json.loads(r_add.body.decode("utf-8"))["comment"]["comment_id"]

        # Another student (Noa) CANNOT edit or delete Idan's question (403)
        r_noa_del = self.fetch("/api/comments/delete", method="POST", headers=noa_h, body=json.dumps({"comment_id": cid}))
        self.assertEqual(r_noa_del.code, 403)

        # Author (Idan) CAN edit and delete his own question (200)
        r_edit = self.fetch("/api/comments/edit", method="POST", headers=idan_h, body=json.dumps({"comment_id": cid, "text": "שאלה מעודכנת"}))
        self.assertEqual(r_edit.code, 200)
        self.assertTrue(json.loads(r_edit.body.decode("utf-8"))["comment"]["edited"])

        r_del = self.fetch("/api/comments/delete", method="POST", headers=idan_h, body=json.dumps({"comment_id": cid}))
        self.assertEqual(r_del.code, 200)

    def test_poll_lifecycle_lock_reset_and_delete(self) -> None:
        lec_h = {"Content-Type": "application/json", "X-User-Role": "lecturer", "X-User-Email": "boaz@ariel.ac.il"}
        stu_h = {"Content-Type": "application/json", "X-User-Role": "student", "X-User-Email": "idan@ariel.ac.il"}

        state = json.loads(self.fetch("/api/state").body.decode("utf-8"))
        pid = state["active_poll"]["poll_id"]
        opt = state["active_poll"]["options"][0]

        # Student votes -> Lecturer resets -> Lecturer locks -> Student blocked (400) -> Lecturer deletes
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
        lec_h = {"Content-Type": "application/json", "X-User-Role": "lecturer", "X-User-Email": "boaz@ariel.ac.il"}
        stu_h = {"Content-Type": "application/json", "X-User-Role": "student", "X-User-Email": "idan@ariel.ac.il"}

        # Summary edit & delete by lecturer
        state = json.loads(self.fetch("/api/state").body.decode("utf-8"))
        sid = state["summaries"][0]["summary_id"]
        self.assertEqual(self.fetch("/api/video/edit", method="POST", headers=lec_h, body=json.dumps({"summary_id": sid, "title": "כותרת מעודכנת"})).code, 200)
        self.assertEqual(self.fetch("/api/video/delete", method="POST", headers=stu_h, body=json.dumps({"summary_id": sid})).code, 403)
        self.assertEqual(self.fetch("/api/video/delete", method="POST", headers=lec_h, body=json.dumps({"summary_id": sid})).code, 200)

        # Homework batch upload, student own delete vs lecturer delete, and CSV export
        r_batch = self.fetch("/api/homework/batch", method="POST", headers=lec_h, body=json.dumps({"use_sample_csv": True}))
        self.assertEqual(r_batch.code, 200)

        r_stu_rev = self.fetch("/api/homework/review", method="POST", headers=stu_h, body=json.dumps({"student_name": "עידן", "repo_url": "https://github.com/idan/my-ex2"}))
        self.assertEqual(r_stu_rev.code, 200)
        self.assertEqual(self.fetch("/api/homework/delete", method="POST", headers=stu_h, body=json.dumps({"repo_url": "https://github.com/idan/my-ex2"})).code, 200)

        r_exp = self.fetch("/api/homework/export")
        self.assertEqual(r_exp.code, 200)
        self.assertIn("GitHub Repo URL", r_exp.body.decode("utf-8"))

