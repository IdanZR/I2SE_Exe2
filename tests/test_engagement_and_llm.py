"""Unit tests for EngagementService (Q&A +1 Upvotes & KISS Polls) and LLMService (Video Summary & Homework Review)."""

import unittest

from app.engagement_service import EngagementService
from app.llm_service import LLMService


class TestEngagementAndLLM(unittest.TestCase):
    def setUp(self) -> None:
        self.engagement = EngagementService()
        self.llm = LLMService()

    def test_live_and_offline_comments_with_upvotes(self) -> None:
        c_live = self.engagement.add_comment(
            author="דניאל",
            text="שאלה מהכיתה על תרשים המחלקות",
            is_anonymous=False,
            mode="live",
        )
        c_anon = self.engagement.add_comment(
            author="מאיה",
            text="שאלה אנונימית מהבית על מטלה 2",
            is_anonymous=True,
            mode="offline",
        )
        self.assertEqual(c_live.to_dict()["author"], "דניאל")
        self.assertIn("אנונימי", c_anon.to_dict()["author"])
        self.assertEqual(c_anon.mode, "offline")

        # Upvote c_anon multiple times by distinct voters so it bubbles up
        for v in ("v1", "v2", "v3", "v4", "v5", "v6", "v7", "v8"):
            self.engagement.upvote_comment(c_anon.comment_id, voter_key=v)

        comments = self.engagement.list_comments()
        self.assertEqual(comments[0]["comment_id"], c_anon.comment_id)
        self.assertEqual(comments[0]["upvotes"], 9)

    def test_in_app_kiss_poll_creation_and_single_vote_enforcement(self) -> None:
        poll = self.engagement.create_poll(
            question="האם עקרון ה-KISS ברור?",
            options=["כן", "חלקית", "לא"],
        )
        self.engagement.vote_poll(poll.poll_id, "כן", voter_key="student_1")
        self.engagement.vote_poll(poll.poll_id, "כן", voter_key="student_2")
        self.engagement.vote_poll(poll.poll_id, "חלקית", voter_key="student_3")

        # Duplicate vote from same student_1 must raise ValueError
        with self.assertRaises(ValueError):
            self.engagement.vote_poll(poll.poll_id, "לא", voter_key="student_1")

        active = self.engagement.get_active_poll()
        self.assertIsNotNone(active)
        self.assertEqual(active["total_votes"], 3)
        self.assertAlmostEqual(active["percentages"]["כן"], 66.7, places=1)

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
        self.assertGreaterEqual(comparison["count"], 4)
        self.assertIn("overall", comparison["class_averages"])
        self.assertTrue(len(comparison["ranked_reviews"]) >= 4)


if __name__ == "__main__":
    unittest.main()
