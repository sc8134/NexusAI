"""
NexusAI Intelligence Engine

All AI/ML processing lives here:
- document_parser   : extract text from PDF/DOCX/TXT/CSV/XLSX
- chunker           : split text into overlapping chunks
- embeddings        : generate vectors via Ollama
- document_processor: orchestrate parse → chunk → embed → store
- vector_search     : semantic + keyword search over chunks
- knowledge_graph   : entity/relationship extraction
- unified_retrieval : combine vector + graph context
- cross_doc_synthesis: multi-document RAG synthesis
- repository_parser : parse code repositories
- repository_analyzer: analyse code structure and architecture
"""
