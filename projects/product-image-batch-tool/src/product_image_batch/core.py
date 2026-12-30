"""Core batch product-image processing.

Honest scope: this tool standardizes canvas size, pads with white,
flattens transparency onto white, converts colour mode to sRGB RGB,
compresses to a quality / file-size budget, renames by SKU sequence,
and emits before/after comparisons plus a report.

It does NOT do AI background removal. An existing non-white background
stays in the picture; the tool only detects and warns about it.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
DEFAULT_CANVAS = (2000, 2000)
WHITE = (255, 255, 255)


@dataclass
class ImageResult:
    source: str
    status: str  # "ok" | "skipped"
    output: str = ""
    comparison: str = ""
    original_width: int = 0
    original_height: int = 0
    original_mode: str = ""
    new_width: int = 0
    new_height: int = 0
    original_bytes: int = 0
    new_bytes: int = 0
    size_change_pct: float | None = None
    jpeg_quality: int | None = None
    warnings: list[str] = field(default_factory=list)
    error: str = ""


def parse_size(text: str) -> tuple[int, int]:
    """Parse '2000x2000' (also accepts '2000X2000' / '2000,2000')."""
    m = re.fullmatch(r"\s*(\d+)\s*[xX,]\s*(\d+)\s*", text or "")
    if not m:
        raise ValueError(f"invalid size {text!r}, expected e.g. 2000x2000")
    w, h = int(m.group(1)), int(m.group(2))
    if w <= 0 or h <= 0:
        raise ValueError("canvas dimensions must be positive")
    return w, h


def _font(size: int = 28):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def border_mean_rgb(img: Image.Image, band: int = 4) -> tuple[float, float, float]:
    """Mean RGB of the image border band (background heuristic)."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    band = max(1, min(band, w // 2 or 1, h // 2 or 1))
    strips = [
        rgb.crop((0, 0, w, band)),
        rgb.crop((0, h - band, w, h)),
        rgb.crop((0, 0, band, h)),
        rgb.crop((w - band, 0, w, h)),
    ]
    totals = [0.0, 0.0, 0.0]
    count = 0
    for strip in strips:
        mean = ImageStat.Stat(strip).mean
        n = strip.size[0] * strip.size[1]
        for i in range(3):
            totals[i] += mean[i] * n
        count += n
    return tuple(t / count for t in totals)  # type: ignore[return-value]


def is_near_white_border(img: Image.Image, threshold: int = 242) -> bool:
    return all(c >= threshold for c in border_mean_rgb(img))


def blur_score(img: Image.Image) -> float:
    """Edge-energy heuristic: stddev of a FIND_EDGES pass on grayscale.

    Low score = little edge detail = possibly blurry OR simply a plain /
    flat product shot. It is a flag for human review, not a verdict.
    """
    gray = img.convert("L")
    # Downscale for speed/stability on huge inputs.
    gray.thumbnail((800, 800))
    edges = gray.filter(ImageFilter.FIND_EDGES)
    return float(ImageStat.Stat(edges).stddev[0])


def normalize_to_srgb_rgb(img: Image.Image) -> tuple[Image.Image, list[str]]:
    """EXIF-orient, convert embedded ICC profile to sRGB when present,
    flatten alpha onto white, and return plain RGB."""
    warnings: list[str] = []
    img = ImageOps.exif_transpose(img)

    icc = img.info.get("icc_profile")
    if icc:
        try:
            src_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            srgb = ImageCms.createProfile("sRGB")
            converted = ImageCms.profileToProfile(
                img, src_profile, srgb, outputMode="RGB"
            )
            if converted is not None:
                img = converted
                warnings.append("icc_profile_converted_to_srgb")
        except Exception:
            warnings.append("icc_profile_present_but_unreadable_kept_as_is")

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGBA", rgba.size, WHITE + (255,))
        img = Image.alpha_composite(background, rgba).convert("RGB")
        warnings.append("transparency_flattened_onto_white")
    elif img.mode == "CMYK":
        img = img.convert("RGB")
        warnings.append("cmyk_converted_to_srgb_rgb")
    elif img.mode != "RGB":
        warnings.append(f"mode_converted_to_rgb_from_{img.mode.lower()}")
        img = img.convert("RGB")
    return img, warnings


