"""
Test configuration and fixtures — lightweight, no live DB required.
"""
import os

# Set DATABASE_URL before any project module imports so SQLAlchemy
# never tries to connect to PostgreSQL during the test session.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")

import tempfile
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# File / content fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def temp_file(tmp_path):
    """Create a temporary text file for testing."""
    p = tmp_path / "test.txt"
    p.write_bytes(b"This is a test document.\nIt has multiple lines.\nFor testing purposes.")
    return p


@pytest.fixture
def sample_pdf_content() -> bytes:
    """Minimal valid PDF with embedded text for testing."""
    return b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>
endobj
4 0 obj
<< /Length 44 >>
stream
BT /F1 12 Tf 100 700 Td (Test PDF Content) Tj ET
endstream
endobj
5 0 obj
<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>
endobj
xref
0 6
0000000000 65535 f
0000000009 00000 n
0000000058 00000 n
0000000115 00000 n
0000000266 00000 n
0000000360 00000 n
trailer
<< /Size 6 /Root 1 0 R >>
startxref
441
%%EOF"""


@pytest.fixture
def sample_csv_content() -> str:
    """Sample CSV content for testing."""
    return SAMPLE_CSV


# ---------------------------------------------------------------------------
# Service fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def document_parser():
    """Get document parser instance."""
    from services.document_parser import get_document_parser
    return get_document_parser()


@pytest.fixture
def text_chunker():
    """Get text chunker instance."""
    from services.chunker import get_text_chunker, ChunkConfig, ChunkingStrategy
    config = ChunkConfig(
        strategy=ChunkingStrategy.RECURSIVE,
        chunk_size=100,
        chunk_overlap=20,
    )
    return get_text_chunker(config)


# ---------------------------------------------------------------------------
# Sample text constants
# ---------------------------------------------------------------------------

SAMPLE_TEXT = """# Introduction

This is a sample document for testing the chunking functionality.

## Section 1

Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua.

## Section 2

Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat.

### Subsection 2.1

Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur.

## Conclusion

Excepteur sint occaecat cupidatat non proident, sunt in culpa qui officia deserunt mollit anim id est laborum."""


SAMPLE_MARKDOWN = """# Main Title

## Chapter 1

This is the first chapter with some content.

### Section 1.1

More detailed content here.

## Chapter 2

Second chapter with different content.

- List item 1
- List item 2
- List item 3

## Chapter 3

Final chapter with conclusion."""


SAMPLE_CSV = """name,age,city,salary
Alice,30,New York,75000
Bob,25,San Francisco,85000
Charlie,35,Chicago,65000
Diana,28,Boston,90000
Eve,32,Seattle,80000"""
