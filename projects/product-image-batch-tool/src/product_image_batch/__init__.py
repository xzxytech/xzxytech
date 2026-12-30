"""Batch product-image standardization for marketplace listings."""

from .core import (
    DEFAULT_CANVAS,
    ImageResult,
    fit_to_canvas,
    make_comparison,
    normalize_to_srgb_rgb,
    parse_size,
    process_folder,
    save_with_budget,
    sku_name,
    write_reports,
)

__version__ = "1.0.0"
__all__ = [
    "DEFAULT_CANVAS",
    "ImageResult",
    "fit_to_canvas",
    "make_comparison",
    "normalize_to_srgb_rgb",
    "parse_size",
    "process_folder",
    "save_with_budget",
    "sku_name",
    "write_reports",
    "__version__",
]
