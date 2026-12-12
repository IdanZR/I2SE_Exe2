"""AttendanceService — Session QR binding, lecturer gate, Hotspot check-in, explicit seat claiming, and CSV export."""

from __future__ import annotations

import csv
from datetime import datetime
import io
from typing import Any, Dict, List, Optional
import uuid

from app.models import AttendanceCheckIn, BoundingBox, ValidationReport
from app.network_guard import NetworkAccessError, NetworkGuard
from app.qr_encoder import generate_qr_svg
from app.roster_service import RosterService


class PhotoReplaceConflictError(ValueError):
    """Raised when replacing the classroom photo while check-ins exist without explicit session reset."""


class AttendanceService:
    """
    Coordinates classroom attendance:
    1. Dynamic course roster integration keyed by unique student_id (via RosterService).
    2. Lecturer-controlled session gate + strict session_id/session_token QR binding.
    3. Classroom Hotspot verification (via NetworkGuard).
    4. Student self-report check-in requiring explicit seat pin (#1..#N) when a photo is active.
    5. Cross-validation against the AI photo headcount (N_reported vs N_counted + seat collisions).
    6. Excel-compatible UTF-8 BOM CSV export.
    """

    def __init__(
        self,
        roster_service: RosterService,
        network_guard: Optional[NetworkGuard] = None,
        initial_open: bool = True,
        require_qr_token: bool = False,
        require_roster_membership: bool = True,
    ) -> None:
        self.roster_service = roster_service
        self.network_guard = network_guard or NetworkGuard()
        self.require_qr_token: bool = bool(require_qr_token)
        self.require_roster_membership: bool = bool(require_roster_membership)
        self.session_id: str = "SES-" + uuid.uuid4().hex[:6].upper()
        self.session_token: str = uuid.uuid4().hex[:8].upper()
        self.is_open: bool = initial_open
        self.created_at: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # Keyed strictly by unique student_id (never by student_name!)
        self.check_ins: Dict[str, AttendanceCheckIn] = {}
        self.photo_headcount: Optional[int] = None
        self.detected_boxes: List[BoundingBox] = []
        self.annotated_photo_b64: str = ""
        self.photo_version: int = 0
        self.photo_width: int = 0
        self.photo_height: int = 0
        self.unverified_ip_attempts: int = 0
        # Cloud Hotspot-IP Pinning: stores the lecturer's outgoing Hotspot NAT IP when opened from cloud URL
        self.authorized_classroom_ip: str = ""

    def pin_classroom_ip(self, client_ip: str) -> str:
        """Record the lecturer's current outgoing Hotspot NAT IP for Cloud-mode student verification."""
        normalized = self.network_guard.normalize_ip(client_ip)
        if normalized:
            self.authorized_classroom_ip = normalized
        return self.authorized_classroom_ip

    def start_session(self, course_name: Optional[str] = None, base_url: str = "") -> Dict[str, Any]:
        """Start/open a fresh attendance session and rotate QR session_id + session_token."""
        if course_name and course_name.strip():
            self.roster_service.course_name = course_name.strip()
        self.session_id = "SES-" + uuid.uuid4().hex[:6].upper()
        self.session_token = uuid.uuid4().hex[:8].upper()
        self.is_open = True if (self.photo_headcount is None or self.photo_headcount > 0) else False
        self.created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.check_ins.clear()
        self.unverified_ip_attempts = 0
        return self.get_session_state(base_url=base_url)

    def reset_for_new_roster(self) -> None:
        """
        Keep attendance state consistent when switching to a different course roster:
        close the session, clear old check-ins, invalidate old photo headcount/boxes,
        and rotate QR session credentials so old links cannot check into the new course.
        """
        self.check_ins.clear()
        self.is_open = False
        self.photo_headcount = None
        self.detected_boxes = []
        self.annotated_photo_b64 = ""
        self.photo_version = 0
        self.photo_width = 0
        self.photo_height = 0
        self.unverified_ip_attempts = 0
        self.session_id = "SES-" + uuid.uuid4().hex[:6].upper()
        self.session_token = uuid.uuid4().hex[:8].upper()
        self.created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def set_session_open(self, is_open: bool) -> Dict[str, Any]:
        """Allow the lecturer to explicitly open or close attendance check-in for students."""
        if bool(is_open) and self.photo_headcount == 0:
            raise ValueError("לא ניתן לפתוח סבב נוכחות כאשר זוהו 0 סטודנטים בתמונה.")
        self.is_open = bool(is_open)
        return self.get_session_state()

    def record_photo_headcount(
        self,
        count: int,
        boxes: List[BoundingBox],
        annotated_b64: str = "",
        auto_open: bool = True,
        reset_session: bool = False,
        photo_width: int = 0,
        photo_height: int = 0,
    ) -> Dict[str, Any]:
        """
        Store the AI headcount and numbered bounding boxes from the classroom photo.
        If check-ins already exist in the current session, replacing the photo is rejected
        unless reset_session=True (which clears check-ins, rotates QR session_id/session_token,
        and prevents orphaned seat claims referencing non-existent seat boxes).
        """
        if len(self.check_ins) > 0:
            if not reset_session:
                raise PhotoReplaceConflictError(
                    f"קיימים כבר {len(self.check_ins)} דיווחי נוכחות בסבב הנוכחי ({self.session_id}). "
                    "החלפת תמונת הכיתה מחייבת פתיחת סבב חדש ואיפוס שיוכי המושבים."
                )
            self.check_ins.clear()
            self.unverified_ip_attempts = 0
            self.session_id = "SES-" + uuid.uuid4().hex[:6].upper()
            self.session_token = uuid.uuid4().hex[:8].upper()
            self.created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        self.photo_headcount = max(0, int(count))
        self.detected_boxes = list(boxes)
        self.annotated_photo_b64 = annotated_b64
        self.photo_version += 1
        self.photo_width = max(0, int(photo_width))
        self.photo_height = max(0, int(photo_height))
        if self.photo_headcount == 0:
            # Never auto-open or keep open a session when zero students were detected
            self.is_open = False
        elif auto_open:
            self.is_open = True
        return self.get_session_state()

    def _find_checkin_key(
        self,
        student_id: str = "",
        student_email: str = "",
        student_name: str = "",
    ) -> Optional[str]:
        cid = (student_id or "").strip()
        if cid and cid in self.check_ins:
            return cid
        cemail = (student_email or "").strip().lower()
        if cemail:
            for key, chk in self.check_ins.items():
                if (chk.student_email or "").strip().lower() == cemail:
                    return key
        cname = (student_name or "").strip()
        if cname:
            for key, chk in self.check_ins.items():
                if chk.student_name == cname:
                    return key
        return None

    def check_in(
        self,
        student_name: str,
        client_ip: str = "192.168.137.10",
        claimed_box_id: Optional[int] = None,
        network_mode: str = "auto",
        student_email: str = "",
        student_id: str = "",
        session_id: str = "",
        session_token: str = "",
        allow_local_subnets: bool = True,
    ) -> AttendanceCheckIn:
        """
        Process a student's attendance check-in.
        Enforces:
        - Active open session
        - Strict QR session_id & session_token match (blocks expired QR links from prior sessions)
        - Classroom Hotspot verification via NetworkGuard
        - Explicit seat selection when classroom photo detections exist
        """
        if not self.is_open:
            raise ValueError(
                "סימון הנוכחות סגור כרגע! המרצה טרם פתח את סבב הנוכחות או טרם העלה תמונת כיתה."
            )

        clean_sid = (session_id or "").strip()
        clean_tok = (session_token or "").strip()
        if self.require_qr_token and (not clean_sid or not clean_tok):
            raise ValueError(
                "נדרשת סריקת קוד ה-QR של הסבב הפעיל (או הזנת קוד האימות מהמסך של המרצה) כדי לדווח נוכחות."
            )
        if clean_sid and clean_sid != self.session_id:
            raise ValueError(
                f"קישור ה-QR ({clean_sid}) שייך לסבב נוכחות קודם שפג תוקפו! יש לסרוק את קוד ה-QR החדש ({self.session_id})."
            )
        if clean_tok and clean_tok.upper() != self.session_token.upper():
            raise ValueError(
                "אסימון ה-QR אינו תואם לסבב הנוכחות הפעיל! יש לסרוק מחדש את הקוד על המסך."
            )

        clean_name = (student_name or "").strip()
        if not clean_name:
            raise ValueError("יש להזדהות עם שם מלא לפני סימון נוכחות.")

        try:
            self.network_guard.verify_attendance_access(
                client_ip=client_ip,
                network_mode=network_mode,
                pinned_classroom_ip=self.authorized_classroom_ip,
                allow_local_subnets=allow_local_subnets,
            )
        except NetworkAccessError:
            self.unverified_ip_attempts += 1
            raise

        # Require explicit seat choice whenever a classroom photo with detected boxes is active
        if self.photo_headcount is not None and self.photo_headcount > 0:
            if claimed_box_id is None or str(claimed_box_id).strip() == "":
                raise ValueError(
                    "יש לבחור במפורש את המושב שלך בתמונת הכיתה לפני שליחת דיווח הנוכחות."
                )
            claimed_box_id = int(claimed_box_id)
            if claimed_box_id < 1 or claimed_box_id > self.photo_headcount:
                raise ValueError(
                    f"מספר מושב #{claimed_box_id} מחוץ לטווח הסטודנטים שזוהו בתמונה (1..{self.photo_headcount})."
                )
        elif claimed_box_id is not None and str(claimed_box_id).strip() != "":
            claimed_box_id = int(claimed_box_id)
        else:
            claimed_box_id = None

        # Resolve student strictly against the official course roster (never silently enroll strangers!)
        student_rec = self.roster_service.find_student(
            student_id=student_id, email=student_email, name=clean_name
        )
        if student_rec is None:
            if self.require_roster_membership:
                raise PermissionError(
                    "אינך מופיע/ה ברשימת הסטודנטים של הקורס הפעיל. "
                    "פנה/י למרצה להוספה לרשימת הקורס או לסימון נוכחות ידני."
                )
            student_rec = self.roster_service.add_student(
                name=clean_name,
                student_id=student_id or None,
                email=student_email,
            )
        elif student_email and not student_rec.email:
            student_rec.email = student_email

        effective_ip = (
            "192.168.137." + str(10 + (len(self.check_ins) % 200))
            if network_mode == "hotspot" and client_ip in ("127.0.0.1", "::1")
            else client_ip
        )

        record = AttendanceCheckIn(
            student_name=student_rec.name,
            student_id=student_rec.student_id,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            client_ip=effective_ip,
            network_verified=True,
            claimed_box_id=claimed_box_id,
            student_email=student_email or student_rec.email,
        )
        self.check_ins[student_rec.student_id] = record
        return record

    def revoke_check_in(self, identifier: str) -> bool:
        """Lecturer revokes/removes a student's attendance check-in by student_id or student_name."""
        key = self._find_checkin_key(student_id=identifier, student_name=identifier)
        if key is None:
            return False
        self.check_ins.pop(key, None)
        return True

    def cancel_self_check_in(
        self,
        student_name: str,
        student_email: str = "",
        student_id: str = "",
    ) -> bool:
        """Student cancels their own attendance check-in while the session is still open."""
        if not self.is_open:
            raise ValueError("לא ניתן לבטל דיווח לאחר שהמרצה סגר את סבב הנוכחות.")
        key = self._find_checkin_key(
            student_id=student_id, student_email=student_email, student_name=student_name
        )
        if key is None:
            return False
        existing = self.check_ins[key]
        if (
            existing.student_email
            and student_email
            and existing.student_email.strip().lower() != student_email.strip().lower()
        ):
            raise PermissionError("אין הרשאה לבטל דיווח נוכחות של סטודנט אחר.")
        del self.check_ins[key]
        return True

    def manual_mark_present(
        self,
        student_name: str,
        claimed_box_id: Optional[int] = None,
        student_id: str = "",
    ) -> AttendanceCheckIn:
        """Lecturer manually marks a student as present (e.g., when student's phone battery died)."""
        clean_name = (student_name or "").strip()
        clean_id = (student_id or "").strip()
        if not clean_name and not clean_id:
            raise ValueError("שם סטודנט או מזהה נדרשים לסימון ידני.")
        student_rec = self.roster_service.find_student(student_id=clean_id, name=clean_name)
        if student_rec is None:
            student_rec = self.roster_service.add_student(
                name=clean_name or clean_id, student_id=clean_id or None
            )
        record = AttendanceCheckIn(
            student_name=student_rec.name,
            student_id=student_rec.student_id,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            client_ip="Manual (Lecturer)",
            network_verified=True,
            claimed_box_id=int(claimed_box_id) if claimed_box_id else None,
            student_email=student_rec.email,
        )
        self.check_ins[student_rec.student_id] = record
        return record

    def remove_student_and_checkin(self, identifier: str) -> bool:
        """Remove a student by student_id (or name) from the active roster and clear any check-in."""
        removed = self.roster_service.remove_student(identifier)
        if removed is not None:
            self.check_ins.pop(removed.student_id, None)
            return True
        return False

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
                box_owners.setdefault(chk.claimed_box_id, []).append(
                    f"{chk.student_name} ({chk.student_id})"
                )

        collisions: List[str] = []
        for box_id, names in sorted(box_owners.items()):
            if photo_count > 0 and (box_id < 1 or box_id > photo_count):
                collisions.append(
                    f"מושב #{box_id} אינו קיים בתמונה הנוכחית (טווח 1..{photo_count}): {', '.join(names)}"
                )
            elif len(names) > 1:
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

        if photo_count == 0:
            return ValidationReport(
                roster_count=roster_count,
                reported_count=reported_count,
                photo_headcount=0,
                is_count_matched=False,
                seat_collisions=collisions,
                unverified_ip_attempts=self.unverified_ip_attempts,
                status="לא זוהו סטודנטים בתמונה (0 ראשים)",
                details=(
                    "גלאי הראשים (OpenCV YuNet) לא זיהה סטודנטים בתמונה שהועלתה (0). "
                    "סבב הנוכחות לא נפתח ולא מאומת — יש לצלם/להעלות תמונת כיתה תקינה."
                ),
            )

        is_matched = (photo_count > 0) and (reported_count == photo_count) and (len(collisions) == 0)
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
            chk = self.check_ins.get(student.student_id)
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
        """Return full attendance session state strictly for authenticated Lecturer views."""
        ips = self.network_guard.detect_host_lan_ips()
        pref_ip = ips.get("preferred_qr_ip", ips["hotspot_ip"])
        qr_target_url = base_url or f"http://{pref_ip}:8000/?session={self.session_id}&token={self.session_token}"
        report = self.cross_validate()

        claimed_boxes_map: Dict[int, List[str]] = {}
        for chk in self.check_ins.values():
            if chk.claimed_box_id is not None:
                claimed_boxes_map.setdefault(chk.claimed_box_id, []).append(chk.student_name)

        photo_url = (
            f"/api/attendance/photo_image?s={self.session_id}&v={self.photo_version}"
            if self.photo_version > 0
            else ""
        )

        return {
            "course_name": self.roster_service.course_name,
            "session_id": self.session_id,
            "session_token": self.session_token,
            "is_open": self.is_open,
            "created_at": self.created_at,
            "hotspot_ip": ips["hotspot_ip"],
            "lan_ip": ips["lan_ip"],
            "preferred_qr_ip": pref_ip,
            "authorized_classroom_ip": self.authorized_classroom_ip,
            "qr_url": qr_target_url,
            "qr_svg": self.generate_qr_like_svg(qr_target_url),
            "roster": [s.to_dict() for s in self.roster_service.get_roster()],
            "check_ins": [c.to_dict() for c in self.check_ins.values()],
            "photo_headcount": self.photo_headcount,
            "photo_version": self.photo_version,
            "photo_url": photo_url,
            "photo_width": self.photo_width,
            "photo_height": self.photo_height,
            "detected_boxes": [b.to_dict() for b in self.detected_boxes],
            "claimed_boxes": claimed_boxes_map,
            "validation": report.to_dict(),
        }

    def get_student_session_state(
        self,
        student_name: str,
        student_email: str = "",
        student_id: str = "",
    ) -> Dict[str, Any]:
        """
        Return a privacy-preserving attendance projection for a logged-in student.
        Never leaks other students' roster PII (IDs, emails, names, IPs),
        and only exposes the classroom photo and boxes while the session is OPEN.
        """
        box_counts: Dict[int, int] = {}
        for chk in self.check_ins.values():
            if chk.claimed_box_id is not None:
                box_counts[chk.claimed_box_id] = box_counts.get(chk.claimed_box_id, 0) + 1

        chk_key = self._find_checkin_key(
            student_id=student_id, student_email=student_email, student_name=student_name
        )
        my_chk = self.check_ins.get(chk_key) if chk_key else None

        my_collision = False
        if my_chk and my_chk.claimed_box_id is not None:
            my_collision = box_counts.get(my_chk.claimed_box_id, 0) > 1

        photo_url = (
            f"/api/attendance/photo_image?s={self.session_id}&v={self.photo_version}"
            if (self.is_open and self.photo_version > 0)
            else ""
        )

        roster_rec = self.roster_service.find_student(
            student_id=student_id, email=student_email, name=student_name
        )

        return {
            "course_name": self.roster_service.course_name,
            "session_id": self.session_id,
            "is_open": self.is_open,
            "require_qr_token": self.require_qr_token,
            "in_roster": roster_rec is not None,
            "photo_headcount": self.photo_headcount if self.is_open else None,
            "photo_version": self.photo_version if self.is_open else 0,
            "photo_url": photo_url,
            "photo_width": self.photo_width if self.is_open else 0,
            "photo_height": self.photo_height if self.is_open else 0,
            "detected_boxes": [b.to_dict() for b in self.detected_boxes] if self.is_open else [],
            "occupied_box_counts": box_counts if self.is_open else {},
            "my_check_in": my_chk.to_dict() if my_chk else None,
            "my_collision": my_collision,
        }

    @staticmethod
    def generate_qr_like_svg(payload: str, size: int = 165) -> str:
        """Render a standards-compliant ISO/IEC 18004 QR code SVG scannable by any smartphone camera."""
        return generate_qr_svg(payload, pixel_size=size)
