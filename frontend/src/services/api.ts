// ============================================================================
// NexusAI Frontend - API Service Layer
// ============================================================================

import axios, { AxiosError, AxiosRequestConfig, InternalAxiosRequestConfig } from "axios";
import type {
  User,
  Workspace,
  WorkspaceCreate,
  WorkspaceUpdate,
  WorkspaceMember,
  WorkspaceMemberAdd,
  WorkspaceMemberUpdate,
  Document,
  DocumentUploadResponse,
  DocumentStatusResponse,
  Conversation,
  Message,
  ChatRequest,
  ChatResponse,
  SearchRequest,
  SearchResponse,
  Repository,
  KnowledgeGraphData,
  Entity,
  DesktopClient,
  WatchedFolder,
  SyncItem,
  ApiError,
  WorkspaceListResponse,
  DocumentListResponse,
  ConversationListResponse,
  RepositoryListResponse,
  DesktopClientListResponse,
  WatchedFolderListResponse,
} from "../types";

const API_URL = import.meta.env.VITE_API_URL || "/api/v1";

/**
 * Create axios instance with default configuration
 */
export const api = axios.create({
  baseURL: API_URL,
  headers: {
    "Content-Type": "application/json",
  },
  withCredentials: true, // Important for HttpOnly cookies
});

// Request interceptor for logging
api.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    console.log(`[API] ${config.method?.toUpperCase()} ${config.url}`);
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor for error handling and token refresh
api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };

    // Handle 401 - try to refresh token
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;

      try {
        await api.post("/auth/refresh");
        return api(originalRequest);
      } catch {
        // Refresh failed, redirect to login
        window.location.href = "/login";
        return Promise.reject(error);
      }
    }

    return Promise.reject(error);
  }
);

// ============================================================================
// Authentication API
// ============================================================================

export const authApi = {
  /**
   * Authenticate user with email and password
   */
  login: (email: string, password: string) =>
    api.post("/auth/login", { email, password }),

  /**
   * Register new user account
   */
  register: (data: { email: string; password: string; full_name?: string }) =>
    api.post("/auth/register", data),

  /**
   * Logout current user
   */
  logout: () => api.post("/auth/logout"),

  /**
   * Get current authenticated user
   */
  me: () => api.get<User>("/auth/me"),

  /**
   * Refresh access token
   */
  refresh: () => api.post("/auth/refresh"),

  /**
   * Change user password
   */
  changePassword: (data: { current_password: string; new_password: string }) =>
    api.post("/auth/change-password", data),

  /**
   * Update user profile
   */
  updateProfile: (data: { full_name?: string; avatar_url?: string }) =>
    api.patch<User>("/auth/me", data),
};

// ============================================================================
// Workspace API
// ============================================================================

export const workspaceApi = {
  /**
   * List workspaces with pagination
   */
  list: (page = 1, pageSize = 20) =>
    api.get<WorkspaceListResponse>("/workspaces", {
      params: { page, page_size: pageSize },
    }),

  /**
   * Create new workspace
   */
  create: (data: WorkspaceCreate) => api.post<Workspace>("/workspaces", data),

  /**
   * Get workspace by ID
   */
  get: (id: string) => api.get<Workspace>(`/workspaces/${id}`),

  /**
   * Update workspace
   */
  update: (id: string, data: WorkspaceUpdate) =>
    api.patch<Workspace>(`/workspaces/${id}`, data),

  /**
   * Delete workspace
   */
  delete: (id: string) => api.delete(`/workspaces/${id}`),

  /**
   * Get workspace members
   */
  members: {
    list: (workspaceId: string) =>
      api.get<WorkspaceMember[]>(`/workspaces/${workspaceId}/members`),

    add: (workspaceId: string, data: WorkspaceMemberAdd) =>
      api.post<WorkspaceMember>(`/workspaces/${workspaceId}/members`, data),

    update: (workspaceId: string, memberId: string, data: WorkspaceMemberUpdate) =>
      api.patch<WorkspaceMember>(`/workspaces/${workspaceId}/members/${memberId}`, data),

    remove: (workspaceId: string, memberId: string) =>
      api.delete(`/workspaces/${workspaceId}/members/${memberId}`),
  },
};

// ============================================================================
// Document API
// ============================================================================

