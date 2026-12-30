"""AI content fact-check workbook: structured human verification.

Extracts checkable claims from draft text, grades how risky each claim
is to publish unchecked (with transparent rules), suggests the kind of
primary source to check, and produces an Excel workbook + Markdown
report with verdict/evidence columns for a human reviewer. It does not
decide whether any claim is true.
"""

from .core import Claim, claims_from_csv, claims_from_lines, dedupe_claims, extract_claims

__version__ = "1.0.0"
__all__ = [
    "Claim",
    "claims_from_csv",
    "claims_from_lines",
    "dedupe_claims",
    "extract_claims",
    "__version__",
]
