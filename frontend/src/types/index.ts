// ============================================================================
// NexusAI Frontend - Type Definitions
// ============================================================================

/**
 * User account information
 */
export interface User {
  id: string;
  email: string;
  full_name: string | null;
  avatar_url: string | null;
  role: "user" | "admin";
  is_active: boolean;
  is_verified: boolean;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}

/**
 * Workspace with metadata and member count
 */
export interface Workspace {
  id: string;
  name: string;
  description: string | null;
  owner_id: string;
  is_active: boolean;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  member_count: number;
  document_count: number;
}

/**
 * Workspace member with user details
 */
export interface WorkspaceMember {
  id: string;
  workspace_id: string;
  user_id: string;
  user_email: string;
  user_full_name: string | null;
  role: "owner" | "admin" | "member" | "viewer";
  joined_at: string;
}

/**
 * Document file types supported by the system
 */
export type FileType = "pdf" | "docx" | "txt" | "md" | "csv" | "xlsx" | "unknown";

/**
 * Document processing status
 */
export type DocumentStatus = "pending" | "processing" | "indexed" | "failed";

/**
 * Document stored in a workspace
 */
export interface Document {
  id: string;
  workspace_id: string;
  filename: string;
  original_filename: string;
  file_type: FileType;
  mime_type: string;
  file_size: number;
  file_hash: string;
  status: DocumentStatus;
  error_message: string | null;
  metadata: Record<string, unknown>;
  chunk_count: number;
  created_at: string;
  updated_at: string;
  processed_at: string | null;
}

/**
 * Response after document upload
 */
export interface DocumentUploadResponse {
  id: string;
  filename: string;
  status: string;
  message: string;
}

/**
 * Document processing status response
 */
