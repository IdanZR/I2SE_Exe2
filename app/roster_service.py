"""RosterService — Dynamic course roster management (supports CSV and Excel .xlsx files)."""

from __future__ import annotations

import csv
import io
import re
from typing import Dict, List, Optional
import xml.etree.ElementTree as ET
import zipfile

from app.models import StudentRecord


class RosterService:
    """
    Manages a dynamic list of students for any course or classroom session.
    Keyed strictly by unique student_id so two students sharing the same full name
    never overwrite each other.
    """

    NAME_HEADERS = {"name", "student_name", "full_name", "student", "שם", "שם מלא", "שם סטודנט"}
    ID_HEADERS = {"id", "student_id", "מספר", "מזהה", "index", "#", "ת.ז", "תז"}
    GROUP_HEADERS = {"group", "section", "class", "קבוצה", "מסלול", "כיתה"}
    EMAIL_HEADERS = {"email", "mail", "אימייל", "דואל", "דוא\"ל"}

    def __init__(self, course_name: str = "OOP & Software Engineering — Dynamic Class") -> None:
        self.course_name: str = course_name
        # Keyed strictly by unique student_id (never by name!)
        self._students: Dict[str, StudentRecord] = {}

    def _next_student_id(self, existing: Optional[Dict[str, StudentRecord]] = None) -> str:
        store = existing if existing is not None else self._students
        num = len(store) + 1
        while f"S{num:03d}" in store:
            num += 1
        return f"S{num:03d}"

    def _load_from_rows(
        self, rows: List[List[str]], course_name: Optional[str] = None
    ) -> List[StudentRecord]:
        if course_name and course_name.strip():
            self.course_name = course_name.strip()

        clean_rows = [
            [str(cell or "").strip() for cell in row]
            for row in rows
            if any(str(cell or "").strip() for cell in row)
        ]
        if not clean_rows:
            raise ValueError("No valid student rows found in uploaded roster.")

        first_row_lower = [c.lower() for c in clean_rows[0]]
        has_header = any(
            h in self.NAME_HEADERS
            or h in self.ID_HEADERS
            or h in self.GROUP_HEADERS
            or h in self.EMAIL_HEADERS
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
            data_rows = clean_rows[1:]
        else:
            data_rows = clean_rows
            if len(clean_rows[0]) >= 2 and clean_rows[0][0].isdigit():
                id_col = 0
                name_col = 1

        loaded: Dict[str, StudentRecord] = {}
        for row in data_rows:
            if name_col >= len(row):
                continue
            name = row[name_col].strip()
            if not name:
                continue

            raw_id = (
                row[id_col].strip()
                if (id_col is not None and id_col < len(row) and row[id_col].strip())
                else ""
            )
            student_id = raw_id if raw_id else self._next_student_id(loaded)
            if student_id in loaded:
                # Avoid silent overwrite if an uploaded file accidentally repeats an ID
                suffix = 2
                while f"{student_id}_{suffix}" in loaded:
                    suffix += 1
                student_id = f"{student_id}_{suffix}"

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
            loaded[student_id] = StudentRecord(
                student_id=student_id, name=name, group=group, email=email
            )

        if not loaded:
            raise ValueError("Could not parse any student names from the provided roster.")

        self._students = loaded
        return self.get_roster()

    def load_from_csv_text(
        self, csv_text: str, course_name: Optional[str] = None
    ) -> List[StudentRecord]:
        """Parse a CSV student list dynamically for any course."""
        cleaned_text = (csv_text or "").lstrip("\ufeff").strip()
        if not cleaned_text:
            raise ValueError("Uploaded roster CSV is empty.")

        reader = csv.reader(io.StringIO(cleaned_text))
        rows = list(reader)
        return self._load_from_rows(rows, course_name=course_name)

    @staticmethod
    def _col_letters_to_index(cell_ref: str) -> int:
        match = re.match(r"^([A-Za-z]+)", cell_ref or "")
        if not match:
            return 0
        col_idx = 0
        for ch in match.group(1).upper():
            col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
        return max(0, col_idx - 1)

    @classmethod
    def parse_xlsx_rows(cls, xlsx_bytes: bytes) -> List[List[str]]:
        """
        Pure-Python .xlsx (Office Open XML) worksheet reader using stdlib zipfile + ElementTree.
        Supports sharedStrings, inlineStr, numeric/string cells, and sparse column references.
        """
        if not xlsx_bytes:
            raise ValueError("Uploaded Excel (.xlsx) file is empty.")
        try:
            zf = zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r")
        except zipfile.BadZipFile as exc:
            raise ValueError("הקובץ שהועלה אינו קובץ Excel (.xlsx) תקין.") from exc

        with zf:
            names = set(zf.namelist())
            shared_strings: List[str] = []
            if "xl/sharedStrings.xml" in names:
                ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in ss_root.iter():
                    if si.tag.endswith("}si") or si.tag == "si":
                        texts = [
                            t.text or ""
                            for t in si.iter()
                            if (t.tag.endswith("}t") or t.tag == "t")
                        ]
                        shared_strings.append("".join(texts))

            sheet_candidates = [
                n for n in sorted(names)
                if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
            ]
            if not sheet_candidates:
                raise ValueError("לא נמצא גיליון נתונים בתוך קובץ ה-Excel (.xlsx).")

            sheet_xml = zf.read(sheet_candidates[0])
            sheet_root = ET.fromstring(sheet_xml)

            rows: List[List[str]] = []
            for row_el in sheet_root.iter():
                if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                    continue
                row_cells: Dict[int, str] = {}
                max_col = -1
                seq_col = 0
                for c_el in row_el:
                    if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                        continue
                    ref = c_el.attrib.get("r", "")
                    col_idx = cls._col_letters_to_index(ref) if ref else seq_col
                    seq_col = col_idx + 1
                    cell_type = c_el.attrib.get("t", "")
                    val = ""

                    if cell_type == "inlineStr":
                        texts = [
                            t.text or ""
                            for t in c_el.iter()
                            if (t.tag.endswith("}t") or t.tag == "t")
                        ]
                        val = "".join(texts)
                    else:
                        v_el = None
                        for child in c_el:
                            if child.tag.endswith("}v") or child.tag == "v":
                                v_el = child
                                break
                        if v_el is not None and v_el.text is not None:
                            raw = v_el.text
                            if cell_type == "s":
                                try:
                                    idx_s = int(raw)
                                    val = shared_strings[idx_s] if 0 <= idx_s < len(shared_strings) else ""
                                except ValueError:
                                    val = raw
                            else:
                                # Clean Excel integer floats like "201001.0" -> "201001"
                                if raw.endswith(".0") and raw[:-2].isdigit():
                                    val = raw[:-2]
                                else:
                                    val = raw
                    row_cells[col_idx] = val.strip()
                    if col_idx > max_col:
                        max_col = col_idx

                if max_col >= 0:
                    dense = [row_cells.get(i, "") for i in range(max_col + 1)]
                    if any(cell for cell in dense):
                        rows.append(dense)
            return rows

    def load_from_xlsx_bytes(
        self, xlsx_bytes: bytes, course_name: Optional[str] = None
    ) -> List[StudentRecord]:
        """Parse an Excel (.xlsx) workbook into the active course roster."""
        rows = self.parse_xlsx_rows(xlsx_bytes)
        return self._load_from_rows(rows, course_name=course_name)

    @staticmethod
    def _validate_email(raw_email: str) -> str:
        clean_email = (raw_email or "").strip().lower()
        if not clean_email:
            return ""
        if " " in clean_email or "@" not in clean_email:
            raise ValueError('כתובת הדוא"ל אינה תקינה (לדוגמה: student@ariel.ac.il).')
        local_part, _, domain_part = clean_email.partition("@")
        if not local_part or "." not in domain_part or domain_part.startswith(".") or domain_part.endswith("."):
            raise ValueError('כתובת הדוא"ל אינה תקינה (לדוגמה: student@ariel.ac.il).')
        return clean_email

    def add_student(
        self,
        name: str,
        student_id: Optional[str] = None,
        group: str = "Main",
        email: str = "",
    ) -> StudentRecord:
        """Dynamically add or update a single student keyed by unique student_id with email validation."""
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("שם הסטודנט אינו יכול להיות ריק.")
        clean_email = self._validate_email(email)
        clean_id = (student_id or "").strip()
        if not clean_id:
            clean_id = self._next_student_id()

        if clean_email:
            for existing in self._students.values():
                if existing.student_id != clean_id and existing.email and existing.email.strip().lower() == clean_email:
                    raise ValueError(
                        f'כתובת הדוא"ל {clean_email} כבר משויכת לסטודנט/ית "{existing.name}" ({existing.student_id}).'
                    )

        record = StudentRecord(
            student_id=clean_id,
            name=clean_name,
            group=(group or "").strip() or "Main",
            email=clean_email,
        )
        self._students[clean_id] = record
        return record

    def get_by_id(self, student_id: str) -> Optional[StudentRecord]:
        return self._students.get((student_id or "").strip())

    def find_student(
        self,
        student_id: str = "",
        email: str = "",
        name: str = "",
    ) -> Optional[StudentRecord]:
        """Find a student by unique ID first, then email, then full name."""
        cid = (student_id or "").strip()
        if cid and cid in self._students:
            return self._students[cid]
        cemail = (email or "").strip().lower()
        if cemail:
            for st in self._students.values():
                if st.email and st.email.strip().lower() == cemail:
                    return st
        cname = (name or "").strip()
        if cname:
            for st in self._students.values():
                if st.name == cname:
                    return st
        return None

    def remove_student(self, identifier: str) -> Optional[StudentRecord]:
        """
        Remove a student by student_id (preferred) or by name (backwards compatible).
        Returns the removed StudentRecord, or None if not found.
        """
        key = (identifier or "").strip()
        if not key:
            return None
        if key in self._students:
            return self._students.pop(key)
        for sid, rec in list(self._students.items()):
            if rec.name == key:
                return self._students.pop(sid)
        return None

    def set_students(self, students: List[StudentRecord], course_name: Optional[str] = None) -> None:
        if course_name is not None:
            self.course_name = course_name
        self._students = {s.student_id: s for s in students}

    def get_roster(self) -> List[StudentRecord]:
        """Return all students sorted alphabetically by name, then student_id."""
        return sorted(self._students.values(), key=lambda s: (s.name, s.student_id))
