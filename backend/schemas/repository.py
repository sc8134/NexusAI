"""
Repository schemas for API requests and responses.
"""
from datetime import datetime
from typing import Optional
from uuid import UUID
from enum import Enum

from pydantic import BaseModel, Field, HttpUrl
from typing import List, Dict, Any


class RepositoryType(str, Enum):
    LOCAL = "local"
    GITHUB = "github"
    GITLAB = "gitlab"
    BITBUCKET = "bitbucket"


class RepositoryStatus(str, Enum):
    PENDING = "pending"
    CLONING = "cloning"
    PARSING = "parsing"
    ANALYZING = "analyzing"
    INDEXED = "indexed"
    FAILED = "failed"


class Language(str, Enum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    GO = "go"
    RUST = "rust"
    JAVA = "java"
    CPP = "cpp"
    CSHARP = "csharp"
    RUBY = "ruby"
    PHP = "php"
    SWIFT = "swift"
    KOTLIN = "kotlin"
    SCALA = "scala"
    OTHER = "other"


class SymbolKind(str, Enum):
    MODULE = "module"
    CLASS = "class"
    INTERFACE = "interface"
    FUNCTION = "function"
    METHOD = "method"
    PROPERTY = "property"
    VARIABLE = "variable"
    CONSTANT = "constant"
    ENUM = "enum"
    STRUCT = "struct"
    TRAIT = "trait"
    TYPE_ALIAS = "type_alias"
    NAMESPACE = "namespace"
    IMPORT = "import"
    EXPORT = "export"


class ReferenceKind(str, Enum):
    CALL = "call"
    INSTANTIATION = "instantiation"
    INHERITANCE = "inheritance"
    IMPLEMENTATION = "implementation"
    IMPORT = "import"
    TYPE_REFERENCE = "type_reference"
    DECORATOR = "decorator"
    ASSIGNMENT = "assignment"
    ACCESS = "access"


class DocumentationType(str, Enum):
    OVERVIEW = "overview"
    ARCHITECTURE = "architecture"
    API_REFERENCE = "api_reference"
    MODULE_GUIDE = "module_guide"
    CLASS_GUIDE = "class_guide"
    FUNCTION_GUIDE = "function_guide"
    DEPENDENCY_GRAPH = "dependency_graph"
    USAGE_EXAMPLE = "usage_example"


# Request schemas
class RepositoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    repository_type: RepositoryType = RepositoryType.LOCAL
    source_url: Optional[HttpUrl] = None
    local_path: Optional[str] = None
    default_branch: str = "main"


class RepositoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    default_branch: Optional[str] = None


class RepositoryCloneRequest(BaseModel):
    source_url: HttpUrl
    branch: Optional[str] = None
    access_token: Optional[str] = None


class RepositoryAnalyzeRequest(BaseModel):
    include_patterns: Optional[List[str]] = None
    exclude_patterns: Optional[List[str]] = None
    max_file_size: int = 1024 * 1024  # 1MB
    languages: Optional[List[Language]] = None


class DocumentationGenerateRequest(BaseModel):
    doc_types: List[DocumentationType] = [DocumentationType.OVERVIEW, DocumentationType.ARCHITECTURE]
    target_symbols: Optional[List[str]] = None
    format: str = "markdown"


# Response schemas
from pydantic import ConfigDict

class RepositoryFileResponse(BaseModel):
    id: UUID
    repository_id: UUID
    path: str
    relative_path: str
    language: Language
    size_bytes: int
    line_count: int
    content_hash: str
    is_binary: bool
    is_generated: bool
    metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CodeSymbolResponse(BaseModel):
    id: UUID
    repository_id: UUID
    file_id: UUID
    parent_id: Optional[UUID]
    name: str
    qualified_name: str
    kind: SymbolKind
    signature: Optional[str]
    docstring: Optional[str]
    start_line: int
    end_line: int
    start_column: int
    end_column: int
    visibility: Optional[str]
    is_async: bool
    is_static: bool
    is_abstract: bool
    decorators: List[str]
    type_annotation: Optional[str]
    metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SymbolReferenceResponse(BaseModel):
    id: UUID
    source_symbol_id: UUID
    target_symbol_id: Optional[UUID]
    target_name: str
    target_qualified_name: Optional[str]
    kind: ReferenceKind
    file_id: UUID
    line: int
    column: int
    context: Optional[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RepositoryDocumentationResponse(BaseModel):
    id: UUID
    repository_id: UUID
    doc_type: DocumentationType
    title: str
    content: str
    format: str
    target_symbols: List[str]
    metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ArchitectureNodeResponse(BaseModel):
    id: UUID
    repository_id: UUID
    name: str
    qualified_name: str
    kind: str
    description: Optional[str]
    file_ids: List[str]
    symbol_ids: List[str]
    metadata: Dict[str, Any]
    x: Optional[float]
    y: Optional[float]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ArchitectureEdgeResponse(BaseModel):
    id: UUID
    repository_id: UUID
    source_id: UUID
    target_id: UUID
    kind: str
    weight: float
    metadata: Dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ArchitectureGraphResponse(BaseModel):
    nodes: List[ArchitectureNodeResponse]
    edges: List[ArchitectureEdgeResponse]


class LanguageStats(BaseModel):
    language: Language
    file_count: int
    line_count: int
    percentage: float


class RepositoryResponse(BaseModel):
    id: UUID
    workspace_id: UUID
    name: str
    description: Optional[str]
    repository_type: RepositoryType
    source_url: Optional[str]
    local_path: Optional[str]
    default_branch: str
    commit_hash: Optional[str]
    status: RepositoryStatus
    error_message: Optional[str]
    metadata: Dict[str, Any]
    language_stats: Dict[str, Any]
    file_count: int
    total_lines: int
    created_at: datetime
    updated_at: datetime
    indexed_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)


class RepositoryListResponse(BaseModel):
    repositories: List[RepositoryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class RepositoryStatsResponse(BaseModel):
    repository_id: UUID
    total_files: int
    total_lines: int
    total_symbols: int
    total_references: int
    languages: List[LanguageStats]
    symbol_kinds: Dict[str, int]
    complexity_score: float
    documentation_coverage: float


class SymbolSearchRequest(BaseModel):
    query: str
    kinds: Optional[List[SymbolKind]] = None
    languages: Optional[List[Language]] = None
    limit: int = 20
    offset: int = 0


class SymbolSearchResult(BaseModel):
    symbol: CodeSymbolResponse
    file: RepositoryFileResponse
    snippet: str
    score: float


class SymbolSearchResponse(BaseModel):
    results: List[SymbolSearchResult]
    total: int
    query: str
    latency_ms: float