export interface DocumentStatusResponse {
  id: string;
  filename: string;
  status: string;
  progress: number;
  error_message: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

/**
 * Conversation thread
 */
export interface Conversation {
  id: string;
  workspace_id: string;
  user_id: string;
  title: string;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  message_count: number;
}

/**
 * Message role in a conversation
 */
export type MessageRole = "user" | "assistant" | "system";

/**
 * Single message within a conversation
 */
export interface Message {
  id: string;
  conversation_id: string;
  role: MessageRole;
  content: string;
  metadata: Record<string, unknown>;
  token_count: number;
  created_at: string;
}

/**
 * Request payload for chat completion
 */
export interface ChatRequest {
  message: string;
  conversation_id?: string;
  workspace_id: string;
  use_context?: boolean;
  max_context_chunks?: number;
  temperature?: number;
  max_tokens?: number;
  search_type?: string;
}

/**
 * Response from chat completion with context chunks
 */
export interface ChatResponse {
  message: Message;
  conversation_id: string;
  context_chunks: Array<{
    id: string;
    content: string;
    document_id: string;
    document_filename: string;
    similarity: number;
  }>;
  tokens_used: number;
}

/**
 * Generic paginated response wrapper.
 * Note: backend routes use the specific list key (workspaces, documents, etc.)
 * rather than a generic "items" field.
 */
export interface PaginatedResponse<T> {
  items?: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  has_next?: boolean;
  has_prev?: boolean;
  // Named list keys used by specific routes
  workspaces?: T[];
  documents?: T[];
  conversations?: T[];
  repositories?: T[];
  clients?: T[];
  folders?: T[];
  sync_items?: T[];
}

// ============================================================================
// Specific list response types (match actual backend response shapes)
// ============================================================================

export interface WorkspaceListResponse {
  workspaces: Workspace[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface DocumentListResponse {
  documents: Document[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ConversationListResponse {
  conversations: Conversation[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface RepositoryListResponse {
  repositories: Repository[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface DesktopClientListResponse {
  clients: DesktopClient[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface WatchedFolderListResponse {
  folders: WatchedFolder[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

/**
 * Standard API error response
 */
export interface ApiError {
  code: string;
  message: string;
  details?: Record<string, unknown>;
}

/**
 * Request payload for workspace creation
 */
export interface WorkspaceCreate {
  name: string;
  description?: string;
}

/**
 * Request payload for workspace update
 */
export interface WorkspaceUpdate {
  name?: string;
  description?: string;
  settings?: Record<string, unknown>;
}

/**
 * Request payload for adding a workspace member
 */
export interface WorkspaceMemberAdd {
  user_id: string;
  role: "admin" | "member" | "viewer";
}

/**
 * Request payload for updating a workspace member
 */
export interface WorkspaceMemberUpdate {
  role: "admin" | "member" | "viewer";
}

/**
 * Search request payload
 */
export interface SearchRequest {
  query: string;
  workspace_id: string;
  search_type: string;
  limit: number;
  document_ids?: string[];
}

/**
 * Single search result item
 */
export interface SearchResultItem {
  chunk_id: string;
  document_id: string;
  document_filename: string;
  content: string;
  chunk_index: number;
  token_count: number;
  score: number;
  search_type: string;
  rank: number;
  metadata: Record<string, unknown>;
}

/**
 * Search response envelope
 */
export interface SearchResponse {
  results: SearchResultItem[];
  total_found: number;
  query: string;
  search_type: string;
  latency_ms: number;
  embedding_latency_ms: number;
}

/**
 * Search result item (kept for backwards compat)
 */
export interface SearchResult {
  id: string;
  content: string;
  document_id: string;
  document_filename: string;
  score: number;
  metadata: Record<string, unknown>;
}

/**
 * Repository information
 */
export interface Repository {
  id: string;
  workspace_id: string;
  name: string;
  description: string | null;
  local_path: string | null;
  remote_url: string | null;
  source_url?: string | null;
  repository_type?: string;
  default_branch: string;
  status?: string;
  commit_hash?: string | null;
  error_message?: string | null;
  language_stats: Record<string, { files: number; lines: number; percentage: number }>;
  metadata?: Record<string, unknown>;
  is_active?: boolean;
  file_count?: number;
  total_lines?: number;
  created_at: string;
  updated_at: string;
  analyzed_at?: string | null;
  indexed_at?: string | null;
}

/**
 * Knowledge graph node
 */
export interface KnowledgeGraphNode {
  id: string;
  name: string;
  type: string;
  frequency: number;
}

/**
 * Knowledge graph edge
 */
export interface KnowledgeGraphEdge {
  id: string;
  source: string;
  target: string;
  type: string;
  weight: number;
}

/**
 * Knowledge graph data
 */
export interface KnowledgeGraphData {
  nodes: KnowledgeGraphNode[];
  edges: KnowledgeGraphEdge[];
  workspace_id: string;
}

/**
 * Entity in knowledge graph
 */
export interface Entity {
  id: string;
  name: string;
  type: string;
  frequency: number;
  created_at: string;
}

/**
 * Desktop client
 */
export interface DesktopClient {
  id: string;
  user_id?: string;
  name: string;
  platform: string;
  client_version: string;
  platform_version: string | null;
  status: string;
  last_heartbeat_at?: string | null;
  last_seen?: string | null;
  last_sync?: string | null;
  config: Record<string, unknown>;
  metadata?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

/**
 * Watched folder on desktop client
 */
export interface WatchedFolder {
  id: string;
  client_id: string;
  path: string;
  name: string;
  recursive: boolean;
  workspace_id: string | null;
  include_patterns: string[];
  exclude_patterns: string[];
  max_file_size: number | null;
  is_active: boolean;
  last_scan: string | null;
  file_count: number;
  total_size: number;
  config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

/**
 * Sync item representing a file to sync
 */
export interface SyncItem {
  id: string;
  client_id: string;
  watched_folder_id: string;
  workspace_id: string | null;
  local_path: string;
  relative_path: string;
  remote_path: string | null;
  status: string;
  content_hash: string | null;
  size: number;
  mime_type: string | null;
  last_modified_local: string | null;
  last_modified_remote: string | null;
  last_sync_attempt: string | null;
  error_message: string | null;
  retry_count: number;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}