"""Unit tests for HeadcountService (Classroom Photo Student Counting & Box Annotation)."""

import io
from pathlib import Path
import unittest

from PIL import Image, ImageDraw

from app.headcount_service import HeadcountService


class TestHeadcountService(unittest.TestCase):
    def setUp(self) -> None:
        self.service = HeadcountService()
        self.data_dir = Path(__file__).resolve().parent.parent / "data"

    def test_ariel_classroom_photo_detects_36_numbered_boxes(self) -> None:
        photo_path = self.data_dir / "classroom_photo.jpg"
        self.assertTrue(photo_path.exists(), "classroom_photo.jpg must exist in data/")
        raw_bytes = photo_path.read_bytes()

        count, boxes, annotated_bytes = self.service.detect_and_annotate(raw_bytes)
        self.assertEqual(count, 36)
        self.assertEqual(len(boxes), 36)
        self.assertEqual([b.box_id for b in boxes], list(range(1, 37)))

        for b in boxes:
            self.assertGreaterEqual(b.x1, 0)
            self.assertGreaterEqual(b.y1, 0)
            self.assertLess(b.x1, b.x2)
            self.assertLess(b.y1, b.y2)

        annotated_img = Image.open(io.BytesIO(annotated_bytes))
        self.assertEqual(annotated_img.size, (2000, 1500))

    def test_synthetic_custom_image_headcount(self) -> None:
        img = Image.new("RGB", (640, 480), color=(40, 50, 70))
        draw = ImageDraw.Draw(img)
        # Draw 3 synthetic skin-tone patches representing faces
        for cx in (120, 300, 480):
            draw.ellipse([(cx - 25, 180), (cx + 25, 240)], fill=(215, 165, 135))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")

        count, boxes, annotated_bytes = self.service.detect_and_annotate(buf.getvalue())
        self.assertGreaterEqual(count, 3)
        self.assertEqual(len(boxes), count)
        self.assertGreater(len(annotated_bytes), 1000)


if __name__ == "__main__":
    unittest.main()
