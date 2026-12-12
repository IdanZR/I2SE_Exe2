"""SQLiteStore — Durable local SQLite persistence across server restarts."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Iterator, List, Optional

from app.models import (
    AttendanceCheckIn,
    BoundingBox,
    CommentItem,
    LectureSummary,
    Poll,
    RepoReviewResult,
    StudentRecord,
)


class SQLiteStore:
    """
    Persists all runtime domain state (roster, attendance session + photo + check-ins,
    discussion comments, polls, lecture summaries, and homework reviews) in a local
    SQLite database so server restarts never lose user data or revert to demo defaults.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS app_meta (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    course_name TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    session_token TEXT NOT NULL,
                    is_open INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    photo_headcount INTEGER,
                    photo_version INTEGER NOT NULL,
                    unverified_ip_attempts INTEGER NOT NULL,
                    detected_boxes_json TEXT NOT NULL,
                    photo_blob BLOB
                );

                CREATE TABLE IF NOT EXISTS roster (
                    student_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    group_name TEXT NOT NULL,
                    email TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS check_ins (
                    student_id TEXT PRIMARY KEY,
                    student_name TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    client_ip TEXT NOT NULL,
                    network_verified INTEGER NOT NULL,
                    claimed_box_id INTEGER,
                    student_email TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS comments (
                    comment_id TEXT PRIMARY KEY,
                    author TEXT NOT NULL,
                    author_email TEXT NOT NULL,
                    text TEXT NOT NULL,
                    category TEXT NOT NULL,
                    is_anonymous INTEGER NOT NULL,
                    mode TEXT NOT NULL,
                    upvoters_json TEXT NOT NULL,
                    resolved INTEGER NOT NULL,
                    pinned INTEGER NOT NULL,
                    edited INTEGER NOT NULL,
                    lecturer_reply TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS polls (
                    poll_id TEXT PRIMARY KEY,
                    question TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    votes_json TEXT NOT NULL,
                    voters_json TEXT NOT NULL,
                    voter_choices_json TEXT NOT NULL,
                    is_active INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    sort_order INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS summaries (
                    summary_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    overview TEXT NOT NULL,
                    key_concepts_json TEXT NOT NULL,
                    questions_raised_json TEXT NOT NULL,
                    action_items_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    engine_used TEXT NOT NULL,
                    sort_order INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS homework_reviews (
                    repo_url TEXT PRIMARY KEY,
                    student_name TEXT NOT NULL,
                    oop_score INTEGER NOT NULL,
                    docs_score INTEGER NOT NULL,
                    tests_score INTEGER NOT NULL,
                    overall_score INTEGER NOT NULL,
                    strengths_json TEXT NOT NULL,
                    improvements_json TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    architecture_notes TEXT NOT NULL,
                    submitted_by_email TEXT NOT NULL,
                    files_inspected_json TEXT NOT NULL DEFAULT '[]',
                    analysis_engine TEXT NOT NULL DEFAULT 'GitHub REST API + Static AST Code Analyzer'
                );
                """
            )
            # Safe migration for existing databases created prior to Sprint 4
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(homework_reviews)").fetchall()
            }
            if "files_inspected_json" not in cols:
                conn.execute(
                    "ALTER TABLE homework_reviews ADD COLUMN files_inspected_json TEXT NOT NULL DEFAULT '[]'"
                )
            if "analysis_engine" not in cols:
                conn.execute(
                    "ALTER TABLE homework_reviews ADD COLUMN analysis_engine TEXT NOT NULL DEFAULT 'GitHub REST API + Static AST Code Analyzer'"
                )
            meta_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(app_meta)").fetchall()
            }
            if "authorized_classroom_ip" not in meta_cols:
                conn.execute(
                    "ALTER TABLE app_meta ADD COLUMN authorized_classroom_ip TEXT NOT NULL DEFAULT ''"
                )
            if "photo_width" not in meta_cols:
                conn.execute(
                    "ALTER TABLE app_meta ADD COLUMN photo_width INTEGER NOT NULL DEFAULT 0"
                )
            if "photo_height" not in meta_cols:
                conn.execute(
                    "ALTER TABLE app_meta ADD COLUMN photo_height INTEGER NOT NULL DEFAULT 0"
                )

    def has_persisted_state(self) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT 1 FROM app_meta WHERE id = 1").fetchone()
            return row is not None

    def save_context(self, ctx: Any) -> None:
        """Atomically persist all services from ApplicationContext into SQLite."""
        att = ctx.attendance_service
        roster = ctx.roster_service
        eng = ctx.engagement_service
        llm = ctx.llm_service

        boxes_json = json.dumps([b.to_dict() for b in att.detected_boxes], ensure_ascii=False)
        photo_blob = bytes(ctx.latest_raw_photo_bytes) if ctx.latest_raw_photo_bytes else b""

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO app_meta (
                    id, course_name, session_id, session_token, is_open, created_at,
                    photo_headcount, photo_version, unverified_ip_attempts,
                    detected_boxes_json, photo_blob, authorized_classroom_ip,
                    photo_width, photo_height
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    roster.course_name,
                    att.session_id,
                    att.session_token,
                    1 if att.is_open else 0,
                    att.created_at,
                    att.photo_headcount,
                    att.photo_version,
                    att.unverified_ip_attempts,
                    boxes_json,
                    photo_blob,
                    getattr(att, "authorized_classroom_ip", "") or "",
                    int(getattr(att, "photo_width", 0) or 0),
                    int(getattr(att, "photo_height", 0) or 0),
                ),
            )

            conn.execute("DELETE FROM roster")
            conn.executemany(
                "INSERT INTO roster (student_id, name, group_name, email) VALUES (?, ?, ?, ?)",
                [(s.student_id, s.name, s.group, s.email) for s in roster.get_roster()],
            )

            conn.execute("DELETE FROM check_ins")
            conn.executemany(
                """
                INSERT INTO check_ins (
                    student_id, student_name, timestamp, client_ip,
                    network_verified, claimed_box_id, student_email
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.student_id,
                        c.student_name,
                        c.timestamp,
                        c.client_ip,
                        1 if c.network_verified else 0,
                        c.claimed_box_id,
                        c.student_email,
                    )
                    for c in att.check_ins.values()
                ],
            )

            conn.execute("DELETE FROM comments")
            conn.executemany(
                """
                INSERT INTO comments (
                    comment_id, author, author_email, text, category, is_anonymous,
                    mode, upvoters_json, resolved, pinned, edited, lecturer_reply, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.comment_id,
                        c.author,
                        c.author_email,
                        c.text,
                        c.category,
                        1 if c.is_anonymous else 0,
                        c.mode,
                        json.dumps(sorted(c.upvoters), ensure_ascii=False),
                        1 if c.resolved else 0,
                        1 if c.pinned else 0,
                        1 if c.edited else 0,
                        c.lecturer_reply,
                        c.created_at,
                    )
                    for c in eng._comments.values()
                ],
            )

            conn.execute("DELETE FROM polls")
            conn.executemany(
                """
                INSERT INTO polls (
                    poll_id, question, options_json, votes_json, voters_json,
                    voter_choices_json, is_active, created_at, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        p.poll_id,
                        p.question,
                        json.dumps(p.options, ensure_ascii=False),
                        json.dumps(p.votes, ensure_ascii=False),
                        json.dumps(sorted(p.voters), ensure_ascii=False),
                        json.dumps(p.voter_choices, ensure_ascii=False),
                        1 if p.is_active else 0,
                        p.created_at,
                        idx,
                    )
                    for idx, p in enumerate(eng._polls.values())
                ],
            )

            conn.execute("DELETE FROM summaries")
            conn.executemany(
                """
                INSERT INTO summaries (
                    summary_id, title, overview, key_concepts_json,
                    questions_raised_json, action_items_json, created_at,
                    engine_used, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        s.summary_id,
                        s.title,
                        s.overview,
                        json.dumps(s.key_concepts, ensure_ascii=False),
                        json.dumps(s.questions_raised, ensure_ascii=False),
                        json.dumps(s.action_items, ensure_ascii=False),
                        s.created_at,
                        s.engine_used,
                        idx,
                    )
                    for idx, s in enumerate(llm._summaries)
                ],
            )

            conn.execute("DELETE FROM homework_reviews")
            conn.executemany(
                """
                INSERT INTO homework_reviews (
                    repo_url, student_name, oop_score, docs_score, tests_score,
                    overall_score, strengths_json, improvements_json, summary,
                    architecture_notes, submitted_by_email, files_inspected_json, analysis_engine
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r.repo_url,
                        r.student_name,
                        r.oop_score,
                        r.docs_score,
                        r.tests_score,
                        r.overall_score,
                        json.dumps(r.strengths, ensure_ascii=False),
                        json.dumps(r.improvements, ensure_ascii=False),
                        r.summary,
                        r.architecture_notes,
                        r.submitted_by_email,
                        json.dumps(r.files_inspected, ensure_ascii=False),
                        r.analysis_engine,
                    )
                    for r in llm._reviews.values()
                ],
            )

    def load_context(self, ctx: Any) -> bool:
        """Restore domain state from SQLite into ApplicationContext. Returns True if loaded."""
        with self._lock, self._connect() as conn:
            meta = conn.execute("SELECT * FROM app_meta WHERE id = 1").fetchone()
            if meta is None:
                return False

            att = ctx.attendance_service
            roster = ctx.roster_service
            eng = ctx.engagement_service
            llm = ctx.llm_service

            # Roster
            roster_rows = conn.execute("SELECT * FROM roster").fetchall()
            students: List[StudentRecord] = [
                StudentRecord(
                    student_id=row["student_id"],
                    name=row["name"],
                    group=row["group_name"],
                    email=row["email"],
                )
                for row in roster_rows
            ]
            roster.set_students(students, course_name=meta["course_name"])

            # Attendance metadata + photo
            att.session_id = meta["session_id"]
            att.session_token = meta["session_token"]
            att.is_open = bool(meta["is_open"])
            att.created_at = meta["created_at"]
            att.photo_headcount = meta["photo_headcount"]
            att.photo_version = int(meta["photo_version"])
            att.unverified_ip_attempts = int(meta["unverified_ip_attempts"])
            att.authorized_classroom_ip = (
                meta["authorized_classroom_ip"]
                if "authorized_classroom_ip" in meta.keys() and meta["authorized_classroom_ip"]
                else ""
            )
            att.detected_boxes = [
                BoundingBox(**b) for b in json.loads(meta["detected_boxes_json"] or "[]")
            ]
            ctx.latest_raw_photo_bytes = bytes(meta["photo_blob"]) if meta["photo_blob"] else b""
            att.photo_width = int(meta["photo_width"]) if "photo_width" in meta.keys() and meta["photo_width"] else 0
            att.photo_height = int(meta["photo_height"]) if "photo_height" in meta.keys() and meta["photo_height"] else 0
            if (att.photo_width == 0 or att.photo_height == 0) and ctx.latest_raw_photo_bytes:
                try:
                    import io as _io
                    from PIL import Image as _Image, ImageOps as _ImageOps
                    with _Image.open(_io.BytesIO(ctx.latest_raw_photo_bytes)) as _im:
                        _im = _ImageOps.exif_transpose(_im)
                        att.photo_width, att.photo_height = int(_im.size[0]), int(_im.size[1])
                except Exception:
                    pass

            # Check-ins
            att.check_ins.clear()
            for row in conn.execute("SELECT * FROM check_ins").fetchall():
                chk = AttendanceCheckIn(
                    student_name=row["student_name"],
                    student_id=row["student_id"],
                    timestamp=row["timestamp"],
                    client_ip=row["client_ip"],
                    network_verified=bool(row["network_verified"]),
                    claimed_box_id=row["claimed_box_id"],
                    student_email=row["student_email"],
                )
                att.check_ins[chk.student_id] = chk

            # Comments
            eng._comments.clear()
            for row in conn.execute("SELECT * FROM comments").fetchall():
                upvoters = set(json.loads(row["upvoters_json"] or "[]"))
                cmt = CommentItem(
                    comment_id=row["comment_id"],
                    author=row["author"],
                    author_email=row["author_email"],
                    text=row["text"],
                    category=row["category"],
                    is_anonymous=bool(row["is_anonymous"]),
                    mode=row["mode"],
                    upvotes=len(upvoters),
                    upvoters=upvoters,
                    resolved=bool(row["resolved"]),
                    pinned=bool(row["pinned"]),
                    edited=bool(row["edited"]),
                    lecturer_reply=row["lecturer_reply"],
                    created_at=row["created_at"],
                )
                eng._comments[cmt.comment_id] = cmt

            # Polls
            eng._polls.clear()
            for row in conn.execute("SELECT * FROM polls ORDER BY sort_order ASC").fetchall():
                poll = Poll(
                    poll_id=row["poll_id"],
                    question=row["question"],
                    options=json.loads(row["options_json"] or "[]"),
                    votes=json.loads(row["votes_json"] or "{}"),
                    voters=set(json.loads(row["voters_json"] or "[]")),
                    voter_choices=json.loads(row["voter_choices_json"] or "{}"),
                    is_active=bool(row["is_active"]),
                    created_at=row["created_at"],
                )
                eng._polls[poll.poll_id] = poll

            # Summaries
            llm._summaries.clear()
            for row in conn.execute("SELECT * FROM summaries ORDER BY sort_order ASC").fetchall():
                llm._summaries.append(
                    LectureSummary(
                        summary_id=row["summary_id"],
                        title=row["title"],
                        overview=row["overview"],
                        key_concepts=json.loads(row["key_concepts_json"] or "[]"),
                        questions_raised=json.loads(row["questions_raised_json"] or "[]"),
                        action_items=json.loads(row["action_items_json"] or "[]"),
                        created_at=row["created_at"],
                        engine_used=row["engine_used"],
                    )
                )

            # Homework reviews
            llm._reviews.clear()
            for row in conn.execute("SELECT * FROM homework_reviews").fetchall():
                rev = RepoReviewResult(
                    repo_url=row["repo_url"],
                    student_name=row["student_name"],
                    oop_score=int(row["oop_score"]),
                    docs_score=int(row["docs_score"]),
                    tests_score=int(row["tests_score"]),
                    overall_score=int(row["overall_score"]),
                    strengths=json.loads(row["strengths_json"] or "[]"),
                    improvements=json.loads(row["improvements_json"] or "[]"),
                    summary=row["summary"],
                    architecture_notes=row["architecture_notes"],
                    submitted_by_email=row["submitted_by_email"],
                    files_inspected=json.loads(row["files_inspected_json"] or "[]"),
                    analysis_engine=row["analysis_engine"] or "GitHub REST API + Static AST Code Analyzer",
                )
                llm._reviews[rev.repo_url.lower()] = rev

            return True