def fit_to_canvas(
    img: Image.Image,
    canvas: tuple[int, int] = DEFAULT_CANVAS,
    mode: str = "pad",
    background: tuple[int, int, int] = WHITE,
) -> Image.Image:
    """Fit *img* onto a fixed canvas.

    mode="pad"  (default): scale to fit inside, pad the rest with white.
                The whole subject is kept; nothing is cropped.
    mode="crop": scale to cover, centre-crop the overflow. Fills the
                frame but can cut off subject edges.
    """
    if mode not in ("pad", "crop"):
        raise ValueError(f"unknown mode {mode!r}, expected 'pad' or 'crop'")
    cw, ch = canvas
    if mode == "crop":
        return ImageOps.fit(img, (cw, ch), method=Image.LANCZOS)
    fitted = ImageOps.contain(img, (cw, ch), method=Image.LANCZOS)
    out = Image.new("RGB", (cw, ch), background)
    out.paste(fitted, ((cw - fitted.size[0]) // 2, (ch - fitted.size[1]) // 2))
    return out


def _encode(img: Image.Image, fmt: str, quality: int) -> bytes:
    buf = io.BytesIO()
    if fmt == "jpg":
        img.save(buf, "JPEG", quality=quality, optimize=True, subsampling=1)
    elif fmt == "webp":
        img.save(buf, "WEBP", quality=quality, method=4)
    elif fmt == "png":
        img.save(buf, "PNG", optimize=True)
    else:
        raise ValueError(f"unsupported output format {fmt!r}")
    return buf.getvalue()


def save_with_budget(
    img: Image.Image,
    path: Path,
    fmt: str = "jpg",
    quality: int = 88,
    max_kb: int | None = None,
    min_quality: int = 40,
) -> tuple[int, int | None, tuple[int, int]]:
    """Save *img*, honouring an optional file-size cap.

    Strategy: lower JPEG/WebP quality first; if still over budget at
    min_quality, shrink dimensions in 10% steps (reported back so the
    caller can warn). Returns (bytes_written, quality_used, final_size).
    PNG has no quality knob, so only shrinking applies there.
    """
    if not 1 <= quality <= 100:
        raise ValueError("quality must be 1..100")
    current = img
    q = quality
    while True:
        data = _encode(current, fmt, q)
        if max_kb is None or len(data) <= max_kb * 1024:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return len(data), (None if fmt == "png" else q), current.size
        if fmt != "png" and q > min_quality:
            q = max(min_quality, q - 8)
            continue
        # Still too big: shrink 10% and retry from the quality floor.
        w, h = current.size
        if min(w, h) <= 200:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return len(data), (None if fmt == "png" else q), current.size
        current = current.resize((max(1, int(w * 0.9)), max(1, int(h * 0.9))), Image.LANCZOS)


def make_comparison(
    before: Image.Image,
    after: Image.Image,
    path: Path,
    panel_height: int = 600,
    label_height: int = 44,
) -> Path:
    """Side-by-side BEFORE | AFTER sheet with labels, saved as JPEG."""
    def panel(img: Image.Image) -> Image.Image:
        rgb = img.convert("RGB")
        scale = panel_height / rgb.size[1]
        width = max(1, round(rgb.size[0] * scale))
        return rgb.resize((width, panel_height), Image.LANCZOS)

    left, right = panel(before), panel(after)
    sheet = Image.new(
        "RGB", (left.size[0] + right.size[0] + 8, panel_height + label_height), (32, 32, 32)
    )
    draw = ImageDraw.Draw(sheet)
    font = _font(28)
    draw.text((12, 8), "BEFORE", fill=(255, 255, 255), font=font)
    draw.text((left.size[0] + 20, 8), "AFTER", fill=(255, 255, 255), font=font)
    sheet.paste(left, (0, label_height))
    sheet.paste(right, (left.size[0] + 8, label_height))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, "JPEG", quality=88, optimize=True)
    return path


def sku_name(prefix: str, index: int, digits: int = 3, ext: str = "jpg") -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", prefix).strip("-") or "SKU"
    return f"{safe}-{index:0{digits}d}.{ext}"


def assess_warnings(
    original: Image.Image,
    canvas: tuple[int, int],
    *,
    min_recommended_px: int = 1000,
    blur_threshold: float = 6.0,
) -> list[str]:
    warnings: list[str] = []
    w, h = original.size
    if max(w, h) < min_recommended_px:
        warnings.append(
            f"low_resolution: longest side {max(w, h)}px is below the "
            f"{min_recommended_px}px recommended minimum for marketplace zoom"
        )
    if w < canvas[0] and h < canvas[1]:
        warnings.append(
            f"upscaled: source {w}x{h} is smaller than the {canvas[0]}x{canvas[1]} "
            "canvas; upscaling adds no real detail"
        )
    if blur_score(original) < blur_threshold:
        warnings.append(
            "possibly_blurry_or_low_detail: edge-energy heuristic is low; "
            "check sharpness manually (flat/plain shots can also trigger this)"
        )
    if not is_near_white_border(original):
        mean = border_mean_rgb(original)
        warnings.append(
            "background_not_white: border mean RGB "
            f"({mean[0]:.0f},{mean[1]:.0f},{mean[2]:.0f}); white padding was "
            "added around the image but the existing background was NOT "
            "removed (this tool does no AI background removal)"
        )
    return warnings


def process_folder(
    input_dir: Path,
    output_dir: Path,
    *,
    canvas: tuple[int, int] = DEFAULT_CANVAS,
    mode: str = "pad",
    fmt: str = "jpg",
    quality: int = 88,
    max_kb: int | None = None,
    sku_prefix: str | None = None,
    start_index: int = 1,
    digits: int = 3,
    comparisons: bool = True,
    recursive: bool = False,
) -> list[ImageResult]:
    input_dir, output_dir = Path(input_dir), Path(output_dir)
    if not input_dir.is_dir():
        raise FileNotFoundError(f"input folder not found: {input_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    pattern = "**/*" if recursive else "*"
    sources = sorted(
        p for p in input_dir.glob(pattern)
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
        and output_dir not in p.parents
    )

    results: list[ImageResult] = []
    index = start_index
    for src in sources:
        result = ImageResult(
            source=str(src), status="ok", original_bytes=src.stat().st_size
        )
        try:
            with Image.open(src) as opened:
                opened.load()
                result.original_width, result.original_height = opened.size
                result.original_mode = opened.mode
                normalized, norm_warnings = normalize_to_srgb_rgb(opened.copy())
        except Exception as exc:  # corrupt / not really an image: skip, keep going
            result.status = "skipped"
            result.error = f"{type(exc).__name__}: {exc}"
            results.append(result)
            continue

        result.warnings.extend(norm_warnings)
        result.warnings.extend(assess_warnings(normalized, canvas))

        fitted = fit_to_canvas(normalized, canvas, mode=mode)
        if sku_prefix:
            out_name = sku_name(sku_prefix, index, digits, fmt)
            index += 1
        else:
            out_name = f"{re.sub(r'[^A-Za-z0-9_-]+', '-', src.stem).strip('-') or 'image'}.{fmt}"
        out_path = output_dir / out_name

        written, quality_used, final_size = save_with_budget(
            fitted, out_path, fmt=fmt, quality=quality, max_kb=max_kb
        )
        result.output = str(out_path)
        result.new_width, result.new_height = final_size
        result.new_bytes = written
        result.jpeg_quality = quality_used
        if result.original_bytes:
            result.size_change_pct = round(
                (written - result.original_bytes) / result.original_bytes * 100, 1
            )
        if final_size != canvas:
            result.warnings.append(
                f"shrunk_below_canvas: final size {final_size[0]}x{final_size[1]} "
                f"instead of {canvas[0]}x{canvas[1]} to meet the {max_kb}KB cap"
            )
        if max_kb is not None and written > max_kb * 1024:
            result.warnings.append(
                f"over_size_budget: {written // 1024}KB still exceeds the {max_kb}KB cap"
            )

        if comparisons:
            comp_path = output_dir / "comparisons" / f"{Path(out_name).stem}_before_after.jpg"
            make_comparison(normalized, fitted, comp_path)
            result.comparison = str(comp_path)

        results.append(result)
    return results


def write_reports(results: list[ImageResult], output_dir: Path) -> tuple[Path, Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = [asdict(r) for r in results]

    json_path = output_dir / "report.json"
    json_path.write_text(
        json.dumps(
            {
                "tool": "product-image-batch-tool",
                "note": (
                    "Canvas padding / white flattening only. No AI background "
                    "removal is performed; non-white backgrounds are flagged, "
                    "not removed."
                ),
                "total": len(rows),
                "ok": sum(1 for r in rows if r["status"] == "ok"),
                "skipped": sum(1 for r in rows if r["status"] == "skipped"),
                "images": rows,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    csv_path = output_dir / "report.csv"
    fields = [
        "source", "status", "output", "comparison",
        "original_width", "original_height", "original_mode",
        "new_width", "new_height", "original_bytes", "new_bytes",
        "size_change_pct", "jpeg_quality", "warnings", "error",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            flat = {k: row.get(k, "") for k in fields}
            flat["warnings"] = " | ".join(row["warnings"])
            writer.writerow(flat)
    return csv_path, json_path