export const documentApi = {
  /**
   * List documents in a workspace with pagination
   */
  list: (workspaceId: string, page = 1, pageSize = 20) =>
    api.get<DocumentListResponse>("/documents", {
      params: { workspace_id: workspaceId, page, page_size: pageSize },
    }),

  /**
   * Upload document with progress tracking
   */
  upload: (
    workspaceId: string,
    file: File,
    onProgress?: (progress: number) => void
  ) => {
    const formData = new FormData();
    formData.append("workspace_id", workspaceId);
    formData.append("file", file);

    return api.post<DocumentUploadResponse>("/documents/upload", formData, {
      headers: { "Content-Type": "multipart/form-data" },
      onUploadProgress: (progressEvent) => {
        if (progressEvent.total && onProgress) {
          onProgress(Math.round((progressEvent.loaded * 100) / progressEvent.total));
        }
      },
    });
  },

  /**
   * Get document by ID
   */
  get: (id: string) => api.get<Document>(`/documents/${id}`),

  /**
   * Get document processing status
   */
  getStatus: (id: string) => api.get<DocumentStatusResponse>(`/documents/${id}/status`),

  /**
   * Trigger document processing manually
   */
  process: (id: string) => api.post(`/documents/${id}/process`),

  /**
   * Delete document and its file
   */
  delete: (id: string) => api.delete(`/documents/${id}`),
};

// ============================================================================
// Chat API
// ============================================================================

