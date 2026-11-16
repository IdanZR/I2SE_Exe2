"""Unit tests for RosterService (dynamic rosters) and AttendanceService (check-in, cross-validation, CSV export)."""

import unittest

from app.attendance_service import AttendanceService
from app.models import BoundingBox
from app.network_guard import NetworkAccessError, NetworkGuard
from app.roster_service import RosterService


class TestRosterAndAttendance(unittest.TestCase):
    def setUp(self) -> None:
        self.roster = RosterService(course_name="Test Course")
        self.guard = NetworkGuard()
        self.attendance = AttendanceService(
            roster_service=self.roster,
            network_guard=self.guard,
        )

    def test_dynamic_roster_loads_multiple_courses(self) -> None:
        csv_course_a = "student_id,name,group\nS01,עידן כהן,קבוצה א\nS02,נועה לוי,קבוצה א\n"
        records_a = self.roster.load_from_csv_text(csv_course_a, course_name="קורס א")
        self.assertEqual(len(records_a), 2)
        self.assertEqual(self.roster.course_name, "קורס א")

        # Dynamically replace with a totally different class roster
        csv_course_b = "שם מלא,קבוצה\nדניאל מזרחי,בוקר\nמאיה אברהם,ערב\nיונתן פרץ,בוקר\n"
        records_b = self.roster.load_from_csv_text(csv_course_b, course_name="קורס ב")
        self.assertEqual(len(records_b), 3)
        self.assertEqual(self.roster.course_name, "קורס ב")

    def test_cross_validation_exact_match_and_csv_export(self) -> None:
        self.roster.load_from_csv_text("name\nעידן כהן\nנועה לוי\nדניאל מזרחי\n")
        boxes = [
            BoundingBox(box_id=1, x1=10, y1=10, x2=50, y2=50),
            BoundingBox(box_id=2, x1=60, y1=10, x2=100, y2=50),
            BoundingBox(box_id=3, x1=110, y1=10, x2=150, y2=50),
        ]
        self.attendance.record_photo_headcount(count=3, boxes=boxes)

        self.attendance.check_in("עידן כהן", client_ip="192.168.137.11", claimed_box_id=1)
        self.attendance.check_in("נועה לוי", client_ip="192.168.137.12", claimed_box_id=2)
        self.attendance.check_in("דניאל מזרחי", client_ip="192.168.137.13", claimed_box_id=3)

        report = self.attendance.cross_validate()
        self.assertTrue(report.is_count_matched)
        self.assertEqual(report.reported_count, 3)
        self.assertEqual(report.photo_headcount, 3)
        self.assertEqual(len(report.seat_collisions), 0)

        csv_out = self.attendance.export_csv()
        self.assertTrue(csv_out.startswith("\ufeff"))
        self.assertIn("עידן כהן", csv_out)
        self.assertIn("Present - Verified", csv_out)

    def test_detects_seat_box_collision(self) -> None:
        self.roster.load_from_csv_text("name\nעידן כהן\nנועה לוי\n")
        boxes = [
            BoundingBox(box_id=1, x1=10, y1=10, x2=50, y2=50),
            BoundingBox(box_id=2, x1=60, y1=10, x2=100, y2=50),
        ]
        self.attendance.record_photo_headcount(count=2, boxes=boxes)

        # Both students claim box #1 on the photo
        self.attendance.check_in("עידן כהן", client_ip="192.168.137.11", claimed_box_id=1)
        self.attendance.check_in("נועה לוי", client_ip="192.168.137.12", claimed_box_id=1)

        report = self.attendance.cross_validate()
        self.assertFalse(report.is_count_matched)
        self.assertEqual(len(report.seat_collisions), 1)
        self.assertIn("#1", report.seat_collisions[0])

    def test_counts_blocked_remote_attempts(self) -> None:
        self.roster.load_from_csv_text("name\nעידן כהן\n")
        with self.assertRaises(NetworkAccessError):
            self.attendance.check_in(
                "עידן כהן",
                client_ip="84.108.22.91",
                claimed_box_id=1,
                network_mode="remote",
            )
        report = self.attendance.cross_validate()
        self.assertEqual(report.unverified_ip_attempts, 1)


if __name__ == "__main__":
    unittest.main()
