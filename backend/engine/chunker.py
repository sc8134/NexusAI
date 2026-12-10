"""
Text chunking service with semantic/recursive chunking strategy.

Splits documents into overlapping chunks suitable for embedding and retrieval.
"""
import re
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional
from uuid import uuid4

from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)


class ChunkingStrategy(str, Enum):
    """Available chunking strategies."""
    RECURSIVE = "recursive"        # Semantic/structure-aware (default)
    FIXED_SIZE = "fixed_size"      # Fixed token count with overlap
    MARKDOWN = "markdown"          # Markdown header-aware
    SENTENCE = "sentence"          # Sentence-boundary aware


@dataclass
class ChunkConfig:
    """Configuration for chunking."""
    strategy: ChunkingStrategy = ChunkingStrategy.RECURSIVE
    chunk_size: int = 512          # Target tokens per chunk
    chunk_overlap: int = 50        # Overlap tokens between chunks
    min_chunk_size: int = 50       # Minimum tokens per chunk
    max_chunk_size: int = 1024     # Maximum tokens per chunk


@dataclass
class TextChunk:
    """A single text chunk with metadata."""
    content: str
    chunk_index: int
    token_count: int
    start_char: int
    end_char: int
    metadata: dict


class TokenCounter:
    """Token counting utility using tiktoken if available, fallback to word-based estimation."""
    
    def __init__(self):
        self._encoding = None
        self._init_encoding()
    
    def _init_encoding(self):
        """Initialize tiktoken encoding."""
        try:
            import tiktoken
            # Use cl100k_base which works for most modern models
            self._encoding = tiktoken.get_encoding("cl100k_base")
        except ImportError:
            logger.warning("tiktoken_not_available_using_word_estimation")
            self._encoding = None
    
    def count(self, text: str) -> int:
        """Count tokens in text."""
        if self._encoding:
            return len(self._encoding.encode(text))
        # Fallback: word-based count (a word is one unit)
        return max(1, len(text.split()))

    def encode(self, text: str) -> "list[int] | list[str]":
        """Encode text to tokens.

        With tiktoken: real token IDs (ints).
        Without: the word list (strings). Both are indexable/sliceable
        and rejoinable via decode(), which is all the chunkers need.
        """
        if self._encoding:
            return self._encoding.encode(text)
        # Fallback: split on whitespace so decode() can reconstruct text
        return text.split()

    def decode(self, tokens: "list[int] | list[str]") -> str:
        """Decode tokens back to text."""
        if self._encoding:
            return self._encoding.decode(tokens)
        # Fallback: tokens are the words themselves
        return " ".join(tokens)


class ChunkerBase(ABC):
    """Abstract base class for chunkers."""
    
    def __init__(self, config: ChunkConfig):
        self.config = config
        self.token_counter = TokenCounter()
    
    @abstractmethod
    def chunk(self, text: str, metadata: Optional[dict] = None) -> list[TextChunk]:
        """Split text into chunks."""
        pass
    
    def _create_chunk(
        self, 
        content: str, 
        index: int, 
        start_char: int, 
        end_char: int,
        metadata: Optional[dict] = None
    ) -> TextChunk:
        """Create a TextChunk with token count."""
        token_count = self.token_counter.count(content)
        chunk_metadata = metadata.copy() if metadata else {}
        chunk_metadata.update({
            "chunk_id": str(uuid4()),
            "strategy": self.config.strategy.value,
        })
        return TextChunk(
            content=content,
            chunk_index=index,
            token_count=token_count,
            start_char=start_char,
            end_char=end_char,
            metadata=chunk_metadata,
        )


