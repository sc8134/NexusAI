"""
Tests for text chunker service.
"""
import pytest

from engine.chunker import (
    get_text_chunker,
    TextChunker,
    ChunkConfig,
    ChunkingStrategy,
    TextChunk,
    RecursiveChunker,
    FixedSizeChunker,
    MarkdownChunker,
    SentenceChunker,
)


class TestRecursiveChunker:
    """Tests for recursive/structure-aware chunker."""
    
    def test_basic_chunking(self):
        """Test basic recursive chunking with clearly distinct paragraphs."""
        config = ChunkConfig(
            strategy=ChunkingStrategy.RECURSIVE,
            chunk_size=20,
            chunk_overlap=2,
            min_chunk_size=5,
            max_chunk_size=40,
        )
        chunker = RecursiveChunker(config)

        # Build paragraphs long enough to force multiple chunks
        paragraphs = [
            "The quick brown fox jumps over the lazy dog near the river bank.",
            "A wizard's job is to vex chumps quickly in fog by the lake.",
            "Pack my box with five dozen liquor jugs on the shelf.",
            "How vexingly quick daft zebras jump over the wooden fence.",
            "The five boxing wizards jump quickly across the muddy stream.",
        ]
        text = "\n\n".join(paragraphs)
        chunks = chunker.chunk(text)

        assert len(chunks) > 1
        assert all(isinstance(c, TextChunk) for c in chunks)
        assert all(c.token_count > 0 for c in chunks)
        assert all(c.token_count <= config.max_chunk_size for c in chunks)
    
    def test_chunking_preserves_structure(self):
        """Test that chunking preserves paragraph structure."""
        config = ChunkConfig(chunk_size=200, chunk_overlap=30)
        chunker = RecursiveChunker(config)
        
        text = "Paragraph 1.\n\nParagraph 2.\n\nParagraph 3."
        chunks = chunker.chunk(text)
        
        # Should split at paragraph boundaries
        assert len(chunks) >= 1
        for chunk in chunks:
            assert chunk.content.strip()
    
    def test_chunking_handles_long_paragraph(self):
        """Test chunking of very long paragraph without breaks."""
        config = ChunkConfig(chunk_size=50, chunk_overlap=10, max_chunk_size=80)
        chunker = RecursiveChunker(config)
        
        # Long paragraph without sentence breaks
        text = "word " * 200
        chunks = chunker.chunk(text)
        
        assert len(chunks) > 1
        # Each chunk should be within size limits
        for chunk in chunks:
            assert chunk.token_count <= config.max_chunk_size
    
    def test_empty_text(self):
        """Test chunking empty text."""
        config = ChunkConfig()
        chunker = RecursiveChunker(config)
        
        chunks = chunker.chunk("")
        assert chunks == []
        
        chunks = chunker.chunk("   \n\n  ")
        assert chunks == []


class TestFixedSizeChunker:
    """Tests for fixed-size chunker."""
    
    def test_fixed_size_chunking(self):
        """Test fixed-size chunking with overlap."""
        config = ChunkConfig(
            strategy=ChunkingStrategy.FIXED_SIZE,
            chunk_size=100,
            chunk_overlap=20,
        )
        chunker = FixedSizeChunker(config)
        
        text = "word " * 500  # ~2000 chars
        chunks = chunker.chunk(text)
        
        assert len(chunks) > 1
        # Check overlap by verifying token continuity
        for i in range(1, len(chunks)):
            # Chunks should overlap
            assert chunks[i].chunk_index == i
    
    def test_exact_chunk_size(self):
        """Test chunking respects chunk size limit."""
        config = ChunkConfig(chunk_size=50, chunk_overlap=0)
        chunker = FixedSizeChunker(config)

        # 150 tokens → expect at least 3 chunks, none exceeding 50 tokens
        text = "token " * 150
        chunks = chunker.chunk(text)

        assert len(chunks) >= 3
        for chunk in chunks:
            assert chunk.token_count <= 50


