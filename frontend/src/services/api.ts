import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios'

const API_URL = import.meta.env.VITE_API_URL || '/api/v1'

export const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  withCredentials: true, // Important for HttpOnly cookies
})

// Request interceptor for logging
api.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    console.log(`[API] ${config.method?.toUpperCase()} ${config.url}`)
    return config
  },
  (error) => Promise.reject(error)
)

// Response interceptor for error handling
api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean }

    // Handle 401 - try to refresh token
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true
      
      try {
        await api.post('/auth/refresh')
        return api(originalRequest)
      } catch {
        // Refresh failed, redirect to login
        window.location.href = '/login'
        return Promise.reject(error)
      }
    }

    return Promise.reject(error)
  }
)

// API helper functions
export const authApi = {
  login: (email: string, password: string) => api.post('/auth/login', { email, password }),
  register: (data: { email: string; password: string; full_name?: string }) => api.post('/auth/register', data),
  logout: () => api.post('/auth/logout'),
  me: () => api.get('/auth/me'),
  refresh: () => api.post('/auth/refresh'),
  changePassword: (data: { current_password: string; new_password: string }) => api.post('/auth/change-password', data),
  updateProfile: (data: { full_name?: string; avatar_url?: string }) => api.patch('/auth/me', data),
}

export const workspaceApi = {
  list: (page = 1, pageSize = 20) => api.get('/workspaces', { params: { page, page_size: pageSize } }),
  create: (data: { name: string; description?: string }) => api.post('/workspaces', data),
  get: (id: string) => api.get(`/workspaces/${id}`),
  update: (id: string, data: { name?: string; description?: string; settings?: Record<string, unknown> }) => api.patch(`/workspaces/${id}`, data),
  delete: (id: string) => api.delete(`/workspaces/${id}`),
  members: {
    list: (workspaceId: string) => api.get(`/workspaces/${workspaceId}/members`),
    add: (workspaceId: string, data: { user_id: string; role: string }) => api.post(`/workspaces/${workspaceId}/members`, data),
    update: (workspaceId: string, memberId: string, data: { role: string }) => api.patch(`/workspaces/${workspaceId}/members/${memberId}`, data),
    remove: (workspaceId: string, memberId: string) => api.delete(`/workspaces/${workspaceId}/members/${memberId}`),
  },
}

export const documentApi = {
  list: (workspaceId: string, page = 1, pageSize = 20) => 
    api.get('/documents', { params: { workspace_id: workspaceId, page, page_size: pageSize } }),
  upload: (workspaceId: string, file: File, onProgress?: (progress: number) => void) => {
    const formData = new FormData()
    formData.append('workspace_id', workspaceId)
    formData.append('file', file)
    return api.post('/documents/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: (progressEvent) => {
        if (progressEvent.total && onProgress) {
          onProgress(Math.round((progressEvent.loaded * 100) / progressEvent.total))
        }
      },
    })
  },
  get: (id: string) => api.get(`/documents/${id}`),
  getStatus: (id: string) => api.get(`/documents/${id}/status`),
  process: (id: string) => api.post(`/documents/${id}/process`),
  delete: (id: string) => api.delete(`/documents/${id}`),
}