export const chatApi = {
  /**
   * Send message and get RAG response
   */
  send: (data: ChatRequest) => api.post<ChatResponse>("/chat", data),

  /**
   * Stream chat response via Server-Sent Events
   */
  stream: async (
    data: ChatRequest,
    onChunk: (chunk: {
      content: string;
      done: boolean;
      type: string;
      conversation_id?: string;
      context_chunks?: unknown[];
    }) => void
  ) => {
    const response = await fetch(`${API_URL}/chat/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      credentials: "include",
      body: JSON.stringify(data),
    });

    if (!response.ok) {
      throw new Error("Stream failed");
    }

    const reader = response.body?.getReader();
    const decoder = new TextDecoder();

    if (!reader) return;

    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";

      for (const line of lines) {
        if (line.startsWith("data: ")) {
          try {
            const chunk = JSON.parse(line.slice(6));
            onChunk(chunk);
          } catch {
            // Ignore parse errors
          }
        }
      }
    }
  },

  /**
   * List available Ollama models
   */
  listModels: () => api.get<{ models: string[]; provider: string; healthy: boolean; note?: string }>("/chat/models"),

  /**
   * Switch active Ollama model
   */
  switchModel: (model: string) =>
    api.post("/chat/models/switch", null, { params: { model } }),

  /**
   * Check LLM and embedding service health
   */
  health: () => api.get("/chat/health"),
};

// ============================================================================
// Conversation API
// ============================================================================

export const conversationApi = {
  /**
   * List conversations in a workspace with pagination
   */
  list: (workspaceId: string, page = 1, pageSize = 20) =>
    api.get<ConversationListResponse>("/chat/conversations", {
      params: { workspace_id: workspaceId, page, page_size: pageSize },
    }),

  /**
   * Create new conversation
   */
  create: (data: { title: string; workspace_id: string }) =>
    api.post<Conversation>("/chat/conversations", data),

  /**
   * Get conversation with messages
   */
  get: (id: string) =>
    api.get<{ conversation: Conversation; messages: Message[] }>(`/chat/conversations/${id}`),

  /**
   * Update conversation title
   */
  update: (id: string, data: { title?: string }) =>
    api.patch<Conversation>(`/chat/conversations/${id}`, data),

  /**
   * Delete conversation
   */
  delete: (id: string) => api.delete(`/chat/conversations/${id}`),
};

// ============================================================================
// Search API
// ============================================================================

export const searchApi = {
  /**
   * Perform semantic, keyword, or hybrid search
   */
  search: (data: SearchRequest) => api.post<SearchResponse>(`/search?workspace_id=${(data as any).workspace_id}`, data),

  /**
   * List documents (alias for documentApi.list)
   */
  list: (workspaceId: string, page = 1, pageSize = 20) =>
    api.get<DocumentListResponse>("/documents", {
      params: { workspace_id: workspaceId, page, page_size: pageSize },
    }),
};

// ============================================================================
// Repository API
// ============================================================================

export const repositoryApi = {
  /**
   * List repositories with pagination
   */
  list: (page = 1, pageSize = 50) =>
    api.get<RepositoryListResponse>("/repositories", {
      params: { page, page_size: pageSize },
    }),

  /**
   * Register local repository
   */
  create: (data: { name: string; description?: string; local_path?: string }) =>
    api.post<Repository>("/repositories", data),

  /**
   * Clone repository from remote URL
   */
  clone: (data: {
    source_url: string;
    branch?: string;
    access_token?: string;
    workspace_id: string;
  }) => api.post<Repository>("/repositories/clone", data),

  /**
   * Get repository by ID
   */
  get: (id: string) => api.get<Repository>(`/repositories/${id}`),

  /**
   * Update repository
   */
  update: (id: string, data: { name?: string; description?: string; default_branch?: string }) =>
    api.patch<Repository>(`/repositories/${id}`, data),

  /**
   * Delete repository
   */
  delete: (id: string, deleteFiles = false) =>
    api.delete(`/repositories/${id}`, { params: { delete_files: deleteFiles } }),

  /**
   * Get repository language statistics
   */
  getStats: (id: string) =>
    api.get<{
      total_files: number;
      total_lines: number;
      total_symbols: number;
      total_references: number;
      complexity_score: number;
      documentation_coverage: number;
      languages: Array<{ language: string; files: number; lines: number; percentage: number }>;
    }>(`/repositories/${id}/stats`),

  /**
   * Get repository file tree
   */
  getFiles: (id: string, language?: string) =>
    api.get(`/repositories/${id}/files`, { params: { language } }),

  /**
   * Get repository symbols (AST extracted)
   */
  getSymbols: (id: string, params?: {
    kind?: string;
    file_id?: string;
    limit?: number;
    offset?: number;
  }) => api.get(`/repositories/${id}/symbols`, { params }),

  /**
   * Search repository symbols
   */
  searchSymbols: (id: string, query: string, params?: {
    kinds?: string[];
    languages?: string[];
    limit?: number;
  }) => api.get(`/repositories/${id}/symbols/search`, { params: { query, ...params } }),

  /**
   * Get repository architecture summary
   */
  getArchitecture: (id: string) => api.get(`/repositories/${id}/architecture`),

  /**
   * Run full repository analysis
   */
  analyze: (id: string, data: {
    include_patterns?: string[];
    exclude_patterns?: string[];
    max_file_size: number;
  }) => api.post(`/repositories/${id}/analyze`, data),

  /**
   * Generate repository documentation
   */
  generateDocumentation: (id: string, data: {
    doc_types: string[];
    target_symbols?: string[];
    format?: string;
  }) => api.post(`/repositories/${id}/documentation`, data),

  /**
   * Get generated documentation
   */
  getDocumentation: (id: string, docType?: string) =>
    api.get(`/repositories/${id}/documentation`, { params: { doc_type: docType } }),

  /**
   * Export repository analysis
   */
  export: (id: string, format: "json" | "markdown" = "json") =>
    api.get(`/repositories/${id}/export`, {
      params: { format },
      responseType: "blob",
    }),
};

// ============================================================================
// Desktop API
// ============================================================================

export const desktopApi = {
  // Clients
  /**
   * List registered desktop clients
   */
  listClients: (page = 1, pageSize = 50) =>
    api.get<DesktopClientListResponse>("/desktop/clients", {
      params: { page, page_size: pageSize },
    }),

  /**
   * Register new desktop client
   */
  createClient: (data: {
    name: string;
    platform: string;
    client_version: string;
    platform_version?: string;
    config?: Record<string, unknown>;
  }) => api.post<DesktopClient>("/desktop/clients", data),

  /**
   * Get client by ID
   */
  getClient: (id: string) => api.get<DesktopClient>(`/desktop/clients/${id}`),

  /**
   * Update client
   */
  updateClient: (id: string, data: {
    name?: string;
    config?: Record<string, unknown>;
    status?: string;
  }) => api.patch<DesktopClient>(`/desktop/clients/${id}`, data),

  /**
   * Delete client
   */
  deleteClient: (id: string) => api.delete(`/desktop/clients/${id}`),

  /**
   * Client heartbeat
   */
  clientHeartbeat: (data: {
    client_id: string;
    status: string;
    config_hash?: string;
    metadata?: Record<string, unknown>;
  }) => api.post("/desktop/clients/heartbeat", data),

  // Folders
  /**
   * List watched folders for a client
   */
  listFolders: (clientId: string, page = 1, pageSize = 50) =>
    api.get<WatchedFolderListResponse>(`/desktop/clients/${clientId}/folders`, {
      params: { page, page_size: pageSize },
    }),

  /**
   * Create watched folder
   */
  createFolder: (clientId: string, data: {
    path: string;
    name?: string;
    recursive?: boolean;
    workspace_id?: string;
    include_patterns?: string[];
    exclude_patterns?: string[];
    max_file_size?: number;
    config?: Record<string, unknown>;
  }) => api.post<WatchedFolder>(`/desktop/clients/${clientId}/folders`, data),

  /**
   * Get folder by ID
   */
  getFolder: (clientId: string, folderId: string) =>
    api.get<WatchedFolder>(`/desktop/clients/${clientId}/folders/${folderId}`),

  /**
   * Update folder
   */
  updateFolder: (clientId: string, folderId: string, data: {
    name?: string;
    recursive?: boolean;
    include_patterns?: string[];
    exclude_patterns?: string[];
    max_file_size?: number;
    is_active?: boolean;
    config?: Record<string, unknown>;
  }) => api.patch<WatchedFolder>(`/desktop/clients/${clientId}/folders/${folderId}`, data),

  /**
   * Delete folder
   */
  deleteFolder: (clientId: string, folderId: string) =>
    api.delete(`/desktop/clients/${clientId}/folders/${folderId}`),

  /**
   * Trigger folder scan
   */
  scanFolder: (clientId: string, folderId: string) =>
    api.post(`/desktop/clients/${clientId}/folders/${folderId}/scan`),

  // Sync Items
  /**
   * List sync items
   */
  listSyncItems: (clientId: string, params?: {
    status?: string;
    watched_folder_id?: string;
    workspace_id?: string;
    page?: number;
    page_size?: number;
  }) => api.get<{ items: SyncItem[]; total: number; page: number; page_size: number; total_pages: number }>(`/desktop/clients/${clientId}/sync-items`, { params }),

  /**
   * Get sync item by ID
   */
  getSyncItem: (clientId: string, itemId: string) =>
    api.get<SyncItem>(`/desktop/clients/${clientId}/sync-items/${itemId}`),

  /**
   * Update sync item
   */
  updateSyncItem: (clientId: string, itemId: string, data: {
    status?: string;
    remote_path?: string;
    content_hash?: string;
    size?: number;
    mime_type?: string;
    last_modified_local?: string;
    last_modified_remote?: string;
    error_message?: string;
    retry_count?: number;
  }) => api.patch<SyncItem>(`/desktop/clients/${clientId}/sync-items/${itemId}`, data),

  /**
   * Delete sync item
   */
  deleteSyncItem: (clientId: string, itemId: string) =>
    api.delete(`/desktop/clients/${clientId}/sync-items/${itemId}`),

  // Sync Operations
  /**
   * Trigger sync operation
   */
  sync: (clientId: string, workspaceId?: string) =>
    api.post(`/desktop/clients/${clientId}/sync`, { workspace_id: workspaceId }),

  /**
   * Get sync progress
   */
  getSyncProgress: (clientId: string, taskId: string) =>
    api.get(`/desktop/clients/${clientId}/sync/progress/${taskId}`),

  /**
   * Get sync statistics
   */
  getSyncStats: (clientId: string) =>
    api.get(`/desktop/clients/${clientId}/stats`),

  // Events
  /**
   * Log sync event
   */
  logEvent: (clientId: string, data: {
    event_type: string;
    path: string;
    watched_folder_id?: string;
    old_path?: string;
    is_directory?: boolean;
    size?: number;
    metadata?: Record<string, unknown>;
  }) => api.post(`/desktop/clients/${clientId}/events`, data),

  /**
   * List sync events
   */
  listEvents: (clientId: string, params?: {
    watched_folder_id?: string;
    limit?: number;
  }) => api.get(`/desktop/clients/${clientId}/events`, { params }),
};

// ============================================================================
// System API
// ============================================================================

export const systemApi = {
  /**
   * Backend health check
   */
  health: () => api.get("/health"),

  /**
   * Global application statistics
   */
  stats: () => api.get("/stats"),

  /**
   * Chat service health check
   */
  chatHealth: () => api.get("/chat/health"),
};

// ============================================================================
// Knowledge Graph API
// ============================================================================

export const knowledgeGraphApi = {
  /**
   * Build knowledge graph from workspace documents
   */
  build: (workspaceId: string) =>
    api.post<{ entities: number; relationships: number; workspace_id: string }>(
      `/knowledge-graph/${workspaceId}/build`
    ),

  /**
   * Get knowledge graph nodes and edges
   */
  getGraph: (workspaceId: string, limit = 100) =>
    api.get<KnowledgeGraphData>(`/knowledge-graph/${workspaceId}/graph`, {
      params: { limit },
    }),

  /**
   * List entities in workspace
   */
  getEntities: (workspaceId: string, entityType?: string, limit = 50) =>
    api.get<Entity[]>(`/knowledge-graph/${workspaceId}/entities`, {
      params: { entity_type: entityType, limit },
    }),

  /**
   * Clear knowledge graph for workspace
   */
  clear: (workspaceId: string) => api.delete(`/knowledge-graph/${workspaceId}`),
};

export default api;