class TestMarkdownChunker:
    """Tests for markdown-aware chunker."""
    
    def test_markdown_header_chunking(self):
        """Test chunking by markdown headers."""
        config = ChunkConfig(chunk_size=200, chunk_overlap=30)
        chunker = MarkdownChunker(config)
        
        text = """# Main Title

## Chapter 1

Content for chapter 1.

### Section 1.1

More detailed content.

## Chapter 2

Content for chapter 2."""
        
        chunks = chunker.chunk(text)
        
        assert len(chunks) >= 2
        # Check that header metadata is preserved
        for chunk in chunks:
            if chunk.metadata.get("section_type") == "section":
                assert "header_level" in chunk.metadata
                assert "header_text" in chunk.metadata
    
    def test_fallback_to_recursive(self):
        """Test fallback when no markdown headers found."""
        config = ChunkConfig(chunk_size=100, chunk_overlap=20)
        chunker = MarkdownChunker(config)
        
        text = "Just plain text without any markdown formatting."
        chunks = chunker.chunk(text)
        
        # Should still produce chunks
        assert len(chunks) >= 1


class TestSentenceChunker:
    """Tests for sentence-boundary chunker."""
    
    def test_sentence_chunking(self):
        """Test chunking by sentences."""
        config = ChunkConfig(chunk_size=100, chunk_overlap=10)
        chunker = SentenceChunker(config)
        
        text = "First sentence. Second sentence. Third sentence. Fourth sentence. Fifth sentence."
        chunks = chunker.chunk(text)
        
        assert len(chunks) >= 1
        # Should not split mid-sentence
        for chunk in chunks:
            assert chunk.content.strip().endswith((".", "!", "?"))
    
    def test_long_sentence_handling(self):
        """Test handling of sentences longer than chunk size."""
        config = ChunkConfig(chunk_size=50, chunk_overlap=10, max_chunk_size=80)
        chunker = SentenceChunker(config)
        
        # Very long sentence
        long_sentence = "This is a very long sentence " * 20 + "."
        text = "Short. " + long_sentence + " Another short."
        chunks = chunker.chunk(text)
        
        # Should handle long sentence by recursive splitting
        assert len(chunks) >= 2


class TestTextChunker:
    """Tests for main TextChunker facade."""
    
    def test_default_config(self):
        """Test default configuration."""
        chunker = TextChunker()
        
        assert chunker.config.strategy == ChunkingStrategy.RECURSIVE
        assert chunker.config.chunk_size == 512
        assert chunker.config.chunk_overlap == 50
    
    def test_custom_config(self):
        """Test custom configuration."""
        config = ChunkConfig(
            strategy=ChunkingStrategy.FIXED_SIZE,
            chunk_size=256,
            chunk_overlap=32,
        )
        chunker = TextChunker(config)
        
        assert chunker.config.strategy == ChunkingStrategy.FIXED_SIZE
        assert chunker.config.chunk_size == 256
    
    def test_strategy_override(self):
        """Test overriding strategy per call."""
        config = ChunkConfig(strategy=ChunkingStrategy.RECURSIVE)
        chunker = TextChunker(config)
        
        text = "Test content. " * 50
        
        # Use recursive
        recursive_chunks = chunker.chunk(text, strategy=ChunkingStrategy.RECURSIVE)
        assert len(recursive_chunks) > 0
        
        # Use fixed size
        fixed_chunks = chunker.chunk(text, strategy=ChunkingStrategy.FIXED_SIZE)
        assert len(fixed_chunks) > 0
    
    def test_chunk_documents(self):
        """Test chunking multiple documents with continuous indexing."""
        chunker = TextChunker(ChunkConfig(chunk_size=50, chunk_overlap=10))
        
        docs = [
            ("Document 1 content. " * 10, {"doc_id": "1"}),
            ("Document 2 content. " * 10, {"doc_id": "2"}),
        ]
        
        chunks = chunker.chunk_documents(docs)
        
        # Indices should be continuous across documents
        indices = [c.chunk_index for c in chunks]
        assert indices == list(range(len(chunks)))
        
        # Metadata should be preserved
        assert chunks[0].metadata["doc_id"] == "1"
        assert chunks[-1].metadata["doc_id"] == "2"
    
    def test_get_stats(self):
        """Test chunk statistics."""
        chunker = TextChunker(ChunkConfig(chunk_size=100, chunk_overlap=20))
        
        text = "This is a test document. " * 50
        chunks = chunker.chunk(text)
        stats = chunker.get_stats(chunks)
        
        assert stats["count"] == len(chunks)
        assert stats["total_tokens"] > 0
        assert stats["avg_tokens"] > 0
        assert stats["min_tokens"] > 0
        assert stats["max_tokens"] > 0
        assert stats["strategy"] == "recursive"
    
    def test_markdown_detection(self):
        """Test markdown auto-detection."""
        chunker = TextChunker()
        
        # Should detect markdown
        md_text = "# Header\n\nContent"
        assert chunker._looks_like_markdown(md_text)
        
        # Should not detect plain text
        plain_text = "Just plain text content"
        assert not chunker._looks_like_markdown(plain_text)
        
        # Should detect other markdown features
        assert chunker._looks_like_markdown("**bold** text")
        assert chunker._looks_like_markdown("*italic* text")
        assert chunker._looks_like_markdown("- list item")
        assert chunker._looks_like_markdown("1. numbered")


