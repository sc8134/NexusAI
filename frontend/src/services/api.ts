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

export default api