class RecursiveChunker(ChunkerBase):
    """
    Recursive/structure-aware chunker.
    
    Splits text by hierarchical separators (headers, paragraphs, sentences)
    to preserve semantic structure.
    """
    
    # Separators in order of preference (largest to smallest)
    SEPARATORS = [
        "\n\n\n",      # Major section breaks
        "\n\n",        # Paragraph breaks
        "\n",          # Line breaks
        ". ",          # Sentence breaks
        "? ",          # Question breaks
        "! ",          # Exclamation breaks
        "; ",          # Semicolon breaks
        ", ",          # Comma breaks
        " ",           # Word breaks
        "",            # Character breaks (last resort)
    ]
    
    # Markdown header patterns
    MARKDOWN_HEADERS = [
        (r"^#{1,6}\s+", "header"),  # # Header, ## Header, etc.
    ]
    
    def chunk(self, text: str, metadata: Optional[dict] = None) -> list[TextChunk]:
        """Chunk text recursively by separators."""
        if not text or not text.strip():
            return []
        
        # Normalize whitespace
        text = self._normalize_whitespace(text)
        
        chunks = self._recursive_split(text, self.SEPARATORS, 0)
        
        # Merge small chunks and enforce size limits
        chunks = self._post_process_chunks(chunks, metadata)
        
        logger.debug(
            "recursive_chunking_complete",
            original_length=len(text),
            chunk_count=len(chunks),
            strategy=self.config.strategy.value,
        )
        
        return chunks
    
    def _normalize_whitespace(self, text: str) -> str:
        """Normalize whitespace while preserving structure."""
        # Replace multiple spaces with single space (but keep newlines)
        lines = text.split("\n")
        normalized_lines = [re.sub(r"[ \t]+", " ", line).strip() for line in lines]
        return "\n".join(normalized_lines)
    
    def _recursive_split(
        self, 
        text: str, 
        separators: list[str], 
        level: int
    ) -> list[tuple[str, int, int]]:
        """
        Recursively split text by separators.
        
        Returns list of (content, start_char, end_char)
        """
        if not separators:
            return [(text, 0, len(text))]
        
        separator = separators[0]
        remaining_separators = separators[1:]
        
        if separator == "":
            # Character-level split (last resort)
            return self._split_by_size(text)
        
        parts = text.split(separator)
        
        # If no split occurred or only one part, try next separator
        if len(parts) <= 1:
            return self._recursive_split(text, remaining_separators, level + 1)
        
        # Reconstruct with separators and track positions
        chunks = []
        current_pos = 0
        
        for i, part in enumerate(parts):
            if not part:
                current_pos += len(separator) if i < len(parts) - 1 else 0
                continue
            
            part_start = current_pos
            part_end = current_pos + len(part)
            
            # Check if part is too large
            token_count = self.token_counter.count(part)
            if token_count > self.config.max_chunk_size and remaining_separators:
                # Recursively split this part
                sub_chunks = self._recursive_split(part, remaining_separators, level + 1)
                for sub_content, sub_start, sub_end in sub_chunks:
                    chunks.append((
                        sub_content,
                        part_start + sub_start,
                        part_start + sub_end
                    ))
            else:
                chunks.append((part, part_start, part_end))
            
            current_pos = part_end + (len(separator) if i < len(parts) - 1 else 0)
        
        return chunks
    
    def _split_by_size(self, text: str) -> list[tuple[str, int, int]]:
        """Split text by target chunk size (fallback)."""
        tokens = self.token_counter.encode(text)
        chunks = []
        
        for i in range(0, len(tokens), self.config.chunk_size - self.config.chunk_overlap):
            chunk_tokens = tokens[i:i + self.config.chunk_size]
            if not chunk_tokens:
                break
            
            chunk_text = self.token_counter.decode(chunk_tokens)
            # Find actual character positions (approximate)
            start_char = len(self.token_counter.decode(tokens[:i]))
            end_char = start_char + len(chunk_text)
            chunks.append((chunk_text, start_char, end_char))
        
        return chunks
    
    def _post_process_chunks(
        self, 
        raw_chunks: list[tuple[str, int, int]], 
        metadata: Optional[dict]
    ) -> list[TextChunk]:
        """Merge small chunks, enforce limits, add metadata."""
        if not raw_chunks:
            return []
        
        # First pass: create initial chunks
        chunks = []
        for i, (content, start, end) in enumerate(raw_chunks):
            content = content.strip()
            if not content:
                continue
            token_count = self.token_counter.count(content)
            
            # Skip if too small (unless it's the only chunk)
            if token_count < self.config.min_chunk_size and len(raw_chunks) > 1:
                # Try to merge with previous
                if chunks:
                    last_chunk = chunks[-1]
                    merged_content = last_chunk.content + "\n\n" + content
                    merged_tokens = self.token_counter.count(merged_content)
                    if merged_tokens <= self.config.max_chunk_size:
                        # Update last chunk
                        last_chunk.content = merged_content
                        last_chunk.token_count = merged_tokens
                        last_chunk.end_char = end
                        continue
            
            chunks.append(self._create_chunk(content, len(chunks), start, end, metadata))
        
        # Second pass: ensure no chunk exceeds max size
        final_chunks = []
        for chunk in chunks:
            if chunk.token_count <= self.config.max_chunk_size:
                final_chunks.append(chunk)
            else:
                # Split oversized chunk
                sub_chunks = self._split_oversized_chunk(chunk, metadata)
                final_chunks.extend(sub_chunks)
        
        # Re-index
        for i, chunk in enumerate(final_chunks):
            chunk.chunk_index = i
        
        return final_chunks
    
    def _split_oversized_chunk(
        self, 
        chunk: TextChunk, 
        metadata: Optional[dict]
    ) -> list[TextChunk]:
        """Split a chunk that exceeds max size."""
        tokens = self.token_counter.encode(chunk.content)
        sub_chunks = []
        
        for i in range(0, len(tokens), self.config.chunk_size - self.config.chunk_overlap):
            chunk_tokens = tokens[i:i + self.config.chunk_size]
            if not chunk_tokens:
                break
            
            sub_content = self.token_counter.decode(chunk_tokens)
            sub_chunks.append(self._create_chunk(
                sub_content,
                len(sub_chunks),
                chunk.start_char + int(len(chunk.content) * i / len(tokens)),
                chunk.start_char + int(len(chunk.content) * (i + len(chunk_tokens)) / len(tokens)),
                metadata
            ))
        
        return sub_chunks


