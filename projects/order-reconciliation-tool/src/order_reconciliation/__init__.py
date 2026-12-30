"""Order-to-payment reconciliation with zero third-party dependencies."""

from .core import Options, Result, Summary, reconcile
from .csv_io import Record, load_records

__version__ = "1.0.0"
__all__ = ["Options", "Record", "Result", "Summary", "load_records",
           "reconcile", "__version__"]
