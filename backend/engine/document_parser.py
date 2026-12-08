"""
Document parsing service for extracting text from various file formats.

Supports: PDF, DOCX, TXT, MD, CSV, XLSX
"""
import io
import csv
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO, Optional
from dataclasses import dataclass

import pypdf
import docx
import openpyxl

from core.config import settings
from core.exceptions import FileProcessingError
from core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ParsedDocument:
    """Result of document parsing."""
    content: str
    metadata: dict
    page_count: int = 0
    word_count: int = 0


class DocumentParserBase(ABC):
    """Abstract base class for document parsers."""

    @abstractmethod
    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse document and return extracted text with metadata."""
        pass

    @abstractmethod
    def parse_stream(self, stream: BinaryIO, filename: str) -> ParsedDocument:
        """Parse document from a binary stream."""
        pass

    @property
    @abstractmethod
    def supported_extensions(self) -> list[str]:
        """List of supported file extensions."""
        pass

    @property
    @abstractmethod
    def supported_mime_types(self) -> list[str]:
        """List of supported MIME types."""
        pass


class PDFParser(DocumentParserBase):
    """Parser for PDF documents using pypdf."""

    @property
    def supported_extensions(self) -> list[str]:
        return [".pdf"]

    @property
    def supported_mime_types(self) -> list[str]:
        return ["application/pdf"]

    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse PDF file and extract text."""
        try:
            with open(file_path, "rb") as f:
                return self.parse_stream(f, file_path.name)
        except Exception as e:
            logger.error("pdf_parse_failed path=%s error=%s", str(file_path), str(e))
            raise FileProcessingError(f"Failed to parse PDF: {str(e)}")

    def parse_stream(self, stream: BinaryIO, filename: str) -> ParsedDocument:
        """Parse PDF from binary stream."""
        try:
            reader = pypdf.PdfReader(stream)
            text_parts = []
            metadata = {
                "page_count": len(reader.pages),
                "file_name": filename,
            }

            # Extract metadata if available
            if reader.metadata:
                metadata.update({
                    "title": reader.metadata.get("/Title", ""),
                    "author": reader.metadata.get("/Author", ""),
                    "subject": reader.metadata.get("/Subject", ""),
                    "creator": reader.metadata.get("/Creator", ""),
                    "producer": reader.metadata.get("/Producer", ""),
                    "creation_date": str(reader.metadata.get("/CreationDate", "")),
                    "modification_date": str(reader.metadata.get("/ModDate", "")),
                })

            for page_num, page in enumerate(reader.pages):
                try:
                    text = page.extract_text()
                    if text:
                        text_parts.append(f"[Page {page_num + 1}]\n{text}")
                except Exception as e:
                    logger.warning("pdf_page_extract_failed page=%s error=%s", page_num + 1, str(e))
                    continue

            full_text = "\n\n".join(text_parts)
            word_count = len(full_text.split())

            return ParsedDocument(
                content=full_text,
                metadata=metadata,
                page_count=len(reader.pages),
                word_count=word_count,
            )
        except Exception as e:
            logger.error("pdf_stream_parse_failed filename=%s error=%s", filename, str(e))
            raise FileProcessingError(f"Failed to parse PDF stream: {str(e)}")


