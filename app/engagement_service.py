"""EngagementService — Authenticated Q&A Board (1-Like-Per-Student, Categories, Lecturer Replies, Pinning) & KISS Polls."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid

from app.models import CommentItem, Poll


class EngagementService:
    """Manages Feature 2 (Q&A / Suggestions Board) and Feature 3 (In-App KISS Polls)."""

    PRESET_POLLS = {
        "comprehension": {
            "question": "עד כמה הנושא האחרון בשיעור ברור לכם?",
            "options": [
                "ברור לגמרי — אפשר להתקדם!",
                "מבין את הרוב, אשמח לדוגמה נוספת",
                "קצת הלכתי לאיבוד — כדאי לחזור על הנקודה",
            ],
        },
        "pace": {
            "question": "איך קצב ההרצאה כרגע?",
            "options": [
                "קצב מצוין ומאוזן",
                "מהיר מדי — אשמח להאט",
                "איטי מדי — אפשר להגביר קצב",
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
        c1 = CommentItem(
            comment_id="CMT-001",
            author="נועה לוי",
            author_email="noa@ariel.ac.il",
            text="אפשר להסביר שוב למה הפרדנו את מחלקת NetworkGuard ממחלקת AttendanceService לפי עקרון ה-SRP?",
            category="שאלה על החומר",
            is_anonymous=False,
            mode="live",
            upvotes=7,
            upvoters={"s1@ariel.ac.il", "s2@ariel.ac.il", "s3@ariel.ac.il", "s4@ariel.ac.il", "s5@ariel.ac.il", "s6@ariel.ac.il", "noa@ariel.ac.il"},
            resolved=False,
            pinned=False,
            lecturer_reply="שאלה מצוינת! הפרדנו כדי שנוכל לאכוף את בדיקת ה-Hotspot רק על הנוכחות ולהשאיר את בדיקת המטלות פתוחה מהבית.",
            created_at=datetime.now().strftime("%H:%M"),
        )
        c2 = CommentItem(
            comment_id="CMT-002",
            author="דניאל מזרחי",
            author_email="daniel@ariel.ac.il",
            text="הצעה: כדאי להעלות את תרשים ה-Sequence Diagram של ההצלבה גם ל-README הראשי לקראת ההגשה.",
            category="הצעה לשיפור",
            is_anonymous=True,
            mode="offline",
            upvotes=4,
            upvoters={"u1@ariel.ac.il", "u2@ariel.ac.il", "u3@ariel.ac.il", "daniel@ariel.ac.il"},
            resolved=False,
            pinned=False,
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
        author_email: str = "",
        category: str = "שאלה על החומר",
    ) -> CommentItem:
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("תוכן השאלה או ההערה אינו יכול להיות ריק.")

        clean_author = (author or "").strip() or "סטודנט"
        clean_email = (author_email or clean_author).strip().lower()
        cid = "CMT-" + uuid.uuid4().hex[:6].upper()
        item = CommentItem(
            comment_id=cid,
            author=clean_author,
            author_email=clean_email,
            text=clean_text,
            category=category or "שאלה על החומר",
            is_anonymous=bool(is_anonymous),
            mode="offline" if mode == "offline" else "live",
            upvotes=1,
            upvoters={clean_email},
            resolved=False,
            pinned=False,
            created_at=datetime.now().strftime("%H:%M"),
        )
        self._comments[cid] = item
        return item

    def upvote_comment(
        self,
        comment_id: str,
        voter_key: str,
        strict_single_like: bool = False,
    ) -> CommentItem:
        """
        Increment the +1 like counter on a comment (strictly 1 like per unique user email/voter_key).
        """
        if comment_id not in self._comments:
            raise KeyError(f"Comment '{comment_id}' not found.")
        item = self._comments[comment_id]
        voter = (voter_key or "").strip().lower()
        if not voter:
            raise ValueError("נדרש זיהוי משתמש (Email) כדי לסמן לייק.")

        if voter in item.upvoters:
            if strict_single_like:
                raise ValueError("כבר סימנת לייק (+1) על שאלה זו! כל סטודנט יכול לסמן לייק פעם אחת בלבד.")
            return item

        item.upvoters.add(voter)
        item.upvotes = len(item.upvoters)
        return item

    def resolve_comment(
        self,
        comment_id: str,
        lecturer_reply: str = "",
        toggle_pin: bool = False,
    ) -> CommentItem:
        """Mark a student comment resolved/answered, attach lecturer reply, or pin to top."""
        if comment_id not in self._comments:
            raise KeyError(f"Comment '{comment_id}' not found.")
        item = self._comments[comment_id]
        if toggle_pin:
            item.pinned = not item.pinned
        elif lecturer_reply and lecturer_reply.strip():
            item.lecturer_reply = lecturer_reply.strip()
            item.resolved = True
        else:
            item.resolved = not item.resolved
        return item

    def list_comments(self, viewer_email: str = "") -> List[Dict[str, Any]]:
        """Return comments sorted by: pinned first, unresolved second, then descending by +1 likes."""
        ordered = sorted(
            self._comments.values(),
            key=lambda c: (not c.pinned, c.resolved, -len(c.upvoters), c.comment_id),
        )
        return [c.to_dict(viewer_email=viewer_email) for c in ordered]

    # ------------------------------------------------------------------
    # Feature 3: On-the-Spot In-App KISS Polls
    # ------------------------------------------------------------------

    def create_poll(
        self,
        question: str,
        options: List[str],
    ) -> Poll:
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
            voter_choices={},
            is_active=True,
            created_at=datetime.now().strftime("%H:%M:%S"),
        )
        self._polls[pid] = poll
        return poll

    def create_preset_poll(self, preset_key: str) -> Poll:
        if preset_key not in self.PRESET_POLLS:
            raise KeyError(f"Unknown preset poll key: {preset_key}")
        tpl = self.PRESET_POLLS[preset_key]
        return self.create_poll(question=tpl["question"], options=tpl["options"])

    def vote_poll(self, poll_id: str, option: str, voter_key: str) -> Poll:
        if poll_id not in self._polls:
            raise KeyError(f"Poll '{poll_id}' not found.")
        poll = self._polls[poll_id]
        if not poll.is_active:
            raise ValueError("הסקר הזה נסגר להצבעה.")
        if option not in poll.votes:
            raise ValueError(f"אפשרות הצבעה לא חוקית: {option}")

        voter = (voter_key or "").strip().lower()
        if not voter:
            raise ValueError("נדרש זיהוי סטודנט להצבעה.")
        if voter in poll.voters:
            raise ValueError("כבר הצבעת בסקר זה! כל סטודנט רשאי להצביע פעם אחת בלבד.")

        poll.voters.add(voter)
        poll.voter_choices[voter] = option
        poll.votes[option] += 1
        return poll

    def get_active_poll(self, viewer_email: str = "") -> Optional[Dict[str, Any]]:
        for poll in reversed(list(self._polls.values())):
            if poll.is_active:
                return poll.to_dict(viewer_email=viewer_email)
        return None

    def list_polls(self, viewer_email: str = "") -> List[Dict[str, Any]]:
        return [p.to_dict(viewer_email=viewer_email) for p in reversed(list(self._polls.values()))]
