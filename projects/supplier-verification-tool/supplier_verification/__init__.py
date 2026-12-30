"""China Supplier Verification Report Generator.

Desktop (desk) verification only: this package scores supplier data that a
human researcher has already collected from public / supplier-provided
sources. It does not scrape platforms, visit factories, or audit production.
"""

from .core import Assessment, Supplier, assess_suppliers, normalize_name

__version__ = "0.1.0"
__all__ = ["Assessment", "Supplier", "assess_suppliers", "normalize_name", "__version__"]
