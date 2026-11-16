"""Domain models and value objects for the KISS Web-Based Teaching Tool."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set


@dataclass
class StudentRecord:
    """Represents a student in a dynamically loaded course roster."""

    student_id: str
    name: str
    group: str = "General"
    email: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BoundingBox:
    """Represents a numbered student detection box (#1..#N) on the classroom photo."""

    box_id: int
    x1: int
    y1: int
    x2: int
    y2: int
    confidence: float = 0.95
    row_label: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AttendanceCheckIn:
    """Represents a single student's self-reported attendance check-in."""

    student_name: str
    student_id: str
    timestamp: str
    client_ip: str
    network_verified: bool
    claimed_box_id: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationReport:
    """Cross-validation report comparing self-reported check-ins against AI photo headcount."""

    roster_count: int
    reported_count: int
    photo_headcount: int
    is_count_matched: bool
    seat_collisions: List[str] = field(default_factory=list)
    unverified_ip_attempts: int = 0
    status: str = "Pending Photo"
    details: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CommentItem:
    """Represents a real-time or offline student comment/question with +1 upvotes."""

    comment_id: str
    author: str
    text: str
    is_anonymous: bool
    mode: str  # "live" or "offline"
    upvotes: int = 1
    upvoters: Set[str] = field(default_factory=set)
    resolved: bool = False
    lecturer_reply: str = ""
    created_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "comment_id": self.comment_id,
            "author": "אנונימי (Anonymous)" if self.is_anonymous else self.author,
            "raw_author": self.author,
            "text": self.text,
            "is_anonymous": self.is_anonymous,
            "mode": self.mode,
            "upvotes": self.upvotes,
            "resolved": self.resolved,
            "lecturer_reply": self.lecturer_reply,
            "created_at": self.created_at,
        }


@dataclass
class Poll:
    """Represents an on-the-spot in-app KISS comprehension poll."""

    poll_id: str
    question: str
    options: List[str]
    votes: Dict[str, int] = field(default_factory=dict)
    voters: Set[str] = field(default_factory=set)
    is_active: bool = True
    created_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        total = sum(self.votes.values())
        percentages = {
            opt: (round((cnt / total) * 100, 1) if total > 0 else 0.0)
            for opt, cnt in self.votes.items()
        }
        return {
            "poll_id": self.poll_id,
            "question": self.question,
            "options": self.options,
            "votes": dict(self.votes),
            "percentages": percentages,
            "total_votes": total,
            "is_active": self.is_active,
            "created_at": self.created_at,
        }


@dataclass
class LectureSummary:
    """Structured ML/LLM summary for a recorded class video or transcript."""

    summary_id: str
    title: str
    overview: str
    key_concepts: List[str]
    questions_raised: List[str]
    action_items: List[str]
    created_at: str
    engine_used: str = "LLM Structured Analyzer"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RepoReviewResult:
    """Deep LLM evaluation of a student's homework repository."""

    repo_url: str
    student_name: str
    oop_score: int
    docs_score: int
    tests_score: int
    overall_score: int
    strengths: List[str]
    improvements: List[str]
    summary: str
    architecture_notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
