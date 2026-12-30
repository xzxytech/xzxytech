"""Simplified Chinese localization QA pre-checker (stdlib only)."""

from .checker import Issue, Segment, GlossaryEntry, check_segments, load_segments, load_glossary

__all__ = ["Issue", "Segment", "GlossaryEntry", "check_segments", "load_segments", "load_glossary"]
__version__ = "0.1.0"
