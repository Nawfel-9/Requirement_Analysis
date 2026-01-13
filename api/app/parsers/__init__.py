# api/app/parsers/__init__.py
"""
Document parsing utilities for Requirements Engineering platform.
"""
from .table_extractor import extract_tables_from_pdf

__all__ = ["extract_tables_from_pdf"]