class FixedSizeChunker(ChunkerBase):
    """Fixed-size chunker with configurable overlap."""
    
    def chunk(self, text: str, metadata: Optional[dict] = None) -> list[TextChunk]:
        """Split text into fixed-size token chunks."""
        if not text or not text.strip():
            return []
        
        tokens = self.token_counter.encode(text)
        chunks = []
        
        step = self.config.chunk_size - self.config.chunk_overlap
        if step <= 0:
            step = self.config.chunk_size
        
        for i in range(0, len(tokens), step):
            chunk_tokens = tokens[i:i + self.config.chunk_size]
            if not chunk_tokens:
                break
            
            chunk_text = self.token_counter.decode(chunk_tokens)
            # Approximate character positions
            start_char = int(len(text) * i / len(tokens)) if tokens else 0
            end_char = int(len(text) * (i + len(chunk_tokens)) / len(tokens)) if tokens else len(text)
            
            chunks.append(self._create_chunk(
                chunk_text, len(chunks), start_char, end_char, metadata
            ))
        
        logger.debug(
            "fixed_size_chunking_complete",
            original_tokens=len(tokens),
            chunk_count=len(chunks),
        )
        
        return chunks


class MarkdownChunker(ChunkerBase):
    """Markdown-aware chunker that respects header hierarchy."""
    
    HEADER_PATTERN = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)
    
    def chunk(self, text: str, metadata: Optional[dict] = None) -> list[TextChunk]:
        """Chunk markdown by header structure."""
        if not text or not text.strip():
            return []
        
        # Find all headers
        headers = list(self.HEADER_PATTERN.finditer(text))
        
        if not headers:
            # No headers, fall back to recursive
            recursive_chunker = RecursiveChunker(self.config)
            return recursive_chunker.chunk(text, metadata)
        
        chunks = []
        prev_end = 0
        
        for i, match in enumerate(headers):
            header_level = len(match.group(1))
            header_text = match.group(2)
            header_start = match.start()
            header_end = match.end()
            
            # Content from previous header to this header
            if header_start > prev_end:
                content = text[prev_end:header_start].strip()
                if content:
                    chunks.append(self._create_chunk(
                        content, len(chunks), prev_end, header_start,
                        {**(metadata or {}), "section_type": "content", "header_level": 0}
                    ))
            
            # Find end of this section (next header of same or higher level)
            section_end = len(text)
            for j in range(i + 1, len(headers)):
                next_level = len(headers[j].group(1))
                if next_level <= header_level:
                    section_end = headers[j].start()
                    break
            
            # Content including header
            section_content = text[header_start:section_end].strip()
            if section_content:
                # If section is too large, recursively chunk it
                token_count = self.token_counter.count(section_content)
                if token_count > self.config.max_chunk_size:
                    sub_chunks = self._chunk_section(section_content, header_level, header_text, metadata)
                    chunks.extend(sub_chunks)
                else:
                    chunks.append(self._create_chunk(
                        section_content, len(chunks), header_start, section_end,
                        {**(metadata or {}), "section_type": "section", "header_level": header_level, "header_text": header_text}
                    ))
            
            prev_end = section_end
        
        # Handle any trailing content
        if prev_end < len(text):
            content = text[prev_end:].strip()
            if content:
                chunks.append(self._create_chunk(
                    content, len(chunks), prev_end, len(text),
                    {**(metadata or {}), "section_type": "content", "header_level": 0}
                ))
        
        logger.debug(
            "markdown_chunking_complete",
            header_count=len(headers),
            chunk_count=len(chunks),
        )
        
        return chunks
    
    def _chunk_section(
        self, 
        content: str, 
        header_level: int, 
        header_text: str,
        metadata: Optional[dict]
    ) -> list[TextChunk]:
        """Recursively chunk a large section."""
        recursive_chunker = RecursiveChunker(self.config)
        sub_chunks = recursive_chunker.chunk(content, metadata)
        
        # Add header info to metadata
        for chunk in sub_chunks:
            chunk.metadata.update({
                "section_type": "section_part",
                "header_level": header_level,
                "header_text": header_text,
            })
        
        return sub_chunks


