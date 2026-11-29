"""Sprint 4 tests: Real GitHub AST code inspection, URL validation/canonicalization, honest extractive summaries, Gemini fallback labeling, and media upload."""

import json
import unittest
from unittest.mock import MagicMock, patch

import tornado.testing

from app.llm_service import LLMService
from app.main import ApplicationContext, create_app


RICH_REPO_PAYLOAD = {
    "default_branch": "main",
    "description": "Full OOP project with docs and tests",
    "language": "Python",
    "tree_paths": [
        "README.md",
        "docs/SRS.md",
        "docs/SoW.md",
        "docs/ARCHITECTURE.md",
        "app/models.py",
        "app/service.py",
        "app/controller.py",
        "tests/test_service.py",
        "tests/test_controller.py",
    ],
    "file_contents": {
        "README.md": "# Full OOP Teaching System\n" + ("Detailed architecture and setup instructions. " * 40),
        "docs/SRS.md": "# Software Requirements Specification\nRequirements list.",
        "docs/SoW.md": "# Statement of Work\nScope and schedule.",
        "docs/ARCHITECTURE.md": "# Architecture\n```mermaid\nclassDiagram\n  Service --> Model\n```",
        "app/models.py": (
            '"""Domain models."""\n'
            "class User:\n    pass\n"
            "class Session:\n    pass\n"
            "class Attendance:\n    pass\n"
        ),
        "app/service.py": (
            '"""Core services."""\n'
            "class AuthService:\n    def login(self): pass\n"
            "class AttendanceService:\n    def check_in(self): pass\n"
        ),
        "app/controller.py": "class WebController:\n    def handle(self): pass\n",
        "tests/test_service.py": (
            "def test_login(): assert True\n"
            "def test_checkin(): assert True\n"
            "def test_collision(): assert True\n"
            "def test_export(): assert True\n"
        ),
        "tests/test_controller.py": (
            "def test_route_get(): assert True\n"
            "def test_route_post(): assert True\n"
        ),
    },
}

EMPTY_REPO_PAYLOAD = {
    "default_branch": "main",
    "description": "Minimal empty repo",
    "language": "Unknown",
    "tree_paths": ["notes.txt"],
    "file_contents": {"notes.txt": "hello world"},
}