class DOCXParser(DocumentParserBase):
    """Parser for DOCX documents using python-docx."""

    @property
    def supported_extensions(self) -> list[str]:
        return [".docx", ".doc"]

    @property
    def supported_mime_types(self) -> list[str]:
        return [
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/msword",
        ]

    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse DOCX file and extract text."""
        try:
            with open(file_path, "rb") as f:
                return self.parse_stream(f, file_path.name)
        except Exception as e:
            logger.error("docx_parse_failed path=%s error=%s", str(file_path), str(e))
            raise FileProcessingError(f"Failed to parse DOCX: {str(e)}")

    def parse_stream(self, stream: BinaryIO, filename: str) -> ParsedDocument:
        """Parse DOCX from binary stream."""
        try:
            stream.seek(0)
            doc = docx.Document(stream)

            metadata = {
                "file_name": filename,
                "paragraph_count": len(doc.paragraphs),
            }

            # Extract core properties
            if doc.core_properties:
                metadata.update({
                    "title": doc.core_properties.title or "",
                    "author": doc.core_properties.author or "",
                    "subject": doc.core_properties.subject or "",
                    "keywords": doc.core_properties.keywords or "",
                    "category": doc.core_properties.category or "",
                    "created": str(doc.core_properties.created) if doc.core_properties.created else "",
                    "modified": str(doc.core_properties.modified) if doc.core_properties.modified else "",
                })
            # Extract text from paragraphs: strip style prefix for clean embedding content
            # Store style in metadata separately
            embedding_parts = []  # Clean text for embedding/search
            display_parts = []    # Styled text for display (kept in metadata)

            for para in doc.paragraphs:
                if para.text.strip():
                    style = para.style.name if para.style else "Normal"
                    clean_text = para.text.strip()
                    embedding_parts.append(clean_text)
                    display_parts.append(f"[{style}] {clean_text}")

            # Extract text from tables
            for table_idx, table in enumerate(doc.tables):
                table_text = []
                for row in table.rows:
                    row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if row_text:
                        table_text.append(" | ".join(row_text))
                if table_text:
                    table_block = "\n".join(table_text)
                    embedding_parts.append(table_block)
                    display_parts.append(f"[Table {table_idx + 1}]\n{table_block}")

            # Content used for embedding is clean (no style prefixes)
            full_text = "\n\n".join(embedding_parts)
            word_count = len(full_text.split())
            metadata["display_structure"] = "\n\n".join(display_parts[:50])  # Store first 50 for reference

            return ParsedDocument(
                content=full_text,
                metadata=metadata,
                page_count=1,  # DOCX doesn't have explicit pages
                word_count=word_count,
            )
        except Exception as e:
            logger.error("docx_stream_parse_failed filename=%s error=%s", filename, str(e))
            raise FileProcessingError(f"Failed to parse DOCX stream: {str(e)}")


class TextParser(DocumentParserBase):
    """Parser for plain text and markdown files."""

    @property
    def supported_extensions(self) -> list[str]:
        return [".txt", ".md", ".markdown", ".rst", ".log"]

    @property
    def supported_mime_types(self) -> list[str]:
        return ["text/plain", "text/markdown", "text/x-rst"]

    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse text file."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            return self._create_result(content, file_path.name)
        except UnicodeDecodeError:
            # Try with different encoding
            try:
                with open(file_path, "r", encoding="latin-1") as f:
                    content = f.read()
                return self._create_result(content, file_path.name)
            except Exception as e:
                logger.error("text_parse_failed path=%s error=%s", str(file_path), str(e))
                raise FileProcessingError(f"Failed to parse text file: {str(e)}")
        except Exception as e:
            logger.error("text_parse_failed path=%s error=%s", str(file_path), str(e))
            raise FileProcessingError(f"Failed to parse text file: {str(e)}")

    def parse_stream(self, stream: BinaryIO, filename: str) -> ParsedDocument:
        """Parse text from binary stream."""
        try:
            stream.seek(0)
            content = stream.read().decode("utf-8")
            return self._create_result(content, filename)
        except UnicodeDecodeError:
            stream.seek(0)
            try:
                content = stream.read().decode("latin-1")
                return self._create_result(content, filename)
            except Exception as e:
                logger.error("text_stream_parse_failed filename=%s error=%s", filename, str(e))
                raise FileProcessingError(f"Failed to parse text stream: {str(e)}")
        except Exception as e:
            logger.error("text_stream_parse_failed filename=%s error=%s", filename, str(e))
            raise FileProcessingError(f"Failed to parse text stream: {str(e)}")

    def _create_result(self, content: str, filename: str) -> ParsedDocument:
        """Create ParsedDocument from text content."""
        lines = content.splitlines()
        word_count = len(content.split())

        # Detect markdown structure
        headers = [line for line in lines if line.strip().startswith("#")]
        
        metadata = {
            "file_name": filename,
            "line_count": len(lines),
            "has_markdown_headers": len(headers) > 0,
            "header_count": len(headers),
        }

        return ParsedDocument(
            content=content,
            metadata=metadata,
            page_count=1,
            word_count=word_count,
        )


class CSVParser(DocumentParserBase):
    """Parser for CSV files using built-in csv module."""

    @property
    def supported_extensions(self) -> list[str]:
        return [".csv", ".tsv"]

    @property
    def supported_mime_types(self) -> list[str]:
        return ["text/csv", "text/tab-separated-values"]

    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse CSV file."""
        try:
            with open(file_path, "rb") as f:
                return self.parse_stream(f, file_path.name)
        except Exception as e:
            logger.error("csv_parse_failed path=%s error=%s", str(file_path), str(e))
            raise FileProcessingError(f"Failed to parse CSV: {str(e)}")

    def parse_stream(self, stream: BinaryIO, filename: str) -> ParsedDocument:
        """Parse CSV from binary stream."""
        try:
            stream.seek(0)
            sample = stream.read(8192)
            stream.seek(0)

            # Detect delimiter; fall back to comma if sniffer can't determine
            delimiter = ","
            try:
                sniffer = csv.Sniffer()
                detected = sniffer.sniff(sample.decode("utf-8", errors="ignore"))
                delimiter = detected.delimiter
            except csv.Error:
                pass  # Use default comma delimiter

            # Read all rows using csv module
            stream.seek(0)
            content = stream.read().decode("utf-8", errors="ignore")
            stream.seek(0)
            
            reader = csv.reader(io.StringIO(content), delimiter=delimiter)
            rows = list(reader)
            
            if not rows:
                return self._create_empty_document(filename)
            
            headers = rows[0]
            data_rows = rows[1:]
            
            return self._rows_to_document(headers, data_rows, filename)
        except Exception as e:
            logger.error("csv_stream_parse_failed filename=%s error=%s", filename, str(e))
            raise FileProcessingError(f"Failed to parse CSV stream: {str(e)}")

    def _rows_to_document(self, headers: list[str], data_rows: list[list[str]], filename: str) -> ParsedDocument:
        """Convert CSV rows to searchable text representation."""
        metadata = {
            "file_name": filename,
            "row_count": len(data_rows),
            "column_count": len(headers),
            "columns": headers,
        }

        # Create a text representation suitable for search
        text_parts = []
        
        # Add column headers
        text_parts.append("Columns: " + ", ".join(headers))
        text_parts.append("")
        
        # Add sample rows (first 100 for context)
        sample_size = min(100, len(data_rows))
        for idx, row in enumerate(data_rows[:sample_size]):
            # Pad row if needed
            padded_row = row + [""] * (len(headers) - len(row))
            row_text = " | ".join(f"{col}: {val}" for col, val in zip(headers, padded_row))
            text_parts.append(f"Row {idx + 1}: {row_text}")
        
        if len(data_rows) > sample_size:
            text_parts.append(f"\n... and {len(data_rows) - sample_size} more rows")

        # Summary Statistics for numeric columns
        numeric_stats = []
        for col_idx, header in enumerate(headers):
            values = []
            for row in data_rows:
                padded = row + [""] * (len(headers) - len(row))
                try:
                    values.append(float(padded[col_idx]))
                except (ValueError, IndexError):
                    pass
            if values:
                col_min = min(values)
                col_max = max(values)
                col_mean = sum(values) / len(values)
                numeric_stats.append(f"  {header}: min={col_min}, max={col_max}, mean={col_mean:.2f}")

        if numeric_stats:
            text_parts.append("\nSummary Statistics:")
            text_parts.extend(numeric_stats)

        full_text = "\n".join(text_parts)
        word_count = len(full_text.split())

        return ParsedDocument(
            content=full_text,
            metadata=metadata,
            page_count=1,
            word_count=word_count,
        )

    def _create_empty_document(self, filename: str) -> ParsedDocument:
        """Create empty document for empty CSV."""
        return ParsedDocument(
            content=f"Empty CSV file: {filename}",
            metadata={"file_name": filename, "row_count": 0, "column_count": 0, "columns": []},
            page_count=1,
            word_count=0,
        )


