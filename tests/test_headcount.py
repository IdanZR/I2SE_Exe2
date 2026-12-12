"""Unit tests for HeadcountService (Genuine OpenCV YuNet Neural Student Detector)."""

import io
from pathlib import Path
import unittest

import numpy as np
from PIL import Image, ImageDraw

from app.attendance_service import AttendanceService
from app.headcount_service import HeadcountService
from app.network_guard import NetworkGuard
from app.roster_service import RosterService


class TestHeadcountService(unittest.TestCase):
    def setUp(self) -> None:
        self.service = HeadcountService()
        self.data_dir = Path(__file__).resolve().parent.parent / "data"

    @staticmethod
    def _to_jpeg(img: Image.Image) -> bytes:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        return buf.getvalue()

    def test_ariel_classroom_photo_detects_real_students(self) -> None:
        photo_path = self.data_dir / "classroom_photo.jpg"
        self.assertTrue(photo_path.exists(), "classroom_photo.jpg must exist in data/")
        raw_bytes = photo_path.read_bytes()

        count, boxes, annotated_bytes = self.service.detect_and_annotate(raw_bytes)
        # Real multi-scale YuNet CNN detects all visible student faces (~34) without hardcoded boxes
        self.assertGreaterEqual(count, 30)
        self.assertLessEqual(count, 38)
        self.assertEqual(len(boxes), count)
        self.assertEqual([b.box_id for b in boxes], list(range(1, count + 1)))

        for b in boxes:
            self.assertGreaterEqual(b.x1, 0)
            self.assertGreaterEqual(b.y1, 0)
            self.assertLess(b.x1, b.x2)
            self.assertLess(b.y1, b.y2)
            self.assertGreaterEqual(b.confidence, 0.55)

        annotated_img = Image.open(io.BytesIO(annotated_bytes))
        self.assertEqual(annotated_img.size, (2000, 1500))

    def test_spatial_generalization_on_flipped_and_cropped_photos(self) -> None:
        photo_path = self.data_dir / "classroom_photo.jpg"
        orig = Image.open(photo_path).convert("RGB")
        w, h = orig.size

        full_count, _, _ = self.service.detect_and_annotate(photo_path.read_bytes())
        flipped_count, _, _ = self.service.detect_and_annotate(
            self._to_jpeg(orig.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
        )
        left_count, _, _ = self.service.detect_and_annotate(
            self._to_jpeg(orig.crop((0, 0, w // 2, h)))
        )
        right_count, _, _ = self.service.detect_and_annotate(
            self._to_jpeg(orig.crop((w // 2, 0, w, h)))
        )

        self.assertGreaterEqual(flipped_count, 30)
        self.assertGreater(left_count, 5)
        self.assertGreater(right_count, 10)
        self.assertLess(left_count, full_count)
        self.assertLess(right_count, full_count)

    def test_negative_control_solid_gray_image_returns_zero(self) -> None:
        gray = Image.new("RGB", (2000, 1500), color=(128, 128, 128))
        count, boxes, _ = self.service.detect_and_annotate(self._to_jpeg(gray))
        self.assertEqual(count, 0)
        self.assertEqual(boxes, [])

    def test_negative_control_two_color_adversarial_image_returns_zero(self) -> None:
        """Exact regression test for the 4:3 two-color image that fooled the legacy heuristic."""
        arr = np.full((1500, 2000, 3), 160, dtype=np.uint8)
        arr[900:, 900:] = (180, 140, 100)  # RGB warm brown lower-right
        img = Image.fromarray(arr, mode="RGB")

        count, boxes, _ = self.service.detect_and_annotate(self._to_jpeg(img))
        self.assertEqual(count, 0)
        self.assertEqual(boxes, [])

    def test_negative_control_synthetic_skin_ellipses_and_noise_return_zero(self) -> None:
        img = Image.new("RGB", (640, 480), color=(40, 50, 70))
        draw = ImageDraw.Draw(img)
        for cx in (120, 300, 480):
            draw.ellipse([(cx - 25, 180), (cx + 25, 240)], fill=(215, 165, 135))
        count_ell, _, _ = self.service.detect_and_annotate(self._to_jpeg(img))
        self.assertEqual(count_ell, 0)

        rng = np.random.default_rng(42)
        noise = Image.fromarray(rng.integers(0, 256, size=(600, 800, 3), dtype=np.uint8), mode="RGB")
        count_noise, _, _ = self.service.detect_and_annotate(self._to_jpeg(noise))
        self.assertEqual(count_noise, 0)

    def test_zero_headcount_photo_never_auto_opens_or_marks_verified_match(self) -> None:
        roster = RosterService(course_name="Test")
        roster.load_from_csv_text("name\nעידן כהן\n")
        att = AttendanceService(roster_service=roster, network_guard=NetworkGuard(), initial_open=False)

        gray = Image.new("RGB", (800, 600), color=(140, 140, 140))
        count, boxes, _ = self.service.detect_and_annotate(self._to_jpeg(gray))
        self.assertEqual(count, 0)

        state = att.record_photo_headcount(count=count, boxes=boxes, auto_open=True)
        self.assertFalse(state["is_open"], "0-headcount photo must never auto-open attendance")
        self.assertFalse(
            state["validation"]["is_count_matched"],
            "0 vs 0 must never be reported as a 100% verified match",
        )
        self.assertNotIn("100%", state["validation"]["status"])

    def test_exif_rotated_smartphone_photo_is_normalized_upright_with_matching_boxes(self) -> None:
        """
        Simulate a smartphone photo stored sideways with EXIF Orientation=6 (90 deg CW):
        normalize_photo() and detect_and_annotate() must transpose pixels upright so
        YuNet detects the same real faces and boxes match the upright pixel dimensions.
        """
        photo_path = self.data_dir / "classroom_photo.jpg"
        upright = Image.open(photo_path).convert("RGB").resize((1200, 900))
        expected_count, expected_boxes, _ = self.service.detect_and_annotate(self._to_jpeg(upright))
        self.assertGreater(expected_count, 10)

        # Rotate raw pixels 90 deg CCW (stored sideways as 900x1200) and tag EXIF Orientation=6 (Rotate 90 CW)
        sideways = upright.rotate(90, expand=True)
        self.assertEqual(sideways.size, (900, 1200))
        exif = sideways.getexif()
        exif[0x0112] = 6  # Orientation: Rotate 90 CW
        buf = io.BytesIO()
        sideways.save(buf, format="JPEG", quality=92, exif=exif)
        exif_bytes = buf.getvalue()

        norm_bytes, nw, nh = self.service.normalize_photo(exif_bytes)
        self.assertEqual((nw, nh), (1200, 900))

        # Normalized JPEG must be physically upright with no conflicting EXIF orientation tag
        norm_img = Image.open(io.BytesIO(norm_bytes))
        self.assertEqual(norm_img.size, (1200, 900))
        self.assertNotEqual(norm_img.getexif().get(0x0112), 6)

        rot_count, rot_boxes, _ = self.service.detect_and_annotate(exif_bytes)
        self.assertGreaterEqual(rot_count, expected_count - 2)
        self.assertLessEqual(rot_count, expected_count + 2)
        for b in rot_boxes:
            self.assertGreaterEqual(b.x1, 0)
            self.assertGreaterEqual(b.y1, 0)
            self.assertLess(b.x2, nw)
            self.assertLess(b.y2, nh)


if __name__ == "__main__":
    unittest.main()
