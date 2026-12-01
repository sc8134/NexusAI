"""
Tests for document parser service.
"""
import pytest
from pathlib import Path
from io import BytesIO

from services.document_parser import (
    get_document_parser,
    PDFParser,
    DOCXParser,
    TextParser,
    CSVParser,
    XLSXParser,
    ParsedDocument,
)


class TestPDFParser:
    """Tests for PDF parser."""
    
    def test_parse_simple_pdf(self, sample_pdf_content):
        """Test parsing a simple PDF — verifies parser runs and returns a ParsedDocument."""
        parser = PDFParser()
        stream = BytesIO(sample_pdf_content)
        result = parser.parse_stream(stream, "test.pdf")

        assert isinstance(result, ParsedDocument)
        assert result.content is not None
        # pypdf may or may not extract text from a minimal synthetic PDF,
        # but the parser must not raise and must return a valid structure.
        assert result.page_count >= 1
    
    def test_parse_empty_pdf(self):
        """Test parsing empty PDF content."""
        parser = PDFParser()
        # Minimal empty PDF
        empty_pdf = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [] /Count 0 >>
endobj
xref
0 3
0000000000 65535 f
0000000009 00000 n
0000000058 00000 n
trailer
<< /Size 3 /Root 1 0 R >>
startxref
107
%%EOF"""
        stream = BytesIO(empty_pdf)
        result = parser.parse_stream(stream, "empty.pdf")
        
        assert result.page_count == 0
        assert result.content == ""


class TestDOCXParser:
    """Tests for DOCX parser."""
    
    def test_parse_docx_from_bytes(self):
        """Test parsing DOCX from bytes."""
        import docx
        from io import BytesIO
        
        # Create a test DOCX in memory
        doc = docx.Document()
        doc.add_heading("Test Title", level=1)
        doc.add_paragraph("This is a test paragraph.")
        doc.add_paragraph("Another paragraph with bold and italic text.")
        
        # Add a table
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Header 1"
        table.cell(0, 1).text = "Header 2"
        table.cell(1, 0).text = "Data 1"
        table.cell(1, 1).text = "Data 2"
        
        # Save to bytes
        buffer = BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        
        # Parse
        parser = DOCXParser()
        result = parser.parse_stream(buffer, "test.docx")
        
        assert isinstance(result, ParsedDocument)
        assert "Test Title" in result.content
        assert "test paragraph" in result.content
        assert "Header 1" in result.content
        assert "Data 1" in result.content
        assert result.metadata.get("paragraph_count", 0) > 0


class TestTextParser:
    """Tests for text/markdown parser."""
    
    def test_parse_plain_text(self):
        """Test parsing plain text file."""
        parser = TextParser()
        content = "Line 1\nLine 2\nLine 3"
        stream = BytesIO(content.encode("utf-8"))
        result = parser.parse_stream(stream, "test.txt")
        
        assert result.content == content
        assert result.metadata["line_count"] == 3
        assert result.word_count == 6
    
    def test_parse_markdown(self):
        """Test parsing markdown file."""
        parser = TextParser()
        content = "# Header 1\n\nSome text\n\n## Header 2\n\nMore text"
        stream = BytesIO(content.encode("utf-8"))
        result = parser.parse_stream(stream, "test.md")
        
        assert result.metadata["has_markdown_headers"] is True
        assert result.metadata["header_count"] == 2
    
    def test_parse_utf8_with_special_chars(self):
        """Test parsing UTF-8 with special characters."""
        parser = TextParser()
        content = "Hello 世界 🌍 café naïve résumé"
        stream = BytesIO(content.encode("utf-8"))
        result = parser.parse_stream(stream, "test.txt")
        
        assert result.content == content
        assert "世界" in result.content
        assert "🌍" in result.content


class TestCSVParser:
    """Tests for CSV parser."""
    
    def test_parse_csv(self, sample_csv_content):
        """Test parsing CSV content."""
        parser = CSVParser()
        stream = BytesIO(sample_csv_content.encode("utf-8"))
        result = parser.parse_stream(stream, "test.csv")
        
        assert "Alice" in result.content
        assert "New York" in result.content
        assert result.metadata["row_count"] == 5
        assert result.metadata["column_count"] == 4
        assert "name" in result.metadata["columns"]
        assert "salary" in result.metadata["columns"]
    
    def test_parse_tsv(self):
        """Test parsing TSV (tab-separated)."""
        parser = CSVParser()
        content = "col1\tcol2\tcol3\nval1\tval2\tval3"
        stream = BytesIO(content.encode("utf-8"))
        result = parser.parse_stream(stream, "test.tsv")
        
        assert result.metadata["column_count"] == 3
    
    def test_parse_csv_with_summary(self):
        """Test that numeric columns get summary statistics."""
        parser = CSVParser()
        content = "value\n1\n2\n3\n4\n5"
        stream = BytesIO(content.encode("utf-8"))
        result = parser.parse_stream(stream, "test.csv")
        
        assert "Summary Statistics" in result.content
        assert "mean=3.00" in result.content


class TestXLSXParser:
    """Tests for XLSX parser."""
    
    def test_parse_xlsx(self):
        """Test parsing XLSX with multiple sheets."""
        import openpyxl
        from io import BytesIO
        
        # Create test workbook
        wb = openpyxl.Workbook()
        ws1 = wb.active
        ws1.title = "Sheet1"
        ws1.append(["Name", "Age"])
        ws1.append(["Alice", 30])
        ws1.append(["Bob", 25])
        
        ws2 = wb.create_sheet("Sheet2")
        ws2.append(["Product", "Price"])
        ws2.append(["Apple", 1.50])
        ws2.append(["Banana", 0.75])
        
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        
        parser = XLSXParser()
        result = parser.parse_stream(buffer, "test.xlsx")
        
        assert result.metadata["sheet_count"] == 2
        assert "Sheet1" in result.metadata["sheets"]
        assert "Sheet2" in result.metadata["sheets"]
        assert "Alice" in result.content
        assert "Apple" in result.content


class TestDocumentParserIntegration:
    """Integration tests for the main DocumentParser class."""
    
    def test_auto_detect_pdf(self, sample_pdf_content):
        """Test auto-detection of PDF files routes to PDFParser."""
        parser = get_document_parser()
        stream = BytesIO(sample_pdf_content)
        result = parser.parse_stream(stream, "document.pdf")

        assert isinstance(result, ParsedDocument)
        assert result.page_count >= 1
    
    def test_auto_detect_by_extension(self):
        """Test detection by file extension."""
        parser = get_document_parser()
        
        # Test various extensions
        assert parser.can_parse("test.pdf")
        assert parser.can_parse("test.docx")
        assert parser.can_parse("test.txt")
        assert parser.can_parse("test.md")
        assert parser.can_parse("test.csv")
        assert parser.can_parse("test.xlsx")
        assert not parser.can_parse("test.unknown")
    
    def test_auto_detect_by_mime_type(self):
        """Test detection by MIME type."""
        parser = get_document_parser()
        
        assert parser.can_parse("test.bin", "application/pdf")
        assert parser.can_parse("test.bin", "text/plain")
        assert parser.can_parse("test.bin", "text/csv")
    
    def test_parse_large_text(self):
        """Test parsing larger text content."""
        parser = get_document_parser()
        words = ["word"] * 10000
        large_content = " ".join(words)
        stream = BytesIO(large_content.encode("utf-8"))
        result = parser.parse_stream(stream, "large.txt")

        # word_count uses split() — 10000 words separated by spaces
        assert result.word_count == 10000
        assert len(result.content) > 10000


# Test error handling
class TestParserErrorHandling:
    """Tests for parser error handling."""
    
    def test_invalid_pdf(self):
        """Test handling of invalid PDF."""
        parser = PDFParser()
        stream = BytesIO(b"This is not a PDF")
        
        with pytest.raises(Exception):  # FileProcessingError
            parser.parse_stream(stream, "invalid.pdf")
    
    def test_invalid_docx(self):
        """Test handling of invalid DOCX."""
        parser = DOCXParser()
        stream = BytesIO(b"This is not a DOCX")
        
        with pytest.raises(Exception):  # FileProcessingError
            parser.parse_stream(stream, "invalid.docx")
    
    def test_corrupted_csv(self):
        """Test handling of a CSV with inconsistent columns — pandas handles gracefully."""
        parser = CSVParser()
        # Inconsistent column counts — pandas reads with NaN fill, should not raise
        stream = BytesIO(b"col1,col2\nval1\nval2,val3,val4")
        result = parser.parse_stream(stream, "test.csv")
        assert isinstance(result, ParsedDocument)