class SentenceChunker(ChunkerBase):
    """Sentence-boundary aware chunker."""
    
    SENTENCE_PATTERN = re.compile(r'(?<=[.!?])\s+(?=[A-Z])')
    
    def chunk(self, text: str, metadata: Optional[dict] = None) -> list[TextChunk]:
        """Split text by sentences, then group into chunks."""
        if not text or not text.strip():
            return []
        
        # Split into sentences
        sentences = self.SENTENCE_PATTERN.split(text)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        chunks = []
        current_chunk = []
        current_tokens = 0
        
        for sentence in sentences:
            sentence_tokens = self.token_counter.count(sentence)
            
            # If single sentence exceeds max, split it
            if sentence_tokens > self.config.max_chunk_size:
                if current_chunk:
                    chunks.append(self._finalize_chunk(current_chunk, metadata))
                    current_chunk = []
                    current_tokens = 0
                
                # Split long sentence recursively
                recursive_chunker = RecursiveChunker(self.config)
                sub_chunks = recursive_chunker.chunk(sentence, metadata)
                chunks.extend(sub_chunks)
                continue
            
            # Check if adding this sentence exceeds chunk size
            if current_tokens + sentence_tokens > self.config.chunk_size and current_chunk:
                chunks.append(self._finalize_chunk(current_chunk, metadata))
                current_chunk = []
                current_tokens = 0
            
            current_chunk.append(sentence)
            current_tokens += sentence_tokens
        
        # Add remaining
        if current_chunk:
            chunks.append(self._finalize_chunk(current_chunk, metadata))
        
        logger.debug(
            "sentence_chunking_complete",
            sentence_count=len(sentences),
            chunk_count=len(chunks),
        )
        
        return chunks
    
    def _finalize_chunk(self, sentences: list[str], metadata: Optional[dict]) -> TextChunk:
        """Create chunk from accumulated sentences."""
        content = " ".join(sentences)
        return self._create_chunk(content, 0, 0, len(content), metadata)


