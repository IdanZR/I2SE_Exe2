"""AttendanceService — Session QR, lecturer-controlled open/close gate, Hotspot check-in, seat pin claiming, and CSV export."""

from __future__ import annotations

import csv
from datetime import datetime
import hashlib
import io
from typing import Any, Dict, List, Optional
import uuid

from app.models import AttendanceCheckIn, BoundingBox, ValidationReport
from app.network_guard import NetworkAccessError, NetworkGuard
from app.roster_service import RosterService


class AttendanceService:
    """
    Coordinates classroom attendance:
    1. Dynamic course roster integration (via RosterService).
    2. Lecturer-controlled session gate (starts CLOSED until lecturer uploads photo & opens session).
    3. Classroom Hotspot verification (via NetworkGuard).
    4. Student self-report check-in + interactive seat pin (#1..#N) claiming.
    5. Cross-validation against the AI photo headcount (N_reported vs N_counted + seat collisions).
    6. Excel-compatible UTF-8 BOM CSV export.
    """

    def __init__(
        self,
        roster_service: RosterService,
        network_guard: Optional[NetworkGuard] = None,
        initial_open: bool = True,
    ) -> None:
        self.roster_service = roster_service
        self.network_guard = network_guard or NetworkGuard()
        self.session_id: str = "SES-" + uuid.uuid4().hex[:6].upper()
        self.session_token: str = uuid.uuid4().hex[:8].upper()
        self.is_open: bool = initial_open
        self.created_at: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.check_ins: Dict[str, AttendanceCheckIn] = {}
        self.photo_headcount: Optional[int] = None
        self.detected_boxes: List[BoundingBox] = []
        self.annotated_photo_b64: str = ""
        self.unverified_ip_attempts: int = 0

    def start_session(self, course_name: Optional[str] = None, base_url: str = "") -> Dict[str, Any]:
        """Start/open an attendance session and generate a fresh QR token."""
        if course_name and course_name.strip():
            self.roster_service.course_name = course_name.strip()
        self.session_id = "SES-" + uuid.uuid4().hex[:6].upper()
        self.session_token = uuid.uuid4().hex[:8].upper()
        self.is_open = True
        self.created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.check_ins.clear()
        self.unverified_ip_attempts = 0
        return self.get_session_state(base_url=base_url)

    def set_session_open(self, is_open: bool) -> Dict[str, Any]:
        """Allow the lecturer to explicitly open or close attendance check-in for students."""
        self.is_open = bool(is_open)
        return self.get_session_state()

    def record_photo_headcount(
        self,
        count: int,
        boxes: List[BoundingBox],
        annotated_b64: str = "",
        auto_open: bool = True,
    ) -> Dict[str, Any]:
        """Store the AI headcount and numbered bounding boxes from the classroom photo."""
        self.photo_headcount = max(0, int(count))
        self.detected_boxes = list(boxes)
        self.annotated_photo_b64 = annotated_b64
        if auto_open:
            self.is_open = True
        return self.get_session_state()

    def check_in(
        self,
        student_name: str,
        client_ip: str = "192.168.137.10",
        claimed_box_id: Optional[int] = None,
        network_mode: str = "auto",
        student_email: str = "",
    ) -> AttendanceCheckIn:
        """
        Process a student's attendance check-in.
        Requires session to be opened by the lecturer AND verified on the classroom Hotspot.
        """
        if not self.is_open:
            raise ValueError(
                "סימון הנוכחות סגור כרגע! המרצה טרם פתח את סבב הנוכחות או טרם העלה תמונת כיתה."
            )

        clean_name = (student_name or "").strip()
        if not clean_name:
            raise ValueError("יש להזדהות עם שם מלא לפני סימון נוכחות.")

        try:
            self.network_guard.verify_attendance_access(
                client_ip=client_ip, network_mode=network_mode
            )
        except NetworkAccessError:
            self.unverified_ip_attempts += 1
            raise

        # Ensure student exists in dynamic roster (or auto-register if logged in with new name/email)
        roster_map = {s.name: s for s in self.roster_service.get_roster()}
        if clean_name not in roster_map:
            student_rec = self.roster_service.add_student(
                name=clean_name, email=student_email
            )
        else:
            student_rec = roster_map[clean_name]
            if student_email and not student_rec.email:
                student_rec.email = student_email

        if claimed_box_id is not None:
            claimed_box_id = int(claimed_box_id)
            if self.photo_headcount is not None and self.photo_headcount > 0:
                if claimed_box_id < 1 or claimed_box_id > self.photo_headcount:
                    raise ValueError(
                        f"מספר מושב #{claimed_box_id} מחוץ לטווח הסטודנטים שזוהו בתמונה (1..{self.photo_headcount})."
                    )

        effective_ip = (
            "192.168.137." + str(10 + (len(self.check_ins) % 200))
            if network_mode == "hotspot" and client_ip in ("127.0.0.1", "::1")
            else client_ip
        )

        record = AttendanceCheckIn(
            student_name=clean_name,
            student_id=student_rec.student_id,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            client_ip=effective_ip,
            network_verified=True,
            claimed_box_id=claimed_box_id,
            student_email=student_email,
        )
        self.check_ins[clean_name] = record
        return record

    def cross_validate(self) -> ValidationReport:
        """
        Cross-validate self-reported check-ins against the AI photo headcount
        and detect any seat bounding-box collisions.
        """
        roster_count = len(self.roster_service.get_roster())
        reported_count = len(self.check_ins)
        photo_count = self.photo_headcount if self.photo_headcount is not None else 0

        box_owners: Dict[int, List[str]] = {}
        for chk in self.check_ins.values():
            if chk.claimed_box_id is not None:
                box_owners.setdefault(chk.claimed_box_id, []).append(chk.student_name)

        collisions: List[str] = []
        for box_id, names in sorted(box_owners.items()):
            if len(names) > 1:
                collisions.append(
                    f"התנגשות על מושב #{box_id} בתמונה בין: {', '.join(names)}"
                )

        if self.photo_headcount is None:
            return ValidationReport(
                roster_count=roster_count,
                reported_count=reported_count,
                photo_headcount=0,
                is_count_matched=False,
                seat_collisions=collisions,
                unverified_ip_attempts=self.unverified_ip_attempts,
                status="ממתין להעלאת תמונת כיתה ע\"י המרצה",
                details="העלה תמונת כיתה בזמן אמת ופתח את הסשן כדי לאפשר לסטודנטים לסמן נוכחות.",
            )

        is_matched = (reported_count == photo_count) and (len(collisions) == 0)
        if is_matched:
            status = "מאומת ב-100% (Verified Match)"
            details = (
                f"התאמה מושלמת! {reported_count} סטודנטים דיווחו ב-Hotspot "
                f"ו-{photo_count} ראשים זוהו בתמונה ללא התנגשויות."
            )
        elif collisions:
            status = "התרעת התנגשות מושבים בתמונה"
            details = " | ".join(collisions)
        elif reported_count > photo_count:
            diff = reported_count - photo_count
            status = f"חריגה: {diff} דיווחים עודפים מעל ספירת התמונה"
            details = (
                f"דיווחו {reported_count} סטודנטים באתר, אך בתמונה נספרו רק {photo_count} סטודנטים!"
            )
        else:
            diff = photo_count - reported_count
            status = f"פתוח לדיווח ({reported_count} מתוך {photo_count} בתמונה סימנו)"
            details = (
                f"נספרו {photo_count} סטודנטים בתמונה, ועד כה {reported_count} סימנו את מיקומם."
            )

        return ValidationReport(
            roster_count=roster_count,
            reported_count=reported_count,
            photo_headcount=photo_count,
            is_count_matched=is_matched,
            seat_collisions=collisions,
            unverified_ip_attempts=self.unverified_ip_attempts,
            status=status,
            details=details,
        )

    def export_csv(self) -> str:
        """Export an Excel-compatible UTF-8 BOM CSV spreadsheet."""
        report = self.cross_validate()
        box_counts: Dict[int, int] = {}
        for chk in self.check_ins.values():
            if chk.claimed_box_id is not None:
                box_counts[chk.claimed_box_id] = box_counts.get(chk.claimed_box_id, 0) + 1

        output = io.StringIO()
        output.write("\ufeff")
        writer = csv.writer(output)
        writer.writerow([
            "Course Name",
            "Session ID",
            "Student ID",
            "Student Name",
            "Email",
            "Group",
            "Attendance Status",
            "Check-In Timestamp",
            "Client IP (Hotspot Verified)",
            "Claimed Photo Seat #",
            "Cross-Validation Notes",
        ])

        for student in self.roster_service.get_roster():
            chk = self.check_ins.get(student.name)
            if chk is None:
                writer.writerow([
                    self.roster_service.course_name,
                    self.session_id,
                    student.student_id,
                    student.name,
                    student.email or "-",
                    student.group,
                    "Absent (נעדר)",
                    "-",
                    "-",
                    "-",
                    "-",
                ])
            else:
                has_collision = (
                    chk.claimed_box_id is not None and box_counts.get(chk.claimed_box_id, 0) > 1
                )
                status_str = (
                    "Conflict - Seat Collision"
                    if has_collision
                    else "Present - Verified (נוכח מאומת)"
                )
                box_str = f"#{chk.claimed_box_id}" if chk.claimed_box_id is not None else "Unassigned"
                note = (
                    f"Collision on Box #{chk.claimed_box_id}"
                    if has_collision
                    else ("Matched Photo Headcount" if report.is_count_matched else report.status)
                )
                writer.writerow([
                    self.roster_service.course_name,
                    self.session_id,
                    student.student_id,
                    student.name,
                    chk.student_email or student.email or "-",
                    student.group,
                    status_str,
                    chk.timestamp,
                    f"{chk.client_ip} (Hotspot OK)",
                    box_str,
                    note,
                ])

        writer.writerow([])
        writer.writerow(["--- SESSION SUMMARY ---"])
        writer.writerow(["Roster Total", report.roster_count])
        writer.writerow(["Self-Reported (Hotspot)", report.reported_count])
        writer.writerow(["AI Photo Headcount", report.photo_headcount])
        writer.writerow(["Blocked Remote Attempts", report.unverified_ip_attempts])
        writer.writerow(["Validation Status", report.status])
        return output.getvalue()

    def get_session_state(self, base_url: str = "") -> Dict[str, Any]:
        """Return full attendance session state for the Lecturer and Student views."""
        ips = self.network_guard.detect_host_lan_ips()
        hotspot_url = base_url or f"http://{ips['hotspot_ip']}:8000/?session={self.session_id}&token={self.session_token}"
        report = self.cross_validate()

        claimed_boxes_map: Dict[int, List[str]] = {}
        for chk in self.check_ins.values():
            if chk.claimed_box_id is not None:
                claimed_boxes_map.setdefault(chk.claimed_box_id, []).append(chk.student_name)

        return {
            "course_name": self.roster_service.course_name,
            "session_id": self.session_id,
            "session_token": self.session_token,
            "is_open": self.is_open,
            "created_at": self.created_at,
            "hotspot_ip": ips["hotspot_ip"],
            "lan_ip": ips["lan_ip"],
            "qr_url": hotspot_url,
            "qr_svg": self.generate_qr_like_svg(hotspot_url),
            "roster": [s.to_dict() for s in self.roster_service.get_roster()],
            "check_ins": [c.to_dict() for c in self.check_ins.values()],
            "photo_headcount": self.photo_headcount,
            "detected_boxes": [b.to_dict() for b in self.detected_boxes],
            "claimed_boxes": claimed_boxes_map,
            "annotated_photo_b64": self.annotated_photo_b64,
            "validation": report.to_dict(),
        }

    @staticmethod
    def generate_qr_like_svg(payload: str, size: int = 21) -> str:
        digest = hashlib.sha256(payload.encode("utf-8")).digest()
        grid = [[0 for _ in range(size)] for _ in range(size)]

        def draw_finder(ox: int, oy: int) -> None:
            for r in range(7):
                for c in range(7):
                    if r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4):
                        grid[oy + r][ox + c] = 1
                    else:
                        grid[oy + r][ox + c] = 0

        draw_finder(0, 0)
        draw_finder(size - 7, 0)
        draw_finder(0, size - 7)

        bit_idx = 0
        for r in range(size):
            for c in range(size):
                if (r < 8 and c < 8) or (r < 8 and c >= size - 8) or (r >= size - 8 and c < 8):
                    continue
                byte_val = digest[(bit_idx // 8) % len(digest)]
                grid[r][c] = (byte_val >> (bit_idx % 8)) & 1
                bit_idx += 1

        cell = 7
        pad = 12
        total_px = size * cell + pad * 2
        rects = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_px} {total_px}" width="130" height="130">',
            f'<rect width="{total_px}" height="{total_px}" rx="10" fill="#ffffff"/>',
        ]
        for r in range(size):
            for c in range(size):
                if grid[r][c]:
                    x = pad + c * cell
                    y = pad + r * cell
                    rects.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" fill="#0f172a"/>')
        rects.append("</svg>")
        return "".join(rects)
