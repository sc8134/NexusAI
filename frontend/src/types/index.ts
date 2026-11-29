export interface User {
  id: string
  email: string
  full_name: string | null
  avatar_url: string | null
  role: 'user' | 'admin'
  is_active: boolean
  is_verified: boolean
  last_login_at: string | null
  created_at: string
  updated_at: string
}

export interface Workspace {
  id: string
  name: string
  description: string | null
  owner_id: string
  is_active: boolean
  settings: Record<string, unknown>
  created_at: string
  updated_at: string
  member_count: number
  document_count: number
}

export interface WorkspaceMember {
  id: string
  workspace_id: string
  user_id: string
  user_email: string
  user_full_name: string | null
  role: 'owner' | 'admin' | 'member' | 'viewer'
  joined_at: string
}

export interface Document {
  id: string
  workspace_id: string
  filename: string
  original_filename: string
  file_type: 'pdf' | 'docx' | 'txt' | 'md' | 'csv' | 'xlsx' | 'unknown'
  mime_type: string
  file_size: number
  file_hash: string
  status: 'pending' | 'processing' | 'indexed' | 'failed'
  error_message: string | null
  metadata: Record<string, unknown>
  chunk_count: number
  created_at: string
  updated_at: string
  processed_at: string | null
}

export interface DocumentUploadResponse {
  id: string
  filename: string
  status: string
  message: string
}

export interface DocumentStatusResponse {
  id: string
  filename: string
  status: string
  progress: number
  error_message: string | null
  chunk_count: number
  created_at: string
  updated_at: string
}

export interface Conversation {
  id: string
  workspace_id: string
  user_id: string
  title: string
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
  message_count: number
}

export interface Message {
  id: string
  conversation_id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  metadata: Record<string, unknown>
  token_count: number
  created_at: string
}

export interface ChatRequest {
  message: string
  conversation_id?: string
  workspace_id: string
  use_context?: boolean
  max_context_chunks?: number
  temperature?: number
  max_tokens?: number
}

export interface ChatResponse {
  message: Message
  conversation_id: string
  context_chunks: Array<{
    id: string
    content: string
    document_id: string
    document_filename: string
    similarity: number
  }>
  tokens_used: number
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  total_pages: number
  has_next: boolean
  has_prev: boolean
}

export interface ApiError {
  code: string
  message: string
  details?: Record<string, unknown>
}

export interface WorkspaceCreate {
  name: string
  description?: string
}

export interface WorkspaceUpdate {
  name?: string
  description?: string
  settings?: Record<string, unknown>
}

export interface WorkspaceMemberAdd {
  user_id: string
  role: 'admin' | 'member' | 'viewer'
}

export interface WorkspaceMemberUpdate {
  role: 'admin' | 'member' | 'viewer'
}