class TextChunker:
    """
    Main text chunker that selects strategy and handles chunking.
    """
    
    def __init__(self, config: Optional[ChunkConfig] = None):
        self.config = config or ChunkConfig()
        self._chunkers = {
            ChunkingStrategy.RECURSIVE: RecursiveChunker(self.config),
            ChunkingStrategy.FIXED_SIZE: FixedSizeChunker(self.config),
            ChunkingStrategy.MARKDOWN: MarkdownChunker(self.config),
            ChunkingStrategy.SENTENCE: SentenceChunker(self.config),
        }
    
    def chunk(
        self, 
        text: str, 
        strategy: Optional[ChunkingStrategy] = None,
        metadata: Optional[dict] = None
    ) -> list[TextChunk]:
        """
        Chunk text using specified strategy.
        
        Args:
            text: Text to chunk
            strategy: Chunking strategy (uses config default if not specified)
            metadata: Additional metadata to attach to chunks
            
        Returns:
            List of TextChunk objects
        """
        strategy = strategy or self.config.strategy
        chunker = self._chunkers.get(strategy)
        
        if not chunker:
            logger.warning("unknown_strategy_fallback strategy=%s", strategy)
            chunker = self._chunkers[ChunkingStrategy.RECURSIVE]
        
        # Auto-detect markdown for markdown strategy
        if strategy == ChunkingStrategy.MARKDOWN and not self._looks_like_markdown(text):
            logger.info("markdown_not_detected_fallback_to_recursive")
            chunker = self._chunkers[ChunkingStrategy.RECURSIVE]
        
        return chunker.chunk(text, metadata)
    
    def chunk_documents(
        self, 
        documents: list[tuple[str, dict]],  # (text, metadata)
        strategy: Optional[ChunkingStrategy] = None
    ) -> list[TextChunk]:
        """Chunk multiple documents with continuous indexing."""
        all_chunks = []
        global_index = 0
        
        for text, metadata in documents:
            doc_chunks = self.chunk(text, strategy, metadata)
            for chunk in doc_chunks:
                chunk.chunk_index = global_index
                global_index += 1
            all_chunks.extend(doc_chunks)
        
        return all_chunks
    
    def _looks_like_markdown(self, text: str) -> bool:
        """Heuristic to detect markdown content."""
        markdown_indicators = [
            r"^#{1,6}\s+",      # Headers
            r"\*\*.*\*\*",      # Bold
            r"\*.*\*",          # Italic
            r"```",             # Code blocks
            r"\[.*\]\(.*\)",    # Links
            r"^\s*[-*+]\s+",    # Lists
            r"^\s*\d+\.\s+",    # Numbered lists
        ]
        
        for pattern in markdown_indicators:
            if re.search(pattern, text, re.MULTILINE):
                return True
        return False
    
    def get_stats(self, chunks: list[TextChunk]) -> dict:
        """Get statistics about chunks."""
        if not chunks:
            return {"count": 0}
        
        token_counts = [c.token_count for c in chunks]
        return {
            "count": len(chunks),
            "total_tokens": sum(token_counts),
            "avg_tokens": sum(token_counts) / len(chunks),
            "min_tokens": min(token_counts),
            "max_tokens": max(token_counts),
            "strategy": chunks[0].metadata.get("strategy", "unknown") if chunks else "unknown",
        }


# Singleton instance
_text_chunker: Optional[TextChunker] = None


def get_text_chunker(config: Optional[ChunkConfig] = None) -> TextChunker:
    """Get or create the global text chunker instance."""
    global _text_chunker
    if _text_chunker is None:
        _text_chunker = TextChunker(config)
    return _text_chunker

