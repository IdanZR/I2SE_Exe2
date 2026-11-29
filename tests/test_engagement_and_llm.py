"""Unit tests for EngagementService (Q&A Toggleable Likes, 0 Initial Likes & Polls Unvote) and LLMService."""

import unittest

from app.engagement_service import EngagementService
from app.llm_service import LLMService


class TestEngagementAndLLM(unittest.TestCase):
    def setUp(self) -> None:
        self.engagement = EngagementService()
        self.llm = LLMService(
            api_key="",
            github_fetcher=lambda owner, repo: {
                "default_branch": "main",
                "description": f"Test repo {owner}/{repo}",
                "language": "Python",
                "tree_paths": ["README.md", "docs/SRS.md", "docs/SoW.md", "app/core.py", "tests/test_core.py"],
                "file_contents": {
                    "README.md": "# Ex2 Project\nDocumentation and architecture overview.",
                    "docs/SRS.md": "# SRS\n```mermaid\nclassDiagram\n```",
                    "docs/SoW.md": "# Statement of Work\nDeliverables and milestones.",
                    "app/core.py": "class CoreEngine:\n    def execute(self):\n        return 1\n",
                    "tests/test_core.py": "def test_execute():\n    assert True\n",
                },
            },
        )

    def test_new_comments_start_with_zero_likes_and_support_like_toggle(self) -> None:
        c_live = self.engagement.add_comment(
            author="דניאל",
            author_email="daniel@ariel.ac.il",
            text="שאלה מהכיתה על תרשים המחלקות",
            is_anonymous=False,
            mode="live",
        )
        # Must start with 0 likes (no automatic self-like)
        self.assertEqual(c_live.to_dict()["upvotes"], 0)

        # First click adds like (+1)
        self.engagement.upvote_comment(c_live.comment_id, voter_key="idan@ariel.ac.il", toggle=True)
        self.assertEqual(c_live.to_dict(viewer_email="idan@ariel.ac.il")["upvotes"], 1)
        self.assertTrue(c_live.to_dict(viewer_email="idan@ariel.ac.il")["liked_by_me"])

        # Second click by same user removes like (-1)
        self.engagement.upvote_comment(c_live.comment_id, voter_key="idan@ariel.ac.il", toggle=True)
        self.assertEqual(c_live.to_dict(viewer_email="idan@ariel.ac.il")["upvotes"], 0)
        self.assertFalse(c_live.to_dict(viewer_email="idan@ariel.ac.il")["liked_by_me"])

    def test_live_and_offline_comments_sorting_by_upvotes(self) -> None:
        c_anon = self.engagement.add_comment(
            author="מאיה",
            text="שאלה אנונימית מהבית על מטלה 2",
            is_anonymous=True,
            mode="offline",
        )
        self.assertIn("אנונימי", c_anon.to_dict()["author"])
        self.assertEqual(c_anon.mode, "offline")

        # Upvote c_anon by 8 distinct voters so it bubbles to #1
        for v in ("v1", "v2", "v3", "v4", "v5", "v6", "v7", "v8"):
            self.engagement.upvote_comment(c_anon.comment_id, voter_key=v)

        comments = self.engagement.list_comments()
        self.assertEqual(comments[0]["comment_id"], c_anon.comment_id)
        self.assertEqual(comments[0]["upvotes"], 8)

    def test_in_app_kiss_poll_creation_vote_and_unvote(self) -> None:
        poll = self.engagement.create_poll(
            question="האם עקרון ה-KISS ברור?",
            options=["כן", "חלקית", "לא"],
        )
        self.engagement.vote_poll(poll.poll_id, "כן", voter_key="student_1")
        self.engagement.vote_poll(poll.poll_id, "כן", voter_key="student_2")
        self.engagement.vote_poll(poll.poll_id, "חלקית", voter_key="student_3")

        # In strict mode, duplicate vote raises ValueError
        with self.assertRaises(ValueError):
            self.engagement.vote_poll(poll.poll_id, "לא", voter_key="student_1", allow_toggle_or_change=False)

        # In interactive toggle mode, clicking the same option cancels the vote!
        self.engagement.vote_poll(poll.poll_id, "כן", voter_key="student_1", allow_toggle_or_change=True)
        active = self.engagement.get_active_poll(viewer_email="student_1")
        self.assertFalse(active["has_voted"])
        self.assertEqual(active["total_votes"], 2)

    def test_video_transcript_summarization(self) -> None:
        transcript = (
            "00:05:00 Lecturer: Today we design the SRS and UML Class Diagrams for Ex2.\n"
            "00:12:00 Student Question: How do we test NetworkGuard?\n"
            "00:25:00 Lecturer: Submit homework by 25/11/2026."
        )
        summary = self.llm.summarize_transcript("הרצאת בדיקה", transcript)
        self.assertEqual(summary.title, "הרצאת בדיקה")
        self.assertGreaterEqual(len(summary.key_concepts), 1)
        self.assertGreaterEqual(len(summary.questions_raised), 1)
        self.assertGreaterEqual(len(summary.action_items), 1)

    def test_homework_deep_review_and_peer_comparison(self) -> None:
        rev = self.llm.review_repository(
            repo_url="https://github.com/test-student/Ex2-Project",
            student_name="סטודנט בדיקה",
        )
        self.assertGreaterEqual(rev.overall_score, 50)
        self.assertLessEqual(rev.overall_score, 100)

        comparison = self.llm.compare_repositories()
        self.assertGreaterEqual(comparison["count"], 2)
        self.assertIn("overall", comparison["class_averages"])
        self.assertTrue(len(comparison["ranked_reviews"]) >= 2)


if __name__ == "__main__":
    unittest.main()
