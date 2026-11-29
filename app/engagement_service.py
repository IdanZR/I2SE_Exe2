"""EngagementService — University Discussion Board (Toggleable Single Like, 0 Initial Likes) & Polls (With Unvote)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid

from app.models import CommentItem, Poll


class EngagementService:
    """Manages Feature 2 (Q&A / Suggestions Board) and Feature 3 (In-App Polls)."""

    PRESET_POLLS = {
        "comprehension": {
            "question": "עד כמה הנושא האחרון שהוצג בהרצאה ברור?",
            "options": [
                "ברור לחלוטין — ניתן להמשיך",
                "מובן בחלקו — אשמח לדוגמה נוספת",
                "נדרש הסבר נוסף על הנקודה האחרונה",
            ],
        },
        "pace": {
            "question": "מה דעתכם על קצב התקדמות השיעור?",
            "options": [
                "קצב מתאים",
                "מהיר מדי",
                "איטי מדי",
            ],
        },
        "design_choice": {
            "question": "איזה תבנית עיצוב (Design Pattern) מתאימה ביותר לבעיה שהוצגה?",
            "options": [
                "Strategy / Dependency Injection",
                "Observer",
                "Factory Method",
                "Facade",
            ],
        },
    }

    def __init__(self, seed_demo: bool = True) -> None:
        self._comments: Dict[str, CommentItem] = {}
        self._polls: Dict[str, Poll] = {}
        if seed_demo:
            self._seed_initial_data()

    def _seed_initial_data(self) -> None:
        c1 = CommentItem(
            comment_id="CMT-001",
            author="נועה לוי",
            author_email="noa@ariel.ac.il",
            text="אפשר להסביר שוב מדוע הפרדנו את מחלקת NetworkGuard ממחלקת AttendanceService לפי עקרון ה-SRP?",
            category="שאלה על החומר",
            is_anonymous=False,
            mode="live",
            upvotes=7,
            upvoters={
                "s1@ariel.ac.il",
                "s2@ariel.ac.il",
                "s3@ariel.ac.il",
                "s4@ariel.ac.il",
                "s5@ariel.ac.il",
                "s6@ariel.ac.il",
                "s7@ariel.ac.il",
            },
            resolved=False,
            pinned=False,
            lecturer_reply="הפרדנו את בדיקת הרשת כדי שרק נקודת הקצה של הנוכחות תדרוש Hotspot כיתתי, בעוד שכלי המטלות וסיכומי השיעור יישארו זמינים מהבית.",
            created_at=datetime.now().strftime("%H:%M"),
        )
        c2 = CommentItem(
            comment_id="CMT-002",
            author="דניאל מזרחי",
            author_email="daniel@ariel.ac.il",
            text="מומלץ להוסיף קישור ישיר לתרשימי ה-Sequence Diagrams מתוך מסמך ה-README הראשי.",
            category="הצעה לשיפור",
            is_anonymous=True,
            mode="offline",
            upvotes=4,
            upvoters={"u1@ariel.ac.il", "u2@ariel.ac.il", "u3@ariel.ac.il", "u4@ariel.ac.il"},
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
        """Create a new question/comment starting with 0 likes (no automatic self-like)."""
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("תוכן השאלה אינו יכול להיות ריק.")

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
            upvotes=0,
            upvoters=set(),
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
        toggle: bool = True,
    ) -> CommentItem:
        """
        Toggle or add a student's like on a question (max 1 like per student; clicking again removes the like).
        """
        if comment_id not in self._comments:
            raise KeyError(f"Comment '{comment_id}' not found.")
        item = self._comments[comment_id]
        voter = (voter_key or "").strip().lower()
        if not voter:
            raise ValueError("נדרש זיהוי משתמש לדירוג שאלה.")

        if voter in item.upvoters:
            if toggle:
                item.upvoters.remove(voter)
                item.upvotes = len(item.upvoters)
                return item
            raise ValueError("כבר דירגת שאלה זו.")

        item.upvoters.add(voter)
        item.upvotes = len(item.upvoters)
        return item

    def resolve_comment(
        self,
        comment_id: str,
        lecturer_reply: str = "",
        toggle_pin: bool = False,
        clear_reply: bool = False,
    ) -> CommentItem:
        if comment_id not in self._comments:
            raise KeyError(f"Comment '{comment_id}' not found.")
        item = self._comments[comment_id]
        if toggle_pin:
            item.pinned = not item.pinned
        elif clear_reply:
            item.lecturer_reply = ""
            item.resolved = False
        elif lecturer_reply and lecturer_reply.strip():
            item.lecturer_reply = lecturer_reply.strip()
            item.resolved = True
        else:
            item.resolved = not item.resolved
        return item

    def edit_comment(
        self,
        comment_id: str,
        new_text: str,
        new_category: Optional[str] = None,
        requester_email: str = "",
        requester_role: str = "student",
    ) -> CommentItem:
        """Edit an existing comment (allowed for the original author or Lecturer)."""
        if comment_id not in self._comments:
            raise KeyError(f"Comment '{comment_id}' not found.")
        item = self._comments[comment_id]
        clean_req = (requester_email or "").strip().lower()
        is_owner = bool(clean_req and clean_req == (item.author_email or "").strip().lower())
        is_lecturer = (requester_role or "").strip().lower() == "lecturer"
        if not (is_owner or is_lecturer):
            raise PermissionError("אין הרשאה לערוך שאלה של סטודנט אחר.")

        clean_text = (new_text or "").strip()
        if not clean_text:
            raise ValueError("תוכן השאלה אינו יכול להיות ריק.")
        item.text = clean_text
        if new_category and new_category.strip():
            item.category = new_category.strip()
        item.edited = True
        return item

    def delete_comment(
        self,
        comment_id: str,
        requester_email: str = "",
        requester_role: str = "student",
    ) -> bool:
        """Delete a comment (allowed for the original author or Lecturer)."""
        if comment_id not in self._comments:
            raise KeyError(f"Comment '{comment_id}' not found.")
        item = self._comments[comment_id]
        clean_req = (requester_email or "").strip().lower()
        is_owner = bool(clean_req and clean_req == (item.author_email or "").strip().lower())
        is_lecturer = (requester_role or "").strip().lower() == "lecturer"
        if not (is_owner or is_lecturer):
            raise PermissionError("אין הרשאה למחוק שאלה של סטודנט אחר.")
        del self._comments[comment_id]
        return True

    def list_comments(self, viewer_email: str = "", viewer_role: str = "student") -> List[Dict[str, Any]]:
        ordered = sorted(
            self._comments.values(),
            key=lambda c: (not c.pinned, c.resolved, -len(c.upvoters), c.comment_id),
        )
        return [c.to_dict(viewer_email=viewer_email, viewer_role=viewer_role) for c in ordered]

    # ------------------------------------------------------------------
    # Feature 3: On-the-Spot In-App Polls (With Vote Cancellation / Change)
    # ------------------------------------------------------------------

    def create_poll(
        self,
        question: str,
        options: List[str],
    ) -> Poll:
        clean_q = (question or "").strip()
        clean_opts = [o.strip() for o in (options or []) if o and o.strip()]
        if not clean_q:
            raise ValueError("שאלת הסקר אינה יכולה להיות ריקה.")
        if len(clean_opts) < 2:
            raise ValueError("סקר חייב להכיל לפחות 2 אפשרויות.")
        seen_opts = set()
        for opt in clean_opts:
            norm = opt.casefold()
            if norm in seen_opts:
                raise ValueError(f"לא ניתן ליצור סקר עם אפשרויות תשובה כפולות ('{opt}').")
            seen_opts.add(norm)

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

    def vote_poll(
        self,
        poll_id: str,
        option: Optional[str],
        voter_key: str,
        allow_toggle_or_change: bool = False,
    ) -> Poll:
        """
        Record, change, or cancel a student's vote in an active poll.
        - When allow_toggle_or_change=True (used by the interactive UI):
          clicking the same option (or passing option="" / cancel=True) removes the vote;
          clicking a different option switches the vote.
        - When allow_toggle_or_change=False (strict unit test mode):
          voting twice raises ValueError.
        """
        if poll_id not in self._polls:
            raise KeyError(f"Poll '{poll_id}' not found.")
        poll = self._polls[poll_id]
        if not poll.is_active:
            raise ValueError("הסקר סגור להצבעה.")

        voter = (voter_key or "").strip().lower()
        if not voter:
            raise ValueError("נדרש זיהוי סטודנט להצבעה.")

        # Explicit unvote / cancel vote
        if not option:
            if voter in poll.voters:
                prev_opt = poll.voter_choices.pop(voter, None)
                poll.voters.remove(voter)
                if prev_opt and prev_opt in poll.votes and poll.votes[prev_opt] > 0:
                    poll.votes[prev_opt] -= 1
            return poll

        if option not in poll.votes:
            raise ValueError(f"אפשרות הצבעה לא קיימת: {option}")

        if voter in poll.voters:
            if not allow_toggle_or_change:
                raise ValueError("כבר הצבעת בסקר זה.")
            prev_opt = poll.voter_choices.get(voter)
            if prev_opt == option:
                # Clicking the same option cancels the vote!
                poll.voters.remove(voter)
                poll.voter_choices.pop(voter, None)
                if poll.votes[option] > 0:
                    poll.votes[option] -= 1
                return poll
            else:
                # Switch vote to the new option
                if prev_opt and prev_opt in poll.votes and poll.votes[prev_opt] > 0:
                    poll.votes[prev_opt] -= 1
                poll.voter_choices[voter] = option
                poll.votes[option] += 1
                return poll

        poll.voters.add(voter)
        poll.voter_choices[voter] = option
        poll.votes[option] += 1
        return poll

    def toggle_poll_status(self, poll_id: str, activate: Optional[bool] = None) -> Poll:
        """Close/lock voting on an active poll, or reopen/reactivate any poll."""
        if poll_id not in self._polls:
            raise KeyError(f"Poll '{poll_id}' not found.")
        poll = self._polls[poll_id]
        target = (not poll.is_active) if activate is None else bool(activate)
        if target:
            for existing in self._polls.values():
                existing.is_active = False
            poll.is_active = True
        else:
            poll.is_active = False
        return poll

    def reset_poll_votes(self, poll_id: str) -> Poll:
        """Clear all recorded votes on a poll so it can be re-run cleanly."""
        if poll_id not in self._polls:
            raise KeyError(f"Poll '{poll_id}' not found.")
        poll = self._polls[poll_id]
        poll.votes = {opt: 0 for opt in poll.options}
        poll.voters.clear()
        poll.voter_choices.clear()
        return poll

    def delete_poll(self, poll_id: str) -> bool:
        """Permanently delete a poll by ID."""
        if poll_id not in self._polls:
            raise KeyError(f"Poll '{poll_id}' not found.")
        del self._polls[poll_id]
        return True

    def get_active_poll(self, viewer_email: str = "") -> Optional[Dict[str, Any]]:
        """Return the currently active poll, or the most recent closed poll if all are locked."""
        all_polls = list(reversed(list(self._polls.values())))
        for poll in all_polls:
            if poll.is_active:
                return poll.to_dict(viewer_email=viewer_email)
        return all_polls[0].to_dict(viewer_email=viewer_email) if all_polls else None

    def list_polls(self, viewer_email: str = "") -> List[Dict[str, Any]]:
        return [p.to_dict(viewer_email=viewer_email) for p in reversed(list(self._polls.values()))]
