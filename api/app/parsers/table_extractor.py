# api/app/parsers/table_extractor.py
"""
Advanced table extraction from PDF documents using pdfplumber.
Detects and extracts structured data from tables and converts to markdown format.
"""
from pathlib import Path
from typing import List, Dict, Any
import logging

logger = logging.getLogger(__name__)


def extract_tables_from_pdf(pdf_path: Path) -> List[Dict[str, Any]]:
    """
    Extract tables from a PDF file using pdfplumber.
    
    Args:
        pdf_path: Path to the PDF file
        
    Returns:
        List of dictionaries containing table data:
        [
            {
                "page": 1,
                "table_index": 0,
                "rows": 5,
                "cols": 3,
                "markdown": "| Header 1 | Header 2 |...",
                "data": [["cell1", "cell2"], ...],
                "bbox": {"x0": 100, "y0": 200, ...}
            }
        ]
    """
    try:
        import pdfplumber
    except ImportError:
        logger.warning(
            "pdfplumber not installed. Table extraction disabled. "
            "Install with: pip install pdfplumber"
        )
        return []
    
    tables = []
    
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page_num, page in enumerate(pdf.pages, start=1):
                # Extract tables from this page
                page_tables = page.extract_tables()
                
                if not page_tables:
                    continue
                
                for table_index, table_data in enumerate(page_tables):
                    if not table_data or len(table_data) == 0:
                        continue
                    
                    # Clean table data (remove None values)
                    cleaned_data = []
                    for row in table_data:
                        cleaned_row = [
                            str(cell).strip() if cell is not None else ""
                            for cell in row
                        ]
                        cleaned_data.append(cleaned_row)
                    
                    if len(cleaned_data) == 0:
                        continue
                    
                    # Convert to markdown format
                    markdown = _table_to_markdown(cleaned_data)
                    
                    # Get table bounding box for positioning
                    table_settings = page.find_tables()[table_index]
                    bbox = table_settings.bbox if hasattr(table_settings, 'bbox') else None
                    
                    tables.append({
                        "page": page_num,
                        "table_index": table_index,
                        "rows": len(cleaned_data),
                        "cols": len(cleaned_data[0]) if cleaned_data else 0,
                        "markdown": markdown,
                        "data": cleaned_data,
                        "bbox": bbox
                    })
                    
                    logger.info(
                        f"Extracted table from page {page_num}: "
                        f"{len(cleaned_data)} rows × {len(cleaned_data[0])} cols"
                    )
    
    except Exception as e:
        logger.error(f"Failed to extract tables from PDF: {e}")
        return []
    
    return tables


def _table_to_markdown(table_data: List[List[str]]) -> str:
    """
    Convert table data to markdown format.
    
    Args:
        table_data: 2D array of cell values
        
    Returns:
        Markdown-formatted table string
    """
    if not table_data or len(table_data) == 0:
        return ""
    
    lines = []
    
    # Assume first row is header
    header = table_data[0]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("| " + " | ".join(["---"] * len(header)) + " |")
    
    # Add data rows
    for row in table_data[1:]:
        # Pad row if it's shorter than header
        padded_row = row + [""] * (len(header) - len(row))
        lines.append("| " + " | ".join(padded_row[:len(header)]) + " |")
    
    return "\n".join(lines)


def table_to_requirement_text(table: Dict[str, Any], context_before: str = "") -> str:
    """
    Convert a table to a requirement-style text description.
    Useful for including tables in the RAG context.
    
    Args:
        table: Table dictionary from extract_tables_from_pdf
        context_before: Text appearing before the table (for context)
        
    Returns:
        Human-readable text representation of the table
    """
    parts = []
    
    if context_before:
        parts.append(context_before.strip())
    
    parts.append(f"[Table on page {table['page']} with {table['rows']} rows and {table['cols']} columns]")
    parts.append(table['markdown'])
    
    return "\n\n".join(parts)
