"""Tests for product-image-batch-tool. Run: python -m unittest discover -s tests -v"""

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PIL import Image, ImageDraw  # noqa: E402

from product_image_batch.core import (  # noqa: E402
    assess_warnings,
    blur_score,
    fit_to_canvas,
    is_near_white_border,
    make_comparison,
    normalize_to_srgb_rgb,
    parse_size,
    process_folder,
    save_with_budget,
    sku_name,
    write_reports,
)


def solid(size, color=(200, 30, 30), bg=(255, 255, 255)):
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    w, h = size
    d.rectangle([w // 4, h // 4, 3 * w // 4, 3 * h // 4], fill=color)
    return img


class ParseAndNaming(unittest.TestCase):
    def test_parse_size(self):
        self.assertEqual(parse_size("2000x2000"), (2000, 2000))
        self.assertEqual(parse_size(" 1600 X 1200 "), (1600, 1200))

    def test_parse_size_rejects_garbage(self):
        with self.assertRaises(ValueError):
            parse_size("big")
        with self.assertRaises(ValueError):
            parse_size("0x100")

    def test_sku_name(self):
        self.assertEqual(sku_name("MUG-BLU", 7), "MUG-BLU-007.jpg")
        self.assertEqual(sku_name("my sku!", 12, digits=4, ext="png"), "my-sku-0012.png")


class CanvasFitting(unittest.TestCase):
    def test_pad_keeps_subject_and_adds_white(self):
        out = fit_to_canvas(solid((1600, 800)), (2000, 2000), mode="pad")
        self.assertEqual(out.size, (2000, 2000))
        self.assertEqual(out.getpixel((10, 10)), (255, 255, 255))      # padded corner
        self.assertEqual(out.getpixel((1000, 1000)), (200, 30, 30))    # subject centre

    def test_pad_tall_image(self):
        out = fit_to_canvas(solid((600, 1800)), (1200, 1200), mode="pad")
        self.assertEqual(out.size, (1200, 1200))
        self.assertEqual(out.getpixel((5, 600)), (255, 255, 255))

    def test_crop_fills_frame(self):
        out = fit_to_canvas(solid((1600, 800)), (1000, 1000), mode="crop")
        self.assertEqual(out.size, (1000, 1000))

    def test_unknown_mode_rejected(self):
        with self.assertRaises(ValueError):
            fit_to_canvas(solid((100, 100)), (200, 200), mode="stretch")


class Normalization(unittest.TestCase):
    def test_transparency_flattens_onto_white(self):
        img = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
        ImageDraw.Draw(img).rectangle([100, 100, 300, 300], fill=(0, 0, 255, 255))
        out, warnings = normalize_to_srgb_rgb(img)
        self.assertEqual(out.mode, "RGB")
        self.assertEqual(out.getpixel((5, 5)), (255, 255, 255))
        self.assertEqual(out.getpixel((200, 200)), (0, 0, 255))
        self.assertIn("transparency_flattened_onto_white", warnings)

    def test_cmyk_and_grayscale_become_rgb(self):
        cmyk, w1 = normalize_to_srgb_rgb(Image.new("CMYK", (50, 50), (0, 100, 100, 0)))
        gray, w2 = normalize_to_srgb_rgb(Image.new("L", (50, 50), 128))
        self.assertEqual(cmyk.mode, "RGB")
        self.assertEqual(gray.mode, "RGB")
        self.assertTrue(any("cmyk" in w for w in w1))
        self.assertTrue(any("mode_converted" in w for w in w2))


class Warnings(unittest.TestCase):
    def test_non_white_background_flagged_not_removed(self):
        img = solid((1600, 1200), bg=(60, 60, 60))
        warnings = assess_warnings(img, (2000, 2000))
        self.assertTrue(any(w.startswith("background_not_white") for w in warnings))
        self.assertTrue(any("NOT" in w and "removed" in w for w in warnings))
        self.assertFalse(is_near_white_border(img))

    def test_white_background_not_flagged(self):
        img = solid((2400, 2400))
        warnings = assess_warnings(img, (2000, 2000))
        self.assertFalse(any(w.startswith("background_not_white") for w in warnings))
        self.assertTrue(is_near_white_border(img))

    def test_small_image_warnings(self):
        warnings = assess_warnings(solid((300, 300)), (2000, 2000))
        self.assertTrue(any(w.startswith("low_resolution") for w in warnings))
        self.assertTrue(any(w.startswith("upscaled") for w in warnings))

    def test_flat_image_scores_lower_than_detailed(self):
        flat = Image.new("RGB", (800, 800), (250, 250, 250))
        detailed = solid((800, 800))
        d = ImageDraw.Draw(detailed)
        for i in range(0, 800, 40):
            d.line([(i, 0), (i, 800)], fill=(0, 0, 0), width=3)
            d.line([(0, i), (800, i)], fill=(0, 0, 0), width=3)
        self.assertLess(blur_score(flat), blur_score(detailed))


class Saving(unittest.TestCase):
    def test_max_kb_budget_respected(self):
        # Noisy image compresses poorly, forcing quality/size reduction.
        import os
        img = Image.frombytes("RGB", (1200, 1200), os.urandom(1200 * 1200 * 3))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "noisy.jpg"
            written, quality, size = save_with_budget(
                img, path, fmt="jpg", quality=95, max_kb=120)
            self.assertLessEqual(written, 120 * 1024)
            self.assertEqual(path.stat().st_size, written)
            with Image.open(path) as reopened:
                self.assertEqual(reopened.size, size)
                self.assertEqual(reopened.format, "JPEG")

    def test_comparison_sheet_layout(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cmp.jpg"
            make_comparison(solid((800, 400)), solid((1000, 1000)), path, panel_height=300)
            with Image.open(path) as sheet:
                # left panel 600 wide (800x400 -> h300), right 300, +8 gap
                self.assertEqual(sheet.size, (600 + 300 + 8, 300 + 44))


class EndToEnd(unittest.TestCase):
    def _make_input(self, folder: Path):
        folder.mkdir(parents=True)
        solid((1600, 1000)).save(folder / "a_wide.jpg", quality=92)
        transparent = Image.new("RGBA", (800, 1400), (0, 0, 0, 0))
        ImageDraw.Draw(transparent).rectangle([200, 200, 600, 1200], fill=(0, 160, 0, 255))
        transparent.save(folder / "b_transparent.png")
        solid((1800, 1200), bg=(50, 50, 50)).save(folder / "c_dark.jpg", quality=92)
        (folder / "d_corrupt.jpg").write_bytes(b"not an image")
        (folder / "notes.txt").write_text("ignored: not an image extension")

    def test_process_folder_full_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "in", Path(td) / "out"
            self._make_input(src)
            results = process_folder(src, dst, canvas=(1000, 1000),
                                     sku_prefix="TEST", max_kb=400)
            by_status = {r.status for r in results}
            self.assertEqual(by_status, {"ok", "skipped"})
            ok = [r for r in results if r.status == "ok"]
            skipped = [r for r in results if r.status == "skipped"]
            self.assertEqual(len(ok), 3)
            self.assertEqual(len(skipped), 1)          # corrupt file skipped
            self.assertIn("d_corrupt", skipped[0].source)
            self.assertTrue(skipped[0].error)

            self.assertEqual([Path(r.output).name for r in ok],
                             ["TEST-001.jpg", "TEST-002.jpg", "TEST-003.jpg"])
            for r in ok:
                self.assertEqual((r.new_width, r.new_height), (1000, 1000))
                self.assertLessEqual(r.new_bytes, 400 * 1024)
                with Image.open(r.output) as out:
                    self.assertEqual(out.size, (1000, 1000))
                    self.assertEqual(out.mode, "RGB")
                self.assertTrue(Path(r.comparison).is_file())

            # White padding really is white on the wide shot.
            with Image.open(ok[0].output) as out:
                r_, g_, b_ = out.getpixel((5, 5))
                self.assertGreater(min(r_, g_, b_), 245)
            # Transparent PNG flattened onto white, not black.
            with Image.open(ok[1].output) as out:
                r_, g_, b_ = out.getpixel((5, 500))
                self.assertGreater(min(r_, g_, b_), 245)
            # Dark background kept + flagged (no fake AI removal).
            self.assertTrue(any(w.startswith("background_not_white")
                                for w in ok[2].warnings))

    def test_reports_written(self):
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "in", Path(td) / "out"
            self._make_input(src)
            results = process_folder(src, dst, canvas=(800, 800))
            csv_path, json_path = write_reports(results, dst)
            data = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(data["total"], 4)
            self.assertEqual(data["ok"], 3)
            self.assertEqual(data["skipped"], 1)
            self.assertIn("No AI background removal", data["note"])
            with csv_path.open(encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 4)
            self.assertIn("original_width", rows[0])
            self.assertIn("size_change_pct", rows[0])

    def test_missing_input_folder_raises(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                process_folder(Path(td) / "nope", Path(td) / "out")


if __name__ == "__main__":
    unittest.main()
