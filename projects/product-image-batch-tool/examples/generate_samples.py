"""Generate SYNTHETIC sample product images (drawn shapes, not real photos).

These exist only so the demo and tests can run without real product
photography. They are labelled synthetic in every filename and must not
be presented as real product shots or client work.

Usage:  python examples/generate_samples.py [output_dir]
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw


def _mug() -> Image.Image:
    """Wide shot on white: exercises white padding (pad mode)."""
    img = Image.new("RGB", (1600, 1000), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([550, 250, 1050, 800], radius=40, fill=(37, 99, 235))
    d.arc([980, 350, 1250, 700], start=-80, end=80, fill=(37, 99, 235), width=45)
    d.rectangle([550, 250, 1050, 330], fill=(30, 64, 175))
    d.text((700, 500), "SYNTHETIC MUG", fill=(255, 255, 255))
    return img


def _bottle_transparent() -> Image.Image:
    """Transparent PNG: exercises flatten-onto-white."""
    img = Image.new("RGBA", (900, 1600), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([300, 350, 600, 1500], radius=60, fill=(22, 163, 74, 255))
    d.rectangle([390, 180, 510, 360], fill=(21, 128, 61, 255))
    d.rectangle([390, 90, 510, 190], fill=(17, 24, 39, 255))
    d.rectangle([330, 700, 570, 1050], fill=(255, 255, 255, 255))
    d.text((370, 850), "SYNTHETIC", fill=(17, 24, 39, 255))
    return img


def _shoe_dark_background() -> Image.Image:
    """Non-white background: must be flagged, NOT removed (no AI cutout)."""
    img = Image.new("RGB", (1800, 1200), (71, 85, 105))
    d = ImageDraw.Draw(img)
    d.polygon([(300, 800), (700, 500), (1100, 650), (1550, 800), (1550, 900), (300, 900)],
              fill=(220, 38, 38))
    d.rectangle([300, 880, 1550, 950], fill=(255, 255, 255))
    d.text((750, 730), "SYNTHETIC SHOE", fill=(255, 255, 255))
    return img


def _tiny() -> Image.Image:
    """Too-small image: exercises low-resolution / upscale warnings."""
    img = Image.new("RGB", (320, 320), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.ellipse([60, 60, 260, 260], fill=(245, 158, 11))
    d.text((95, 150), "SYNTHETIC", fill=(17, 24, 39))
    return img


def generate(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    _mug().save(output_dir / "synthetic_mug_wide.jpg", quality=92)
    written.append(output_dir / "synthetic_mug_wide.jpg")
    _bottle_transparent().save(output_dir / "synthetic_bottle_transparent.png")
    written.append(output_dir / "synthetic_bottle_transparent.png")
    _shoe_dark_background().save(output_dir / "synthetic_shoe_dark_bg.jpg", quality=92)
    written.append(output_dir / "synthetic_shoe_dark_bg.jpg")
    _tiny().save(output_dir / "synthetic_tiny_ball.jpg", quality=92)
    written.append(output_dir / "synthetic_tiny_ball.jpg")
    # A corrupt file with an image extension: must be skipped, not crash.
    (output_dir / "synthetic_corrupt.jpg").write_bytes(b"this is not a jpeg")
    written.append(output_dir / "synthetic_corrupt.jpg")
    return written


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "sample_input"
    for path in generate(target):
        print(f"wrote {path}")