class XLSXParser(DocumentParserBase):
    """Parser for Excel files using openpyxl."""

    @property
    def supported_extensions(self) -> list[str]:
        return [".xlsx", ".xls"]

    @property
    def supported_mime_types(self) -> list[str]:
        return [
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.ms-excel",
        ]

    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse XLSX file."""
        try:
            with open(file_path, "rb") as f:
                return self.parse_stream(f, file_path.name)
        except Exception as e:
            logger.error("xlsx_parse_failed path=%s error=%s", str(file_path), str(e))
            raise FileProcessingError(f"Failed to parse XLSX: {str(e)}")

    def parse_stream(self, stream: BinaryIO, filename: str) -> ParsedDocument:
        """Parse XLSX from binary stream using openpyxl."""
        try:
            stream.seek(0)
            workbook = openpyxl.load_workbook(stream, read_only=True, data_only=True)
            return self._workbook_to_document(workbook, filename)
        except Exception as e:
            logger.error("xlsx_stream_parse_failed filename=%s error=%s", filename, str(e))
            raise FileProcessingError(f"Failed to parse XLSX stream: {str(e)}")

    def _workbook_to_document(self, workbook: openpyxl.Workbook, filename: str) -> ParsedDocument:
        """Convert workbook sheets to searchable text."""
        metadata = {
            "file_name": filename,
            "sheet_count": len(workbook.sheetnames),
            "sheets": {},
        }

        text_parts = []
        
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            
            # Get headers from first row
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                metadata["sheets"][sheet_name] = {
                    "row_count": 0,
                    "column_count": 0,
                    "columns": [],
                }
                continue
            
            headers = [str(cell) if cell is not None else "" for cell in rows[0]]
            data_rows = rows[1:]
            
            metadata["sheets"][sheet_name] = {
                "row_count": len(data_rows),
                "column_count": len(headers),
                "columns": headers,
            }
            
            text_parts.append(f"\n=== Sheet: {sheet_name} ===")
            text_parts.append("Columns: " + ", ".join(headers))
            text_parts.append("")
            
            # Add sample rows
            sample_size = min(50, len(data_rows))
            for idx, row in enumerate(data_rows[:sample_size]):
                # Pad row if needed
                padded_row = list(row) + [""] * (len(headers) - len(row))
                row_text = " | ".join(f"{col}: {val}" for col, val in zip(headers, padded_row))
                text_parts.append(f"Row {idx + 1}: {row_text}")
            
            if len(data_rows) > sample_size:
                text_parts.append(f"... and {len(data_rows) - sample_size} more rows")

        full_text = "\n".join(text_parts)
        word_count = len(full_text.split())

        return ParsedDocument(
            content=full_text,
            metadata=metadata,
            page_count=len(workbook.sheetnames),
            word_count=word_count,
        )


class DocumentParser:
    """
    Main document parser that routes to appropriate parser based on file type.
    """

    def __init__(self):
        self._parsers: dict[str, DocumentParserBase] = {}
        self._register_default_parsers()

    def _register_default_parsers(self):
        """Register all default parsers."""
        parsers = [
            PDFParser(),
            DOCXParser(),
            TextParser(),
            CSVParser(),
            XLSXParser(),
        ]
        for parser in parsers:
            for ext in parser.supported_extensions:
                self._parsers[ext.lower()] = parser
            for mime in parser.supported_mime_types:
                self._parsers[mime.lower()] = parser

    def register_parser(self, parser: DocumentParserBase):
        """Register a custom parser."""
        for ext in parser.supported_extensions:
            self._parsers[ext.lower()] = parser
        for mime in parser.supported_mime_types:
            self._parsers[mime.lower()] = parser

    def get_parser(self, filename: str, mime_type: Optional[str] = None) -> DocumentParserBase:
        """Get appropriate parser for file."""
        # Try MIME type first
        if mime_type and mime_type.lower() in self._parsers:
            return self._parsers[mime_type.lower()]
        
        # Try extension
        ext = Path(filename).suffix.lower()
        if ext in self._parsers:
            return self._parsers[ext]
        
        # Default to text parser
        logger.warning("no_parser_found filename=%s mime_type=%s", filename, mime_type)
        return TextParser()

    def parse(self, file_path: Path, mime_type: Optional[str] = None) -> ParsedDocument:
        """Parse document from file path."""
        parser = self.get_parser(file_path.name, mime_type)
        logger.info("parsing_document path=%s error=%s", str(file_path), parser.__class__.__name__)
        return parser.parse(file_path)

    def parse_stream(
        self, 
        stream: BinaryIO, 
        filename: str, 
        mime_type: Optional[str] = None
    ) -> ParsedDocument:
        """Parse document from binary stream."""
        parser = self.get_parser(filename, mime_type)
        logger.info("parsing_document_stream filename=%s parser=%s", filename, parser.__class__.__name__)
        return parser.parse_stream(stream, filename)

    def can_parse(self, filename: str, mime_type: Optional[str] = None) -> bool:
        """Check if file can be parsed."""
        if mime_type and mime_type.lower() in self._parsers:
            return True
        ext = Path(filename).suffix.lower()
        return ext in self._parsers


# Singleton instance
_document_parser: Optional[DocumentParser] = None


def get_document_parser() -> DocumentParser:
    """Get or create the global document parser instance."""
    global _document_parser
    if _document_parser is None:
        _document_parser = DocumentParser()
    return _document_parser