class TestSprint4LLMAndGitHubHonesty(unittest.TestCase):
    def test_invalid_github_urls_are_strictly_rejected(self) -> None:
        llm = LLMService(api_key="", seed_demo=False)
        for bad_url in (
            "not-a-github-url",
            "https://example.com/user/repo",
            "https://github.com/onlyowner",
            "ftp://github.com/owner/repo",
            "",
        ):
            with self.assertRaises(ValueError, msg=f"Must reject invalid URL: {bad_url!r}"):
                llm.review_repository(bad_url)

    def test_trailing_slash_and_case_canonicalize_to_identical_score_and_single_entry(self) -> None:
        llm = LLMService(
            api_key="",
            seed_demo=False,
            github_fetcher=lambda owner, repo: RICH_REPO_PAYLOAD,
        )
        r1 = llm.review_repository("https://github.com/IdanZR/zoomProject", student_name="עידן")
        r2 = llm.review_repository("https://github.com/IdanZR/zoomProject/", student_name="עידן")
        r3 = llm.review_repository("https://github.com/idanzr/zoomproject.git", student_name="עידן")

        self.assertEqual(r1.overall_score, r2.overall_score)
        self.assertEqual(r2.overall_score, r3.overall_score)
        self.assertEqual(r1.oop_score, r2.oop_score)
        self.assertEqual(r1.docs_score, r2.docs_score)
        self.assertEqual(r1.tests_score, r2.tests_score)
        # Must NOT create duplicate cohort entries
        self.assertEqual(llm.compare_repositories()["count"], 1)

    def test_real_ast_analysis_distinguishes_rich_repo_from_empty_repo(self) -> None:
        def fetcher(owner: str, repo: str):
            return RICH_REPO_PAYLOAD if repo == "rich-project" else EMPTY_REPO_PAYLOAD

        llm = LLMService(api_key="", seed_demo=False, github_fetcher=fetcher)
        rich = llm.review_repository("https://github.com/team/rich-project", student_name="Rich")
        empty = llm.review_repository("https://github.com/team/empty-project", student_name="Empty")

        self.assertGreater(rich.overall_score, empty.overall_score + 40)
        self.assertIn("README.md", rich.files_inspected)
        self.assertIn("app/service.py", rich.files_inspected)
        self.assertIn("tests/test_service.py", rich.files_inspected)
        self.assertGreater(rich.tests_score, empty.tests_score + 30)
        self.assertIn("AuthService", " ".join(rich.strengths))

    def test_photosynthesis_transcript_never_hallucinates_oop_or_hotspot(self) -> None:
        llm = LLMService(api_key="", seed_demo=False)
        transcript = (
            "00:01:00 מרצה: היום נלמד על תהליך הפוטוסינתזה בצמחים ירוקים.\n"
            "00:03:20 מרצה: הכלורופיל שבכלורופלסטים קולט אנרגיית אור מן השמש וממיר מים ופחמן דו-חמצני לגלוקוז וחמצן.\n"
            "00:06:10 סטודנטית: מדוע שלב האור מתרחש דווקא בקרומי התילקואידים?\n"
            "00:07:00 מרצה: משום ששם מרוכזים הפיגמנטים והאנזימים שמייצרים ATP ו-NADPH."
        )
        summary = llm.summarize_transcript("שיעור ביולוגיה — פוטוסינתזה", transcript)
        full_text = " ".join([
            summary.overview,
            *summary.key_concepts,
            *summary.questions_raised,
            *summary.action_items,
        ]).lower()

        self.assertIn("פוטוסינתזה", full_text)
        self.assertIn("כלורופיל", full_text)
        # Must NEVER hallucinate unrelated course topics!
        for forbidden in ("hotspot", "networkguard", "25/11", "ארכיטקטורה", "srs", "sow", "מטלה 2"):
            self.assertNotIn(forbidden, full_text, f"Hallucinated unrelated topic: {forbidden}")
        self.assertIn("Local Extractive Summarizer", summary.engine_used)
        self.assertNotIn("Gemini", summary.engine_used)

    def test_gemini_failure_falls_back_honestly_without_claiming_gemini(self) -> None:
        llm = LLMService(api_key="test-key-simulated-failure", seed_demo=False)
        failing_resp = MagicMock(status_code=503)
        with patch("app.llm_service.requests.post", return_value=failing_resp):
            summary = llm.summarize_transcript(
                "הרצאת כימיה",
                "היום נלמד על קשרים קוולנטיים ומולקולות מים. קשר קוולנטי נוצר משיתוף אלקטרונים.",
            )
        self.assertIn("fallback", summary.engine_used.lower())
        self.assertIn("Local Extractive Summarizer", summary.engine_used)
        self.assertIn("קוולנט", summary.overview)

    def test_media_upload_requires_gemini_key_and_succeeds_with_multimodal_response(self) -> None:
        llm_offline = LLMService(api_key="", seed_demo=False)
        with self.assertRaises(ValueError) as ctx:
            llm_offline.summarize_media("שיעור מוקלט", b"\x00\x00\x00\x18ftypmp42", "video/mp4", "lecture.mp4")
        self.assertIn("GEMINI_API_KEY", str(ctx.exception))

        llm_online = LLMService(api_key="fake-gemini-key", seed_demo=False)
        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "overview": "סיכום מהקלטת הווידאו על מבני נתונים.",
                            "key_concepts": ["עצי חיפוש בינאריים"],
                            "questions_raised": ["מה סיבוכיות האיזון?"],
                            "action_items": ["לפתור תרגיל 3"],
                        })
                    }]
                }
            }]
        }
        with patch("app.llm_service.requests.post", return_value=ok_resp):
            summary = llm_online.summarize_media(
                "הקלטת הרצאה 5", b"\x00\x00\x00\x18ftypmp42", "video/mp4", "lec5.mp4"
            )
        self.assertEqual(summary.engine_used, "Gemini 2.5 Flash Multimodal (Audio/Video)")
        self.assertIn("מבני נתונים", summary.overview)


class TestSprint4APIValidation(tornado.testing.AsyncHTTPTestCase):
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

    def test_api_rejects_invalid_github_url_with_400(self) -> None:
        stu_h = self._login("עידן", "כהן", "idan@ariel.ac.il")
        resp = self.fetch(
            "/api/homework/review",
            method="POST",
            headers=stu_h,
            body=json.dumps({"student_name": "עידן", "repo_url": "not-a-github-url"}),
        )
        self.assertEqual(resp.code, 400)


if __name__ == "__main__":
    unittest.main()
