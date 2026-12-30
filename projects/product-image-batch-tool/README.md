# product-image-batch-tool

Batch-standardize a folder of product photos for marketplace listings
(Amazon, eBay, Shopify, Etsy, …) in one command.

Supplier photos arrive in every shape: wide, tall, transparent PNGs,
CMYK exports, 6 MB files, random filenames. Marketplaces want the
opposite: a uniform square canvas, a white background, sRGB colour,
a sane file size, and predictable names. Doing that by hand for 200
SKUs is an afternoon of clicking. This tool does it in seconds — and
tells you, per image, exactly what it changed and what it could not fix.

> **Honest scope — read this first.**
> This tool does **no AI background removal**. It pads images onto a
> white canvas and flattens transparency onto white, but an existing
> non-white background (a grey wall, a wooden table) stays in the
> picture. Those images are detected and flagged in the report so you
> can re-shoot or cut them out with a dedicated tool. It also cannot
> invent detail: small or blurry sources are flagged, not "enhanced".

## What it does

For every `jpg` / `jpeg` / `png` / `webp` in the input folder:

1. **Fixed canvas** — default `2000x2000`, any `WxH` configurable.
   - `pad` mode (default): scale to fit, fill the rest with white.
     The whole product is kept; nothing is cropped.
   - `crop` mode: scale to cover and centre-crop. Fills the frame,
     but can cut off product edges — opt-in only.
2. **White background handling** — transparency flattened onto white
   (never black), white padding around non-square shots.
3. **sRGB conversion** — embedded ICC profiles converted to sRGB via
   Pillow's ImageCms; CMYK / palette / grayscale converted to RGB;
   EXIF orientation applied so phone photos are not sideways.
4. **Quality + file-size budget** — JPEG/WebP quality control, plus an
   optional per-file KB cap: quality is lowered first, dimensions only
   as a last resort (and that is reported).
5. **SKU renaming** — `PREFIX-001.jpg`, `PREFIX-002.jpg`, … with
   configurable start number and digit width.
6. **Before/after sheets** — side-by-side labelled comparison images
   so you (or a client) can eyeball the whole batch at a glance.
7. **CSV + JSON report** — per image: original → new dimensions,
   file-size change, quality used, and warnings:
   - `low_resolution` — longest side under 1000 px (zoom will look soft)
   - `upscaled` — source smaller than the canvas; no real detail added
   - `possibly_blurry_or_low_detail` — edge-energy heuristic; a flag
     for human review, not a verdict (flat/plain shots can trigger it)
   - `background_not_white` — existing background detected and kept;
     see the honest-scope note above
   - `transparency_flattened_onto_white`, `cmyk_converted_to_srgb_rgb`,
     `icc_profile_converted_to_srgb`, `shrunk_below_canvas`, …
8. **Corrupt files are skipped, not fatal** — a broken `.jpg` is
   recorded in the report with its error and the batch continues.

## Quick start

Requires Python ≥ 3.10 and Pillow (the only dependency).

```bash
pip install Pillow          # or: pip install .   (uses pyproject.toml)

# Try it on the bundled synthetic samples:
python examples/generate_samples.py
PYTHONPATH=src python -m product_image_batch \
    examples/sample_input examples/sample_output \
    --size 2000x2000 --sku-prefix DEMO --max-kb 500
```

Output:

```text
OK      synthetic_bottle_transparent.png -> DEMO-001.jpg 900x1600 -> 2000x2000 (10KB -> 51KB)  [2 warning(s)]
OK      synthetic_mug_wide.jpg -> DEMO-002.jpg 1600x1000 -> 2000x2000 (42KB -> 52KB)  [1 warning(s)]
OK      synthetic_shoe_dark_bg.jpg -> DEMO-003.jpg 1800x1200 -> 2000x2000 (44KB -> 50KB)  [2 warning(s)]
OK      synthetic_tiny_ball.jpg -> DEMO-004.jpg 320x320 -> 2000x2000 (7KB -> 78KB)  [2 warning(s)]
SKIPPED synthetic_corrupt.jpg: UnidentifiedImageError: cannot identify image file ...
Done: 4 processed, 1 skipped, 4 with warnings.
```

Your own photos:

```bash
PYTHONPATH=src python -m product_image_batch ./raw_photos ./listing_ready \
    --size 2000x2000 --sku-prefix MUG-BLU --max-kb 500 --quality 88
# installed via pip instead? just:  product-image-batch ./raw_photos ./listing_ready ...
```

Result layout:

```text
listing_ready/
├── MUG-BLU-001.jpg
├── MUG-BLU-002.jpg
├── comparisons/
│   ├── MUG-BLU-001_before_after.jpg
│   └── MUG-BLU-002_before_after.jpg
├── report.csv
└── report.json
```

## Options

| Flag | Default | Meaning |
|---|---|---|
| `input` / `output` | — | Source folder / destination folder (created if missing) |
| `--size WxH` | `2000x2000` | Output canvas size |
| `--mode pad\|crop` | `pad` | White-pad (never crops the product) or fill-and-centre-crop |
| `--format jpg\|png\|webp` | `jpg` | Output format |
| `--quality 1-100` | `88` | JPEG/WebP quality |
| `--max-kb N` | off | Per-file size cap; lowers quality first, then dimensions |
| `--sku-prefix NAME` | off | Rename to `NAME-001`, `NAME-002`, … (off = keep cleaned original names) |
| `--start N` | `1` | First SKU number |
| `--digits N` | `3` | SKU number width (`001` vs `0001`) |
| `--recursive` | off | Also scan subfolders |
| `--no-comparisons` | off | Skip before/after sheets |

## Library use

```python
from pathlib import Path
from product_image_batch import process_folder, write_reports

results = process_folder(Path("raw"), Path("ready"),
                         canvas=(2000, 2000), sku_prefix="SKU", max_kb=500)
write_reports(results, Path("ready"))
for r in results:
    print(r.status, r.source, "->", r.output, r.warnings)
```

## Capability boundaries

- **No AI background removal / cutout.** Existing backgrounds are kept
  and flagged (`background_not_white`), never removed or replaced.
- **No upscaling magic.** Sources smaller than the canvas are scaled
  up to fit the spec and flagged (`upscaled`, `low_resolution`).
- **Blur detection is a heuristic** (edge energy), meant to route
  images to human review — not a sharpness guarantee either way.
- **White padding is pure white (255,255,255)**; if a marketplace
  wants a different background, that is a different job.
- Animated WebP / multi-frame images: only the first frame is used.
- The size cap is best-effort at extreme values: if even minimum
  quality at minimum dimensions cannot meet it, the file is written
  anyway and flagged `over_size_budget`.

## Tests

```bash
python -m unittest discover -s tests -v   # 18 tests, stdlib unittest only
```

Coverage includes canvas padding/cropping, transparency flattening,
CMYK/grayscale conversion, non-white-background and low-resolution
warnings, the file-size budget on a noisy image, comparison-sheet
layout, SKU naming, corrupt-file skipping, and CSV/JSON report shape.

## About this project

Self-built portfolio tool. The sample images in `examples/` are
**synthetic** — simple shapes drawn by `examples/generate_samples.py`,
labelled "SYNTHETIC" in the image and filename. They are not real
product photography, and this repository is **not a client case
study**; no client work, sales figures, or marketplace results are
claimed. Built with Python + [Pillow](https://python-pillow.org/);
no third-party code copied.

## License

MIT — see [LICENSE](LICENSE).