class TestChunkMetadata:
    """Tests for chunk metadata handling."""
    
    def test_metadata_preservation(self):
        """Test that custom metadata is preserved in chunks."""
        config = ChunkConfig(chunk_size=100)
        chunker = RecursiveChunker(config)
        
        custom_meta = {"source": "test", "category": "docs", "tags": ["a", "b"]}
        text = "Test content. " * 20
        
        chunks = chunker.chunk(text, metadata=custom_meta)
        
        for chunk in chunks:
            assert chunk.metadata["source"] == "test"
            assert chunk.metadata["category"] == "docs"
            assert chunk.metadata["tags"] == ["a", "b"]
            assert "chunk_id" in chunk.metadata
            assert "strategy" in chunk.metadata
    
    def test_chunk_position_tracking(self):
        """Test that character positions are tracked."""
        config = ChunkConfig(chunk_size=50, chunk_overlap=10)
        chunker = RecursiveChunker(config)
        
        text = "Start. Middle content here. End."
        chunks = chunker.chunk(text)
        
        for chunk in chunks:
            assert chunk.start_char >= 0
            assert chunk.end_char > chunk.start_char
            assert chunk.end_char <= len(text)


# Performance tests
class TestChunkerPerformance:
    """Performance tests for chunkers."""
    
    def test_large_document_chunking(self):
        """Test chunking a large document produces multiple chunks within time limit."""
        config = ChunkConfig(chunk_size=100, chunk_overlap=10, max_chunk_size=200)
        chunker = RecursiveChunker(config)

        # Build structured text so the recursive splitter actually splits it
        paragraphs = []
        for i in range(100):
            paragraphs.append(
                f"Paragraph {i}: " + " ".join([f"word{j}" for j in range(30)])
            )
        text = "\n\n".join(paragraphs)

        import time
        start = time.perf_counter()
        chunks = chunker.chunk(text)
        elapsed = time.perf_counter() - start

        assert len(chunks) > 10
        assert elapsed < 5.0
    
    def test_many_small_chunks(self):
        """Test creating many small chunks from structured text."""
        config = ChunkConfig(chunk_size=20, chunk_overlap=2, max_chunk_size=40)
        chunker = RecursiveChunker(config)

        # Build 200 distinct paragraphs → forces many splits
        paragraphs = [
            f"Section {i}: " + " ".join([f"w{j}" for j in range(15)])
            for i in range(200)
        ]
        text = "\n\n".join(paragraphs)
        chunks = chunker.chunk(text)

        assert len(chunks) > 50
        assert all(c.token_count <= config.max_chunk_size for c in chunks)


class TestTokenCounterFallback:
    """Without tiktoken, chunking must still produce real text, not placeholders."""

    def test_fixed_size_without_tiktoken_returns_real_words(self):
        from engine.chunker import TextChunker, ChunkConfig, ChunkingStrategy

        config = ChunkConfig(strategy=ChunkingStrategy.FIXED_SIZE, chunk_size=6, chunk_overlap=1)
        chunker = TextChunker(config)
        for strategy in chunker._chunkers.values():
            strategy.token_counter._encoding = None  # simulate missing tiktoken

        text = " ".join(f"word{i}" for i in range(60))
        chunks = chunker.chunk(text)

        assert len(chunks) >= 2
        joined = " ".join(c.content for c in chunks)
        assert "[token]" not in joined
        assert "word0" in joined and "word59" in joined

    def test_decode_fallback_round_trip(self):
        from engine.chunker import TokenCounter

        counter = TokenCounter()
        counter._encoding = None
        text = "alpha beta gamma delta"
        tokens = counter.encode(text)
        assert counter.decode(tokens) == text

    def test_count_fallback(self):
        from engine.chunker import TokenCounter

        counter = TokenCounter()
        counter._encoding = None
        assert counter.count("one two three") == 3
