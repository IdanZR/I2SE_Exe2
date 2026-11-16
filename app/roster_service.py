"""RosterService — Dynamic course roster management (supports any class CSV/Excel export)."""

from __future__ import annotations

import csv
import io
from typing import Dict, List, Optional

from app.models import StudentRecord


class RosterService:
    """Manages a dynamic list of students for any course or classroom session."""

    NAME_HEADERS = {"name", "student_name", "full_name", "student", "שם", "שם מלא", "שם סטודנט"}
    ID_HEADERS = {"id", "student_id", "מספר", "מזהה", "index", "#"}
    GROUP_HEADERS = {"group", "section", "class", "קבוצה", "מסלול", "כיתה"}
    EMAIL_HEADERS = {"email", "mail", "אימייל", "דואל"}

    def __init__(self, course_name: str = "OOP & Software Engineering — Dynamic Class") -> None:
        self.course_name: str = course_name
        self._students: Dict[str, StudentRecord] = {}

    def load_from_csv_text(self, csv_text: str, course_name: Optional[str] = None) -> List[StudentRecord]:
        """
        Parse a CSV student list dynamically for any course.
        Supports headers in English/Hebrew or single-column name lists.
        """
        if course_name and course_name.strip():
            self.course_name = course_name.strip()

        cleaned_text = (csv_text or "").lstrip("\ufeff").strip()
        if not cleaned_text:
            raise ValueError("Uploaded roster CSV is empty.")

        reader = csv.reader(io.StringIO(cleaned_text))
        rows = [[cell.strip() for cell in row] for row in reader if any(cell.strip() for cell in row)]
        if not rows:
            raise ValueError("No valid student rows found in CSV.")

        first_row_lower = [c.lower() for c in rows[0]]
        has_header = any(
            h in self.NAME_HEADERS or h in self.ID_HEADERS or h in self.GROUP_HEADERS or h in self.EMAIL_HEADERS
            for h in first_row_lower
        )

        name_col = 0
        id_col: Optional[int] = None
        group_col: Optional[int] = None
        email_col: Optional[int] = None

        if has_header:
            for idx, col_name in enumerate(first_row_lower):
                if col_name in self.NAME_HEADERS:
                    name_col = idx
                elif col_name in self.ID_HEADERS and id_col is None:
                    id_col = idx
                elif col_name in self.GROUP_HEADERS and group_col is None:
                    group_col = idx
                elif col_name in self.EMAIL_HEADERS and email_col is None:
                    email_col = idx
            data_rows = rows[1:]
        else:
            data_rows = rows
            if len(rows[0]) >= 2 and rows[0][0].isdigit():
                id_col = 0
                name_col = 1

        loaded: Dict[str, StudentRecord] = {}
        for idx, row in enumerate(data_rows, start=1):
            if name_col >= len(row):
                continue
            name = row[name_col].strip()
            if not name:
                continue
            student_id = (
                row[id_col].strip()
                if (id_col is not None and id_col < len(row) and row[id_col].strip())
                else f"S{idx:03d}"
            )
            group = (
                row[group_col].strip()
                if (group_col is not None and group_col < len(row) and row[group_col].strip())
                else "Main"
            )
            email = (
                row[email_col].strip()
                if (email_col is not None and email_col < len(row) and row[email_col].strip())
                else ""
            )
            record = StudentRecord(student_id=student_id, name=name, group=group, email=email)
            loaded[name] = record

        if not loaded:
            raise ValueError("Could not parse any student names from the provided CSV.")

        self._students = loaded
        return self.get_roster()

    def add_student(
        self,
        name: str,
        student_id: Optional[str] = None,
        group: str = "Main",
        email: str = "",
    ) -> StudentRecord:
        """Dynamically add or update a single student in the current course roster."""
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Student name cannot be empty.")
        sid = (student_id or "").strip() or f"S{len(self._students) + 1:03d}"
        record = StudentRecord(student_id=sid, name=clean_name, group=group or "Main", email=email)
        self._students[clean_name] = record
        return record

    def remove_student(self, name: str) -> bool:
        """Remove a student by name from the active roster."""
        return self._students.pop(name, None) is not None

    def get_roster(self) -> List[StudentRecord]:
        """Return all students sorted alphabetically by name."""
        return sorted(self._students.values(), key=lambda s: s.name)
