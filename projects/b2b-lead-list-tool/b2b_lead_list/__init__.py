"""B2B Lead List Builder & Validator — clean, dedupe, grade company lists."""

from .cli import __version__
from .core import (
    completeness_score,
    deduplicate,
    extract_domain,
    grade_record,
    normalize_company_name,
    normalize_company_size,
    normalize_country,
    normalize_website,
    read_input_csv,
    run_pipeline,
    validate_domain,
    write_csv,
)

__all__ = [
    "__version__",
    "completeness_score",
    "deduplicate",
    "extract_domain",
    "grade_record",
    "normalize_company_name",
    "normalize_company_size",
    "normalize_country",
    "normalize_website",
    "read_input_csv",
    "run_pipeline",
    "validate_domain",
    "write_csv",
]