export const chatApi = {
  send: (data: {
    message: string
    workspace_id: string
    conversation_id?: string
    use_context?: boolean
    max_context_chunks?: number
    temperature?: number
    max_tokens?: number
    search_type?: string
    document_ids?: string[]
  }) => api.post('/chat', data),

  stream: async (data: {
    message: string
    workspace_id: string
    conversation_id?: string
    use_context?: boolean
    max_context_chunks?: number
    temperature?: number
    max_tokens?: number
    search_type?: string
    document_ids?: string[]
  }, onChunk: (chunk: { content: string; done: boolean; type: string; conversation_id?: string; context_chunks?: any[] }) => void) => {
    const response = await fetch(`${API_URL}/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      credentials: 'include',
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      throw new Error('Stream failed')
    }

    const reader = response.body?.getReader()
    const decoder = new TextDecoder()

    if (!reader) return

    let buffer = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const chunk = JSON.parse(line.slice(6))
            onChunk(chunk)
          } catch {
            // Ignore parse errors
          }
        }
      }
    }
  },

  listModels: () => api.get('/chat/models'),
  switchModel: (model: string) => api.post('/chat/models/switch', null, { params: { model } }),
  health: () => api.get('/chat/health'),
}

export const conversationApi = {
  list: (workspaceId: string, page = 1, pageSize = 20) => 
    api.get('/chat/conversations', { params: { workspace_id: workspaceId, page, page_size: pageSize } }),
  create: (data: { title: string; workspace_id: string }) => api.post('/chat/conversations', data),
  get: (id: string) => api.get(`/chat/conversations/${id}`),
  update: (id: string, data: { title?: string }) => api.patch(`/chat/conversations/${id}`, data),
  delete: (id: string) => api.delete(`/chat/conversations/${id}`),
}

export const searchApi = {
  search: (data: {
    query: string
    workspace_id: string
    search_type: string
    limit: number
    document_ids?: string[]
  }) => api.post('/search', data),
  
  list: (workspaceId: string, page = 1, pageSize = 20) => 
    api.get('/documents', { params: { workspace_id: workspaceId, page, page_size: pageSize } }),
}

export const repositoryApi = {
  list: (page = 1, pageSize = 50) => 
    api.get('/repositories', { params: { page, page_size: pageSize } }),
  create: (data: { name: string; description?: string; local_path?: string }) => 
    api.post('/repositories', data),
  clone: (data: { source_url: string; branch?: string; access_token?: string; workspace_id: string }) => 
    api.post('/repositories/clone', data),
  get: (id: string) => api.get(`/repositories/${id}`),
  update: (id: string, data: { name?: string; description?: string; default_branch?: string }) => 
    api.patch(`/repositories/${id}`, data),
  delete: (id: string, deleteFiles = false) => 
    api.delete(`/repositories/${id}`, { params: { delete_files: deleteFiles } }),
  getStats: (id: string) => api.get(`/repositories/${id}/stats`),
  getFiles: (id: string, language?: string) => 
    api.get(`/repositories/${id}/files`, { params: { language } }),
  getSymbols: (id: string, params?: { kind?: string; file_id?: string; limit?: number; offset?: number }) => 
    api.get(`/repositories/${id}/symbols`, { params }),
  searchSymbols: (id: string, query: string, params?: { kinds?: string[]; languages?: string[]; limit?: number }) => 
    api.get(`/repositories/${id}/symbols/search`, { params: { query, ...params } }),
  getArchitecture: (id: string) => api.get(`/repositories/${id}/architecture`),
  analyze: (id: string, data: { include_patterns?: string[]; exclude_patterns?: string[]; max_file_size: number }) => 
    api.post(`/repositories/${id}/analyze`, data),
  generateDocumentation: (id: string, data: { doc_types: string[]; target_symbols?: string[]; format?: string }) => 
    api.post(`/repositories/${id}/documentation`, data),
  getDocumentation: (id: string, docType?: string) => 
    api.get(`/repositories/${id}/documentation`, { params: { doc_type: docType } }),
  export: (id: string, format: 'json' | 'markdown' = 'json') => 
    api.get(`/repositories/${id}/export`, { params: { format }, responseType: 'blob' }),
}

export const desktopApi = {
  // Clients
  listClients: (page = 1, pageSize = 50) => 
    api.get('/desktop/clients', { params: { page, page_size: pageSize } }),
  createClient: (data: { name: string; platform: string; client_version: string; platform_version?: string; config?: Record<string, unknown> }) => 
    api.post('/desktop/clients', data),
  getClient: (id: string) => api.get(`/desktop/clients/${id}`),
  updateClient: (id: string, data: { name?: string; config?: Record<string, unknown>; status?: string }) => 
    api.patch(`/desktop/clients/${id}`, data),
  deleteClient: (id: string) => api.delete(`/desktop/clients/${id}`),
  clientHeartbeat: (data: { client_id: string; status: string; config_hash?: string; metadata?: Record<string, unknown> }) => 
    api.post('/desktop/clients/heartbeat', data),

  // Folders
  listFolders: (clientId: string, page = 1, pageSize = 50) => 
    api.get(`/desktop/clients/${clientId}/folders`, { params: { page, page_size: pageSize } }),
  createFolder: (clientId: string, data: { path: string; name?: string; recursive?: boolean; workspace_id?: string; include_patterns?: string[]; exclude_patterns?: string[]; max_file_size?: number; config?: Record<string, unknown> }) => 
    api.post(`/desktop/clients/${clientId}/folders`, data),
  getFolder: (clientId: string, folderId: string) => api.get(`/desktop/clients/${clientId}/folders/${folderId}`),
  updateFolder: (clientId: string, folderId: string, data: { name?: string; recursive?: boolean; include_patterns?: string[]; exclude_patterns?: string[]; max_file_size?: number; is_active?: boolean; config?: Record<string, unknown> }) => 
    api.patch(`/desktop/clients/${clientId}/folders/${folderId}`, data),
  deleteFolder: (clientId: string, folderId: string) => api.delete(`/desktop/clients/${clientId}/folders/${folderId}`),
  scanFolder: (clientId: string, folderId: string) => api.post(`/desktop/clients/${clientId}/folders/${folderId}/scan`),

  // Sync Items
  listSyncItems: (clientId: string, params?: { status?: string; watched_folder_id?: string; workspace_id?: string; page?: number; page_size?: number }) => 
    api.get(`/desktop/clients/${clientId}/sync-items`, { params }),
  getSyncItem: (clientId: string, itemId: string) => api.get(`/desktop/clients/${clientId}/sync-items/${itemId}`),
  updateSyncItem: (clientId: string, itemId: string, data: { status?: string; remote_path?: string; content_hash?: string; size?: number; mime_type?: string; last_modified_local?: string; last_modified_remote?: string; error_message?: string; retry_count?: number }) => 
    api.patch(`/desktop/clients/${clientId}/sync-items/${itemId}`, data),
  deleteSyncItem: (clientId: string, itemId: string) => api.delete(`/desktop/clients/${clientId}/sync-items/${itemId}`),

  // Sync Operations
  sync: (clientId: string, workspaceId?: string) => api.post(`/desktop/clients/${clientId}/sync`, { workspace_id: workspaceId }),
  getSyncProgress: (clientId: string, taskId: string) => api.get(`/desktop/clients/${clientId}/sync/progress/${taskId}`),
  getSyncStats: (clientId: string) => api.get(`/desktop/clients/${clientId}/stats`),

  // Events
  logEvent: (clientId: string, data: { event_type: string; path: string; watched_folder_id?: string; old_path?: string; is_directory?: boolean; size?: number; metadata?: Record<string, unknown> }) => 
    api.post(`/desktop/clients/${clientId}/events`, data),
  listEvents: (clientId: string, params?: { watched_folder_id?: string; limit?: number }) => 
    api.get(`/desktop/clients/${clientId}/events`, { params }),
}

export const systemApi = {
  health: () => api.get('/health'),
  stats: () => api.get('/stats'),
  chatHealth: () => api.get('/chat/health'),
}

export const knowledgeGraphApi = {
  build: (workspaceId: string) => api.post(`/knowledge-graph/${workspaceId}/build`),
  getGraph: (workspaceId: string, limit = 100) => api.get(`/knowledge-graph/${workspaceId}/graph`, { params: { limit } }),
  getEntities: (workspaceId: string, entityType?: string, limit = 50) =>
    api.get(`/knowledge-graph/${workspaceId}/entities`, { params: { entity_type: entityType, limit } }),
  clear: (workspaceId: string) => api.delete(`/knowledge-graph/${workspaceId}`),
}

export default api