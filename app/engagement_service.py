"""EngagementService — Real-Time/Offline Student Comments (+1 Upvotes) & On-the-Spot In-App KISS Polls."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid

from app.models import CommentItem, Poll


class EngagementService:
    """Manages Feature 2 (Q&A / Suggestions Board) and Feature 3 (In-App KISS Polls)."""

    PRESET_POLLS = {
        "comprehension": {
            "question": "עד כמה הנושא האחרון בשיעור ברור לכם? (Comprehension Check)",
            "options": [
                "ברור לגמרי — אפשר להתקדם! (Clear)",
                "מבין את הרוב, אשמח לדוגמה נוספת (Need 1 Example)",
                "קצת הלכתי לאיבוד — כדאי לחזור על הנקודה (Need Recap)",
            ],
        },
        "pace": {
            "question": "איך קצב ההרצאה כרגע? (Lecture Pace)",
            "options": [
                "קצב מצוין (Just Right)",
                "מהיר מדי — אשמח להאט (Too Fast)",
                "איטי מדי — אפשר להגביר קצב (Too Slow)",
            ],
        },
        "design_choice": {
            "question": "איזה דפוס עיצוב (Design Pattern) הכי מתאים לבעיה שעל הלוח?",
            "options": [
                "Strategy / Dependency Injection",
                "Observer / Event Bus",
                "Factory Method",
                "Singleton / Facade",
            ],
        },
    }

    def __init__(self) -> None:
        self._comments: Dict[str, CommentItem] = {}
        self._polls: Dict[str, Poll] = {}
        self._seed_initial_data()

    def _seed_initial_data(self) -> None:
        """Seed realistic initial classroom comments and an active KISS poll for immediate demo readiness."""
        c1 = CommentItem(
            comment_id="CMT-001",
            author="נועה כהן",
            text="אפשר להסביר שוב למה הפרדנו את ה-NetworkGuard ממחלקת ה-AttendanceService לפי עקרון ה-SRP?",
            is_anonymous=False,
            mode="live",
            upvotes=7,
            upvoters={"s1", "s2", "s3", "s4", "s5", "s6", "s7"},
            resolved=False,
            created_at=datetime.now().strftime("%H:%M"),
        )
        c2 = CommentItem(
            comment_id="CMT-002",
            author="סטודנט",
            text="הצעה: כדאי להעלות את תרשים ה-Sequence Diagram של ההצלבה גם ל-README הראשי לקראת ההגשה.",
            is_anonymous=True,
            mode="offline",
            upvotes=4,
            upvoters={"s1", "s2", "s3", "s4"},
            resolved=False,
            created_at=datetime.now().strftime("%H:%M"),
        )
        self._comments[c1.comment_id] = c1
        self._comments[c2.comment_id] = c2

        preset = self.PRESET_POLLS["comprehension"]
        self.create_poll(question=preset["question"], options=preset["options"])

    # ------------------------------------------------------------------
    # Feature 2: Real-Time & Offline Comments / Suggestions
    # ------------------------------------------------------------------

    def add_comment(
        self,
        author: str,
        text: str,
        is_anonymous: bool = False,
        mode: str = "live",
    ) -> CommentItem:
        """Create a new student comment or suggestion (in real-time or offline from home)."""
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("תוכן ההערה או השאלה אינו יכול להיות ריק (Comment text is required).")

        clean_author = (author or "").strip() or "סטודנט"
        cid = "CMT-" + uuid.uuid4().hex[:6].upper()
        item = CommentItem(
            comment_id=cid,
            author=clean_author,
            text=clean_text,
            is_anonymous=bool(is_anonymous),
            mode="offline" if mode == "offline" else "live",
            upvotes=1,
            upvoters={clean_author},
            resolved=False,
            created_at=datetime.now().strftime("%H:%M"),
        )
        self._comments[cid] = item
        return item

    def upvote_comment(self, comment_id: str, voter_key: str) -> CommentItem:
        """Increment the +1 upvote counter on a comment (once per distinct voter_key)."""
        if comment_id not in self._comments:
            raise KeyError(f"Comment '{comment_id}' not found.")
        item = self._comments[comment_id]
        voter = (voter_key or "").strip() or uuid.uuid4().hex
        if voter not in item.upvoters:
            item.upvoters.add(voter)
            item.upvotes = len(item.upvoters)
        return item

    def resolve_comment(self, comment_id: str, lecturer_reply: str = "") -> CommentItem:
        """Mark a student comment as resolved/answered by the lecturer."""
        if comment_id not in self._comments:
            raise KeyError(f"Comment '{comment_id}' not found.")
        item = self._comments[comment_id]
        item.resolved = not item.resolved
        if lecturer_reply and lecturer_reply.strip():
            item.lecturer_reply = lecturer_reply.strip()
        return item

    def list_comments(self) -> List[Dict[str, Any]]:
        """Return comments sorted by unresolved first, then descending by +1 upvotes."""
        ordered = sorted(
            self._comments.values(),
            key=lambda c: (c.resolved, -c.upvotes, c.comment_id),
        )
        return [c.to_dict() for c in ordered]

    # ------------------------------------------------------------------
    # Feature 3: On-the-Spot In-App KISS Polls
    # ------------------------------------------------------------------

    def create_poll(
        self,
        question: str,
        options: List[str],
    ) -> Poll:
        """Create a new active poll inside the web application and deactivate older polls."""
        clean_q = (question or "").strip()
        clean_opts = [o.strip() for o in (options or []) if o and o.strip()]
        if not clean_q:
            raise ValueError("Poll question cannot be empty.")
        if len(clean_opts) < 2:
            raise ValueError("Poll must have at least 2 options.")

        for existing in self._polls.values():
            existing.is_active = False

        pid = "POLL-" + uuid.uuid4().hex[:6].upper()
        poll = Poll(
            poll_id=pid,
            question=clean_q,
            options=clean_opts,
            votes={opt: 0 for opt in clean_opts},
            voters=set(),
            is_active=True,
            created_at=datetime.now().strftime("%H:%M:%S"),
        )
        self._polls[pid] = poll
        return poll

    def create_preset_poll(self, preset_key: str) -> Poll:
        """Create an on-the-spot poll from one of the built-in 1-click KISS templates."""
        if preset_key not in self.PRESET_POLLS:
            raise KeyError(f"Unknown preset poll key: {preset_key}")
        tpl = self.PRESET_POLLS[preset_key]
        return self.create_poll(question=tpl["question"], options=tpl["options"])

    def vote_poll(self, poll_id: str, option: str, voter_key: str) -> Poll:
        """Record a student's vote in an active poll (enforces one vote per student per poll)."""
        if poll_id not in self._polls:
            raise KeyError(f"Poll '{poll_id}' not found.")
        poll = self._polls[poll_id]
        if not poll.is_active:
            raise ValueError("הסקר הזה כבר נסגר להצבעה (Poll is closed).")
        if option not in poll.votes:
            raise ValueError(f"אפשרות הצבעה לא חוקית: {option}")

        voter = (voter_key or "").strip()
        if not voter:
            raise ValueError("Voter identifier is required.")
        if voter in poll.voters:
            raise ValueError("כבר הצבעת בסקר זה! (You have already voted in this poll).")

        poll.voters.add(voter)
        poll.votes[option] += 1
        return poll

    def get_active_poll(self) -> Optional[Dict[str, Any]]:
        """Return the currently active poll for the Student and Lecturer views."""
        for poll in reversed(list(self._polls.values())):
            if poll.is_active:
                return poll.to_dict()
        return None

    def list_polls(self) -> List[Dict[str, Any]]:
        """Return all polls (newest first)."""
        return [p.to_dict() for p in reversed(list(self._polls.values()))]
